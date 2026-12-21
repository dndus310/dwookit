// DwoBridge (dwookit): the editor end of dwookit's MCP server (tools/bridge_mcp.py, docs/DWOBRIDGE.md 3.3).
//
// Once the engine is up, it listens on the first free port of 47780-47799 on 127.0.0.1 and writes
// <project>/__dwookit/data/bridge/endpoint.json: { port, token, pid, project, engine, startedAt, tools }. The token is
// new for every editor session. One route, POST /dwookit/bridge/v1/call with {"tool", "args"} and the header
// X-Dwookit-Token, answers {"ok": true, "result": {...}} or {"ok": false, "error": "..."}.
//
// Refused: a request without the token (401), one with an Origin header (403: a web page in a browser), one from an
// address other than loopback. When the project's Engine.ini makes the HTTP server bind elsewhere than localhost
// ([HTTPServer.Listeners] DefaultBindAddress or a ListenerOverrides entry for the port), nothing is opened and
// endpoint.json says why. Not started in commandlets, unattended runs (-unattended) or without __dwookit (the project
// is not connected to dwookit).
//
// On and off: __dwookit/bridge.json "enabled": false (bridge off, or the dwookit window) turns it off. It is read once
// a second, so the route is unbound and endpoint.json removed (or bound again with a new token) while the editor runs.
//
// The Dwo console command (DwoBridgeConsole.cpp) runs dwookit commands from the editor's Cmd box, the editor's own
// tools included (they come back to this route through tools/bridge_cli.py).

#include "CoreMinimal.h"
#include "Modules/ModuleManager.h"
#include "Misc/CoreDelegates.h"
#include "Misc/App.h"
#include "Misc/DateTime.h"
#include "Misc/EngineVersion.h"
#include "Misc/FileHelper.h"
#include "Misc/Guid.h"
#include "Misc/Paths.h"
#include "Misc/ConfigCacheIni.h"
#include "HAL/PlatformProcess.h"
#include "HAL/FileManager.h"
#include "HttpServerModule.h"
#include "IHttpRouter.h"
#include "HttpServerRequest.h"
#include "HttpServerResponse.h"
#include "HttpPath.h"
#include "HttpRouteHandle.h"
#include "IPAddress.h"
#include "Dom/JsonObject.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"
#include "Serialization/JsonWriter.h"
#include "Policies/CondensedJsonPrintPolicy.h"
#include "Containers/Ticker.h"

#include "DwoBridgeConsole.h"
#include "DwoBridgeLog.h"
#include "DwoBridgeTools.h"

DEFINE_LOG_CATEGORY_STATIC(LogDwoBridge, Log, All);

namespace
{
	constexpr uint32 FirstPort = 47780;
	constexpr uint32 LastPort = 47799;
	const TCHAR* Route = TEXT("/dwookit/bridge/v1/call");

	FString ToJson(const TSharedRef<FJsonObject>& Obj)
	{
		FString Out;
		TSharedRef<TJsonWriter<TCHAR, TCondensedJsonPrintPolicy<TCHAR>>> W = TJsonWriterFactory<TCHAR, TCondensedJsonPrintPolicy<TCHAR>>::Create(&Out);
		FJsonSerializer::Serialize(Obj, W);
		return Out;
	}

	// The bind address the engine's HTTP server will use for this port (HttpServerConfig.cpp reads the same keys).
	FString BindAddressFor(uint32 Port)
	{
		const TCHAR* Section = TEXT("HTTPServer.Listeners");
		FString Address = TEXT("localhost");
		GConfig->GetString(Section, TEXT("DefaultBindAddress"), Address, GEngineIni);
		TArray<FString> Overrides;
		if (GConfig->GetArray(Section, TEXT("ListenerOverrides"), Overrides, GEngineIni))
			for (FString O : Overrides)
			{
				O.ReplaceInline(TEXT("("), TEXT(""));
				O.ReplaceInline(TEXT(")"), TEXT(""));
				uint32 P = 0;
				if (FParse::Value(*O, TEXT("Port="), P) && P == Port) FParse::Value(*O, TEXT("BindAddress="), Address);
			}
		return Address;
	}

	bool IsLoopback(const FString& Address)
	{
		return Address.Equals(TEXT("localhost"), ESearchCase::IgnoreCase) || Address.StartsWith(TEXT("127.")) || Address == TEXT("::1");
	}

	const TArray<FString>* Header(const FHttpServerRequest& R, const TCHAR* Name)
	{
		for (const auto& Pair : R.Headers)
			if (Pair.Key.Equals(Name, ESearchCase::IgnoreCase)) return &Pair.Value;
		return nullptr;
	}
}

class FDwoBridgeModule : public IModuleInterface
{
public:
	virtual void StartupModule() override
	{
		PostInit = FCoreDelegates::OnPostEngineInit.AddRaw(this, &FDwoBridgeModule::Begin);
		PreExit = FCoreDelegates::OnEnginePreExit.AddRaw(this, &FDwoBridgeModule::Stop);
	}

	virtual void ShutdownModule() override
	{
		FCoreDelegates::OnPostEngineInit.Remove(PostInit);
		FCoreDelegates::OnEnginePreExit.Remove(PreExit);
		Stop();
	}

private:
	FDelegateHandle PostInit, PreExit;
	FTSTicker::FDelegateHandle Watch;
	FString SettingsFile;
	FDateTime SettingsStamp = FDateTime::MinValue();
	bool bEnabled = true;
	TSharedPtr<IHttpRouter> Router;
	FHttpRouteHandle RouteHandle;
	FString Token;
	FString EndpointFile;
	TUniquePtr<FDwoBridgeLog> Log;

	void WriteEndpoint(const TSharedRef<FJsonObject>& Obj)
	{
		Obj->SetNumberField(TEXT("pid"), FPlatformProcess::GetCurrentProcessId());
		Obj->SetStringField(TEXT("project"), FApp::GetProjectName());
		Obj->SetStringField(TEXT("engine"), FEngineVersion::Current().ToString(EVersionComponent::Patch));
		Obj->SetStringField(TEXT("startedAt"), FDateTime::UtcNow().ToIso8601());
		Obj->SetStringField(TEXT("plugin"), TEXT("0.5.0"));
		FFileHelper::SaveStringToFile(ToJson(Obj), *EndpointFile, FFileHelper::EEncodingOptions::ForceUTF8WithoutBOM);
	}

	// bridge.json "enabled" (missing: on)
	bool ReadEnabled()
	{
		FString Text;
		TSharedPtr<FJsonObject> Obj;
		bool bOn = true;
		if (FFileHelper::LoadFileToString(Text, *SettingsFile) && FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Text), Obj) && Obj.IsValid())
			Obj->TryGetBoolField(TEXT("enabled"), bOn);
		return bOn;
	}

	void Begin()
	{
		if (IsRunningCommandlet() || FApp::IsUnattended() || !GIsEditor) return;
		const FString Forge = FPaths::ConvertRelativePathToFull(FPaths::ProjectDir() / TEXT("__dwookit"));
		if (!IFileManager::Get().DirectoryExists(*Forge)) return;   // not connected to dwookit
		const FString Dir = Forge / TEXT("data/bridge");
		IFileManager::Get().MakeDirectory(*Dir, true);
		EndpointFile = Dir / TEXT("endpoint.json");
		SettingsFile = Forge / TEXT("bridge.json");

		Log = MakeUnique<FDwoBridgeLog>();   // kept while off too, so log_tail has the lines once it is on again
		GLog->AddOutputDevice(Log.Get());
		DwoBridgeConsole::Register();        // Dwo in the Cmd box; also while off (Dwo bridge on turns it on)

		SettingsStamp = IFileManager::Get().GetTimeStamp(*SettingsFile);
		bEnabled = ReadEnabled();
		if (bEnabled) Start();
		else UE_LOG(LogDwoBridge, Display, TEXT("DwoBridge is off for this project (dwookit window or __dwookit.bat bridge on)"));
		Watch = FTSTicker::GetCoreTicker().AddTicker(FTickerDelegate::CreateRaw(this, &FDwoBridgeModule::CheckSettings), 1.0f);
	}

	bool CheckSettings(float)
	{
		const FDateTime Stamp = IFileManager::Get().GetTimeStamp(*SettingsFile);
		if (Stamp == SettingsStamp) return true;
		SettingsStamp = Stamp;
		const bool bOn = ReadEnabled();
		if (bOn == bEnabled) return true;
		bEnabled = bOn;
		if (bOn) Start();
		else
		{
			StopListening();
			UE_LOG(LogDwoBridge, Display, TEXT("DwoBridge turned off: agents get no editor answers until it is on again"));
		}
		return true;
	}

	void Start()
	{
		FHttpServerModule& Http = FHttpServerModule::Get();
		Http.StartAllListeners();   // so GetHttpRouter binds now and says when a port is taken
		uint32 Port = 0;
		for (uint32 P = FirstPort; P <= LastPort && !Router.IsValid(); ++P)
		{
			const FString Address = BindAddressFor(P);
			if (!IsLoopback(Address))
			{
				TSharedRef<FJsonObject> Refused = MakeShared<FJsonObject>();
				Refused->SetStringField(TEXT("refused"), FString::Printf(
					TEXT("The project's Engine.ini makes the HTTP server bind to '%s' ([HTTPServer.Listeners]); DwoBridge opens only on 127.0.0.1"), *Address));
				WriteEndpoint(Refused);
				UE_LOG(LogDwoBridge, Warning, TEXT("DwoBridge not started: HTTP server bind address '%s' is not loopback"), *Address);
				return;
			}
			Router = Http.GetHttpRouter(P, /*bFailOnBindFailure*/ true);
			if (Router.IsValid()) Port = P;
		}
		if (!Router.IsValid())
		{
			TSharedRef<FJsonObject> Refused = MakeShared<FJsonObject>();
			Refused->SetStringField(TEXT("refused"), FString::Printf(TEXT("No free port in %u-%u"), FirstPort, LastPort));
			WriteEndpoint(Refused);
			UE_LOG(LogDwoBridge, Warning, TEXT("DwoBridge not started: no free port in %u-%u"), FirstPort, LastPort);
			return;
		}
		RouteHandle = Router->BindRoute(FHttpPath(Route), EHttpServerRequestVerbs::VERB_POST,
		                                FHttpRequestHandler::CreateRaw(this, &FDwoBridgeModule::Handle));
		Token = FGuid::NewGuid().ToString(EGuidFormats::Digits) + FGuid::NewGuid().ToString(EGuidFormats::Digits);

		TSharedRef<FJsonObject> Endpoint = MakeShared<FJsonObject>();
		Endpoint->SetNumberField(TEXT("port"), Port);
		Endpoint->SetStringField(TEXT("token"), Token);
		Endpoint->SetStringField(TEXT("path"), Route);
		TArray<TSharedPtr<FJsonValue>> Names;
		for (const FString& N : DwoBridgeTools::Names()) Names.Add(MakeShared<FJsonValueString>(N));
		Endpoint->SetArrayField(TEXT("tools"), Names);
		WriteEndpoint(Endpoint);
		UE_LOG(LogDwoBridge, Display, TEXT("DwoBridge listening on 127.0.0.1:%u (dwookit MCP server: __dwookit.bat bridge serve)"), Port);
	}

	void Stop()
	{
		if (Watch.IsValid())
		{
			FTSTicker::GetCoreTicker().RemoveTicker(Watch);
			Watch.Reset();
		}
		StopListening();
		DwoBridgeConsole::Unregister();
		if (Log.IsValid())
		{
			if (GLog) GLog->RemoveOutputDevice(Log.Get());
			Log.Reset();
		}
	}

	// the route goes (the engine's listener keeps the port: other plugins may share it) and so does our endpoint.json
	void StopListening()
	{
		if (Router.IsValid())
		{
			Router->UnbindRoute(RouteHandle);
			Router.Reset();
		}
		Token.Empty();
		if (!EndpointFile.IsEmpty())
		{
			// another editor on the same project may have written its own since: only take ours away
			FString Text;
			TSharedPtr<FJsonObject> Obj;
			double Pid = 0;
			if (FFileHelper::LoadFileToString(Text, *EndpointFile) && FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Text), Obj) && Obj.IsValid()
			    && Obj->TryGetNumberField(TEXT("pid"), Pid) && (uint32)Pid == FPlatformProcess::GetCurrentProcessId())
				IFileManager::Get().Delete(*EndpointFile, false, true, true);
		}
	}

	static void Reply(const FHttpResultCallback& OnComplete, EHttpServerResponseCodes Code, const TSharedRef<FJsonObject>& Body)
	{
		TUniquePtr<FHttpServerResponse> R = FHttpServerResponse::Create(ToJson(Body), TEXT("application/json"));
		R->Code = Code;
		OnComplete(MoveTemp(R));
	}

	static void Fail(const FHttpResultCallback& OnComplete, EHttpServerResponseCodes Code, const FString& Message)
	{
		TSharedRef<FJsonObject> Body = MakeShared<FJsonObject>();
		Body->SetBoolField(TEXT("ok"), false);
		Body->SetStringField(TEXT("error"), Message);
		Reply(OnComplete, Code, Body);
	}

	bool Handle(const FHttpServerRequest& Request, const FHttpResultCallback& OnComplete)
	{
		if (Header(Request, TEXT("Origin")))
		{
			Fail(OnComplete, EHttpServerResponseCodes::Forbidden, TEXT("requests from web pages are refused"));
			return true;
		}
		if (Request.PeerAddress.IsValid() && !IsLoopback(Request.PeerAddress->ToString(false)))
		{
			Fail(OnComplete, EHttpServerResponseCodes::Forbidden, TEXT("only this computer may call DwoBridge"));
			return true;
		}
		const TArray<FString>* Given = Header(Request, TEXT("X-Dwookit-Token"));
		if (Token.IsEmpty() || !Given || Given->Num() != 1 || (*Given)[0] != Token)
		{
			Fail(OnComplete, EHttpServerResponseCodes::Denied, TEXT("missing or wrong token (read endpoint.json again)"));
			return true;
		}
		const FUTF8ToTCHAR Text(reinterpret_cast<const ANSICHAR*>(Request.Body.GetData()), Request.Body.Num());
		TSharedPtr<FJsonObject> Call;
		if (!FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(FString(Text.Length(), Text.Get())), Call) || !Call.IsValid())
		{
			Fail(OnComplete, EHttpServerResponseCodes::BadRequest, TEXT("the body is not a JSON object"));
			return true;
		}
		FString Tool;
		Call->TryGetStringField(TEXT("tool"), Tool);
		const TSharedPtr<FJsonObject>* Args = nullptr;
		Call->TryGetObjectField(TEXT("args"), Args);
		FString Error;
		const TSharedPtr<FJsonObject> ArgObj = Args ? *Args : TSharedPtr<FJsonObject>(MakeShared<FJsonObject>());
		TSharedPtr<FJsonObject> Result = DwoBridgeTools::Run(Tool, ArgObj, *Log, Error);
		if (!Result.IsValid())
		{
			Fail(OnComplete, EHttpServerResponseCodes::Ok, Error);   // a tool's answer, not a transport error
			return true;
		}
		TSharedRef<FJsonObject> Body = MakeShared<FJsonObject>();
		Body->SetBoolField(TEXT("ok"), true);
		Body->SetObjectField(TEXT("result"), Result);
		Reply(OnComplete, EHttpServerResponseCodes::Ok, Body);
		return true;
	}
};

IMPLEMENT_MODULE(FDwoBridgeModule, DwoBridge)

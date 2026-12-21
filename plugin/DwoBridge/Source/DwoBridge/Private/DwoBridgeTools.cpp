#include "DwoBridgeTools.h"
#include "DwoBridgeLog.h"

#include "AssetRegistry/AssetRegistryModule.h"
#include "AssetRegistry/IAssetRegistry.h"
#include "ContentBrowserModule.h"
#include "IContentBrowserSingleton.h"
#include "Editor.h"
#include "EngineUtils.h"
#include "Engine/Blueprint.h"
#include "Engine/Selection.h"
#include "Engine/World.h"
#include "FileHelpers.h"
#include "GameFramework/Actor.h"
#include "Components/ActorComponent.h"
#include "HAL/FileManager.h"
#include "Misc/EngineVersion.h"
#include "Misc/PackageName.h"
#include "Subsystems/AssetEditorSubsystem.h"
#include "UObject/UnrealType.h"
#include "Dom/JsonObject.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "HAL/PlatformProcess.h"
#include "ScopedTransaction.h"
#include "Editor/Transactor.h"
#include "Subsystems/EditorActorSubsystem.h"
#include "Kismet2/KismetEditorUtilities.h"
#include "Kismet2/CompilerResultsLog.h"
#include "Logging/TokenizedMessage.h"
#include "LevelEditor.h"
#include "IAssetViewport.h"
#include "PlayInEditorDataTypes.h"
#include "Framework/Notifications/NotificationManager.h"
#include "Widgets/Notifications/SNotificationList.h"

namespace
{
	constexpr int32 DefaultLimit = 50;
	constexpr int32 MaxLimit = 200;

	FString ArgStr(const TSharedPtr<FJsonObject>& A, const TCHAR* Key)
	{
		FString V;
		if (A.IsValid()) A->TryGetStringField(Key, V);
		return V.TrimStartAndEnd();
	}

	int32 ArgInt(const TSharedPtr<FJsonObject>& A, const TCHAR* Key, int32 Default, int32 Min, int32 Max)
	{
		double V = Default;
		if (A.IsValid()) A->TryGetNumberField(Key, V);
		return FMath::Clamp((int32)V, Min, Max);
	}

	TArray<TSharedPtr<FJsonValue>> Strings(const TArray<FString>& In, int32 Max = MAX_int32)
	{
		TArray<TSharedPtr<FJsonValue>> Out;
		for (int32 i = 0; i < In.Num() && i < Max; ++i) Out.Add(MakeShared<FJsonValueString>(In[i]));
		return Out;
	}

	// One page of a sorted list: "total", "cursor" (the offset of this page), "next" (absent on the last page).
	void Page(const TSharedPtr<FJsonObject>& Out, int32 Total, int32 Cursor, int32 Shown)
	{
		Out->SetNumberField(TEXT("total"), Total);
		Out->SetNumberField(TEXT("cursor"), Cursor);
		if (Cursor + Shown < Total) Out->SetNumberField(TEXT("next"), Cursor + Shown);
	}

	UWorld* EditorWorld()
	{
		return GEditor ? GEditor->GetEditorWorldContext().World() : nullptr;
	}

	IAssetRegistry& Registry()
	{
		return FModuleManager::LoadModuleChecked<FAssetRegistryModule>(TEXT("AssetRegistry")).Get();
	}

	// "/Game/A/BP_X" or "/Game/A/BP_X.BP_X" or "/Game/A/BP_X.BP_X_C" -> the asset's object path
	FSoftObjectPath AssetPath(FString In)
	{
		In.RemoveFromEnd(TEXT("_C"));
		if (!In.Contains(TEXT("."))) In += TEXT(".") + FPackageName::GetShortName(In);
		return FSoftObjectPath(In);
	}

	FString Short(const FString& S, int32 Max)
	{
		return S.Len() <= Max ? S : S.Left(Max) + TEXT("...");
	}

	// ------------------------------------------------------------------------------------------ editor_state

	TSharedPtr<FJsonObject> EditorState()
	{
		TSharedPtr<FJsonObject> Out = MakeShared<FJsonObject>();
		Out->SetStringField(TEXT("project"), FApp::GetProjectName());
		Out->SetStringField(TEXT("engine"), FEngineVersion::Current().ToString(EVersionComponent::Patch));
		UWorld* World = EditorWorld();
		Out->SetStringField(TEXT("map"), World ? World->GetOutermost()->GetName() : FString());
		Out->SetBoolField(TEXT("playInEditor"), GEditor && GEditor->PlayWorld != nullptr);

		TArray<UPackage*> Dirty;
		FEditorFileUtils::GetDirtyWorldPackages(Dirty);
		FEditorFileUtils::GetDirtyContentPackages(Dirty);
		TArray<FString> DirtyNames;
		for (UPackage* P : Dirty) if (P) DirtyNames.AddUnique(P->GetName());
		DirtyNames.Sort();
		Out->SetNumberField(TEXT("unsavedCount"), DirtyNames.Num());
		Out->SetArrayField(TEXT("unsaved"), Strings(DirtyNames, 50));

		TArray<FString> Open;
		if (GEditor)
			if (UAssetEditorSubsystem* Editors = GEditor->GetEditorSubsystem<UAssetEditorSubsystem>())
				for (UObject* O : Editors->GetAllEditedAssets()) if (O) Open.AddUnique(O->GetPathName());
		Open.Sort();
		Out->SetArrayField(TEXT("openAssetEditors"), Strings(Open, 50));

		TArray<FString> Actors;
		if (GEditor)
			for (FSelectionIterator It(*GEditor->GetSelectedActors()); It; ++It)
				if (AActor* A = Cast<AActor>(*It)) Actors.Add(A->GetActorLabel());
		Out->SetNumberField(TEXT("selectedActorCount"), Actors.Num());
		Out->SetArrayField(TEXT("selectedActors"), Strings(Actors, 50));

		TArray<FAssetData> Selected;
		FContentBrowserModule& Browser = FModuleManager::LoadModuleChecked<FContentBrowserModule>(TEXT("ContentBrowser"));
		Browser.Get().GetSelectedAssets(Selected);
		TArray<FString> SelectedPaths;
		for (const FAssetData& A : Selected) SelectedPaths.Add(A.GetObjectPathString());
		Out->SetArrayField(TEXT("selectedAssets"), Strings(SelectedPaths, 50));
		Out->SetBoolField(TEXT("assetRegistryScanning"), Registry().IsLoadingAssets());
		return Out;
	}

	// ------------------------------------------------------------------------------------------ asset_find

	TSharedPtr<FJsonObject> AssetFind(const TSharedPtr<FJsonObject>& Args, FString& Error)
	{
		FString Path = ArgStr(Args, TEXT("path"));
		if (Path.IsEmpty()) Path = TEXT("/Game");
		Path.RemoveFromEnd(TEXT("/"));
		if (!Path.StartsWith(TEXT("/"))) { Error = TEXT("'path' is a content path such as /Game or /Game/Characters"); return nullptr; }
		const FString Class = ArgStr(Args, TEXT("class"));
		const FString Name = ArgStr(Args, TEXT("name"));
		const int32 Limit = ArgInt(Args, TEXT("limit"), DefaultLimit, 1, MaxLimit);
		const int32 Cursor = ArgInt(Args, TEXT("cursor"), 0, 0, MAX_int32);

		FARFilter Filter;
		Filter.PackagePaths.Add(FName(*Path));
		Filter.bRecursivePaths = true;
		TArray<FAssetData> Found;
		Registry().GetAssets(Filter, Found);
		TArray<FAssetData> Kept;
		for (const FAssetData& A : Found)
		{
			const FString ClassName = A.AssetClassPath.GetAssetName().ToString();
			if (!Class.IsEmpty() && !ClassName.Equals(Class, ESearchCase::IgnoreCase) && !ClassName.Contains(Class)) continue;
			if (!Name.IsEmpty() && !A.AssetName.ToString().Contains(Name)) continue;
			Kept.Add(A);
		}
		Kept.Sort([](const FAssetData& L, const FAssetData& R) { return L.PackageName.LexicalLess(R.PackageName); });

		TSharedPtr<FJsonObject> Out = MakeShared<FJsonObject>();
		TArray<TSharedPtr<FJsonValue>> Rows;
		for (int32 i = Cursor; i < Kept.Num() && Rows.Num() < Limit; ++i)
		{
			TSharedPtr<FJsonObject> Row = MakeShared<FJsonObject>();
			Row->SetStringField(TEXT("path"), Kept[i].PackageName.ToString());
			Row->SetStringField(TEXT("class"), Kept[i].AssetClassPath.GetAssetName().ToString());
			Rows.Add(MakeShared<FJsonValueObject>(Row));
		}
		Out->SetArrayField(TEXT("assets"), Rows);
		Page(Out, Kept.Num(), Cursor, Rows.Num());
		if (Registry().IsLoadingAssets()) Out->SetStringField(TEXT("note"), TEXT("the Asset Registry is still scanning: the list may be incomplete"));
		return Out;
	}

	// ------------------------------------------------------------------------------------------ asset_info

	int64 PackageBytes(const FString& PackageName)
	{
		for (const FString& Ext : { FPackageName::GetAssetPackageExtension(), FPackageName::GetMapPackageExtension() })
		{
			FString File;
			if (FPackageName::TryConvertLongPackageNameToFilename(PackageName, File, Ext))
			{
				const int64 Size = IFileManager::Get().FileSize(*File);
				if (Size >= 0) return Size;
			}
		}
		return -1;
	}

	TSharedPtr<FJsonObject> AssetInfo(const TSharedPtr<FJsonObject>& Args, FString& Error)
	{
		const FString In = ArgStr(Args, TEXT("path"));
		if (In.IsEmpty()) { Error = TEXT("'path' is required (/Game/Folder/AssetName)"); return nullptr; }
		const FAssetData A = Registry().GetAssetByObjectPath(AssetPath(In));
		if (!A.IsValid()) { Error = FString::Printf(TEXT("No asset at %s (asset_find lists what exists)"), *In); return nullptr; }
		TSharedPtr<FJsonObject> Out = MakeShared<FJsonObject>();
		Out->SetStringField(TEXT("path"), A.PackageName.ToString());
		Out->SetStringField(TEXT("object"), A.GetObjectPathString());
		Out->SetStringField(TEXT("class"), A.AssetClassPath.ToString());
		Out->SetNumberField(TEXT("diskBytes"), (double)PackageBytes(A.PackageName.ToString()));
		Out->SetBoolField(TEXT("loaded"), A.IsAssetLoaded());

		// registry tags a person could read: binary data (find-in-Blueprints index, actor metadata) is only sized
		TSharedPtr<FJsonObject> Tags = MakeShared<FJsonObject>();
		int32 TagCount = 0;
		for (const auto& Pair : A.TagsAndValues)
		{
			if (++TagCount > 40) break;
			const FString Value = Pair.Value.AsString();
			bool bBinary = false;
			for (TCHAR C : Value) if (C < 32 && C != '\t') { bBinary = true; break; }
			if (!bBinary && Value.Len() > 200 && !Value.Contains(TEXT(" ")) && !Value.Contains(TEXT(","))) bBinary = true;   // base64 and the like
			Tags->SetStringField(Pair.Key.ToString(), bBinary ? FString::Printf(TEXT("(data, %d characters)"), Value.Len()) : Short(Value, 300));
		}
		Out->SetObjectField(TEXT("tags"), Tags);

		auto Names = [](const TArray<FName>& In)
		{
			TArray<FString> S;
			for (const FName& N : In) S.Add(N.ToString());
			S.Sort();
			return S;
		};
		TArray<FName> Deps, Refs;
		Registry().GetDependencies(A.PackageName, Deps);
		Registry().GetReferencers(A.PackageName, Refs);
		const TArray<FString> DepNames = Names(Deps), RefNames = Names(Refs);
		Out->SetNumberField(TEXT("dependencyCount"), DepNames.Num());
		Out->SetArrayField(TEXT("dependencies"), Strings(DepNames, 30));
		Out->SetNumberField(TEXT("referencerCount"), RefNames.Num());
		Out->SetArrayField(TEXT("referencers"), Strings(RefNames, 30));
		return Out;
	}

	// ------------------------------------------------------------------------------------------ level_actors

	TSharedPtr<FJsonObject> LevelActors(const TSharedPtr<FJsonObject>& Args, FString& Error)
	{
		UWorld* World = EditorWorld();
		if (!World) { Error = TEXT("No level is open"); return nullptr; }
		const FString Class = ArgStr(Args, TEXT("class"));
		const FString Name = ArgStr(Args, TEXT("name"));
		const FString Folder = ArgStr(Args, TEXT("folder"));
		const int32 Limit = ArgInt(Args, TEXT("limit"), DefaultLimit, 1, MaxLimit);
		const int32 Cursor = ArgInt(Args, TEXT("cursor"), 0, 0, MAX_int32);

		TArray<AActor*> Kept;
		for (TActorIterator<AActor> It(World); It; ++It)
		{
			AActor* A = *It;
			if (!A || A->IsTemplate()) continue;
			if (!Class.IsEmpty() && !A->GetClass()->GetName().Contains(Class)) continue;
			if (!Name.IsEmpty() && !A->GetActorLabel().Contains(Name) && !A->GetName().Contains(Name)) continue;
			if (!Folder.IsEmpty() && !A->GetFolderPath().ToString().StartsWith(Folder)) continue;
			Kept.Add(A);
		}
		Kept.Sort([](const AActor& L, const AActor& R) { return L.GetActorLabel() < R.GetActorLabel(); });

		TSharedPtr<FJsonObject> Out = MakeShared<FJsonObject>();
		Out->SetStringField(TEXT("map"), World->GetOutermost()->GetName());
		TArray<TSharedPtr<FJsonValue>> Rows;
		for (int32 i = Cursor; i < Kept.Num() && Rows.Num() < Limit; ++i)
		{
			AActor* A = Kept[i];
			TSharedPtr<FJsonObject> Row = MakeShared<FJsonObject>();
			Row->SetStringField(TEXT("label"), A->GetActorLabel());
			Row->SetStringField(TEXT("name"), A->GetName());
			Row->SetStringField(TEXT("class"), A->GetClass()->GetName());
			const FName F = A->GetFolderPath();
			if (!F.IsNone()) Row->SetStringField(TEXT("folder"), F.ToString());
			const FVector L = A->GetActorLocation();
			Row->SetStringField(TEXT("location"), FString::Printf(TEXT("%.0f %.0f %.0f"), L.X, L.Y, L.Z));
			Rows.Add(MakeShared<FJsonValueObject>(Row));
		}
		Out->SetArrayField(TEXT("actors"), Rows);
		Page(Out, Kept.Num(), Cursor, Rows.Num());
		return Out;
	}

	// ------------------------------------------------------------------------------------------ object_get

	AActor* FindActor(UWorld* World, const FString& Label)
	{
		if (!World) return nullptr;
		AActor* ByName = nullptr;
		for (TActorIterator<AActor> It(World); It; ++It)
		{
			if (It->GetActorLabel().Equals(Label, ESearchCase::IgnoreCase)) return *It;
			if (!ByName && It->GetName().Equals(Label, ESearchCase::IgnoreCase)) ByName = *It;
		}
		return ByName;
	}

	// An actor in the open level (label or name), one of its components, or an asset (a Blueprint gives its class defaults).
	UObject* ResolveTarget(const FString& Target, const FString& Component, FString& OutWhat, FString& Error)
	{
		UObject* Obj = nullptr;
		if (Target.StartsWith(TEXT("/")))
		{
			Obj = AssetPath(Target).TryLoad();
			if (!Obj) { Error = FString::Printf(TEXT("No asset at %s"), *Target); return nullptr; }
			if (UBlueprint* BP = Cast<UBlueprint>(Obj))
			{
				if (!BP->GeneratedClass) { Error = TEXT("The Blueprint has no compiled class yet"); return nullptr; }
				Obj = BP->GeneratedClass->GetDefaultObject();
				OutWhat = TEXT("class defaults of ") + BP->GetPathName();
			}
			else OutWhat = TEXT("asset ") + Obj->GetPathName();
		}
		else
		{
			AActor* A = FindActor(EditorWorld(), Target);
			if (!A) { Error = FString::Printf(TEXT("No actor labelled or named '%s' in the open level (level_actors lists them)"), *Target); return nullptr; }
			Obj = A;
			OutWhat = TEXT("actor ") + A->GetActorLabel();
		}
		if (Component.IsEmpty()) return Obj;
		AActor* Owner = Cast<AActor>(Obj);
		if (!Owner) { Error = TEXT("'component' needs an actor or a Blueprint"); return nullptr; }
		TArray<UActorComponent*> Components;
		Owner->GetComponents(Components);
		TArray<FString> Names;
		for (UActorComponent* C : Components)
		{
			if (!C) continue;
			if (C->GetName().Equals(Component, ESearchCase::IgnoreCase)) { OutWhat += TEXT(", component ") + C->GetName(); return C; }
			Names.Add(FString::Printf(TEXT("%s (%s)"), *C->GetName(), *C->GetClass()->GetName()));
		}
		// not by object name: the property that holds it (PointLightComponent) or its class, with or without "Component",
		// if that names one component only
		TArray<UActorComponent*> Matches;
		for (TFieldIterator<FObjectProperty> It(Owner->GetClass()); It; ++It)
			if (It->GetName().Equals(Component, ESearchCase::IgnoreCase))
				if (UActorComponent* C = Cast<UActorComponent>(It->GetObjectPropertyValue_InContainer(Owner))) Matches.AddUnique(C);
		if (Matches.Num() == 0)
			for (UActorComponent* C : Components)
			{
				const FString Class = C ? C->GetClass()->GetName() : FString();
				if (C && (Class.Equals(Component, ESearchCase::IgnoreCase) || Class.Equals(Component + TEXT("Component"), ESearchCase::IgnoreCase))) Matches.Add(C);
			}
		if (Matches.Num() == 1) { OutWhat += TEXT(", component ") + Matches[0]->GetName(); return Matches[0]; }
		Error = FString::Printf(TEXT("%s component '%s'. Components (name, class): %s"), Matches.Num() ? TEXT("More than one") : TEXT("No"), *Component, *FString::Join(Names, TEXT(", ")));
		return nullptr;
	}

	TSharedPtr<FJsonObject> ObjectGet(const TSharedPtr<FJsonObject>& Args, FString& Error)
	{
		const FString Target = ArgStr(Args, TEXT("object"));
		if (Target.IsEmpty()) { Error = TEXT("'object' is required: an actor label in the open level, or an asset path"); return nullptr; }
		FString What;
		UObject* Obj = ResolveTarget(Target, ArgStr(Args, TEXT("component")), What, Error);
		if (!Obj) return nullptr;

		TArray<FString> Wanted;
		const TArray<TSharedPtr<FJsonValue>>* List = nullptr;
		if (Args.IsValid() && Args->TryGetArrayField(TEXT("properties"), List))
			for (const TSharedPtr<FJsonValue>& V : *List) Wanted.Add(V->AsString());

		TSharedPtr<FJsonObject> Out = MakeShared<FJsonObject>();
		Out->SetStringField(TEXT("object"), What);
		Out->SetStringField(TEXT("class"), Obj->GetClass()->GetPathName());
		TSharedPtr<FJsonObject> Values = MakeShared<FJsonObject>();
		TArray<FString> Missing;
		auto Export = [&](FProperty* P)
		{
			FString Text;
			P->ExportTextItem_Direct(Text, P->ContainerPtrToValuePtr<void>(Obj), nullptr, Obj, PPF_None);
			Values->SetStringField(P->GetName(), Short(Text, Wanted.Num() ? 4000 : 300));
		};
		if (Wanted.Num())
		{
			for (const FString& W : Wanted)
			{
				FProperty* P = FindFProperty<FProperty>(Obj->GetClass(), *W);
				if (!P)   // the name the editor shows ("Max Walk Speed")
					for (TFieldIterator<FProperty> It(Obj->GetClass()); It; ++It)
						if (It->GetDisplayNameText().ToString().Equals(W, ESearchCase::IgnoreCase)) { P = *It; break; }
				if (P) Export(P); else Missing.Add(W);
			}
		}
		else
		{
			int32 Count = 0;
			for (TFieldIterator<FProperty> It(Obj->GetClass()); It; ++It)
			{
				if (!It->HasAnyPropertyFlags(CPF_Edit) || It->HasAnyPropertyFlags(CPF_Deprecated)) continue;
				if (++Count > 80) { Out->SetStringField(TEXT("note"), TEXT("first 80 editable properties; ask for others by name")); break; }
				Export(*It);
			}
		}
		Out->SetObjectField(TEXT("values"), Values);
		if (Missing.Num())
		{
			Out->SetArrayField(TEXT("notFound"), Strings(Missing));
			if (AActor* Actor = Cast<AActor>(Obj))   // Mobility, Intensity, ... live on the components
			{
				TArray<UActorComponent*> Components;
				Actor->GetComponents(Components);
				TArray<FString> Names;
				for (UActorComponent* C : Components) if (C) Names.Add(C->GetName());
				Out->SetStringField(TEXT("hint"), TEXT("component properties need 'component': ") + FString::Join(Names, TEXT(", ")));
			}
		}
		return Out;
	}

	// ------------------------------------------------------------------------------------------ log_tail

	TSharedPtr<FJsonObject> LogTail(const TSharedPtr<FJsonObject>& Args, const FDwoBridgeLog& Log)
	{
		double SinceD = 0;
		if (Args.IsValid()) Args->TryGetNumberField(TEXT("since"), SinceD);
		const FString Level = ArgStr(Args, TEXT("level")).ToLower();
		const ELogVerbosity::Type Min = Level == TEXT("error") ? ELogVerbosity::Error : Level == TEXT("warning") ? ELogVerbosity::Warning : ELogVerbosity::Log;
		const int32 Limit = ArgInt(Args, TEXT("limit"), 100, 1, 500);
		int64 Last = 0;
		bool bDropped = false;
		const TArray<FDwoBridgeLogLine> Lines = Log.Read((int64)SinceD, Limit, Min, ArgStr(Args, TEXT("contains")), Last, bDropped);
		TArray<FString> Text;
		for (const FDwoBridgeLogLine& L : Lines)
		{
			const TCHAR* V = L.Verbosity <= ELogVerbosity::Error ? TEXT("Error: ") : L.Verbosity == ELogVerbosity::Warning ? TEXT("Warning: ") : TEXT("");
			Text.Add(FString::Printf(TEXT("%s: %s%s"), *L.Category, V, *L.Text));
		}
		TSharedPtr<FJsonObject> Out = MakeShared<FJsonObject>();
		Out->SetArrayField(TEXT("lines"), Strings(Text));
		Out->SetNumberField(TEXT("last"), (double)Last);
		if (bDropped) Out->SetStringField(TEXT("note"), TEXT("older lines after 'since' were dropped (only the last 5000 are kept)"));
		return Out;
	}

	// ========================================================================================== editing (level "edit")
	// Every change is one undoable transaction titled "DwoBridge: <tool> ..." (undo takes back only those), nothing is
	// saved except by save, and the user sees a notification. Allowed only while __dwookit/bridge.json has
	// "allow": {"edit": true}, which only the user sets (dwookit window or 'bridge allow edit on'), never an MCP tool.

	const TCHAR* TransactionPrefix = TEXT("DwoBridge: ");

	TSharedPtr<FJsonObject> ReadJsonFile(const FString& File)
	{
		FString Text;
		TSharedPtr<FJsonObject> Obj;
		if (FFileHelper::LoadFileToString(Text, *File)) FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Text), Obj);
		return Obj;
	}

	bool EditAllowed(FString& Error)
	{
		const TSharedPtr<FJsonObject> Cfg = ReadJsonFile(FPaths::ProjectDir() / TEXT("__dwookit/bridge.json"));
		const TSharedPtr<FJsonObject>* Allow = nullptr;
		bool bEdit = false;
		if (Cfg.IsValid() && Cfg->TryGetObjectField(TEXT("allow"), Allow)) (*Allow)->TryGetBoolField(TEXT("edit"), bEdit);
		if (bEdit)
		{
			// a dwookit editor menu task (DwoConvert) is about to close this editor and change the project
			const TSharedPtr<FJsonObject> Task = ReadJsonFile(FPaths::ProjectDir() / TEXT("__dwookit/data/editor-task.json"));
			double Pid = 0;
			if (Task.IsValid() && Task->TryGetNumberField(TEXT("editorPid"), Pid) && (uint32)Pid == FPlatformProcess::GetCurrentProcessId())
			{
				Error = TEXT("A dwookit task started from the editor menu is about to close this editor: no edits now");
				return false;
			}
			// DwoAssist is opening graphs one by one in this editor to format or check them (its running.json)
			const TSharedPtr<FJsonObject> Assist = ReadJsonFile(FPaths::ProjectDir() / TEXT("__dwookit/data/assist/running.json"));
			Pid = 0;
			if (Assist.IsValid() && Assist->TryGetNumberField(TEXT("pid"), Pid) && (uint32)Pid == FPlatformProcess::GetCurrentProcessId())
			{
				FString Mode;
				Assist->TryGetStringField(TEXT("mode"), Mode);
				Error = FString::Printf(TEXT("DwoAssist is %s Blueprint graphs in this editor: no edits until it finishes (try again in a few seconds)"),
				                        Mode == TEXT("check") ? TEXT("checking") : TEXT("formatting"));
				return false;
			}
			return true;
		}
		Error = TEXT("Editing is off. Only the user turns it on: dwookit window (tools > DwoBridge > allow editing) or __dwookit.bat bridge allow edit on");
		return false;
	}

	bool NotDuringPlay(FString& Error)
	{
		if (GEditor && GEditor->IsPlaySessionInProgress())
		{
			Error = TEXT("Play In Editor is running: stop it first (pie_stop)");
			return false;
		}
		return true;
	}

	void Notify(const FString& What, bool bUndoable = true)
	{
		FNotificationInfo Info(FText::FromString(TEXT("AI가 바꿈 (DwoBridge): ") + Short(What, 120)));
		Info.SubText = FText::FromString(bUndoable ? TEXT("Ctrl+Z로 되돌릴 수 있습니다. 저장하지 않았습니다.") : TEXT("dwookit DwoBridge"));
		Info.ExpireDuration = 6.0f;
		FSlateNotificationManager::Get().AddNotification(Info);
	}

	void Changed(const TSharedPtr<FJsonObject>& Out, const TArray<FString>& Packages, const FString& Title = FString())
	{
		TArray<FString> P = Packages;
		P.Sort();
		Out->SetArrayField(TEXT("changed"), Strings(P));
		if (!Title.IsEmpty()) Out->SetStringField(TEXT("undo"), Title);
	}

	bool ParseVector(const TSharedPtr<FJsonValue>& V, FVector& Out)
	{
		TArray<double> N;
		if (V->Type == EJson::Array) for (const TSharedPtr<FJsonValue>& X : V->AsArray()) N.Add(X->AsNumber());
		else
		{
			TArray<FString> Parts;
			V->AsString().Replace(TEXT(","), TEXT(" ")).ParseIntoArrayWS(Parts);
			for (const FString& S : Parts) if (S.IsNumeric()) N.Add(FCString::Atod(*S));
		}
		if (N.Num() != 3) return false;
		Out = FVector(N[0], N[1], N[2]);
		return true;
	}

	FProperty* FindProp(UObject* Obj, const FString& Name)
	{
		FProperty* P = FindFProperty<FProperty>(Obj->GetClass(), *Name);
		if (!P)
			for (TFieldIterator<FProperty> It(Obj->GetClass()); It; ++It)
				if (It->GetDisplayNameText().ToString().Equals(Name, ESearchCase::IgnoreCase)) return *It;
		return P;
	}

	TSharedPtr<FJsonObject> ObjectSet(const TSharedPtr<FJsonObject>& Args, FString& Error)
	{
		if (!NotDuringPlay(Error)) return nullptr;
		const FString Target = ArgStr(Args, TEXT("object"));
		const TSharedPtr<FJsonObject>* Values = nullptr;
		if (Target.IsEmpty() || !Args->TryGetObjectField(TEXT("values"), Values) || (*Values)->Values.Num() == 0)
		{
			Error = TEXT("'object' and 'values' ({\"Property\": \"value as the Details panel would take it\"}) are required");
			return nullptr;
		}
		FString What;
		UObject* Obj = ResolveTarget(Target, ArgStr(Args, TEXT("component")), What, Error);
		if (!Obj) return nullptr;
		AActor* Actor = Cast<AActor>(Obj);
		const FString Title = FString(TransactionPrefix) + TEXT("object_set ") + What;
		FScopedTransaction Transaction(FText::FromString(Title));
		TSharedPtr<FJsonObject> Set = MakeShared<FJsonObject>();
		TSharedPtr<FJsonObject> Failed = MakeShared<FJsonObject>();
		for (const auto& Pair : (*Values)->Values)
		{
			const FString Key = Pair.Key;
			if (Actor && !Actor->HasAnyFlags(RF_ClassDefaultObject) && (Key == TEXT("location") || Key == TEXT("rotation") || Key == TEXT("scale")))
			{
				FVector V;
				if (!ParseVector(Pair.Value, V)) { Failed->SetStringField(Key, TEXT("three numbers, e.g. \"100 0 50\"")); continue; }
				Actor->Modify();
				if (Key == TEXT("location")) Actor->SetActorLocation(V);
				else if (Key == TEXT("rotation")) Actor->SetActorRotation(FRotator(V.X, V.Y, V.Z));   // pitch yaw roll
				else Actor->SetActorScale3D(V);
				Actor->PostEditMove(true);
				Set->SetStringField(Key, FString::Printf(TEXT("%g %g %g"), V.X, V.Y, V.Z));
				continue;
			}
			FProperty* P = FindProp(Obj, Key);
			if (!P) { Failed->SetStringField(Key, TEXT("no such property")); continue; }
			const bool bInstance = !Obj->HasAnyFlags(RF_ClassDefaultObject | RF_ArchetypeObject);   // a placed actor or its component
			if (!P->HasAnyPropertyFlags(CPF_Edit) || P->HasAnyPropertyFlags(CPF_EditConst) || (bInstance && P->HasAnyPropertyFlags(CPF_DisableEditOnInstance)))
			{
				Failed->SetStringField(Key, TEXT("not editable in the Details panel"));
				continue;
			}
			const FString Text = Pair.Value->Type == EJson::String ? Pair.Value->AsString()
			                   : Pair.Value->Type == EJson::Boolean ? (Pair.Value->AsBool() ? TEXT("True") : TEXT("False"))
			                   : FString::SanitizeFloat(Pair.Value->AsNumber());
			// read the text into a scratch value first: the object changes only if all of it is a valid value
			FString Bad;
			{
				const FNumericProperty* Num = CastField<FNumericProperty>(P);
				if (Num && !Num->IsEnum() && !Text.TrimStartAndEnd().IsNumeric()) Bad = TEXT("a number");
			}
			void* Scratch = FMemory::Malloc(P->GetSize(), P->GetMinAlignment());
			P->InitializeValue(Scratch);
			if (Bad.IsEmpty())
			{
				const TCHAR* Rest = P->ImportText_Direct(*Text, Scratch, Obj, PPF_None);
				if (!Rest || !FString(Rest).TrimStartAndEnd().IsEmpty()) Bad = P->GetCPPType() + TEXT(" as the Details panel would take it");
			}
			if (Bad.IsEmpty())
			{
				Obj->PreEditChange(P);   // Modify(): recorded in the transaction
				P->CopyCompleteValue(P->ContainerPtrToValuePtr<void>(Obj), Scratch);
				FPropertyChangedEvent Event(P, EPropertyChangeType::ValueSet);
				Obj->PostEditChangeProperty(Event);
			}
			P->DestroyValue(Scratch);
			FMemory::Free(Scratch);
			if (!Bad.IsEmpty()) { Failed->SetStringField(Key, FString::Printf(TEXT("'%s' is not %s"), *Short(Text, 60), *Bad)); continue; }
			FString Now;
			P->ExportTextItem_Direct(Now, P->ContainerPtrToValuePtr<void>(Obj), nullptr, Obj, PPF_None);
			Set->SetStringField(P->GetName(), Short(Now, 300));
		}
		TSharedPtr<FJsonObject> Out = MakeShared<FJsonObject>();
		Out->SetStringField(TEXT("object"), What);
		Out->SetObjectField(TEXT("set"), Set);
		if (Failed->Values.Num()) Out->SetObjectField(TEXT("failed"), Failed);
		if (Set->Values.Num() == 0)
		{
			Transaction.Cancel();
			Error = TEXT("Nothing was set: ") + FString::JoinBy(Failed->Values, TEXT("; "), [](const auto& F) { return F.Key + TEXT(" (") + F.Value->AsString() + TEXT(")"); });
			return nullptr;
		}
		Changed(Out, { Obj->GetPackage()->GetName() }, Title);
		Notify(What + TEXT(": ") + FString::JoinBy(Set->Values, TEXT(", "), [](const auto& F) { return F.Key; }));
		return Out;
	}

	UClass* ResolveClass(const FString& In, FString& Error)
	{
		UClass* C = nullptr;
		if (In.StartsWith(TEXT("/Script/"))) C = FindObject<UClass>(nullptr, *In);
		else if (In.StartsWith(TEXT("/")))
		{
			UObject* O = AssetPath(In).TryLoad();
			if (UBlueprint* BP = Cast<UBlueprint>(O)) C = BP->GeneratedClass;
			else C = Cast<UClass>(O);
		}
		else if (!In.IsEmpty())
		{
			// a short name: engine classes first, then any loaded class of that name (no TryFindType: it logs a warning)
			for (const TCHAR* Module : { TEXT("/Script/Engine."), TEXT("/Script/CoreUObject.") })
				if (!C) C = FindObject<UClass>(nullptr, *(FString(Module) + In));
			for (TObjectIterator<UClass> It; It && !C; ++It)
				if (It->GetName() == In && !It->HasAnyClassFlags(CLASS_NewerVersionExists)) C = *It;
		}
		if (!C) { Error = FString::Printf(TEXT("No class '%s' (a native class name like PointLight, /Script/Engine.PointLight, or a Blueprint path)"), *In); return nullptr; }
		if (!C->IsChildOf(AActor::StaticClass())) { Error = FString::Printf(TEXT("%s is not an actor class"), *C->GetName()); return nullptr; }
		if (C->HasAnyClassFlags(CLASS_Abstract | CLASS_Deprecated | CLASS_NotPlaceable)) { Error = FString::Printf(TEXT("%s cannot be placed in a level"), *C->GetName()); return nullptr; }
		return C;
	}

	TSharedPtr<FJsonObject> ActorSpawn(const TSharedPtr<FJsonObject>& Args, FString& Error)
	{
		if (!NotDuringPlay(Error)) return nullptr;
		UWorld* World = EditorWorld();
		UEditorActorSubsystem* Actors = GEditor ? GEditor->GetEditorSubsystem<UEditorActorSubsystem>() : nullptr;
		if (!World || !Actors) { Error = TEXT("No level is open"); return nullptr; }
		UClass* Class = ResolveClass(ArgStr(Args, TEXT("class")), Error);
		if (!Class) return nullptr;
		FVector Location = FVector::ZeroVector, Rot = FVector::ZeroVector;
		const TSharedPtr<FJsonValue> L = Args->TryGetField(TEXT("location"));
		if (L.IsValid() && !ParseVector(L, Location)) { Error = TEXT("'location' is three numbers, e.g. \"100 0 50\""); return nullptr; }
		const TSharedPtr<FJsonValue> R = Args->TryGetField(TEXT("rotation"));
		if (R.IsValid() && !ParseVector(R, Rot)) { Error = TEXT("'rotation' is pitch yaw roll"); return nullptr; }
		const FString Label = ArgStr(Args, TEXT("label"));
		const FString Title = FString(TransactionPrefix) + TEXT("actor_spawn ") + (Label.IsEmpty() ? Class->GetName() : Label);
		FScopedTransaction Transaction(FText::FromString(Title));
		AActor* A = Actors->SpawnActorFromClass(Class, Location, FRotator(Rot.X, Rot.Y, Rot.Z));
		if (!A) { Transaction.Cancel(); Error = TEXT("The editor could not place the actor"); return nullptr; }
		if (!Label.IsEmpty()) A->SetActorLabel(Label);
		const FString Folder = ArgStr(Args, TEXT("folder"));
		if (!Folder.IsEmpty()) A->SetFolderPath(FName(*Folder));
		TSharedPtr<FJsonObject> Out = MakeShared<FJsonObject>();
		Out->SetStringField(TEXT("label"), A->GetActorLabel());
		Out->SetStringField(TEXT("name"), A->GetName());
		Out->SetStringField(TEXT("class"), Class->GetPathName());
		const FVector At = A->GetActorLocation();
		Out->SetStringField(TEXT("location"), FString::Printf(TEXT("%.0f %.0f %.0f"), At.X, At.Y, At.Z));
		Changed(Out, { A->GetPackage()->GetName() }, Title);   // its own package in a World Partition level
		Notify(TEXT("액터 추가 ") + A->GetActorLabel());
		return Out;
	}

	TSharedPtr<FJsonObject> ActorDelete(const TSharedPtr<FJsonObject>& Args, FString& Error)
	{
		if (!NotDuringPlay(Error)) return nullptr;
		UWorld* World = EditorWorld();
		UEditorActorSubsystem* Actors = GEditor ? GEditor->GetEditorSubsystem<UEditorActorSubsystem>() : nullptr;
		if (!World || !Actors) { Error = TEXT("No level is open"); return nullptr; }
		const TArray<TSharedPtr<FJsonValue>>* List = nullptr;
		if (!Args->TryGetArrayField(TEXT("actors"), List) || List->Num() == 0 || List->Num() > 50)
		{
			Error = TEXT("'actors' is a list of 1 to 50 actor labels");
			return nullptr;
		}
		TArray<AActor*> Found;
		TArray<FString> Labels, Missing, Packages;
		for (const TSharedPtr<FJsonValue>& V : *List)
		{
			AActor* A = FindActor(World, V->AsString());
			if (A) { Found.AddUnique(A); Labels.Add(A->GetActorLabel()); Packages.AddUnique(A->GetPackage()->GetName()); }
			else Missing.Add(V->AsString());
		}
		if (Missing.Num()) { Error = TEXT("Not in the open level (nothing deleted): ") + FString::Join(Missing, TEXT(", ")); return nullptr; }
		const FString Title = FString(TransactionPrefix) + TEXT("actor_delete ") + Short(FString::Join(Labels, TEXT(", ")), 80);
		FScopedTransaction Transaction(FText::FromString(Title));
		if (!Actors->DestroyActors(Found)) { Transaction.Cancel(); Error = TEXT("The editor did not delete the actors"); return nullptr; }
		TSharedPtr<FJsonObject> Out = MakeShared<FJsonObject>();
		Out->SetArrayField(TEXT("deleted"), Strings(Labels));
		Changed(Out, Packages, Title);
		Notify(TEXT("액터 삭제 ") + FString::Join(Labels, TEXT(", ")));
		return Out;
	}

	TSharedPtr<FJsonObject> BpCompile(const TSharedPtr<FJsonObject>& Args, FString& Error)
	{
		if (!NotDuringPlay(Error)) return nullptr;
		const FString Path = ArgStr(Args, TEXT("path"));
		UBlueprint* BP = Cast<UBlueprint>(Path.IsEmpty() ? nullptr : AssetPath(Path).TryLoad());
		if (!BP) { Error = FString::Printf(TEXT("No Blueprint at '%s'"), *Path); return nullptr; }
		FCompilerResultsLog Results;
		Results.SetSourcePath(BP->GetPathName());
		Results.bSilentMode = true;
		FKismetEditorUtilities::CompileBlueprint(BP, EBlueprintCompileOptions::SkipGarbageCollection, &Results);
		TSharedPtr<FJsonObject> Out = MakeShared<FJsonObject>();
		Out->SetStringField(TEXT("blueprint"), BP->GetPathName());
		Out->SetStringField(TEXT("status"), BP->Status == BS_Error ? TEXT("error") : BP->Status == BS_UpToDateWithWarnings ? TEXT("warnings") : BP->Status == BS_UpToDate ? TEXT("ok") : TEXT("unknown"));
		Out->SetNumberField(TEXT("errors"), Results.NumErrors);
		Out->SetNumberField(TEXT("warnings"), Results.NumWarnings);
		TArray<FString> Messages;
		for (const TSharedRef<FTokenizedMessage>& M : Results.Messages)
		{
			const EMessageSeverity::Type S = M->GetSeverity();
			if (S != EMessageSeverity::Error && S != EMessageSeverity::Warning && S != EMessageSeverity::PerformanceWarning) continue;
			Messages.Add((S == EMessageSeverity::Error ? TEXT("Error: ") : TEXT("Warning: ")) + Short(M->ToText().ToString(), 400));
		}
		Out->SetArrayField(TEXT("messages"), Strings(Messages, 30));
		Out->SetStringField(TEXT("note"), TEXT("compiling is not an undoable change and saves nothing"));
		Changed(Out, BP->GetOutermost()->IsDirty() ? TArray<FString>{ BP->GetOutermost()->GetName() } : TArray<FString>{});
		Notify(TEXT("블루프린트 컴파일 ") + BP->GetName(), false);
		return Out;
	}

	TSharedPtr<FJsonObject> PieStart(FString& Error)
	{
		if (!GEditor) return nullptr;
		if (GEditor->IsPlaySessionInProgress()) { Error = TEXT("Play In Editor is already running"); return nullptr; }
		FRequestPlaySessionParams Params;
		FLevelEditorModule& LevelEditor = FModuleManager::LoadModuleChecked<FLevelEditorModule>(TEXT("LevelEditor"));
		TSharedPtr<IAssetViewport> Viewport = LevelEditor.GetFirstActiveViewport();
		if (Viewport.IsValid()) Params.DestinationSlateViewport = Viewport;
		GEditor->RequestPlaySession(Params);
		TSharedPtr<FJsonObject> Out = MakeShared<FJsonObject>();
		Out->SetStringField(TEXT("state"), TEXT("requested: Play In Editor starts on the next editor frame (editor_state shows playInEditor; log_tail shows what it prints)"));
		Notify(TEXT("PIE 시작"), false);
		return Out;
	}

	TSharedPtr<FJsonObject> PieStop(FString& Error)
	{
		if (!GEditor || !GEditor->IsPlaySessionInProgress()) { Error = TEXT("Play In Editor is not running"); return nullptr; }
		GEditor->RequestEndPlayMap();
		TSharedPtr<FJsonObject> Out = MakeShared<FJsonObject>();
		Out->SetStringField(TEXT("state"), TEXT("requested: Play In Editor stops on the next editor frame"));
		Notify(TEXT("PIE 중지"), false);
		return Out;
	}

	TSharedPtr<FJsonObject> Undo(FString& Error)
	{
		if (!NotDuringPlay(Error)) return nullptr;
		if (!GEditor || !GEditor->Trans || !GEditor->Trans->CanUndo()) { Error = TEXT("Nothing to undo"); return nullptr; }
		const FString Title = GEditor->Trans->GetUndoContext(true).Title.ToString();
		if (!Title.StartsWith(TransactionPrefix))
		{
			Error = FString::Printf(TEXT("The last change in the editor is not DwoBridge's ('%s'): it was the user's, so it is not undone"), *Title);
			return nullptr;
		}
		if (!GEditor->UndoTransaction()) { Error = TEXT("The editor could not undo it"); return nullptr; }
		TSharedPtr<FJsonObject> Out = MakeShared<FJsonObject>();
		Out->SetStringField(TEXT("undone"), Title);
		Notify(TEXT("되돌림: ") + Title.RightChop(FCString::Strlen(TransactionPrefix)), false);
		return Out;
	}

	TSharedPtr<FJsonObject> Save(const TSharedPtr<FJsonObject>& Args, FString& Error)
	{
		if (!NotDuringPlay(Error)) return nullptr;
		const TArray<TSharedPtr<FJsonValue>>* List = nullptr;
		if (!Args->TryGetArrayField(TEXT("packages"), List) || List->Num() == 0)
		{
			Error = TEXT("'packages' is a list of package paths to save (editor_state lists the unsaved ones)");
			return nullptr;
		}
		TArray<UPackage*> ToSave;
		TArray<FString> Saved, Skipped;
		for (const TSharedPtr<FJsonValue>& V : *List)
		{
			FString Name = V->AsString();
			int32 Dot;
			if (Name.FindChar('.', Dot)) Name.LeftInline(Dot);
			UPackage* P = FindPackage(nullptr, *Name);
			if (!P) { Skipped.Add(Name + TEXT(" (not loaded: nothing to save)")); continue; }
			if (!P->IsDirty()) { Skipped.Add(Name + TEXT(" (no unsaved changes)")); continue; }
			if (FPackageName::IsTempPackage(Name) || !FPackageName::IsValidLongPackageName(Name)) { Skipped.Add(Name + TEXT(" (never saved: the user saves it with Save As)")); continue; }
			ToSave.Add(P);
			Saved.Add(Name);
		}
		if (ToSave.Num() == 0) { Error = TEXT("Nothing saved: ") + FString::Join(Skipped, TEXT("; ")); return nullptr; }
		const bool bOk = UEditorLoadingAndSavingUtils::SavePackages(ToSave, true);
		TArray<FString> StillDirty;
		for (UPackage* P : ToSave) if (P->IsDirty()) StillDirty.Add(P->GetName());
		TSharedPtr<FJsonObject> Out = MakeShared<FJsonObject>();
		Out->SetArrayField(TEXT("saved"), Strings(Saved));
		if (Skipped.Num()) Out->SetArrayField(TEXT("skipped"), Strings(Skipped));
		if (!bOk || StillDirty.Num()) Out->SetArrayField(TEXT("notSaved"), Strings(StillDirty));
		Changed(Out, Saved);
		Notify(TEXT("저장 ") + FString::Join(Saved, TEXT(", ")), false);
		return Out;
	}
}

const TArray<FString>& DwoBridgeTools::Names()
{
	static const TArray<FString> N = { TEXT("editor_state"), TEXT("asset_find"), TEXT("asset_info"), TEXT("level_actors"), TEXT("object_get"), TEXT("log_tail"),
	                                   TEXT("object_set"), TEXT("actor_spawn"), TEXT("actor_delete"), TEXT("bp_compile"), TEXT("pie_start"), TEXT("pie_stop"),
	                                   TEXT("undo"), TEXT("save") };
	return N;
}

bool DwoBridgeTools::IsEdit(const FString& Tool)
{
	return Names().IndexOfByKey(Tool) >= 6;
}

TSharedPtr<FJsonObject> DwoBridgeTools::Run(const FString& Tool, const TSharedPtr<FJsonObject>& Args, const FDwoBridgeLog& Log, FString& OutError)
{
	if (Tool == TEXT("editor_state")) return EditorState();
	if (Tool == TEXT("asset_find")) return AssetFind(Args, OutError);
	if (Tool == TEXT("asset_info")) return AssetInfo(Args, OutError);
	if (Tool == TEXT("level_actors")) return LevelActors(Args, OutError);
	if (Tool == TEXT("object_get")) return ObjectGet(Args, OutError);
	if (Tool == TEXT("log_tail")) return LogTail(Args, Log);
	if (IsEdit(Tool) && !EditAllowed(OutError)) return nullptr;   // checked here too: endpoint.json's token is readable by any local program
	if (Tool == TEXT("object_set")) return ObjectSet(Args, OutError);
	if (Tool == TEXT("actor_spawn")) return ActorSpawn(Args, OutError);
	if (Tool == TEXT("actor_delete")) return ActorDelete(Args, OutError);
	if (Tool == TEXT("bp_compile")) return BpCompile(Args, OutError);
	if (Tool == TEXT("pie_start")) return PieStart(OutError);
	if (Tool == TEXT("pie_stop")) return PieStop(OutError);
	if (Tool == TEXT("undo")) return Undo(OutError);
	if (Tool == TEXT("save")) return Save(Args, OutError);
	OutError = FString::Printf(TEXT("Unknown editor tool '%s'"), *Tool);
	return nullptr;
}

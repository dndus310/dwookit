// The Dwo console command (DwoBridgeConsole.h). It goes through the project's __dwookit.bat like a command typed in
// a command window, so the rules are the same: DwoBridge's editor commands answer only while DwoBridge is on and
// change the editor only while the user allows editing (tools/bridge_cli.py, then this editor's own HTTP route,
// which checks again); other dwookit commands do what they do from cmd. Calls are recorded in calls.jsonl with
// "via": "editor-console".

#include "DwoBridgeConsole.h"

#include "HAL/IConsoleManager.h"
#include "HAL/FileManager.h"
#include "Misc/MonitoredProcess.h"
#include "Misc/Paths.h"
#include "Async/Async.h"

DEFINE_LOG_CATEGORY_STATIC(LogDwo, Log, All);

namespace
{
	IConsoleObject* Command = nullptr;
	TArray<TSharedPtr<FMonitoredProcess>> Running;

	const TCHAR* Help =
		TEXT("Dwo <dwookit command>: runs __dwookit.bat <command> for this project; the answer appears here.\n")
		TEXT("  The open editor (DwoBridge): Dwo state | actors [name] [class=..] | get <actor|asset> [Property ..] | ")
		TEXT("set <actor|asset> Property=Value .. | spawn <class> [location=\"X Y Z\"] | delete <label> | assets [/Game/..] | ")
		TEXT("asset <path> | bpcompile <path> | pie start|stop | undo | save <package> | tail [error]\n")
		TEXT("  Any other dwookit command: Dwo status | Dwo bp find <name> | Dwo help (every command); dwo works too\n")
		TEXT("  Refused here (they need this editor closed): compile, update, uninstall, tool update|remove, canvas-import, ")
		TEXT("assist check|format, convert generate|rebase|restore, sm-install|remove, canvas-install|remove\n")
		TEXT("  Edits only while editing is allowed (dwookit window > DwoBridge, or Dwo bridge allow edit on).");

	void Run(const TArray<FString>& Args)
	{
		const FString Line = FString::Join(Args, TEXT(" ")).TrimStartAndEnd();
		if (Line.IsEmpty() || Line == TEXT("?"))
		{
			UE_LOG(LogDwo, Display, TEXT("%s"), Help);
			return;
		}
		// The line goes to cmd as typed: no characters cmd would act on.
		static const TCHAR Special[] = TEXT("&|<>^%");
		for (const TCHAR* C = Special; *C; ++C)
		{
			int32 At;
			if (Line.FindChar(*C, At))
			{
				UE_LOG(LogDwo, Error, TEXT("Dwo: '%c' is not allowed here; run this one in a command window (Dwo %s)"), *C, *Line);
				return;
			}
		}
		const FString First = Args[0].ToLower();
		const bool bServe = First == TEXT("bridge") && Args.Num() > 1 && Args[1].ToLower() == TEXT("serve");
		if (bServe || First == TEXT("editor-task") || First == TEXT("gui"))
		{
			UE_LOG(LogDwo, Error, TEXT("Dwo: '%s' is not for the console (agents start bridge serve, the dwookit menu starts editor-task, gui is the window)"), bServe ? TEXT("bridge serve") : *Args[0]);
			return;
		}
		// Commands that change this editor's plugins, build its modules or save assets it has loaded need it closed.
		const FString Second = Args.Num() > 1 ? Args[1].ToLower() : FString();
		static const TCHAR* Closed[] = { TEXT("compile"), TEXT("update"), TEXT("uninstall"), TEXT("detach"), TEXT("canvas-import"),
		                                 TEXT("canvas-install"), TEXT("canvas-remove"), TEXT("sm-install"), TEXT("sm-remove") };
		bool bNeedsClosed = (First == TEXT("tool") && (Second == TEXT("update") || Second == TEXT("remove")))
			|| (First == TEXT("assist") && (Second == TEXT("check") || Second == TEXT("format")))
			|| ((First == TEXT("convert") || First == TEXT("native")) && (Second == TEXT("generate") || Second == TEXT("rebase") || Second == TEXT("restore")));
		for (const TCHAR* C : Closed) bNeedsClosed |= First == C;
		if (bNeedsClosed)
		{
			UE_LOG(LogDwo, Error, TEXT("Dwo: '%s' needs this editor closed. Close it and run it in a command window: Dwo %s"), *Line, *Line);
			return;
		}
		const FString Bat = FPaths::ConvertRelativePathToFull(FPaths::ProjectDir() / TEXT("__dwookit.bat"));
		if (!IFileManager::Get().FileExists(*Bat))
		{
			UE_LOG(LogDwo, Error, TEXT("Dwo: %s is missing. Connect the project again in the dwookit window."), *Bat);
			return;
		}
		// cmd /s /c "<set & bat line>": cmd removes only the outer quotes and keeps the ones in the line.
		// <nul: the child gets no standard input from the editor; without one cmd read the rest of the batch file as
		// typed input after its first redirect and echoed every line here (UE 5.6, an editor started by play).
		const FString Params = FString::Printf(TEXT("/d /s /c \"set \"DWO_VIA=editor-console\" & \"%s\" %s <nul\""), *FPaths::ConvertRelativePathToFull(Bat).Replace(TEXT("/"), TEXT("\\")), *Line);
		TSharedPtr<FMonitoredProcess> Proc = MakeShared<FMonitoredProcess>(TEXT("cmd.exe"), Params, FPaths::ProjectDir(), /*bHidden*/ true, /*bCreatePipes*/ true);
		Proc->OnOutput().BindLambda([](FString Out)
		{
			UE_LOG(LogDwo, Display, TEXT("%s"), *Out);
		});
		TWeakPtr<FMonitoredProcess> Weak = Proc;
		Proc->OnCompleted().BindLambda([Line, Weak](int32 Code)
		{
			AsyncTask(ENamedThreads::GameThread, [Line, Code, Weak]()
			{
				if (Code == 0)
				{
					UE_LOG(LogDwo, Display, TEXT("Dwo %s: done"), *Line);
				}
				else
				{
					UE_LOG(LogDwo, Warning, TEXT("Dwo %s: ended with exit code %d"), *Line, Code);
				}
				if (const TSharedPtr<FMonitoredProcess> P = Weak.Pin()) Running.Remove(P);
			});
		});
		UE_LOG(LogDwo, Display, TEXT("Dwo %s"), *Line);
		if (!Proc->Launch())
		{
			UE_LOG(LogDwo, Error, TEXT("Dwo: could not start cmd.exe"));
			return;
		}
		Running.Add(Proc);
	}
}

namespace DwoBridgeConsole
{
	void Register()
	{
		if (Command) return;
		Command = IConsoleManager::Get().RegisterConsoleCommand(TEXT("Dwo"), Help,
			FConsoleCommandWithArgsDelegate::CreateStatic(&Run), ECVF_Default);
	}

	void Unregister()
	{
		if (Command)
		{
			IConsoleManager::Get().UnregisterConsoleObject(Command);
			Command = nullptr;
		}
		for (const TSharedPtr<FMonitoredProcess>& P : Running) P->Cancel(/*bKillTree*/ true);
		Running.Empty();
	}
}

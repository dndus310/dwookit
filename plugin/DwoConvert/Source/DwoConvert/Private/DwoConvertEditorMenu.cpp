// DwoConvert's section of the "dwookit" menu in the Blueprint editors (see DwoConvertEditorMenu.h).

#include "DwoConvertEditorMenu.h"

#include "BlueprintEditorContext.h"
#include "ContentBrowserMenuContexts.h"
#include "Containers/Ticker.h"
#include "Dom/JsonObject.h"
#include "Engine/Blueprint.h"
#include "Editor.h"
#include "Engine/Engine.h"
#include "Interfaces/IMainFrameModule.h"
#include "Subsystems/AssetEditorSubsystem.h"
#include "FileHelpers.h"
#include "Framework/Notifications/NotificationManager.h"
#include "HAL/FileManager.h"
#include "HAL/PlatformProcess.h"
#include "Misc/FileHelper.h"
#include "Misc/MessageDialog.h"
#include "Misc/PackageName.h"
#include "Misc/Paths.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"
#include "Serialization/JsonWriter.h"
#include "Styling/AppStyle.h"
#include "ToolMenus.h"
#include "Toolkits/AssetEditorToolkitMenuContext.h"
#include "Widgets/Notifications/SNotificationList.h"
#include "Widgets/Text/STextBlock.h"

#define LOCTEXT_NAMESPACE "DwoConvertMenu"

DEFINE_LOG_CATEGORY_STATIC(LogDwoConvertMenu, Log, All);

namespace DwoConvert::Menu
{
namespace
{
	// the shared "dwookit" combo button (same names in every dwookit tool that adds to it)
	const FName ToolbarSection(TEXT("Dwookit"));
	const FName ComboEntry(TEXT("Dwookit"));
	const TCHAR* Toolbars[] = {
		TEXT("AssetEditor.BlueprintEditor.ToolBar"),
		TEXT("AssetEditor.WidgetBlueprintEditor.ToolBar"),
		TEXT("AssetEditor.AnimationBlueprintEditor.ToolBar"),
	};
	int32 OwnerToken = 0;
	FTSTicker::FDelegateHandle ResultTicker;
	FDelegateHandle StartupHandle;

	FString ProjectDir() { return FPaths::ConvertRelativePathToFull(FPaths::ProjectDir()); }
	FString DwookitBat() { return FPaths::Combine(ProjectDir(), TEXT("__dwookit.bat")); }
	FString NativeDir() { return FPaths::Combine(ProjectDir(), TEXT("__dwookit/native")); }
	FString DataDir() { return FPaths::Combine(ProjectDir(), TEXT("__dwookit/data")); }
	FString TaskFile() { return FPaths::Combine(DataDir(), TEXT("editor-task.json")); }
	FString ResultFile() { return FPaths::Combine(DataDir(), TEXT("editor-task.result.json")); }
	FString ShownResultFile() { return FPaths::Combine(DataDir(), TEXT("editor-task.result.shown.json")); }

	TSharedPtr<FJsonObject> ReadJson(const FString& File)
	{
		FString Text;
		TSharedPtr<FJsonObject> Json;
		if (FFileHelper::LoadFileToString(Text, *File))
		{
			FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Text), Json);
		}
		return Json;
	}

	/** What dwookit's result files say about one Blueprint. */
	struct FState
	{
		FString Name;            // asset name, the key of every result file
		FString Entry;           // /Game/... package path, as the dwookit commands take it
		bool bConnected = false; // __dwookit.bat next to the .uproject
		bool bInGame = false;    // under /Game (dwookit's commands cover the project's own content)
		bool bAnalysed = false;  // in __dwookit/convert/coverage.json (written after a Blueprint export)
		bool bCurrent = false;   // ... and that analysis is of the Blueprint as it is now (saved, not changed since)
		FString Error;           // the analysis could not plan this Blueprint (says why); a conversion analyses again
		int32 Nodes = 0, Migrated = 0;
		bool bGenerated = false; // <Name>.native.json
		FString Class;           // the generated C++ class (ALabQaSmokeBase)
		FString Module;
		bool bRebased = false;   // the Blueprint's parent is that class now
		bool bBackup = false;    // a rebase backup to restore from
		FString Verdict;         // behaviour check: same, differs, ...
		FString NativeReport, BehaviourReport, RebaseReport;
	};

	FState ReadState(const UBlueprint* Blueprint)
	{
		FState S;
		S.Name = Blueprint->GetName();
		S.Entry = Blueprint->GetPackage()->GetName();
		S.bConnected = FPaths::FileExists(DwookitBat());
		S.bInGame = S.Entry.StartsWith(TEXT("/Game/"));
		const FString CoverageFile = FPaths::Combine(ProjectDir(), TEXT("__dwookit/convert/coverage.json"));
		if (TSharedPtr<FJsonObject> Coverage = ReadJson(CoverageFile))
		{
			const TSharedPtr<FJsonObject>* All = nullptr;
			const TSharedPtr<FJsonObject>* Mine = nullptr;
			if (Coverage->TryGetObjectField(TEXT("blueprints"), All) && (*All)->TryGetObjectField(S.Name, Mine))
			{
				// an entry is either { nodes, migrated, stays } or { error }: one the planner refused has no counts,
				// which is not the same as "nothing to move"
				if (!(*Mine)->TryGetStringField(TEXT("error"), S.Error))
				{
					S.bAnalysed = true;
					(*Mine)->TryGetNumberField(TEXT("nodes"), S.Nodes);
					(*Mine)->TryGetNumberField(TEXT("migrated"), S.Migrated);
				}
				FString AssetFile;
				if (!Blueprint->GetPackage()->IsDirty()
					&& FPackageName::TryConvertLongPackageNameToFilename(S.Entry, AssetFile, FPackageName::GetAssetPackageExtension()))
				{
					S.bCurrent = IFileManager::Get().GetTimeStamp(*AssetFile) <= IFileManager::Get().GetTimeStamp(*CoverageFile);
				}
			}
		}
		const FString Base = FPaths::Combine(NativeDir(), S.Name);
		if (TSharedPtr<FJsonObject> Map = ReadJson(Base + TEXT(".native.json")))
		{
			S.bGenerated = true;
			S.Class = Map->GetStringField(TEXT("class"));
			S.Module = Map->GetStringField(TEXT("module"));
			const TSharedPtr<FJsonObject>* Cov = nullptr;
			if (Map->TryGetObjectField(TEXT("coverage"), Cov))
			{
				S.Nodes = (*Cov)->GetIntegerField(TEXT("nodes"));
				S.Migrated = (*Cov)->GetIntegerField(TEXT("migrated"));
			}
			S.NativeReport = FPaths::Combine(ProjectDir(), TEXT("Source"), S.Module, TEXT("DwoNative"), S.Name, S.Name + TEXT(".native.md"));
		}
		if (const UClass* Parent = Blueprint->ParentClass)
		{
			S.bRebased = !S.Class.IsEmpty() && FString(Parent->GetPrefixCPP()) + Parent->GetName() == S.Class;
		}
		S.bBackup = FPaths::FileExists(Base + TEXT(".last-backup.txt"));
		if (TSharedPtr<FJsonObject> Behaviour = ReadJson(Base + TEXT(".behaviour.json")))
		{
			S.Verdict = Behaviour->GetStringField(TEXT("verdict"));
		}
		S.BehaviourReport = Base + TEXT(".behaviour.md");
		S.RebaseReport = Base + TEXT(".rebase.json");
		return S;
	}

	/**
	 * The analysis found nothing to move, and it is of the Blueprint as it is now. An older analysis does not count:
	 * a conversion exports and analyses again, so a Blueprint that got nodes since must not stay locked out.
	 */
	bool NothingToMove(const FState& S) { return S.bAnalysed && S.bCurrent && S.Nodes == 0; }

	/** Why "C++로 전환" cannot run for this Blueprint; empty when it can. */
	FText MigrateBlocked(const FState& S)
	{
		if (!S.bConnected)
		{
			return LOCTEXT("BlockNotConnected", "프로젝트 폴더에 __dwookit.bat이 없습니다. dwookit에서 이 프로젝트를 연결하세요.");
		}
		if (!S.bInGame)
		{
			return LOCTEXT("BlockNotGame", "프로젝트 Content 폴더의 블루프린트만 전환합니다.");
		}
		if (S.bRebased)
		{
			return LOCTEXT("BlockRebased", "이미 전환한 블루프린트입니다. 다시 전환하려면 먼저 되돌리세요.");
		}
		if (NothingToMove(S))
		{
			return LOCTEXT("BlockNothing", "C++로 옮길 노드가 없습니다.");
		}
		return FText::GetEmpty();
	}

	/** Why "동작 비교" and "전환 되돌리기" cannot run; empty when they can. */
	FText AfterRebaseBlocked(const FState& S)
	{
		if (!S.bConnected || !S.bInGame)
		{
			return MigrateBlocked(S);
		}
		if (!S.bRebased)
		{
			return LOCTEXT("BlockNotRebased", "전환한 블루프린트에서 쓸 수 있습니다. 먼저 C++로 전환하세요.");
		}
		if (!S.bBackup)
		{
			return LOCTEXT("BlockNoBackup", "전환 전 백업이 없습니다.");
		}
		return FText::GetEmpty();
	}

	/** A menu entry's tooltip, with the reason it is disabled when it is. */
	FText TipWith(const FText& Tip, const FText& Blocked)
	{
		return Blocked.IsEmpty() ? Tip : FText::Format(LOCTEXT("TipBlocked", "지금 쓸 수 없음: {0}\n\n{1}"), Blocked, Tip);
	}

	FText StateText(const FState& S)
	{
		if (!S.bConnected)
		{
			return LOCTEXT("NotConnected", "이 프로젝트는 dwookit에 연결되지 않았습니다");
		}
		if (!S.bInGame)
		{
			return LOCTEXT("NotGame", "프로젝트 Content 폴더의 블루프린트만 전환합니다");
		}
		if (S.bRebased)
		{
			const FText Check = S.Verdict == TEXT("same") ? LOCTEXT("Same", "동작 같음")
				: S.Verdict.IsEmpty() ? LOCTEXT("NotChecked", "동작 비교 안 함")
				: FText::Format(LOCTEXT("Differs", "동작 비교: {0}"), FText::FromString(S.Verdict));
			return FText::Format(LOCTEXT("Rebased", "C++ 클래스 {0}로 전환됨 · {1}"), FText::FromString(S.Class), Check);
		}
		if (S.bGenerated)
		{
			return FText::Format(LOCTEXT("Generated", "C++ 생성됨 (노드 {0}/{1}개 이동), 아직 전환 전"), S.Migrated, S.Nodes);
		}
		if (S.bAnalysed)
		{
			if (S.Nodes == 0)
			{
				return S.bCurrent ? LOCTEXT("NothingToMove", "C++로 옮길 노드가 없습니다")
					: LOCTEXT("NothingToMoveOld", "지난 분석에서는 옮길 노드가 없었습니다 (분석 뒤 바뀜, 전환을 시작하면 다시 분석합니다)");
			}
			return S.bCurrent ? FText::Format(LOCTEXT("Coverage", "전환하면 노드 {0}/{1}개가 C++로 이동합니다"), S.Migrated, S.Nodes)
				: FText::Format(LOCTEXT("CoverageOld", "지난 분석: 노드 {0}/{1}개 이동 (분석 뒤 바뀜, 전환을 시작하면 다시 분석합니다)"), S.Migrated, S.Nodes);
		}
		if (!S.Error.IsEmpty())
		{
			return FText::Format(LOCTEXT("AnalysisError", "지난 분석에서 전환 계획을 세우지 못했습니다: {0}"), FText::FromString(S.Error));
		}
		return LOCTEXT("NotAnalysed", "아직 분석 전 (전환을 시작하면 먼저 분석합니다)");
	}

	void OpenFile(const FString& File)
	{
		if (FPaths::FileExists(File))
		{
			FPlatformProcess::LaunchFileInDefaultExternalApplication(*File);
		}
	}

	/**
	 * Writes the task, starts '__dwookit.bat editor-task' in its own console (it waits for this editor to exit) and
	 * closes the editor. Unsaved changes are saved first (the user may decline or cancel: cancel keeps the editor).
	 */
	void StartTask(const FText& Title, const FText& Confirm, const TArray<TArray<FString>>& Steps, const FString& Report)
	{
		if (FMessageDialog::Open(EAppMsgType::OkCancel, Confirm, Title) != EAppReturnType::Ok)
		{
			return;
		}
		if (!FEditorFileUtils::SaveDirtyPackages(true, true, true))
		{
			return;   // cancelled
		}

		TSharedRef<FJsonObject> Task = MakeShared<FJsonObject>();
		Task->SetStringField(TEXT("schema"), TEXT("dwookit.editor-task/1"));
		Task->SetStringField(TEXT("title"), Title.ToString());
		Task->SetNumberField(TEXT("editorPid"), FPlatformProcess::GetCurrentProcessId());
		Task->SetStringField(TEXT("editor"), FPlatformProcess::ExecutablePath());
		Task->SetStringField(TEXT("project"), FPaths::ConvertRelativePathToFull(FPaths::GetProjectFilePath()));
		Task->SetStringField(TEXT("report"), Report);
		Task->SetStringField(TEXT("createdUtc"), FDateTime::UtcNow().ToIso8601());
		TArray<TSharedPtr<FJsonValue>> StepValues;
		for (const TArray<FString>& Step : Steps)
		{
			TArray<TSharedPtr<FJsonValue>> Args;
			for (const FString& Arg : Step)
			{
				Args.Add(MakeShared<FJsonValueString>(Arg));
			}
			StepValues.Add(MakeShared<FJsonValueArray>(Args));
		}
		Task->SetArrayField(TEXT("steps"), StepValues);

		FString Text;
		FJsonSerializer::Serialize(Task, TJsonWriterFactory<>::Create(&Text));
		IFileManager::Get().MakeDirectory(*DataDir(), true);
		IFileManager::Get().Delete(*ResultFile(), false, true, true);
		if (!FFileHelper::SaveStringToFile(Text, *TaskFile(), FFileHelper::EEncodingOptions::ForceUTF8WithoutBOM))
		{
			FMessageDialog::Open(EAppMsgType::Ok, FText::Format(LOCTEXT("TaskWriteFailed", "작업 파일을 쓰지 못했습니다: {0}"), FText::FromString(TaskFile())));
			return;
		}

		// 'start' gives it a console of its own that outlives this editor
		const FString Args = FString::Printf(TEXT("/c start \"dwookit\" cmd /c \"\"%s\" editor-task \"%s\"\""), *DwookitBat(), *TaskFile());
		FProcHandle Proc = FPlatformProcess::CreateProc(TEXT("cmd.exe"), *Args, true, false, false, nullptr, 0, *ProjectDir(), nullptr);
		if (!Proc.IsValid())
		{
			FMessageDialog::Open(EAppMsgType::Ok, LOCTEXT("TaskStartFailed", "dwookit를 실행하지 못했습니다. __dwookit.bat이 프로젝트 폴더에 있는지 확인하세요."));
			return;
		}
		FPlatformProcess::CloseProc(Proc);
		// Close the editor the way its main window's close button does, on the next tick (this runs inside a menu of
		// an asset editor): asset editors first, then the editor. QUIT_EDITOR skipped the first part, and a Blueprint
		// editor in a window of its own was then destroyed after its preview world (assert in
		// FBlueprintEditor::DestroyPreview, seen in UE 5.6).
		FTSTicker::GetCoreTicker().AddTicker(FTickerDelegate::CreateLambda([](float)
		{
			if (GEditor)
			{
				GEditor->GetEditorSubsystem<UAssetEditorSubsystem>()->CloseAllAssetEditors();
			}
			FModuleManager::LoadModuleChecked<IMainFrameModule>(TEXT("MainFrame")).RequestCloseEditor();
			return false;
		}));
	}

	void Migrate(FState S)
	{
		const FString Verify = S.Name + TEXT(".behaviour.md");
		StartTask(LOCTEXT("MigrateTitle", "C++로 전환"),
			FText::Format(LOCTEXT("MigrateConfirm",
				"{0}을(를) C++로 전환합니다.\n\n"
				"에디터를 닫은 뒤 dwookit 창에서 차례로 진행하고, 끝나면 에디터를 다시 엽니다 (몇 분 걸립니다).\n"
				"1. 블루프린트 분석과 C++ 생성 (Source/<모듈>/DwoNative, 필요하면 Build.cs에 모듈 추가. C++ 모듈이 없는 프로젝트는 모듈을 새로 만들고 .uproject에 등록)\n"
				"2. C++ 빌드\n"
				"3. 블루프린트를 생성한 C++ 클래스로 전환 (먼저 백업, 값이 하나라도 다르면 저장하지 않음)\n"
				"4. 전환 전후 동작 비교\n\n"
				"저장하지 않은 변경은 먼저 저장할지 묻습니다."), FText::FromString(S.Name)),
			{
				{ TEXT("convert"), TEXT("generate"), S.Entry },
				{ TEXT("compile") },
				{ TEXT("convert"), TEXT("rebase"), S.Entry },
				{ TEXT("convert"), TEXT("verify"), S.Entry, TEXT("--last") },
			},
			S.BehaviourReport);
	}

	void Verify(FState S)
	{
		StartTask(LOCTEXT("VerifyTitle", "동작 비교"),
			FText::Format(LOCTEXT("VerifyConfirm",
				"{0}의 전환 전(백업)과 전환 후를 같은 조건으로 실행해 값을 비교합니다.\n\n"
				"에디터를 닫고 진행한 뒤 다시 엽니다. 지난번 비교와 같은 조건을 씁니다."), FText::FromString(S.Name)),
			{ { TEXT("convert"), TEXT("verify"), S.Entry, TEXT("--last") } },
			S.BehaviourReport);
	}

	void Restore(FState S)
	{
		StartTask(LOCTEXT("RestoreTitle", "전환 되돌리기"),
			FText::Format(LOCTEXT("RestoreConfirm",
				"{0}을(를) 전환 전 백업으로 되돌립니다. 생성한 C++ 파일은 그대로 둡니다.\n\n"
				"에디터를 닫고 되돌린 뒤 다시 엽니다."), FText::FromString(S.Name)),
			{ { TEXT("convert"), TEXT("restore"), S.Entry } },
			FString());
	}

	/**
	 * Several Blueprints picked in the Content Browser: one editor task that generates each, compiles once, then
	 * rebases and compares each. Blueprints already converted, outside /Game or with nothing to move are skipped.
	 */
	void MigrateSelected(const TArray<FAssetData>& Assets)
	{
		TArray<FState> Ready;
		TArray<FString> Skipped;
		for (const FAssetData& Asset : Assets)
		{
			const UBlueprint* Blueprint = Cast<UBlueprint>(Asset.GetAsset());   // loaded only now, on the click
			if (!Blueprint)
			{
				continue;
			}
			const FState S = ReadState(Blueprint);
			if (const FText Blocked = MigrateBlocked(S); !Blocked.IsEmpty())
			{
				Skipped.Add(S.Name + TEXT(": ") + Blocked.ToString());
				continue;
			}
			Ready.Add(S);
		}
		if (Ready.IsEmpty())
		{
			FMessageDialog::Open(EAppMsgType::Ok, FText::Format(LOCTEXT("NothingSelected", "전환할 블루프린트가 없습니다.\n\n{0}"),
				FText::FromString(FString::Join(Skipped, TEXT("\n")))));
			return;
		}
		TArray<TArray<FString>> Steps;
		TArray<FString> Names;
		for (const FState& S : Ready) { Steps.Add({ TEXT("convert"), TEXT("generate"), S.Entry }); Names.Add(S.Name); }
		Steps.Add({ TEXT("compile") });
		for (const FState& S : Ready) { Steps.Add({ TEXT("convert"), TEXT("rebase"), S.Entry }); }
		for (const FState& S : Ready) { Steps.Add({ TEXT("convert"), TEXT("verify"), S.Entry, TEXT("--last") }); }
		const FString Skip = Skipped.IsEmpty() ? FString() : TEXT("\n\n건너뜀:\n") + FString::Join(Skipped, TEXT("\n"));
		StartTask(LOCTEXT("MigrateManyTitle", "C++로 전환 (여러 블루프린트)"),
			FText::Format(LOCTEXT("MigrateManyConfirm",
				"블루프린트 {0}개를 C++로 전환합니다: {1}\n\n"
				"에디터를 닫은 뒤 블루프린트마다 C++를 생성하고, 한 번 빌드하고, 블루프린트마다 전환과 동작 비교를 한 뒤 에디터를 다시 엽니다.\n"
				"한 단계가 실패하면 거기서 멈춥니다 (마지막 작업 기록에 남음).{2}"),
				Ready.Num(), FText::FromString(FString::Join(Names, TEXT(", "))), FText::FromString(Skip)),
			Steps, Ready.Num() == 1 ? Ready[0].BehaviourReport : FString());
	}

	void FillAssetEntry(FToolMenuSection& Section)
	{
		const UContentBrowserAssetContextMenuContext* Context = Section.FindContext<UContentBrowserAssetContextMenuContext>();
		if (!Context || Context->SelectedAssets.IsEmpty() || !FPaths::FileExists(DwookitBat()))
		{
			return;
		}
		TArray<FAssetData> Assets;
		for (const FAssetData& Asset : Context->SelectedAssets)
		{
			if (Asset.PackageName.ToString().StartsWith(TEXT("/Game/"))) { Assets.Add(Asset); }
		}
		if (Assets.IsEmpty())
		{
			return;
		}
		Section.AddMenuEntry(TEXT("DwoConvertSelected"),
			Assets.Num() == 1 ? LOCTEXT("MigrateOne", "C++로 전환 (DwoConvert)...")
				: FText::Format(LOCTEXT("MigrateMany", "C++로 전환 (DwoConvert, {0}개)..."), Assets.Num()),
			LOCTEXT("MigrateSelectedTip", "에디터를 닫고 고른 블루프린트마다 C++ 생성, 한 번 빌드, 전환, 전환 전후 동작 비교를 한 뒤 에디터를 다시 엽니다. 이미 전환한 것은 건너뜁니다.\n"
				"__dwookit.bat convert generate · compile · convert rebase · convert verify"),
			FSlateIcon(FAppStyle::GetAppStyleSetName(), TEXT("Icons.Convert")),
			FUIAction(FExecuteAction::CreateLambda([Assets]() { MigrateSelected(Assets); })));
	}

	const UBlueprint* EditedBlueprint(const UToolMenu* Menu)
	{
		if (!Menu)
		{
			return nullptr;
		}
		// the Blueprint editors (Blueprint, Widget, Animation) add their own context; any asset editor adds the toolkit's
		if (const UBlueprintEditorToolMenuContext* Context = Menu->FindContext<UBlueprintEditorToolMenuContext>())
		{
			if (const UBlueprint* Blueprint = Context->GetBlueprintObj())
			{
				return Blueprint;
			}
		}
		if (const UAssetEditorToolkitMenuContext* Context = Menu->FindContext<UAssetEditorToolkitMenuContext>())
		{
			for (UObject* Object : Context->GetEditingObjects())
			{
				if (const UBlueprint* Blueprint = Cast<UBlueprint>(Object))
				{
					return Blueprint;
				}
			}
		}
		return nullptr;
	}

	void FillSection(UToolMenu* Menu)
	{
		const UBlueprint* Blueprint = EditedBlueprint(Menu);
		if (!Blueprint)
		{
			UE_LOG(LogDwoConvertMenu, Verbose, TEXT("%s: no Blueprint in the menu context"), *Menu->GetMenuName().ToString());
			return;
		}
		const FState S = ReadState(Blueprint);
		UE_LOG(LogDwoConvertMenu, Verbose, TEXT("%s: %s: %s"), *Menu->GetMenuName().ToString(), *S.Entry, *StateText(S).ToString());
		const FText MigrateWhy = MigrateBlocked(S);
		const FText AfterWhy = AfterRebaseBlocked(S);
		const bool bCanMigrate = MigrateWhy.IsEmpty();
		const bool bCanAfter = AfterWhy.IsEmpty();

		FToolMenuSection& Section = Menu->AddSection(TEXT("DwoConvert"), LOCTEXT("Section", "C++ 전환 (DwoConvert)"));
		Section.AddEntry(FToolMenuEntry::InitWidget(TEXT("DwoConvertState"),
			SNew(STextBlock).Text(StateText(S)).ColorAndOpacity(FSlateColor::UseSubduedForeground()), FText::GetEmpty(), false, false));

		Section.AddMenuEntry(TEXT("DwoConvertMigrate"),
			S.bGenerated && !S.bRebased ? LOCTEXT("MigrateAgain", "C++로 전환 (다시 생성)...") : LOCTEXT("Migrate", "C++로 전환..."),
			TipWith(LOCTEXT("MigrateTip", "에디터를 닫고 C++ 생성, 빌드, 블루프린트 전환, 전환 전후 동작 비교를 차례로 한 뒤 에디터를 다시 엽니다.\n"
				"__dwookit.bat convert generate · compile · convert rebase · convert verify"), MigrateWhy),
			FSlateIcon(FAppStyle::GetAppStyleSetName(), TEXT("Icons.Convert")),
			FUIAction(FExecuteAction::CreateLambda([S]() { Migrate(S); }),
				FCanExecuteAction::CreateLambda([bCanMigrate]() { return bCanMigrate; })));

		Section.AddMenuEntry(TEXT("DwoConvertVerify"),
			LOCTEXT("Verify", "동작 비교..."),
			TipWith(LOCTEXT("VerifyTip", "에디터를 닫고 전환 전(백업)과 전환 후를 실행해 값을 비교한 뒤 다시 엽니다.\n__dwookit.bat convert verify --last"), AfterWhy),
			FSlateIcon(FAppStyle::GetAppStyleSetName(), TEXT("Icons.Check")),
			FUIAction(FExecuteAction::CreateLambda([S]() { Verify(S); }),
				FCanExecuteAction::CreateLambda([bCanAfter]() { return bCanAfter; })));

		Section.AddMenuEntry(TEXT("DwoConvertRestore"),
			LOCTEXT("Restore", "전환 되돌리기..."),
			TipWith(LOCTEXT("RestoreTip", "에디터를 닫고 블루프린트를 전환 전 백업으로 되돌린 뒤 다시 엽니다. 생성한 C++는 남습니다.\n__dwookit.bat convert restore"), AfterWhy),
			FSlateIcon(FAppStyle::GetAppStyleSetName(), TEXT("Icons.Undo")),
			FUIAction(FExecuteAction::CreateLambda([S]() { Restore(S); }),
				FCanExecuteAction::CreateLambda([bCanAfter]() { return bCanAfter; })));

		Section.AddSubMenu(TEXT("DwoConvertReports"),
			LOCTEXT("Reports", "결과 파일"),
			LOCTEXT("ReportsTip", "dwookit가 이 블루프린트에 대해 쓴 결과 파일을 엽니다."),
			FNewToolMenuDelegate::CreateLambda([S](UToolMenu* Sub)
			{
				FToolMenuSection& Files = Sub->AddSection(TEXT("Files"));
				auto Add = [&Files](FName Name, const FText& Label, const FString& File)
				{
					const FText Tip = FPaths::FileExists(File) ? FText::FromString(File)
						: FText::Format(LOCTEXT("NoFileYet", "아직 없는 파일입니다 (그 단계를 실행하면 생깁니다).\n{0}"), FText::FromString(File));
					Files.AddMenuEntry(Name, Label, Tip, FSlateIcon(),
						FUIAction(FExecuteAction::CreateLambda([File]() { OpenFile(File); }),
							FCanExecuteAction::CreateLambda([File]() { return FPaths::FileExists(File); })));
				};
				Add(TEXT("Native"), LOCTEXT("NativeReport", "C++ 생성 보고서"), S.NativeReport);
				Add(TEXT("Rebase"), LOCTEXT("RebaseReport", "전환 결과 (값 비교)"), S.RebaseReport);
				Add(TEXT("Behaviour"), LOCTEXT("BehaviourReport", "동작 비교 보고서"), S.BehaviourReport);
				const FString Last = FPaths::FileExists(ResultFile()) ? ResultFile() : ShownResultFile();
				Add(TEXT("LastTask"), LOCTEXT("LastTask", "마지막 작업 기록"), Last);
			}));
	}

	void ShowLastResult()
	{
		const TSharedPtr<FJsonObject> Result = ReadJson(ResultFile());
		if (!Result)
		{
			return;
		}
		IFileManager::Get().Move(*ShownResultFile(), *ResultFile(), true, true);   // shown once

		const bool bOk = Result->GetBoolField(TEXT("ok"));
		const FString Title = Result->GetStringField(TEXT("title"));
		const FString Failed = Result->GetStringField(TEXT("failedStep"));
		const FString Report = Result->GetStringField(TEXT("report"));
		const FString Log = Result->GetStringField(TEXT("log"));
		FNotificationInfo Info(bOk
			? FText::Format(LOCTEXT("TaskDone", "dwookit: {0} 완료"), FText::FromString(Title))
			: FText::Format(LOCTEXT("TaskFailed", "dwookit: {0} 실패 ({1})"), FText::FromString(Title), FText::FromString(Failed)));
		Info.bFireAndForget = true;
		Info.ExpireDuration = 20.f;
		Info.bUseSuccessFailIcons = true;
		const FString Open = bOk && FPaths::FileExists(Report) ? Report : Log;
		if (!Open.IsEmpty())
		{
			Info.Hyperlink = FSimpleDelegate::CreateLambda([Open]() { OpenFile(Open); });
			Info.HyperlinkText = bOk && Open == Report ? LOCTEXT("OpenReport", "보고서 열기") : LOCTEXT("OpenLog", "기록 열기");
		}
		if (TSharedPtr<SNotificationItem> Item = FSlateNotificationManager::Get().AddNotification(Info))
		{
			Item->SetCompletionState(bOk ? SNotificationItem::CS_Success : SNotificationItem::CS_Fail);
		}
	}

	void RegisterMenus()
	{
		FToolMenuOwnerScoped Owner(&OwnerToken);
		for (const TCHAR* Name : Toolbars)
		{
			UToolMenu* Toolbar = UToolMenus::Get()->ExtendMenu(Name);
			FToolMenuSection& Section = Toolbar->FindOrAddSection(ToolbarSection);
			if (!Section.FindEntry(ComboEntry))
			{
				FToolMenuEntry Combo = FToolMenuEntry::InitComboButton(ComboEntry, FUIAction(),
					FNewToolMenuChoice(),   // no generator: the toolbar opens the registered menu "<toolbar>.Dwookit" (a generator would replace it)
					LOCTEXT("Combo", "dwookit"),
					LOCTEXT("ComboTip", "설치된 dwookit 도구의 기능을 이 블루프린트에 실행합니다."),
					FSlateIcon(FAppStyle::GetAppStyleSetName(), TEXT("Icons.Toolbar.Settings")));
				Section.AddEntry(Combo);
			}
			// the combo's menu is registered by whichever tool comes first; every tool adds its section to it
			const FName ContentName(FString(Name) + TEXT(".") + ComboEntry.ToString());
			UToolMenu* Content = UToolMenus::Get()->IsMenuRegistered(ContentName)
				? UToolMenus::Get()->ExtendMenu(ContentName)
				: UToolMenus::Get()->RegisterMenu(ContentName, NAME_None, EMultiBoxType::Menu, false);
			Content->AddDynamicSection(TEXT("DwoConvertDynamic"), FNewToolMenuDelegate::CreateStatic(&FillSection));
		}
		// the Content Browser's right-click menu of Blueprint assets (widget and animation Blueprints inherit it)
		if (UToolMenu* Assets = UToolMenus::Get()->ExtendMenu(TEXT("ContentBrowser.AssetContextMenu.Blueprint")))
		{
			Assets->FindOrAddSection(TEXT("GetAssetActions")).AddDynamicEntry(TEXT("DwoConvertSelected"),
				FNewToolMenuSectionDelegate::CreateStatic(&FillAssetEntry));
		}
		// the result of a task that ran while the editor was closed: shown once the editor is up
		ResultTicker = FTSTicker::GetCoreTicker().AddTicker(FTickerDelegate::CreateLambda([](float)
		{
			ShowLastResult();
			return false;
		}), 3.f);
	}
}

void Register()
{
	StartupHandle = UToolMenus::RegisterStartupCallback(FSimpleMulticastDelegate::FDelegate::CreateStatic(&RegisterMenus));
}

void Unregister()
{
	FTSTicker::GetCoreTicker().RemoveTicker(ResultTicker);
	if (UObjectInitialized() && UToolMenus::TryGet())
	{
		UToolMenus::UnRegisterStartupCallback(StartupHandle);
		UToolMenus::UnregisterOwner(&OwnerToken);
	}
}
}

#undef LOCTEXT_NAMESPACE

// DwoConvert's section of the "dwookit" menu in the Blueprint editors (see DwoConvertEditorMenu.h).

#include "DwoConvertEditorMenu.h"

#include "BlueprintEditorContext.h"
#include "ContentBrowserMenuContexts.h"
#include "Containers/Ticker.h"
#include "Dom/JsonObject.h"
#include "Engine/Blueprint.h"
#include "Editor.h"
#include "Engine/Engine.h"
#include "DesktopPlatformModule.h"
#include "Framework/Application/SlateApplication.h"
#include "IDesktopPlatform.h"
#include "Internationalization/Regex.h"
#include "Interfaces/IMainFrameModule.h"
#include "Misc/App.h"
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
#include "Widgets/Input/SButton.h"
#include "Widgets/Input/SCheckBox.h"
#include "Widgets/Input/SComboBox.h"
#include "Widgets/Input/SEditableTextBox.h"
#include "Widgets/Layout/SBorder.h"
#include "Widgets/Layout/SBox.h"
#include "Widgets/Layout/SGridPanel.h"
#include "Widgets/Notifications/SNotificationList.h"
#include "Widgets/SBoxPanel.h"
#include "Widgets/SWindow.h"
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
	FDelegateHandle MainFrameHandle;
	TWeakPtr<SNotificationItem> ResultItem;   // the last task's result: stays until the user closes it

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
		bool bChangedSince = false; // rebased, and the Blueprint was changed after that (converting again would lose it)
		FString Verdict;         // behaviour check: same, differs, ...
		FString NativeReport, BehaviourReport, RebaseReport, RunReport;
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
			// where generate put it (native.json says since the class location became a choice); older: DwoNative/<Name>
			FString Report;
			S.NativeReport = Map->TryGetStringField(TEXT("report"), Report) ? FPaths::Combine(ProjectDir(), Report)
				: FPaths::Combine(ProjectDir(), TEXT("Source"), S.Module, TEXT("DwoNative"), S.Name, S.Name + TEXT(".native.md"));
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
		S.RunReport = Base + TEXT(".run.md");
		if (S.bRebased)
		{
			// as convert run decides it without the hash of its last run: saved more than a little after the rebase
			FString AssetFile;
			if (FPackageName::TryConvertLongPackageNameToFilename(S.Entry, AssetFile, FPackageName::GetAssetPackageExtension()))
			{
				const FDateTime Asset = IFileManager::Get().GetTimeStamp(*AssetFile);
				const FDateTime Rebase = IFileManager::Get().GetTimeStamp(*S.RebaseReport);
				S.bChangedSince = Rebase != FDateTime::MinValue() && Asset > Rebase + FTimespan::FromSeconds(30);
			}
			S.bChangedSince |= Blueprint->GetPackage()->IsDirty();
		}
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
		// converted before: converting again starts from the backup made before that conversion
		if (S.bRebased && !S.bBackup)
		{
			return LOCTEXT("BlockRebasedNoBackup", "전환 전 백업이 없어 다시 전환할 수 없습니다.");
		}
		if (S.bRebased && S.bChangedSince)
		{
			return LOCTEXT("BlockChangedSince", "전환한 뒤 블루프린트를 고쳤습니다. 다시 전환하면 전환 전 백업에서 시작하므로 그 변경이 사라집니다. 지금 상태를 지키려면 그대로 두고, 백업으로 돌아가려면 전환 되돌리기를 쓰세요.");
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
		if (!Confirm.IsEmpty() && FMessageDialog::Open(EAppMsgType::OkCancel, Confirm, Title) != EAppReturnType::Ok)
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

	// ------------------------------------------------------------------ where the C++ class goes (like an IDE's "new class")

	/** The settings of one Blueprint's C++ class, kept in __dwookit/native/<Name>.options.json (convert run reads them). */
	struct FLayout
	{
		TArray<TSharedPtr<FString>> Modules;   // the project's runtime modules with a Build.cs
		TMap<FString, bool> PublicPrivate;     // module -> keeps its code in Public and Private folders
		FString Module, Dir, ClassName, FileName, Prefix, Parent;
		bool bSplit = false;
		// the native parent when it is a project class without <MODULE>_API: a class in another module cannot derive from it
		FString ParentModule, ParentApi, ParentHeader;
		bool bParentExported = true;
	};

	FString OptionsFile(const FState& S) { return FPaths::Combine(NativeDir(), S.Name + TEXT(".options.json")); }

	bool IsCppName(const FString& Name)
	{
		if (Name.IsEmpty() || FChar::IsDigit(Name[0]))
		{
			return false;
		}
		for (const TCHAR C : Name)
		{
			if (!(FChar::IsAlnum(C) && C < 128) && C != TEXT('_'))
			{
				return false;
			}
		}
		return true;
	}

	/** The class name without its A/U prefix (the default file name), as convert generate does it. */
	FString WithoutPrefix(const FString& ClassName, const FString& Prefix)
	{
		return ClassName.Len() > 1 && ClassName.StartsWith(Prefix, ESearchCase::CaseSensitive) && FChar::IsUpper(ClassName[1])
			? ClassName.Mid(1) : ClassName;
	}

	FLayout ReadLayout(const UBlueprint* Blueprint, const FState& S)
	{
		FLayout L;
		const UClass* Native = Blueprint->ParentClass;
		while (Native && !Native->HasAnyClassFlags(CLASS_Native))
		{
			Native = Native->GetSuperClass();
		}
		L.Prefix = Native ? Native->GetPrefixCPP() : TEXT("U");
		FString NativeModule;
		if (Native)
		{
			NativeModule = FPackageName::GetShortName(Native->GetOutermost()->GetName());   // /Script/Game -> Game
		}
		// converted before: converting again starts from the backup, whose parent is the generated class's parent
		const UClass* Original = Native;
		if (Native && !S.Class.IsEmpty() && Native->GetPrefixCPP() + Native->GetName() == S.Class)
		{
			Original = Native->GetSuperClass();
			while (Original && !Original->HasAnyClassFlags(CLASS_Native))
			{
				Original = Original->GetSuperClass();
			}
		}
		L.Parent = Native ? L.Prefix + Native->GetName() : FString();
#if WITH_EDITORONLY_DATA
		if (Original)
		{
			// a project class: exported only with <MODULE>_API on its declaration (the header UHT recorded)
			L.ParentModule = FPackageName::GetShortName(Original->GetOutermost()->GetName());
			L.Parent = Original->GetPrefixCPP() + Original->GetName();
			const FString Rel = Original->GetMetaData(TEXT("ModuleRelativePath"));
			const FString Header = FPaths::Combine(ProjectDir(), TEXT("Source"), L.ParentModule, Rel);
			FString Text;
			if (!Rel.IsEmpty() && FFileHelper::LoadFileToString(Text, *Header))
			{
				L.ParentHeader = FPaths::GetCleanFilename(Header);
				L.ParentApi = L.ParentModule.ToUpper().Replace(TEXT("-"), TEXT("_")) + TEXT("_API");
				const FRegexPattern Pattern(FString::Printf(TEXT("\\bclass\\s+(\\w+_API\\s+)?%s\\b\\s*(final\\s*)?[:{]"), *L.Parent));
				FRegexMatcher Match(Pattern, Text);
				L.bParentExported = !Match.FindNext() || !Match.GetCaptureGroup(1).IsEmpty();
			}
		}
#endif
		// the .uproject's runtime modules that have a Build.cs
		if (TSharedPtr<FJsonObject> Project = ReadJson(FPaths::ConvertRelativePathToFull(FPaths::GetProjectFilePath())))
		{
			const TArray<TSharedPtr<FJsonValue>>* List = nullptr;
			if (Project->TryGetArrayField(TEXT("Modules"), List))
			{
				for (const TSharedPtr<FJsonValue>& Value : *List)
				{
					const TSharedPtr<FJsonObject> M = Value->AsObject();
					FString Name, Type;
					if (!M || !M->TryGetStringField(TEXT("Name"), Name) || !M->TryGetStringField(TEXT("Type"), Type) || !Type.StartsWith(TEXT("Runtime")))
					{
						continue;
					}
					const FString Dir = FPaths::Combine(ProjectDir(), TEXT("Source"), Name);
					if (!FPaths::FileExists(FPaths::Combine(Dir, Name + TEXT(".Build.cs"))))
					{
						continue;
					}
					// keeps its code in Public and Private: both folders, and no code of its own beside the Build.cs
					TArray<FString> RootCode, RootSource;
					IFileManager::Get().FindFiles(RootCode, *(Dir / TEXT("*.h")), true, false);
					IFileManager::Get().FindFiles(RootSource, *(Dir / TEXT("*.cpp")), true, false);
					L.Modules.Add(MakeShared<FString>(Name));
					L.PublicPrivate.Add(Name, FPaths::DirectoryExists(Dir / TEXT("Public")) && FPaths::DirectoryExists(Dir / TEXT("Private"))
						&& RootCode.IsEmpty() && RootSource.IsEmpty());
				}
			}
		}
		auto HasModule = [&L](const FString& Name) { return L.PublicPrivate.Contains(Name); };
		bool bSavedSplit = false, bHasSplit = false;
		if (TSharedPtr<FJsonObject> Saved = ReadJson(OptionsFile(S)))
		{
			Saved->TryGetStringField(TEXT("module"), L.Module);
			Saved->TryGetStringField(TEXT("dir"), L.Dir);
			Saved->TryGetStringField(TEXT("className"), L.ClassName);
			Saved->TryGetStringField(TEXT("fileName"), L.FileName);
			bHasSplit = Saved->TryGetBoolField(TEXT("split"), bSavedSplit);
		}
		if (L.ClassName.IsEmpty() && !S.Class.IsEmpty())
		{
			L.ClassName = S.Class;   // generated before: the same class again
		}
		if (L.ClassName.IsEmpty())
		{
			FString Base = S.Name;
			for (const TCHAR* Kind : { TEXT("BP_"), TEXT("B_"), TEXT("WBP_"), TEXT("WB_"), TEXT("ABP_"), TEXT("AB_"), TEXT("BTT_"), TEXT("BTS_"), TEXT("BTD_"), TEXT("BPI_"), TEXT("UI_"), TEXT("W_") })
			{
				if (Base.StartsWith(Kind, ESearchCase::CaseSensitive)) { Base = Base.Mid(FCString::Strlen(Kind)); break; }
			}
			// a name that is not ASCII (Korean) is romanized by convert generate: left empty here, it picks the name
			if (IsCppName(Base))
			{
				L.ClassName = L.Prefix + Base + TEXT("Base");
			}
		}
		if (L.Module.IsEmpty() || !HasModule(L.Module))
		{
			L.Module = !S.Module.IsEmpty() && HasModule(S.Module) ? S.Module
				: HasModule(NativeModule) ? NativeModule
				: HasModule(FApp::GetProjectName()) ? FString(FApp::GetProjectName())
				: L.Modules.Num() ? *L.Modules[0] : FString(FApp::GetProjectName());
		}
		if (L.Dir.IsEmpty())
		{
			L.Dir = TEXT("DwoNative/") + S.Name;
		}
		L.bSplit = bHasSplit ? bSavedSplit : L.PublicPrivate.FindRef(L.Module);
		return L;
	}

	void SaveLayout(const FState& S, const FLayout& L)
	{
		TSharedRef<FJsonObject> O = MakeShared<FJsonObject>();
		O->SetStringField(TEXT("schema"), TEXT("dwoconvert.options/1"));
		O->SetStringField(TEXT("module"), L.Module);
		O->SetStringField(TEXT("dir"), L.Dir);
		O->SetBoolField(TEXT("split"), L.bSplit);
		O->SetStringField(TEXT("className"), L.ClassName);
		O->SetStringField(TEXT("fileName"), L.FileName);
		FString Text;
		FJsonSerializer::Serialize(O, TJsonWriterFactory<>::Create(&Text));
		IFileManager::Get().MakeDirectory(*NativeDir(), true);
		FFileHelper::SaveStringToFile(Text, *OptionsFile(S), FFileHelper::EEncodingOptions::ForceUTF8WithoutBOM);
	}

	/** Where the header and the .cpp go with these settings (shown under the fields). */
	void LayoutFiles(const FLayout& L, FString& Header, FString& Source)
	{
		const FString File = (L.FileName.IsEmpty() ? WithoutPrefix(L.ClassName.IsEmpty() ? TEXT("(자동)") : L.ClassName, L.Prefix) : L.FileName);
		const FString Sub = L.Dir == TEXT(".") ? FString() : L.Dir + TEXT("/");
		const FString Root = TEXT("Source/") + L.Module + TEXT("/");
		Header = Root + (L.bSplit ? TEXT("Public/") : TEXT("")) + Sub + File + TEXT(".h");
		Source = Root + (L.bSplit ? TEXT("Private/") : TEXT("")) + Sub + File + TEXT(".cpp");
	}

	/** What is wrong with the settings; empty when they can be used. */
	FText LayoutProblem(const FLayout& L)
	{
		if (L.Modules.IsEmpty())
		{
			return FText::GetEmpty();   // a Blueprint-only project: convert run makes the module
		}
		if (!L.ClassName.IsEmpty() && !IsCppName(L.ClassName))
		{
			return LOCTEXT("BadClass", "클래스 이름은 영문자, 숫자, _만 씁니다 (숫자로 시작하지 않음).");
		}
		if (!L.FileName.IsEmpty() && !IsCppName(L.FileName))
		{
			return LOCTEXT("BadFile", "파일 이름은 영문자, 숫자, _만 씁니다 (확장자 없이).");
		}
		if (L.Dir.Contains(TEXT("..")) || L.Dir.Contains(TEXT(":")))
		{
			return LOCTEXT("BadDir", "폴더는 모듈 안의 폴더로 정합니다 (.. 없이).");
		}
		if (!L.bParentExported && !L.ParentModule.IsEmpty() && L.Module != L.ParentModule)
		{
			return FText::Format(LOCTEXT("ParentNotExported", "부모 클래스 {0}가 {1} 모듈 밖으로 내보내져 있지 않아({2} 없음) {3} 모듈에서는 상속할 수 없습니다. 모듈을 {1}(으)로 고르거나 {4}의 선언에 {2}를 붙이세요."),
				FText::FromString(L.Parent), FText::FromString(L.ParentModule), FText::FromString(L.ParentApi), FText::FromString(L.Module), FText::FromString(L.ParentHeader));
		}
		return FText::GetEmpty();
	}

	/**
	 * The "C++로 전환" window: class name, file name, module, folder and the Public/Private split, then Start.
	 * Returns false when it was cancelled.
	 */
	bool AskLayout(const FState& S, FLayout& L)
	{
		TSharedRef<FLayout> Edit = MakeShared<FLayout>(L);
		TSharedRef<bool> bFileEdited = MakeShared<bool>(!L.FileName.IsEmpty());
		TSharedRef<bool> bStart = MakeShared<bool>(false);
		TSharedPtr<SWindow> Window;
		TSharedPtr<SEditableTextBox> FileBox, DirBox;
		TSharedPtr<SComboBox<TSharedPtr<FString>>> ModuleCombo;

		auto Paths = [Edit]()
		{
			FString H, C;
			LayoutFiles(*Edit, H, C);
			return FText::FromString(H + TEXT("\n") + C);
		};
		auto Label = [](const FText& Text)
		{
			return SNew(SBox).Padding(FMargin(0, 4, 12, 4)).VAlign(VAlign_Center)[SNew(STextBlock).Text(Text)];
		};
		auto PickFolder = [Edit, &Window, &DirBox, &ModuleCombo]()
		{
			IDesktopPlatform* Desktop = FDesktopPlatformModule::Get();
			if (!Desktop)
			{
				return FReply::Handled();
			}
			const FString Start = FPaths::Combine(ProjectDir(), TEXT("Source"), Edit->Module);
			FString Picked;
			const void* Parent = Window.IsValid() && Window->GetNativeWindow().IsValid() ? Window->GetNativeWindow()->GetOSWindowHandle() : nullptr;
			if (!Desktop->OpenDirectoryDialog(Parent, LOCTEXT("PickFolder", "C++ 파일을 둘 폴더").ToString(), Start, Picked))
			{
				return FReply::Handled();
			}
			FString Rel = FPaths::ConvertRelativePathToFull(Picked);
			FString SourceDir = FPaths::Combine(ProjectDir(), TEXT("Source/"));
			FPaths::NormalizeDirectoryName(Rel);
			if (!FPaths::MakePathRelativeTo(Rel, *SourceDir) || Rel.StartsWith(TEXT("..")))
			{
				FMessageDialog::Open(EAppMsgType::Ok, LOCTEXT("FolderOutside", "프로젝트 Source 폴더 안, C++ 모듈 안의 폴더를 고르세요."));
				return FReply::Handled();
			}
			TArray<FString> Parts;
			Rel.ParseIntoArray(Parts, TEXT("/"));
			if (Parts.IsEmpty() || !Edit->PublicPrivate.Contains(Parts[0]))
			{
				FMessageDialog::Open(EAppMsgType::Ok, LOCTEXT("FolderNoModule", "C++ 모듈(Build.cs가 있는 폴더) 안의 폴더를 고르세요."));
				return FReply::Handled();
			}
			Edit->Module = Parts[0];
			Parts.RemoveAt(0);
			// Public or Private in it splits; the module folder itself takes the module's own layout
			const bool bUnderSplit = !Parts.IsEmpty() && (Parts[0] == TEXT("Public") || Parts[0] == TEXT("Private"));
			Edit->bSplit = Parts.IsEmpty() ? Edit->PublicPrivate.FindRef(Edit->Module) : bUnderSplit;
			if (bUnderSplit)
			{
				Parts.RemoveAt(0);
			}
			Edit->Dir = Parts.IsEmpty() ? FString(TEXT(".")) : FString::Join(Parts, TEXT("/"));
			for (const TSharedPtr<FString>& M : Edit->Modules)
			{
				if (*M == Edit->Module && ModuleCombo.IsValid()) { ModuleCombo->SetSelectedItem(M); }
			}
			if (DirBox.IsValid()) { DirBox->SetText(FText::FromString(Edit->Dir)); }
			return FReply::Handled();
		};

		TSharedPtr<FString> Selected;
		for (const TSharedPtr<FString>& M : Edit->Modules)
		{
			if (*M == Edit->Module) { Selected = M; }
		}
		TSharedRef<SGridPanel> Grid = SNew(SGridPanel).FillColumn(1, 1.f);
		int32 Row = 0;
		Grid->AddSlot(0, Row)[Label(LOCTEXT("ClassName", "클래스 이름"))];
		Grid->AddSlot(1, Row++).Padding(2)
		[
			SNew(SEditableTextBox)
			.Text(FText::FromString(Edit->ClassName))
			.HintText(LOCTEXT("ClassHint", "비워 두면 블루프린트 이름으로 정합니다"))
			.ToolTipText(FText::Format(LOCTEXT("ClassTip", "생성할 C++ 클래스 이름입니다. 부모: {0}. 접두어({1})는 빠지면 붙입니다."), FText::FromString(Edit->Parent), FText::FromString(Edit->Prefix)))
			.OnTextChanged_Lambda([Edit, bFileEdited, &FileBox](const FText& T)
			{
				Edit->ClassName = T.ToString().TrimStartAndEnd();
				if (!*bFileEdited && FileBox.IsValid())
				{
					FileBox->SetText(FText::FromString(Edit->ClassName.IsEmpty() ? FString() : WithoutPrefix(Edit->ClassName, Edit->Prefix)));
					Edit->FileName.Empty();
				}
			})
		];
		Grid->AddSlot(0, Row)[Label(LOCTEXT("FileName", "파일 이름"))];
		Grid->AddSlot(1, Row++).Padding(2)
		[
			SAssignNew(FileBox, SEditableTextBox)
			.Text(FText::FromString(Edit->FileName.IsEmpty() ? (Edit->ClassName.IsEmpty() ? FString() : WithoutPrefix(Edit->ClassName, Edit->Prefix)) : Edit->FileName))
			.HintText(LOCTEXT("FileHint", "클래스 이름에서 접두어를 뺀 이름"))
			.ToolTipText(LOCTEXT("FileTip", "헤더(.h)와 소스(.cpp)의 파일 이름입니다. 확장자는 붙이지 않습니다."))
			.OnTextChanged_Lambda([Edit, bFileEdited](const FText& T)
			{
				const FString File = T.ToString().TrimStartAndEnd();
				const FString Auto = Edit->ClassName.IsEmpty() ? FString() : WithoutPrefix(Edit->ClassName, Edit->Prefix);
				*bFileEdited = File != Auto;
				Edit->FileName = *bFileEdited ? File : FString();
			})
		];
		Grid->AddSlot(0, Row)[Label(LOCTEXT("Module", "모듈"))];
		Grid->AddSlot(1, Row++).Padding(2)
		[
			SAssignNew(ModuleCombo, SComboBox<TSharedPtr<FString>>)
			.OptionsSource(&Edit->Modules)
			.InitiallySelectedItem(Selected)
			.IsEnabled(Edit->Modules.Num() > 0)
			.OnGenerateWidget_Lambda([](TSharedPtr<FString> M) { return SNew(STextBlock).Text(FText::FromString(*M)); })
			.OnSelectionChanged_Lambda([Edit](TSharedPtr<FString> M, ESelectInfo::Type)
			{
				if (M.IsValid() && *M != Edit->Module)
				{
					Edit->Module = *M;
					Edit->bSplit = Edit->PublicPrivate.FindRef(*M);
				}
			})
			[
				SNew(STextBlock).Text_Lambda([Edit]()
				{
					return Edit->Modules.IsEmpty() ? LOCTEXT("NoModule", "(C++ 모듈 없음: 전환할 때 만듭니다)") : FText::FromString(Edit->Module);
				})
			]
		];
		Grid->AddSlot(0, Row)[Label(LOCTEXT("Folder", "폴더"))];
		Grid->AddSlot(1, Row++).Padding(2)
		[
			SNew(SHorizontalBox)
			+ SHorizontalBox::Slot().FillWidth(1.f)
			[
				SAssignNew(DirBox, SEditableTextBox)
				.Text(FText::FromString(Edit->Dir))
				.ToolTipText(LOCTEXT("DirTip", "모듈 안의 폴더입니다 (Public/Private로 나누면 그 아래). 모듈 바로 아래는 . 으로 적습니다."))
				.OnTextChanged_Lambda([Edit](const FText& T)
				{
					FString Dir = T.ToString().TrimStartAndEnd().Replace(TEXT("\\"), TEXT("/"));
					while (Dir.StartsWith(TEXT("/"))) { Dir.RightChopInline(1); }
					while (Dir.EndsWith(TEXT("/"))) { Dir.LeftChopInline(1); }
					Edit->Dir = Dir.IsEmpty() ? FString(TEXT(".")) : Dir;
				})
			]
			+ SHorizontalBox::Slot().AutoWidth().Padding(4, 0, 0, 0)
			[
				SNew(SButton).Text(LOCTEXT("Browse", "찾아보기...")).ToolTipText(LOCTEXT("BrowseTip", "모듈 안의 폴더를 고릅니다. Public이나 Private 아래를 고르면 나누어 둡니다."))
				.OnClicked_Lambda(PickFolder)
			]
		];
		Grid->AddSlot(1, Row++).Padding(2)
		[
			SNew(SCheckBox)
			.IsChecked_Lambda([Edit]() { return Edit->bSplit ? ECheckBoxState::Checked : ECheckBoxState::Unchecked; })
			.OnCheckStateChanged_Lambda([Edit](ECheckBoxState State) { Edit->bSplit = State == ECheckBoxState::Checked; })
			.ToolTipText(LOCTEXT("SplitTip", "헤더는 모듈의 Public 폴더에, 소스는 Private 폴더에 둡니다."))
			[
				SNew(STextBlock).Text(LOCTEXT("Split", "Public/Private로 나누기"))
			]
		];
		Grid->AddSlot(0, Row)[Label(LOCTEXT("Files", "만들 파일"))];
		Grid->AddSlot(1, Row++).Padding(2, 6)
		[
			SNew(STextBlock).Text_Lambda(Paths).ColorAndOpacity(FSlateColor::UseSubduedForeground())
		];

		Window = SNew(SWindow)
			.Title(FText::Format(LOCTEXT("LayoutTitle", "C++로 전환: {0}"), FText::FromString(S.Name)))
			.SizingRule(ESizingRule::Autosized)
			.SupportsMinimize(false).SupportsMaximize(false)
			[
				SNew(SBorder).BorderImage(FAppStyle::GetBrush(TEXT("ToolPanel.GroupBorder"))).Padding(16)
				[
					SNew(SBox).MinDesiredWidth(560.f)
					[
						SNew(SVerticalBox)
						+ SVerticalBox::Slot().AutoHeight()[Grid]
						+ SVerticalBox::Slot().AutoHeight().Padding(0, 8, 0, 0)
						[
							SNew(STextBlock).Text_Lambda([Edit]() { return LayoutProblem(*Edit); })
							.ColorAndOpacity(FLinearColor(1.f, 0.35f, 0.3f))
							.Visibility_Lambda([Edit]() { return LayoutProblem(*Edit).IsEmpty() ? EVisibility::Collapsed : EVisibility::Visible; })
						]
						+ SVerticalBox::Slot().AutoHeight().Padding(0, 10, 0, 0)
						[
							SNew(STextBlock).AutoWrapText(true)
							.Text(LOCTEXT("RunInfo",
								"C++ 생성, 빌드, 블루프린트 전환, 전환 전후 동작 비교를 한 번에 합니다. 동작이 다르면 다르게 나온 함수와 이벤트를 "
								"블루프린트에 남기고 다시 시도해, 가장 같게 나온 결과로 끝냅니다.\n"
								"진행하는 동안 에디터를 닫았다가 끝나면 다시 열고 결과를 알려 드립니다. 저장하지 않은 변경은 먼저 저장할지 묻습니다."))
						]
						+ SVerticalBox::Slot().AutoHeight().HAlign(HAlign_Right).Padding(0, 14, 0, 0)
						[
							SNew(SHorizontalBox)
							+ SHorizontalBox::Slot().AutoWidth().Padding(0, 0, 8, 0)
							[
								SNew(SButton).ButtonStyle(&FAppStyle::Get(), TEXT("PrimaryButton"))
								.Text(LOCTEXT("Start", "전환"))
								.IsEnabled_Lambda([Edit]() { return LayoutProblem(*Edit).IsEmpty(); })
								.OnClicked_Lambda([bStart, &Window]() { *bStart = true; Window->RequestDestroyWindow(); return FReply::Handled(); })
							]
							+ SHorizontalBox::Slot().AutoWidth()
							[
								SNew(SButton).Text(LOCTEXT("Cancel", "취소"))
								.OnClicked_Lambda([&Window]() { Window->RequestDestroyWindow(); return FReply::Handled(); })
							]
						]
					]
				]
			];
		TSharedPtr<SWindow> Parent = FModuleManager::LoadModuleChecked<IMainFrameModule>(TEXT("MainFrame")).GetParentWindow();
		FSlateApplication::Get().AddModalWindow(Window.ToSharedRef(), Parent);
		if (*bStart)
		{
			L = *Edit;
		}
		return *bStart;
	}

	/** "C++로 전환": the settings window, then one task: convert run (generate, build, rebase, compare, again until it behaves the same). */
	void Migrate(TWeakObjectPtr<const UBlueprint> Weak, FState S)
	{
		const UBlueprint* Blueprint = Weak.Get();
		if (!Blueprint)
		{
			return;
		}
		FLayout Layout = ReadLayout(Blueprint, S);
		if (!AskLayout(S, Layout))
		{
			return;
		}
		SaveLayout(S, Layout);
		StartTask(LOCTEXT("MigrateTitle", "C++로 전환"), FText::GetEmpty(),
			{ { TEXT("convert"), TEXT("run"), S.Entry } },
			S.RunReport);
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
	 * Several Blueprints picked in the Content Browser: one editor task that runs convert run for each in turn (one that
	 * is not converted does not stop the others). Blueprints outside /Game, with nothing to move, or converted and
	 * changed since are skipped.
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
		for (const FState& S : Ready) { Steps.Add({ TEXT("convert"), TEXT("run"), S.Entry }); Names.Add(S.Name); }
		const FString Skip = Skipped.IsEmpty() ? FString() : TEXT("\n\n건너뜀:\n") + FString::Join(Skipped, TEXT("\n"));
		StartTask(LOCTEXT("MigrateManyTitle", "C++로 전환 (여러 블루프린트)"),
			FText::Format(LOCTEXT("MigrateManyConfirm",
				"블루프린트 {0}개를 C++로 전환합니다: {1}\n\n"
				"블루프린트마다 C++ 생성, 빌드, 전환, 전환 전후 동작 비교를 하고, 동작이 다르면 다르게 나온 부분을 블루프린트에 남겨 다시 시도합니다. "
				"위치와 이름은 블루프린트마다 저장한 설정(없으면 기본값)을 씁니다.\n"
				"진행하는 동안 에디터를 닫았다가 끝나면 다시 엽니다. 하나가 전환되지 않아도 나머지는 계속하고, 끝나면 블루프린트마다 결과를 알려 드립니다.{2}"),
				Ready.Num(), FText::FromString(FString::Join(Names, TEXT(", "))), FText::FromString(Skip)),
			Steps, Ready.Num() == 1 ? Ready[0].RunReport : FString());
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
			LOCTEXT("MigrateSelectedTip", "고른 블루프린트마다 C++ 생성, 빌드, 전환, 전환 전후 동작 비교를 동작이 같아질 때까지 하고 결과를 알려 줍니다. 진행하는 동안 에디터를 닫았다가 다시 엽니다.\n"
				"__dwookit.bat convert run"),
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

		const TWeakObjectPtr<const UBlueprint> Weak(Blueprint);
		Section.AddMenuEntry(TEXT("DwoConvertMigrate"),
			S.bRebased ? LOCTEXT("MigrateAgain", "C++로 다시 전환...") : LOCTEXT("Migrate", "C++로 전환..."),
			TipWith(LOCTEXT("MigrateTip", "클래스 이름, 파일 이름, 위치를 정하고 C++ 생성, 빌드, 전환, 전환 전후 동작 비교를 한 번에 합니다. "
				"동작이 다르면 다르게 나온 부분을 블루프린트에 남겨 다시 시도하고, 가장 같게 나온 결과를 알려 줍니다. 진행하는 동안 에디터를 닫았다가 다시 엽니다.\n"
				"__dwookit.bat convert run"), MigrateWhy),
			FSlateIcon(FAppStyle::GetAppStyleSetName(), TEXT("Icons.Convert")),
			FUIAction(FExecuteAction::CreateLambda([Weak, S]() { Migrate(Weak, S); }),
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
				Add(TEXT("Run"), LOCTEXT("RunReport", "전환 결과"), S.RunReport);
				Add(TEXT("Native"), LOCTEXT("NativeReport", "C++ 생성 보고서"), S.NativeReport);
				Add(TEXT("Rebase"), LOCTEXT("RebaseReport", "전환 값 비교"), S.RebaseReport);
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
		// convert run says in one line how it ended (converted, behaves the same or how many values differ, or why not);
		// several Blueprints: how many were converted and which were not (each one's line is in the report)
		FString Summary;
		if (Result->TryGetStringField(TEXT("summary"), Summary) && !Summary.IsEmpty())
		{
			Info.SubText = FText::FromString(Summary);
		}
		else if (Report.EndsWith(TEXT(".run.md")))
		{
			if (TSharedPtr<FJsonObject> Run = ReadJson(Report.LeftChop(3) + TEXT(".json")))
			{
				Info.SubText = FText::FromString(Run->GetStringField(TEXT("summary")));
			}
		}
		// the editor takes a while to open again and the user may be looking elsewhere: the result stays until closed
		Info.bFireAndForget = false;
		Info.bUseSuccessFailIcons = true;
		Info.ButtonDetails.Add(FNotificationButtonInfo(LOCTEXT("CloseResult", "닫기"), FText(),
			FSimpleDelegate::CreateLambda([]() { if (TSharedPtr<SNotificationItem> Shown = ResultItem.Pin()) { Shown->ExpireAndFadeout(); } }),
			bOk ? SNotificationItem::CS_Success : SNotificationItem::CS_Fail));
		const FString Open = FPaths::FileExists(Report) && (bOk || Report.EndsWith(TEXT(".md"))) ? Report : Log;
		if (!Open.IsEmpty())
		{
			Info.Hyperlink = FSimpleDelegate::CreateLambda([Open]() { OpenFile(Open); });
			Info.HyperlinkText = Open == Report ? LOCTEXT("OpenReport", "보고서 열기") : LOCTEXT("OpenLog", "기록 열기");
		}
		if (TSharedPtr<SNotificationItem> Item = FSlateNotificationManager::Get().AddNotification(Info))
		{
			Item->SetCompletionState(bOk ? SNotificationItem::CS_Success : SNotificationItem::CS_Fail);
			ResultItem = Item;
		}
	}

	void ShowLastResultSoon(float Delay)
	{
		ResultTicker = FTSTicker::GetCoreTicker().AddTicker(FTickerDelegate::CreateLambda([](float)
		{
			ShowLastResult();
			return false;
		}), Delay);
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
		// the result of a task that ran while the editor was closed: shown once the editor's window is up (menus are
		// registered while it still loads, and a notification then is gone before anyone sees it)
		IMainFrameModule& MainFrame = FModuleManager::LoadModuleChecked<IMainFrameModule>(TEXT("MainFrame"));
		if (MainFrame.IsWindowInitialized())
		{
			ShowLastResultSoon(2.f);
		}
		else
		{
			MainFrameHandle = MainFrame.OnMainFrameCreationFinished().AddLambda([](TSharedPtr<SWindow>, bool) { ShowLastResultSoon(3.f); });
		}
	}
}

void Register()
{
	StartupHandle = UToolMenus::RegisterStartupCallback(FSimpleMulticastDelegate::FDelegate::CreateStatic(&RegisterMenus));
}

void Unregister()
{
	FTSTicker::GetCoreTicker().RemoveTicker(ResultTicker);
	if (IMainFrameModule* MainFrame = FModuleManager::GetModulePtr<IMainFrameModule>(TEXT("MainFrame")))
	{
		MainFrame->OnMainFrameCreationFinished().Remove(MainFrameHandle);
	}
	if (UObjectInitialized() && UToolMenus::TryGet())
	{
		UToolMenus::UnRegisterStartupCallback(StartupHandle);
		UToolMenus::UnregisterOwner(&OwnerToken);
	}
}
}

#undef LOCTEXT_NAMESPACE

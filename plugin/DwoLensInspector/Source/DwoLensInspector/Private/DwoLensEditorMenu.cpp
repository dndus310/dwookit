// DwoLens's section of the "dwookit" menu in the Blueprint editors (see DwoLensEditorMenu.h).

#include "DwoLensEditorMenu.h"
#include "DwoLensBlueprintExport.h"

#include "Async/Async.h"
#include "BlueprintEditorContext.h"
#include "Dom/JsonObject.h"
#include "Engine/Blueprint.h"
#include "FileHelpers.h"
#include "Framework/Notifications/NotificationManager.h"
#include "HAL/FileManager.h"
#include "HAL/PlatformApplicationMisc.h"
#include "HAL/PlatformProcess.h"
#include "Misc/FileHelper.h"
#include "Misc/MessageDialog.h"
#include "Misc/PackageName.h"
#include "Misc/Paths.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"
#include "Styling/AppStyle.h"
#include "ToolMenus.h"
#include "Toolkits/AssetEditorToolkitMenuContext.h"
#include "Widgets/Notifications/SNotificationList.h"
#include "Widgets/Text/STextBlock.h"

#define LOCTEXT_NAMESPACE "DwoLensMenu"

DEFINE_LOG_CATEGORY_STATIC(LogDwoLensMenu, Log, All);

namespace DwoLensInspector::Menu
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
	FDelegateHandle StartupHandle;
	bool bExporting = false;

	FString ProjectDir() { return FPaths::ConvertRelativePathToFull(FPaths::ProjectDir()); }
	FString DwookitBat() { return FPaths::Combine(ProjectDir(), TEXT("__dwookit.bat")); }
	FString BpDir() { return FPaths::Combine(ProjectDir(), TEXT("__dwookit/blueprints")); }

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

	/** What DwoLens's result files say about one Blueprint. */
	struct FState
	{
		FString Name, Entry;     // asset name, /Game/... package path
		bool bConnected = false; // __dwookit.bat next to the .uproject
		bool bInGame = false;    // under /Game (what bp export covers)
		bool bExported = false;  // __dwookit/blueprints/<package>/<Name>.json
		bool bChanged = false;   // the .uasset changed after that export
		bool bDirty = false;     // unsaved changes in this editor
		bool bFacts = false;     // facts.json (what ctx answers from)
		FDateTime ExportedAt;
		FString Json, Markdown, Index;
	};

	FState ReadState(const UBlueprint* Blueprint)
	{
		FState S;
		S.Name = Blueprint->GetName();
		S.Entry = Blueprint->GetPackage()->GetName();
		S.bConnected = FPaths::FileExists(DwookitBat());
		S.bInGame = S.Entry.StartsWith(TEXT("/Game/"));
		S.bDirty = Blueprint->GetPackage()->IsDirty();
		const FString Dir = FPaths::Combine(BpDir(), S.Entry.RightChop(1));
		S.Json = FPaths::Combine(Dir, S.Name + TEXT(".json"));
		S.Markdown = FPaths::Combine(Dir, S.Name + TEXT(".md"));
		S.Index = FPaths::Combine(BpDir(), TEXT("index.md"));
		S.bFacts = FPaths::FileExists(FPaths::Combine(BpDir(), TEXT("facts.json")));
		if (const TSharedPtr<FJsonObject> Export = ReadJson(S.Json))
		{
			S.bExported = true;
			FDateTime::ParseIso8601(*Export->GetStringField(TEXT("exportedAtUtc")), S.ExportedAt);
			// the same test as lens_bp.py source_changed: the file's time or size is not the exported one
			const TSharedPtr<FJsonObject>* Source = nullptr;
			FString AssetFile;
			if (Export->TryGetObjectField(TEXT("source"), Source)
				&& FPackageName::TryConvertLongPackageNameToFilename(S.Entry, AssetFile, FPackageName::GetAssetPackageExtension()))
			{
				FDateTime Modified;
				FDateTime::ParseIso8601(*(*Source)->GetStringField(TEXT("modifiedUtc")), Modified);
				const FDateTime Now = IFileManager::Get().GetTimeStamp(*AssetFile);
				const int64 Bytes = IFileManager::Get().FileSize(*AssetFile);
				S.bChanged = FMath::Abs((Now - Modified).GetTotalSeconds()) > 2.0 || Bytes != (int64)(*Source)->GetNumberField(TEXT("bytes"));
			}
		}
		return S;
	}

	FText StateText(const FState& S)
	{
		if (!S.bConnected)
		{
			return LOCTEXT("NotConnected", "이 프로젝트는 dwookit에 연결되지 않았습니다");
		}
		if (!S.bInGame)
		{
			return LOCTEXT("NotGame", "프로젝트 Content 폴더의 블루프린트만 내보냅니다");
		}
		const FText Unsaved = S.bDirty ? LOCTEXT("Unsaved", " · 저장 안 한 변경 있음") : FText::GetEmpty();
		if (!S.bExported)
		{
			return FText::Format(LOCTEXT("NotExported", "아직 내보내지 않음{0}"), Unsaved);
		}
		const FText When = FText::AsDateTime(S.ExportedAt, EDateTimeStyle::Short, EDateTimeStyle::Short);
		return S.bChanged
			? FText::Format(LOCTEXT("Changed", "{0}에 내보낸 뒤 바뀜 · 다시 내보내기 필요{1}"), When, Unsaved)
			: FText::Format(LOCTEXT("Current", "{0}에 내보냄 · 최신{1}"), When, Unsaved);
	}

	/** A menu entry's tooltip, with the reason it is disabled when it is. */
	FText TipWith(const FText& Tip, const FText& Blocked)
	{
		return Blocked.IsEmpty() ? Tip : FText::Format(LOCTEXT("TipBlocked", "지금 쓸 수 없음: {0}\n\n{1}"), Blocked, Tip);
	}

	void Notify(const FText& Text, bool bOk, const FString& OpenFile = FString())
	{
		FNotificationInfo Info(Text);
		Info.bFireAndForget = true;
		Info.ExpireDuration = bOk ? 5.f : 12.f;
		Info.bUseSuccessFailIcons = true;
		if (!OpenFile.IsEmpty())
		{
			Info.Hyperlink = FSimpleDelegate::CreateLambda([OpenFile]() { FPlatformProcess::LaunchFileInDefaultExternalApplication(*OpenFile); });
			Info.HyperlinkText = bOk ? LOCTEXT("Open", "열기") : LOCTEXT("OpenLog", "기록 열기");
		}
		if (TSharedPtr<SNotificationItem> Item = FSlateNotificationManager::Get().AddNotification(Info))
		{
			Item->SetCompletionState(bOk ? SNotificationItem::CS_Success : SNotificationItem::CS_Fail);
		}
	}

	/** Runs '__dwookit.bat <Args>' without a window on a worker thread; Done gets the exit code and output on the game thread. */
	void RunDwookit(const FString& Args, TFunction<void(int32, const FString&)> Done)
	{
		const FString Command = FString::Printf(TEXT("/c \"\"%s\" %s\""), *DwookitBat(), *Args);
		const FString Dir = ProjectDir();
		Async(EAsyncExecution::Thread, [Command, Dir, Done = MoveTemp(Done)]()
		{
			int32 Code = -1;
			FString Out, Err;
			FPlatformProcess::ExecProcess(TEXT("cmd.exe"), *Command, &Code, &Out, &Err, *Dir);
			AsyncTask(ENamedThreads::GameThread, [Code, Text = Out + Err, Done]() { Done(Code, Text); });
		});
	}

	FString SaveLog(const FString& Name, const FString& Text)
	{
		const FString File = FPaths::Combine(ProjectDir(), TEXT("__dwookit/data/logs"), Name);
		FFileHelper::SaveStringToFile(Text, *File, FFileHelper::EEncodingOptions::ForceUTF8WithoutBOM);
		return File;
	}

	/**
	 * Exports this Blueprint (as saved) here, into a scratch folder, then 'bp refresh --from' brings it into
	 * __dwookit/blueprints (tracking it if needed) and rewrites the pseudocode, facts and the agent guide.
	 */
	void ExportNow(UBlueprint* Blueprint)
	{
		if (bExporting)
		{
			return;
		}
		UPackage* Package = Blueprint->GetPackage();
		if (Package->IsDirty())
		{
			if (FMessageDialog::Open(EAppMsgType::OkCancel,
				LOCTEXT("SaveFirst", "내보내기는 저장된 블루프린트를 읽습니다. 저장하고 내보낼까요?")) != EAppReturnType::Ok
				|| !UEditorLoadingAndSavingUtils::SavePackages({ Package }, true))
			{
				return;
			}
		}
		const FString Scratch = FPaths::ConvertRelativePathToFull(FPaths::Combine(FPaths::ProjectSavedDir(), TEXT("dwookit/lens-export")));
		IFileManager::Get().DeleteDirectory(*Scratch, false, true);
		IFileManager::Get().MakeDirectory(*Scratch, true);
		const FString List = FPaths::Combine(Scratch, TEXT("list.txt"));
		FFileHelper::SaveStringToFile(Package->GetName() + TEXT("\n"), *List);
		const FString Out = FPaths::Combine(Scratch, TEXT("out"));
		if (ExportTrackedBlueprints(List, Out) != 0)
		{
			Notify(FText::Format(LOCTEXT("ExportFailed", "{0}을(를) 내보내지 못했습니다 (출력 로그 참고)"), FText::FromString(Blueprint->GetName())), false);
			return;
		}
		bExporting = true;
		const FString Name = Blueprint->GetName();
		const FString Markdown = FPaths::Combine(BpDir(), Package->GetName().RightChop(1), Name + TEXT(".md"));
		Notify(FText::Format(LOCTEXT("Exporting", "{0} 내보냄 · 의사 코드와 맥락을 다시 쓰는 중..."), FText::FromString(Name)), true);
		RunDwookit(FString::Printf(TEXT("bp refresh --from \"%s\""), *Out), [Name, Markdown](int32 Code, const FString& Text)
		{
			bExporting = false;
			UE_LOG(LogDwoLensMenu, Log, TEXT("bp refresh (%d):\n%s"), Code, *Text);
			if (Code == 0)
			{
				Notify(FText::Format(LOCTEXT("Exported", "{0}: 의사 코드와 AI 맥락을 새로 썼습니다"), FText::FromString(Name)), true, Markdown);
			}
			else
			{
				Notify(FText::Format(LOCTEXT("RefreshFailed", "{0}: 의사 코드를 다시 쓰지 못했습니다"), FText::FromString(Name)), false, SaveLog(TEXT("bp-refresh-editor.log"), Text));
			}
		});
	}

	void CopyContext(FString Name)
	{
		RunDwookit(FString::Printf(TEXT("ctx bp %s"), *Name), [Name](int32 Code, const FString& Text)
		{
			if (Code != 0)
			{
				Notify(FText::Format(LOCTEXT("CtxFailed", "{0}의 맥락을 읽지 못했습니다"), FText::FromString(Name)), false, SaveLog(TEXT("ctx-editor.log"), Text));
				return;
			}
			FPlatformApplicationMisc::ClipboardCopy(*Text.TrimStartAndEnd());
			Notify(FText::Format(LOCTEXT("CtxCopied", "{0}의 AI 맥락을 클립보드에 복사했습니다"), FText::FromString(Name)), true);
		});
	}

	UBlueprint* EditedBlueprint(const UToolMenu* Menu)
	{
		if (!Menu)
		{
			return nullptr;
		}
		if (const UBlueprintEditorToolMenuContext* Context = Menu->FindContext<UBlueprintEditorToolMenuContext>())
		{
			if (UBlueprint* Blueprint = Context->GetBlueprintObj())
			{
				return Blueprint;
			}
		}
		if (const UAssetEditorToolkitMenuContext* Context = Menu->FindContext<UAssetEditorToolkitMenuContext>())
		{
			for (UObject* Object : Context->GetEditingObjects())
			{
				if (UBlueprint* Blueprint = Cast<UBlueprint>(Object))
				{
					return Blueprint;
				}
			}
		}
		return nullptr;
	}

	void FillSection(UToolMenu* Menu)
	{
		UBlueprint* Blueprint = EditedBlueprint(Menu);
		if (!Blueprint)
		{
			UE_LOG(LogDwoLensMenu, Verbose, TEXT("%s: no Blueprint in the menu context"), *Menu->GetMenuName().ToString());
			return;
		}
		const FState S = ReadState(Blueprint);
		UE_LOG(LogDwoLensMenu, Verbose, TEXT("%s: %s"), *S.Entry, *StateText(S).ToString());
		const bool bCanRun = S.bConnected && S.bInGame;
		TWeakObjectPtr<UBlueprint> Weak(Blueprint);
		// why an entry is disabled, for its tooltip (empty: it can run)
		const FText ExportWhy = !S.bConnected ? LOCTEXT("BlockNotConnected", "프로젝트 폴더에 __dwookit.bat이 없습니다. dwookit에서 이 프로젝트를 연결하세요.")
			: !S.bInGame ? LOCTEXT("BlockNotGame", "프로젝트 Content 폴더의 블루프린트만 내보냅니다.")
			: bExporting ? LOCTEXT("BlockExporting", "내보내는 중입니다.") : FText::GetEmpty();
		const FText NotExported = LOCTEXT("BlockNotExported", "아직 내보내지 않았습니다. 먼저 '지금 내보내기'를 실행하세요.");
		const FText NeedsExport = !S.bConnected ? ExportWhy : !S.bExported || !S.bFacts ? NotExported : FText::GetEmpty();
		const FText NeedsMarkdown = FPaths::FileExists(S.Markdown) ? FText::GetEmpty() : NotExported;
		const FText NeedsIndex = FPaths::FileExists(S.Index) ? FText::GetEmpty() : NotExported;

		FToolMenuSection& Section = Menu->AddSection(TEXT("DwoLens"), LOCTEXT("Section", "블루프린트 맥락 (DwoLens)"));
		Section.AddEntry(FToolMenuEntry::InitWidget(TEXT("DwoLensState"),
			SNew(STextBlock).Text(StateText(S)).ColorAndOpacity(FSlateColor::UseSubduedForeground()), FText::GetEmpty(), false, false));

		Section.AddMenuEntry(TEXT("DwoLensExport"),
			LOCTEXT("Export", "지금 내보내기"),
			TipWith(LOCTEXT("ExportTip", "이 블루프린트를 에디터 안에서 내보내고(저장된 상태), 의사 코드·참조·AI 안내를 다시 씁니다. 처음이면 추적 목록에 더합니다. 블루프린트는 바꾸지 않습니다.\n"
				"__dwookit.bat bp refresh (에디터를 닫고는 bp export)"), ExportWhy),
			FSlateIcon(FAppStyle::GetAppStyleSetName(), TEXT("Icons.Refresh")),
			FUIAction(FExecuteAction::CreateLambda([Weak]() { if (UBlueprint* B = Weak.Get()) { ExportNow(B); } }),
				FCanExecuteAction::CreateLambda([bCanRun]() { return bCanRun && !bExporting; })));

		Section.AddMenuEntry(TEXT("DwoLensCopyContext"),
			LOCTEXT("CopyContext", "AI 맥락 복사"),
			TipWith(LOCTEXT("CopyContextTip", "이 블루프린트의 파일, 이벤트·함수별 부분 파일, 내보낸 뒤 바뀌었는지, C++ 전환 범위를 몇 줄로 클립보드에 복사합니다. AI에게 붙여 넣으면 원본을 열지 않고 필요한 부분만 읽습니다.\n"
				"__dwookit.bat ctx bp <이름>"), NeedsExport),
			FSlateIcon(FAppStyle::GetAppStyleSetName(), TEXT("GenericCommands.Copy")),
			FUIAction(FExecuteAction::CreateLambda([Name = S.Name]() { CopyContext(Name); }),
				FCanExecuteAction::CreateLambda([S]() { return S.bConnected && S.bFacts && S.bExported; })));

		Section.AddMenuEntry(TEXT("DwoLensOpenMarkdown"),
			LOCTEXT("OpenMarkdown", "의사 코드 열기"),
			TipWith(LOCTEXT("OpenMarkdownTip", "이 블루프린트의 의사 코드(.md)를 엽니다. 큰 블루프린트는 개요와 부분(parts) 목록입니다."), NeedsMarkdown),
			FSlateIcon(),
			FUIAction(FExecuteAction::CreateLambda([File = S.Markdown]() { FPlatformProcess::LaunchFileInDefaultExternalApplication(*File); }),
				FCanExecuteAction::CreateLambda([File = S.Markdown]() { return FPaths::FileExists(File); })));

		Section.AddMenuEntry(TEXT("DwoLensOpenIndex"),
			LOCTEXT("OpenIndex", "블루프린트 목록 열기"),
			TipWith(LOCTEXT("OpenIndexTip", "추적하는 블루프린트 전체의 목록(index.md)을 엽니다: 종류, 부모, 크기, 부분 수, C++ 전환 범위, 내보낸 뒤 바뀌었는지."), NeedsIndex),
			FSlateIcon(),
			FUIAction(FExecuteAction::CreateLambda([File = S.Index]() { FPlatformProcess::LaunchFileInDefaultExternalApplication(*File); }),
				FCanExecuteAction::CreateLambda([File = S.Index]() { return FPaths::FileExists(File); })));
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
				Section.AddEntry(FToolMenuEntry::InitComboButton(ComboEntry, FUIAction(),
					FNewToolMenuChoice(),   // no generator: the toolbar opens the registered menu "<toolbar>.Dwookit" (a generator would replace it)
					LOCTEXT("Combo", "dwookit"),
					LOCTEXT("ComboTip", "설치된 dwookit 도구의 기능을 이 블루프린트에 실행합니다."),
					FSlateIcon(FAppStyle::GetAppStyleSetName(), TEXT("Icons.Toolbar.Settings"))));
			}
			// the combo's menu is registered by whichever tool comes first; every tool adds its section to it
			const FName ContentName(FString(Name) + TEXT(".") + ComboEntry.ToString());
			UToolMenu* Content = UToolMenus::Get()->IsMenuRegistered(ContentName)
				? UToolMenus::Get()->ExtendMenu(ContentName)
				: UToolMenus::Get()->RegisterMenu(ContentName, NAME_None, EMultiBoxType::Menu, false);
			// DwoLens reads; listed first
			FToolMenuInsert First(NAME_None, EToolMenuInsertType::First);
			Content->AddDynamicSection(TEXT("DwoLensDynamic"), FNewToolMenuDelegate::CreateStatic(&FillSection), First);
		}
	}
}

void Register()
{
	StartupHandle = UToolMenus::RegisterStartupCallback(FSimpleMulticastDelegate::FDelegate::CreateStatic(&RegisterMenus));
}

void Unregister()
{
	if (UObjectInitialized() && UToolMenus::TryGet())
	{
		UToolMenus::UnRegisterStartupCallback(StartupHandle);
		UToolMenus::UnregisterOwner(&OwnerToken);
	}
}
}

#undef LOCTEXT_NAMESPACE

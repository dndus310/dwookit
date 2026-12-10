// DwoAssist's section of the shared "dwookit" menu in the Blueprint editors and its Content Browser entries.
// Formatting and checking run in this editor (Blueprint Assist needs open graph tabs), not as an editor task.

#include "BlueprintEditorContext.h"
#include "ContentBrowserMenuContexts.h"
#include "DwoAssistJob.h"
#include "DwoAssistReport.h"
#include "Engine/Blueprint.h"
#include "Framework/Notifications/NotificationManager.h"
#include "HAL/IConsoleManager.h"
#include "HAL/PlatformProcess.h"
#include "Misc/CommandLine.h"
#include "Misc/Parse.h"
#include "Misc/CoreDelegates.h"
#include "Containers/Ticker.h"
#include "Misc/MessageDialog.h"
#include "Misc/Paths.h"
#include "Modules/ModuleManager.h"
#include "Styling/AppStyle.h"
#include "ToolMenus.h"
#include "AssetRegistry/IAssetRegistry.h"
#include "AssetRegistry/ARFilter.h"
#include "Toolkits/AssetEditorToolkitMenuContext.h"
#include "Widgets/Notifications/SNotificationList.h"

#define LOCTEXT_NAMESPACE "DwoAssist"

namespace DwoAssist::Menu
{
	namespace
	{
		// the shared "dwookit" combo button (same names in every dwookit tool that adds to it)
		const FName ToolbarSection(TEXT("Dwookit"));
		const FName ComboEntry(TEXT("Dwookit"));
		const TCHAR* Toolbars[] = {
			TEXT("AssetEditor.BlueprintEditor.ToolBar"),
			TEXT("AssetEditor.WidgetBlueprintEditor.ToolBar"),
		};
		int32 OwnerToken = 0;
		FDelegateHandle StartupHandle;

		void Notify(EMode Mode, const TArray<FGraphResult>& Results)
		{
			const FString Md = Report::Write(Mode, Results);
			FNotificationInfo Info(FText::Format(LOCTEXT("Done", "DwoAssist: {0}"), Report::Summary(Mode, Results)));
			Info.bFireAndForget = true;
			Info.ExpireDuration = 15.f;
			Info.Hyperlink = FSimpleDelegate::CreateLambda([Md]() { FPlatformProcess::LaunchFileInDefaultExternalApplication(*Md); });
			Info.HyperlinkText = LOCTEXT("OpenReport", "보고서 열기");
			FSlateNotificationManager::Get().AddNotification(Info);
		}

		void Run(const TArray<UBlueprint*>& Blueprints, EMode Mode)
		{
			if (FJob::IsRunning())
			{
				FMessageDialog::Open(EAppMsgType::Ok, LOCTEXT("Busy", "DwoAssist가 다른 정리를 하고 있습니다. 끝난 뒤 다시 하세요."));
				return;
			}
			if (Mode == EMode::Format && Blueprints.Num() > 1 &&
				FMessageDialog::Open(EAppMsgType::OkCancel, FText::Format(LOCTEXT("ConfirmMany",
					"블루프린트 {0}개의 모든 그래프를 Blueprint Assist로 정리하고 저장합니다. 그래프마다 편집기 탭이 잠깐 열립니다."), Blueprints.Num())) != EAppReturnType::Ok)
			{
				return;
			}
			FJob::Start(Blueprints, Mode, &Notify);
		}

		const UBlueprint* EditedBlueprint(const UToolMenu* Menu)
		{
			if (const UBlueprintEditorToolMenuContext* Context = Menu ? Menu->FindContext<UBlueprintEditorToolMenuContext>() : nullptr)
			{
				return Context->GetBlueprintObj();
			}
			if (const UAssetEditorToolkitMenuContext* Context = Menu ? Menu->FindContext<UAssetEditorToolkitMenuContext>() : nullptr)
			{
				for (UObject* Object : Context->GetEditingObjects())
				{
					if (const UBlueprint* Blueprint = Cast<UBlueprint>(Object)) { return Blueprint; }
				}
			}
			return nullptr;
		}

		void FillSection(UToolMenu* Menu)
		{
			UBlueprint* Blueprint = const_cast<UBlueprint*>(EditedBlueprint(Menu));
			if (!Blueprint)
			{
				return;
			}
			TWeakObjectPtr<UBlueprint> Weak(Blueprint);
			FToolMenuSection& Section = Menu->AddSection(TEXT("DwoAssist"), LOCTEXT("Section", "그래프 정리 (DwoAssist)"));
			Section.AddMenuEntry(TEXT("DwoAssistFormat"), LOCTEXT("Format", "모든 그래프 정리"),
				LOCTEXT("FormatTip", "이벤트 그래프, 함수, 매크로를 하나씩 열어 Blueprint Assist로 정리하고 저장합니다.\n결과: __dwookit/data/assist/format-<시각>.md"),
				FSlateIcon(FAppStyle::GetAppStyleSetName(), TEXT("Icons.Layout")),
				FUIAction(FExecuteAction::CreateLambda([Weak]() { if (Weak.IsValid()) { Run({ Weak.Get() }, EMode::Format); } }),
					FCanExecuteAction::CreateLambda([]() { return !FJob::IsRunning(); })));
			Section.AddMenuEntry(TEXT("DwoAssistCheck"), LOCTEXT("Check", "정리 검사 (바꾸지 않음)"),
				LOCTEXT("CheckTip", "그래프마다 정리했을 때 노드가 얼마나 움직이는지 재고 되돌립니다. 정리 안 된 그래프를 찾습니다.\n결과: __dwookit/data/assist/check-<시각>.md"),
				FSlateIcon(FAppStyle::GetAppStyleSetName(), TEXT("Icons.Search")),
				FUIAction(FExecuteAction::CreateLambda([Weak]() { if (Weak.IsValid()) { Run({ Weak.Get() }, EMode::Check); } }),
					FCanExecuteAction::CreateLambda([]() { return !FJob::IsRunning(); })));
		}

		void FillAssetEntries(FToolMenuSection& Section)
		{
			const UContentBrowserAssetContextMenuContext* Context = Section.FindContext<UContentBrowserAssetContextMenuContext>();
			if (!Context || Context->SelectedAssets.IsEmpty())
			{
				return;
			}
			TArray<FAssetData> Assets = Context->SelectedAssets;
			auto Load = [Assets]()
			{
				TArray<UBlueprint*> Out;
				for (const FAssetData& Asset : Assets)
				{
					if (UBlueprint* Blueprint = Cast<UBlueprint>(Asset.GetAsset())) { Out.Add(Blueprint); }   // loaded on the click
				}
				return Out;
			};
			Section.AddSubMenu(TEXT("DwoAssist"), LOCTEXT("SubMenu", "그래프 정리 (DwoAssist)"),
				LOCTEXT("SubMenuTip", "고른 블루프린트의 그래프를 Blueprint Assist로 정리하거나, 정리 안 된 그래프를 찾습니다."),
				FNewToolMenuDelegate::CreateLambda([Load](UToolMenu* Sub)
				{
					FToolMenuSection& S = Sub->AddSection(TEXT("DwoAssist"));
					S.AddMenuEntry(TEXT("Format"), LOCTEXT("FormatSelected", "모든 그래프 정리 (저장)"),
						LOCTEXT("FormatSelectedTip", "블루프린트마다 그래프를 열어 정리하고 저장한 뒤 닫습니다."), FSlateIcon(),
						FUIAction(FExecuteAction::CreateLambda([Load]() { Run(Load(), EMode::Format); })));
					S.AddMenuEntry(TEXT("Check"), LOCTEXT("CheckSelected", "정리 검사 (바꾸지 않음)"),
						LOCTEXT("CheckSelectedTip", "정리하면 노드가 움직이는 그래프를 찾아 보고서로 씁니다. 블루프린트는 바뀌지 않습니다."), FSlateIcon(),
						FUIAction(FExecuteAction::CreateLambda([Load]() { Run(Load(), EMode::Check); })));
				}),
				false, FSlateIcon(FAppStyle::GetAppStyleSetName(), TEXT("Icons.Layout")));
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
					Section.AddEntry(FToolMenuEntry::InitComboButton(ComboEntry, FUIAction(), FNewToolMenuChoice(),
						LOCTEXT("Combo", "dwookit"), LOCTEXT("ComboTip", "설치된 dwookit 도구의 기능을 이 블루프린트에 실행합니다."),
						FSlateIcon(FAppStyle::GetAppStyleSetName(), TEXT("Icons.Toolbar.Settings"))));
				}
				const FName ContentName(FString(Name) + TEXT(".") + ComboEntry.ToString());
				UToolMenu* Content = UToolMenus::Get()->IsMenuRegistered(ContentName)
					? UToolMenus::Get()->ExtendMenu(ContentName)
					: UToolMenus::Get()->RegisterMenu(ContentName, NAME_None, EMultiBoxType::Menu, false);
				Content->AddDynamicSection(TEXT("DwoAssistDynamic"), FNewToolMenuDelegate::CreateStatic(&FillSection));
			}
			if (UToolMenu* Assets = UToolMenus::Get()->ExtendMenu(TEXT("ContentBrowser.AssetContextMenu.Blueprint")))
			{
				Assets->FindOrAddSection(TEXT("GetAssetActions")).AddDynamicEntry(TEXT("DwoAssistSelected"),
					FNewToolMenuSectionDelegate::CreateStatic(&FillAssetEntries));
			}
		}

		// Console commands (editor Output Log, or -ExecCmds): the same runs as the menus, for scripts and agents.
		//   DwoAssist.Format /Game/Path/BP_A /Game/Path/BP_B    DwoAssist.Check /Game/Path   (a folder: every Blueprint in it)
		// -DwoAssistQuit on the command line closes the editor when the run is done (unattended checks).
		TArray<UBlueprint*> LoadFromArgs(const TArray<FString>& Args)
		{
			TArray<UBlueprint*> Out;
			for (const FString& Arg : Args)
			{
				if (UBlueprint* One = LoadObject<UBlueprint>(nullptr, *Arg, nullptr, LOAD_NoWarn | LOAD_Quiet))
				{
					Out.AddUnique(One);
					continue;
				}
				TArray<FAssetData> Found;
				FARFilter Filter;
				Filter.PackagePaths.Add(FName(*Arg));
				Filter.bRecursivePaths = true;
				Filter.ClassPaths.Add(UBlueprint::StaticClass()->GetClassPathName());
				Filter.bRecursiveClasses = true;
				IAssetRegistry::GetChecked().GetAssets(Filter, Found);
				for (const FAssetData& Asset : Found)
				{
					if (UBlueprint* Blueprint = Cast<UBlueprint>(Asset.GetAsset())) { Out.AddUnique(Blueprint); }
				}
			}
			return Out;
		}

		void RunFromConsole(const TArray<FString>& Args, EMode Mode)
		{
			const TArray<UBlueprint*> Blueprints = LoadFromArgs(Args);
			UE_LOG(LogTemp, Display, TEXT("DwoAssist: %s %d Blueprint(s)"), Mode == EMode::Format ? TEXT("format") : TEXT("check"), Blueprints.Num());
			if (FJob::IsRunning())
			{
				UE_LOG(LogTemp, Warning, TEXT("DwoAssist: another run is in progress"));
				return;
			}
			const bool bQuit = FParse::Param(FCommandLine::Get(), TEXT("DwoAssistQuit"));
			FJob::Start(Blueprints, Mode, [bQuit](EMode M, const TArray<FGraphResult>& Results)
			{
				const FString Md = Report::Write(M, Results);
				UE_LOG(LogTemp, Display, TEXT("DwoAssist: %s. Report: %s"), *Report::Summary(M, Results).ToString(), *Md);
				if (bQuit)
				{
					FTSTicker::GetCoreTicker().AddTicker(FTickerDelegate::CreateLambda([](float) { RequestEngineExit(TEXT("DwoAssist run done")); return false; }), 1.0f);
				}
			});
		}

		TArray<IConsoleObject*> Commands;
	}

	void Register()
	{
		StartupHandle = UToolMenus::RegisterStartupCallback(FSimpleMulticastDelegate::FDelegate::CreateStatic(&RegisterMenus));
		Commands.Add(IConsoleManager::Get().RegisterConsoleCommand(TEXT("DwoAssist.Format"),
			TEXT("Formats every graph of the given Blueprints (paths or folders) with Blueprint Assist and saves them."),
			FConsoleCommandWithArgsDelegate::CreateLambda([](const TArray<FString>& Args) { RunFromConsole(Args, EMode::Format); })));
		Commands.Add(IConsoleManager::Get().RegisterConsoleCommand(TEXT("DwoAssist.Check"),
			TEXT("Reports which graphs of the given Blueprints (paths or folders) are not formatted; changes nothing."),
			FConsoleCommandWithArgsDelegate::CreateLambda([](const TArray<FString>& Args) { RunFromConsole(Args, EMode::Check); })));
	}

	void Unregister()
	{
		for (IConsoleObject* Command : Commands) { IConsoleManager::Get().UnregisterConsoleObject(Command); }
		Commands.Reset();
		if (UObjectInitialized() && UToolMenus::TryGet())
		{
			UToolMenus::UnRegisterStartupCallback(StartupHandle);
			UToolMenus::UnregisterOwner(&OwnerToken);
		}
	}
}

#undef LOCTEXT_NAMESPACE

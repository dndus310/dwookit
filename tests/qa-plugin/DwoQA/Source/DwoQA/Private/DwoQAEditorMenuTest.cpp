// dwookit's own QA: the "dwookit" menu of the Blueprint editors without a mouse. Opens a Blueprint's editor,
// generates its toolbar and the dwookit combo's menu with the editor's own context, and logs every entry
// ("LogDwoQaMenu: ...", read by tests/qa-editor-menu.ps1).
//   UnrealEditor <project> -EnablePlugins=DwoQA -DwoQaMenuAsset=/Game/X/BP_Y -ExecCmds="Automation RunTests DwoQA.EditorMenu"

#include "Editor.h"
#include "Engine/Blueprint.h"
#include "Misc/AutomationTest.h"
#include "Misc/CommandLine.h"
#include "Subsystems/AssetEditorSubsystem.h"
#include "Toolkits/AssetEditorToolkit.h"
#include "Toolkits/AssetEditorToolkitMenuContext.h"
#include "ToolMenus.h"

DEFINE_LOG_CATEGORY_STATIC(LogDwoQaMenu, Log, All);

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FDwoQaEditorMenuTest, "DwoQA.EditorMenu",
	EAutomationTestFlags::EditorContext | EAutomationTestFlags::EngineFilter)

bool FDwoQaEditorMenuTest::RunTest(const FString& Parameters)
{
	FString Path = TEXT("/Game/DwoQA/BP_LabQaSmoke");
	FParse::Value(FCommandLine::Get(), TEXT("DwoQaMenuAsset="), Path);
	UBlueprint* Blueprint = LoadObject<UBlueprint>(nullptr, *Path);
	if (!TestNotNull(TEXT("Blueprint"), Blueprint))
	{
		return false;
	}
	UAssetEditorSubsystem* Editors = GEditor->GetEditorSubsystem<UAssetEditorSubsystem>();
	Editors->OpenEditorForAsset(Blueprint);
	FAssetEditorToolkit* Toolkit = static_cast<FAssetEditorToolkit*>(Editors->FindEditorForAsset(Blueprint, false));
	if (!TestNotNull(TEXT("Blueprint editor"), Toolkit))
	{
		return false;
	}

	// the context the toolkit gives its own toolbar (FAssetEditorToolkit::RegenerateMenusAndToolbars)
	FToolMenuContext Context(Toolkit->GetToolkitCommands());
	UAssetEditorToolkitMenuContext* ToolkitContext = NewObject<UAssetEditorToolkitMenuContext>();
	ToolkitContext->Toolkit = StaticCastSharedRef<FAssetEditorToolkit>(Toolkit->AsShared());
	Context.AddObject(ToolkitContext);
	Toolkit->InitToolMenuContext(Context);
	const FName ToolbarName = Toolkit->GetToolMenuToolbarName();
	UE_LOG(LogDwoQaMenu, Display, TEXT("toolbar %s"), *ToolbarName.ToString());
	UToolMenu* Toolbar = UToolMenus::Get()->GenerateMenu(ToolbarName, Context);
	if (!TestNotNull(TEXT("toolbar"), Toolbar) || !TestNotNull(TEXT("dwookit section"), Toolbar->FindSection(TEXT("Dwookit"))) || !TestNotNull(TEXT("dwookit combo"), Toolbar->FindSection(TEXT("Dwookit"))->FindEntry(TEXT("Dwookit"))))
	{
		return false;
	}
	UE_LOG(LogDwoQaMenu, Display, TEXT("combo Dwookit found"));
	// What a click opens (UToolMenus::PopulateToolBarBuilderWithEntry): a content generator on the combo, if any, makes
	// a menu of its own and the tools' sections in "<toolbar>.Dwookit" are never shown. Only without one does the
	// toolbar open the registered menu, which is what GenerateSubMenu below builds.
	const FToolMenuEntry* Combo = Toolbar->FindSection(TEXT("Dwookit"))->FindEntry(TEXT("Dwookit"));
	const bool bOwnGenerator = Combo->ToolBarData.ComboButtonContextMenuGenerator.NewToolMenu.IsBound()
		|| Combo->ToolBarData.ComboButtonContextMenuGenerator.NewToolMenuWidget.IsBound()
		|| Combo->ToolBarData.ComboButtonContextMenuGenerator.NewMenuLegacy.IsBound()
		|| Combo->SubMenuData.ConstructMenu.NewToolMenuWidget.IsBound()
		|| Combo->SubMenuData.ConstructMenu.NewMenuLegacy.IsBound();
	UE_LOG(LogDwoQaMenu, Display, TEXT("combo opens %s"), bOwnGenerator ? TEXT("its own generator (the tools' sections are not shown)") : TEXT("the registered menu"));
	if (!TestFalse(TEXT("a click opens the registered dwookit menu"), bOwnGenerator))
	{
		return false;
	}

	UToolMenu* Menu = UToolMenus::Get()->GenerateSubMenu(Toolbar, TEXT("Dwookit"));
	if (!TestNotNull(TEXT("dwookit menu"), Menu))
	{
		return false;
	}
	int32 Entries = 0;
	for (const FToolMenuSection& Section : Menu->Sections)
	{
		UE_LOG(LogDwoQaMenu, Display, TEXT("section %s \"%s\""), *Section.Name.ToString(), *Section.Label.Get().ToString());
		for (const FToolMenuEntry& Entry : Section.Blocks)
		{
			UE_LOG(LogDwoQaMenu, Display, TEXT("  entry %s \"%s\"%s"), *Entry.Name.ToString(), *Entry.Label.Get().ToString(), Entry.IsSubMenu() ? TEXT(" (submenu)") : TEXT(""));
			++Entries;
		}
	}
	// left open: closing an asset editor under the null RHI stops the engine (GetRestoredDimensions)
	return TestTrue(TEXT("the dwookit menu has entries"), Entries > 0);
}

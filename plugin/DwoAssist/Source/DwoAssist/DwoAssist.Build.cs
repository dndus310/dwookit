using UnrealBuildTool;

public class DwoAssist : ModuleRules
{
	public DwoAssist(ReadOnlyTargetRules Target) : base(Target)
	{
		PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs;

		PrivateDependencyModuleNames.AddRange(new string[]
		{
			"Core",
			"CoreUObject",
			"Engine",
			"UnrealEd",
			"BlueprintGraph",
			"Kismet",
			"GraphEditor",
			"Json",
			"Slate",
			"SlateCore",
			"ToolMenus",
			"ContentBrowser",
			"AssetRegistry",
			// Blueprint Assist: the project's, the engine's, or Plugins/__BlueprintAssist from 'tool install assist'
			"BlueprintAssist"
		});
	}
}

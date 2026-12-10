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
			// the user's own Blueprint Assist (installed by 'tool install assist' next to this plugin)
			"BlueprintAssist"
		});
	}
}

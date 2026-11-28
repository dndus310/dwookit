using UnrealBuildTool;

public class DwoQA : ModuleRules
{
	public DwoQA(ReadOnlyTargetRules Target) : base(Target)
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
			"AssetRegistry",
			"Json",
			"ToolMenus",
			"Slate",
			"SlateCore"
		});
	}
}

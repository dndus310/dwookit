using UnrealBuildTool;

public class DwoBridge : ModuleRules
{
	public DwoBridge(ReadOnlyTargetRules Target) : base(Target)
	{
		PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs;

		PrivateDependencyModuleNames.AddRange(new string[]
		{
			"Core",
			"CoreUObject",
			"Engine",
			"UnrealEd",
			"HTTPServer",
			"Sockets",
			"Json",
			"AssetRegistry",
			"ContentBrowser",
			"Projects",
			"Slate",
			"SlateCore",
			"LevelEditor",
			"Kismet",
			"BlueprintGraph"
		});
	}
}

// DwoLens Inspector module: the commandlet (dwookit's runs), Live Lens (DwoLensLive.h, only when the project turned it
// on) and, in the editor, DwoLens's section of the "dwookit" menu of the Blueprint editors.

#include "DwoLensEditorMenu.h"

#include "Misc/CoreMisc.h"
#include "Modules/ModuleManager.h"

class FDwoLensInspectorModule : public IModuleInterface
{
public:
	virtual void StartupModule() override
	{
		// dwookit's commandlet runs (-run=DwoLensInspector) have no editor to show a menu in
		if (!IsRunningCommandlet() && GIsEditor)
		{
			DwoLensInspector::Menu::Register();
		}
	}

	virtual void ShutdownModule() override
	{
		DwoLensInspector::Menu::Unregister();
	}
};

IMPLEMENT_MODULE(FDwoLensInspectorModule, DwoLensInspector)

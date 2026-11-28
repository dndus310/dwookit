// DwoConvert module: the commandlet (dwookit's runs) and, in the editor, the "dwookit" menu of the Blueprint editors.

#include "DwoConvertEditorMenu.h"

#include "Misc/App.h"
#include "Misc/CoreMisc.h"
#include "Modules/ModuleManager.h"

class FDwoConvertModule : public IModuleInterface
{
public:
	virtual void StartupModule() override
	{
		// dwookit's commandlet runs (-run=DwoConvert) have no editor to show a menu in
		if (!IsRunningCommandlet() && GIsEditor)
		{
			DwoConvert::Menu::Register();
		}
	}

	virtual void ShutdownModule() override
	{
		DwoConvert::Menu::Unregister();
	}
};

IMPLEMENT_MODULE(FDwoConvertModule, DwoConvert)

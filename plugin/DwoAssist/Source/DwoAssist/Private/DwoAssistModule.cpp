// DwoAssist module: the dwookit menu section and Content Browser entries that format Blueprint graphs with
// Blueprint Assist (the user's own copy, a separate plugin this one depends on).

#include "Misc/CoreMisc.h"
#include "Modules/ModuleManager.h"

namespace DwoAssist::Menu
{
	void Register();
	void Unregister();
}

class FDwoAssistModule : public IModuleInterface
{
public:
	virtual void StartupModule() override
	{
		if (!IsRunningCommandlet() && GIsEditor)   // Blueprint Assist itself does not load in commandlets
		{
			DwoAssist::Menu::Register();
		}
	}

	virtual void ShutdownModule() override
	{
		DwoAssist::Menu::Unregister();
	}
};

IMPLEMENT_MODULE(FDwoAssistModule, DwoAssist)

#pragma once

#include "CoreMinimal.h"

namespace DwoLensInspector::Menu
{
	/**
	 * Adds DwoLens's section to the "dwookit" combo button of the Blueprint, Widget Blueprint and Animation Blueprint
	 * editor toolbars (the button, section "Dwookit", entry "Dwookit" and the menu "<toolbar>.Dwookit" are shared by
	 * name with the other dwookit tools; whichever loads first registers them). Read-only, like DwoLens:
	 *   - the open Blueprint's export state (exported, changed since, not exported, unsaved changes)
	 *   - export it again now: in this editor (the Blueprint as saved), then '__dwookit.bat bp refresh' rewrites the
	 *     pseudocode, facts, references and the agent guide in the background
	 *   - copy its AI context ('__dwookit.bat ctx bp <Name>') to the clipboard
	 *   - open its pseudocode and the Blueprint index
	 */
	void Register();
	void Unregister();
}

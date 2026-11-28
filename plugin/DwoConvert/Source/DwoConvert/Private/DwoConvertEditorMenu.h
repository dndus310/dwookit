#pragma once

#include "CoreMinimal.h"

namespace DwoConvert::Menu
{
	/**
	 * Adds DwoConvert's section to the "dwookit" combo button of the Blueprint, Widget Blueprint and Animation
	 * Blueprint editor toolbars. The combo button and its menu are shared by name: every dwookit tool that has an
	 * editor menu adds the button if it is not there yet (section "Dwookit", entry "Dwookit") and extends
	 * "<toolbar>.Dwookit" with a section of its own. No tool calls another tool's code.
	 *
	 * The section shows the open Blueprint's C++ migration state from dwookit's result files and starts the steps.
	 * Steps that must run with the editor closed (generate, build, rebase, behaviour check, restore) are written to
	 * __dwookit/data/editor-task.json and run by '__dwookit.bat editor-task', which waits for this editor to exit,
	 * runs them, reopens the editor and leaves editor-task.result.json, shown here on the next start.
	 */
	void Register();
	void Unregister();
}

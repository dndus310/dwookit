// DwoBridge (dwookit): the Dwo console command. In the editor's Cmd box, "Dwo <command>" runs
// "<project>/__dwookit.bat <command>" hidden and prints its output in the Output Log (category LogDwo):
// Dwo actors Light, Dwo set DirectionalLight Intensity=5, Dwo status, Dwo bp find Player ...
#pragma once

#include "CoreMinimal.h"

namespace DwoBridgeConsole
{
	void Register();     // once the editor is up and the project is connected to dwookit
	void Unregister();   // cancels the commands still running
}

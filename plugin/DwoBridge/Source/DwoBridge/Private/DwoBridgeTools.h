// The editor tools DwoBridge answers (docs/DWOBRIDGE.md 4): read only. Each takes the request's "args" object and
// returns a JSON object, or sets OutError. They run on the game thread (the HTTP server ticks there).
#pragma once

#include "CoreMinimal.h"
#include "Dom/JsonObject.h"

class FDwoBridgeLog;

namespace DwoBridgeTools
{
	// tool names this plugin answers, in the order the MCP server lists them
	const TArray<FString>& Names();

	TSharedPtr<FJsonObject> Run(const FString& Tool, const TSharedPtr<FJsonObject>& Args, const FDwoBridgeLog& Log, FString& OutError);
}

#pragma once

#include "DwoAssistJob.h"

namespace DwoAssist::Report
{
	/** A graph counts as not formatted when Blueprint Assist moves this many nodes or more of it. */
	constexpr int32 UnformattedMoves = 1;

	/**
	 * Writes the job's results for people and agents: __dwookit/data/assist/<format|check>-<time>.json (schema
	 * dwookit.assist/1: per graph status, nodes, moved, max/mean move, saved) and a .md next to it, plus
	 * latest-<format|check>.json. Returns the .md path.
	 */
	FString Write(EMode Mode, const TArray<FGraphResult>& Results);

	/** One line for the notification: "12 graphs checked, 3 not formatted". */
	FText Summary(EMode Mode, const TArray<FGraphResult>& Results);
}

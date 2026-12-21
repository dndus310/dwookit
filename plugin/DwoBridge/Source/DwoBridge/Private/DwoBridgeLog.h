// The output log, kept for log_tail: the last lines the editor printed since DwoBridge started, each with a number
// so the caller can ask only for what came after its last call.
#pragma once

#include "CoreMinimal.h"
#include "Misc/OutputDevice.h"
#include "HAL/CriticalSection.h"

struct FDwoBridgeLogLine
{
	int64 Seq = 0;
	ELogVerbosity::Type Verbosity = ELogVerbosity::Log;
	FString Category;
	FString Text;
};

class FDwoBridgeLog : public FOutputDevice
{
public:
	static constexpr int32 Keep = 5000;

	virtual void Serialize(const TCHAR* V, ELogVerbosity::Type Verbosity, const FName& Category) override;
	virtual bool CanBeUsedOnAnyThread() const override { return true; }
	virtual bool CanBeUsedOnMultipleThreads() const override { return true; }

	// Lines after Since (0 = from the oldest kept), at most Limit of the newest; MinVerbosity Warning keeps warnings and errors.
	TArray<FDwoBridgeLogLine> Read(int64 Since, int32 Limit, ELogVerbosity::Type MinVerbosity, const FString& Contains, int64& OutLast, bool& bOutDropped) const;

private:
	mutable FCriticalSection Lock;
	TArray<FDwoBridgeLogLine> Lines;   // ring of Keep lines
	int32 Head = 0;                    // next slot to write once the ring is full
	int64 NextSeq = 1;
};

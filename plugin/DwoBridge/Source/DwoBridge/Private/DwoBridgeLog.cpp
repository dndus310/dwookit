#include "DwoBridgeLog.h"
#include "Misc/ScopeLock.h"

void FDwoBridgeLog::Serialize(const TCHAR* V, ELogVerbosity::Type Verbosity, const FName& Category)
{
	if (!V) return;
	FDwoBridgeLogLine Line;
	Line.Verbosity = (ELogVerbosity::Type)(Verbosity & ELogVerbosity::VerbosityMask);
	Line.Category = Category.ToString();
	Line.Text = FString(V).Left(2000);
	FScopeLock Guard(&Lock);
	Line.Seq = NextSeq++;
	if (Lines.Num() < Keep)
	{
		Lines.Add(MoveTemp(Line));
	}
	else
	{
		Lines[Head] = MoveTemp(Line);
		Head = (Head + 1) % Keep;
	}
}

TArray<FDwoBridgeLogLine> FDwoBridgeLog::Read(int64 Since, int32 Limit, ELogVerbosity::Type MinVerbosity, const FString& Contains, int64& OutLast, bool& bOutDropped) const
{
	TArray<FDwoBridgeLogLine> Out;
	FScopeLock Guard(&Lock);
	OutLast = NextSeq - 1;
	const int32 Count = Lines.Num();
	const int32 Start = Count < Keep ? 0 : Head;   // the oldest kept line
	bOutDropped = Count > 0 && Since > 0 && Lines[Start].Seq > Since + 1;
	for (int32 i = 0; i < Count; ++i)
	{
		const FDwoBridgeLogLine& L = Lines[(Start + i) % Count];
		if (L.Seq <= Since) continue;
		if (L.Verbosity > MinVerbosity) continue;     // Fatal=1 < Error=2 < Warning=3 < Display=4 < Log=5
		if (!Contains.IsEmpty() && !L.Text.Contains(Contains) && !L.Category.Contains(Contains)) continue;
		Out.Add(L);
	}
	if (Limit > 0 && Out.Num() > Limit) Out.RemoveAt(0, Out.Num() - Limit);   // the newest
	return Out;
}

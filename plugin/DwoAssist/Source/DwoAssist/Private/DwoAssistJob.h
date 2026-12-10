#pragma once

#include "CoreMinimal.h"
#include "Containers/Ticker.h"

class UBlueprint;
class UEdGraph;
class UEdGraphNode;
class FBAGraphHandler;   // Blueprint Assist

namespace DwoAssist
{
	enum class EMode : uint8
	{
		Format,   // format every graph and save the Blueprint
		Check,    // format, measure how far nodes moved, undo: nothing changes
	};

	/** One graph's outcome. Status: formatted, checked, no-handler, timeout, empty. */
	struct FGraphResult
	{
		FString Blueprint;   // /Game/... package
		FString Graph;
		FString Status;
		int32 Nodes = 0;
		int32 Moved = 0;     // nodes Blueprint Assist moved more than 1 unit
		float MaxMove = 0.f;
		float MeanMove = 0.f;
		bool bSaved = false;
	};

	using FOnJobDone = TFunction<void(EMode, const TArray<FGraphResult>&)>;

	/**
	 * Formats or checks the graphs (event graphs, functions, macros) of some Blueprints, one graph at a time, on the
	 * editor's ticker. Blueprint Assist formats only a graph it has a handler for, and its handlers belong to open
	 * graph tabs, so each graph is opened first; formatting then runs over several frames (node sizes are measured from
	 * their widgets) and ends with the handler's OnPostFormatting. One job at a time.
	 */
	class FJob : public TSharedFromThis<FJob>
	{
	public:
		static bool IsRunning();
		static void Start(const TArray<UBlueprint*>& Blueprints, EMode Mode, FOnJobDone OnDone);

	private:
		struct FItem
		{
			TWeakObjectPtr<UBlueprint> Blueprint;
			TWeakObjectPtr<UEdGraph> Graph;
			bool bLastOfBlueprint = false;
		};
		enum class EPhase : uint8 { Open, WaitHandler, WaitFormat, Next };

		bool Tick(float DeltaTime);
		void BeginItem();
		bool TryStartFormatting();
		bool IsFormattingDone() const;
		void FinishItem(const FString& Status);
		void FinishBlueprint(UBlueprint* Blueprint);
		void Finish();
		int32 ActiveTransactions() const;

		EMode Mode = EMode::Check;
		TArray<FItem> Items;
		int32 Index = -1;
		EPhase Phase = EPhase::Next;
		double PhaseStarted = 0;
		bool bPostFormatting = false;
		int32 TransactionsBefore = 0;
		bool bWasDirty = false;
		TMap<const UEdGraphNode*, FVector2D> Before;   // node -> position before formatting (this item only)
		TSet<TWeakObjectPtr<UBlueprint>> OpenedByUs;
		TArray<FGraphResult> Results;
		FOnJobDone OnDone;
		FTSTicker::FDelegateHandle TickHandle;
		FDelegateHandle PostFormattingHandle;
		TWeakPtr<FBAGraphHandler> Handler;

		static TSharedPtr<FJob> Current;
	};
}

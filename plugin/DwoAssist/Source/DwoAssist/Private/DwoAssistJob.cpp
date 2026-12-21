// Runs Blueprint Assist's "format all" on every graph of some Blueprints (see DwoAssistJob.h).

#include "DwoAssistJob.h"

#include "BlueprintAssistGraphHandler.h"
#include "BlueprintAssistTabHandler.h"
#include "EdGraph/EdGraph.h"
#include "EdGraph/EdGraphNode.h"
#include "Editor.h"
#include "Editor/Transactor.h"
#include "Engine/Blueprint.h"
#include "FileHelpers.h"
#include "HAL/FileManager.h"
#include "HAL/PlatformProcess.h"
#include "Misc/DateTime.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "BlueprintEditor.h"
#include "Kismet2/BlueprintEditorUtils.h"
#include "Kismet2/KismetEditorUtilities.h"
#include "Subsystems/AssetEditorSubsystem.h"

DEFINE_LOG_CATEGORY_STATIC(LogDwoAssist, Log, All);

namespace DwoAssist
{
	TSharedPtr<FJob> FJob::Current;

	namespace
	{
		constexpr double HandlerTimeout = 8.0;    // seconds for Blueprint Assist to pick up a newly focused graph tab
		constexpr double FormatTimeout = 45.0;    // a large graph measures its node sizes over many frames
		constexpr double MinFormatTime = 0.3;     // formatting never ends on the frame it starts

		// __dwookit/data/assist/running.json while a run goes on: other dwookit tools (DwoBridge) read it, and leave
		// the editor alone meanwhile; removed when the run ends
		FString RunningFile()
		{
			return FPaths::Combine(FPaths::ConvertRelativePathToFull(FPaths::ProjectDir()), TEXT("__dwookit/data/assist/running.json"));
		}

		bool HasNodes(const UEdGraph* Graph)
		{
			// a function graph always holds its entry node; a new event graph holds disabled "ghost" events only
			int32 Real = 0;
			for (const UEdGraphNode* Node : Graph ? Graph->Nodes : TArray<TObjectPtr<UEdGraphNode>>())
			{
				Real += Node && !Node->IsAutomaticallyPlacedGhostNode() ? 1 : 0;
			}
			return Real > 1;
		}

		/** Why a Blueprint has nothing to format, or empty: data-only ones open without a graph editor, interfaces have no bodies. */
		FString SkipReason(const UBlueprint* Blueprint)
		{
			if (Blueprint->BlueprintType == BPTYPE_Interface) { return TEXT("skipped-interface"); }
			if (FBlueprintEditorUtils::IsDataOnlyBlueprint(Blueprint)) { return TEXT("skipped-data-only"); }
			return FString();
		}
	}

	bool FJob::IsRunning() { return Current.IsValid(); }

	void FJob::Start(const TArray<UBlueprint*>& Blueprints, EMode InMode, FOnJobDone InOnDone)
	{
		if (Current.IsValid() || !GEditor)
		{
			return;
		}
		TSharedPtr<FJob> Job = MakeShared<FJob>();
		Job->Mode = InMode;
		Job->OnDone = MoveTemp(InOnDone);
		for (UBlueprint* Blueprint : Blueprints)
		{
			if (!Blueprint)
			{
				continue;
			}
			const FString Skip = SkipReason(Blueprint);
			if (!Skip.IsEmpty())
			{
				FGraphResult R;
				R.Blueprint = Blueprint->GetPathName();
				R.Status = Skip;
				Job->Results.Add(R);
				continue;
			}
			TArray<UEdGraph*> Graphs;
			Graphs.Append(Blueprint->UbergraphPages);
			Graphs.Append(Blueprint->FunctionGraphs);
			Graphs.Append(Blueprint->MacroGraphs);
			const int32 First = Job->Items.Num();
			for (UEdGraph* Graph : Graphs)
			{
				if (HasNodes(Graph))
				{
					Job->Items.Add({ Blueprint, Graph, false });
				}
			}
			if (Job->Items.Num() > First)
			{
				Job->Items.Last().bLastOfBlueprint = true;
			}
		}
		Current = Job;
		FFileHelper::SaveStringToFile(FString::Printf(TEXT("{\"pid\": %u, \"mode\": \"%s\", \"graphs\": %d, \"startedAt\": \"%s\"}"),
		                                              FPlatformProcess::GetCurrentProcessId(), InMode == EMode::Format ? TEXT("format") : TEXT("check"),
		                                              Job->Items.Num(), *FDateTime::UtcNow().ToIso8601()),
		                              *RunningFile(), FFileHelper::EEncodingOptions::ForceUTF8WithoutBOM);
		Job->TickHandle = FTSTicker::GetCoreTicker().AddTicker(FTickerDelegate::CreateSP(Job.ToSharedRef(), &FJob::Tick), 0.05f);
	}

	int32 FJob::ActiveTransactions() const
	{
		return GEditor && GEditor->Trans ? GEditor->Trans->GetQueueLength() - GEditor->Trans->GetUndoCount() : 0;
	}

	bool FJob::Tick(float)
	{
		const double Now = FPlatformTime::Seconds();
		switch (Phase)
		{
		case EPhase::Next:
			if (++Index >= Items.Num())
			{
				Finish();
				return false;
			}
			BeginItem();
			break;
		case EPhase::Open:
			Phase = EPhase::WaitHandler;
			PhaseStarted = Now;
			break;
		case EPhase::WaitHandler:
			if (TryStartFormatting())
			{
				Phase = EPhase::WaitFormat;
				PhaseStarted = Now;
			}
			else if (Now - PhaseStarted > HandlerTimeout)
			{
				FinishItem(TEXT("no-handler"));
			}
			break;
		case EPhase::WaitFormat:
			if (Now - PhaseStarted >= MinFormatTime && IsFormattingDone())
			{
				FinishItem(Mode == EMode::Format ? TEXT("formatted") : TEXT("checked"));
			}
			else if (Now - PhaseStarted > FormatTimeout)
			{
				FinishItem(TEXT("timeout"));
			}
			break;
		}
		return true;
	}

	void FJob::BeginItem()
	{
		const FItem& Item = Items[Index];
		UBlueprint* Blueprint = Item.Blueprint.Get();
		UEdGraph* Graph = Item.Graph.Get();
		if (!Blueprint || !Graph)
		{
			FinishItem(TEXT("empty"));
			return;
		}
		UAssetEditorSubsystem* Editors = GEditor->GetEditorSubsystem<UAssetEditorSubsystem>();
		if (!Editors->FindEditorForAsset(Blueprint, false))
		{
			OpenedByUs.Add(Blueprint);
		}
		// opens the Blueprint editor if needed and brings the graph's tab to the front: Blueprint Assist attaches a
		// handler to it on one of the next frames
		FKismetEditorUtilities::BringKismetToFocusAttentionOnObject(Graph);
		Phase = EPhase::Open;
	}

	bool FJob::TryStartFormatting()
	{
		UEdGraph* Graph = Items[Index].Graph.Get();
		UBlueprint* Blueprint = Items[Index].Blueprint.Get();
		if (!Graph || !Blueprint)
		{
			return false;
		}
		// Blueprint Assist attaches a handler when a graph tab becomes active or foregrounded, which an editor started
		// with -ExecCmds or a window without focus never does: open the graph's tab and hand it over ourselves
		if (FBlueprintEditor* Editor = static_cast<FBlueprintEditor*>(GEditor->GetEditorSubsystem<UAssetEditorSubsystem>()->FindEditorForAsset(Blueprint, false)))
		{
			if (TSharedPtr<SDockTab> Tab = Editor->OpenDocument(Graph, FDocumentTracker::OpenNewDocument))
			{
				FBATabHandler::Get().ProcessTab(Tab);
			}
		}
		TSharedPtr<FBAGraphHandler> Found;
		for (const TSharedPtr<FBAGraphHandler>& H : FBATabHandler::Get().GetAllGraphHandlers())
		{
			if (H.IsValid() && H->GetFocusedEdGraph() == Graph)
			{
				Found = H;
				break;
			}
		}
		if (!Found.IsValid())
		{
			return false;
		}
		Handler = Found;
		Before.Reset();
		for (UEdGraphNode* Node : Graph->Nodes)
		{
			if (Node)
			{
				Before.Add(Node, FVector2D(Node->NodePosX, Node->NodePosY));
			}
		}
		bWasDirty = Graph->GetPackage()->IsDirty();
		TransactionsBefore = ActiveTransactions();
		bPostFormatting = false;
		PostFormattingHandle = Found->OnPostFormatting.AddLambda([this]() { bPostFormatting = true; });
		Found->FormatAllEvents();
		return true;
	}

	bool FJob::IsFormattingDone() const
	{
		const TSharedPtr<FBAGraphHandler> H = Handler.Pin();
		if (!H.IsValid())
		{
			return true;
		}
		if (H->IsCalculatingNodeSize() || H->HasActiveTransaction())
		{
			return false;
		}
		// OnPostFormatting does not fire when nothing was queued (an already tidy graph): quiet handler is done too
		return bPostFormatting || FPlatformTime::Seconds() - PhaseStarted > 2.0;
	}

	void FJob::FinishItem(const FString& Status)
	{
		const FItem& Item = Items[Index];
		FGraphResult R;
		R.Status = Status;
		if (UBlueprint* Blueprint = Item.Blueprint.Get())
		{
			R.Blueprint = Blueprint->GetPathName();
		}
		if (UEdGraph* Graph = Item.Graph.Get())
		{
			R.Graph = Graph->GetName();
			double Sum = 0;
			for (UEdGraphNode* Node : Graph->Nodes)
			{
				if (!Node)
				{
					continue;
				}
				++R.Nodes;
				const FVector2D* Was = Before.Find(Node);
				const float Move = Was ? (float)FVector2D::Distance(*Was, FVector2D(Node->NodePosX, Node->NodePosY)) : 0.f;
				if (Move > 1.f)
				{
					++R.Moved;
					Sum += Move;
					R.MaxMove = FMath::Max(R.MaxMove, Move);
				}
			}
			R.MeanMove = R.Moved ? (float)(Sum / R.Moved) : 0.f;
			if (Mode == EMode::Check && Status == TEXT("checked"))
			{
				// take back every transaction formatting made, and the dirty flag it set
				for (int32 N = ActiveTransactions() - TransactionsBefore; N > 0; --N)
				{
					GEditor->UndoTransaction(false);
				}
				// a move made outside a transaction is not undone: put every node back where it was
				for (UEdGraphNode* Node : Graph->Nodes)
				{
					if (const FVector2D* Was = Node ? Before.Find(Node) : nullptr)
					{
						Node->NodePosX = FMath::RoundToInt(Was->X);
						Node->NodePosY = FMath::RoundToInt(Was->Y);
					}
				}
				Graph->NotifyGraphChanged();
				Graph->GetPackage()->SetDirtyFlag(bWasDirty);
			}
		}
		if (const TSharedPtr<FBAGraphHandler> H = Handler.Pin())
		{
			H->OnPostFormatting.Remove(PostFormattingHandle);
		}
		Handler.Reset();
		UE_LOG(LogDwoAssist, Log, TEXT("%s %s: %s, %d of %d nodes moved"), *R.Blueprint, *R.Graph, *R.Status, R.Moved, R.Nodes);
		Results.Add(R);
		if (Item.bLastOfBlueprint)
		{
			FinishBlueprint(Item.Blueprint.Get());
		}
		Phase = EPhase::Next;
	}

	void FJob::FinishBlueprint(UBlueprint* Blueprint)
	{
		if (!Blueprint)
		{
			return;
		}
		if (Mode == EMode::Format && Blueprint->GetPackage()->IsDirty())
		{
			const bool bSaved = UEditorLoadingAndSavingUtils::SavePackages({ Blueprint->GetPackage() }, true);
			for (FGraphResult& R : Results)
			{
				if (R.Blueprint == Blueprint->GetPathName())
				{
					R.bSaved = bSaved;
				}
			}
		}
		if (OpenedByUs.Contains(Blueprint))
		{
			GEditor->GetEditorSubsystem<UAssetEditorSubsystem>()->CloseAllEditorsForAsset(Blueprint);
		}
	}

	void FJob::Finish()
	{
		FTSTicker::GetCoreTicker().RemoveTicker(TickHandle);
		TSharedPtr<FJob> Keep = Current;   // OnDone may start nothing new until this returns
		Current.Reset();
		IFileManager::Get().Delete(*RunningFile(), false, true, true);
		if (OnDone)
		{
			OnDone(Mode, Results);
		}
	}
}

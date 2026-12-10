// Result files of DwoAssist's format and check runs (see DwoAssistReport.h).

#include "DwoAssistReport.h"

#include "Dom/JsonObject.h"
#include "HAL/FileManager.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Serialization/JsonSerializer.h"
#include "Serialization/JsonWriter.h"

#define LOCTEXT_NAMESPACE "DwoAssist"

namespace DwoAssist::Report
{
	namespace
	{
		const TCHAR* ModeName(EMode Mode) { return Mode == EMode::Format ? TEXT("format") : TEXT("check"); }

		bool Unformatted(const FGraphResult& R) { return R.Status == TEXT("checked") && R.Moved >= UnformattedMoves; }

		bool Failed(const FGraphResult& R) { return R.Status == TEXT("no-handler") || R.Status == TEXT("timeout"); }
	}

	FString Write(EMode Mode, const TArray<FGraphResult>& Results)
	{
		const FString Dir = FPaths::Combine(FPaths::ConvertRelativePathToFull(FPaths::ProjectDir()), TEXT("__dwookit/data/assist"));
		IFileManager::Get().MakeDirectory(*Dir, true);
		const FString Stamp = FDateTime::Now().ToString(TEXT("%Y%m%d-%H%M%S"));
		const FString Base = FPaths::Combine(Dir, FString::Printf(TEXT("%s-%s"), ModeName(Mode), *Stamp));

		TSharedRef<FJsonObject> Root = MakeShared<FJsonObject>();
		Root->SetStringField(TEXT("schema"), TEXT("dwookit.assist/1"));
		Root->SetStringField(TEXT("mode"), ModeName(Mode));
		Root->SetStringField(TEXT("finishedUtc"), FDateTime::UtcNow().ToIso8601());
		TArray<TSharedPtr<FJsonValue>> Graphs;
		int32 NotFormatted = 0, Errors = 0;
		for (const FGraphResult& R : Results)
		{
			TSharedRef<FJsonObject> G = MakeShared<FJsonObject>();
			G->SetStringField(TEXT("blueprint"), R.Blueprint);
			G->SetStringField(TEXT("graph"), R.Graph);
			G->SetStringField(TEXT("status"), R.Status);
			G->SetNumberField(TEXT("nodes"), R.Nodes);
			G->SetNumberField(TEXT("moved"), R.Moved);
			G->SetNumberField(TEXT("maxMove"), FMath::RoundToInt(R.MaxMove));
			G->SetNumberField(TEXT("meanMove"), FMath::RoundToInt(R.MeanMove));
			if (Mode == EMode::Format) { G->SetBoolField(TEXT("saved"), R.bSaved); }
			Graphs.Add(MakeShared<FJsonValueObject>(G));
			NotFormatted += Unformatted(R) ? 1 : 0;
			Errors += Failed(R) ? 1 : 0;
		}
		Root->SetNumberField(TEXT("graphs"), Results.FilterByPredicate([](const FGraphResult& R) { return !R.Status.StartsWith(TEXT("skipped")); }).Num());
		Root->SetNumberField(TEXT("notFormatted"), NotFormatted);
		Root->SetNumberField(TEXT("errors"), Errors);
		Root->SetArrayField(TEXT("results"), Graphs);
		FString Json;
		FJsonSerializer::Serialize(Root, TJsonWriterFactory<>::Create(&Json));
		FFileHelper::SaveStringToFile(Json, *(Base + TEXT(".json")), FFileHelper::EEncodingOptions::ForceUTF8WithoutBOM);
		FFileHelper::SaveStringToFile(Json, *FPaths::Combine(Dir, FString::Printf(TEXT("latest-%s.json"), ModeName(Mode))),
			FFileHelper::EEncodingOptions::ForceUTF8WithoutBOM);

		// the summary an agent or a reviewer reads first: the graphs to look at, then the rest
		TArray<FString> Md;
		Md.Add(FString::Printf(TEXT("# Blueprint Assist %s (%s)"), Mode == EMode::Format ? TEXT("format") : TEXT("check"), *Stamp));
		Md.Add(TEXT(""));
		Md.Add(Summary(Mode, Results).ToString());
		Md.Add(TEXT(""));
		Md.Add(TEXT("| Blueprint | Graph | Status | Nodes | Moved | Max move |"));
		Md.Add(TEXT("|---|---|---|---|---|---|"));
		TArray<FGraphResult> Sorted = Results;
		Sorted.Sort([](const FGraphResult& A, const FGraphResult& B) { return A.Moved != B.Moved ? A.Moved > B.Moved : A.Blueprint < B.Blueprint; });
		for (const FGraphResult& R : Sorted)
		{
			Md.Add(FString::Printf(TEXT("| %s | %s | %s | %d | %d | %d |"), *FPaths::GetBaseFilename(R.Blueprint), *R.Graph, *R.Status, R.Nodes, R.Moved, FMath::RoundToInt(R.MaxMove)));
		}
		const FString MdFile = Base + TEXT(".md");
		FFileHelper::SaveStringToFile(FString::Join(Md, TEXT("\n")) + TEXT("\n"), *MdFile, FFileHelper::EEncodingOptions::ForceUTF8WithoutBOM);
		return MdFile;
	}

	FText Summary(EMode Mode, const TArray<FGraphResult>& Results)
	{
		int32 NotFormatted = 0, Errors = 0, Moved = 0, Skipped = 0;
		for (const FGraphResult& R : Results)
		{
			NotFormatted += Unformatted(R) ? 1 : 0;
			Errors += Failed(R) ? 1 : 0;
			Skipped += R.Status.StartsWith(TEXT("skipped")) ? 1 : 0;
			Moved += R.Moved;
		}
		FText Extra = Errors ? FText::Format(LOCTEXT("Errors", ", 실패 {0}개"), Errors) : FText::GetEmpty();
		if (Skipped)
		{
			Extra = FText::Format(LOCTEXT("Skipped", "{0}, 정리할 그래프가 없는 블루프린트 {1}개 건너뜀"), Extra, Skipped);
		}
		const int32 Graphs = Results.Num() - Skipped;
		return Mode == EMode::Format
			? FText::Format(LOCTEXT("Formatted", "그래프 {0}개 정리, 노드 {1}개 이동{2}"), Graphs, Moved, Extra)
			: FText::Format(LOCTEXT("Checked", "그래프 {0}개 검사, 정리 안 된 그래프 {1}개{2} (바뀐 것 없음)"), Graphs, NotFormatted, Extra);
	}
}

#undef LOCTEXT_NAMESPACE

#include "DwoBridgeTools.h"
#include "DwoBridgeLog.h"

#include "AssetRegistry/AssetRegistryModule.h"
#include "AssetRegistry/IAssetRegistry.h"
#include "ContentBrowserModule.h"
#include "IContentBrowserSingleton.h"
#include "Editor.h"
#include "EngineUtils.h"
#include "Engine/Blueprint.h"
#include "Engine/Selection.h"
#include "Engine/World.h"
#include "FileHelpers.h"
#include "GameFramework/Actor.h"
#include "Components/ActorComponent.h"
#include "HAL/FileManager.h"
#include "Misc/EngineVersion.h"
#include "Misc/PackageName.h"
#include "Subsystems/AssetEditorSubsystem.h"
#include "UObject/UnrealType.h"

namespace
{
	constexpr int32 DefaultLimit = 50;
	constexpr int32 MaxLimit = 200;

	FString ArgStr(const TSharedPtr<FJsonObject>& A, const TCHAR* Key)
	{
		FString V;
		if (A.IsValid()) A->TryGetStringField(Key, V);
		return V.TrimStartAndEnd();
	}

	int32 ArgInt(const TSharedPtr<FJsonObject>& A, const TCHAR* Key, int32 Default, int32 Min, int32 Max)
	{
		double V = Default;
		if (A.IsValid()) A->TryGetNumberField(Key, V);
		return FMath::Clamp((int32)V, Min, Max);
	}

	TArray<TSharedPtr<FJsonValue>> Strings(const TArray<FString>& In, int32 Max = MAX_int32)
	{
		TArray<TSharedPtr<FJsonValue>> Out;
		for (int32 i = 0; i < In.Num() && i < Max; ++i) Out.Add(MakeShared<FJsonValueString>(In[i]));
		return Out;
	}

	// One page of a sorted list: "total", "cursor" (the offset of this page), "next" (absent on the last page).
	void Page(const TSharedPtr<FJsonObject>& Out, int32 Total, int32 Cursor, int32 Shown)
	{
		Out->SetNumberField(TEXT("total"), Total);
		Out->SetNumberField(TEXT("cursor"), Cursor);
		if (Cursor + Shown < Total) Out->SetNumberField(TEXT("next"), Cursor + Shown);
	}

	UWorld* EditorWorld()
	{
		return GEditor ? GEditor->GetEditorWorldContext().World() : nullptr;
	}

	IAssetRegistry& Registry()
	{
		return FModuleManager::LoadModuleChecked<FAssetRegistryModule>(TEXT("AssetRegistry")).Get();
	}

	// "/Game/A/BP_X" or "/Game/A/BP_X.BP_X" or "/Game/A/BP_X.BP_X_C" -> the asset's object path
	FSoftObjectPath AssetPath(FString In)
	{
		In.RemoveFromEnd(TEXT("_C"));
		if (!In.Contains(TEXT("."))) In += TEXT(".") + FPackageName::GetShortName(In);
		return FSoftObjectPath(In);
	}

	FString Short(const FString& S, int32 Max)
	{
		return S.Len() <= Max ? S : S.Left(Max) + TEXT("...");
	}

	// ------------------------------------------------------------------------------------------ editor_state

	TSharedPtr<FJsonObject> EditorState()
	{
		TSharedPtr<FJsonObject> Out = MakeShared<FJsonObject>();
		Out->SetStringField(TEXT("project"), FApp::GetProjectName());
		Out->SetStringField(TEXT("engine"), FEngineVersion::Current().ToString(EVersionComponent::Patch));
		UWorld* World = EditorWorld();
		Out->SetStringField(TEXT("map"), World ? World->GetOutermost()->GetName() : FString());
		Out->SetBoolField(TEXT("playInEditor"), GEditor && GEditor->PlayWorld != nullptr);

		TArray<UPackage*> Dirty;
		FEditorFileUtils::GetDirtyWorldPackages(Dirty);
		FEditorFileUtils::GetDirtyContentPackages(Dirty);
		TArray<FString> DirtyNames;
		for (UPackage* P : Dirty) if (P) DirtyNames.AddUnique(P->GetName());
		DirtyNames.Sort();
		Out->SetNumberField(TEXT("unsavedCount"), DirtyNames.Num());
		Out->SetArrayField(TEXT("unsaved"), Strings(DirtyNames, 50));

		TArray<FString> Open;
		if (GEditor)
			if (UAssetEditorSubsystem* Editors = GEditor->GetEditorSubsystem<UAssetEditorSubsystem>())
				for (UObject* O : Editors->GetAllEditedAssets()) if (O) Open.AddUnique(O->GetPathName());
		Open.Sort();
		Out->SetArrayField(TEXT("openAssetEditors"), Strings(Open, 50));

		TArray<FString> Actors;
		if (GEditor)
			for (FSelectionIterator It(*GEditor->GetSelectedActors()); It; ++It)
				if (AActor* A = Cast<AActor>(*It)) Actors.Add(A->GetActorLabel());
		Out->SetNumberField(TEXT("selectedActorCount"), Actors.Num());
		Out->SetArrayField(TEXT("selectedActors"), Strings(Actors, 50));

		TArray<FAssetData> Selected;
		FContentBrowserModule& Browser = FModuleManager::LoadModuleChecked<FContentBrowserModule>(TEXT("ContentBrowser"));
		Browser.Get().GetSelectedAssets(Selected);
		TArray<FString> SelectedPaths;
		for (const FAssetData& A : Selected) SelectedPaths.Add(A.GetObjectPathString());
		Out->SetArrayField(TEXT("selectedAssets"), Strings(SelectedPaths, 50));
		Out->SetBoolField(TEXT("assetRegistryScanning"), Registry().IsLoadingAssets());
		return Out;
	}

	// ------------------------------------------------------------------------------------------ asset_find

	TSharedPtr<FJsonObject> AssetFind(const TSharedPtr<FJsonObject>& Args, FString& Error)
	{
		FString Path = ArgStr(Args, TEXT("path"));
		if (Path.IsEmpty()) Path = TEXT("/Game");
		Path.RemoveFromEnd(TEXT("/"));
		if (!Path.StartsWith(TEXT("/"))) { Error = TEXT("'path' is a content path such as /Game or /Game/Characters"); return nullptr; }
		const FString Class = ArgStr(Args, TEXT("class"));
		const FString Name = ArgStr(Args, TEXT("name"));
		const int32 Limit = ArgInt(Args, TEXT("limit"), DefaultLimit, 1, MaxLimit);
		const int32 Cursor = ArgInt(Args, TEXT("cursor"), 0, 0, MAX_int32);

		FARFilter Filter;
		Filter.PackagePaths.Add(FName(*Path));
		Filter.bRecursivePaths = true;
		TArray<FAssetData> Found;
		Registry().GetAssets(Filter, Found);
		TArray<FAssetData> Kept;
		for (const FAssetData& A : Found)
		{
			const FString ClassName = A.AssetClassPath.GetAssetName().ToString();
			if (!Class.IsEmpty() && !ClassName.Equals(Class, ESearchCase::IgnoreCase) && !ClassName.Contains(Class)) continue;
			if (!Name.IsEmpty() && !A.AssetName.ToString().Contains(Name)) continue;
			Kept.Add(A);
		}
		Kept.Sort([](const FAssetData& L, const FAssetData& R) { return L.PackageName.LexicalLess(R.PackageName); });

		TSharedPtr<FJsonObject> Out = MakeShared<FJsonObject>();
		TArray<TSharedPtr<FJsonValue>> Rows;
		for (int32 i = Cursor; i < Kept.Num() && Rows.Num() < Limit; ++i)
		{
			TSharedPtr<FJsonObject> Row = MakeShared<FJsonObject>();
			Row->SetStringField(TEXT("path"), Kept[i].PackageName.ToString());
			Row->SetStringField(TEXT("class"), Kept[i].AssetClassPath.GetAssetName().ToString());
			Rows.Add(MakeShared<FJsonValueObject>(Row));
		}
		Out->SetArrayField(TEXT("assets"), Rows);
		Page(Out, Kept.Num(), Cursor, Rows.Num());
		if (Registry().IsLoadingAssets()) Out->SetStringField(TEXT("note"), TEXT("the Asset Registry is still scanning: the list may be incomplete"));
		return Out;
	}

	// ------------------------------------------------------------------------------------------ asset_info

	int64 PackageBytes(const FString& PackageName)
	{
		for (const FString& Ext : { FPackageName::GetAssetPackageExtension(), FPackageName::GetMapPackageExtension() })
		{
			FString File;
			if (FPackageName::TryConvertLongPackageNameToFilename(PackageName, File, Ext))
			{
				const int64 Size = IFileManager::Get().FileSize(*File);
				if (Size >= 0) return Size;
			}
		}
		return -1;
	}

	TSharedPtr<FJsonObject> AssetInfo(const TSharedPtr<FJsonObject>& Args, FString& Error)
	{
		const FString In = ArgStr(Args, TEXT("path"));
		if (In.IsEmpty()) { Error = TEXT("'path' is required (/Game/Folder/AssetName)"); return nullptr; }
		const FAssetData A = Registry().GetAssetByObjectPath(AssetPath(In));
		if (!A.IsValid()) { Error = FString::Printf(TEXT("No asset at %s (asset_find lists what exists)"), *In); return nullptr; }
		TSharedPtr<FJsonObject> Out = MakeShared<FJsonObject>();
		Out->SetStringField(TEXT("path"), A.PackageName.ToString());
		Out->SetStringField(TEXT("object"), A.GetObjectPathString());
		Out->SetStringField(TEXT("class"), A.AssetClassPath.ToString());
		Out->SetNumberField(TEXT("diskBytes"), (double)PackageBytes(A.PackageName.ToString()));
		Out->SetBoolField(TEXT("loaded"), A.IsAssetLoaded());

		// registry tags a person could read: binary data (find-in-Blueprints index, actor metadata) is only sized
		TSharedPtr<FJsonObject> Tags = MakeShared<FJsonObject>();
		int32 TagCount = 0;
		for (const auto& Pair : A.TagsAndValues)
		{
			if (++TagCount > 40) break;
			const FString Value = Pair.Value.AsString();
			bool bBinary = false;
			for (TCHAR C : Value) if (C < 32 && C != '\t') { bBinary = true; break; }
			if (!bBinary && Value.Len() > 200 && !Value.Contains(TEXT(" ")) && !Value.Contains(TEXT(","))) bBinary = true;   // base64 and the like
			Tags->SetStringField(Pair.Key.ToString(), bBinary ? FString::Printf(TEXT("(data, %d characters)"), Value.Len()) : Short(Value, 300));
		}
		Out->SetObjectField(TEXT("tags"), Tags);

		auto Names = [](const TArray<FName>& In)
		{
			TArray<FString> S;
			for (const FName& N : In) S.Add(N.ToString());
			S.Sort();
			return S;
		};
		TArray<FName> Deps, Refs;
		Registry().GetDependencies(A.PackageName, Deps);
		Registry().GetReferencers(A.PackageName, Refs);
		const TArray<FString> DepNames = Names(Deps), RefNames = Names(Refs);
		Out->SetNumberField(TEXT("dependencyCount"), DepNames.Num());
		Out->SetArrayField(TEXT("dependencies"), Strings(DepNames, 30));
		Out->SetNumberField(TEXT("referencerCount"), RefNames.Num());
		Out->SetArrayField(TEXT("referencers"), Strings(RefNames, 30));
		return Out;
	}

	// ------------------------------------------------------------------------------------------ level_actors

	TSharedPtr<FJsonObject> LevelActors(const TSharedPtr<FJsonObject>& Args, FString& Error)
	{
		UWorld* World = EditorWorld();
		if (!World) { Error = TEXT("No level is open"); return nullptr; }
		const FString Class = ArgStr(Args, TEXT("class"));
		const FString Name = ArgStr(Args, TEXT("name"));
		const FString Folder = ArgStr(Args, TEXT("folder"));
		const int32 Limit = ArgInt(Args, TEXT("limit"), DefaultLimit, 1, MaxLimit);
		const int32 Cursor = ArgInt(Args, TEXT("cursor"), 0, 0, MAX_int32);

		TArray<AActor*> Kept;
		for (TActorIterator<AActor> It(World); It; ++It)
		{
			AActor* A = *It;
			if (!A || A->IsTemplate()) continue;
			if (!Class.IsEmpty() && !A->GetClass()->GetName().Contains(Class)) continue;
			if (!Name.IsEmpty() && !A->GetActorLabel().Contains(Name) && !A->GetName().Contains(Name)) continue;
			if (!Folder.IsEmpty() && !A->GetFolderPath().ToString().StartsWith(Folder)) continue;
			Kept.Add(A);
		}
		Kept.Sort([](const AActor& L, const AActor& R) { return L.GetActorLabel() < R.GetActorLabel(); });

		TSharedPtr<FJsonObject> Out = MakeShared<FJsonObject>();
		Out->SetStringField(TEXT("map"), World->GetOutermost()->GetName());
		TArray<TSharedPtr<FJsonValue>> Rows;
		for (int32 i = Cursor; i < Kept.Num() && Rows.Num() < Limit; ++i)
		{
			AActor* A = Kept[i];
			TSharedPtr<FJsonObject> Row = MakeShared<FJsonObject>();
			Row->SetStringField(TEXT("label"), A->GetActorLabel());
			Row->SetStringField(TEXT("name"), A->GetName());
			Row->SetStringField(TEXT("class"), A->GetClass()->GetName());
			const FName F = A->GetFolderPath();
			if (!F.IsNone()) Row->SetStringField(TEXT("folder"), F.ToString());
			const FVector L = A->GetActorLocation();
			Row->SetStringField(TEXT("location"), FString::Printf(TEXT("%.0f %.0f %.0f"), L.X, L.Y, L.Z));
			Rows.Add(MakeShared<FJsonValueObject>(Row));
		}
		Out->SetArrayField(TEXT("actors"), Rows);
		Page(Out, Kept.Num(), Cursor, Rows.Num());
		return Out;
	}

	// ------------------------------------------------------------------------------------------ object_get

	AActor* FindActor(UWorld* World, const FString& Label)
	{
		if (!World) return nullptr;
		AActor* ByName = nullptr;
		for (TActorIterator<AActor> It(World); It; ++It)
		{
			if (It->GetActorLabel().Equals(Label, ESearchCase::IgnoreCase)) return *It;
			if (!ByName && It->GetName().Equals(Label, ESearchCase::IgnoreCase)) ByName = *It;
		}
		return ByName;
	}

	// An actor in the open level (label or name), one of its components, or an asset (a Blueprint gives its class defaults).
	UObject* ResolveTarget(const FString& Target, const FString& Component, FString& OutWhat, FString& Error)
	{
		UObject* Obj = nullptr;
		if (Target.StartsWith(TEXT("/")))
		{
			Obj = AssetPath(Target).TryLoad();
			if (!Obj) { Error = FString::Printf(TEXT("No asset at %s"), *Target); return nullptr; }
			if (UBlueprint* BP = Cast<UBlueprint>(Obj))
			{
				if (!BP->GeneratedClass) { Error = TEXT("The Blueprint has no compiled class yet"); return nullptr; }
				Obj = BP->GeneratedClass->GetDefaultObject();
				OutWhat = TEXT("class defaults of ") + BP->GetPathName();
			}
			else OutWhat = TEXT("asset ") + Obj->GetPathName();
		}
		else
		{
			AActor* A = FindActor(EditorWorld(), Target);
			if (!A) { Error = FString::Printf(TEXT("No actor labelled or named '%s' in the open level (level_actors lists them)"), *Target); return nullptr; }
			Obj = A;
			OutWhat = TEXT("actor ") + A->GetActorLabel();
		}
		if (Component.IsEmpty()) return Obj;
		AActor* Owner = Cast<AActor>(Obj);
		if (!Owner) { Error = TEXT("'component' needs an actor or a Blueprint"); return nullptr; }
		TArray<UActorComponent*> Components;
		Owner->GetComponents(Components);
		TArray<FString> Names;
		for (UActorComponent* C : Components)
		{
			if (!C) continue;
			if (C->GetName().Equals(Component, ESearchCase::IgnoreCase)) { OutWhat += TEXT(", component ") + C->GetName(); return C; }
			Names.Add(C->GetName());
		}
		Error = FString::Printf(TEXT("No component '%s'. Components: %s"), *Component, *FString::Join(Names, TEXT(", ")));
		return nullptr;
	}

	TSharedPtr<FJsonObject> ObjectGet(const TSharedPtr<FJsonObject>& Args, FString& Error)
	{
		const FString Target = ArgStr(Args, TEXT("object"));
		if (Target.IsEmpty()) { Error = TEXT("'object' is required: an actor label in the open level, or an asset path"); return nullptr; }
		FString What;
		UObject* Obj = ResolveTarget(Target, ArgStr(Args, TEXT("component")), What, Error);
		if (!Obj) return nullptr;

		TArray<FString> Wanted;
		const TArray<TSharedPtr<FJsonValue>>* List = nullptr;
		if (Args.IsValid() && Args->TryGetArrayField(TEXT("properties"), List))
			for (const TSharedPtr<FJsonValue>& V : *List) Wanted.Add(V->AsString());

		TSharedPtr<FJsonObject> Out = MakeShared<FJsonObject>();
		Out->SetStringField(TEXT("object"), What);
		Out->SetStringField(TEXT("class"), Obj->GetClass()->GetPathName());
		TSharedPtr<FJsonObject> Values = MakeShared<FJsonObject>();
		TArray<FString> Missing;
		auto Export = [&](FProperty* P)
		{
			FString Text;
			P->ExportTextItem_Direct(Text, P->ContainerPtrToValuePtr<void>(Obj), nullptr, Obj, PPF_None);
			Values->SetStringField(P->GetName(), Short(Text, Wanted.Num() ? 4000 : 300));
		};
		if (Wanted.Num())
		{
			for (const FString& W : Wanted)
			{
				FProperty* P = FindFProperty<FProperty>(Obj->GetClass(), *W);
				if (!P)   // the name the editor shows ("Max Walk Speed")
					for (TFieldIterator<FProperty> It(Obj->GetClass()); It; ++It)
						if (It->GetDisplayNameText().ToString().Equals(W, ESearchCase::IgnoreCase)) { P = *It; break; }
				if (P) Export(P); else Missing.Add(W);
			}
		}
		else
		{
			int32 Count = 0;
			for (TFieldIterator<FProperty> It(Obj->GetClass()); It; ++It)
			{
				if (!It->HasAnyPropertyFlags(CPF_Edit) || It->HasAnyPropertyFlags(CPF_Deprecated)) continue;
				if (++Count > 80) { Out->SetStringField(TEXT("note"), TEXT("first 80 editable properties; ask for others by name")); break; }
				Export(*It);
			}
		}
		Out->SetObjectField(TEXT("values"), Values);
		if (Missing.Num())
		{
			Out->SetArrayField(TEXT("notFound"), Strings(Missing));
			if (AActor* Actor = Cast<AActor>(Obj))   // Mobility, Intensity, ... live on the components
			{
				TArray<UActorComponent*> Components;
				Actor->GetComponents(Components);
				TArray<FString> Names;
				for (UActorComponent* C : Components) if (C) Names.Add(C->GetName());
				Out->SetStringField(TEXT("hint"), TEXT("component properties need 'component': ") + FString::Join(Names, TEXT(", ")));
			}
		}
		return Out;
	}

	// ------------------------------------------------------------------------------------------ log_tail

	TSharedPtr<FJsonObject> LogTail(const TSharedPtr<FJsonObject>& Args, const FDwoBridgeLog& Log)
	{
		double SinceD = 0;
		if (Args.IsValid()) Args->TryGetNumberField(TEXT("since"), SinceD);
		const FString Level = ArgStr(Args, TEXT("level")).ToLower();
		const ELogVerbosity::Type Min = Level == TEXT("error") ? ELogVerbosity::Error : Level == TEXT("warning") ? ELogVerbosity::Warning : ELogVerbosity::Log;
		const int32 Limit = ArgInt(Args, TEXT("limit"), 100, 1, 500);
		int64 Last = 0;
		bool bDropped = false;
		const TArray<FDwoBridgeLogLine> Lines = Log.Read((int64)SinceD, Limit, Min, ArgStr(Args, TEXT("contains")), Last, bDropped);
		TArray<FString> Text;
		for (const FDwoBridgeLogLine& L : Lines)
		{
			const TCHAR* V = L.Verbosity <= ELogVerbosity::Error ? TEXT("Error: ") : L.Verbosity == ELogVerbosity::Warning ? TEXT("Warning: ") : TEXT("");
			Text.Add(FString::Printf(TEXT("%s: %s%s"), *L.Category, V, *L.Text));
		}
		TSharedPtr<FJsonObject> Out = MakeShared<FJsonObject>();
		Out->SetArrayField(TEXT("lines"), Strings(Text));
		Out->SetNumberField(TEXT("last"), (double)Last);
		if (bDropped) Out->SetStringField(TEXT("note"), TEXT("older lines after 'since' were dropped (only the last 5000 are kept)"));
		return Out;
	}
}

const TArray<FString>& DwoBridgeTools::Names()
{
	static const TArray<FString> N = { TEXT("editor_state"), TEXT("asset_find"), TEXT("asset_info"), TEXT("level_actors"), TEXT("object_get"), TEXT("log_tail") };
	return N;
}

TSharedPtr<FJsonObject> DwoBridgeTools::Run(const FString& Tool, const TSharedPtr<FJsonObject>& Args, const FDwoBridgeLog& Log, FString& OutError)
{
	if (Tool == TEXT("editor_state")) return EditorState();
	if (Tool == TEXT("asset_find")) return AssetFind(Args, OutError);
	if (Tool == TEXT("asset_info")) return AssetInfo(Args, OutError);
	if (Tool == TEXT("level_actors")) return LevelActors(Args, OutError);
	if (Tool == TEXT("object_get")) return ObjectGet(Args, OutError);
	if (Tool == TEXT("log_tail")) return LogTail(Args, Log);
	OutError = FString::Printf(TEXT("Unknown editor tool '%s'"), *Tool);
	return nullptr;
}

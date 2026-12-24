"""Unit tests for the dwookit Lens Python tools. Standard library only.

    python -m unittest discover -s tests -v
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "raw_temp_proj"
sys.path.insert(0, str(TOOLS))

# The agents a project gets by default depend on what this PC has (~/.codex, ~/.gemini): fixed for the tests.
os.environ["DWOOKIT_AGENTS"] = "claude,copilot"
# The user's own personal pack (<dwookit>/personal) goes into every project dwookit writes for: none in the tests
# (a folder that does not exist), except where a test sets its own.
NO_PERSONAL = str(ROOT / "tests" / "fixtures" / "no-personal-pack")
os.environ["DWOOKIT_PERSONAL"] = NO_PERSONAL
# The built-in packs (<dwookit>/packs, e.g. best-practice) go in too: none in the tests, except BuiltinPackTests.
NO_PACKS = str(ROOT / "tests" / "fixtures" / "no-builtin-packs")
os.environ["DWOOKIT_PACKS"] = NO_PACKS

import lens_analyze as analyze  # noqa: E402
import lens_behaviors as behaviors  # noqa: E402
import lens_bp  # noqa: E402
import lens_features as features  # noqa: E402
import lens_logs as logs  # noqa: E402
import lens_quality as quality  # noqa: E402
import lens_runtime as runtime  # noqa: E402
import lens_verify as verify  # noqa: E402


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


class TempDir(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="lens-test-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


# =============================================================================== log parser

class LogParserTests(TempDir):
    LOG = "\n".join([
        "[2026.10.27-16.40.57:829][  0]LogInit: Display: starting",
        "[2026.10.27-16.40.58:001][  1]LogBlueprint: Error: [Compiler] Missing pin on node 12 in /Game/BP_A",
        "[2026.10.27-16.40.58:002][  1]LogBlueprint: Error: [Compiler] Missing pin on node 99 in /Game/BP_A",
        "[2026.10.27-16.40.58:002][  1]LogBlueprint: Error: [Compiler] Missing pin on node 7 in /Game/BP_B",
        "[2026.10.27-16.40.58:003][  2]LogTemp: Warning: Slow frame 33.4 ms",
        "LogContentValidation: Warning: Asset C:\\Proj\\Content\\X.uasset has issues",
        "[2026.10.27-16.40.58:004][  3]LogOutputDevice: Ensure condition failed: Ptr != nullptr",
        "[2026.10.27-16.40.58:005][  3]LogWindows: Fatal: Assertion failed: Index < Num",
        "  0x00007ff6 UnrealEditor-Core.dll!FOo::Bar()",
        "  0x00007ff7 UnrealEditor-Engine.dll!UWorld::Tick()",
        "",
        "[2026.10.27-16.40.58:006][  4]LogConfig: Warning: ignored category line",
    ])

    def parse(self, ignore=frozenset({"LogConfig"})):
        return logs.parse_file(write(self.tmp / "a.log", self.LOG), set(ignore))

    def test_severities_and_categories(self):
        events = self.parse()
        kinds = [(e["severity"], e["category"]) for e in events]
        self.assertIn(("Error", "LogBlueprint"), kinds)
        self.assertIn(("Warning", "LogContentValidation"), kinds)  # line without timestamp
        self.assertIn(("Error", "LogOutputDevice"), kinds)  # ensure without explicit severity
        self.assertIn(("Fatal", "LogWindows"), kinds)
        self.assertNotIn("LogConfig", [e["category"] for e in events])  # ignored category
        self.assertNotIn("LogInit", [e["category"] for e in events])  # Display is not a failure

    def test_fatal_captures_call_stack(self):
        fatal = [e for e in self.parse() if e["severity"] == "Fatal"][0]
        self.assertEqual(len(fatal["detail"]), 2)
        self.assertIn("UWorld::Tick", fatal["detail"][1])

    def test_fingerprint_ignores_numbers_and_paths(self):
        a = logs.fingerprint("LogX", "Missing pin on node 12 at C:\\A\\b.uasset 0xDEADBEEF")
        b = logs.fingerprint("LogX", "Missing pin on node 99 at D:\\Z\\q.uasset 0x00000001")
        self.assertEqual(a, b)
        self.assertNotEqual(a, logs.fingerprint("LogY", "Missing pin on node 12 at C:\\A\\b.uasset 0xDEADBEEF"))

    def test_grouping_and_baseline(self):
        summary = logs.summarize(self.parse(), [])
        blueprint = sorted((g for g in summary["groups"] if g["category"] == "LogBlueprint"), key=lambda g: -g["count"])
        # Same error on the same asset groups together; a different asset is a different problem.
        self.assertEqual([g["count"] for g in blueprint], [2, 1])
        self.assertEqual(summary["groups"][0]["severity"], "Fatal")  # fatal sorts first
        again = logs.summarize(self.parse(), [], baseline=summary)
        self.assertEqual(again["newGroups"], 0)
        fewer = logs.summarize([e for e in self.parse() if e["severity"] != "Fatal"], [])
        with_new = logs.summarize(self.parse(), [], baseline=fewer)
        self.assertEqual(with_new["newGroups"], 1)

    def test_verdicts(self):
        empty = logs.summarize([], [])
        self.assertEqual(logs.verdict_of(empty), "pass")
        warn_only = logs.summarize([e for e in self.parse() if e["severity"] == "Warning"], [])
        self.assertEqual(logs.verdict_of(warn_only), "warn")
        errors = [e for e in self.parse() if e["severity"] == "Error"]
        self.assertEqual(logs.verdict_of(logs.summarize(errors, [])), "warn")  # no baseline: not new
        base = logs.summarize([], [])
        self.assertEqual(logs.verdict_of(logs.summarize(errors, [], baseline=base)), "fail")  # new errors
        self.assertEqual(logs.verdict_of(logs.summarize(errors, [], baseline=base), warn_on_new=False), "warn")
        self.assertEqual(logs.verdict_of(logs.summarize(self.parse(), [])), "fail")  # fatal

    def test_crash_context(self):
        crash = self.tmp / "Crashes" / "UECC-1"
        write(crash / "CrashContext.runtime-xml",
              "<FGenericCrashContext><RuntimeProperties><ErrorMessage>Access violation</ErrorMessage>"
              "<CallStack>A()\nB()\n</CallStack><EngineVersion>5.7.4</EngineVersion></RuntimeProperties></FGenericCrashContext>")
        write(self.tmp / "Crashes" / "UECC-2" / "CrashContext.runtime-xml", "<broken")
        crashes = logs.parse_crashes(self.tmp / "Crashes")
        self.assertEqual(len(crashes), 2)
        self.assertEqual(crashes[0]["error"], "Access violation")
        self.assertEqual(crashes[0]["callstack"], ["A()", "B()"])
        self.assertIn("unreadable", crashes[1]["error"])
        self.assertEqual(logs.verdict_of(logs.summarize([], crashes)), "fail")  # no baseline: all new

    def test_old_crashes_only_warn(self):
        old = [{"folder": "UECC-1", "error": "x", "callstack": []}]
        base = logs.summarize([], [dict(c) for c in old])
        again = logs.summarize([], [dict(c) for c in old], baseline=base)
        self.assertEqual(again["newCrashes"], 0)
        self.assertEqual(logs.verdict_of(again), "warn")
        more = logs.summarize([], [dict(c) for c in old] + [{"folder": "UECC-2", "error": "y", "callstack": []}], baseline=base)
        self.assertEqual(more["newCrashes"], 1)
        self.assertEqual(logs.verdict_of(more), "fail")

    def test_load_json_accepts_bom(self):
        p = self.tmp / "bom.uproject"
        p.write_bytes(b"\xef\xbb\xbf" + b'{"FileVersion": 3}')
        self.assertEqual(analyze.load_json(p)["FileVersion"], 3)


# =============================================================================== analyzer

class EnsureFoldingTests(TempDir):
    def test_an_ensure_is_one_error_with_its_stack(self):
        log = write(self.tmp / "compile.log", "\n".join([
            "[2026.11.16-16.08.16:052][  0]LogStats: FPlatformStackWalk::StackWalkAndDump -  0.799 s",
            "[2026.11.16-16.08.16:052][  0]LogOutputDevice: Error: === Handled ensure: ===",
            "[2026.11.16-16.08.16:061][  0]LogOutputDevice: Error: ",
            "[2026.11.16-16.08.16:068][  0]LogOutputDevice: Error: Ensure condition failed: Seen.Contains(It.Key())  "
            "[File:D:\\build\\WidgetBlueprintCompiler.cpp] [Line: 828] ",
            "[2026.11.16-16.08.16:094][  0]LogOutputDevice: Error: Variable [Thumb] was deleted but still has a GUID",
            "[2026.11.16-16.08.16:114][  0]LogOutputDevice: Error: Stack: ",
            "[2026.11.16-16.08.16:121][  0]LogOutputDevice: Error: [Callstack] 0x00007ffdfc7518c0 UnrealEditor-UMGEditor.dll!A()",
            "[2026.11.16-16.08.16:156][  0]LogOutputDevice: Error: [Callstack] 0x00007ffdfc6438aa UnrealEditor-UMGEditor.dll!B()",
            "[2026.11.16-16.08.17:000][  0]LogBlueprint: Error: [Compiler] Real error after the ensure",
        ]))
        events = logs.parse_file(log, set())
        self.assertEqual(len(events), 2, [e["message"] for e in events])
        ensure = events[0]
        self.assertTrue(ensure["message"].startswith("Ensure condition failed"))
        self.assertIn("Variable [Thumb] was deleted", ensure["message"])
        self.assertEqual(len(ensure["detail"]), 2)
        self.assertTrue(ensure["detail"][0].startswith("0x00007ffdfc7518c0"))
        self.assertEqual(events[1]["category"], "LogBlueprint")


class AnalyzerHelperTests(unittest.TestCase):
    def test_normalize_skeleton_class(self):
        self.assertEqual(analyze.normalize_class("/Game/W.SKEL_W_C"), "/Game/W.W_C")
        self.assertEqual(analyze.normalize_class("/Script/UMG.UserWidget"), "/Script/UMG.UserWidget")

    def test_collapse_external_actor_packages(self):
        roots = ["/Game"]
        self.assertEqual(analyze.collapse_package("/Game/__ExternalActors__/Maps/L1/5/1A/ABC", roots), "/Game/Maps/L1")
        self.assertEqual(analyze.collapse_package("/Game/BP_A", roots), "/Game/BP_A")

    def test_tarjan_cycles(self):
        cycles = analyze.tarjan({"a": {"b"}, "b": {"c"}, "c": {"a"}, "d": {"a"}})
        self.assertEqual(cycles, [["a", "b", "c"]])
        self.assertEqual(analyze.tarjan({"a": {"b"}, "b": set()}), [])

    def test_reach_counts(self):
        graph = {"a": {"b"}, "b": {"c"}, "c": {"a"}, "d": {"a"}, "e": set()}
        self.assertEqual(analyze.reach_counts(graph, ["a", "b", "c", "d", "e"]), {"a": 2, "b": 2, "c": 2, "d": 3, "e": 0})
        long_chain = {str(i): {str(i + 1)} for i in range(3000)}
        counts = analyze.reach_counts(long_chain, ["0", "2999"])
        self.assertEqual(counts, {"0": 3000, "2999": 1})

    def test_tarjan_deep_chain_has_no_recursion_error(self):
        chain = {str(i): {str(i + 1)} for i in range(5000)}
        self.assertEqual(analyze.tarjan(chain), [])


class AnalyzerFixtureTests(TempDir):
    """Runs the full analyzer on real data extracted from a Blueprint-only project."""

    def run_cli(self, out: Path) -> Path:
        cmd = [sys.executable, str(TOOLS / "lens_analyze.py"), "--raw", str(FIXTURE),
               "--project", str(FIXTURE / "temp_proj.uproject"), "--out", str(out), "--run-id", "test"]
        subprocess.run(cmd, check=True, capture_output=True)
        return out

    def test_graph_contents(self):
        out = self.run_cli(self.tmp / "out")
        graph = json.loads((out / "graph.json").read_text(encoding="utf-8"))
        keys = {s["key"] for s in graph["symbols"]}
        self.assertIn("bp:/Game/WBP_Item.WBP_Item_C", keys)
        inherits = {(r["source"], r["target"]) for r in graph["relations"] if r["type"] == "Inherits"}
        self.assertIn(("bp:/Game/WBP_Item.WBP_Item_C", "uclass:/Script/UMG.UserWidget"), inherits)
        hard = {(r["source"], r["target"]) for r in graph["relations"] if r["type"] == "AssetHardRef"}
        self.assertIn(("asset:/Game/WBP_ListView", "asset:/Game/WBP_Item"), hard)
        self.assertTrue(all(r["status"] in ("verified", "rule", "inferred", "unknown") for r in graph["relations"]))
        for name in ("report.html", "index.db", "class_uml.puml", "findings.json", "quality.json", "statemonitor.json", "features.json"):
            self.assertTrue((out / name).exists(), name)
        self.assertFalse((out / "flows").exists(), "the feature view replaced the Mermaid exec graphs")

    def test_deterministic_output(self):
        a = self.run_cli(self.tmp / "a")
        b = self.run_cli(self.tmp / "b")
        for name in ("graph.json", "findings.json", "quality.json", "class_uml.mmd", "features.json"):
            ha = hashlib.sha256((a / name).read_bytes()).hexdigest()
            hb = hashlib.sha256((b / name).read_bytes()).hexdigest()
            self.assertEqual(ha, hb, f"{name} differs between identical runs")

    def test_sqlite_index(self):
        import sqlite3
        out = self.run_cli(self.tmp / "out")
        db = sqlite3.connect(out / "index.db")
        (count,) = db.execute("SELECT COUNT(*) FROM relation WHERE relation_type = 'Inherits'").fetchone()
        db.close()
        self.assertGreater(count, 0)


class ModuleScanTests(TempDir):
    def test_header_locations_for_the_architecture_tree(self):
        write(self.tmp / "Source/Game/UI/ShopWidget.h",
              "#pragma once\nUCLASS(BlueprintType, meta=(DisplayName=\"Shop\"))\nclass GAME_API UShopWidget : public UUserWidget\n{\n};\n"
              "USTRUCT(BlueprintType)\nstruct FShopItem\n{\n};\n")
        write(self.tmp / "Source/Game/GameCharacter.h", "UCLASS()\nclass AGameCharacter : public ACharacter {};\n")
        write(self.tmp / "Source/Game/Plain.h", "class FNotReflected {};\n")
        write(self.tmp / "Plugins/glTFRuntime/Source/glTFRuntime/Public/glTFRuntimeAsset.h",
              "UCLASS(BlueprintType)\nclass GLTFRUNTIME_API UglTFRuntimeAsset : public UObject {};\n")
        write(self.tmp / "Plugins/glTFRuntime/Intermediate/Build/x.generated.h", "UCLASS()\nclass UIgnored : public UObject {};\n")
        found = analyze.scan_headers(self.tmp)
        self.assertEqual(found["ShopWidget"], "Source/Game/UI/ShopWidget.h")
        self.assertEqual(found["ShopItem"], "Source/Game/UI/ShopWidget.h")
        self.assertEqual(found["GameCharacter"], "Source/Game/GameCharacter.h")
        self.assertEqual(found["glTFRuntimeAsset"], "Plugins/glTFRuntime/Source/glTFRuntime/Public/glTFRuntimeAsset.h",
                         "reflection drops the prefix even before a lower-case letter")
        self.assertNotIn("NotReflected", found)
        self.assertNotIn("Ignored", found)

    def test_build_cs_dependencies_and_cycle(self):
        write(self.tmp / "P.uproject", json.dumps({"Modules": [{"Name": "Game"}]}))
        write(self.tmp / "Source/Game/Game.Build.cs",
              'PublicDependencyModuleNames.AddRange(new string[] { "Core", "Ui" });\n'
              '// PrivateDependencyModuleNames.Add("Commented");\n')
        write(self.tmp / "Source/Ui/Ui.Build.cs", 'PrivateDependencyModuleNames.Add("Game");\n')
        g = analyze.Graph()
        deps = analyze.scan_modules(self.tmp / "P.uproject", g)
        self.assertEqual(deps["Game"], {"Core", "Ui"})
        self.assertNotIn("Commented", deps["Game"])
        self.assertTrue(g.symbols["module:Core"]["external"])
        self.assertFalse(g.symbols["module:Ui"]["external"])
        ctx = {"module_deps": deps, "asset_hard": {}, "meta": {}, "tick_users": [], "asset_class": {}}
        result = analyze.run_checks(g, ctx)
        self.assertEqual(result["verdict"], "fail")
        self.assertEqual(result["findings"][0]["rule"], "module-cycle")


CHARACTER_CPP = """
#include "HeroCharacter.h"

void AHeroCharacter::BeginPlay()
{
	Super::BeginPlay();
	// a comment with Fake(); calls and { braces
	ResetHealth();
	GetWorld()->GetTimerManager().SetTimer(RegenTimer, this, &AHeroCharacter::Regen, 1.0f, true);
}

void AHeroCharacter::SetupPlayerInputComponent(UInputComponent* PlayerInputComponent)
{
	if (UEnhancedInputComponent* Input = Cast<UEnhancedInputComponent>(PlayerInputComponent))
	{
		Input->BindAction(JumpAction, ETriggerEvent::Started, this, &AHeroCharacter::DoJump);
		Input->BindAction(FireAction, ETriggerEvent::Triggered, this, &AHeroCharacter::Fire);
	}
	Hitbox->OnComponentBeginOverlap.AddDynamic(this, &AHeroCharacter::OnHitboxOverlap);
}

void AHeroCharacter::DoJump()
{
	if (bCanJump && !IsDead())
	{
		Jump();
	}
	else
	{
		PlayFailSound();
	}
	JumpCount += 1;
}

void AHeroCharacter::Fire()
{
	const FVector Muzzle(0.f, 0.f, 10.f);
	for (int32 i = 0; i < Pellets; ++i)
	{
		GetWorld()->SpawnActor<AProjectile>(ProjectileClass, Muzzle, FRotator::ZeroRotator);
	}
}

void AHeroCharacter::ResetHealth() { Health = MaxHealth; }
void AHeroCharacter::Regen() { Health = FMath::Min(Health + 1.f, MaxHealth); }
void AHeroCharacter::OnHitboxOverlap(UPrimitiveComponent* Comp, AActor* Other, UPrimitiveComponent* OtherComp, int32 Index, bool bSweep, const FHitResult& Hit)
{
	TakeHit(Other);
}
void AHeroCharacter::Heal_Implementation(float Amount) { Health += Amount; }
"""


def bp_node(nid, cls, title, **kw):
    return {"id": nid, "class": cls, "title": title, "role": kw.pop("role", "other"), **kw}


class FeatureTests(TempDir):
    """Features: entry points from C++ source and Blueprint graphs, and the steps they run."""

    def build(self):
        write(self.tmp / "Source/Game/HeroCharacter.cpp", CHARACTER_CPP)
        reflection = {"native": [{"path": "/Script/Game.HeroCharacter", "name": "HeroCharacter", "super": "/Script/Engine.Character",
                                  "functions": [{"name": "Heal", "flags": ["Native", "Net", "NetServer"]},
                                                {"name": "DoJump", "flags": ["Native", "BlueprintCallable"]}]}],
                      "blueprint": []}
        graph = {"name": "EventGraph", "kind": "event", "nodes": [
            bp_node("e1", "K2Node_Event", "BeginPlay 이벤트", role="event", member="ReceiveBeginPlay"),
            bp_node("b1", "K2Node_IfThenElse", "Branch"),
            bp_node("c1", "K2Node_CallFunction", "Do Jump", role="call", member="DoJump", memberOwner="/Script/Game.HeroCharacter"),
            bp_node("c2", "K2Node_CallFunction", "Print String", role="call", member="PrintString",
                    memberOwner="/Script/Engine.KismetSystemLibrary"),
            bp_node("e2", "K2Node_Event", "Tick 이벤트", role="event", member="ReceiveTick"),   # unwired: not a feature
            bp_node("e3", "K2Node_ComponentBoundEvent", "On Component Begin Overlap (Box)", role="event"),
            bp_node("s1", "K2Node_VariableSet", "Set", member="Score"),
        ], "links": [
            {"from": "e1", "fromPin": "then", "to": "b1", "toPin": "execute", "kind": "exec"},
            {"from": "b1", "fromPin": "then", "to": "c1", "toPin": "execute", "kind": "exec"},
            {"from": "b1", "fromPin": "else", "to": "c2", "toPin": "execute", "kind": "exec"},
            {"from": "e3", "fromPin": "then", "to": "s1", "toPin": "execute", "kind": "exec"},
        ]}
        bp = {"asset": "/Game/BP_Hero.BP_Hero", "generatedClass": "/Game/BP_Hero.SKEL_BP_Hero_C",
              "parent": "/Script/Game.HeroCharacter", "graphs": [graph]}
        return features.build_features({"reflection": reflection, "blueprints": [bp]}, self.tmp, [])

    def test_cpp_entry_points_by_category(self):
        doc = self.build()
        hero = next(c for c in doc["classes"] if c["key"] == "uclass:/Script/Game.HeroCharacter")
        by_name = {f["name"]: f for f in hero["features"]}
        self.assertEqual(by_name["BeginPlay"]["category"], "lifecycle")
        self.assertEqual(by_name["Jump · Started"]["category"], "input")
        self.assertEqual(by_name["Fire · Triggered"]["category"], "input")
        self.assertEqual(by_name["Hitbox.OnComponentBeginOverlap"]["category"], "collision")
        self.assertEqual(by_name["타이머 → Regen"]["category"], "timer")
        self.assertEqual(by_name["Heal"]["category"], "network")
        self.assertTrue(by_name["BeginPlay"]["where"].startswith("Source/Game/HeroCharacter.cpp:"))
        self.assertTrue(all(f["estimated"] for f in hero["features"]))
        self.assertNotIn("DoJump", by_name, "a bound input handler is not listed again as a public function")
        texts = [s["text"] for s in by_name["BeginPlay"]["steps"]]
        self.assertIn("ResetHealth", texts)
        self.assertNotIn("Fake", " ".join(texts), "comments are not code")

    def test_cpp_flow_has_branches_loops_and_expansion(self):
        doc = self.build()
        hero = next(c for c in doc["classes"] if c["key"] == "uclass:/Script/Game.HeroCharacter")
        jump = next(f for f in hero["features"] if f["name"] == "Jump · Started")
        call = jump["steps"][0]
        self.assertEqual(call["text"], "DoJump")
        branch = call["inner"][0]
        self.assertEqual(branch["kind"], "branch")
        self.assertEqual([b["label"] for b in branch["branches"]], ["참", "거짓"])
        self.assertEqual(branch["branches"][0]["steps"][0]["text"], "Jump")
        self.assertEqual(branch["branches"][1]["steps"][0]["text"], "PlayFailSound")
        self.assertEqual(call["inner"][1], {"kind": "set", "text": "설정 JumpCount", "estimated": True})
        fire = next(f for f in hero["features"] if f["name"] == "Fire · Triggered")
        inner = fire["steps"][0]["inner"]
        self.assertNotIn("Muzzle", [s["text"] for s in inner], "a declared variable is not a call")
        loop = next(s for s in inner if s["kind"] == "loop")
        self.assertEqual(loop["branches"][0]["steps"][0]["kind"], "spawn")

    def test_blueprint_events_walk_exec_wires_into_cpp(self):
        doc = self.build()
        bp = next(c for c in doc["classes"] if c["key"] == "bp:/Game/BP_Hero.BP_Hero_C")
        self.assertEqual(bp["name"], "BP_Hero")
        self.assertEqual(bp["parent"], "uclass:/Script/Game.HeroCharacter")
        names = [f["name"] for f in bp["features"]]
        self.assertNotIn("Tick 이벤트", names, "an unwired default event does nothing")
        begin = next(f for f in bp["features"] if f["name"] == "BeginPlay 이벤트")
        self.assertEqual(begin["category"], "lifecycle")
        branch = begin["steps"][0]
        self.assertEqual(branch["kind"], "branch")
        labels = {b["label"]: b["steps"] for b in branch["branches"]}
        self.assertEqual(set(labels), {"참", "거짓"})
        jump = labels["참"][0]
        self.assertEqual(jump["target"], "uclass:/Script/Game.HeroCharacter")
        self.assertEqual(jump["inner"][0]["kind"], "branch", "the BP call continues into the C++ body")
        overlap = next(f for f in bp["features"] if f["name"].startswith("On Component Begin Overlap"))
        self.assertEqual(overlap["category"], "collision")
        self.assertEqual(overlap["steps"], [{"kind": "set", "text": "설정 Score"}])

    def test_report_section(self):
        html_text = features.render_html(self.build())
        self.assertIn("<h2>기능</h2>", html_text)
        self.assertIn("Jump · Started", html_text)
        self.assertIn("C++ 소스 추정", html_text)


def feat(fid, name, category, steps, owner="Hero"):
    return {"id": fid, "name": name, "category": category, "trigger": name, "owner": owner, "source": "cpp", "where": "x", "steps": steps}


def call(text, inner=None, **kw):
    return {"kind": "call", "text": text, **({"inner": inner} if inner else {}), **kw}


class BehaviorTests(unittest.TestCase):
    """Entry points grouped into what the class does (Jump, Move, Open Door)."""

    def jump_classes(self):
        multi = [{"kind": "branch", "text": "조건: !GetCharacterMovement()->IsFalling()", "branches": [{"label": "참", "steps": [call("Jump")]}]},
                 {"kind": "branch", "text": "조건: !bHasDoubleJumped", "branches": [{"label": "참", "steps": [
                     call("Jump"), {"kind": "set", "text": "설정 bHasDoubleJumped"}]}]}]
        start = [call("MultiJump", multi)]
        hero = {"key": "uclass:/Script/G.Hero", "name": "Hero", "kind": "class", "features": [
            feat("h#0", "Jump · Started", "input", [call("DoJumpStart", start)]),
            feat("h#1", "Jump · Completed", "input", [call("DoJumpEnd", [call("StopJumping")])]),
            feat("h#2", "타이머 → ResetWallJump", "timer", [call("ResetWallJump", [{"kind": "set", "text": "설정 bHasWallJumped"}])]),
            feat("h#3", "Landed", "lifecycle", [{"kind": "set", "text": "설정 bHasDoubleJumped"}]),
            feat("h#4", "Move · Triggered", "input", [call("DoMove", [call("AddMovementInput")])]),
            feat("h#5", "EndPlay", "lifecycle", [call("ClearTimer")]),
        ]}
        bp = {"key": "bp:/Game/BP_Hero.BP_Hero_C", "name": "BP_Hero", "kind": "blueprint", "parent": "uclass:/Script/G.Hero", "features": [
            feat("b#0", "Touch Jump Start 이벤트", "interface", [call("Hero.DoJumpStart", start, target="uclass:/Script/G.Hero")], "BP_Hero"),
            feat("b#1", "ActorBeginOverlap 이벤트", "collision", [call("Open Door")], "BP_Hero"),
            feat("b#2", "Open Door", "event", [{"kind": "timer", "text": "타임라인 Door"}], "BP_Hero"),
        ]}
        classes = {hero["key"]: hero, bp["key"]: bp}
        behaviors.infer(classes)
        return hero, bp

    def test_entry_points_of_one_behavior_are_grouped(self):
        hero, _ = self.jump_classes()
        by_name = {b["nameEn"]: b for b in hero["behaviors"]}
        jump = by_name["Jump"]
        self.assertEqual(jump["name"], "점프")
        self.assertEqual(set(jump["features"]), {"h#0", "h#1", "h#2", "h#3", "b#0"},
                         "input pressed/released, the child BP's touch event, the timer and Landed (shared state) are one behavior")
        self.assertTrue(jump["player"])
        self.assertEqual(by_name["Move"]["features"], ["h#4"])
        self.assertEqual(by_name["Lifecycle"]["features"], ["h#5"])
        self.assertEqual(hero["behaviors"][-1]["nameEn"], "Lifecycle", "lifecycle comes last")

    def test_core_function_and_its_cases(self):
        hero, _ = self.jump_classes()
        jump = next(b for b in hero["behaviors"] if b["nameEn"] == "Jump")
        self.assertEqual(jump["primary"], "MultiJump", "followed through DoJumpStart to the function with the logic")
        whens = [c["when"] for c in jump["cases"]]
        self.assertIn("!bHasDoubleJumped", whens)
        self.assertIn("bHasDoubleJumped", jump["writes"])
        self.assertNotIn("GetCharacterMovement", " ".join(jump["states"]), "calls are not states")

    def test_engine_event_is_named_by_what_it_calls(self):
        _, bp = self.jump_classes()
        door = next(b for b in bp["behaviors"] if b["nameEn"] == "Open Door")
        self.assertEqual(door["name"], "문 열기", "Korean puts the verb last")
        self.assertEqual(set(door["features"]), {"b#1", "b#2"})

    def test_words(self):
        self.assertEqual(behaviors.stem("DoJumpStart"), ("jump",))
        self.assertEqual(behaviors.stem("ChargedAttackPressed"), ("charged", "attack"))
        self.assertEqual(behaviors.stem("CloseButton.OnClicked"), (), "an event suffix alone names nothing")
        self.assertEqual(behaviors.display(("toggle", "camera")), ("카메라 전환", "Toggle Camera"))


class ClassModelTests(unittest.TestCase):
    def graph(self):
        g = analyze.Graph()
        g.symbol("class:/Script/Engine.Actor", "class", "Actor", external=True, module="Engine")
        for folder in ("/Game/A/BP_Door", "/Game/B/BP_Door"):   # same class name in two folders
            key = g.symbol(f"bp:{folder}.BP_Door_C", "blueprint", "BP_Door_C", package=folder, asset_class="Blueprint",
                           properties=[{"name": "Open Speed ", "type": "double"}], functions=["Open Door"])
            g.relate(key, "class:/Script/Engine.Actor", "Inherits", "parent")
        g.symbol("bp:/Game/A/BP_Empty.BP_Empty_C", "blueprint", "BP_Empty_C", package="/Game/A/BP_Empty")
        return g

    def test_mermaid_has_no_empty_class_body(self):
        mmd, _ = analyze.class_diagram(self.graph())
        self.assertIn("class BP_Empty_C\n", mmd + "\n")
        self.assertNotRegex(mmd, r"\{\s*\}")   # Mermaid 10 rejects "class X {" + "}"

    def test_xmi_packages_keep_same_names_apart(self):
        import xml.etree.ElementTree as ET
        root = ET.fromstring(analyze.class_xmi(self.graph(), "P"))
        t = "{http://schema.omg.org/spec/XMI/2.1}type"
        classes = [e for e in root.iter() if e.get(t) == "uml:Class"]
        self.assertEqual(sorted(c.get("name") for c in classes), ["Actor", "BP_Door_C", "BP_Door_C", "BP_Empty_C"])
        parents = {}
        for pkg in (e for e in root.iter() if e.get(t) == "uml:Package"):
            for child in pkg:
                if child.get(t) == "uml:Class":
                    parents.setdefault(child.get("name"), set()).add(pkg.get("name"))
        self.assertEqual(parents["BP_Door_C"], {"A", "B"})
        self.assertEqual(parents["Actor"], {"Engine"})
        gens = [e for e in root.iter() if e.get(t) == "uml:Generalization"]
        self.assertEqual(len(gens), 2)
        attr = next(e for e in root.iter() if e.get(t) == "uml:Property")
        self.assertEqual(attr.get("name"), "Open Speed")


# =============================================================================== quality checks

class QualityTests(TempDir):
    def ctx(self, **extra):
        base = {"roots": ["/Game"], "asset_class": {}, "asset_hard": {}, "asset_soft": {},
                "bp_index": {}, "project_file": write(self.tmp / "P.uproject", "{}")}
        base.update(extra)
        return base

    def test_load_config_merges_sections(self):
        a = write(self.tmp / "a.json", json.dumps({"naming": {"forbidSpaces": True, "prefixes": {"Blueprint": ["BP_"]}}}))
        b = write(self.tmp / "b.json", json.dumps({"naming": {"forbidSpaces": False}}))
        cfg = quality.load_config([a, b, self.tmp / "missing.json"])
        self.assertFalse(cfg["naming"]["forbidSpaces"])
        self.assertEqual(cfg["naming"]["prefixes"]["Blueprint"], ["BP_"])

    def test_naming_rules(self):
        cfg = {"naming": {"prefixes": {"Blueprint": ["BP_"], "World": []}, "forbidAssetsAtContentRoot": True,
                          "forbidSpaces": True, "forbidNonAsciiNames": True, "ignoreFolders": ["/Game/Developers"]}}
        ctx = self.ctx(asset_class={
            "/Game/Chars/BP_Hero": "/Script/Engine.Blueprint",
            "/Game/Chars/Hero": "/Script/Engine.Blueprint",
            "/Game/BP_Root": "/Script/Engine.Blueprint",
            "/Game/Maps/My Map": "/Script/Engine.World",
            "/Game/Maps/맵": "/Script/Engine.World",
            "/Game/Developers/x/Thing": "/Script/Engine.Blueprint",
        })
        findings, data = quality.check_naming(ctx, cfg)
        bad = {v["asset"]: v["problems"] for v in data["violations"]}
        self.assertNotIn("/Game/Chars/BP_Hero", bad)
        self.assertIn("/Game/Chars/Hero", bad)
        self.assertIn("콘텐츠 루트에 직접 위치", bad["/Game/BP_Root"])
        self.assertIn("이름에 공백", bad["/Game/Maps/My Map"])
        self.assertIn("이름에 비ASCII 문자", bad["/Game/Maps/맵"])
        self.assertNotIn("/Game/Developers/x/Thing", bad)
        self.assertEqual(findings[0]["severity"], "warn")

    def test_unused_assets_and_redirectors(self):
        write(self.tmp / "Config/DefaultEngine.ini", "GameDefaultMap=/Game/Maps/Start.Start\n")
        ctx = self.ctx(asset_class={
            "/Game/Maps/Start": "/Script/Engine.World",
            "/Game/Maps/Other": "/Script/Engine.World",
            "/Game/UI/W_Hud": "/Script/UMGEditor.WidgetBlueprint",
            "/Game/UI/W_Old": "/Script/UMGEditor.WidgetBlueprint",
            "/Game/UI/W_Font": "/Script/Engine.Font",
            "/Game/UI/Redir": "/Script/CoreUObject.ObjectRedirector",
        }, asset_hard={"/Game/Maps/Start": {"/Game/UI/W_Hud"}}, asset_soft={"/Game/UI/W_Hud": {"/Game/UI/W_Font"}})
        findings, data = quality.check_unused(ctx, {"unused": {}})
        self.assertEqual(data["unused"], ["/Game/UI/W_Old"])
        self.assertEqual(data["redirectors"], ["/Game/UI/Redir"])
        self.assertIn("/Game/Maps/Start", data["iniRoots"])
        self.assertEqual({f["rule"] for f in findings}, {"unused-asset", "redirector"})

    def test_unused_roots_from_cook_folders_and_source_paths(self):
        """LN-4: assets cooked by DirectoriesToAlwaysCook or loaded by a /Game path in C++ are not delete candidates."""
        import lens_flow
        write(self.tmp / "Config/DefaultGame.ini", "[/Script/UnrealEd.ProjectPackagingSettings]\n"
                                                   '+MapsToCook=(FilePath="/Game/Maps/L_Start")\n'
                                                   '+DirectoriesToAlwaysCook=(Path="/Game/UI/AreaEditor")\n')
        write(self.tmp / "Source/Game/Settings.h",
              'FSoftClassPath HudWidget = FSoftClassPath(TEXT("/Game/UI/WBP_Hud.WBP_Hud_C"));\n// "/Game/UI/WBP_Old"\n')
        ctx = self.ctx(asset_class={
            "/Game/Maps/L_Start": "/Script/Engine.World",
            "/Game/UI/AreaEditor/WBP_AreaEditor": "/Script/UMGEditor.WidgetBlueprint",
            "/Game/UI/AreaEditor/T_Icon": "/Script/Engine.Texture2D",
            "/Game/UI/WBP_Hud": "/Script/UMGEditor.WidgetBlueprint",
            "/Game/UI/T_HudIcon": "/Script/Engine.Texture2D",
            "/Game/UI/WBP_Old": "/Script/UMGEditor.WidgetBlueprint",
        }, asset_hard={"/Game/UI/WBP_Hud": {"/Game/UI/T_HudIcon"}}, source_refs=lens_flow.scan_source(self.tmp))
        findings, data = quality.check_unused(ctx, {"unused": {}})
        self.assertEqual(data["unused"], ["/Game/UI/WBP_Old"])                     # a path in a comment is no root
        self.assertEqual(data["cookDirs"], ["/Game/UI/AreaEditor"])
        self.assertEqual(data["sourceRoots"], ["/Game/UI/WBP_Hud"])
        self.assertEqual(findings[0]["itemMessage"], "도달할 수 없는 에셋 (삭제 후보)")

    def test_scope_leaves_out_third_party_and_dwookit_content(self):
        """LN-5: plugins excluded by .gitignore, dwookit's __ plugins and outside mounts are not the project's own."""
        if not shutil.which("git"):
            self.skipTest("git not installed")
        subprocess.run(["git", "init", "-q", str(self.tmp)], check=True)
        write(self.tmp / ".gitignore", "Plugins/Vendor/\n")
        write(self.tmp / "Plugins/Vendor/Vendor.uplugin", json.dumps({"Modules": [{"Name": "VendorRuntime"}]}))
        write(self.tmp / "Plugins/MyTools/MyTools.uplugin", json.dumps({"Modules": [{"Name": "MyToolsRuntime"}]}))
        write(self.tmp / "Plugins/__DwoCanvas/DwoCanvas.uplugin", json.dumps({"Modules": [{"Name": "DwoCanvasRuntime"}]}))
        cfg = json.loads((ROOT / "config" / "default.json").read_text(encoding="utf-8"))
        self.assertTrue(cfg["scope"]["ownContentOnly"])                            # the default: own content only
        roots = ["/Game", "/Vendor", "/MyTools", "/DwoCanvas", "/EnginePlugin"]
        scope = quality.content_scope(self.tmp, cfg, roots)
        self.assertEqual(scope["own"], ["/Game", "/MyTools"])
        self.assertEqual(sorted(scope["other"]), ["/DwoCanvas", "/EnginePlugin", "/Vendor"])
        self.assertIn(".gitignore", scope["other"]["/Vendor"])
        self.assertEqual(scope["otherModules"], ["DwoCanvasRuntime", "VendorRuntime"])
        self.assertTrue(quality.in_scope(scope, "uclass:/Script/MyToolsRuntime.Thing"))
        self.assertFalse(quality.in_scope(scope, "uclass:/Script/VendorRuntime.Thing"))
        self.assertFalse(quality.in_scope(scope, "map:/Vendor/Tests/Maps/Cube"))

        assets = {"/Game/Hero": "/Script/Engine.Blueprint", "/Vendor/Pawn": "/Script/Engine.Blueprint",
                  "/Vendor/Sub/Old": "/Script/CoreUObject.ObjectRedirector", "/MyTools/Tool": "/Script/Engine.Blueprint"}
        ctx = self.ctx(asset_class=assets, roots=roots, scope=scope)
        cfg["naming"]["prefixes"] = {"Blueprint": ["BP_"]}
        findings, data = quality.check_naming(ctx, cfg)
        self.assertEqual([v["asset"] for v in data["violations"]], ["/Game/Hero", "/MyTools/Tool"])
        _, data = quality.check_unused(ctx, cfg)
        self.assertEqual((data["unused"], data["redirectors"]), (["/Game/Hero", "/MyTools/Tool"], []))
        g = analyze.Graph()
        result = analyze.run_checks(g, {"module_deps": {}, "asset_hard": {}, "meta": {}, "asset_class": assets, "scope": scope,
                                        "tick_users": [{"blueprint": "Pawn", "graph": "EventGraph", "node": "1", "package": "/Vendor/Pawn"},
                                                       {"blueprint": "Hero", "graph": "EventGraph", "node": "2", "package": "/Game/Hero"}]})
        ticks = [f for f in result["findings"] if f["rule"] == "tick-usage"]
        self.assertEqual([f["items"] for f in ticks], [[{"blueprint": "Hero", "graph": "EventGraph", "node": "2"}]])
        self.assertEqual(scope["leftOut"], {"naming": 1, "unused-asset": 1, "redirector": 1, "tick-usage": 1})
        summary = quality.scope_summary(scope)
        self.assertIn("검출 항목 4개", summary)
        self.assertIn("/Vendor (Plugins/Vendor: .gitignore에서 제외한 플러그인)", summary)
        # ownMounts moves a plugin back; ownContentOnly false checks everything
        back = quality.content_scope(self.tmp, {"scope": {"ownMounts": ["/Vendor"]}}, roots)
        self.assertTrue(quality.in_scope(back, "uclass:/Script/VendorRuntime.Thing"))
        everything = quality.content_scope(self.tmp, {"scope": {"ownContentOnly": False}}, roots)
        self.assertTrue(quality.in_scope(everything, "/DwoCanvas/M_Shape"))

    def test_complexity_handles_cycles_and_thresholds(self):
        nodes = [{"id": str(i), "class": "K2Node_CallFunction"} for i in range(6)]
        nodes.append({"id": "b", "class": "K2Node_IfThenElse"})
        links = [{"from": str(i), "to": str(i + 1), "kind": "exec"} for i in range(5)]
        links.append({"from": "5", "to": "0", "kind": "exec"})  # loop back
        bp = {"asset": "/Game/BP_Loop.BP_Loop", "graphs": [{"name": "EventGraph", "kind": "event", "nodes": nodes, "links": links}]}
        findings, data = quality.check_complexity(self.ctx(bp_index={"bp:x": bp}),
                                                  {"complexity": {"warnNodesPerGraph": 5, "warnBranchesPerGraph": 5, "warnExecChainLength": 100}})
        row = data["graphs"][0]
        self.assertEqual(row["nodes"], 7)
        self.assertEqual(row["branches"], 1)
        self.assertEqual(row["execChain"], 6)
        self.assertEqual(row["over"], ["노드 수"])
        self.assertEqual(findings[0]["rule"], "bp-complexity")

    def test_state_monitor_detection(self):
        write(self.tmp / "P.uproject", json.dumps({"Plugins": [{"Name": "StateMonitor", "Enabled": True}]}))
        write(self.tmp / "Plugins/StateMonitor/StateMonitor.uplugin", "{}")
        write(self.tmp / "Plugins/__DwoLensInspector/StateMonitor.uplugin", "{}")  # never counted
        write(self.tmp / "Source/Game/Hud.cpp",
              '#include "StateMonitorSubsystem.h"\n'
              'void F(UObject* W) {\n'
              '  UStateMonitorSubsystem::Get(W)->Submit(TEXT("Player"), State);\n'
              '  UStateMonitorLibrary::SubmitStructSnapshot(W, TEXT("Wave"), FText(), T, &D);\n'
              '}\n')
        bp = {"asset": "/Game/BP_A.BP_A", "graphs": [{"name": "EventGraph", "nodes": [
            {"id": "n1", "role": "call", "member": "SubmitStateSnapshot", "memberOwner": "/Script/StateMonitor.StateMonitorLibrary"}]}]}
        findings, data = quality.check_state_monitor(self.ctx(bp_index={"bp:a": bp}), {"stateMonitor": {}})
        self.assertTrue(data["present"] and data["enabled"])
        self.assertEqual(data["sourceIds"], ["Player", "Wave"])
        self.assertEqual(len([r for r in data["cppRefs"] if r["submit"]]), 2)
        self.assertEqual(len(data["bpCalls"]), 1)
        self.assertEqual(data["testFilter"], "StateMonitor.")
        self.assertEqual(findings[0]["rule"], "state-monitor")

    def test_dwo_state_monitor_detection(self):
        # dwookit installs the renamed plugin as Plugins/__DwoStateMonitor; BP nodes reference /Script/DwoStateMonitor.
        write(self.tmp / "P.uproject", json.dumps({"Plugins": []}))
        write(self.tmp / "Plugins/__DwoStateMonitor/DwoStateMonitor.uplugin", "{}")
        bp = {"asset": "/Game/BP_A.BP_A", "graphs": [{"name": "EventGraph", "nodes": [
            {"id": "n1", "role": "call", "member": "SubmitStateSnapshot", "memberOwner": "/Script/DwoStateMonitor.StateMonitorLibrary"},
            {"id": "n2", "role": "call", "member": "WatchStateObject", "memberOwner": "/Script/StateMonitor.StateMonitorLibrary"}]}]}
        cfg = json.loads((ROOT / "config" / "default.json").read_text(encoding="utf-8"))
        findings, data = quality.check_state_monitor(self.ctx(bp_index={"bp:a": bp}), cfg)
        self.assertTrue(data["present"] and data["enabled"])
        self.assertEqual(data["plugin"].replace("\\", "/"), "Plugins/__DwoStateMonitor/DwoStateMonitor.uplugin")
        self.assertEqual(len(data["bpCalls"]), 2, "assets saved against the old module still count")
        self.assertEqual(data["testFilter"], "StateMonitor.")

    def test_state_monitor_absent(self):
        findings, data = quality.check_state_monitor(self.ctx(), {"stateMonitor": {}})
        self.assertFalse(data["present"])
        self.assertIsNone(data["testFilter"])
        self.assertEqual(findings, [])


# =============================================================================== verify line

class VerifyTests(TempDir):
    def automation(self, tests):
        index = {"succeeded": sum(t["state"] == "Success" for t in tests), "succeededWithWarnings": 0,
                 "failed": sum(t["state"] == "Fail" for t in tests), "notRun": 0, "tests": tests}
        path = write(self.tmp / "run/automation/index.json", "")
        path.write_bytes(b"\xef\xbb\xbf" + json.dumps(index).encode("utf-8"))  # UE writes a BOM

    def test_worst_ignores_info(self):
        self.assertEqual(verify.worst(["pass", "info"]), "pass")
        self.assertEqual(verify.worst(["pass", "warn", "fail"]), "fail")
        self.assertEqual(verify.worst([]), "pass")

    def test_all_pass(self):
        write(self.tmp / "run/compile.log", "[2026.10.27-16.40.57:829][  0]LogBlueprint: Display: ok\n")
        write(self.tmp / "run/datavalidation.log", "")
        self.automation([{"fullTestPath": "Project.A", "state": "Success", "entries": []}])
        result = verify.verify(self.tmp / "run", None)
        self.assertEqual(result["verdict"], "pass")
        self.assertEqual([s["verdict"] for s in result["steps"]], ["pass", "pass", "pass"])

    def test_failed_test_and_compile_error(self):
        write(self.tmp / "run/compile.log", "[2026.10.27-16.40.57:829][  0]LogBlueprint: Error: [Compiler] broken\n")
        self.automation([{"fullTestPath": "Project.A", "state": "Fail",
                          "entries": [{"event": {"type": "Error", "message": "expected 1"}}]}])
        result = verify.verify(self.tmp / "run", None)
        steps = {s["id"]: s for s in result["steps"]}
        self.assertEqual(steps["V1"]["verdict"], "warn")  # errors without a baseline are reported, not new
        self.assertEqual(steps["V2"]["verdict"], "skip")
        self.assertEqual(steps["V3"]["verdict"], "fail")
        self.assertEqual(steps["V3"]["automation"]["tests"][0]["errors"], ["expected 1"])
        self.assertEqual(result["verdict"], "fail")

    def test_no_matching_tests_is_info(self):
        self.automation([])
        result = verify.verify(self.tmp / "run", None)
        self.assertEqual({s["id"]: s["verdict"] for s in result["steps"]}["V3"], "info")
        self.assertEqual(result["verdict"], "pass")

    def test_automation_log_without_report_fails(self):
        write(self.tmp / "run/automation.log", "crashed before writing the report")
        result = verify.verify(self.tmp / "run", None)
        self.assertEqual({s["id"]: s["verdict"] for s in result["steps"]}["V3"], "fail")

    def test_render_mode_is_recorded_and_shown(self):
        # verify.nullrhi false: dwookit.ps1 writes 'window'; the step and both reports carry it
        write(self.tmp / "run/automation-render.txt", "window")
        self.automation([{"fullTestPath": "Project.A", "state": "Success", "entries": []}])
        result = verify.verify(self.tmp / "run", None)
        v3 = {s["id"]: s for s in result["steps"]}["V3"]
        self.assertEqual(v3["render"], "window")
        self.assertNotIn("verify.nullrhi", v3["note"])
        self.assertIn("에디터 창", verify.render_verify(result, "verify-1"))

    def test_failure_without_renderer_points_at_the_setting(self):
        # Lyra's ShooterTests: Niagara spawns nothing under -nullrhi, so the Blueprint reads None and the test fails
        write(self.tmp / "run/automation-render.txt", "nullrhi")
        self.automation([{"fullTestPath": "Project.Functional Tests.ShooterTests.Melee", "state": "Fail",
                          "entries": [{"event": {"type": "Error", "message": "Accessed None trying to read property CallFunc_SpawnSystemAttached_ReturnValue"}}]}])
        v3 = {s["id"]: s for s in verify.verify(self.tmp / "run", None)["steps"]}["V3"]
        self.assertEqual(v3["render"], "nullrhi")
        self.assertIn("verify.nullrhi", v3["note"])

    def test_crash_mid_run_keeps_finished_tests(self):
        # Lyra, rendered: Project.Maps.PIE ended the editor (CEF check) after 2 tests, so no index.json was written
        write(self.tmp / "run/automation.log", "\n".join([
            "[2026.12.23-14.23.09:688][600]LogAutomationController: Display: Test Started. Name={Crouch} Path={Project.Functional Tests.Crouch}",
            "[2026.12.23-14.23.30:769][802]LogAutomationController: Display: Test Completed. Result={Success} Name={Crouch} Path={Project.Functional Tests.Crouch}",
            "[2026.12.23-14.23.30:769][802]LogAutomationController: Display: Test Started. Name={Jump} Path={Project.Functional Tests.Jump}",
            "[2026.12.23-14.24.32:968][716]PIE: Error: 블루프린트 런타임 오류: \"None에 액세스\"",
            "[2026.12.23-14.24.33:700][729]LogAutomationController: Error: Test Completed. Result={Fail} Name={Jump} Path={Project.Functional Tests.Jump}",
            "[2026.12.23-14.25.01:658][937]LogAutomationController: Display: Test Started. Name={PIE} Path={Project.Maps.PIE}",
            "[2026.12.23-14.25.13:070][403]LogWindows: Error: === Critical error: ===",
            "[2026.12.23-14.25.13:070][403]LogWindows: Error: ",
            "[2026.12.23-14.25.13:070][403]LogWindows: Error: Assertion failed: BUseSupportedRHIRenderer() [File:D:\\build\\CEFWebBrowserWindowRHIHelper.cpp] [Line: 241] ",
        ]) + "\n")
        v3 = {s["id"]: s for s in verify.verify(self.tmp / "run", None)["steps"]}["V3"]
        self.assertEqual(v3["verdict"], "fail")
        self.assertEqual(v3["automation"]["summary"]["succeeded"], 1)
        self.assertEqual(v3["automation"]["summary"]["failed"], 2)
        states = {t["name"]: t for t in v3["automation"]["tests"]}
        self.assertEqual(states["Project.Functional Tests.Jump"]["errors"], ['블루프린트 런타임 오류: "None에 액세스"'])
        self.assertIn("BUseSupportedRHIRenderer()", states["Project.Maps.PIE"]["errors"][0])
        self.assertIn("끝난 테스트 2개", v3["note"])
        self.assertIn("멈춘 테스트 Project.Maps.PIE", v3["note"])

    def test_crash_before_any_test(self):
        # -RenderOffscreen on Lyra: Reflex crashed the editor while it started
        write(self.tmp / "run/automation.log", "LogWindows: Error: === Critical error: ===\n"
              "LogWindows: Error: Fatal error!\n"
              "LogWindows: Error: Unhandled Exception: EXCEPTION_ACCESS_VIOLATION writing address 0x0000000000000009\n")
        v3 = {s["id"]: s for s in verify.verify(self.tmp / "run", None)["steps"]}["V3"]
        self.assertEqual(v3["verdict"], "fail")
        self.assertIn("첫 테스트 전에 멈춤", v3["note"])
        self.assertIn("EXCEPTION_ACCESS_VIOLATION", v3["note"])

    def test_older_runs_have_no_render_mode(self):
        self.automation([{"fullTestPath": "Project.A", "state": "Fail", "entries": []}])
        v3 = {s["id"]: s for s in verify.verify(self.tmp / "run", None)["steps"]}["V3"]
        self.assertNotIn("render", v3)
        self.assertEqual(v3["note"], "")


# =============================================================================== runtime lines

class PerfCsvTests(TempDir):
    def csv(self, frames):
        rows = ["EVENTS,FrameTime,GameThreadTime,RenderThreadTime,RHIThreadTime"]
        rows += [f",{ft},{ft / 2},{ft / 3},1.0" for ft in frames]
        rows += ["EVENTS,FrameTime,GameThreadTime,RenderThreadTime,RHIThreadTime",
                 "[HasHeaderRowAtEnd],1,[platform],Windows,[config],Development"]
        return write(self.tmp / "p.csv", "\n".join(rows) + "\n")

    def test_reads_rows_until_trailing_header_and_metadata(self):
        cols = runtime.read_profile_csv(self.csv([10, 20, 30]))
        self.assertEqual(cols["FrameTime"], [10.0, 20.0, 30.0])
        self.assertEqual(cols["RHIThreadTime"], [1.0, 1.0, 1.0])
        self.assertNotIn("EVENTS", cols)  # text-only column dropped

    def test_stats_percentiles_and_hitches(self):
        frames = [10.0] * 90 + [20.0] * 8 + [150.0, 200.0]
        cfg = {"perf": {"warmupFrames": 0, "budgetMs": 33.3, "hitchMs": 100}}
        r = runtime.perf(self.csv(frames), "/Game/M", cfg)
        ft = r["stats"]["FrameTime"]
        self.assertEqual((ft["p50"], ft["p95"], ft["p99"], ft["max"]), (10.0, 20.0, 150.0, 200.0))
        self.assertAlmostEqual(ft["avg"], 14.1, places=2)
        self.assertEqual([h["frame"] for h in r["hitches"]], [98, 99])
        self.assertEqual(r["verdict"], "warn")  # p95 within budget, hitches present
        self.assertEqual(r["frames"], 100)
        self.assertIn("GameThreadTime", r["stats"])

    def test_warmup_is_excluded_and_p95_over_budget_fails(self):
        r = runtime.perf(self.csv([500, 500] + [40] * 20), "/Game/M", {"perf": {"warmupFrames": 2, "hitchMs": 100}})
        self.assertEqual(r["frames"], 20)
        self.assertEqual(r["hitches"], [])
        self.assertEqual(r["verdict"], "fail")

    def test_missing_csv_fails(self):
        self.assertEqual(runtime.perf(None, "/Game/M", {})["verdict"], "fail")

    def test_downsample_keeps_peaks(self):
        values = [1.0] * 1200
        values[777] = 99.0
        out = runtime.downsample(values, 600)
        self.assertEqual(len(out), 600)
        self.assertIn(99.0, out)


class SizesTests(TempDir):
    def test_closure_weights_follow_hard_refs_and_cycles(self):
        graph = {"/Game/A": {"/Game/B"}, "/Game/B": {"/Game/C"}, "/Game/C": {"/Game/B"}, "/Game/D": set()}
        sizes = {"/Game/A": 1, "/Game/B": 10, "/Game/C": 100, "/Game/D": 1000}
        w = runtime.closure_weights(graph, sizes)
        self.assertEqual(w["/Game/A"], (111, 2))
        self.assertEqual(w["/Game/B"], (110, 1))  # B and C load each other
        self.assertEqual(w["/Game/D"], (1000, 0))

    def test_scan_folds_external_actors_and_ranks(self):
        c = self.tmp / "proj/Content"
        for rel, n in (("Maps/L_Main.umap", 100), ("__ExternalActors__/Maps/L_Main/0/AB/X1.uasset", 50),
                       ("Props/SM_Rock.uasset", 30), ("Props/SM_Rock.ubulk", 300), ("Props/T_Rock.uasset", 20),
                       ("readme.txt", 999)):
            (c / rel).parent.mkdir(parents=True, exist_ok=True)
            (c / rel).write_bytes(b"x" * n)
        graph = {"relations": [
            {"source": "asset:/Game/Maps/L_Main", "target": "asset:/Game/Props/SM_Rock", "type": "AssetHardRef"},
            {"source": "asset:/Game/Props/SM_Rock", "target": "asset:/Game/Props/T_Rock", "type": "AssetHardRef"},
            {"source": "asset:/Game/Props/T_Rock", "target": "asset:/Game/Maps/L_Main", "type": "AssetSoftRef"}]}
        r = runtime.sizes(self.tmp / "proj", {"sizes": {"warnAssetMB": 200 / 1048576}}, graph)
        self.assertEqual(r["totalBytes"], 500)
        self.assertEqual(r["assetCount"], 3)
        self.assertEqual(r["largest"][0], {"asset": "/Game/Props/SM_Rock", "bytes": 330})
        self.assertEqual(r["largest"][1], {"asset": "/Game/Maps/L_Main", "bytes": 150})
        self.assertEqual(r["heaviestClosures"][0], {"asset": "/Game/Maps/L_Main", "closureBytes": 500, "closureCount": 2})
        self.assertEqual({t["ext"] for t in r["byType"]}, {".umap", ".uasset", ".ubulk"})
        self.assertEqual(r["verdict"], "warn")
        self.assertEqual({o["asset"] for o in r["overLimit"]}, {"/Game/Props/SM_Rock"})
        self.assertEqual({f["folder"] for f in r["byFolder"]}, {"/Game/Maps", "/Game/Props"})

    def test_list_maps_skips_excluded_and_external(self):
        c = self.tmp / "proj/Content"
        for rel in ("Maps/A.umap", "Developers/me/Test.umap", "__ExternalActors__/Maps/A/0/X.umap", "B.umap"):
            write(c / rel, "")
        maps = runtime.list_maps(self.tmp / "proj", {"smoke": {"exclude": ["/Game/Developers/*"], "maxMaps": 20}})
        self.assertEqual(maps, ["/Game/B", "/Game/Maps/A"])
        self.assertEqual(runtime.list_maps(self.tmp / "proj", {"smoke": {"maxMaps": 1}}), ["/Game/B"])


class SmokeTests(TempDir):
    def run_smoke(self, log_text, **entry):
        log = write(self.tmp / "run/raw/smoke-1.log", log_text)
        e = {"map": "/Game/M", "log": str(log), "exitCode": None, "killed": True, "seconds": 15, **entry}
        write(self.tmp / "run/raw/smoke-runs.json", json.dumps(e))  # a single map arrives as an object
        return runtime.smoke(self.tmp / "run", self.tmp / "proj", {"smoke": {"maxErrors": 0, "maxWarnings": 1}})

    def test_clean_boot_passes(self):
        r = self.run_smoke("[2026.10.27-16.40.57:829][  0]LogInit: Display: ok\n")
        self.assertEqual((r["verdict"], r["maps"][0]["verdict"]), ("pass", "pass"))
        self.assertIsNone(r["maps"][0]["exitCode"])

    def test_ensure_fails(self):
        r = self.run_smoke("[2026.10.27-16.40.58:001][  1]LogOutputDevice: Warning: Ensure condition failed: x [File:a.cpp]\n")
        self.assertEqual(r["maps"][0]["ensures"], 1)
        self.assertEqual(r["verdict"], "fail")

    def test_errors_over_threshold_fail_and_warnings_warn(self):
        self.assertEqual(self.run_smoke("LogTemp: Error: boom\n")["verdict"], "fail")
        r = self.run_smoke("LogTemp: Warning: a\nLogTemp: Warning: b\n")
        self.assertEqual(r["verdict"], "warn")
        self.assertEqual(r["maps"][0]["warnings"], 2)

    def test_crash_exit_and_fatal(self):
        self.assertEqual(self.run_smoke("", exitCode=3, killed=False)["verdict"], "fail")
        r = self.run_smoke("[2026.10.27-16.40.58:001][  1]LogWindows: Error: === Critical error: ===\n")
        self.assertTrue(r["maps"][0]["fatal"])
        self.assertEqual(r["verdict"], "fail")

    def test_start_up_errors_before_the_map_loads_warn_instead_of_failing_every_map(self):
        # Geosync: a CesiumForUnreal module error at engine start failed all four maps
        log = ("LogClass: Error: EnumProperty FCesium::Semantic is not initialized properly.\n"
               "LogLoad: LoadMap: /Game/M?Name=Player\n")
        r = self.run_smoke(log)
        self.assertEqual((r["verdict"], r["maps"][0]["errors"], r["maps"][0]["startupErrors"]), ("warn", 0, 1))
        r = self.run_smoke(log + "LogTemp: Error: the map's own\n")
        self.assertEqual((r["verdict"], r["maps"][0]["errors"]), ("fail", 1))
        log2 = write(self.tmp / "run/raw/smoke-1.log", log)
        strict = runtime.smoke(self.tmp / "run", self.tmp / "proj", {"smoke": {"maxErrors": 0, "maxWarnings": 1, "failOnStartupErrors": True}})
        self.assertEqual(strict["verdict"], "fail", log2)

    def test_a_crash_counts_for_the_map_that_crashed_only(self):
        # FirstFPS: map 12 crashed at the moment map 13 started; the time windows overlap, so both failed
        crash = self.tmp / "proj/Saved/Crashes/UECC-Windows-1_0000"
        write(crash / "CrashContext.runtime-xml",
              "<FGenericCrashContext><RuntimeProperties><ErrorMessage>Assertion failed: GEditor</ErrorMessage>"
              "<TimeOfCrash>639334875103790000</TimeOfCrash></RuntimeProperties></FGenericCrashContext>")
        entries = []
        for i, (start, end, code) in enumerate([(1797890702, 1797890710, 3), (1797890710, 1797890726, None)], 12):
            log = write(self.tmp / f"run/raw/smoke-{i}.log", "LogInit: Display: ok\n")
            entries.append({"map": f"/Game/M{i}", "log": str(log), "exitCode": code, "killed": code is None,
                            "seconds": end - start, "startedAt": start, "endedAt": end})
        write(self.tmp / "run/raw/smoke-runs.json", json.dumps(entries))
        cfg = {"smoke": {"maxErrors": 0, "maxWarnings": 1}}
        write(crash / "smoke-12.log", "copied by the engine")       # the crashed process's log: an exact match
        r = runtime.smoke(self.tmp / "run", self.tmp / "proj", cfg)
        self.assertEqual([m["crashed"] for m in r["maps"]], [True, False])
        self.assertEqual(r["maps"][1]["verdict"], "pass")
        (crash / "smoke-12.log").unlink()                           # no log: the crash time, the inner window first
        r = runtime.smoke(self.tmp / "run", self.tmp / "proj", cfg)
        self.assertEqual(sum(m["crashed"] for m in r["maps"]), 1)

    def test_verdict_rules(self):
        base = {"errors": 0, "warnings": 0, "ensures": 0, "fatal": False, "killed": True, "exitCode": None}
        self.assertEqual(runtime.smoke_verdict(base, 0, 10)[0], "pass")
        self.assertEqual(runtime.smoke_verdict({**base, "errors": 2}, 5, 10)[0], "warn")
        self.assertEqual(runtime.smoke_verdict({**base, "errors": 6}, 5, 10)[0], "fail")
        self.assertEqual(runtime.smoke_verdict({**base, "killed": False, "exitCode": 0}, 0, 10)[0], "warn")
        self.assertEqual(runtime.smoke_verdict({**base, "logFound": False}, 0, 10)[0], "fail")


class BlueprintPseudocodeTests(TempDir):
    """lens_bp.py on real exports (tests/fixtures/bp_export, from the QA project) and small built graphs."""

    FIX = Path(__file__).resolve().parent / "fixtures" / "bp_export"

    def bp(self, rel: str) -> dict:
        name = rel.rsplit("/", 1)[-1]
        return json.loads((self.FIX / rel / f"{name}.json").read_text(encoding="utf-8"))

    def test_door_frame_reads_like_the_graph(self):
        md = lens_bp.render(self.bp("Game/LevelPrototyping/Interactable/Door/BP_DoorFrame"))
        for line in (
            "on BeginPlay():",
            "if isValid(Door):",                                  # validated get
            "Closed Position = Door.RelativeLocation",
            "Door Control.Play()",
            "on Update:",
            "Door Control.Reverse()  # outputs as at L1",          # second timeline input
            "== 0)",                                             # empty int default shown as 0
            "Lerp(A=Closed Position.X",                           # split struct pin
            "LocationX=Door Size.X",                              # BreakVector(V).X -> V.X
            "## timelines",
            "Door Control [0.3s] tracks: float:NewTrack_0",
            "## fn Set Mesh(NewMesh: StaticMesh, RelativeTransform: Transform, Material: MaterialInterface, NewMobility: EComponentMobility)",
            "# Store Door Position",                              # comment box
        ):
            self.assertIn(line, md)
        self.assertNotIn("BreakVector(", md)
        self.assertNotIn("Get()", md)
        # Every label is used, and labels are numbered from L1.
        labels = re.findall(r"^\s*(L\d+):$", md, re.M)
        for label in labels:
            self.assertRegex(md, rf"(goto|at) {label}\b")
        self.assertEqual(labels, [f"L{i + 1}" for i in range(len(labels))])

    def test_pseudocode_is_far_smaller_than_the_export(self):
        rel = "Game/LevelPrototyping/Interactable/Door/BP_DoorFrame"
        size = (self.FIX / rel / "BP_DoorFrame.json").stat().st_size
        self.assertLess(len(lens_bp.render(self.bp(rel)).encode("utf-8")), size / 10)

    def test_jump_pad_cast_and_negated_branch(self):
        md = lens_bp.render(self.bp("Game/LevelPrototyping/Interactable/JumpPad/BP_JumpPad"))
        self.assertIn("if not OtherActor.ActorHasTag(Tag=Exclusion Tag):", md)
        self.assertIn("asCharacter = OtherActor as Character", md)
        self.assertIn("asCharacter.LaunchCharacter(LaunchVelocity=Velocity, bZOverride=true)", md)
        self.assertIn("Velocity: Vector = (X=0,Y=0,Z=800)  [InstanceEditable", md)
        self.assertIn("Cylinder: StaticMeshComponent < DefaultSceneRoot  {StaticMesh=SM_Cylinder", md)

    def test_widget_tree(self):
        md = lens_bp.render(self.bp("Game/AttributeSample/UI/WBP_AttributeAssetItem"))
        self.assertIn("Background: Border (var)\n  Content: VerticalBox\n    ThumbnailBox: SizeBox\n      Thumbnail: Image (var)", md)

    def test_folder_writes_md_index_and_prunes_untracked(self):
        root = self.tmp / "blueprints"
        shutil.copytree(self.FIX, root)
        stale = root / "Game" / "Old" / "BP_Old"
        write(stale / "BP_Old.json", json.dumps({"schema": lens_bp.SCHEMA, "name": "BP_Old"}))
        write(stale / "BP_Old.md", "old")
        mine = write(root / "Game" / "Notes" / "notes.json", "{}")       # not ours: kept
        self.assertEqual(lens_bp.write_folder(root, None), 0)
        self.assertFalse(stale.exists())
        self.assertTrue(mine.exists())
        index = (root / "index.md").read_text(encoding="utf-8")
        self.assertEqual(index.count("| [BP_") + index.count("| [WBP_"), 3)
        self.assertTrue((root / "Game/LevelPrototyping/Interactable/JumpPad/BP_JumpPad/BP_JumpPad.md").exists())

    def test_changed_since_export(self):
        bp = self.bp("Game/LevelPrototyping/Interactable/JumpPad/BP_JumpPad")
        f = write(self.tmp / bp["source"]["file"], "x")
        self.assertTrue(lens_bp.source_changed(bp, self.tmp))
        f.unlink()
        self.assertTrue(lens_bp.source_changed(bp, self.tmp))
        self.assertIsNone(lens_bp.source_changed(bp, None))

    def test_values(self):
        v = lens_bp.format_value
        self.assertEqual(v("/Script/Engine.StaticMesh'/Game/M/SM_Door.SM_Door'"), "SM_Door")
        self.assertEqual(v("/Game/BP/BP_X.BP_X_C"), "BP_X")
        self.assertEqual(v("(X=0.000000,Y=1.500000,Z=0.000000)"), "(X=0,Y=1.5,Z=0)")
        self.assertEqual(v("", {"type": {"category": "int"}}), "0")
        self.assertEqual(v("abc", {"type": {"category": "string"}}), '"abc"')

    # -- built graphs for constructs the fixtures do not have
    @staticmethod
    def node(nid, kind, pins, **extra):
        n = {"id": nid, "kind": kind, "class": extra.pop("cls", "K2Node"), "title": extra.pop("title", nid), "pos": [0, 0], "pins": []}
        for name, direction, cat, links in pins:
            p = {"name": name, "dir": direction, "type": {"category": cat, "text": cat}}
            if links:
                p["links"] = [{"node": a, "pin": b} for a, b in links]
            n["pins"].append(p)
        n.update(extra)
        return n

    def test_loop_sequence_latent_and_cycle(self):
        N = self.node
        graph = {"name": "EventGraph", "kind": "event", "nodes": [
            N("E", "event", [("then", "out", "exec", [("S", "execute")])], title="Event Tick", member="ReceiveTick"),
            N("S", "sequence", [("execute", "in", "exec", [("E", "then")]), ("then_0", "out", "exec", [("F", "execute")]),
                                ("then_1", "out", "exec", [("D", "execute")])]),
            N("G", "get", [("Items", "out", "object", [("F", "Array")])], member="Items", pure=True),
            N("F", "macro", [("execute", "in", "exec", [("S", "then_0")]), ("Array", "in", "object", [("G", "Items")]),
                             ("LoopBody", "out", "exec", [("P", "execute")]), ("Array Element", "out", "object", [("P", "self")]),
                             ("Completed", "out", "exec", [])], member="ForEachLoop"),
            N("P", "call", [("execute", "in", "exec", [("F", "LoopBody")]), ("self", "in", "object", [("F", "Array Element")]),
                            ("then", "out", "exec", [])], member="K2_DestroyActor"),
            N("D", "call", [("execute", "in", "exec", [("S", "then_1"), ("D", "then")]), ("then", "out", "exec", [("D", "execute")])],
              member="Delay", latent=True),
        ]}
        w = lens_bp.Writer(lens_bp.Graph(graph), {})
        text = "\n".join(w.write_event_graph())
        self.assertIn("on Tick():", text)
        self.assertIn("  for arrayElement in Items:\n    arrayElement.DestroyActor()", text)
        self.assertIn("  L1:\n  await Delay()\n  goto L1", text)

    def test_several_targets_split_set_set_output_and_operator_defaults(self):
        # Found by the accuracy benchmark (docs/BP-ACCURACY-BENCH.md): each of these lost or garbled information.
        N = self.node
        graph = {"name": "EventGraph", "kind": "event", "nodes": [
            N("E", "event", [("then", "out", "exec", [("A", "execute")])], title="Event Tick", member="ReceiveTick"),
            N("L", "get", [("Trail_L", "out", "object", [("A", "self")])], member="Trail_L", pure=True),
            N("R", "get", [("Trail_R", "out", "object", [("A", "self")])], member="Trail_R", pure=True),
            # one call node, two targets
            N("A", "call", [("execute", "in", "exec", [("E", "then")]), ("self", "in", "object", [("L", "Trail_L"), ("R", "Trail_R")]),
                            ("then", "out", "exec", [("S", "execute")])], member="Activate"),
            N("T", "call", [("LocationX", "out", "real", [("S", "Loc_X")]), ("LocationY", "out", "real", [("S", "Loc_Y")])],
              member="GetTouch", pure=True),
            # a struct variable set through its split pins
            N("S", "set", [("execute", "in", "exec", [("A", "then")]), ("then", "out", "exec", [("F", "execute")]),
                           ("Loc", "in", "struct", []), ("Loc_X", "in", "real", [("T", "LocationX")]),
                           ("Loc_Y", "in", "real", [("T", "LocationY")]), ("Output_Get", "out", "struct", [])], member="Loc"),
            N("V", "get", [("Vel", "out", "struct", [("C", "A")])], member="Vel", pure=True),
            # vector != with an unlinked right side and the tolerance pin
            N("C", "call", [("A", "in", "struct", [("V", "Vel")]), ("B", "in", "struct", []), ("ErrorTolerance", "in", "real", []),
                            ("ReturnValue", "out", "bool", [("F", "Flag")])], member="NotEqual_VectorVector", pure=True),
            # the branch reads the Set node's value output
            N("F", "set", [("execute", "in", "exec", [("S", "then")]), ("then", "out", "exec", [("B", "execute")]),
                           ("Flag", "in", "bool", [("C", "ReturnValue")]), ("Output_Get", "out", "bool", [("B", "Condition")])],
              member="Flag"),
            N("B", "branch", [("execute", "in", "exec", [("F", "then")]), ("Condition", "in", "bool", [("F", "Output_Get")]),
                              ("then", "out", "exec", [("P", "execute")]), ("else", "out", "exec", [])]),
            N("P", "call", [("execute", "in", "exec", [("B", "then")]), ("then", "out", "exec", [])], member="StopMovement"),
        ]}
        pins = {p["name"]: p for p in graph["nodes"][5]["pins"]}
        pins["Loc"].update(hidden=True, split=True)
        pins["Loc_X"]["splitFrom"] = pins["Loc_Y"]["splitFrom"] = "Loc"
        pins_c = {p["name"]: p for p in graph["nodes"][7]["pins"]}
        pins_c["A"]["type"]["text"] = pins_c["B"]["type"]["text"] = "Vector"
        w = lens_bp.Writer(lens_bp.Graph(graph), {})
        text = "\n".join(w.write_event_graph())
        self.assertIn("  [Trail_L, Trail_R].Activate()", text)
        self.assertIn("  Loc = (X=GetTouch().LocationX, Y=GetTouch().LocationY)", text)
        self.assertIn("  Flag = (Vel != 0,0,0)", text)
        self.assertIn("  if Flag:\n    StopMovement()", text)
        self.assertNotIn("output_Get", text)


class BlueprintPartsTests(TempDir):
    """Large Blueprints split into an overview and parts/<event|fn>.md that each read on their own."""

    FIX = BlueprintPseudocodeTests.FIX
    DOOR = "Game/LevelPrototyping/Interactable/Door/BP_DoorFrame"

    def door(self) -> dict:
        return json.loads((self.FIX / self.DOOR / "BP_DoorFrame.json").read_text(encoding="utf-8"))

    def test_events_joined_by_goto_stay_together(self):
        body = ["# about A", "on A():", "  L7:", "  X()", "on B():", "  goto L9", "on C():", "  X.Reverse()  # outputs as at L7",
                "on D():", "  L9:", "  Y()"]
        blocks = lens_bp.split_events(body)
        self.assertEqual([b[0] for b in blocks], ["# about A", "on B():"])
        self.assertEqual(blocks[0], ["# about A", "on A():", "  L1:", "  X()", "on C():", "  X.Reverse()  # outputs as at L1"])
        self.assertEqual(blocks[1], ["on B():", "  goto L1", "on D():", "  L1:", "  Y()"])

    def test_small_events_are_packed_with_distinct_labels(self):
        parts = [{"kind": "event", "graph": "G", "name": n, "events": [n], "lines": lines} for n, lines in (
            ("A", ["on A():", "  L1:", "  X()", "  goto L1"]), ("B", ["on B():", "  L1:", "  Y()", "  goto L1"]),
            ("C", ["on C():"] + ["  Z()"] * 40))]
        packed = lens_bp.pack_events(parts, limit=30)
        self.assertEqual([p["events"] for p in packed], [["A", "B"], ["C"]])
        self.assertEqual(packed[0]["lines"], ["on A():", "  L1:", "  X()", "  goto L1", "on B():", "  L2:", "  Y()", "  goto L2"])

    def test_door_parts_and_overview(self):
        overview, files = lens_bp.render_split(self.door(), pack_lines=0)
        self.assertEqual(sorted(files), ["fn_Set_Mesh.md", "fn_UserConstructionScript.md", "on_ActorBeginOverlap.md",
                                         "on_ActorEndOverlap.md", "on_BeginPlay.md", "on_Open_Door.md"])
        self.assertIn("| [on Open Door, on Close Door](parts/on_Open_Door.md) |", overview)
        self.assertIn("| [on BeginPlay](parts/on_BeginPlay.md) | 7 | Closed Position, Closed Position_0 | - |", overview)
        self.assertIn("| Door, Door2 | Set Mesh |", overview)
        self.assertIn("## vars", overview)
        self.assertNotIn("on BeginPlay():", overview)                    # graphs live in the parts only
        # Open Door and Close Door share the timeline (goto / 'outputs as at'), so one part holds both.
        door = files["on_Open_Door.md"]
        self.assertIn("on Close Door():\n  Door Control.Reverse()  # outputs as at L1", door)
        self.assertIn("Door Size: Vector = (X=400,Y=100,Z=400)", door)        # the vars it uses, with types
        # 'Open Door()' is a call, not a use of the variable 'Door'.
        overlap = files["on_ActorBeginOverlap.md"]
        self.assertNotIn("vars used", overlap)
        self.assertIn("calls own: Open Door", overlap)
        self.assertIn("components used: Box: BoxComponent", files["on_ActorEndOverlap.md"])
        self.assertTrue(files["fn_Set_Mesh.md"].startswith("# BP_DoorFrame > fn Set Mesh\n"))
        # Together the parts hold every line of the whole document's graphs.
        whole = lens_bp.render(self.door())
        for text in files.values():
            for line in text.split("\n## ", 1)[1].splitlines()[1:]:
                if line and not line.startswith("<!--") and not re.search(r"\bL\d+\b", line):
                    self.assertIn(line, whole)

    def test_folder_splits_over_the_threshold_only(self):
        root = self.tmp / "blueprints"
        shutil.copytree(self.FIX, root)
        door = root / self.DOOR
        self.assertEqual(lens_bp.write_folder(root, None, split_lines=50), 0)
        # The four events (23 lines together) share one part; the two functions have one each.
        self.assertEqual(sorted(p.name for p in (door / "parts").glob("*.md")),
                         ["fn_Set_Mesh.md", "fn_UserConstructionScript.md", "on_BeginPlay.md"])
        self.assertIn("## parts", (door / "BP_DoorFrame.md").read_text(encoding="utf-8"))
        self.assertFalse((root / "Game/LevelPrototyping/Interactable/JumpPad/BP_JumpPad/parts").exists())
        self.assertRegex((root / "index.md").read_text(encoding="utf-8"), r"\[BP_DoorFrame\].*\| 87 \| 3 \|")
        # Under the threshold again: one whole file, the parts folder goes away.
        self.assertEqual(lens_bp.write_folder(root, None), 0)
        self.assertFalse((door / "parts").exists())
        self.assertIn("on BeginPlay():", (door / "BP_DoorFrame.md").read_text(encoding="utf-8"))


NL, TAB = chr(10), chr(9)


class NativeMigrationTests(TempDir):
    """lens_native.py: Blueprint -> C++ base class, from real exports of the UE 5.7 sample project."""
    FIX = Path(__file__).resolve().parent / "fixtures" / "native"

    def plan(self, name, mutate=None):
        import convert_native as lens_native
        doc = json.loads((self.FIX / f"{name}.json").read_text(encoding="utf-8"))
        if mutate:
            mutate(doc)
        return lens_native.Plan(doc, module="Game").build()

    def generate(self, name, mutate=None):
        import convert_native as lens_native
        plan = self.plan(name, mutate)
        out = self.tmp / name
        summary = lens_native.write(plan, out)
        files = {f: (out / f).read_text(encoding="utf-8") for f in summary["files"]}
        return plan, summary, files

    def flow_lines(self, edges, kinds=None):
        """Translates a small exec graph: E -> ...; nodes named by one letter; 'S' sequences, 'I' branches
        (then/else), 'L' loops (LoopBody/Completed), others are calls X(). edges: {node: {out pin: target}}."""
        import convert_native as cn
        from types import SimpleNamespace as NS
        def pin(n, d, to=None):
            return {"name": n, "dir": d, "type": {"category": "exec"}, "links": [{"node": to * 8, "pin": "execute"}] if to else []}
        nodes = []
        for name, outs in edges.items():
            pins = [] if name == "E" else [pin("execute", "in")]
            pins += [pin(o, "out", t) for o, t in outs.items()]
            cls = {"E": "K2Node_Event", "S": "K2Node_ExecutionSequence"}.get(name[0], "T")
            nodes.append({"id": name * 8, "class": cls, "pins": pins})
        for n in nodes:
            n["_pins"] = {p["name"]: p for p in n["pins"]}

        class F(cn.Fn):
            def statement(self, node):
                tag = node["id"][0]
                if node["class"] != "T":
                    return super().statement(node)
                if tag == "I":
                    self.say("if (c)")
                    self.block(self.exec_target(node, "then"))
                    self.say("else")
                    self.block(self.exec_target(node, "else"))
                    return None
                if tag == "L":
                    self.say("for (int32 i = 0; i < 2; ++i)")
                    self.block(self.exec_target(node, "LoopBody"), "loop")
                    return self.exec_target(node, "Completed")
                self.say(f"{tag}();")
                return self.exec_target(node, "then")
        f = F(NS(ex=NS(nodes={n["id"]: n for n in nodes}), types=None, literals=None), {"nodes": nodes}, nodes[0], "event", {})
        f.translate(f.exec_target(nodes[0], "then"))
        return [l.strip() for l in f.lines]

    def test_a_tail_shared_by_sequence_steps_runs_once_per_step(self):
        # Sequence then_0 -> A -> C, then_1 -> B -> C became { A(); L_C: C(); } { B(); goto L_C; }: the goto ran C and
        # fell into step 1 again, an endless loop (Blueprint runs A C B C).
        lines = self.flow_lines({"E": {"then": "S"}, "S": {"then_0": "A", "then_1": "B"}, "A": {"then": "C"}, "B": {"then": "C"}, "C": {}})
        self.assertEqual([l for l in lines if l not in "{}"], ["A();", "C();", "B();", "C();"])
        self.assertFalse(any("goto" in l for l in lines))

    def test_a_branch_merge_keeps_its_goto(self):
        lines = self.flow_lines({"E": {"then": "I"}, "I": {"then": "A", "else": "B"}, "A": {"then": "C"}, "B": {"then": "C"}, "C": {"then": "D"}, "D": {}})
        self.assertIn("goto L_CCCCCCCC;", lines)
        self.assertEqual(lines.count("C();"), 1)

    def test_a_tail_shared_by_a_loop_body_and_completed_is_not_jumped_into(self):
        # a goto into the for body skips its initialisation (compile error) and loops back
        lines = self.flow_lines({"E": {"then": "L"}, "L": {"LoopBody": "A", "Completed": "C"}, "A": {"then": "C"}, "C": {}})
        self.assertFalse(any("goto" in l for l in lines), lines)
        self.assertEqual(lines.count("C();"), 2)

    def test_a_value_the_migration_lost_makes_the_runs_different(self):
        import convert_native as cn
        def run(props):
            return {"ok": True, "steps": [{"name": "spawn", "subject": {"props": props}}]}
        same = cn.compare_traces(run({"Health": 10, "K2Node_Temp": 1}), run({"Health": 10, "NativeLiteral_0": "x"}))
        self.assertEqual(same["verdict"], "same", same)   # a node temporary gone, a generated literal added
        lost = cn.compare_traces(run({"Health": 10, "Ammo": 3}), run({"Health": 10}))
        self.assertEqual(lost["verdict"], "different")
        self.assertEqual(lost["onlyBefore"], ["actor.Ammo"])

    def test_string_switch_case_sensitivity_and_enum_select_follow_the_node(self):
        import convert_native as cn
        src = Path(cn.__file__).read_text(encoding="utf-8")
        self.assertIn('prop_bool(node.get("props"), "bIsCaseSensitive")', src)
        self.assertIn("self.lit.enum(enum_path, o['name'])", src)

    def test_every_sample_writes_with_the_literal_helpers(self):
        # A Blueprint with functions that take parameters and an asset literal (a material, a class) failed in write():
        # the parameter loop reused the name of the output folder. Every sample, with the shared helpers forced on.
        import convert_native as lens_native
        checked = 0
        for js in sorted(self.FIX.glob("*.json")):
            doc = json.loads(js.read_text(encoding="utf-8"))
            if doc.get("schema") != "lens.bp/1":
                continue
            plan = lens_native.Plan(doc, module="Game").build()
            plan.literals.uses_helpers = True
            out = self.tmp / "lit" / js.stem
            summary = lens_native.write(plan, out)
            self.assertTrue((out.parent / "DwoNativeLiterals.h").exists(), js.name)
            self.assertIn("DwoNativeLiterals.h", summary["files"], js.name)
            checked += 1
        self.assertGreater(checked, 10)

    def test_includes_of_a_module_without_public_folder_resolve_from_the_generated_folder(self):
        # UHT's IncludePath is relative to the module folder when the module has no Public folder ("System/X.h"),
        # and the module folder is not on the include path: the generated header failed with C1083 (ProjectT).
        import convert_native as lens_native
        root = self.tmp / "proj"
        (root / "Game.uproject").parent.mkdir(parents=True)
        (root / "Game.uproject").write_text("{}", encoding="utf-8")
        write(root / "Source/Game/System/Core/Base.h", "#pragma once")
        write(root / "Source/Other/Public/Thing.h", "#pragma once")
        write(root / "Source/Other/Thing2.h", "#pragma once")
        out = root / "Source/Game/DwoNative/BP_A"
        out.mkdir(parents=True)
        mods = lens_native._project_modules(out)
        self.assertEqual(lens_native.resolve_include("System/Core/Base.h", out, mods), "../../System/Core/Base.h")
        self.assertEqual(lens_native.resolve_include("Thing.h", out, mods), "Thing.h", "Public roots are on the path")
        self.assertEqual(lens_native.resolve_include("Components/BoxComponent.h", out, mods), "Components/BoxComponent.h")
        self.assertTrue((out / lens_native.resolve_include("Thing2.h", out, mods)).resolve().is_file())

    def test_only_the_scene_root_becomes_the_root_component(self):
        # A construction script's root nodes also hold components that attach to nothing: FirstFPS's projectile has
        # ProjectileMovement next to its sphere, and SetRootComponent(ProjectileMovement) failed with C2664.
        def add_mover(doc, scene):
            mover = {"name": "Mover", "class": "ProjectileMovementComponent",
                     "classPath": "/Script/Engine.ProjectileMovementComponent", "root": True}
            if scene is not None:
                mover["scene"] = scene
                doc["components"][0]["scene"] = True
            doc["components"].append(mover)
            doc["native"]["types"]["/Script/Engine.ProjectileMovementComponent"] = {
                "kind": "class", "native": True, "cpp": "UProjectileMovementComponent",
                "include": "GameFramework/ProjectileMovementComponent.h", "module": "Engine", "component": True}
        for scene in (False, None):      # None: an export from before the "scene" flag (its first root node is taken)
            _, _, files = self.generate("BP_LabFlow", lambda d: add_mover(d, scene))
            cpp = next(v for k, v in files.items() if k.endswith(".cpp"))
            self.assertIn("SetRootComponent(DefaultSceneRoot);", cpp, scene)
            self.assertNotIn("SetRootComponent(Mover)", cpp, scene)
            self.assertIn('Mover = CreateDefaultSubobject<UProjectileMovementComponent>(TEXT("Mover"));', cpp, scene)

    def test_moved_components_are_reclaimed_from_level_instances(self):
        # FirstFPS: a BP_Portal placed in TrainingMap saved its components as construction-script components. Loaded
        # into the C++ subobjects of the same name, the engine destroyed them on the construction-script rerun (PIE:
        # "Template Mismatch during attachment", "Accessed None trying to read property Scene").
        _, _, files = self.generate("BP_LabFlow")
        header = next(v for k, v in files.items() if k.endswith(".h"))
        cpp = next(v for k, v in files.items() if k.endswith(".cpp"))
        self.assertIn("virtual void PostLoad() override;", header)
        self.assertIn("::PostLoad()", cpp)
        self.assertIn("Super::PostLoad();", cpp)
        self.assertIn("DefaultSceneRoot", cpp.split("::PostLoad()\n{")[1].split("\n}")[0])
        self.assertIn("Component->CreationMethod = EComponentCreationMethod::Native;", cpp)
        self.assertIn("BlueprintCreatedComponents.Remove(Component);", cpp)

    def test_promotable_operator_calls_the_function_of_its_pins(self):
        # "vector / float": the node still names Divide_VectorVector after B became a float (ProjectT BP_RoomCeil, C2664)
        import convert_native as lens_native
        vec = {"category": "struct", "object": "/Script/CoreUObject.Vector"}

        def node(member, b):
            n = {"class": "K2Node_PromotableOperator", "member": member,
                 "pins": [{"name": "A", "dir": "in", "type": vec}, {"name": "B", "dir": "in", "type": b}]}
            n["_pins"] = {p["name"]: p for p in n["pins"]}
            lens_native.promoted_member(n)
            return n["member"]
        self.assertEqual(node("Divide_VectorVector", {"category": "real", "subCategory": "float"}), "Divide_VectorFloat")
        self.assertEqual(node("Multiply_VectorVector", {"category": "int"}), "Multiply_VectorInt")
        self.assertEqual(node("Divide_VectorVector", vec), "Divide_VectorVector")
        self.assertEqual(node("Add_DoubleDouble", {"category": "real"}), "Add_DoubleDouble")
        # the export has only the named function's signature: the promoted one is derived, B as the engine's double
        from types import SimpleNamespace
        lib = "/Script/Engine.KismetMathLibrary"
        ex = SimpleNamespace(functions={f"{lib}:Divide_VectorVector": {"name": "Divide_VectorVector", "native": True, "params": [
            {"name": "A", "cpp": "FVector"}, {"name": "B", "cpp": "FVector", "cppDefault": "1,1,1"},
            {"name": "ReturnValue", "cpp": "FVector", "return": True}]}})
        n = {"class": "K2Node_PromotableOperator", "member": "Divide_VectorVector", "memberOwner": lib,
             "pins": [{"name": "A", "dir": "in", "type": vec}, {"name": "B", "dir": "in", "type": {"category": "real"}}]}
        n["_pins"] = {p["name"]: p for p in n["pins"]}
        lens_native.Export.promote(ex, n)
        b = next(q for q in ex.functions[f"{lib}:Divide_VectorFloat"]["params"] if q["name"] == "B")
        self.assertEqual(b, {"name": "B", "cpp": "double"})

    def test_write_never_rebinds_its_output_folder(self):
        # write(plan, out) wrote the shared literal helpers to out.parent after a loop over function parameters had
        # rebound 'out' to a bool (a Blueprint with a migrated function taking parameters and an asset literal,
        # found on a user project; no sample has both). Nothing in write() itself may assign to 'out'.
        import ast
        tree = ast.parse((ROOT / "tools" / "convert_native.py").read_text(encoding="utf-8"))
        write = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "write")
        stores = []

        def visit(node):
            for child in ast.iter_child_nodes(node):
                if isinstance(child, (ast.FunctionDef, ast.Lambda, ast.ListComp, ast.GeneratorExp, ast.DictComp, ast.SetComp)):
                    continue   # their names are their own
                if isinstance(child, ast.Name) and child.id == "out" and isinstance(child.ctx, ast.Store):
                    stores.append(child.lineno)
                visit(child)
        visit(write)
        self.assertEqual(stores, [], "lines of convert_native.py that rebind 'out' inside write()")

    def test_actor_moves_whole_with_same_names_and_values(self):
        plan, s, files = self.generate("BP_JumpPad")
        h, cpp = files["JumpPadBase.h"], files["JumpPadBase.cpp"]
        self.assertEqual(s["coverage"]["migrated"], s["coverage"]["nodes"])
        self.assertEqual(s["modules"], ["Niagara"])                                  # Build.cs needs it
        self.assertIn("class GAME_API AJumpPadBase : public AActor", h)
        self.assertIn("TObjectPtr<UNiagaraComponent> NS_JumpDemo;", h)               # component keeps its name
        self.assertIn('meta = (DisplayName = "Color Target"))', h)                  # renamed variable, old name shown
        self.assertIn("FVector Velocity = FVector(0.0, 0.0, 800.0);", h)
        self.assertIn('FName ExclusionTag = FName(TEXT("Dead"));', h)
        self.assertIn("virtual void NotifyActorBeginOverlap(AActor* OtherActor) override;", h)
        self.assertIn("virtual void OnConstruction(const FTransform& Transform) override;", h)
        self.assertIn('Cylinder1->SetupAttachment(DefaultSceneRoot);', cpp)
        self.assertIn("Super::NotifyActorBeginOverlap(OtherActor);", cpp)
        # a None target is skipped and outputs are defaults, as in Blueprint (no crash in C++)
        self.assertIn("if (SetVariableLinearColor_Target)", cpp)          # a target pin: named after its node
        self.assertIn("->LaunchCharacter(Velocity, false, true);", cpp)
        # a pure node with several used outputs runs once
        self.assertEqual(cpp.count("UKismetMathLibrary::BreakColor("), 1)

    def test_one_unknown_node_keeps_the_whole_event_in_blueprint(self):
        def mutate(doc):
            for g in doc["graphs"]:
                for n in g["nodes"]:
                    if n.get("member") == "LaunchCharacter":
                        n["class"] = "K2Node_SomethingNew"
        plan, s, files = self.generate("BP_JumpPad", mutate)
        ev = next(e for e in s["events"] if e["bp"] == "ReceiveActorBeginOverlap")
        self.assertFalse(ev["migrated"])
        self.assertIn("SomethingNew", ev["reason"])
        self.assertNotIn("NotifyActorBeginOverlap", files["JumpPadBase.h"])
        self.assertLess(s["coverage"]["migrated"], s["coverage"]["nodes"])

    def test_implementable_event_keeps_a_blueprint_event_that_calls_cpp(self):
        plan, s, files = self.generate("BP_SideScrollingMovingPlatform")
        ev = {e["bp"]: e for e in s["events"]}
        self.assertTrue(ev["BP_MoveToTarget"]["migrated"], ev["BP_MoveToTarget"]["reason"])
        self.assertEqual(ev["BP_MoveToTarget"]["kind"], "thunk")                    # rebase keeps the event, adds the call
        self.assertTrue(ev["OnComponentBeginOverlap"]["migrated"], ev["OnComponentBeginOverlap"]["reason"])
        h, cpp = files["SideScrollingMovingPlatformBase.h"], files["SideScrollingMovingPlatformBase.cpp"]
        self.assertIn('UFUNCTION(BlueprintCallable, Category = "Native")\n\tvoid BP_MoveToTargetNative();', h)
        self.assertIn("\t\tBP_MoveToTarget();", cpp)                                 # callers go through the event, as in Blueprint
        # MoveComponentTo: latent, entered through its 'Move' exec pin, resumes in its own UFUNCTION
        self.assertIn("EMoveComponentAction::Move, FLatentActionInfo(0, (int32)GetTypeHash(FGuid(0x90BA7C85u", cpp)
        self.assertIn('TEXT("MoveComponentTo_Completed"), this)', cpp)
        self.assertIn("void ASideScrollingMovingPlatformBase::MoveComponentTo_Completed()\n{\n\tResetInteraction();", cpp)
        self.assertIn("UFUNCTION()\n\tvoid MoveComponentTo_Completed();", h)
        # FlipFlop: A first (the macro's IsA starts false and flips before branching)
        self.assertIn("bool bFlipFlop = false;", h)

    def test_delay_timeline_and_private_parent_members(self):
        plan, s, files = self.generate("BP_CombatDamageableBox")
        self.assertEqual(s["coverage"]["migrated"], s["coverage"]["nodes"])
        tl = {t["bp"]: t for t in s["timelines"]}["Timeline"]
        self.assertTrue(tl["migrated"], tl["reason"])
        self.assertIn("Timeline_Scale", tl["properties"].values())                  # rebase renames the track property
        cpp = files["CombatDamageableBoxBase.cpp"]
        self.assertIn("UKismetSystemLibrary::Delay(this, 5.0f, FLatentActionInfo(0, (int32)GetTypeHash(FGuid(0x40B69EDAu", cpp)
        self.assertIn("if (Timeline) { Timeline->PlayFromStart(); }", cpp)
        self.assertIn('NewObject<UTimelineComponent>(this, FName(TEXT("Timeline")))', cpp)
        self.assertIn("NewTimeline->CreationMethod = EComponentCreationMethod::UserConstructionScript;", cpp)
        self.assertIn("DwoNative::SetCurve(Curve->FloatCurve, { DwoNative::Key(", cpp)
        self.assertIn('NewTimeline->AddInterpFloat(Curve, FOnTimelineFloat(), FName(TEXT("Timeline_Scale")), FName(TEXT("Scale")));', cpp)
        # Mesh is private in ACombatDamageableBox (AllowPrivateAccess): read through its property
        self.assertIn('FindFProperty<FObjectPropertyBase>(ACombatDamageableBox::StaticClass(), TEXT("Mesh"))', cpp)
        self.assertNotIn("SetSimulatePhysics_Target = Mesh;", cpp)
        self.assertIn('#include "../DwoNativeLiterals.h"', files["DwoNativeLiterals.h"])
        self.assertIn("inline FRichCurveKey Key(", (self.tmp / "DwoNativeLiterals.h").read_text(encoding="utf-8"))

    def test_timeline_stays_while_blueprint_code_drives_it(self):
        def keep_event(doc):                      # an unknown node in the event that plays the timeline
            for g in doc["graphs"]:
                for n in g["nodes"]:
                    if n.get("member") == "Delay":
                        n["class"] = "K2Node_Mystery"
        s = self.plan("BP_CombatDamageableBox", keep_event).summary()
        tl = {t["bp"]: t for t in s["timelines"]}["Timeline"]
        self.assertFalse(tl["migrated"])
        self.assertIn("stays in Blueprint", tl["reason"])

    @staticmethod
    def input_doc(doc):
        """BP_JumpPad plus three input events, as DwoLens exports them (the QA project has no input sample)."""
        exec_t = {"category": "exec"}

        def pin(name, d, t, links=None, **kw):
            p = {"name": name, "dir": d, "type": t, **kw}
            if links:
                p["links"] = links
            return p

        def bid(i):
            return f"BB{i:030d}"

        def branch(i):
            return {"id": bid(i), "class": "K2Node_IfThenElse", "title": "Branch", "kind": "branch",
                    "pins": [pin("execute", "in", exec_t), pin("Condition", "in", {"category": "bool"}, default="true"),
                             pin("then", "out", exec_t), pin("else", "out", exec_t)]}
        key_t = {"category": "struct", "object": "/Script/InputCore.Key"}
        flags = {"bConsumeInput": "True", "bExecuteWhenPaused": "False", "bOverrideParentBinding": "True"}
        nodes = [
            {"id": "A1" + "0" * 30, "class": "K2Node_InputAction", "title": "InputAction Jump", "kind": "node",
             "props": {"InputActionName": "Jump", **flags},
             "pins": [pin("Pressed", "out", exec_t, [{"node": bid(1), "pin": "execute"}]),
                      pin("Released", "out", exec_t), pin("Key", "out", key_t)]},
            {"id": "A2" + "0" * 30, "class": "K2Node_InputAxisEvent", "title": "MoveForward", "kind": "event",
             "props": {"InputAxisName": "MoveForward", **flags},
             "pins": [pin("then", "out", exec_t, [{"node": bid(2), "pin": "execute"}]),
                      pin("AxisValue", "out", {"category": "real", "subCategory": "float"})]},
            {"id": "A3" + "0" * 30, "class": "K2Node_EnhancedInputAction", "title": "IA_Move", "kind": "node",
             "props": {"InputAction": "/Script/EnhancedInput.InputAction'/Game/Input/IA_Move.IA_Move'"},
             "pins": [pin("Triggered", "out", exec_t, [{"node": bid(3), "pin": "execute"}]),
                      pin("Started", "out", exec_t), pin("Completed", "out", exec_t),
                      pin("ActionValue", "out", {"category": "struct", "object": "/Script/CoreUObject.Vector2D"}),
                      pin("ElapsedSeconds", "out", {"category": "real", "subCategory": "double"}),
                      pin("TriggeredSeconds", "out", {"category": "real", "subCategory": "double"}),
                      pin("InputAction", "out", {"category": "object", "object": "/Script/EnhancedInput.InputAction"})]},
            branch(1), branch(2), branch(3)]
        g = next(g for g in doc["graphs"] if g["kind"] == "event")
        g["nodes"] += nodes
        types = doc["native"]["types"]
        types["/Script/InputCore.Key"] = {"kind": "struct", "native": True, "cpp": "FKey", "include": "InputCoreTypes.h", "module": "InputCore"}
        types["/Script/CoreUObject.Vector2D"] = {"kind": "struct", "native": True, "cpp": "FVector2D", "module": "CoreUObject"}
        types["/Script/EnhancedInput.InputAction"] = {"kind": "class", "native": True, "cpp": "UInputAction", "include": "InputAction.h", "module": "EnhancedInput"}

    def test_input_events_bind_where_the_engine_binds_blueprint_input(self):
        plan, s, files = self.generate("BP_JumpPad", self.input_doc)
        ev = [e for e in s["events"] if e["kind"] == "input"]
        self.assertEqual(len(ev), 3)
        self.assertTrue(all(e["migrated"] for e in ev), [e["reason"] for e in ev])
        h, cpp = files["JumpPadBase.h"], files["JumpPadBase.cpp"]
        self.assertIn("virtual void EnableInput(APlayerController* PlayerController) override;", h)   # a plain actor
        self.assertIn("const bool bCreates = PlayerController && !InputComponent;", cpp)
        self.assertIn('FInputActionBinding B(FName(TEXT("Jump")), IE_Pressed);', cpp)
        self.assertIn("if (E.GetActionName() == B.GetActionName() && E.KeyEvent == B.KeyEvent) { IC->RemoveActionBinding(I); }", cpp)
        self.assertIn("GET_FUNCTION_NAME_CHECKED(ThisClass, InputAction_Jump_Pressed)", cpp)
        self.assertIn("InputAction_Jump_Key = Key;", cpp)                                   # the Key pin, kept like the Blueprint's temp
        self.assertIn('FInputAxisBinding B(FName(TEXT("MoveForward")));', cpp)
        self.assertIn("EIC->BindAction(IA_Move, ", cpp)                                 # the input action asset, by its name
        self.assertIn("ETriggerEvent::Triggered, this, GET_FUNCTION_NAME_CHECKED(ThisClass, InputAction_IA_Move_Triggered));", cpp)
        self.assertIn("IA_Move_ActionValue = ActionValue.Get<FVector2D>();", cpp)
        self.assertIn("void InputAction_IA_Move_Triggered(FInputActionValue ActionValue, float ElapsedTime, float TriggeredTime, const UInputAction* SourceAction);", h)
        self.assertIn("EnhancedInput", s["modules"])

        def pawn(doc):
            self.input_doc(doc)
            doc["parent"] = "/Script/Engine.Character"
            doc["parentChain"] = ["/Script/Engine.Character"]
        plan, s, files = self.generate("BP_JumpPad", pawn)
        self.assertIn("virtual void SetupPlayerInputComponent(UInputComponent* PlayerInputComponent) override;", files["JumpPadBase.h"])
        self.assertIn("Super::SetupPlayerInputComponent(PlayerInputComponent);", files["JumpPadBase.cpp"])

    def test_bool_select_picks_option_1_when_true(self):
        # the behaviour check caught this: Option 0 is the false branch (ABP_Unarmed's Direction was 45, not 90)
        plan, s, files = self.generate("ABP_Unarmed")
        cpp = files["UnarmedBase.cpp"]
        self.assertIn("? UKismetMathLibrary::FClamp(UKismetAnimationLibrary::CalculateDirection(", cpp)
        # the deprecated UAnimInstance::CalculateDirection has the same body as its named replacement
        self.assertNotIn(" CalculateDirection(Velocity", cpp)
        self.assertIn("AnimGraphRuntime", s["modules"])

    def test_widget_sets_through_blueprint_setters(self):
        plan, s, files = self.generate("UI_SideScrolling")
        self.assertEqual(s["coverage"]["migrated"], s["coverage"]["nodes"])
        cpp = files["SideScrollingBase.cpp"]
        self.assertIn("if (SetText_Target) { SetText_Target->SetText(", cpp)        # TextBlock.Text: BlueprintSetter
        plan, s, files = self.generate("UI_LifeBar")
        self.assertIn("void SetLifePercentageNative(float Percent);", files["LifeBarBase.h"])

    def test_interface_events_move_like_implementable_events(self):
        # Blueprint interface (BPI_TouchInterface): C++ cannot implement it, so each event keeps a one-node call
        plan, s, files = self.generate("BP_SideScrollingCharacter")
        self.assertEqual(s["coverage"]["migrated"], s["coverage"]["nodes"])
        h, cpp = files["SideScrollingCharacterBase.h"], files["SideScrollingCharacterBase.cpp"]
        self.assertIn("void PrimaryThumbstickNative(FVector2D Axis);", h)          # identifier, not "Primary Thumbstick"
        kinds = {e["bp"]: e["kind"] for e in s["events"]}
        self.assertEqual(kinds["Touch Jump Start"], "thunk")
        # Touch Jump Start reads Primary Thumbstick's Axis: the Blueprint frame keeps the last one, so does a member
        self.assertIn("PrimaryThumbstick_Axis = Axis;", cpp)
        self.assertIn("(PrimaryThumbstick_Axis).X, -0.5", cpp)

    def test_interface_messages_and_blueprint_widget_dispatchers(self):
        plan, s, files = self.generate("UI_TouchSimple")
        self.assertEqual(s["coverage"]["migrated"], s["coverage"]["nodes"])
        h, cpp = files["TouchSimpleBase.h"], files["TouchSimpleBase.cpp"]
        # UI_Thumbstick is a widget Blueprint: BindWidget through its native parent, its dispatcher bound by name
        self.assertIn("TObjectPtr<UUserWidget> Thumbstick_Move;", h)
        self.assertIn('DwoNative::AddDynamicByName(Thumbstick_Move, TEXT("Stick Input"), this, TEXT("OnThumbstick_MoveStickInput"));', cpp)
        # an interface message: only when the target implements the interface, by name
        self.assertIn('DwoNative::FindClass(TEXT("/Game/Input/Touch/BPI_TouchInterface.BPI_TouchInterface_C")), TEXT("Primary Thumbstick"));', cpp)
        self.assertIn('Call.Set(TEXT("Axis"), NewParam);', cpp)
        lit = (self.tmp / "DwoNativeLiterals.h").read_text(encoding="utf-8")
        self.assertIn("ImplementsInterface(Interface)", lit)
        self.assertIn("FMath::Max<int32>(1, Function->ParmsSize)", lit)          # no parameters: still a buffer
        self.assertNotIn("InitializeStruct", lit)                               # a Blueprint function struct also holds its locals

    def test_blueprint_widget_stays_when_blueprint_code_uses_it(self):
        def keep_a_reader(doc):
            g = next(g for g in doc["graphs"] if g["kind"] == "event")
            g["nodes"].append({"id": "F" * 32, "class": "K2Node_VariableGet", "member": "Thumbstick_Aim", "role": "get", "kind": "get",
                               "pins": [{"name": "Thumbstick_Aim", "dir": "out", "type": {"category": "object", "object": "/Game/Input/Touch/UI_Thumbstick.UI_Thumbstick_C"},
                                         "links": [{"node": "E" * 32, "pin": "self"}]}]})
            g["nodes"].append({"id": "E" * 32, "class": "K2Node_CallFunction", "member": "SomeBlueprintFunction", "memberOwner": "/Game/Input/Touch/UI_Thumbstick.UI_Thumbstick_C",
                               "role": "call", "kind": "call", "pins": [{"name": "execute", "dir": "in", "type": {"category": "exec"}},
                                                                     {"name": "self", "dir": "in", "type": {"category": "object"}, "links": [{"node": "F" * 32, "pin": "Thumbstick_Aim"}]}]})
        plan = self.plan("UI_TouchSimple", keep_a_reader)
        self.assertFalse(plan.widgets["Thumbstick_Aim"].migrated)
        self.assertIn("stays uses it", plan.widgets["Thumbstick_Aim"].reason)
        self.assertTrue(plan.widgets["Thumbstick_Move"].migrated)

    def test_network_check_compares_the_client_copy(self):
        import convert_native as lens_native
        def trace(client_total, guid):
            return {"ok": True, "steps": [{"name": "frame 10", "subjectAlive": True,
                                           "subject": {"props": {"Total": "10", "ActorGuid": "A"}},
                                           "client": {"props": {"Total": client_total, "ActorGuid": guid}}}]}
        same = lens_native.compare_traces(trace("0", "B"), trace("0", "C"))      # GUIDs change per spawn, on both copies
        self.assertEqual(same["verdict"], "same")
        moved = lens_native.compare_traces(trace("0", "B"), trace("10", "B"))    # a Server call that ran on the client
        self.assertEqual(moved["verdict"], "different")
        self.assertEqual(moved["differences"][0]["value"], "client.actor.Total")

    def test_network_check_allows_what_differs_between_two_runs_of_the_original(self):
        import convert_native as lens_native
        def trace(pings, total, note="hi"):
            return {"ok": True, "steps": [{"name": f"frame {10 * (i + 1)}", "subjectAlive": True,
                                           "subject": {"props": {"Total": str(t), "Note": note}},
                                           "client": {"props": {"Pings": str(p)}}} for i, (p, t) in enumerate(zip(pings, total))]}
        before, again = trace([21, 43], [10, 20]), trace([22, 41], [10, 20])      # Pings lands a frame early or late
        noisy = lens_native.timing_spread(before, again)
        self.assertEqual(noisy, {"client.actor.Pings": 2.0})
        r = lens_native.compare_traces(before, trace([24, 40], [10, 20]), again=again)   # within twice the gap
        self.assertEqual(r["verdict"], "same")
        self.assertEqual(r["withinTiming"], 2)
        self.assertEqual(r["timing"][0]["tolerance"], 4.0)
        r = lens_native.compare_traces(before, trace([21, 60], [10, 20]), again=again)   # far beyond it: the code
        self.assertEqual(r["verdict"], "different")
        r = lens_native.compare_traces(before, trace([21, 43], [10, 21]), again=again)   # Total never varied: compared exactly
        self.assertEqual([d["value"] for d in r["differences"]], ["actor.Total"])
        self.assertIn("ran twice", lens_native.behaviour_md("BP_LabNet", lens_native.compare_traces(before, trace([24, 40], [10, 20]), again=again)))
        # without a second run nothing is allowed
        self.assertEqual(lens_native.compare_traces(before, trace([24, 40], [10, 20]))["verdict"], "different")
        # text that changes between the original's runs is not compared
        r = lens_native.compare_traces(trace([1], [1], "a"), trace([1], [1], "c"), again=trace([1], [1], "b"))
        self.assertEqual(r["verdict"], "same")
        self.assertEqual([t["value"] for t in r["timing"]], ["actor.Note"])
        # values that change with every spawn are left out of the comparison and so of the timing list
        guid = lambda g: {"ok": True, "steps": [{"name": "frame 10", "subjectAlive": True, "subject": {"props": {"ActorGuid": g}}}]}
        self.assertEqual(lens_native.compare_traces(guid("A"), guid("C"), again=guid("B"))["timing"], [])

    def test_bound_event_bindings_compare_equal(self):
        import convert_native as lens_native
        bp = "(/Engine/Transient.GI.Subject.BndEvt__UI_X_K2Node_ComponentBoundEvent_0_Stick Input__DelegateSignature)"
        cpp = "(/Engine/Transient.GI.Subject.OnThumbstick_MoveStickInput)"
        mk = lambda v: {"ok": True, "steps": [{"name": "spawn", "subjectAlive": True, "subject": {"components": {"Thumbstick_Move": {"Stick Input": v}}}}]}
        self.assertEqual(lens_native.compare_traces(mk(bp), mk(cpp), handlers={"OnThumbstick_MoveStickInput"})["verdict"], "same")
        self.assertEqual(lens_native.compare_traces(mk(bp), mk("(/Engine/Transient.GI.Subject.Other)"), handlers={"OnThumbstick_MoveStickInput"})["verdict"], "different")

    # BP_Lab*: test Blueprints built in the QA project from tests/fixtures/native/lab/*.build.json (DwoLensBuildBlueprint)
    # and exported; each was rebased with 0 differences and behaved the same before and after.
    def test_flow_macros_follow_standard_macros(self):
        plan, s, files = self.generate("BP_LabFlow")
        self.assertEqual(s["coverage"]["migrated"], s["coverage"]["nodes"])
        cpp, h = files["LabFlowBase.cpp"], files["LabFlowBase.h"]
        # ForLoopWithBreak: after a break the index is not incremented and Completed runs
        self.assertIn("if (bLoopBreak) { break; }", cpp)
        self.assertIn("bLoopBreak = true;", cpp)
        self.assertIn("!bLoopBreak2 && LoopIndex2 < (Nums).Num()", cpp)            # ForEachLoopWithBreak
        self.assertIn("LoopIndex3 = (Nums).Num() - 1; LoopIndex3 >= 0; --LoopIndex3", cpp)   # ReverseForEachLoop
        # Gate: the first entry through any pin sets Open from Start Closed
        self.assertEqual(cpp.count("if (!bGateInit) { bGateInit = true; bGateOpen = !(true); }"), 3)
        self.assertIn("if (DoNCounter < 5)", cpp)                                   # Do N
        self.assertIn("DoNCount = DoNCounter;", cpp)                                # its Counter output
        self.assertIn("UKismetNodeHelperLibrary::MarkBit(MultiGateData, MultiGateIndex);", cpp)
        self.assertIn("bDoOnceDone = false;", cpp)                                  # DoOnce Reset
        self.assertIn("int32 MultiGateData", h)

    def test_data_nodes(self):
        plan, s, files = self.generate("BP_LabData")
        self.assertEqual(s["coverage"]["migrated"], s["coverage"]["nodes"])
        cpp = files["LabDataBase.cpp"]
        self.assertIn("Nums = TArray<int32>{3, 1, 2};", cpp)                                  # MakeArray
        self.assertIn("if (I >= 0 && I <= Array_Insert_TargetArray.Num()) { Array_Insert_TargetArray.Insert(9, I); }", cpp)
        self.assertIn("Algo::Reverse(", cpp)
        self.assertIn("Same = (Nums == Nums);", cpp)                                          # Array_Identical
        self.assertIn("(static_cast<uint8>(Mode) != static_cast<uint8>(MOVE_Flying))", cpp)  # EnumInequality
        self.assertIn("UKismetNodeHelperLibrary::GetEnumeratorUserFriendlyName(DwoNative::FindEnum(", cpp)
        self.assertIn("(Vec).X = 1.5;", cpp)                                                  # SetFieldsInStruct
        self.assertNotIn("(Vec).Y", cpp)                                                     # hidden pin: unchanged
        self.assertIn("C->IsChildOf(APawn::StaticClass())", cpp)                              # ClassDynamicCast
        self.assertIn('DwoNative::GetProperty<int32>(DwoNative::ClassDefault(ACharacter::StaticClass()), TEXT("JumpMaxCount"))', cpp)
        self.assertIn("TMap<FString, int32>{{", cpp)                                           # MakeMap
        self.assertIn("(Ages).Add(", cpp)                                                     # Map_Add (CustomThunk)

    def test_object_nodes_timers_and_dispatchers(self):
        plan, s, files = self.generate("BP_LabObjects")
        self.assertEqual(s["coverage"]["migrated"], s["coverage"]["nodes"])
        cpp, h = files["LabObjectsBase.cpp"], files["LabObjectsBase.h"]
        self.assertIn("UGameplayStatics::BeginDeferredActorSpawnFromClass(this, AActor::StaticClass()", cpp)
        self.assertIn("UGameplayStatics::FinishSpawningActor(", cpp)
        self.assertIn('DwoNative::AddDynamicByName(Spawned, TEXT("OnDestroyed"), this, TEXT("OnSpawnedDestroyed"));', cpp)
        self.assertIn('FTimerDynamicDelegate D; D.BindUFunction(this, FName(TEXT("OnTimer")));', cpp)
        self.assertIn("UGameplayStatics::SpawnObject(UPhysicalMaterial::StaticClass(), this)", cpp)
        self.assertIn("UWidgetBlueprintLibrary::Create(this, UI_LifeBar, nullptr)", cpp)
        # a widget Blueprint's instance is held as its nearest native parent, declared for the header
        self.assertIn("TObjectPtr<ULifeBarBase> CreateWidget_ReturnValue", h)
        self.assertIn("class ULifeBarBase;", h)
        self.assertIn("PhysicsCore", s["modules"])

    def test_interface_function_with_outputs_moves_to_a_native_thunk(self):
        # BPI_LabScore.Score(Base) -> (Total, Label), implemented as an interface graph with two return nodes
        plan, s, files = self.generate("BP_LabInterface")
        self.assertEqual(s["coverage"]["migrated"], s["coverage"]["nodes"])
        h, cpp = files["LabInterfaceBase.h"], files["LabInterfaceBase.cpp"]
        self.assertIn("void ScoreNative(int32 Base, int32& Total, FString& Label);", h)
        self.assertIn("C++ cannot implement a Blueprint interface", h)
        f = next(f for f in s["functions"] if f["bp"] == "Score")
        self.assertTrue(f["thunk"])                                     # rebase keeps entry -> ScoreNative -> return
        self.assertEqual([p["cpp"] for p in f["params"] if p["out"]], ["Total", "Label"])
        self.assertIn('Label = FString(TEXT("small"));', cpp)          # the second return node's defaults
        self.assertIn('Score_Label = Call.Get<FString>(TEXT("Label"));', cpp)   # the caller reads the outputs

    def test_expose_on_spawn_pins_follow_the_compiler(self):
        # BP_LabSpawn spawns BP_LabSpawnee: Speed linked, Label "hello" (class default "none"), Count 7 (= default)
        plan, s, files = self.generate("BP_LabSpawn")
        self.assertEqual(s["coverage"]["migrated"], s["coverage"]["nodes"])
        cpp = files["LabSpawnBase.cpp"]
        begin, finish = cpp.index("BeginDeferredActorSpawnFromClass"), cpp.index("FinishSpawningActor")
        speed = cpp.index('DwoNative::SetProperty(DeferredActor, TEXT("Speed"), MySpeed);')
        self.assertTrue(begin < speed < finish)                       # before BeginPlay runs, as the Blueprint does
        self.assertIn('TEXT("Label"), FString(TEXT("hello")));', cpp)
        self.assertNotIn('TEXT("Count"), 7', cpp)                     # same as the class default: the compiler skips it
        self.assertNotIn("Instigator", cpp)
        # another Blueprint class's variables: by name
        self.assertIn('SeenDoubled = DwoNative::GetProperty<double>(SpawnActor_ReturnValue, TEXT("Doubled"));', cpp)
        self.assertIn('DwoNative::SetProperty(SpawnActor_ReturnValue, TEXT("Count"), 42);', cpp)

    def test_exposed_pins_need_a_current_export(self):
        def old_export(doc):
            for g in doc["graphs"]:
                for n in g["nodes"]:
                    n.pop("exposed", None)
        plan = self.plan("BP_LabSpawn", old_export)
        ev = next(e for e in plan.events if e.bp == "ReceiveBeginPlay" and not e.extra.get("empty"))
        self.assertFalse(ev.migrated)
        self.assertIn("export again", ev.reason)

    def test_replicated_custom_events_are_rpcs(self):
        plan, s, files = self.generate("BP_LabNet")
        self.assertEqual(s["coverage"]["migrated"], s["coverage"]["nodes"])
        h, cpp = files["LabNetBase.h"], files["LabNetBase.cpp"]
        self.assertIn('UFUNCTION(BlueprintCallable, Server, Reliable, Category = "Default")\n\tvoid ServerAdd(int32 Amount);', h)
        self.assertIn("UFUNCTION(BlueprintCallable, Client, Reliable,", h)
        self.assertIn("void ClientNote(const FString& Text, const FVector& At);", h)      # RPC parameters by const ref
        self.assertIn("UFUNCTION(BlueprintCallable, NetMulticast, Unreliable,", h)
        self.assertIn("void ALabNetBase::ServerAdd_Implementation(int32 Amount)", cpp)
        self.assertIn("\tServerAdd(5);", cpp)                       # callers go through the RPC, as the Blueprint did
        # BeginPlay and Tick both run into MulticastPing: no label that nothing jumps to (C4102 is an error)
        self.assertNotRegex(cpp, r"(?m)^\w+:$")

    def test_behavior_tree_task_and_decorator(self):
        # BTTask_BlueprintBase / BTDecorator_BlueprintBase declare their events as implementable events: the Blueprint
        # keeps the event (the node still counts as implementing it) and calls the C++ body
        plan, s, files = self.generate("BTT_LabCount")
        self.assertEqual(s["coverage"]["migrated"], s["coverage"]["nodes"])
        self.assertIn("class GAME_API ULabCountBase : public UBTTask_BlueprintBase", files["LabCountBase.h"])
        cpp = files["LabCountBase.cpp"]
        self.assertIn("void ULabCountBase::ReceiveExecuteAINative(AAIController* OwnerController, APawn* ControlledPawn)", cpp)
        # NodeOwner is DefaultToSelf: its hidden pin is self, not None
        self.assertIn("UBTFunctionLibrary::GetBlackboardValueAsInt(this, CountKey)", cpp)
        self.assertIn("FinishExecute(", cpp)
        self.assertIn("AIModule", s["modules"])
        plan, s, files = self.generate("BTD_LabBelow")
        self.assertEqual(s["coverage"]["migrated"], s["coverage"]["nodes"])
        self.assertIn("bool PerformConditionCheckAINative(AAIController* OwnerController, APawn* ControlledPawn);", files["LabBelowBase.h"])
        self.assertIn("return UKismetMathLibrary::Less_IntInt(UBTFunctionLibrary::GetBlackboardValueAsInt(this, CountKey), Limit);", files["LabBelowBase.cpp"])
        f = next(f for f in s["functions"] if f["bp"] == "PerformConditionCheckAI")
        self.assertTrue(f["thunk"])

    def test_behavior_tree_service(self):
        plan, s, files = self.generate("BTS_LabTick")
        self.assertEqual(s["coverage"]["migrated"], s["coverage"]["nodes"])
        h, cpp = files["LabTickBase.h"], files["LabTickBase.cpp"]
        self.assertIn("class GAME_API ULabTickBase : public UBTService_BlueprintBase", h)
        self.assertIn("void ReceiveTickAINative(AAIController* OwnerController, APawn* ControlledPawn, float DeltaSeconds);", h)
        self.assertIn("void ReceiveActivationAINative(AAIController* OwnerController, APawn* ControlledPawn);", h)
        self.assertIn("UBTFunctionLibrary::SetBlackboardValueAsInt(this, TicksKey,", cpp)
        self.assertEqual({e["bp"]: e["kind"] for e in s["events"] if e["migrated"]},
                         {"ReceiveActivationAI": "thunk", "ReceiveTickAI": "thunk"})

    def test_signature_helpers(self):
        import convert_native as lens_native
        self.assertEqual(lens_native.enum_exec_value("TEnumAsByte<EMoveComponentAction::Type>", "Stop"), "EMoveComponentAction::Stop")
        self.assertEqual(lens_native.enum_exec_value("ETriggerEvent", "Started"), "ETriggerEvent::Started")
        self.assertEqual(lens_native.param_decl({"name": "Hit", "cpp": "FHitResult", "ref": True, "const": True}), "const FHitResult& Hit")
        self.assertEqual(lens_native.param_decl({"name": "R", "cpp": "TEnumAsByte<EEndPlayReason::Type>"}, enum_as_byte=False), "EEndPlayReason::Type R")
        self.assertEqual(lens_native.guid_args("90BA7C85447D62D6171E398EDD8E6B19"), "0x90BA7C85u, 0x447D62D6u, 0x171E398Eu, 0xDD8E6B19u")

    def test_anim_blueprint_uses_native_overrides_and_public_getters(self):
        plan, s, files = self.generate("ABP_Unarmed")
        ev = {e["bp"]: e for e in s["events"]}
        self.assertTrue(ev["BlueprintInitializeAnimation"]["migrated"], ev["BlueprintInitializeAnimation"]["reason"])
        cpp = files["UnarmedBase.cpp"]
        self.assertIn("void UUnarmedBase::NativeInitializeAnimation()", cpp)
        self.assertIn("GetCharacterMovement()", cpp)                                 # private member -> public getter
        self.assertNotIn("->CharacterMovement", cpp)

    def test_widget_members_the_parent_already_binds_are_not_redeclared(self):
        plan = self.plan("WBP_LeftPanel")
        s = plan.summary()
        widgets = {w["bp"]: w for w in s["widgets"]}
        self.assertFalse(widgets["BuildingTab"]["migrated"])                       # UAttributeLeftPanelWidget binds it
        self.assertIn("already declares", widgets["BuildingTab"]["reason"])
        empty = [e for e in s["events"] if "empty" in e["reason"]]
        self.assertTrue(empty)                                                      # unwired Event Construct etc.
        self.assertEqual(s["coverage"]["nodes"], 0)                                 # nothing real to move

    def trace(self, launch="X=0.000 Y=0.000 Z=800.000", var_name="Color Target", extra=None):
        step = {"name": "probe", "frame": 21, "subjectAlive": True,
                "subject": {"props": {var_name: "(R=1.000000,G=1.000000,B=1.000000,A=1.000000)", "ActorGuid": "AB12",
                                      "Owner": "/Temp/Untitled_3.Untitled_3:PersistentLevel.Thing", **(extra or {})},
                            "transform": "0,0,0|0,0,0|1,1,1", "components": {"Cylinder1": {"@world": "0.000001,0,0"}}},
                "probe": {"pendingLaunch": launch}}
        return {"ok": True, "steps": [step]}

    def test_behaviour_compare_same_with_float_noise_and_volatile_names(self):
        import convert_native as lens_native
        before = self.trace()
        after = self.trace(var_name="ColorTarget")                               # renamed in C++
        after["steps"][0]["subject"]["props"]["ActorGuid"] = "CD34"               # new for every spawn
        after["steps"][0]["subject"]["props"]["Owner"] = "/Temp/Untitled_9.Untitled_9:PersistentLevel.Thing"
        after["steps"][0]["subject"]["components"]["Cylinder1"]["@world"] = "0.0000004,0,0"
        r = lens_native.compare_traces(before, after, {"Color Target": "ColorTarget"})
        self.assertEqual(r["verdict"], "same", r["differences"])

    def test_behaviour_compare_reports_a_changed_effect(self):
        import convert_native as lens_native
        r = lens_native.compare_traces(self.trace(), self.trace(launch="X=0.000 Y=0.000 Z=400.000",
                                                               extra={"NativeLiteral_0": "/Game/M.M"}))
        self.assertEqual(r["verdict"], "different")
        self.assertEqual([d["value"] for d in r["differences"]], ["probe.pendingLaunch"])
        self.assertIn("actor.NativeLiteral_0", r["onlyOneSide"])                  # members only C++ has: listed, not counted
        self.assertIn("400", lens_native.behaviour_md("BP_JumpPad", r))
        self.assertEqual(lens_native.compare_traces({"ok": False, "error": "x"}, self.trace())["verdict"], "error")

    def test_build_cs_modules_are_added_once(self):
        import convert_native as lens_native
        body = "public class Game : ModuleRules {" + NL + TAB + "public Game(ReadOnlyTargetRules T) : base(T) {" + NL + TAB * 2 + 'PublicDependencyModuleNames.AddRange(new string[] { "Core", "Engine" });' + NL + TAB + "}" + NL + "}" + NL
        cs = write(self.tmp / "Game.Build.cs", body)
        self.assertEqual(lens_native.add_modules(cs, ["Niagara", "Engine"]), ["Niagara"])
        self.assertEqual(lens_native.add_modules(cs, ["Niagara", "UMG"]), ["UMG"])
        text = cs.read_text(encoding="utf-8")
        self.assertEqual(text.count("// dwookit native migration"), 1)
        self.assertIn('{ "Niagara", "UMG" }', text)

    # ---- names: what the Blueprint says, never a node id

    def test_names_that_are_not_cpp_names_are_romanized(self):
        import convert_native as cn
        # UHT takes ASCII names only ('UPROPERTY() int32 체력' stops it): Korean is romanized, the original stays as DisplayName
        for bp, cpp in [("체력", "Cheryeok"), ("최대 체력", "ChoedaeCheryeok"), ("HP_현재", "HP_Hyeonjae"),
                        ("Health", "Health"), ("class", "Class"), ("Super", "Super_"), ("3D Pos", "V3DPos")]:
            self.assertEqual(cn.ident(bp), cpp, bp)
        taken = {"cheryeok"}
        self.assertEqual(cn.unique_ident("체력", taken), "Cheryeok2")
        self.assertEqual(cn.unique_ident("체 력", taken), "CheRyeok3")

    def test_two_korean_variables_that_read_alike_get_two_names(self):
        def korean(doc):
            def walk(x):
                if isinstance(x, dict):
                    return {k: walk(v) for k, v in x.items()}
                if isinstance(x, list):
                    return [walk(v) for v in x]
                return {"ModeText": "모드 글자", "ModeName": "모드글자"}.get(x, x) if isinstance(x, str) else x
            doc.update(walk(doc))
        plan, s, files = self.generate("BP_LabData", korean)
        names = {v["bp"]: v["cpp"] for v in s["variables"]}
        self.assertEqual(names["모드 글자"], "ModeuGeulja")
        self.assertEqual(names["모드글자"], "Modeugeulja2")
        h = files["LabDataBase.h"]
        self.assertIn('meta = (DisplayName = "모드 글자"))', h)
        self.assertIn("FString ModeuGeulja;", h)
        self.assertIn("FName Modeugeulja2 = NAME_None;", h)
        self.assertEqual(s["coverage"]["migrated"], s["coverage"]["nodes"])

    def test_no_node_id_is_left_in_any_generated_name(self):
        """Temporaries and node state were named after the node's id (Tmp_052993C9_ReturnValue, Target_..., bGateGo_...):
        every one gets a name from the node and its pin, and the native map says which node each came from."""
        ids = re.compile(r"\b\w+_[0-9A-F]{8}(?:_\w+)?\b")
        for f in sorted(self.FIX.glob("*.json")):
            with self.subTest(f.stem):
                plan, s, files = self.generate(f.stem)
                for name, text in files.items():
                    self.assertEqual(ids.findall(text), [], f"{f.stem}/{name}")
                for n in s.get("names", []):
                    self.assertRegex(n["cpp"], r"^[A-Za-z_]\w*$")
                    self.assertEqual(len(n["node"]), 32)
        plan, s, files = self.generate("BP_LabFlow")
        self.assertIn("bLoopBreak", [n["cpp"] for n in s["names"]])
        self.assertIn("## Names of node values and node state", (self.tmp / "BP_LabFlow" / "BP_LabFlow.native.md").read_text(encoding="utf-8"))

    def test_a_node_name_never_takes_a_blueprint_name(self):
        # the Blueprint class derives from the generated one: a member named like a Blueprint variable would clash
        def own(doc):
            doc["variables"].append({"name": "SetPercent_Target", "type": {"category": "bool"}, "default": "false"})
        plan, s, files = self.generate("UI_LifeBar", own)
        self.assertNotIn("UProgressBar* SetPercent_Target ", files["LifeBarBase.cpp"])
        self.assertIn("UProgressBar* SetPercent_Target2 = nullptr;", files["LifeBarBase.cpp"])

    def test_literal_assets_are_named_after_the_asset(self):
        plan, s, files = self.generate("UI_LifeBar")
        self.assertNotIn("NativeLiteral_", files["LifeBarBase.h"] + files["LifeBarBase.cpp"])

    # ---- where the class goes: folder, file name, Public/Private

    def test_the_parent_class_module_is_a_dependency(self):
        import convert_native as lens_native
        doc = json.loads((self.FIX / "BP_SideScrollingPickup.json").read_text(encoding="utf-8"))
        # generated into another module of the project: it needs the module of its parent class (the game module)
        other = lens_native.Plan(json.loads(json.dumps(doc)), module="DwoQaGameplay").build()
        s = lens_native.write(other, self.tmp / "other")
        self.assertIn("DWO_Proj_01", s["modules"])
        self.assertIn("class DWOQAGAMEPLAY_API ASideScrollingPickupBase", (self.tmp / "other" / "SideScrollingPickupBase.h").read_text(encoding="utf-8"))
        # in the parent's own module: no dependency on itself
        same = lens_native.Plan(json.loads(json.dumps(doc)), module="DWO_Proj_01").build()
        self.assertNotIn("DWO_Proj_01", lens_native.write(same, self.tmp / "same")["modules"])
        # a behavior tree node's parent lives in AIModule
        self.assertIn("AIModule", lens_native.write(self.plan("BTD_LabBelow"), self.tmp / "btd")["modules"])

    def test_switch_has_authority_and_a_parent_call_with_no_native_body(self):
        # Lyra's B_ShootingTarget: BeginPlay -> Parent: BeginPlay -> Switch Has Authority (ActorMacros, not StandardMacros)
        import convert_native as cn
        doc = json.loads((self.FIX / "BP_LabFlow.json").read_text(encoding="utf-8"))
        graph = next(g for g in doc["graphs"] if g["name"] == "EventGraph")
        event = next(n for n in graph["nodes"] if n["id"].startswith("971C7F9A"))
        loop = next(n for n in graph["nodes"] if n["id"].startswith("987F9619"))
        exec_t = {"text": "exec", "category": "exec"}
        parent = {"id": "AA00000000000000000000000000PA01", "class": "K2Node_CallParentFunction", "title": "Parent: BeginPlay",
                  "member": "ReceiveBeginPlay", "memberOwner": "/Script/Engine.Actor", "role": "call", "kind": "call", "pos": [200, 0],
                  "pins": [{"name": "execute", "dir": "in", "type": exec_t, "links": [{"node": event["id"], "pin": "then"}]},
                           {"name": "then", "dir": "out", "type": exec_t, "links": [{"node": "AA00000000000000000000000000SW01", "pin": "Execute"}]}]}
        switch = {"id": "AA00000000000000000000000000SW01", "class": "K2Node_MacroInstance", "title": "Switch Has Authority",
                  "member": "Switch Has Authority", "memberOwner": "/Engine/EditorBlueprintResources/ActorMacros.ActorMacros",
                  "role": "macro", "kind": "macro", "pos": [400, 0],
                  "pins": [{"name": "Execute", "dir": "in", "type": exec_t, "links": [{"node": parent["id"], "pin": "then"}]},
                           {"name": "Authority", "dir": "out", "type": exec_t, "links": [{"node": loop["id"], "pin": "Execute"}]},
                           {"name": "Remote", "dir": "out", "type": exec_t}]}
        next(p for p in event["pins"] if p["name"] == "then")["links"] = [{"node": parent["id"], "pin": "execute"}]
        next(p for p in loop["pins"] if p["name"] == "Execute")["links"] = [{"node": switch["id"], "pin": "Authority"}]
        graph["nodes"] += [parent, switch]
        plan = cn.Plan(doc, module="DWO_Proj_01").build()
        begin = next(e for e in plan.events if e.extra["node"] == event["id"])
        self.assertTrue(begin.migrated, begin.reason)
        cn.write(plan, self.tmp / "auth")
        cpp = (self.tmp / "auth" / "LabFlowBase.cpp").read_text(encoding="utf-8")
        body = cpp[cpp.index("::BeginPlay()"):]
        self.assertIn("if (HasAuthority())", body)
        self.assertNotIn("Super::ReceiveBeginPlay", cpp)           # ProcessEvent would run a child Blueprint's event again
        self.assertIn("the parent call does nothing", body)
        # a BlueprintNativeEvent parent still calls the native body
        doc["native"]["functions"]["/Script/Engine.Actor:ReceiveBeginPlay"]["flags"].append("Native")
        cn.write(cn.Plan(doc, module="DWO_Proj_01").build(), self.tmp / "auth2")
        self.assertIn("Super::ReceiveBeginPlay_Implementation()", (self.tmp / "auth2" / "LabFlowBase.cpp").read_text(encoding="utf-8"))

    def test_a_parent_with_only_an_object_initializer_constructor(self):
        # Lyra: ALyraCharacterWithAbilities(const FObjectInitializer&) and no default constructor (C2512 otherwise)
        import convert_native as cn
        doc = json.loads((self.FIX / "BP_SideScrollingPickup.json").read_text(encoding="utf-8"))
        src = self.tmp / "Proj" / "Source"
        write(src / "DWO_Proj_01" / "DWO_Proj_01.Build.cs", "")
        header = src / "DWO_Proj_01" / "Variant_SideScrolling" / "Gameplay" / "SideScrollingPickup.h"
        write(header, "UCLASS()\nclass DWO_PROJ_01_API ASideScrollingPickup : public AActor\n{\n\tGENERATED_BODY()\npublic:\n"
                      "\tUE_API ASideScrollingPickup(const FObjectInitializer& ObjectInitializer);\n};\n")
        link = cn.parent_link(doc, src)
        self.assertTrue(link["initializer"])
        plan = cn.Plan(json.loads(json.dumps(doc)), module="DWO_Proj_01").build()
        plan.parent_initializer = link["initializer"]
        cn.write(plan, self.tmp / "init")
        cpp = (self.tmp / "init" / "SideScrollingPickupBase.cpp").read_text(encoding="utf-8")
        self.assertIn("ASideScrollingPickupBase::ASideScrollingPickupBase(const FObjectInitializer& ObjectInitializer)\n\t: Super(ObjectInitializer)", cpp)
        self.assertIn("ASideScrollingPickupBase(const FObjectInitializer& ObjectInitializer = FObjectInitializer::Get());",
                      (self.tmp / "init" / "SideScrollingPickupBase.h").read_text(encoding="utf-8"))
        # a parent with a default constructor only keeps the default one
        write(header, "UCLASS()\nclass DWO_PROJ_01_API ASideScrollingPickup : public AActor\n{\n\tGENERATED_BODY()\npublic:\n\tASideScrollingPickup();\n};\n")
        self.assertFalse(cn.parent_link(doc, src)["initializer"])

    def test_a_double_exposed_on_spawn_is_a_float_member(self):
        # UHT refuses ExposeOnSpawn on a double member (UE 5.7: "ExposeOnSpawn - Property cannot be exposed")
        import convert_native as cn
        doc = json.loads((self.FIX / "BP_SideScrollingPickup.json").read_text(encoding="utf-8"))
        real = {"text": "float", "category": "real", "subCategory": "double"}
        doc["variables"] = [{"name": "Speed", "type": real, "flags": ["InstanceEditable", "ExposeOnSpawn"], "default": "1.0"},
                            {"name": "Doubled", "type": real, "flags": ["InstanceEditable"], "default": "0.0"}]
        s = cn.write(cn.Plan(doc, module="DWO_Proj_01").build(), self.tmp / "spawn")
        h = (self.tmp / "spawn" / "SideScrollingPickupBase.h").read_text(encoding="utf-8")
        self.assertIn("meta = (ExposeOnSpawn = true))\n\tfloat Speed", h)
        self.assertIn("double Doubled", h)                     # not exposed: stays a double
        self.assertTrue(any("Speed is a float" in n for n in s["notes"]))
        self.assertIn("## Notes", cn.report_md(s))

    def test_a_parent_not_exported_from_its_module_keeps_the_class_in_that_module(self):
        import convert_native as cn
        doc = json.loads((self.FIX / "BP_SideScrollingPickup.json").read_text(encoding="utf-8"))
        src = self.tmp / "Proj" / "Source"
        write(src / "DWO_Proj_01" / "DWO_Proj_01.Build.cs", "")
        header = src / "DWO_Proj_01" / "Variant_SideScrolling" / "Gameplay" / "SideScrollingPickup.h"
        write(header, "class ASideScrollingPickup;\nUCLASS(abstract)\nclass ASideScrollingPickup : public AActor\n{\n};\n")
        link = cn.parent_link(doc, src)
        self.assertEqual((link["module"], link["class"], link["exported"]), ("DWO_Proj_01", "ASideScrollingPickup", False))
        problem = cn.link_problem(link, "DwoQaGameplay")
        self.assertIn("without DWO_PROJ_01_API", problem)
        self.assertIn("SideScrollingPickup.h", problem)
        self.assertEqual(cn.link_problem(link, "DWO_Proj_01"), "")       # in its own module: fine
        # generate refuses before it writes anything
        out = src / "DwoQaGameplay" / "Private" / "DwoNative"
        export = self.tmp / "pickup.json"
        export.write_text(json.dumps(doc), encoding="utf-8")
        with self.assertRaises(SystemExit) as e:
            cn.main(["generate", str(export), "--module", "DwoQaGameplay", "--out", str(out)])
        self.assertIn("DWO_PROJ_01_API", str(e.exception.code))
        self.assertFalse(out.exists())
        # exported with the macro: another module may derive from it
        write(header, "UCLASS(abstract)\nclass DWO_PROJ_01_API ASideScrollingPickup : public AActor\n{\n};\n")
        self.assertTrue(cn.parent_link(doc, src)["exported"])
        self.assertEqual(cn.link_problem(cn.parent_link(doc, src), "DwoQaGameplay"), "")
        # an engine parent is not in the project's Source: always exported
        self.assertTrue(cn.parent_link(json.loads((self.FIX / "BP_LabFlow.json").read_text(encoding="utf-8")), src)["exported"])
        # a converted Blueprint: its parent before the conversion, from native.json
        native = self.tmp / "BP_SideScrollingPickup.native.json"
        native.write_text(json.dumps({"parent": "ASideScrollingPickup", "parentPath": "/Script/DWO_Proj_01.SideScrollingPickup"}), encoding="utf-8")
        write(header, "class ASideScrollingPickup : public AActor {};\n")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            cn.main(["link", "--module", "DwoQaGameplay", "--source", str(src), "--native", str(native)])
        self.assertEqual(json.loads(buf.getvalue())["api"], "DWO_PROJ_01_API")

    def test_a_class_split_into_public_and_private(self):
        import convert_native as cn
        root = self.tmp / "Proj"
        write(root / "Proj.uproject", "{}")
        mod = root / "Source" / "Proj"
        write(mod / "Proj.Build.cs", "")
        doc = json.loads((self.FIX / "UI_LifeBar.json").read_text(encoding="utf-8"))
        plan = cn.Plan(doc, "LifeBarNative", module="Proj").build()
        self.assertEqual(plan.cpp, "ULifeBarNative")   # the prefix UHT wants is added
        s = cn.write(plan, mod / "Private" / "UI", mod / "Public" / "UI", "LifeBar")
        self.assertEqual(s["header"], "Source/Proj/Public/UI/LifeBar.h")
        self.assertEqual(s["source"], "Source/Proj/Private/UI/LifeBar.cpp")
        self.assertEqual(s["report"], "Source/Proj/Private/UI/UI_LifeBar.native.md")
        cpp = (mod / "Private" / "UI" / "LifeBar.cpp").read_text(encoding="utf-8")
        self.assertIn('#include "UI/LifeBar.h"', cpp)            # by its path under Public, on the module's include path
        self.assertIn('#include "LifeBar.generated.h"', (mod / "Public" / "UI" / "LifeBar.h").read_text(encoding="utf-8"))
        if s.get("files") and "DwoNativeLiterals.h" in s["files"]:
            self.assertTrue((mod / "Private" / "DwoNative" / "DwoNativeLiterals.h").is_file())

    def test_a_rebased_blueprint_is_known_by_its_generated_class(self):
        import convert_native as cn
        doc = json.loads((self.FIX / "UI_LifeBar.json").read_text(encoding="utf-8"))
        parent = cn.Export(doc).type_info(cn.Export(doc).native_parent())["cpp"]
        with self.assertRaises(SystemExit):
            cn.Plan(doc, module="Game", generated={parent}).build()

    def test_default_names_for_the_settings_windows(self):
        import convert_native as cn
        doc = json.loads((self.FIX / "BP_LabFlow.json").read_text(encoding="utf-8"))
        self.assertEqual(cn.default_names(doc), {"prefix": "A", "className": "ALabFlowBase", "fileName": "LabFlowBase", "parent": "AActor", "net": False})
        self.assertTrue(cn.default_names(json.loads((self.FIX / "BP_LabNet.json").read_text(encoding="utf-8")))["net"])   # RPCs: verify --net

    # ---- convert run: what stays in Blueprint next round

    def test_kept_parts_stay_in_blueprint(self):
        import convert_native as cn
        doc = json.loads((self.FIX / "BP_LabNet.json").read_text(encoding="utf-8"))
        plan = cn.Plan(doc, module="Game", keep={"ServerAdd"}).build()
        kept = [e for e in plan.events if e.bp == "ServerAdd"]
        self.assertTrue(kept and not kept[0].migrated)
        self.assertEqual(kept[0].reason, cn.KEPT_REASON)
        self.assertTrue(any(e.migrated for e in plan.events if e.bp == "MulticastPing"))

    def test_culprits_are_the_parts_that_set_what_differed(self):
        import convert_native as cn
        doc = json.loads((self.FIX / "BP_LabNet.json").read_text(encoding="utf-8"))
        plan, s, files = self.generate("BP_LabNet")
        diff = lambda *v: {"verdict": "different", "differences": [{"step": "frame 10", "value": x} for x in v]}
        self.assertEqual(cn.culprits(doc, s, diff("actor.Pings"))["keep"], ["MulticastPing"])
        self.assertEqual(sorted(cn.culprits(doc, s, diff("actor.Total", "client.actor.Pings"))["keep"]), ["MulticastPing", "ServerAdd"])
        half = cn.culprits(doc, s, diff("actor.@transform"))
        self.assertIn("larger half", half["why"])
        self.assertTrue(half["keep"])

    def test_culprits_of_a_compile_error_are_the_function_it_is_in(self):
        import convert_native as cn
        doc = json.loads((self.FIX / "BP_LabNet.json").read_text(encoding="utf-8"))
        plan, s, files = self.generate("BP_LabNet")
        src = self.tmp / "BP_LabNet" / "LabNetBase.cpp"
        line = next(i for i, l in enumerate(src.read_text(encoding="utf-8").splitlines(), 1) if "::MulticastPing_Implementation(" in l) + 2
        log = f"{src}({line}): error C2065: 'Nope': undeclared identifier\n"
        c = cn.culprits(doc, s, None, log, src)
        self.assertEqual(c["keep"], ["MulticastPing"])
        self.assertIn("did not compile", c["why"])


class BlueprintContextTests(TempDir):
    """lens_bp.py facts/refs and lens_ctx.py: small answers for agents from the Blueprint export."""
    FIX = Path(__file__).resolve().parent / "fixtures" / "native"

    def export(self, names):
        root = self.tmp / "blueprints"
        exported = []
        for n in names:
            bp = json.loads((self.FIX / f"{n}.json").read_text(encoding="utf-8"))
            d = bp["package"].lstrip("/")
            (root / d).mkdir(parents=True, exist_ok=True)
            (root / d / f"{n}.json").write_text(json.dumps(bp), encoding="utf-8")
            exported.append({"package": bp["package"], "name": n, "dir": d})
        (root / "export.json").write_text(json.dumps({"schema": "lens.bpexport/1", "exportedAtUtc": "2026-11-28T00:00:00Z",
                                                      "exported": exported, "missing": [], "failed": []}), encoding="utf-8")
        import lens_bp, convert_native
        # DwoConvert's result file, as dwookit writes it after an export when DwoConvert is installed
        convert_native.write_coverage(root, root.parent / "convert" / "coverage.json")
        lens_bp.write_folder(root, None)
        return root

    def ctx(self, root, *args):
        import io, contextlib, lens_ctx
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            lens_ctx.main(["--root", str(root), *args])
        return buf.getvalue()

    def test_references_cross_blueprints(self):
        root = self.export(["UI_TouchSimple", "BP_SideScrollingCharacter"])
        refs = json.loads((root / "refs.json").read_text(encoding="utf-8"))["symbols"]
        self.assertIn(("UI_TouchSimple", "call"), {(r[0], r[1]) for r in refs["BPI_TouchInterface.Primary Thumbstick"]})   # a message
        # the character implements another interface of the same function name: kept apart, by interface
        self.assertEqual({(r[0], r[1]) for r in refs["BPI_TouchInterface_SideScrolling.Primary Thumbstick"]},
                         {("BP_SideScrollingCharacter", "implement")})
        call = next(r for r in refs["BPI_TouchInterface.Primary Thumbstick"] if r[1] == "call")
        self.assertEqual(call[2], "on Thumbstick_Move.Stick Input")              # the event whose flow makes the call
        out = self.ctx(root, "refs", "Primary Thumbstick")
        self.assertIn("implement BP_SideScrollingCharacter", out)            # both symbols match the bare name
        self.assertIn("__dwookit/blueprints/Game/Input/Touch/UI_TouchSimple/UI_TouchSimple.md", out)

    def test_facts_coverage_sizes_and_fingerprint(self):
        root = self.export(["BP_LabFlow", "BTT_LabCount"])
        facts = json.loads((root / "facts.json").read_text(encoding="utf-8"))["blueprints"]
        flow = facts["BP_LabFlow"]
        self.assertEqual(flow["native"]["migrated"], flow["native"]["nodes"])     # the whole lab moves to C++
        self.assertLess(flow["bytes"]["md"], flow["bytes"]["json"] / 5)
        self.assertEqual(len(flow["fingerprint"]), 16)
        self.assertIn("nodes |", (root / "index.md").read_text(encoding="utf-8"))   # the C++ migration column
        out = self.ctx(root, "bp", "BP_LabFlow")
        self.assertIn("the migration moves 44/44 nodes (100%)", out)
        self.assertIn("% of the JSON", self.ctx(root, "stats"))
        self.assertIn("Changed since the export: none", self.ctx(root, "stale"))

    def test_fingerprint_ignores_export_time(self):
        import lens_bp
        bp = json.loads((self.FIX / "BP_LabFlow.json").read_text(encoding="utf-8"))
        again = json.loads(json.dumps(bp))
        again["exportedAtUtc"] = "2030-01-01T00:00:00Z"
        again["source"] = {"file": "x", "bytes": 1, "modifiedUtc": "2030-01-01T00:00:00Z"}
        self.assertEqual(lens_bp.fingerprint(bp), lens_bp.fingerprint(again))     # same content, same version
        again["variables"] = again["variables"][1:]
        self.assertNotEqual(lens_bp.fingerprint(bp), lens_bp.fingerprint(again))

    def test_agent_guide_points_at_ctx_and_migration(self):
        import lens_agent
        text = lens_agent.agent_md(self.tmp, self.tmp)
        self.assertIn("__dwookit.bat ctx refs <Symbol>", text)
        self.assertIn("fingerprint", text)
        self.assertIn("MSYS_NO_PATHCONV=1", text)                       # Git Bash rewrites /Game/... arguments
        self.assertNotIn("dwookit-convert", text)                        # only when DwoConvert is installed
        write(self.tmp / "state.json", json.dumps({"tools": {"convert": {"version": "3.0.0"}}}))
        self.assertIn("`dwookit-convert` (DwoConvert): Move Blueprint logic", lens_agent.agent_md(self.tmp, self.tmp))


class LibraryCase(TempDir):
    """A connected project and an empty library of its own (DWOOKIT_LIBRARY)."""

    def setUp(self):
        super().setUp()
        self.lib = self.tmp / "library"
        self.project = self.tmp / "Proj"
        self.forge = self.project / "__dwookit"
        self.forge.mkdir(parents=True)
        self.old = os.environ.get("DWOOKIT_LIBRARY")
        os.environ["DWOOKIT_LIBRARY"] = str(self.lib)

    def tearDown(self):
        if self.old is None:
            os.environ.pop("DWOOKIT_LIBRARY", None)
        else:
            os.environ["DWOOKIT_LIBRARY"] = self.old
        super().tearDown()

    def add_samples(self):
        import lens_library
        ins = write(self.tmp / "src" / "Team Rules.instructions.md",
                    "---\napplyTo: \"Source/**\"\ndescription: team C++ rules\n---\n# Team rules\nNo Tick in actors.\n")
        skill = self.tmp / "src" / "My Skill"
        write(skill / "SKILL.md", "# Review Blueprints\nChecks the exported pseudocode for Tick and casts.\n")
        write(skill / "scripts" / "check.py", "print('ok')\n")
        write(skill / ".git" / "HEAD", "x")
        n1, _ = lens_library.add_instruction(self.lib, ins)
        n2, notes = lens_library.add_skill(self.lib, skill)
        return n1, n2, notes


class LibraryTests(LibraryCase):
    """lens_library.py: the instruction and skill library, and what a project gets for Claude Code and Copilot."""

    def test_add_checks_names_and_front_matter(self):
        import lens_library
        n1, n2, notes = self.add_samples()
        self.assertEqual((n1, n2), ("team-rules", "my-skill"))
        self.assertTrue(any("description was missing" in n for n in notes))
        text = (self.lib / "skills" / "my-skill" / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\n"))
        self.assertIn("name: my-skill", text)
        self.assertIn("description: Review Blueprints", text)
        self.assertTrue((self.lib / "skills" / "my-skill" / "scripts" / "check.py").exists())
        self.assertFalse((self.lib / "skills" / "my-skill" / ".git").exists())
        items = lens_library.list_items(self.lib)
        self.assertEqual(items["defaults"], {"instructions": ["team-rules"], "skills": ["my-skill"], "files": []})   # new items are defaults
        self.assertEqual(items["instructions"][0]["applyTo"], "Source/**")
        self.assertEqual(items["targets"], ["claude", "copilot"])

    def test_skill_from_a_zip_and_unsafe_zips(self):
        import lens_library
        import zipfile
        z = self.tmp / "pack.zip"
        with zipfile.ZipFile(z, "w") as f:
            f.writestr("pack/deploy-check/SKILL.md", "---\nname: deploy-check\ndescription: Checks a package.\n---\nSteps.\n")
        self.assertEqual(lens_library.add_skill(self.lib, z)[0], "deploy-check")
        bad = self.tmp / "bad.zip"
        with zipfile.ZipFile(bad, "w") as f:
            f.writestr("../evil/SKILL.md", "x")
        with self.assertRaises(lens_library.LibraryError):
            lens_library.add_skill(self.lib, bad)
        with self.assertRaises(lens_library.LibraryError):
            lens_library.add_instruction(self.lib, write(self.tmp / "a.exe", "x"))

    def test_project_gets_the_selection_per_agent_and_loses_it(self):
        import lens_agent
        self.add_samples()
        write(self.project / ".claude" / "skills" / "my-skill" / "SKILL.md", "theirs")          # not dwookit's: kept
        self.assertEqual(lens_agent.main(["write", "--project", str(self.project)]), 0)
        claude = (self.project / "CLAUDE.local.md").read_text(encoding="utf-8")
        self.assertIn("@__dwookit/context/instructions/team-rules.md", claude)
        self.assertEqual((self.forge / "context" / "instructions" / "team-rules.md").read_text(encoding="utf-8").strip(),
                         "# Team rules\nNo Tick in actors.")
        cop = (self.project / ".github" / "instructions" / "dwookit-team-rules.instructions.md").read_text(encoding="utf-8")
        self.assertIn('applyTo: "Source/**"', cop)
        self.assertIn("No Tick in actors.", cop)
        self.assertEqual((self.project / ".claude" / "skills" / "my-skill" / "SKILL.md").read_text(encoding="utf-8"), "theirs")
        self.assertTrue((self.project / ".github" / "skills" / "my-skill" / ".dwookit-managed").exists())
        installed = json.loads((self.forge / "context" / "installed.json").read_text(encoding="utf-8"))["paths"]
        self.assertEqual(installed, [".github/instructions/dwookit-team-rules.instructions.md", ".github/skills/my-skill/"])
        self.assertEqual(json.loads((self.forge / "agent.json").read_text(encoding="utf-8"))["skills"], ["my-skill"])

        # Claude Code only: the Copilot files go, the Claude copy appears once the user's folder is gone
        shutil.rmtree(self.project / ".claude")
        self.assertEqual(lens_agent.main(["use", "--project", str(self.project), "--targets", "claude"]), 0)
        self.assertFalse((self.project / ".github" / "skills").exists())
        self.assertFalse((self.project / ".github" / "instructions" / "dwookit-team-rules.instructions.md").exists())
        self.assertFalse((self.project / ".github" / "instructions" / "dwookit.instructions.md").exists())
        self.assertTrue((self.project / ".claude" / "skills" / "my-skill" / ".dwookit-managed").exists())

        # nothing selected: block and copies removed, the user's instructions file stays
        self.assertEqual(lens_agent.main(["use", "--project", str(self.project), "--targets", "none"]), 0)
        self.assertFalse((self.project / ".claude").exists())
        self.assertFalse((self.project / "CLAUDE.local.md").exists())
        self.assertFalse((self.forge / "context" / "installed.json").exists())

        # uninstall removes every copy whatever the selection was
        lens_agent.main(["use", "--project", str(self.project), "--targets", "claude,copilot"])
        lens_agent.main(["remove", "--project", str(self.project)])
        for rel in (".claude", ".github", "CLAUDE.local.md"):
            self.assertFalse((self.project / rel).exists(), rel)

    def test_library_command_line(self):
        import lens_library
        n1, n2, _ = self.add_samples()
        self.assertEqual(lens_library.main(["defaults", "--instructions", "none", "--targets", "copilot"]), 0)
        items = lens_library.list_items(self.lib)
        self.assertEqual((items["defaults"]["instructions"], items["targets"]), ([], ["copilot"]))
        self.assertEqual(lens_library.main(["remove", "skill", n2]), 0)
        self.assertFalse((self.lib / "skills" / n2).exists())
        self.assertEqual(lens_library.main(["remove", "skill", n2]), 1)

    def test_reserved_folders_match_the_window(self):
        import lens_library
        gui = (ROOT / "gui" / "src" / "views_agentlib.h").read_text(encoding="utf-8")
        rows = re.findall(r'\{ "([a-z-]+)", "([a-z,]+)", "[^"]*", "([^"]*)", "([^"]*)"', gui)
        self.assertEqual([(i, a, d, g) for i, a, d, g in rows],
                         [(k["id"], k["agent"], k["dir"], k["glob"]) for k in lens_library.RESERVED])

    def test_reserved_kind_of_paths(self):
        import lens_library
        kind = lambda rel: (lens_library.kind_of(rel) or {}).get("id")
        self.assertEqual(kind("AGENTS.md"), "agents-md")
        self.assertEqual(kind(".claude/rules/ue/naming.md"), "claude-rules")
        self.assertEqual(kind(".claude/agents/reviewer.md"), "claude-agents")
        self.assertEqual(kind(".claude/skills/review"), "claude-skills")
        self.assertEqual(kind(".github/copilot-instructions.md"), "copilot-md")
        self.assertEqual(kind(".github/instructions/a/b.instructions.md"), "copilot-instructions")
        self.assertEqual(kind(".github/prompts/fix.prompt.md"), "copilot-prompts")
        self.assertEqual(kind(".github/hooks/policy.json"), "copilot-hooks")
        for rel in (".github/prompts/fix.md", ".github/instructions/x.md", ".claude/skills/a/b", "README.md", ".github/x.md"):
            self.assertIsNone(kind(rel), rel)

    def test_reserved_upload_import_and_front_matter(self):
        import lens_library
        lens_library.init_library(self.lib)
        self.assertTrue((self.lib / ".claude" / "agents").is_dir() and (self.lib / ".github" / "hooks").is_dir())
        rule = write(self.tmp / "src" / "Team Rule.md", "No Tick in actors.\n")
        rel, notes = lens_library.add_reserved(self.lib, "copilot-instructions", rule)
        self.assertEqual(rel, ".github/instructions/team-rule.instructions.md")
        self.assertIn('applyTo: "**"', (self.lib / rel).read_text(encoding="utf-8"))
        rel, _ = lens_library.add_reserved(self.lib, "claude-agents", rule, "reviewer")
        text = (self.lib / rel).read_text(encoding="utf-8")
        self.assertIn("name: reviewer", text)
        self.assertIn("description: No Tick in actors.", text)
        hooks = write(self.tmp / "src" / "policy.json", '{"hooks": {"preToolUse": [{"type": "command", "bash": "x"}]}}')
        rel, _ = lens_library.add_reserved(self.lib, "copilot-hooks", hooks)
        self.assertEqual(json.loads((self.lib / rel).read_text(encoding="utf-8"))["version"], 1)
        with self.assertRaises(lens_library.LibraryError):
            lens_library.add_reserved(self.lib, "claude-hooks", write(self.tmp / "src" / "bad.json", "[1]"))
        repo = self.tmp / "repo"
        write(repo / "AGENTS.md", "# Team\n")
        write(repo / ".claude" / "commands" / "ship.md", "Ship it.\n")
        write(repo / ".claude" / "skills" / "review" / "SKILL.md", "---\nname: review\ndescription: r\n---\nR\n")
        write(repo / ".github" / "prompts" / "notes.md", "not a prompt file\n")
        notes = lens_library.import_reserved(self.lib, repo)
        self.assertEqual(sorted(n.split(":")[0] for n in notes), [".claude/commands/ship.md", ".claude/skills/review", "AGENTS.md"])
        paths = {i["path"] for i in lens_library.list_items(self.lib)["files"]}
        self.assertTrue({"AGENTS.md", ".claude/skills/review", ".claude/agents/reviewer.md"} <= paths)
        self.assertEqual(lens_library.main(["remove", "file", "AGENTS.md"]), 0)
        self.assertFalse((self.lib / "AGENTS.md").exists())

    def test_reserved_files_applied_to_the_same_paths_and_removed(self):
        import lens_agent
        import lens_library
        write(self.lib / ".claude" / "agents" / "reviewer.md", "---\nname: reviewer\ndescription: r\n---\nR\n")
        write(self.lib / ".claude" / "hooks" / "fmt.json",
              '{"hooks": {"PostToolUse": [{"matcher": "Edit", "hooks": [{"type": "command", "command": "fmt"}]}]}}')
        write(self.lib / ".claude" / "hooks" / "fmt" / "run.ps1", "x")
        write(self.lib / ".github" / "prompts" / "fix.prompt.md", "Fix.\n")
        write(self.lib / "AGENTS.md", "# Team\n")
        write(self.lib / "CLAUDE.md", "# ours\n")
        write(self.project / "CLAUDE.md", "# the project's own\n")                                        # kept
        write(self.project / ".claude" / "settings.local.json", '{"permissions": {"allow": ["Bash(ls)"]}}')
        files = "AGENTS.md,CLAUDE.md,.claude/agents/reviewer.md,.claude/hooks/fmt.json,.github/prompts/fix.prompt.md"
        self.assertEqual(lens_agent.main(["use", "--project", str(self.project), "--files", files]), 0)
        self.assertEqual((self.project / "AGENTS.md").read_text(encoding="utf-8"), "# Team\n")
        self.assertEqual((self.project / "CLAUDE.md").read_text(encoding="utf-8"), "# the project's own\n")
        self.assertTrue((self.project / ".claude" / "agents" / "reviewer.md").exists())
        self.assertTrue((self.project / ".github" / "prompts" / "fix.prompt.md").exists())
        self.assertTrue((self.project / ".claude" / "hooks" / "fmt" / "run.ps1").exists())
        settings = json.loads((self.project / ".claude" / "settings.local.json").read_text(encoding="utf-8"))
        self.assertEqual(settings["permissions"], {"allow": ["Bash(ls)"]})
        self.assertEqual(settings["hooks"]["PostToolUse"][0]["matcher"], "Edit")
        installed = json.loads((self.forge / "context" / "installed.json").read_text(encoding="utf-8"))["paths"]
        self.assertIn(".claude/agents/reviewer.md", installed)
        self.assertNotIn("CLAUDE.md", installed)
        self.assertNotIn(lens_library.CLAUDE_SETTINGS, installed)                                     # the user's file

        # Copilot off: its prompt goes, the Claude ones stay; then nothing selected: all of it goes, the user's settings stay
        lens_agent.main(["use", "--project", str(self.project), "--targets", "claude"])
        self.assertFalse((self.project / ".github" / "prompts").exists())
        self.assertTrue((self.project / ".claude" / "agents" / "reviewer.md").exists())
        lens_agent.main(["use", "--project", str(self.project), "--targets", "claude,copilot", "--files", "none"])
        for rel in ("AGENTS.md", ".claude/agents", ".claude/hooks", ".github/prompts"):
            self.assertFalse((self.project / rel).exists(), rel)
        self.assertEqual(json.loads((self.project / ".claude" / "settings.local.json").read_text(encoding="utf-8")),
                         {"permissions": {"allow": ["Bash(ls)"]}})
        self.assertTrue((self.project / "CLAUDE.md").exists())

        # a settings file dwookit created goes with uninstall
        (self.project / ".claude" / "settings.local.json").unlink()
        lens_agent.main(["use", "--project", str(self.project), "--files", ".claude/hooks/fmt.json"])
        self.assertTrue((self.project / ".claude" / "settings.local.json").exists())
        lens_agent.main(["remove", "--project", str(self.project)])
        self.assertFalse((self.project / ".claude").exists())


class AgentTargetTests(LibraryTests):
    """Four agents: Codex and Gemini CLI get a root pointer file (only when the project has none) and share
    .agents/skills; a committed AGENTS.md is never touched."""

    def test_codex_and_gemini_pointers_and_shared_skills(self):
        import lens_agent
        import lens_library
        _, n2, _ = self.add_samples()
        subprocess.run(["git", "init", "-q", str(self.project)], check=True)
        self.assertEqual(lens_agent.main(["use", "--project", str(self.project), "--targets", "codex,gemini"]), 0)
        agents = (self.project / "AGENTS.md").read_text(encoding="utf-8")
        gemini = (self.project / "GEMINI.md").read_text(encoding="utf-8")
        self.assertIn("`__dwookit/context/AGENT.md`", agents)
        self.assertIn("`__dwookit/context/instructions/team-rules.md`", agents)
        self.assertIn("@./__dwookit/context/AGENT.md\n@./__dwookit/context/instructions/team-rules.md", gemini)
        self.assertTrue((self.project / ".agents" / "skills" / n2 / ".dwookit-managed").exists())
        self.assertFalse((self.project / ".claude").exists())
        self.assertFalse((self.project / "CLAUDE.local.md").exists())
        data = json.loads((self.forge / "context" / "installed.json").read_text(encoding="utf-8"))
        self.assertEqual(data["paths"], [".agents/skills/my-skill/", "AGENTS.md", "GEMINI.md"])
        self.assertEqual(data["library"], [".agents/skills/my-skill/"])   # the pointers are not the library's

        # Codex off: its pointer goes, the shared skill stays for Gemini; both off: everything goes
        lens_agent.main(["use", "--project", str(self.project), "--targets", "gemini"])
        self.assertFalse((self.project / "AGENTS.md").exists())
        self.assertTrue((self.project / "GEMINI.md").exists())
        self.assertTrue((self.project / ".agents" / "skills" / n2).is_dir())
        lens_agent.main(["use", "--project", str(self.project), "--targets", "claude"])
        for rel in ("GEMINI.md", ".agents"):
            self.assertFalse((self.project / rel).exists(), rel)

        # a committed AGENTS.md and the user's own GEMINI.md are left alone, and so is everything on uninstall
        write(self.project / "AGENTS.md", "team rules\n")
        subprocess.run(["git", "-C", str(self.project), "add", "AGENTS.md"], check=True)
        write(self.project / "GEMINI.md", "mine\n")
        lens_agent.main(["use", "--project", str(self.project), "--targets", "claude,copilot,codex,gemini"])
        lens_agent.main(["remove", "--project", str(self.project)])
        self.assertEqual((self.project / "AGENTS.md").read_text(encoding="utf-8"), "team rules\n")
        self.assertEqual((self.project / "GEMINI.md").read_text(encoding="utf-8"), "mine\n")
        self.assertEqual(lens_library.TARGETS, ("claude", "copilot", "codex", "gemini"))

    def test_default_agents_follow_this_pc(self):
        import lens_library
        home = self.tmp / "home"
        (home / ".gemini").mkdir(parents=True)
        old_env, old_home, old_which = os.environ.pop("DWOOKIT_AGENTS"), lens_library.Path.home, lens_library.shutil.which
        old_codex = os.environ.pop("CODEX_HOME", None)
        try:
            lens_library.Path.home = staticmethod(lambda: home)
            lens_library.shutil.which = lambda name: None
            self.assertEqual(lens_library.default_targets(), ["claude", "copilot", "gemini"])
            lens_library.shutil.which = lambda name: "C:/bin/codex.exe" if name == "codex" else None
            self.assertEqual(lens_library.default_targets(), ["claude", "copilot", "codex", "gemini"])
        finally:
            os.environ["DWOOKIT_AGENTS"] = old_env
            if old_codex is not None:
                os.environ["CODEX_HOME"] = old_codex
            lens_library.Path.home, lens_library.shutil.which = old_home, old_which
        self.assertEqual(lens_library.load_settings(self.lib)["targets"], ["claude", "copilot"])   # no library.json


class PersonalPackTests(LibraryCase):
    """dwookit_personal.py: the user's own instructions, skills and Claude hooks go into every project, always, and only
    into personal places; the team's files are never touched."""

    TEAM = {"CLAUDE.md": "# team rules\n", "AGENTS.md": "team agents\n", "GEMINI.md": "team gemini\n",
            ".claude/settings.json": '{"permissions": {"deny": ["Read(.env)"]}}\n',
            ".github/copilot-instructions.md": "team copilot\n"}

    def setUp(self):
        super().setUp()
        self.pack = self.tmp / "personal"
        os.environ["DWOOKIT_PERSONAL"] = str(self.pack)

    def tearDown(self):
        os.environ["DWOOKIT_PERSONAL"] = NO_PERSONAL
        super().tearDown()

    def make_pack(self):
        write(self.pack / "instructions" / "work-rules.md", "---\ndescription: my rules\n---\n# My rules\nVerify before reporting.\n")
        write(self.pack / "skills" / "my-helper" / "SKILL.md", "---\nname: my-helper\ndescription: Helps.\n---\nSteps.\n")
        write(self.pack / "skills" / "my-helper" / "__pycache__" / "x.pyc", "junk")
        self.hook = {"matcher": "Bash", "hooks": [{"type": "command", "command": "python guard.py"}]}
        write(self.pack / "hooks" / "guard.json", json.dumps({"hooks": {"PreToolUse": [self.hook]}}))
        write(self.pack / "hooks" / "guard" / "guard.py", "import sys\nsys.exit(0)\n")
        write(self.pack / "hooks" / "Bad Name.json", "{}")
        write(self.pack / "skills" / "no-skill-md" / "notes.txt", "x")

    def commit_team_files(self):
        subprocess.run(["git", "init", "-q", str(self.project)], check=True)
        for rel, text in self.TEAM.items():
            write(self.project / rel, text)
        subprocess.run(["git", "-C", str(self.project), "add", *self.TEAM], check=True)
        subprocess.run(["git", "-C", str(self.project), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "team"],
                       check=True)
        return {rel: (self.project / rel).read_bytes() for rel in self.TEAM}

    def test_collect_and_command(self):
        import dwookit_personal
        self.make_pack()
        pack = dwookit_personal.collect()
        self.assertEqual(list(pack["instructions"]), ["personal-work-rules"])
        self.assertEqual(list(pack["skills"]), ["my-helper"])
        self.assertEqual([f.name for f in pack["hooks"]], ["guard.json"])
        self.assertEqual(len(pack["notes"]), 2)                       # Bad Name.json, no-skill-md
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(dwookit_personal.main(["list", "--json"]), 0)
        data = json.loads(out.getvalue())
        self.assertEqual(data["hooks"][0]["events"], ["PreToolUse"])
        self.assertIn(".claude/settings.json", data["teamFilesNeverTouched"])
        empty = self.tmp / "fresh"
        os.environ["DWOOKIT_PERSONAL"] = str(empty)
        self.assertEqual(dwookit_personal.collect()["instructions"], {})
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(dwookit_personal.main(["init"]), 0)
        for d in ("instructions", "skills", "hooks"):
            self.assertTrue((empty / d).is_dir())
        self.assertIn("(.gitignore)", dwookit_personal.README)
        self.assertIn("personal/", (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines())

    def test_personal_pack_goes_to_personal_places_only(self):
        import lens_agent
        import lens_library
        team = self.commit_team_files()
        self.make_pack()
        self.assertEqual(lens_agent.main(["use", "--project", str(self.project), "--targets", "claude,copilot,codex,gemini"]), 0)
        p = self.project
        claude = (p / "CLAUDE.local.md").read_text(encoding="utf-8")
        self.assertIn("@__dwookit/context/instructions/personal-work-rules.md", claude)
        self.assertIn("Verify before reporting.", (self.forge / "context" / "instructions" / "personal-work-rules.md").read_text(encoding="utf-8"))
        self.assertIn("Verify before reporting.", (p / ".github" / "instructions" / "dwookit-personal-work-rules.instructions.md").read_text(encoding="utf-8"))
        for base in (".claude/skills", ".github/skills", ".agents/skills"):
            self.assertTrue((p / base / "my-helper" / ".dwookit-managed").exists(), base)
            self.assertFalse((p / base / "my-helper" / "__pycache__").exists(), base)
        settings = json.loads((p / ".claude" / "settings.local.json").read_text(encoding="utf-8"))
        self.assertEqual(settings["hooks"]["PreToolUse"], [self.hook])
        self.assertTrue((p / ".claude" / "hooks" / "guard" / "guard.py").exists())
        self.assertTrue((p / ".claude" / "hooks" / "guard" / ".dwookit-managed").exists())
        installed = json.loads((self.forge / "context" / "installed.json").read_text(encoding="utf-8"))["paths"]
        for rel in (".claude/hooks/guard/", ".claude/settings.local.json", ".claude/skills/my-helper/",
                    ".github/instructions/dwookit-personal-work-rules.instructions.md"):
            self.assertIn(rel, installed)                               # git-excluded, removed on uninstall
        self.assertEqual(json.loads((self.forge / "agent.json").read_text(encoding="utf-8"))["instructions"], [])   # not a library choice
        for rel, data in team.items():
            self.assertEqual((p / rel).read_bytes(), data, rel)         # the team's files: byte for byte
        status = subprocess.run(["git", "-C", str(p), "status", "--porcelain", "--", *self.TEAM], capture_output=True, text=True).stdout
        self.assertEqual(status, "")

        # the library selection changes: the personal pack stays
        self.add_samples()
        self.assertEqual(lens_agent.main(["use", "--project", str(p), "--instructions", "team-rules", "--skills", ""]), 0)
        claude = (p / "CLAUDE.local.md").read_text(encoding="utf-8")
        self.assertIn("@__dwookit/context/instructions/team-rules.md", claude)
        self.assertIn("@__dwookit/context/instructions/personal-work-rules.md", claude)
        self.assertTrue((p / ".claude" / "skills" / "my-helper").is_dir())
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            lens_agent.main(["status", "--project", str(p)])
        self.assertIn("personal pack   : instruction work-rules, skill my-helper, hook guard", out.getvalue())

        # an item leaves the pack: it leaves the project; the hook goes out of settings.local.json, which dwookit made
        shutil.rmtree(self.pack / "skills" / "my-helper")
        (self.pack / "hooks" / "guard.json").unlink()
        lens_agent.main(["write", "--project", str(p)])
        self.assertFalse((p / ".claude" / "skills" / "my-helper").exists())
        self.assertFalse((p / ".claude" / "hooks" / "guard").exists())
        self.assertFalse((p / ".claude" / "settings.local.json").exists())

        # uninstall: the personal copies go, the team's files stay
        lens_agent.main(["remove", "--project", str(p)])
        local = p / "CLAUDE.local.md"
        self.assertNotIn("personal-work-rules", local.read_text(encoding="utf-8") if local.exists() else "")
        self.assertFalse((p / ".github" / "instructions" / "dwookit-personal-work-rules.instructions.md").exists())
        for rel, data in team.items():
            self.assertEqual((p / rel).read_bytes(), data, rel)
        self.assertEqual(lens_library.CLAUDE_SETTINGS, ".claude/settings.local.json")

    def test_personal_hooks_keep_the_users_settings_and_skip_a_committed_one(self):
        import lens_agent
        self.make_pack()
        mine = {"permissions": {"allow": ["Bash(npm test)"]}, "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "beep"}]}]}}
        write(self.project / ".claude" / "settings.local.json", json.dumps(mine))
        lens_agent.main(["write", "--project", str(self.project)])
        s = json.loads((self.project / ".claude" / "settings.local.json").read_text(encoding="utf-8"))
        self.assertEqual(s["permissions"], mine["permissions"])
        self.assertEqual(s["hooks"]["Stop"], mine["hooks"]["Stop"])
        self.assertEqual(s["hooks"]["PreToolUse"], [self.hook])
        (self.pack / "hooks" / "guard.json").unlink()
        lens_agent.main(["write", "--project", str(self.project)])
        self.assertEqual(json.loads((self.project / ".claude" / "settings.local.json").read_text(encoding="utf-8")), mine)

        # committed settings.local.json (a team that shares it): never changed
        write(self.pack / "hooks" / "guard.json", json.dumps({"hooks": {"PreToolUse": [self.hook]}}))
        subprocess.run(["git", "init", "-q", str(self.project)], check=True)
        subprocess.run(["git", "-C", str(self.project), "add", "-f", ".claude/settings.local.json"], check=True)   # a global ignore may list it
        before = (self.project / ".claude" / "settings.local.json").read_bytes()
        lens_agent.main(["write", "--project", str(self.project)])
        self.assertEqual((self.project / ".claude" / "settings.local.json").read_bytes(), before)

    def test_personal_skill_wins_over_a_library_skill_of_the_same_name(self):
        import lens_agent
        _, n2, _ = self.add_samples()
        write(self.pack / "skills" / n2 / "SKILL.md", f"---\nname: {n2}\ndescription: mine.\n---\npersonal version\n")
        lens_agent.main(["use", "--project", str(self.project), "--skills", n2])
        self.assertIn("personal version", (self.project / ".claude" / "skills" / n2 / "SKILL.md").read_text(encoding="utf-8"))
        self.assertIn("personal pack", (self.project / ".claude" / "skills" / n2 / ".dwookit-managed").read_text(encoding="utf-8"))

    def test_window_shows_the_personal_pack(self):
        gui = (ROOT / "gui" / "src" / "views_agentlib.h").read_text(encoding="utf-8")
        for needle in ("DWOOKIT_PERSONAL", "개인 지침 폴더 열기", "팀 지침", "DrawPersonal(app);"):
            self.assertIn(needle, gui)
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("### 개인 지침", readme)


class BuiltinPackTests(LibraryCase):
    """packs/best-practice ships with dwookit: every connected project gets it with the personal pack, for Claude Code,
    GitHub Copilot and Codex, in personal places only; the team's files are never touched."""

    TEAM = PersonalPackTests.TEAM
    PACK = ROOT / "packs" / "best-practice"

    def setUp(self):
        super().setUp()
        self.personal = self.tmp / "personal"
        os.environ["DWOOKIT_PERSONAL"] = str(self.personal)
        os.environ["DWOOKIT_PACKS"] = str(ROOT / "packs")

    def tearDown(self):
        os.environ["DWOOKIT_PERSONAL"] = NO_PERSONAL
        os.environ["DWOOKIT_PACKS"] = NO_PACKS
        super().tearDown()

    def commit_team_files(self, team=None):
        team = team if team is not None else self.TEAM
        subprocess.run(["git", "init", "-q", str(self.project)], check=True)
        for rel, text in team.items():
            write(self.project / rel, text)
        if team:
            subprocess.run(["git", "-C", str(self.project), "add", *team], check=True)
            subprocess.run(["git", "-C", str(self.project), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q",
                            "-m", "team"], check=True)
        return {rel: (self.project / rel).read_bytes() for rel in team}

    def use(self, targets="claude,copilot,codex,gemini"):
        import lens_agent
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(lens_agent.main(["use", "--project", str(self.project), "--targets", targets]), 0)
        return out.getvalue()

    def hook_command(self, rel, event):
        data = json.loads((self.project / rel).read_text(encoding="utf-8"))
        return data["hooks"][event][0]["hooks"][0]["command"]

    def run_hook(self, command, payload):
        """The hook command as an agent runs it: through the shell, the payload on stdin."""
        data = payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8")
        return subprocess.run(command, shell=True, input=data, capture_output=True, timeout=60)

    def test_the_pack_ships_with_dwookit_and_is_on_until_turned_off(self):
        import dwookit_personal
        self.assertNotIn("packs/", (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines())
        source = json.loads((self.PACK / "source.json").read_text(encoding="utf-8"))
        self.assertEqual(source["repo"], "shanraisshan/claude-code-best-practice")
        self.assertRegex(source["lastReviewedCommit"], r"^[0-9a-f]{40}$")
        pack = dwookit_personal.collect()
        self.assertEqual([(p["name"], p["on"]) for p in pack["packs"]], [("best-practice", True)])
        self.assertEqual(list(pack["instructions"]), ["best-practice-principles"])
        self.assertEqual(sorted(f.stem for f in pack["hooks"]), ["dwookit-format", "dwookit-guard"])
        self.assertEqual(sorted(source["contents"]["hooks"]), sorted(f.stem for f in pack["hooks"]))
        self.assertEqual(pack["notes"], [])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(dwookit_personal.main(["off", "best-practice"]), 0)
        self.assertEqual(json.loads((self.personal / "settings.json").read_text(encoding="utf-8")), {"packs": {"best-practice": False}})
        pack = dwookit_personal.collect()
        self.assertEqual((pack["packs"][0]["on"], pack["instructions"], pack["hooks"]), (False, {}, []))
        with contextlib.redirect_stdout(out):
            self.assertEqual(dwookit_personal.main(["list", "--json"]), 0)
        self.assertFalse(json.loads(out.getvalue().split("\n", 1)[1])["packs"][0]["on"])
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(dwookit_personal.main(["on", "best-practice"]), 0)
        self.assertFalse((self.personal / "settings.json").exists())
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(dwookit_personal.main(["off", "no-such-pack"]), 1)

    def test_every_agent_gets_it_in_personal_places_only(self):
        import lens_agent
        team = self.commit_team_files()
        notes = self.use()
        p = self.project
        # Claude Code: the CLAUDE.local.md block imports the instruction copy
        self.assertIn("@__dwookit/context/instructions/best-practice-principles.md", (p / "CLAUDE.local.md").read_text(encoding="utf-8"))
        self.assertIn("되돌리기 어려운 명령", (self.forge / "context" / "instructions" / "best-practice-principles.md").read_text(encoding="utf-8"))
        # GitHub Copilot: a git-excluded instruction file for every path
        copilot = (p / ".github" / "instructions" / "dwookit-best-practice-principles.instructions.md").read_text(encoding="utf-8")
        self.assertTrue(copilot.startswith('---\napplyTo: "**"\n'), copilot[:80])
        self.assertIn("되돌리기 어려운 명령", copilot)
        # Codex: the team's AGENTS.md stays; .codex/config.toml (dwookit's) names the copies
        config = (p / ".codex" / "config.toml").read_text(encoding="utf-8")
        self.assertTrue(config.startswith(lens_agent.CODEX_CONFIG_MARK))
        try:
            import tomllib
            dev = tomllib.loads(config)["developer_instructions"]
        except ImportError:                       # Python before 3.11
            dev = config
        self.assertIn("`__dwookit/context/instructions/best-practice-principles.md`", dev)
        self.assertIn("AGENTS.md is the team's guidance", dev)
        self.assertIn(".codex/config.toml: written", notes)
        # hooks: one copy of the scripts, an absolute path in every agent's hook file
        hook_dir = Path(os.path.abspath(p / ".claude" / "hooks" / "dwookit-guard")).as_posix()
        for rel in (".claude/settings.local.json", ".codex/hooks.json"):
            cmd = self.hook_command(rel, "PreToolUse")
            self.assertIn(hook_dir, cmd, rel)
            self.assertNotIn("${DWOOKIT_HOOK_DIR}", (p / rel).read_text(encoding="utf-8"), rel)
            self.assertIn("format.py", self.hook_command(rel, "PostToolUse"), rel)
        self.assertTrue((p / ".claude" / "hooks" / "dwookit-guard" / "guard.py").exists())
        self.assertTrue((p / ".claude" / "hooks" / "dwookit-format" / ".dwookit-managed").exists())
        paths = json.loads((self.forge / "context" / "installed.json").read_text(encoding="utf-8"))["paths"]
        for rel in (".codex/config.toml", ".codex/hooks.json", ".claude/settings.local.json", ".claude/hooks/dwookit-guard/",
                    ".github/instructions/dwookit-best-practice-principles.instructions.md"):
            self.assertIn(rel, paths)                                   # git-excluded, removed on uninstall
        for rel, data in team.items():
            self.assertEqual((p / rel).read_bytes(), data, rel)         # the team's files: byte for byte
        self.assertEqual(subprocess.run(["git", "-C", str(p), "status", "--porcelain", "--", *self.TEAM],
                                        capture_output=True, text=True).stdout, "")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            lens_agent.main(["status", "--project", str(p)])
        self.assertIn("built-in pack   : best-practice on (instruction principles, hook dwookit-format, hook dwookit-guard)", out.getvalue())
        self.assertIn(".codex/config.toml written by dwookit", out.getvalue())

        # the installed guard, run the way each agent runs it, stops the same commands
        guard = self.hook_command(".claude/settings.local.json", "PreToolUse")
        self.assertEqual(guard, self.hook_command(".codex/hooks.json", "PreToolUse"))
        r = self.run_hook(guard, {"tool_name": "Bash", "tool_input": {"command": "rm -rf build"}})              # Claude Code
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("rm -rf", r.stderr.decode("utf-8"))
        r = self.run_hook(guard, {"tool_name": "Bash", "tool_input": {"command": ["bash", "-lc", "git reset --hard"]}})   # Codex
        self.assertEqual(r.returncode, 2, r.stderr)
        r = self.run_hook(guard, {"toolName": "bash", "toolArgs": json.dumps({"command": "git push --force origin main"})})  # Copilot
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertEqual(json.loads(r.stdout.decode("utf-8"))["permissionDecision"], "deny")
        for safe in ({"tool_input": {"command": "git push origin develop"}}, {"toolName": "bash", "toolArgs": {"command": "git status"}}):
            r = self.run_hook(guard, safe)
            self.assertEqual((r.returncode, r.stdout), (0, b""), r.stderr)
        self.assertEqual(self.run_hook(guard, b"not json").returncode, 0)

        # uninstall: every copy goes, the team's files stay
        with contextlib.redirect_stdout(io.StringIO()):
            lens_agent.main(["remove", "--project", str(p)])
        for rel in (".codex", ".claude/hooks", ".claude/settings.local.json",
                    ".github/instructions/dwookit-best-practice-principles.instructions.md"):
            self.assertFalse((p / rel).exists(), rel)
        for rel, data in team.items():                                  # .claude/settings.json among them
            self.assertEqual((p / rel).read_bytes(), data, rel)

    def test_codex_without_a_team_agents_md_reads_dwookits_agents_md(self):
        self.commit_team_files({})
        self.use("codex")
        p = self.project
        self.assertIn("`__dwookit/context/instructions/best-practice-principles.md`", (p / "AGENTS.md").read_text(encoding="utf-8"))
        self.assertFalse((p / ".codex" / "config.toml").exists())      # AGENTS.md is dwookit's: no second pointer
        self.assertTrue((p / ".codex" / "hooks.json").exists())
        self.assertTrue((p / ".claude" / "hooks" / "dwookit-guard" / "guard.py").exists())   # the scripts Codex runs
        self.assertFalse((p / ".claude" / "settings.local.json").exists())   # neither Claude Code nor Copilot is on

    def test_copilot_alone_reads_the_hooks_from_claude_settings_local(self):
        self.commit_team_files({})
        self.use("copilot")
        p = self.project
        self.assertIn("guard.py", self.hook_command(".claude/settings.local.json", "PreToolUse"))
        self.assertFalse((p / "CLAUDE.local.md").exists())
        self.assertFalse((p / ".codex").exists())

    def test_a_codex_file_of_the_team_or_the_user_is_left_alone(self):
        team = self.commit_team_files({**self.TEAM, ".codex/config.toml": 'model = "team"\n'})
        mine = '{"hooks": {"Stop": []}}\n'
        write(self.project / ".codex" / "hooks.json", mine)
        notes = self.use()
        self.assertEqual((self.project / ".codex" / "config.toml").read_bytes(), team[".codex/config.toml"])
        self.assertEqual((self.project / ".codex" / "hooks.json").read_text(encoding="utf-8"), mine)
        self.assertIn(".codex/config.toml: not changed (it is committed to git)", notes)
        self.assertIn(".codex/hooks.json exists and is not dwookit's", notes)
        import lens_agent
        with contextlib.redirect_stdout(io.StringIO()):
            lens_agent.main(["remove", "--project", str(self.project)])
        self.assertEqual((self.project / ".codex" / "config.toml").read_bytes(), team[".codex/config.toml"])
        self.assertEqual((self.project / ".codex" / "hooks.json").read_text(encoding="utf-8"), mine)

    def test_a_personal_hook_of_the_same_name_replaces_the_packs(self):
        import dwookit_personal
        mine = {"matcher": "Bash", "hooks": [{"type": "command", "command": "python my-guard.py"}]}
        write(self.personal / "hooks" / "dwookit-guard.json", json.dumps({"hooks": {"PreToolUse": [mine]}}))
        pack = dwookit_personal.collect()
        self.assertEqual([i["origin"] for i in pack["items"] if i["name"] == "dwookit-guard"], ["personal"])
        self.assertTrue(any("replaces" in n for n in pack["notes"]))
        self.commit_team_files({})
        self.use("claude")
        settings = json.loads((self.project / ".claude" / "settings.local.json").read_text(encoding="utf-8"))
        self.assertEqual(settings["hooks"]["PreToolUse"], [mine])
        self.assertIn("PostToolUse", settings["hooks"])                 # the pack's other hook stays

    def test_turning_the_pack_off_takes_it_out_of_the_project(self):
        import dwookit_personal
        self.commit_team_files({})
        self.use()
        dwookit_personal.set_pack("best-practice", False)
        self.use()
        p = self.project
        for rel in (".claude/settings.local.json", ".claude/hooks", ".codex/hooks.json",
                    "__dwookit/context/instructions/best-practice-principles.md",
                    ".github/instructions/dwookit-best-practice-principles.instructions.md"):
            self.assertFalse((p / rel).exists(), rel)
        self.assertNotIn("best-practice", (p / "AGENTS.md").read_text(encoding="utf-8"))

    def test_the_hooks_read_every_agents_payload(self):
        import runpy
        guard = runpy.run_path(str(self.PACK / "hooks" / "dwookit-guard" / "guard.py"))
        fmt = runpy.run_path(str(self.PACK / "hooks" / "dwookit-format" / "format.py"))
        cmd = guard["command_of"]
        self.assertEqual(cmd({"tool_input": {"command": "ls"}}), ("ls", False))
        self.assertEqual(cmd({"tool_input": {"command": ["git", "status"]}}), ("git status", False))
        self.assertEqual(cmd({"toolName": "bash", "toolArgs": {"command": "ls"}}), ("ls", True))
        self.assertEqual(cmd({"toolName": "bash", "toolArgs": '{"command": "ls"}'}), ("ls", True))
        for bad in ("rm -fr x", "rm -r -f x", "Remove-Item -Force -Recurse x", "rd /s /q x", "git push origin +main",
                    "git push --force-with-lease", "git reset --hard", "git clean -fdx"):
            self.assertIsNotNone(guard["check"](bad), bad)
        for ok in ("rm -r x", "rm x", "git reset --soft HEAD~1", "git clean -n", "Remove-Item -Force x", "ls -rf"):
            self.assertIsNone(guard["check"](ok), ok)
        base = str(self.tmp)
        paths = fmt["paths_of"]
        self.assertEqual(paths({"tool_input": {"file_path": "a.cpp"}}, base), [os.path.abspath(os.path.join(base, "a.cpp"))])
        self.assertEqual(paths({"toolName": "edit", "toolArgs": '{"path": "b.h"}'}, base), [os.path.abspath(os.path.join(base, "b.h"))])
        patch = "*** Begin Patch\n*** Update File: Source/c.cpp\n@@\n-x\n+y\n*** Add File: d.h\n+z\n*** End Patch"
        self.assertEqual(paths({"cwd": base, "tool_input": {"command": patch}}, "elsewhere"),
                         [os.path.abspath(os.path.join(base, "Source/c.cpp")), os.path.abspath(os.path.join(base, "d.h"))])

    def test_window_catalog_and_docs_show_the_builtin_pack(self):
        gui = (ROOT / "gui" / "src" / "views_agentlib.h").read_text(encoding="utf-8")
        for needle in ("DWOOKIT_PACKS", "기본 지침 · ", "\"personal \"", ".codex/config.toml", ".codex/hooks.json"):
            self.assertIn(needle, gui)
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for needle in ("packs/best-practice", "personal off best-practice", ".codex/config.toml"):
            self.assertIn(needle, readme)
        catalog = json.loads((ROOT / "tools" / "catalog.json").read_text(encoding="utf-8"))
        self.assertIn("agent-best-practice-pack", {f["id"] for f in catalog["tools"]})
        self.assertIn("packs/best-practice", (ROOT / "docs" / "TOOL-BOUNDARIES.md").read_text(encoding="utf-8"))


class ToolContextTests(LibraryTests):
    """dwookit_context.py: each installed tool's skills and rules in the selected agents' reserved folders, removed
    with the tool; the library never removes them."""

    def setUp(self):
        super().setUp()
        subprocess.run(["git", "init", "-q", str(self.project)], check=True)
        self.system = self.tmp / "dwookit"
        write(self.system / "agent-context" / "convert" / "skills" / "dwookit-convert" / "SKILL.md",
              "---\nname: dwookit-convert\ndescription: Move Blueprint logic to C++.\n---\n# steps\n")
        write(self.system / "agent-context" / "convert" / "skills" / "dwookit-convert" / "ref.md", "more\n")
        write(self.system / "agent-context" / "convert" / "rules" / "dwookit-convert-rule.md",
              "---\napplyTo: \"Source/**\"\n---\nPrefer DwoConvert.\n")
        write(self.system / "agent-context" / "assist" / "skills" / "Bad Name" / "SKILL.md", "x")

    def state(self, *tools):
        write(self.forge / "state.json", json.dumps({"tools": {t: {"version": "3.0.0"} for t in tools}}))

    def sync(self, targets):
        import dwookit_context
        return dwookit_context.sync(self.project, self.forge, targets, lambda rel: False, self.system)

    def test_installed_tool_gets_its_context_per_agent_and_loses_it(self):
        import dwookit_context
        src = dwookit_context.sources(self.system)
        self.assertEqual(list(src["convert"]["skills"]), ["dwookit-convert"])
        self.assertIn("must start with dwookit-", src["assist"]["problems"][0])
        self.state("lens")
        self.assertEqual(self.sync(["claude", "copilot", "codex", "gemini"]), ([], []))
        self.state("lens", "convert")
        notes, paths = self.sync(["claude", "copilot", "codex", "gemini"])
        self.assertEqual(paths, [".agents/skills/dwookit-convert/", ".claude/rules/dwookit-convert-rule.md",
                                 ".claude/skills/dwookit-convert/", ".github/instructions/dwookit-convert-rule.instructions.md",
                                 ".github/skills/dwookit-convert/"])
        self.assertTrue((self.project / ".claude/skills/dwookit-convert/ref.md").exists())
        self.assertIn("convert", (self.project / ".claude/skills/dwookit-convert/.dwookit-tool").read_text(encoding="utf-8"))
        cop = (self.project / ".github/instructions/dwookit-convert-rule.instructions.md").read_text(encoding="utf-8")
        self.assertTrue(cop.startswith('---\napplyTo: "Source/**"\n---\n<!-- dwookit tool context (convert)'))
        claude = (self.project / ".claude/rules/dwookit-convert-rule.md").read_text(encoding="utf-8")
        self.assertNotIn("applyTo", claude)
        self.assertEqual(self.sync(["claude", "copilot", "codex", "gemini"])[0], [])   # nothing changed, nothing written
        # Copilot switched off: only its copies go
        notes, paths = self.sync(["claude", "codex"])
        self.assertFalse((self.project / ".github").exists())
        self.assertTrue((self.project / ".agents/skills/dwookit-convert").is_dir())
        # tool removed: everything goes, empty folders too
        self.state("lens")
        notes, paths = self.sync(["claude", "codex"])
        self.assertEqual(paths, [])
        for rel in (".claude", ".agents"):
            self.assertFalse((self.project / rel).exists(), rel)
        self.assertFalse((self.forge / "context" / "tool-context.json").exists())

    def test_foreign_folders_are_left_alone(self):
        theirs = write(self.project / ".claude/skills/dwookit-convert/SKILL.md", "theirs")
        self.state("convert")
        notes, paths = self.sync(["claude"])
        self.assertIn(".claude/skills/dwookit-convert exists and is not dwookit's: left alone", notes)
        self.assertEqual(theirs.read_text(encoding="utf-8"), "theirs")
        self.state()
        self.sync(["claude"])
        self.assertEqual(theirs.read_text(encoding="utf-8"), "theirs")

    def test_agent_write_keeps_tool_contexts_beside_the_library_and_uninstall_removes_them(self):
        import dwookit_context
        import lens_agent
        old = dwookit_context.SYSTEM
        dwookit_context.SYSTEM = self.system
        try:
            self.add_samples()
            self.state("convert")
            self.assertEqual(lens_agent.main(["write", "--project", str(self.project)]), 0)
            rule = self.project / ".claude/rules/dwookit-convert-rule.md"
            self.assertTrue(rule.exists())
            data = json.loads((self.forge / "context" / "installed.json").read_text(encoding="utf-8"))
            self.assertIn(".claude/rules/dwookit-convert-rule.md", data["paths"])          # git exclude block
            self.assertNotIn(".claude/rules/dwookit-convert-rule.md", data["library"])
            lens_agent.main(["write", "--project", str(self.project)])                   # the library sync again
            self.assertTrue(rule.exists())
            self.assertIn("dwookit-convert", (self.forge / "context" / "AGENT.md").read_text(encoding="utf-8"))
            lens_agent.main(["off", "--project", str(self.project)])
            self.assertFalse(rule.exists())
            lens_agent.main(["on", "--project", str(self.project)])
            self.assertTrue(rule.exists())
            lens_agent.main(["remove", "--project", str(self.project)])
            for rel in (".claude", ".github", "CLAUDE.local.md"):
                self.assertFalse((self.project / rel).exists(), rel)
        finally:
            dwookit_context.SYSTEM = old

    def test_shipped_contexts_are_valid(self):
        import dwookit_context
        src = dwookit_context.sources()
        self.assertEqual(sorted(src), ["assist", "bridge", "canvas", "convert"])
        for tool, entry in src.items():
            self.assertEqual(entry["problems"], [], tool)
            self.assertIn(f"dwookit-{tool}", entry["skills"])
            for folder in entry["skills"].values():
                self.assertLess(len(dwookit_context.skill_description(folder)), 400)    # read by the agent on every task
        catalog = json.loads((ROOT / "tools" / "catalog.json").read_text(encoding="utf-8"))
        for tool in src:
            self.assertTrue(any(t["tool"] == tool and t["id"] == f"{tool}-agent-skill" for t in catalog["tools"]), tool)


class AgentContextTests(TempDir):
    """lens_agent.py: AGENT.md, the user's instructions shell and the pointer files for Claude Code and Copilot."""

    def setUp(self):
        super().setUp()
        self.project = self.tmp / "Proj"
        self.forge = self.project / "__dwookit"
        self.forge.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(self.project)], check=True)

    def run_agent(self, *args):
        import lens_agent
        return lens_agent.main([*args, "--project", str(self.project)])

    def test_agent_md_instructions_and_pointers(self):
        shutil.copytree(BlueprintPseudocodeTests.FIX, self.forge / "blueprints")
        lens_bp.write_folder(self.forge / "blueprints", self.project)
        self.assertEqual(self.run_agent("write"), 0)
        agent = (self.forge / "context" / "AGENT.md").read_text(encoding="utf-8")
        for text in ("3 tracked Blueprint(s)", "__dwookit/blueprints/index.md", "parts/", "Haiku",
                     "UFUNCTION(BlueprintCallable)", "| # | Blueprint | graph / function | change |",
                     "No explanations", "never open them", "(empty so far)"):
            self.assertIn(text, agent)
        self.assertLess(len(agent.split()), 900)                         # read on every task: keep it short
        user = self.project / ".github/instructions/project.instructions.md"
        self.assertTrue(user.read_text(encoding="utf-8").startswith('---\napplyTo: "**"\n---\n<!-- dwookit'))
        claude = (self.project / "CLAUDE.local.md").read_text(encoding="utf-8")
        self.assertIn("@__dwookit/context/AGENT.md\n@.github/instructions/project.instructions.md", claude)
        copilot = (self.project / ".github/instructions/dwookit.instructions.md").read_text(encoding="utf-8")
        self.assertTrue(copilot.startswith('---\napplyTo: "**"\n---\n'))
        # The user's file is never overwritten, and it is announced as winning once it says something.
        mine = user.read_text(encoding="utf-8") + "- Tick 금지\n"
        user.write_text(mine, encoding="utf-8")
        self.run_agent("write")
        self.assertEqual(user.read_text(encoding="utf-8"), mine)
        self.assertIn("it wins over this file", (self.forge / "context" / "AGENT.md").read_text(encoding="utf-8"))
        # 'agent off' keeps it; uninstall backs it up, then removes everything and the empty .github folders.
        self.run_agent("off")
        self.assertEqual(user.read_text(encoding="utf-8"), mine)
        backup = self.tmp / "backup"
        self.run_agent("remove", "--backup", str(backup))
        self.assertEqual((backup / "project.instructions.md").read_text(encoding="utf-8"), mine)
        self.assertFalse((self.project / "CLAUDE.local.md").exists())
        self.assertFalse((self.project / ".github").exists())

    def test_existing_files_keep_their_bytes(self):
        claude = self.project / "CLAUDE.local.md"
        original = b"\xef\xbb\xbfmy notes\r\nline 2\r\n"
        claude.write_bytes(original)
        self.run_agent("write")
        self.run_agent("write")                                         # a second write replaces, never duplicates
        data = claude.read_bytes()
        self.assertTrue(data.startswith(original))
        self.assertEqual(data.count(b">>> dwookit managed"), 1)
        self.assertNotIn(b"\n<", data.replace(b"\r\n", b""))             # CRLF kept throughout
        self.run_agent("remove")
        self.assertEqual(claude.read_bytes(), original)

    def test_committed_and_foreign_files_are_left_alone(self):
        claude = write(self.project / "CLAUDE.local.md", "team file\n")
        subprocess.run(["git", "-C", str(self.project), "add", "CLAUDE.local.md"], check=True)
        foreign = write(self.project / ".github/instructions/dwookit.instructions.md", "someone else's\n")
        self.run_agent("write")
        self.run_agent("remove")
        self.assertEqual(claude.read_text(encoding="utf-8"), "team file\n")
        self.assertEqual(foreign.read_text(encoding="utf-8"), "someone else's\n")

    def test_off_removes_pointers_and_keeps_them_off(self):
        self.run_agent("write")
        self.run_agent("off")
        self.assertFalse((self.project / "CLAUDE.local.md").exists())
        self.run_agent("write")                                         # e.g. after the next bp export
        self.assertFalse((self.project / "CLAUDE.local.md").exists())
        self.assertTrue((self.forge / "context" / "AGENT.md").exists())
        self.run_agent("on")
        self.assertTrue((self.project / "CLAUDE.local.md").exists())


class TargetListTests(TempDir):
    """lens_targets.py: Blueprints and C++ classes the user can pick, read from the project files."""

    def test_blueprints_classes_and_lists(self):
        import lens_targets
        p = self.tmp / "Proj"
        def asset(rel, *names):
            f = p / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(b"PKG" + b"".join(n.encode() + bytes(1) for n in names))
        asset("Content/Chars/BP_Hero.uasset", "Blueprint", "BlueprintGeneratedClass", "BP_Hero_C")
        asset("Content/UI/WBP_Hud.uasset", "WidgetBlueprint", "WidgetBlueprintGeneratedClass", "WBP_Hud_C")
        asset("Content/Data/DA_Item.uasset", "PrimaryDataAsset", "BlueprintGeneratedClass", "BP_Hero_C")   # only refers to one
        asset("Content/__ExternalActors__/L/0/AB12.uasset", "BlueprintGeneratedClass", "AB12_C")
        asset("Plugins/Feature/Content/BP_Gadget.uasset", "BlueprintGeneratedClass", "BP_Gadget_C")
        write(p / "Plugins/Feature/Feature.uplugin", "{}")
        asset("Plugins/__DwoCanvas/Content/BP_Ours.uasset", "BlueprintGeneratedClass", "BP_Ours_C")
        write(p / "Plugins/__DwoCanvas/DwoCanvas.uplugin", "{}")
        write(p / "Source/Game/Public/Enemy.h", "UCLASS(Blueprintable)\nclass GAME_API AEnemy : public ACharacter\n{};\n"
                                                "UCLASS(Abstract)\nclass UBaseThing final : public UObject {};\n")
        write(p / "__dwookit/bp-track.txt", "# list\n/Game/UI/\n")
        write(p / "__dwookit/sm-watch.txt", "BP_Hero_C 4\n")
        d = lens_targets.collect(p)
        bps = {b["package"]: b for b in d["blueprints"]}
        self.assertEqual(sorted(bps), ["/Feature/BP_Gadget", "/Game/Chars/BP_Hero", "/Game/UI/WBP_Hud"])
        self.assertEqual(bps["/Game/UI/WBP_Hud"]["kind"], "widget")
        self.assertTrue(bps["/Game/UI/WBP_Hud"]["tracked"])               # folder entry covers it
        self.assertFalse(bps["/Game/Chars/BP_Hero"]["tracked"])
        self.assertTrue(bps["/Game/Chars/BP_Hero"]["watched"])
        classes = {c["name"]: c for c in d["classes"]}
        self.assertEqual(classes["AEnemy"]["runtimeClass"], "Enemy")
        self.assertEqual(classes["AEnemy"]["parent"], "ACharacter")
        self.assertTrue(classes["AEnemy"]["actor"])
        self.assertTrue(classes["UBaseThing"]["abstract"])


class ExplainTests(TempDir):
    """lens_explain.py: a tracked Blueprint as a person reads it (composition, behaviors, flow, logic)."""

    FIX = BlueprintPseudocodeTests.FIX

    def bp(self, rel: str) -> dict:
        name = rel.rsplit("/", 1)[-1]
        return json.loads((self.FIX / rel / f"{name}.json").read_text(encoding="utf-8"))

    @staticmethod
    def texts(steps):
        for s in steps:
            yield s["text"]
            yield from ExplainTests.texts(s.get("children", []))

    def test_door_behaviors_in_plain_words(self):
        import lens_explain
        d = lens_explain.explain(self.bp("Game/LevelPrototyping/Interactable/Door/BP_DoorFrame"))
        names = [b["name"] for b in d["behaviors"]]
        # engine events first, events others call next, functions, Construction Script last
        self.assertEqual(names[:3], ["BeginPlay", "ActorBeginOverlap", "ActorEndOverlap"])
        self.assertEqual(names[-1], "UserConstructionScript")
        by = {b["name"]: b for b in d["behaviors"]}
        self.assertEqual(by["ActorBeginOverlap"]["trigger"], "다른 액터가 겹치기 시작하면")
        overlap = list(self.texts(by["ActorBeginOverlap"]["steps"]))
        self.assertIn("'Open Door' 실행", overlap)
        self.assertIn("Door Control 재생", overlap)                  # the custom event is expanded in place
        self.assertIn("Door2가 있으면", overlap)
        end = list(self.texts(by["ActorEndOverlap"]["steps"]))
        self.assertIn("Box에 겹친 Character 목록의 개수 = 0이면", end)
        self.assertIn("ActorBeginOverlap", by["Open Door"]["calledBy"])
        self.assertEqual(by["BeginPlay"]["writes"], ["Closed Position", "Closed Position_0"])
        # Set Mesh is called five times: expanded once, then referred to
        ucs = list(self.texts(by["UserConstructionScript"]["steps"]))
        self.assertEqual(sum(1 for t in ucs if t == "컴포넌트 추가 (RelativeTransform)"), 1)
        self.assertIn("'Set Mesh' 실행 (위와 같은 흐름, 다시 펼치지 않음)", ucs)
        comp = d["composition"]
        self.assertEqual([c["role"] for c in comp["components"]][:2], ["기준점 (위치만)", "감지·충돌 영역"])
        self.assertIn("Door Size", [s["name"] for s in comp["settings"]])
        self.assertIn("Closed Position", [s["name"] for s in comp["state"]])
        self.assertIn("BeginPlay".replace("BeginPlay", "Begin Play"), [b["title"] for b in d["behaviors"]])
        # every step keeps the pseudocode line it comes from (the logic level)
        self.assertTrue(any(s.get("detail", "").startswith("Door Control.Play") for s in lens_explain.Explainer.flatten(by["Open Door"]["steps"])))

    def test_jump_pad_negation_cast_and_summary(self):
        import lens_explain
        d = lens_explain.explain(self.bp("Game/LevelPrototyping/Interactable/JumpPad/BP_JumpPad"))
        steps = list(self.texts(d["behaviors"][0]["steps"]))
        self.assertIn("OtherActor에 태그 Exclusion Tag가 붙어 있지 않으면", steps)
        self.assertIn("Character가 맞으면", steps)
        self.assertIn("변환한 Character를 튕겨 보내기 (Launch Velocity: Velocity, ZOverride: true)", steps)
        self.assertIn("다른 액터가 겹치기 시작하면 변환한 Character를 튕겨 보내기", d["summary"])
        self.assertNotIn("(를)", json.dumps(d, ensure_ascii=False))     # particles picked, never hedged
        self.assertIn("감지·충돌 영역", d["summary"])

    def test_cpp_bodies_and_callers(self):
        import lens_explain
        p = self.tmp / "Proj"
        write(p / "Source/Game/Hero.h", "UCLASS()\nclass GAME_API AHero : public ACharacter\n{\n};\n")
        write(p / "Source/Game/Hero.cpp", "#include \"Hero.h\"\n\nvoid AHero::DoMove(float Right, float Forward)\n{\n"
                                          "\tAddMovementInput(GetActorRightVector(), Right);\n}\n\n"
                                          "void AHero::TakeHit(float Damage)\n{\n\tHealth -= Damage;\n\tOnHurt();\n}\n")
        cpp = lens_explain.CppIndex(p)
        hit = cpp.find(["Hero"], "DoMove")
        self.assertEqual(hit["file"], "Source/Game/Hero.cpp")
        self.assertEqual(hit["line"], 3)
        self.assertEqual(hit["body"], ["\tAddMovementInput(GetActorRightVector(), Right);"])
        self.assertEqual(cpp.callers("OnHurt"), ["AHero::TakeHit"])
        self.assertEqual(cpp.parents["Hero"], "Character")
        bp = {"name": "BP_Hero", "parent": "/Script/Game.Hero", "parentChain": ["/Script/Game.Hero"], "graphs": []}
        self.assertEqual(lens_explain.kind_words(bp, cpp), "걸어 다니는 캐릭터")

    def test_folder_writes_html_json_and_prompt(self):
        import lens_explain
        root = self.tmp / "blueprints"
        shutil.copytree(self.FIX, root)
        lens_bp.write_folder(root, None)
        self.assertEqual(lens_explain.write_all(root, None), 0)
        door = root / "Game/LevelPrototyping/Interactable/Door/BP_DoorFrame"
        doc = json.loads((door / "BP_DoorFrame.explain.json").read_text(encoding="utf-8"))
        self.assertEqual(doc["schema"], "lens.explain/1")
        page = (door / "BP_DoorFrame.html").read_text(encoding="utf-8")
        for text in ("<h2>구성</h2>", "<h2>행동과 흐름</h2>", "다른 액터가 겹치기 시작하면", "class='pc'"):
            self.assertIn(text, page)
        self.assertIn("BP_DoorFrame.agent.json", (door / "BP_DoorFrame.explain-prompt.md").read_text(encoding="utf-8"))
        self.assertIn("BP_DoorFrame.html", (root / "index.html").read_text(encoding="utf-8"))
        # an agent's wording is shown next to the rule-based text, for the version it was written for only
        self.assertIn("fingerprint", (door / "BP_DoorFrame.explain-prompt.md").read_text(encoding="utf-8"))
        write(door / "BP_DoorFrame.agent.json", json.dumps({"fingerprint": doc["fingerprint"], "summary": "캐릭터가 다가오면 열리는 문",
                                                           "behaviors": {"b1": "문이 열린다"}}, ensure_ascii=False))
        lens_explain.write_all(root, None)
        self.assertIn("캐릭터가 다가오면 열리는 문", (door / "BP_DoorFrame.html").read_text(encoding="utf-8"))
        write(door / "BP_DoorFrame.agent.json", json.dumps({"fingerprint": "0000", "summary": "캐릭터가 다가오면 열리는 문"}, ensure_ascii=False))
        lens_explain.write_all(root, None)
        page = (door / "BP_DoorFrame.html").read_text(encoding="utf-8")
        self.assertNotIn("캐릭터가 다가오면 열리는 문", page)                       # written for another version: hidden
        self.assertIn("이전 버전", page)


class GameFlowTests(TempDir):
    """lens_flow.py: map -> GameMode -> player objects -> what they spawn, own and use."""

    def make_run(self):
        project = self.tmp / "Proj"
        run = self.tmp / "run"
        raw, out = run / "raw", run / "out"
        raw.mkdir(parents=True)
        out.mkdir(parents=True)

        def bp(name, folder="/Game/G"):
            return f"bp:{folder}/{name}.{name}_C"

        def uc(name):
            return f"uclass:/Script/Game.{name}"

        symbols = [
            {"key": uc("GameModeBase").replace("Game.", "Engine."), "kind": "class", "name": "GameModeBase", "external": True},
            {"key": "uclass:/Script/Engine.PlayerController", "kind": "class", "name": "PlayerController", "external": True},
            {"key": "uclass:/Script/Engine.Character", "kind": "class", "name": "Character", "external": True},
            {"key": "uclass:/Script/Engine.Actor", "kind": "class", "name": "Actor", "external": True},
            {"key": "uclass:/Script/UMG.UserWidget", "kind": "class", "name": "UserWidget", "external": True},
            {"key": uc("HeroGameMode"), "kind": "class", "name": "HeroGameMode", "external": False, "file": "Source/Game/HeroGameMode.h"},
            {"key": uc("Spawner"), "kind": "class", "name": "Spawner", "external": False, "file": "Source/Game/Spawner.h"},
            {"key": bp("BP_GameMode"), "kind": "blueprint", "name": "BP_GameMode", "external": False, "package": "/Game/G/BP_GameMode"},
            {"key": bp("BP_Controller"), "kind": "blueprint", "name": "BP_Controller", "external": False, "package": "/Game/G/BP_Controller"},
            {"key": bp("BP_Hero"), "kind": "blueprint", "name": "BP_Hero", "external": False, "package": "/Game/G/BP_Hero"},
            {"key": bp("BP_Spawner"), "kind": "blueprint", "name": "BP_Spawner", "external": False, "package": "/Game/G/BP_Spawner"},
            {"key": bp("BP_Enemy"), "kind": "blueprint", "name": "BP_Enemy", "external": False, "package": "/Game/G/BP_Enemy"},
            {"key": bp("WBP_Hud"), "kind": "blueprint", "name": "WBP_Hud", "external": False, "package": "/Game/G/WBP_Hud"},
            {"key": bp("BP_Unused"), "kind": "blueprint", "name": "BP_Unused", "external": False, "package": "/Game/G/BP_Unused"},
            {"key": "asset:/Game/Maps/L_Main", "kind": "asset", "name": "L_Main", "external": False, "asset_class": "/Script/Engine.World"},
            {"key": "asset:/Game/G/BP_GameMode", "kind": "asset", "name": "BP_GameMode", "external": False, "asset_class": "/Script/Engine.Blueprint"},
            {"key": "asset:/Game/G/BP_Spawner", "kind": "asset", "name": "BP_Spawner", "external": False, "asset_class": "/Script/Engine.Blueprint"},
        ]
        inherits = [
            (uc("HeroGameMode"), "uclass:/Script/Engine.GameModeBase"), (bp("BP_GameMode"), uc("HeroGameMode")),
            (bp("BP_Controller"), "uclass:/Script/Engine.PlayerController"), (bp("BP_Hero"), "uclass:/Script/Engine.Character"),
            (uc("Spawner"), "uclass:/Script/Engine.Actor"), (bp("BP_Spawner"), uc("Spawner")),
            (bp("BP_Enemy"), "uclass:/Script/Engine.Character"), (bp("WBP_Hud"), "uclass:/Script/UMG.UserWidget"),
            (bp("BP_Unused"), "uclass:/Script/Engine.Actor"),
        ]
        relations = [{"source": s, "target": t, "type": "Inherits"} for s, t in inherits]
        relations += [
            {"source": "asset:/Game/Maps/L_Main", "target": "asset:/Game/G/BP_GameMode", "type": "AssetHardRef"},
            {"source": "asset:/Game/Maps/L_Main", "target": "asset:/Game/G/BP_Spawner", "type": "AssetHardRef"},
            {"source": bp("BP_Spawner"), "target": uc("Spawner"), "type": "Calls", "evidence": ["own parent"]},
        ]
        write(out / "graph.json", json.dumps({"symbols": symbols, "relations": relations}))
        cls = "/Script/Engine.BlueprintGeneratedClass'/Game/G/{0}.{0}_C'"
        write(raw / "blueprints.json", json.dumps({"blueprints": [
            {"generatedClass": "/Game/G/BP_GameMode.BP_GameMode_C",
             "classDefaults": [{"name": "PlayerControllerClass", "value": cls.format("BP_Controller")}]},
            {"generatedClass": "/Game/G/BP_Spawner.BP_Spawner_C",
             "classDefaults": [{"name": "EnemyClass", "value": cls.format("BP_Enemy")}]},
            {"generatedClass": "/Game/G/BP_Hero.BP_Hero_C", "graphs": [{"name": "EventGraph", "nodes": [
                {"class": "K2Node_CreateWidget", "title": "Create WBP Hud Widget", "classArg": "/Game/G/WBP_Hud.WBP_Hud_C"}]}]},
        ]}))
        write(out / "features.json", json.dumps({"classes": [{"key": bp("BP_Hero"), "behaviors": [{"name": "점프"}, {"name": "공격"}]}]}))
        # C++: the GameMode's pawn comes from a ConstructorHelpers class finder
        write(project / "Source/Game/HeroGameMode.cpp",
              'AHeroGameMode::AHeroGameMode()\n{\n\tstatic ConstructorHelpers::FClassFinder<APawn> PawnBP(TEXT("/Game/G/BP_Hero"));\n'
              "\tDefaultPawnClass = PawnBP.Class;\n}\n")
        write(project / "Config/DefaultEngine.ini", "[/Script/EngineSettings.GameMapsSettings]\nGameDefaultMap=/Game/Maps/L_Main.L_Main\n"
                                                     "GlobalDefaultGameMode=/Game/G/BP_GameMode.BP_GameMode_C\n")
        return raw, out, project, bp

    def test_flow_from_map_to_what_objects_make(self):
        import lens_flow
        raw, out, project, bp = self.make_run()
        doc = lens_flow.build(raw, out, project)
        edges = {(e["from"], e["to"]): e for e in doc["edges"]}
        self.assertEqual(edges[("map:/Game/Maps/L_Main", bp("BP_GameMode"))]["kind"], "slot")       # World Settings
        self.assertEqual(edges[("map:/Game/Maps/L_Main", bp("BP_Spawner"))]["kind"], "places")
        self.assertEqual(edges[(bp("BP_GameMode"), bp("BP_Controller"))]["labels"][0], "플레이어 컨트롤러")
        # DefaultPawnClass is set in the C++ parent's constructor and reaches the Blueprint child
        self.assertEqual(edges[(bp("BP_GameMode"), bp("BP_Hero"))]["labels"][0], "플레이어 폰")
        self.assertEqual(edges[(bp("BP_Controller"), bp("BP_Hero"))]["kind"], "possesses")
        self.assertEqual(edges[(bp("BP_Spawner"), bp("BP_Enemy"))]["labels"], ["EnemyClass"])
        self.assertEqual(edges[(bp("BP_Hero"), bp("WBP_Hud"))]["kind"], "creates")
        self.assertNotIn((bp("BP_Spawner"), "uclass:/Script/Game.Spawner"), edges)                 # calls into its own parent
        self.assertEqual(doc["roots"][0], {"key": "map:/Game/Maps/L_Main", "name": "L_Main", "kind": "map", "default": True})
        self.assertEqual(doc["nodes"][bp("BP_Hero")]["role"], "character")
        self.assertEqual(doc["nodes"][bp("BP_Hero")]["behaviors"], ["점프", "공격"])
        self.assertEqual([u["name"] for u in doc["unreached"]], ["BP_Unused"])                        # C++ bases count via children
        keys, shown = lens_flow.reachable(doc, "map:/Game/Maps/L_Main", depth=4)
        self.assertIn(bp("WBP_Hud"), keys)                                                          # map -> mode -> pawn -> widget
        html_text = lens_flow.render_html(doc)
        self.assertIn("<h2>게임 흐름</h2>", html_text)
        self.assertIn("flowchart LR", html_text)

    def test_map_prefix_game_modes_and_travel_from_source(self):
        """LN-2: GameModeMapPrefixes (and aliases) pick a map's GameMode; LN-3: /Game paths, settings members and
        travel calls in C++ / Config become links marked as inferred from source, with file:line evidence."""
        import lens_flow
        raw, out, project, bp = self.make_run()
        graph = json.loads((out / "graph.json").read_text(encoding="utf-8"))
        uc = lambda n: f"uclass:/Script/Game.{n}"  # noqa: E731
        graph["symbols"] += [
            {"key": "asset:/Game/Maps/L_World", "kind": "asset", "name": "L_World", "external": False, "asset_class": "/Script/Engine.World"},
            {"key": "asset:/Game/Maps/L_Edit", "kind": "asset", "name": "L_Edit", "external": False, "asset_class": "/Script/Engine.World"},
            {"key": "asset:/Game/Maps/DM_Arena", "kind": "asset", "name": "DM_Arena", "external": False, "asset_class": "/Script/Engine.World"},
            {"key": uc("WorldGameMode"), "kind": "class", "name": "WorldGameMode", "external": False, "file": "Source/Game/WorldGameMode.h"},
            {"key": uc("HeroController"), "kind": "class", "name": "HeroController", "external": False, "file": "Source/Game/HeroController.h"},
            {"key": uc("GameSettings"), "kind": "class", "name": "GameSettings", "external": False, "file": "Source/Game/GameSettings.h"},
            {"key": bp("WBP_Editor"), "kind": "blueprint", "name": "WBP_Editor", "external": False, "package": "/Game/G/WBP_Editor"},
        ]
        graph["relations"] += [{"source": s, "target": t, "type": "Inherits"} for s, t in [
            (uc("WorldGameMode"), "uclass:/Script/Engine.GameModeBase"), (uc("HeroController"), "uclass:/Script/Engine.PlayerController"),
            (bp("WBP_Editor"), "uclass:/Script/UMG.UserWidget")]]
        write(out / "graph.json", json.dumps(graph))
        write(project / "Config/DefaultEngine.ini",
              "[/Script/EngineSettings.GameMapsSettings]\nGameDefaultMap=/Game/Maps/L_Main.L_Main\n"
              "TransitionMap=/Game/Maps/L_Trans.L_Trans\nGlobalDefaultGameMode=/Game/G/BP_GameMode.BP_GameMode_C\n"
              '+GameModeMapPrefixes=(Name="L_World",GameMode="/Script/Game.WorldGameMode")\n'
              '+GameModeMapPrefixes=(Name="DM_",GameMode="Arena")\n'
              '+GameModeClassAliases=(Name="Arena",GameMode="/Script/Game.WorldGameMode")\n')
        settings_h = ('#pragma once\nUCLASS(Config=Game)\nclass GAME_API UGameSettings : public UDeveloperSettings\n{\n\tGENERATED_BODY()\npublic:\n'
                      '\t/** "/Game/G/BP_Unused" in a comment is not a path */\n'
                      '\tUPROPERTY(Config, meta = (MetaClass = "/Script/UMG.UserWidget"))\n'
                      '\tFSoftClassPath EditorWidget = FSoftClassPath(TEXT("/Game/G/WBP_Editor.WBP_Editor_C"));\n'
                      '\tUPROPERTY(Config)\n\tFString WorldMap = TEXT("/Game/Maps/L_Old");\n'
                      '\tstatic const UGameSettings& Get() { return *GetDefault<UGameSettings>(); }\n};\n')
        write(project / "Source/Game/GameSettings.h", settings_h)
        write(project / "Config/DefaultGame.ini", "[/Script/Game.GameSettings]\nWorldMap=/Game/Maps/L_World\n")   # wins over L_Old
        write(project / "Source/Game/HeroGameMode.cpp",
              'AHeroGameMode::AHeroGameMode()\n{\n\tstatic ConstructorHelpers::FClassFinder<APawn> PawnBP(TEXT("/Game/G/BP_Hero"));\n'
              "\tDefaultPawnClass = PawnBP.Class;\n}\n\nvoid AHeroGameMode::StartMatch()\n{\n"
              '\tconst FString Url = FString::Printf(TEXT("%s?listen"), *UGameSettings::Get().WorldMap);\n'
              "\tGetWorld()->ServerTravel(Url);\n}\n")
        write(project / "Source/Game/HeroController.cpp",
              "void AHeroController::OpenEditor()\n{\n\tUClass* W = UGameSettings::Get().EditorWidget.TryLoadClass<UUserWidget>();\n"
              '\t// UGameplayStatics::OpenLevel(this, TEXT("/Game/Maps/L_World"));  commented out: ignored\n'
              '\tUGameplayStatics::OpenLevel(this, FName(TEXT("/Game/Maps/L_Edit")));\n'
              "\tClientTravel(Address, TRAVEL_Absolute);\n}\n")
        write(project / "Source/Game/ThirdParty/Lib/lib.h", 'const char* P = "/Game/G/BP_Unused";\n')   # not scanned

        source = lens_flow.scan_source(project)
        self.assertEqual(source["members"]["WorldMap"]["path"], "/Game/Maps/L_World")
        self.assertNotIn("/Game/G/BP_Unused", {lit["package"] for lit in source["literals"]})
        doc = lens_flow.build(raw, out, project, source=source)
        edges = {(e["from"], e["to"]): e for e in doc["edges"]}
        line = lambda f, s: f"{f}:{[i for i, t in enumerate((project / f).read_text(encoding='utf-8').splitlines(), 1) if s in t][0]}"  # noqa: E731

        world, edit, main = "map:/Game/Maps/L_World", "map:/Game/Maps/L_Edit", "map:/Game/Maps/L_Main"
        self.assertEqual(edges[(world, uc("WorldGameMode"))]["labels"], ["게임 모드 (맵 이름 접두사 L_World)"])
        self.assertEqual(edges[("map:/Game/Maps/DM_Arena", uc("WorldGameMode"))]["kind"], "slot")         # through the alias
        self.assertEqual(edges[(edit, bp("BP_GameMode"))]["labels"], ["게임 모드 (프로젝트 기본값)"])
        self.assertNotIn((world, bp("BP_GameMode")), edges)
        self.assertNotIn("inferred", edges[(main, bp("BP_GameMode"))])                                   # World Settings: not inferred
        # the lobby GameMode's ServerTravel goes through a local variable to the settings member (ini value)
        travel = edges[(main, world)]
        self.assertEqual(travel["inferred"], "source")
        self.assertIn("ServerTravel", travel["labels"][0])
        self.assertEqual(travel["evidence"], [line("Source/Game/HeroGameMode.cpp", "ServerTravel")])
        self.assertEqual(edges[(uc("HeroGameMode"), world)]["inferred"], "source")
        self.assertIn(line("Config/DefaultGame.ini", "WorldMap"), edges[(uc("GameSettings"), world)]["evidence"])
        widget = edges[(uc("GameSettings"), bp("WBP_Editor"))]
        self.assertEqual((widget["labels"], widget["evidence"]), (["EditorWidget (소스 추정)"], [line("Source/Game/GameSettings.h", "WBP_Editor")]))
        self.assertEqual(edges[(uc("HeroController"), bp("WBP_Editor"))]["inferred"], "source")         # uses the member
        self.assertEqual(edges[(uc("HeroController"), edit)]["evidence"], [line("Source/Game/HeroController.cpp", "L_Edit")])
        self.assertNotIn((main, edit), edges)          # HeroController is not what L_Main's GameMode puts in play
        self.assertEqual(doc["defaults"]["transitionMap"], "/Game/Maps/L_Trans")


class LiveLensTests(TempDir):
    """lens_live.py: editor-session raw data merged into the cache, change history and retention."""

    @staticmethod
    def raw(path: Path, bps: list[str], partial: bool, assets: list[str] | None = None, skipped: bool = False):
        meta = {"schema": "archi.raw/0.1", "partial": partial, "assetsSkipped": skipped}
        if partial:
            meta["packages"] = bps
        write(path / "meta.json", json.dumps(meta))
        write(path / "blueprints.json", json.dumps({"blueprints": [{"package": p, "asset": f"{p}.X", "rev": str(path)} for p in bps]}))
        write(path / "reflection.json", json.dumps({"native": [{"path": "/Script/Game.A"}],
                                                    "blueprint": [{"path": f"{p}.X_C", "package": p} for p in bps]}))
        write(path / "assets.json", json.dumps({"assets": [{"package": p} for p in (assets if assets is not None else bps)]}))

    def test_full_then_partial_merge(self):
        import lens_live
        base = self.tmp / "live" / "base"
        s1 = self.tmp / "live" / "sessions" / "1"
        self.raw(s1 / "raw", ["/Game/A", "/Game/B", "/Game/C"], partial=False)
        write(s1 / "session.json", json.dumps({"id": "1"}))
        self.assertEqual(lens_live.cmd_merge(s1, base), 0)
        # session 2: B saved twice (save timing), C removed, exit collection refreshes the asset list only
        s2 = self.tmp / "live" / "sessions" / "2"
        self.raw(s2 / "saves" / "0001", ["/Game/B"], partial=True, skipped=True)
        self.raw(s2 / "saves" / "0002", ["/Game/B"], partial=True, skipped=True)
        self.raw(s2 / "raw", [], partial=True, assets=["/Game/A", "/Game/B"])
        write(s2 / "session.json", json.dumps({"id": "2", "removed": ["/Game/C"]}))
        self.assertEqual(lens_live.cmd_merge(s2, base), 0)
        bps = {b["package"]: b for b in json.loads((base / "blueprints.json").read_text(encoding="utf-8"))["blueprints"]}
        self.assertEqual(sorted(bps), ["/Game/A", "/Game/B"])
        self.assertTrue(bps["/Game/B"]["rev"].endswith("0002"))                 # the last save wins
        self.assertTrue(bps["/Game/A"]["rev"].endswith("raw"))                  # untouched from the full collection
        refl = json.loads((base / "reflection.json").read_text(encoding="utf-8"))
        self.assertEqual(sorted(c["package"] for c in refl["blueprint"]), ["/Game/A", "/Game/B"])
        self.assertFalse(json.loads((base / "meta.json").read_text(encoding="utf-8"))["partial"])
        # a partial collection without a cache is refused (live rebuild collects everything again)
        with self.assertRaises(SystemExit):
            lens_live.cmd_merge(s2, self.tmp / "empty-base")

    def make_live_run(self, runs: Path, name: str, classes: list[str]) -> Path:
        run = runs / name
        write(run / "run.json", json.dumps({"source": "live", "line": "architecture-report"}))
        write(run / "raw" / "meta.json", "{}")
        write(run / "out" / "graph.json", json.dumps({"symbols": [{"key": f"bp:/Game/{c}.{c}_C", "kind": "blueprint", "external": False} for c in classes]}))
        write(run / "out" / "flow.json", json.dumps({"edges": [{"from": f"bp:/Game/{a}.{a}_C", "to": f"bp:/Game/{b}.{b}_C", "kind": "spawns"}
                                                               for a, b in zip(classes, classes[1:])]}))
        return run

    def test_accumulate_changes_runtime_and_retention(self):
        import lens_live
        project = self.tmp / "Proj"
        runs = project / "__dwookit" / "data" / "runs"
        session = project / "__dwookit" / "live" / "sessions" / "2"
        write(session / "session.json", json.dumps({"id": "2", "ended": "normal", "collected": "partial"}))
        write(session / "events.jsonl", "\n".join(json.dumps(e) for e in [
            {"type": "asset_saved", "package": "/Game/B"}, {"type": "asset_opened", "package": "/Game/B"},
            {"type": "pie_end", "classes": {"/Game/A.A_C": 1, "/Game/B.B_C": 3}},
            {"type": "log", "level": "error", "category": "LogBlueprint", "message": "bad"}]))
        old = self.make_live_run(runs, "run-1", ["A", "B"])
        new = self.make_live_run(runs, "run-2", ["A", "B", "C"])
        self.assertEqual(lens_live.cmd_accumulate(project, new, session, "history"), 0)
        changes = json.loads((new / "out" / "changes.json").read_text(encoding="utf-8"))
        self.assertEqual(changes["classesAdded"], ["C"])
        self.assertEqual(changes["flowAdded"], ["B -spawns-> C"])
        self.assertEqual(changes["activity"]["saved"], ["/Game/B"])
        self.assertEqual(changes["activity"]["pieRuns"], 1)
        self.assertEqual(changes["activity"]["logErrors"], 1)
        runtime = json.loads((project / "__dwookit" / "live" / "runtime.json").read_text(encoding="utf-8"))
        self.assertEqual(runtime["classes"]["/Game/B.B_C"]["maxCount"], 3)
        self.assertTrue((project / "__dwookit" / "live" / "history.jsonl").exists())
        self.assertTrue(old.exists() and not (old / "raw").exists())           # history: results kept, raw dropped
        self.assertEqual(json.loads((session / "session.json").read_text(encoding="utf-8"))["ingested"], "run-2")
        newer = self.make_live_run(runs, "run-3", ["A"])
        lens_live.cmd_accumulate(project, newer, session, "latest")
        self.assertFalse(old.exists() or new.exists())                          # latest: only the newest run
        snap = self.make_live_run(runs, "run-4", ["A"])
        lens_live.cmd_accumulate(project, snap, session, "snapshot")
        self.assertTrue((newer / "raw").exists())                               # snapshot: everything kept


class ReportTests(GameFlowTests):
    """lens_report.py: the interactive single-file report built from an analysis run."""

    def test_report_embeds_the_run(self):
        import lens_flow, lens_report
        raw, out, project, bp = self.make_run()
        (out / "flow.json").write_text(json.dumps(lens_flow.build(raw, out, project)), encoding="utf-8")
        write(out / "findings.json", json.dumps({"verdict": "warn", "findings": [
            {"rule": "tick-usage", "severity": "warn", "message": "Tick </script> 사용", "items": [f"/Game/X{i}" for i in range(400)]}]}))
        write(out.parent / "run.json", json.dumps({"runId": "run-1", "source": "live"}))
        path = lens_report.write(out, project)
        html = path.read_text(encoding="utf-8")
        self.assertIn("<title>", html)
        self.assertNotIn("Tick </script>", html)                 # data cannot close the script tag
        start = html.index("const DATA = ") + len("const DATA = ")
        data = json.loads(html[start:html.index(";\nconst $ =")])
        self.assertEqual(data["source"], "live")
        self.assertEqual(data["problems"][0]["more"], 100)       # long lists are capped
        self.assertEqual(data["classes"][bp("BP_Hero")]["role"], "character")
        self.assertTrue(any(r["kind"] == "map" for r in data["flow"]["roots"]))
        self.assertEqual(data["rules"]["tick-usage"]["name"], "Tick 사용")     # every problem carries why and how to fix
        self.assertTrue(data["rules"]["tick-usage"]["fix"])
        self.assertIsNone(data["compare"])                       # no earlier run to compare with
        self.assertNotIn("__COMMON__", html)

    def test_report_compares_with_the_previous_run(self):
        import lens_report
        runs = self.tmp / "runs"
        def run(name, findings):
            out = runs / name / "out"
            write(out / "findings.json", json.dumps({"verdict": "warn", "findings": findings}))
            return out
        tick = lambda bp: {"rule": "tick-usage", "severity": "warn", "message": f"{bp}: Tick",
                           "items": [{"blueprint": bp, "graph": "EventGraph", "node": "AB"}]}
        unused = lambda n: {"rule": "unused-asset", "severity": "info", "message": f"미사용 {n}개", "items": ["/Game/A"]}
        run("run-1", [tick("B_A"), tick("B_B"), unused(3)])
        data = lens_report.build_data(run("run-2", [tick("B_A"), tick("B_C"), unused(5)]), None)
        cmp = data["compare"]
        self.assertEqual((cmp["previousRun"], cmp["new"], cmp["fixed"]), ("run-1", 1, 1))
        self.assertEqual([p["change"] for p in data["problems"]], ["same", "new", "same"])   # aggregate rules match by rule
        self.assertEqual(data["problems"][0]["items"], ["B_A · EventGraph"])                  # record targets become one line


class RunReportTests(TempDir):
    """lens_report_runs.py: interactive verify / logs / smoke reports."""

    @staticmethod
    def embedded(html: str) -> dict:
        start = html.index("const DATA = ") + len("const DATA = ")
        return json.loads(html[start:html.index(";\nconst $ =")])

    def run_dir(self, name: str) -> Path:
        project = self.tmp / "Proj"
        write(project / "__dwookit" / "state.json", json.dumps({"project": "MyGame"}))
        run = project / "__dwookit" / "data" / "runs" / name
        (run / "out").mkdir(parents=True)
        return run

    def test_each_kind_embeds_its_result(self):
        import lens_report_runs
        group = {"fingerprint": "ab", "severity": "Error", "category": "LogTemp", "sample": "bad </script>", "count": 2,
                 "where": ["Game.log:3"], "detail": [], "new": True}
        logs = {"verdict": "fail", "counts": {"Fatal": 0, "Error": 2, "Warning": 0}, "groups": [group], "crashes": [],
                "newGroups": 1, "newCrashes": 0, "files": ["Game.log"]}
        verify = {"verdict": "fail", "steps": [
            {"id": "V1", "name": "compile", "verdict": "fail", "summary": logs},
            {"id": "V3", "name": "tests", "verdict": "fail", "automation": {
                "summary": {"succeeded": 1, "succeededWithWarnings": 0, "failed": 1, "notRun": 0},
                "tests": [{"name": "Project.A.Ok", "state": "Success", "errors": [], "warnings": []},
                          {"name": "Project.A.Bad", "state": "Fail", "errors": ["expected 1"], "warnings": []}]}}]}
        smoke = {"verdict": "pass", "seconds": 15, "maxErrors": 0, "maxWarnings": 200, "maps": [
            {"map": "/Game/Maps/L_A", "verdict": "pass", "seconds": 15, "errors": 0, "warnings": 0, "ensures": 0,
             "fatal": False, "exitCode": None, "killed": True, "crashes": [], "groups": [], "reasons": [], "log": "a.log"}]}
        for kind, result in (("verify", verify), ("logs", logs), ("smoke", smoke)):
            run = self.run_dir(f"{kind}-1")
            path = lens_report_runs.write(run, kind, result)
            html = path.read_text(encoding="utf-8")
            self.assertNotIn("bad </script>", html)                 # data cannot close the script tag
            data = self.embedded(html)
            self.assertEqual((data["kind"], data["project"], data["runId"]), (kind, "MyGame", f"{kind}-1"))
            self.assertEqual(data["result"]["verdict"], result["verdict"])
            self.assertIn(f"<title>MyGame · {lens_report_runs.TITLES[kind]}</title>", html)
            self.assertIn("function dataTable(", html)               # shared filters and tables from lens_report
            self.assertNotIn("__COMMON__", html)

    def test_reads_the_json_and_works_outside_a_project(self):
        import lens_report_runs
        run = self.tmp / "loose" / "logs-2"
        write(run / "out" / "logs.json", json.dumps({"verdict": "pass", "counts": {"Fatal": 0, "Error": 0, "Warning": 0},
                                                      "groups": [], "crashes": [], "newGroups": 0, "newCrashes": 0, "files": []}))
        data = self.embedded(lens_report_runs.write(run, "logs").read_text(encoding="utf-8"))
        self.assertEqual(data["project"], "")


class SarifBaselineTests(TempDir):
    """LN-6: one SARIF result per item, fingerprinted by rule and item, so totals in a message never make old items new."""

    def run_dir(self, name: str, unused: list[str]) -> Path:
        run = self.tmp / "runs" / name
        write(run / "run.json", json.dumps({"line": "architecture-report", "final": "warn"}))
        write(run / "out" / "findings.json", json.dumps({"findings": [
            {"rule": "unused-asset", "severity": "info", "message": f"도달할 수 없는 에셋 {len(unused)}개",
             "itemMessage": "도달할 수 없는 에셋 (삭제 후보)", "items": unused},
            {"rule": "hard-ref-chain", "severity": "info", "message": "상위", "items": [{"asset": "/Game/L_Map", "loads": len(unused)}]},
            {"rule": "unknown-ratio", "severity": "warn", "message": "미확정 관계 비율 12%", "items": []}]}))
        return run

    def test_counts_in_the_message_do_not_make_old_items_new(self):
        import lens_export
        first = self.run_dir("run-1", ["/Game/A", "/Game/B"])
        lens_export.export(first, None, None)
        second = self.run_dir("run-2", ["/Game/A", "/Game/B", "/Game/C"])
        summary = lens_export.export(second, first / "out" / "results.sarif", None)
        results = json.loads((second / "out" / "results.sarif").read_text(encoding="utf-8"))["runs"][0]["results"]
        state = {r["message"]["text"]: r["baselineState"] for r in results}
        self.assertEqual(summary["new"], 1)
        self.assertEqual(state["도달할 수 없는 에셋 (삭제 후보): /Game/C"], "new")
        self.assertEqual(state["도달할 수 없는 에셋 (삭제 후보): /Game/A"], "unchanged")
        self.assertEqual(state["상위: /Game/L_Map"], "unchanged")                     # the load count changed, not the asset
        self.assertEqual(state["미확정 관계 비율 12%"], "unchanged")
        self.assertTrue(all({"dwookit/v1", "dwookit/v2"} <= set(r["partialFingerprints"]) for r in results))

    def test_baseline_written_before_v2_still_compares(self):
        import lens_export
        old = {"runs": [{"results": [   # what lens_export wrote before: v1 hashed the aggregate message
            {"ruleId": "unused-asset", "partialFingerprints": {"dwookit/v1": lens_export.fingerprint("unused-asset", "도달할 수 없는 에셋 2개", "/Game/A", "")},
             "locations": [{"logicalLocations": [{"fullyQualifiedName": "/Game/A"}]}]},
            {"ruleId": "unknown-ratio", "partialFingerprints": {"dwookit/v1": lens_export.fingerprint("unknown-ratio", "미확정 관계 비율 12%", "", "")}}]}]}
        base = write(self.tmp / "old.sarif", json.dumps(old))
        run = self.run_dir("run-2", ["/Game/A", "/Game/C"])
        lens_export.export(run, base, None)
        results = json.loads((run / "out" / "results.sarif").read_text(encoding="utf-8"))["runs"][0]["results"]
        state = {r["message"]["text"]: r["baselineState"] for r in results}
        self.assertEqual(state["도달할 수 없는 에셋 (삭제 후보): /Game/A"], "unchanged")
        self.assertEqual(state["도달할 수 없는 에셋 (삭제 후보): /Game/C"], "new")
        self.assertEqual(state["미확정 관계 비율 12%"], "unchanged")
        self.assertEqual(state["상위: /Game/L_Map"], "new")                          # record items change once


class CatalogAndConfigTests(unittest.TestCase):
    def test_catalog_is_consistent(self):
        catalog = json.loads((TOOLS / "catalog.json").read_text(encoding="utf-8"))
        ids = [t["id"] for t in catalog["tools"]]
        self.assertEqual(len(ids), len(set(ids)), "duplicate tool ids")
        for t in catalog["tools"]:
            self.assertIn(t["kind"], ("build", "wrap", "ai"))
            self.assertIn(t["status"], ("ready", "planned"))
            self.assertRegex(t["station"], r"^(ST-[1-5]|BUILD|OPS|UI)$")
            self.assertIn(t["tool"], ("lens", "canvas", "convert", "assist", "bridge", "builder", "forge"))
        tools = {t["tool"] for t in catalog["tools"]}
        self.assertEqual(tools, {"lens", "canvas", "convert", "assist", "bridge", "builder", "forge"}, "every dwookit tool group has catalog entries")
        commands = " ".join(t["command"] for t in catalog["tools"])
        for command in ("canvas-install", "canvas-remove", "canvas-import", "canvas-validate", "sm-install", "sm-remove"):
            self.assertIn(command, commands)

    def test_default_config_is_valid_json_with_all_sections(self):
        cfg = json.loads((ROOT / "config" / "default.json").read_text(encoding="utf-8"))
        for section in ("scope", "naming", "complexity", "unused", "verify", "logs", "smoke", "perf", "sizes", "trace", "stateMonitor"):
            self.assertIn(section, cfg)


# =============================================================================== DwoBridge (MCP server)

def bm_catalog():
    return json.loads((TOOLS / "catalog.json").read_text(encoding="utf-8"))["tools"]


class BridgeTests(TempDir):
    """tools/bridge_mcp.py: the MCP messages, the tools a project gets, the call log, registration."""

    def project(self, tools=("bridge",)):
        root = self.tmp / "프로젝트 A"
        write(root / "__dwookit" / "state.json", json.dumps(
            {"project": "ProjA", "engineVersion": "5.7.4", "tools": {t: {"version": "3.0.0"} for t in tools}}))
        import bridge_mcp
        return bridge_mcp, bridge_mcp.Project(root)

    def call(self, server, mid, method, params=None):
        msg = {"jsonrpc": "2.0", "id": mid, "method": method}
        if params is not None:
            msg["params"] = params
        return server.handle(msg)

    def test_initialize_list_and_call(self):
        bm, p = self.project()
        server = bm.Server(p)
        init = self.call(server, 1, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {}})["result"]
        self.assertEqual(init["protocolVersion"], "2025-06-18")
        self.assertEqual(init["serverInfo"]["name"], "dwookit")
        self.assertIn("tools", init["capabilities"])
        newer = self.call(server, 2, "initialize", {"protocolVersion": "2099-01-01"})["result"]
        self.assertEqual(newer["protocolVersion"], bm.PROTOCOLS[0])          # one it speaks
        self.assertIsNone(server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}))
        self.assertEqual(self.call(server, 3, "ping")["result"], {})
        names = [t["name"] for t in self.call(server, 4, "tools/list")["result"]["tools"]]
        self.assertEqual(names, ["dwookit_status"])                           # no DwoLens: no Blueprint queries
        res = self.call(server, 5, "tools/call", {"name": "dwookit_status", "arguments": {}})["result"]
        self.assertFalse(res["isError"])
        self.assertIn("ProjA (UE 5.7.4)", res["content"][0]["text"])
        self.assertIn("DwoLens is not installed", res["content"][0]["text"])
        self.assertTrue(self.call(server, 6, "tools/call", {"name": "bp_find", "arguments": {"text": "x"}})["result"]["isError"])
        self.assertEqual(self.call(server, 7, "resources/list")["error"]["code"], -32601)
        self.assertEqual(server.handle({"id": 8})["error"]["code"], -32600)
        log = [json.loads(l) for l in (p.forge / "data" / "bridge" / "calls.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([c["tool"] for c in log], ["dwookit_status", "bp_find"])
        self.assertEqual([c["error"] for c in log], [False, True])

    def test_blueprint_tools_come_with_lens(self):
        bm, p = self.project(("bridge", "lens"))
        server = bm.Server(p)
        names = [t["name"] for t in self.call(server, 1, "tools/list")["result"]["tools"]]
        self.assertEqual(names, ["dwookit_status", "bp_find", "bp_context", "bp_refs"])
        for t in self.call(server, 1, "tools/list")["result"]["tools"]:
            self.assertEqual(t["inputSchema"]["type"], "object")
            self.assertLess(len(t["description"]), 300)                       # sent to the agent on every turn
        missing = self.call(server, 2, "tools/call", {"name": "bp_context", "arguments": {}})["result"]
        self.assertTrue(missing["isError"])
        self.assertIn("'name' is required", missing["content"][0]["text"])
        no_export = self.call(server, 3, "tools/call", {"name": "bp_refs", "arguments": {"symbol": "Health"}})["result"]
        self.assertTrue(no_export["isError"])
        self.assertIn("bp export", no_export["content"][0]["text"])

    def test_blueprint_query_runs_lens_ctx(self):
        bm, p = self.project(("bridge", "lens"))
        bp = p.forge / "blueprints"
        write(bp / "facts.json", json.dumps({"blueprints": []}))
        calls = []

        class Done:
            returncode, stdout, stderr = 0, "BP_Player: 3 parts".encode("utf-8"), b""

        def fake_run(cmd, **kw):
            calls.append(cmd)
            return Done()
        real = bm.subprocess.run
        bm.subprocess.run = fake_run
        try:
            res = bm.call_tool(p, "bp_context", {"name": "BP_Player"})
        finally:
            bm.subprocess.run = real
        self.assertFalse(res["isError"])
        self.assertEqual(res["content"][0]["text"], "BP_Player: 3 parts")
        self.assertTrue(calls[0][1].endswith("lens_ctx.py"))
        self.assertEqual(calls[0][-2:], ["bp", "BP_Player"])

    def test_answers_are_capped(self):
        import bridge_mcp
        text = bridge_mcp.cap("x" * (bridge_mcp.MAX_TEXT + 500))
        self.assertLess(len(text), bridge_mcp.MAX_TEXT + 100)
        self.assertIn("500 more characters cut", text)

    def test_serve_over_stdio(self):
        _, p = self.project()
        proc = subprocess.Popen([sys.executable, str(TOOLS / "bridge_mcp.py"), "serve", "--project", str(p.root)],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            def ask(msg):                          # one answer per line, while the pipe stays open (as agents use it)
                proc.stdin.write((json.dumps(msg, ensure_ascii=False) + "\n").encode("utf-8"))
                proc.stdin.flush()
                return json.loads(proc.stdout.readline().decode("utf-8"))
            self.assertEqual(ask({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})["id"], 1)
            proc.stdin.write(b'{"jsonrpc":"2.0","method":"notifications/initialized"}\nnot json\n')
            proc.stdin.flush()
            self.assertEqual(json.loads(proc.stdout.readline())["error"]["code"], -32700)
            res = ask({"jsonrpc": "2.0", "id": "한", "method": "tools/call", "params": {"name": "dwookit_status"}})
            self.assertEqual(res["id"], "한")
            self.assertIn("프로젝트 A", res["result"]["content"][0]["text"])
        finally:
            proc.stdin.close()
            self.assertEqual(proc.wait(30), 0)
            proc.stdout.close()
            proc.stderr.close()

    def test_serve_refuses_a_project_without_the_tool(self):
        _, p = self.project(("lens",))
        r = subprocess.run([sys.executable, str(TOOLS / "bridge_mcp.py"), "serve", "--project", str(p.root)],
                           input=b"", capture_output=True, timeout=30)
        self.assertEqual(r.returncode, 1)
        self.assertEqual(r.stdout, b"")                                       # stdout belongs to the agent
        self.assertIn(b"tool install bridge", r.stderr)

    def test_register_and_unregister_claude(self):
        bm, p = self.project()
        seen = []

        class Ok:
            returncode, stdout, stderr = 0, b"", b""

        real_which, real_run = bm.shutil.which, bm.subprocess.run
        bm.shutil.which = lambda name: None
        try:
            notes, ok = bm.register_claude(p)                                 # no claude command: the line to run
            self.assertFalse(ok)
            self.assertIn("claude mcp add --scope local dwookit -- cmd /c", notes[0])
            bm.shutil.which = lambda name: "claude.exe"
            bm.subprocess.run = lambda cmd, **kw: (seen.append((cmd, kw.get("cwd"))), Ok())[1]
            notes, ok = bm.register_claude(p)
            self.assertTrue(ok)
            add = [c for c, _ in seen if c[2] == "add"][0]
            self.assertEqual(add[:6], ["claude.exe", "mcp", "add", "--scope", "local", "dwookit"])
            self.assertEqual(add[7:], ["cmd", "/c", str(p.root / "__dwookit.bat"), "bridge", "serve"])
            self.assertTrue(all(cwd == p.root for _, cwd in seen))            # local scope is keyed by the folder
            self.assertEqual(bm.status(p)["registered"]["claude"], True)
            seen.clear()
            bm.unregister(p, list(bm.AGENT_NAMES))
            self.assertEqual(seen[0][0][:6], ["claude.exe", "mcp", "remove", "--scope", "local", "dwookit"])
            self.assertEqual(bm.status(p)["registered"]["claude"], False)
        finally:
            bm.shutil.which, bm.subprocess.run = real_which, real_run

    def test_snippets_for_other_agents(self):
        bm, p = self.project()
        snip = bm.snippets(p)
        self.assertEqual(sorted(snip), ["claude", "codex", "copilot", "gemini"])
        launcher = json.dumps(str(p.root / "__dwookit.bat"))
        for agent in ("copilot", "gemini"):
            self.assertIn(launcher, snip[agent])
        self.assertIn("[mcp_servers.dwookit]", snip["codex"])

    def test_wired_into_dwookit(self):
        ps = (TOOLS / "dwookit_bridge.ps1").read_text(encoding="utf-8")
        self.assertIn("Register-Tool 'bridge'", ps)
        main = (TOOLS / "dwookit.ps1").read_text(encoding="utf-8")
        self.assertIn("dwookit_bridge.ps1", main)
        self.assertIn("'bridge'  { Invoke-Bridge }", main)
        # serve runs before anything that could print (migration, launcher sync)
        self.assertLess(main.index("{ Invoke-Bridge }\n"), main.index("{ Invoke-Migration }"))
        bat = (TOOLS / "project-launcher.bat").read_text(encoding="utf-8")
        self.assertIn('if /i "%CMD%"=="bridge" if /i "%~2"=="serve"', bat)
        self.assertLess(bat.index("bridge_mcp.py"), bat.index("powershell -NoProfile -ExecutionPolicy Bypass -File"))
        catalog = json.loads((TOOLS / "catalog.json").read_text(encoding="utf-8"))
        ids = {t["id"]: t["status"] for t in catalog["tools"] if t["tool"] == "bridge"}
        for ready in ("bridge-install", "bridge-server", "bridge-register", "bridge-offline-read", "bridge-agent-skill"):
            self.assertEqual(ids.get(ready), "ready", ready)
        self.assertEqual(ids.get("bridge-editor-read"), "ready")
        self.assertEqual(ids.get("bridge-editor-edit"), "ready")
        self.assertEqual(ids.get("bridge-python"), "planned")
        self.assertTrue(any(c["tool"] == "bridge" for c in catalog["commands"]))
        self.assertIn("'Plugins/__DwoBridge/'", main)                       # hidden from git
        # the editor plugin: editor only, loopback only, token and Origin checked, the tools the server lists
        plugin = ROOT / "plugin" / "DwoBridge"
        self.assertEqual(json.loads((plugin / "DwoBridge.uplugin").read_text(encoding="utf-8"))["Modules"][0]["Type"], "EditorNoCommandlet")
        module = (plugin / "Source" / "DwoBridge" / "Private" / "DwoBridgeModule.cpp").read_text(encoding="utf-8")
        for needle in ('TEXT("Origin")', 'TEXT("X-Dwookit-Token")', "IsLoopback(Address)", "bFailOnBindFailure", "FApp::IsUnattended()"):
            self.assertIn(needle, module)
        cpp = (plugin / "Source" / "DwoBridge" / "Private" / "DwoBridgeTools.cpp").read_text(encoding="utf-8")
        import bridge_mcp
        for t in bridge_mcp.EDITOR_TOOLS:
            self.assertIn(f'TEXT("{t["name"]}")', cpp)

    def editor(self, handler_reply, tools=("bridge",)):
        """A fake DwoBridge editor plugin: an HTTP server on 127.0.0.1 and the endpoint.json the plugin writes."""
        import http.server
        import threading
        bm, p = self.project(tools)
        write(p.root / "Plugins" / "__DwoBridge" / "DwoBridge.uplugin", "{}")
        seen = []

        class H(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])).decode("utf-8"))
                seen.append((self.path, self.headers.get("X-Dwookit-Token"), body))
                code, reply = handler_reply(body)
                data = json.dumps(reply).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *a):
                pass

        srv = http.server.HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        write(p.forge / "data" / "bridge" / "endpoint.json", json.dumps({
            "port": srv.server_address[1], "token": "t0k", "path": "/dwookit/bridge/v1/call", "pid": os.getpid()}))
        bm.LOG_SINCE.clear()
        return bm, p, seen

    def test_editor_tools_need_the_plugin(self):
        bm, p = self.project()
        names = [t["name"] for t in bm.offered(p)]
        self.assertNotIn("editor_state", names)
        write(p.root / "Plugins" / "__DwoBridge" / "DwoBridge.uplugin", "{}")
        names = [t["name"] for t in bm.offered(p)]
        self.assertEqual(names[-6:], ["editor_state", "asset_find", "asset_info", "level_actors", "object_get", "log_tail"])
        res = bm.call_tool(p, "editor_state", {})                        # no editor: says so, and how to fix it
        self.assertTrue(res["isError"])
        self.assertIn("not running", res["content"][0]["text"])
        write(p.forge / "data" / "bridge" / "endpoint.json", json.dumps({"port": 1, "token": "x", "pid": 999999999}))
        self.assertIn("not running", bm.call_tool(p, "editor_state", {})["content"][0]["text"])   # a stale file
        write(p.forge / "data" / "bridge" / "endpoint.json", json.dumps({"refused": "bound to 'any'", "pid": os.getpid()}))
        self.assertIn("bound to 'any'", bm.call_tool(p, "level_actors", {})["content"][0]["text"])
        self.assertIn("Unreal Editor tools: off", bm.call_tool(p, "dwookit_status", {})["content"][0]["text"])

    def test_editor_call_round_trip(self):
        bm, p, seen = self.editor(lambda body: (200, {"ok": True, "result": {"map": "/Game/Lvl", "tool": body["tool"]}}))
        res = bm.call_tool(p, "editor_state", {})
        self.assertFalse(res["isError"])
        self.assertEqual(json.loads(res["content"][0]["text"]), {"map": "/Game/Lvl", "tool": "editor_state"})
        self.assertEqual(seen[0][:2], ("/dwookit/bridge/v1/call", "t0k"))
        self.assertEqual(seen[0][2], {"tool": "editor_state", "args": {}})
        self.assertIn("Unreal Editor: running", bm.call_tool(p, "dwookit_status", {})["content"][0]["text"])

    def test_editor_errors_reach_the_agent(self):
        replies = iter([(200, {"ok": False, "error": "No asset at /Game/X"}), (401, {"ok": False, "error": "missing or wrong token"})])
        bm, p, _ = self.editor(lambda body: next(replies))
        res = bm.call_tool(p, "asset_info", {"path": "/Game/X"})
        self.assertTrue(res["isError"])
        self.assertEqual(res["content"][0]["text"], "No asset at /Game/X")
        res = bm.call_tool(p, "asset_info", {"path": "/Game/X"})
        self.assertIn("refused the call (401)", res["content"][0]["text"])

    EDIT = ["object_set", "actor_spawn", "actor_delete", "bp_compile", "pie_start", "pie_stop", "undo", "save"]

    def test_edit_tools_only_when_the_user_allows_them(self):
        bm, p, seen = self.editor(lambda body: (200, {"ok": True, "result": {
            "object": "PointLight", "set": {"Intensity": "2.0"}, "changed": ["/Game/Lvl"], "undo": "DwoBridge: object_set PointLight"}}))
        names = [t["name"] for t in bm.offered(p)]
        self.assertFalse(set(self.EDIT) & set(names))                   # off by default: not listed
        res = bm.call_tool(p, "object_set", {"object": "PointLight", "values": {"Intensity": 2}})
        self.assertTrue(res["isError"])                                  # and refused by name, without asking the editor
        self.assertIn("Editing is off", res["content"][0]["text"])
        self.assertEqual(seen, [])
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(bm.main(["allow", "edit", "on", "--project", str(p.root)]), 0)
        self.assertIn("editing allowed", out.getvalue())
        self.assertEqual(json.loads((p.forge / "bridge.json").read_text(encoding="utf-8"))["allow"], {"edit": True})
        self.assertEqual([t["name"] for t in bm.offered(p)][-8:], self.EDIT)
        res = bm.call_tool(p, "object_set", {"object": "PointLight", "values": {"Intensity": 2}})
        self.assertFalse(res["isError"])
        self.assertEqual(seen[-1][2]["tool"], "object_set")
        call = json.loads((p.forge / "data" / "bridge" / "calls.jsonl").read_text(encoding="utf-8").splitlines()[-1])
        self.assertEqual(call["changed"], ["/Game/Lvl"])                 # the window shows what an edit changed
        self.assertTrue(bm.status(p)["allow"]["edit"])
        with contextlib.redirect_stdout(io.StringIO()):
            bm.main(["allow", "edit", "off", "--project", str(p.root)])
        self.assertFalse(set(self.EDIT) & {t["name"] for t in bm.offered(p)})

    def test_the_agent_hears_when_the_tools_change(self):
        bm, p, _ = self.editor(lambda body: (200, {"ok": True, "result": {}}))

        def lines():
            yield json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}}).encode()
            yield json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}).encode()
            p.set_allowed("edit", True)                                  # the user ticks "allow editing" meanwhile
            yield json.dumps({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "dwookit_status", "arguments": {}}}).encode()
            yield json.dumps({"jsonrpc": "2.0", "id": 4, "method": "tools/list"}).encode()
            yield json.dumps({"jsonrpc": "2.0", "id": 5, "method": "ping"}).encode()

        out = io.BytesIO()
        bm.serve(p, stdin=lines(), stdout=out)
        msgs = [json.loads(l) for l in out.getvalue().decode("utf-8").splitlines()]
        self.assertTrue(msgs[0]["result"]["capabilities"]["tools"]["listChanged"])
        self.assertEqual([m.get("id", m.get("method")) for m in msgs], [1, 2, "notifications/tools/list_changed", 3, 4, 5])
        self.assertIn("save", [t["name"] for t in msgs[4]["result"]["tools"]])

    def test_bridge_turns_off_and_on_without_removing_it(self):
        bm, p, seen = self.editor(lambda body: (200, {"ok": True, "result": {}}))
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(bm.main(["off", "--project", str(p.root)]), 0)
        self.assertIn("bridge: off", out.getvalue())
        self.assertFalse(json.loads((p.forge / "bridge.json").read_text(encoding="utf-8"))["enabled"])
        self.assertEqual(bm.offered(p), [])                              # no tools: nothing in the agent's context
        res = bm.call_tool(p, "editor_state", {})
        self.assertTrue(res["isError"])
        self.assertIn("DwoBridge is off", res["content"][0]["text"])
        self.assertEqual(seen, [])                                       # the editor is not asked
        self.assertFalse(bm.status(p)["enabled"])
        self.assertIn("off", bm.status(p)["editor"])

        def lines():
            yield json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}}).encode()
            yield json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}).encode()
            p.set_enabled(True)                                          # the user turns it on meanwhile
            yield json.dumps({"jsonrpc": "2.0", "id": 3, "method": "ping"}).encode()
            yield json.dumps({"jsonrpc": "2.0", "id": 4, "method": "tools/list"}).encode()

        out = io.BytesIO()
        bm.serve(p, stdin=lines(), stdout=out)
        msgs = [json.loads(l) for l in out.getvalue().decode("utf-8").splitlines()]
        self.assertEqual(msgs[1]["result"]["tools"], [])
        self.assertEqual(msgs[2].get("method"), "notifications/tools/list_changed")
        self.assertIn("editor_state", [t["name"] for t in msgs[4]["result"]["tools"]])
        self.assertTrue(bm.Project(p.root).enabled())

    def test_plugin_follows_on_and_off_and_dwookit_runs(self):
        src = ROOT / "plugin" / "DwoBridge" / "Source" / "DwoBridge" / "Private"
        module = (src / "DwoBridgeModule.cpp").read_text(encoding="utf-8")
        for needle in ('TEXT("enabled")', "CheckSettings", "StopListening", "Token.IsEmpty() ||"):
            self.assertIn(needle, module)
        tools = (src / "DwoBridgeTools.cpp").read_text(encoding="utf-8")
        self.assertIn("__dwookit/data/assist/running.json", tools)
        job = (ROOT / "plugin" / "DwoAssist" / "Source" / "DwoAssist" / "Private" / "DwoAssistJob.cpp").read_text(encoding="utf-8")
        self.assertIn("__dwookit/data/assist/running.json", job)       # DwoAssist writes it, DwoBridge only reads it

    def test_commands_call_the_same_tools(self):
        """Dwo state / Dwo set ...: tools/bridge_cli.py turns words into the MCP tools' arguments and calls them
        like an agent: same on/off and edit rules, logged with via."""
        import bridge_cli
        self.assertEqual(bridge_cli.parse(["actors", "Light", "class=PointLight", "limit=5"]),
                         ("level_actors", {"name": "Light", "class": "PointLight", "limit": 5}))
        self.assertEqual(bridge_cli.parse(["set", "Lamp", "component=LightComponent0", "Intensity=5", "location=0 0 100"]),
                         ("object_set", {"object": "Lamp", "component": "LightComponent0",
                                         "values": {"Intensity": "5", "location": "0 0 100"}}))
        self.assertEqual(bridge_cli.parse(["get", "Lamp", "Intensity", "LightColor"]),
                         ("object_get", {"object": "Lamp", "properties": ["Intensity", "LightColor"]}))
        self.assertEqual(bridge_cli.parse(["delete", "A", "B"]), ("actor_delete", {"actors": ["A", "B"]}))
        self.assertEqual(bridge_cli.parse(["pie", "STOP"]), ("pie_stop", {}))
        self.assertEqual(bridge_cli.parse(["assets", "/Game/A=B"]), ("asset_find", {"path": "/Game/A=B"}))
        self.assertEqual(bridge_cli.parse(["bp_find", "text=Foo"]), ("bp_find", {"text": "Foo"}))
        for bad in (["nope"], ["pie"], ["undo", "x"], ["actors", "a", "b"], ["tail", "limit=x"], []):
            with self.assertRaises(ValueError):
                bridge_cli.parse(bad)
        # every word the project launcher sends to Python is one bridge_cli knows, and the other way round
        bat = (TOOLS / "project-launcher.bat").read_text(encoding="ascii")
        listed = re.search(r"for %%V in \(([^)]*)\) do if /i \"%CMD%\"==\"%%V\" goto :editor_command", bat).group(1).split()
        self.assertEqual(sorted(listed), bridge_cli.verbs())
        self.assertIn('python "%HOME_DIR%\\tools\\bridge_cli.py" --project "%PROJ%" %*', bat)
        commands = {c["command"] for c in json.loads((TOOLS / "catalog.json").read_text(encoding="utf-8"))["commands"]}
        self.assertFalse(set(bridge_cli.verbs()) & (commands - {"state", "set"}))   # no dwookit command is shadowed

        bm, p, seen = self.editor(lambda body: (200, {"ok": True, "result": {"done": body["tool"]}}))
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(bridge_cli.main(["--project", str(p.root), "set", "Lamp", "Intensity=5"]), 1)
        self.assertIn("editing", err.getvalue().lower())                     # not allowed: refused, nothing sent
        self.assertEqual(seen, [])
        p.set_allowed("edit", True)
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(bridge_cli.main(["--project", str(p.root), "set", "Lamp", "Intensity=5"]), 0)
        self.assertEqual(seen[-1][2], {"tool": "object_set", "args": {"object": "Lamp", "values": {"Intensity": "5"}}})
        p.set_enabled(False)
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(bridge_cli.main(["--project", str(p.root), "state"]), 1)
        self.assertEqual(len(seen), 1)                                       # off: the editor is not asked
        log = [json.loads(l) for l in (p.forge / "data" / "bridge" / "calls.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([c.get("via") for c in log], ["command"] * 3)
        self.assertTrue(log[1].get("changed") is None or isinstance(log[1]["changed"], list))
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(bridge_cli.main(["--project", str(self.tmp / "none"), "state"]), 1)   # not installed

    def test_dwo_and_the_console_command(self):
        Dwo = (ROOT / "Dwo.cmd").read_bytes()
        self.assertIn(b"\r\n", Dwo)
        text = Dwo.decode("ascii")
        for needle in ('*.uproject', 'DWOOKIT_PROJECT', 'call "%PROJ%\\__dwookit.bat" %*', 'goto :none'):
            self.assertIn(needle, text)
        self.assertNotIn("(\r\n  echo", text)                               # no ( ) blocks around a folder name
        bat = (ROOT / "dwookit.bat").read_text(encoding="ascii")
        self.assertIn('if /i "%C1%"=="path" goto :pathcmd', bat)
        ps = (TOOLS / "dwookit.ps1").read_text(encoding="utf-8-sig")
        self.assertIn("function Invoke-Path", ps)
        self.assertIn("RegistryValueKind]::ExpandString", ps)               # %USERPROFILE%\... entries keep expanding
        src = ROOT / "plugin" / "DwoBridge" / "Source" / "DwoBridge" / "Private"
        console = (src / "DwoBridgeConsole.cpp").read_text(encoding="utf-8")
        for needle in ('TEXT("Dwo")', "DWO_VIA=editor-console", "__dwookit.bat", "FMonitoredProcess", 'TEXT("&|<>^%")'):
            self.assertIn(needle, console)
        module = (src / "DwoBridgeModule.cpp").read_text(encoding="utf-8")
        self.assertIn("DwoBridgeConsole::Register()", module)
        self.assertIn("DwoBridgeConsole::Unregister()", module)
        ids = {c["id"]: c for c in bm_catalog()}
        self.assertEqual(ids["bridge-commands"]["status"], "ready")
        self.assertIn("명령줄 전용", ids["cli-dwo"]["surface"])
        gui = (ROOT / "gui" / "src" / "views_bridge.h").read_text(encoding="utf-8")
        for needle in ('"path on"', '"path off"', "명령으로 쓰기", "editor-console"):
            self.assertIn(needle, gui)

    def test_command_reference_names_every_command(self):
        """docs/COMMANDS.md (도움말 > 명령 참조) lists every command of the catalog; the 도움말 menu opens it and the Dwo guide."""
        ref = (ROOT / "docs" / "COMMANDS.md").read_text(encoding="utf-8")
        cmds = json.loads((TOOLS / "catalog.json").read_text(encoding="utf-8"))["commands"]
        missing = [c["command"] for c in cmds if f"`{c['command']}" not in ref]
        self.assertEqual(missing, [])
        guide = (ROOT / "docs" / "DWO-COMMANDS.md").read_text(encoding="utf-8")
        for needle in ("dookit.bat path on", "Dwo set", "LogDwo", "calls.jsonl", "소문자 `dwo`"):
            self.assertIn(needle.replace("dookit", "dwookit"), guide)
        self.assertTrue((ROOT / "docs" / "images" / "dwo-editor-console.jpg").exists())
        menu = (ROOT / "gui" / "src" / "main.cpp").read_text(encoding="utf-8")
        self.assertIn('"docs" / "COMMANDS.md"', menu)
        self.assertIn('"docs" / "DWO-COMMANDS.md"', menu)
        console = (ROOT / "plugin" / "DwoBridge" / "Source" / "DwoBridge" / "Private" / "DwoBridgeConsole.cpp").read_text(encoding="utf-8")
        for closed in ("compile", "canvas-import", "uninstall", "sm-install"):   # need this editor closed: refused in its console
            self.assertIn(f'TEXT("{closed}")', console)
        self.assertIn("needs this editor closed", console)

    def test_convert_run_from_the_editor_and_its_checks(self):
        ps = (TOOLS / "dwookit.ps1").read_text(encoding="utf-8-sig")
        # several Blueprints from the Content Browser: one that is not converted does not stop the others
        self.assertIn("$independent = $runs.Count -gt 1", ps)
        self.assertIn("if (-not $independent) { break }", ps)
        self.assertIn("editor-task.runs.md", ps)
        self.assertIn("$($done)개", ps)                        # $done개 would be one (Korean) variable name
        self.assertNotRegex(ps, r"\$[A-Za-z_]+[가-힣]")
        # a parent not exported from its module is refused before anything changes; Build.cs goes back on failure
        self.assertIn("& $stopForLink          # before anything closes or changes", ps)
        self.assertIn("is as it was before this run", ps)
        self.assertIn("parent = $(Get-ConvertLinkProblem $Target '')", ps)
        menu = (ROOT / "plugin" / "DwoConvert" / "Source" / "DwoConvert" / "Private" / "DwoConvertEditorMenu.cpp").read_text(encoding="utf-8-sig")
        for needle in ('TryGetStringField(TEXT("summary"), Summary)', "하나가 전환되지 않아도 나머지는 계속하고", 'GetMetaData(TEXT("ModuleRelativePath"))',
                       "Edit->PublicPrivate.FindRef(Edit->Module) : bUnderSplit", "if (bUnderSplit)"):
            self.assertIn(needle, menu)
        gui = (ROOT / "gui" / "src" / "views_convert.h").read_text(encoding="utf-8")
        self.assertIn("parts.empty() ? (bool)l.publicPrivate[mod] : underSplit", gui)
        self.assertIn("if (underSplit) parts.erase(parts.begin())", gui)   # never erase from an empty list (it crashed)
        self.assertIn('l.parentExported = parent.value("exported", true)', gui)
        # the network check runs the same way each time: real-time pacing, no random update delay, a fixed seed
        behaviour = (ROOT / "plugin" / "DwoConvert" / "Source" / "DwoConvert" / "Private" / "DwoConvertBehaviour.cpp").read_text(encoding="utf-8-sig")
        for needle in ("net.DisableRandomNetUpdateDelay", "FMath::RandInit(RandomSeed)", "OnWorldTickStart", "PaceFrame()"):
            self.assertIn(needle, behaviour)

    def test_commands_started_without_stdin_stay_quiet(self):
        # FirstFPS (UE 5.6, editor started by play): cmd had no standard input, and after set /p <home.txt it read the
        # rest of __dwookit.bat as typed input, echoing every line into the editor's log
        launcher = (TOOLS / "project-launcher.bat").read_text(encoding="utf-8")
        self.assertNotIn("set /p", launcher.replace("rem for /f, not set /p", ""))
        self.assertIn('for /f "usebackq delims=" %%H in ("%PROJ%\\__dwookit\\home.txt")', launcher)
        console = (ROOT / "plugin" / "DwoBridge" / "Source" / "DwoBridge" / "Private" / "DwoBridgeConsole.cpp").read_text(encoding="utf-8")
        self.assertIn('%s <nul', console)
        behaviour = (ROOT / "plugin" / "DwoConvert" / "Source" / "DwoConvert" / "Private" / "DwoConvertBehaviour.cpp").read_text(encoding="utf-8-sig")
        self.assertIn("SetBreakpointInternal(Breakpoint, false)", behaviour)   # a breakpoint must not stop the net check
        self.assertIn("FApp::SetUseFixedTimeStep(true)", behaviour)            # PIE steps like the commandlet run
        ps = (TOOLS / "dwookit.ps1").read_text(encoding="utf-8-sig")
        self.assertIn("function Invoke-TimedEditorRun", ps)
        # a git repository at the user folder is not the project's: no exclude block (dwookit.ps1), no builder hooks (ci.ps1)
        ci = (TOOLS / "ci.ps1").read_text(encoding="utf-8-sig")
        self.assertIn("git hooks: skipped - the git repository at", ci)
        self.assertIn("Ignored = $true", ps)
        # DwoCanvas builds on 5.6 too: GetWidgetStyle/SetWidgetStyle came in 5.7
        canvas = (ROOT / "plugin" / "DwoCanvas" / "Source" / "DwoCanvasEditor" / "Private" / "DwoCanvasImporter.cpp").read_text(encoding="utf-8-sig")
        self.assertIn("UE_VERSION_OLDER_THAN(5, 7, 0)", canvas)
        # canvas-install/-remove go through the tool record like tool install|remove canvas: the DwoCanvas agent skill
        # follows at once (FirstFPS: canvas-remove left .claude/skills/dwookit-canvas until the next update)
        self.assertIn("'canvas-remove'   { Invoke-ToolAction 'remove' 'canvas' }", ps)
        self.assertIn("'canvas-install'  { Invoke-ToolAction 'install' 'canvas' }", ps)

    def test_builder_installs_jenkins_by_itself(self):
        ci = (TOOLS / "ci.ps1").read_text(encoding="utf-8-sig")
        self.assertIn("dwo-forge-ci-bundle-*.zip", ci)                       # a bundle made before the rename is found
        self.assertIn("$bundle = Find-Bundle -Quiet", ci)
        self.assertIn("Invoke-Bundle", ci[ci.index("function Invoke-Install"):])   # none: download one first
        self.assertIn("Has '--offline'", ci)
        ps = (TOOLS / "dwookit.ps1").read_text(encoding="utf-8-sig")
        self.assertIn("'--offline', '--no-start'", ps[ps.index("function Invoke-CiTool"):])
        # a bundle made before the rename says dwo-forge.ci-bundle/1 in its manifest: still a bundle
        import tempfile, hashlib
        sys.path.insert(0, str(TOOLS))
        import dwookit_ci
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "jenkins.war").write_bytes(b"war")
            files = {"jenkins.war": hashlib.sha256(b"war").hexdigest()}
            for schema, ok in (("dwookit.ci-bundle/1", True), ("dwo-forge.ci-bundle/1", True), ("other/1", False)):
                (root / "manifest.json").write_text(json.dumps({"schema": schema, "files": files}), encoding="utf-8")
                if ok:
                    self.assertEqual(dwookit_ci.verify_bundle(root)["schema"], schema)
                else:
                    with self.assertRaises(ValueError):
                        dwookit_ci.verify_bundle(root)

    def test_edit_tools_in_the_plugin(self):
        cpp = (ROOT / "plugin" / "DwoBridge" / "Source" / "DwoBridge" / "Private" / "DwoBridgeTools.cpp").read_text(encoding="utf-8")
        for name in self.EDIT:
            self.assertIn(f'TEXT("{name}")', cpp)
        for needle in ("EditAllowed(OutError)", "FScopedTransaction", "StartsWith(TransactionPrefix)", "editor-task.json",
                       "IsPlaySessionInProgress", "SavePackages(ToSave, true)", "AddNotification"):
            self.assertIn(needle, cpp)
        self.assertEqual(next(c for c in bm_catalog() if c["id"] == "bridge-editor-edit")["status"], "ready")

    def test_log_tail_continues_where_it_stopped(self):
        def reply(body):
            since = body["args"]["since"]
            return 200, {"ok": True, "result": {"lines": [f"LogTemp: line {since + 1}"], "last": since + 1}}
        bm, p, seen = self.editor(reply)
        first = bm.call_tool(p, "log_tail", {})["content"][0]["text"]
        self.assertIn("LogTemp: line 1", first)
        self.assertIn("last line number 1", first)
        bm.call_tool(p, "log_tail", {"level": "error"})
        self.assertEqual([b["args"]["since"] for _, _, b in seen], [0, 1])       # the second asks only for newer lines
        bm.call_tool(p, "log_tail", {"since": 0})
        self.assertEqual(seen[-1][2]["args"]["since"], 0)

    def test_asset_info_points_at_the_dwookit_export(self):
        bm, p, _ = self.editor(lambda body: (200, {"ok": True, "result": {"path": "/Game/A/BP_X", "class": "Blueprint"}}),
                               tools=("bridge", "lens"))
        write(p.forge / "blueprints" / "Game" / "A" / "BP_X" / "BP_X.md", "# BP_X")
        res = json.loads(bm.call_tool(p, "asset_info", {"path": "/Game/A/BP_X"})["content"][0]["text"])
        self.assertEqual(res["dwookitExport"], "__dwookit/blueprints/Game/A/BP_X/BP_X.md")


if __name__ == "__main__":
    unittest.main()

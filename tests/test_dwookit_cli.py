"""Command-line tests of tools/dwookit.ps1 that need no Unreal Engine: migration from dwo-Lens 1.x, the git
exclude block, DwoCanvas install-state rules, and uninstall. Every test works on a throwaway project with
LOCALAPPDATA redirected, so the real %LOCALAPPDATA%\\dwookit is never touched. Windows only.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FORGE = ROOT / "tools" / "dwookit.ps1"
LEGACY_LAUNCHER = ROOT / "tests" / "fixtures" / "legacy_1x" / "__dwo-lens.bat"
FORGE_LAUNCHER = ROOT / "tests" / "fixtures" / "dwo_forge_2x" / "__dwo-forge.bat"   # the launcher dwo-Forge 2.x wrote
HAS_POWERSHELL = sys.platform == "win32" and shutil.which("powershell") is not None
HAS_GIT = shutil.which("git") is not None

LEGACY_BLOCK = ("# >>> dwo-lens managed: . (do not edit) >>>\n/__dwo-lens/\n/__dwo-lens.bat\n/Plugins/__DwoLensInspector/\n"
                "/Plugins/__StateMonitor/\n# <<< dwo-lens managed <<<\n")
FORGE_BLOCK = ("# >>> dwo-forge managed: . (do not edit) >>>\n/__dwo-forge/\n/__dwo-forge.bat\n/Plugins/__DwoLensInspector/\n"
               "/CLAUDE.local.md\n/.github/instructions/dwo-forge.instructions.md\n/.github/instructions/project.instructions.md\n"
               "# <<< dwo-forge managed <<<\n")


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@unittest.skipUnless(HAS_POWERSHELL, "needs Windows PowerShell")
class ForgeCliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="forge-cli-"))
        self.project = self.tmp / "Game"
        self.appdata = self.tmp / "appdata"
        self.appdata.mkdir()
        write(self.project / "Game.uproject", json.dumps({"FileVersion": 3, "EngineAssociation": "5.7", "Plugins": []}))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def env(self, **extra):
        e = dict(os.environ)
        e["LOCALAPPDATA"] = str(self.appdata)
        for k in ("DWOOKIT_FROM_BAT", "DWO_FORGE_FROM_BAT", "DWO_LENS_FROM_BAT"):
            e.pop(k, None)
        e.update(extra)
        return e

    def forge(self, command, *rest, **env):
        args = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(FORGE),
                "-Command", command, "-Project", str(self.project), *rest]
        r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", env=self.env(**env))
        return r.returncode, r.stdout + r.stderr

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.project), *args], capture_output=True, text=True).stdout

    def make_legacy_project(self):
        """A project as dwo-Lens 1.x left it: __dwo-lens folder, launcher, exclude block, AppData folder."""
        lens = self.project / "__dwo-lens"
        write(lens / "state.json", json.dumps({"schema": "lens.state/0.2", "project": "Game", "gitStatusBeforeAttach": ""}))
        write(lens / "home.txt", str(ROOT))
        write(lens / "data" / "runs" / "run-20260101-000000" / "run.json", json.dumps({"line": "architecture-report", "final": "pass"}))
        write(lens / "gui.json", json.dumps({"mutes": ["finding:x"]}))
        shutil.copy(LEGACY_LAUNCHER, self.project / "__dwo-lens.bat")
        write(self.appdata / "dwo-Lens" / "gui.json", json.dumps({"recent": [str(self.project)]}))
        write(self.appdata / "dwo-Lens" / "uninstalled" / "Old-1" / "data" / "x.txt", "kept history")
        if HAS_GIT:
            subprocess.run(["git", "init", "-q", str(self.project)], check=True)
            write(self.project / ".gitignore", "Saved/\nIntermediate/\n")
            self.git("add", "Game.uproject", ".gitignore")
            self.git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "base")
            exclude = self.project / ".git" / "info" / "exclude"
            exclude.write_text(exclude.read_text(encoding="utf-8") + "\n" + LEGACY_BLOCK, encoding="utf-8")

    # ------------------------------------------------------------------ migration

    def make_forge_project(self):
        """A project as dwo-Forge 2.x left it: __dwo-forge, its launcher, exclude block, agent pointer files, a
        DwoBuilder git hook and %LOCALAPPDATA%\\dwo-Forge."""
        forge = self.project / "__dwo-forge"
        write(forge / "state.json", json.dumps({"schema": "forge.state/1", "project": "Game", "gitStatusBeforeAttach": ""}))
        write(forge / "home.txt", str(ROOT))
        write(forge / "data" / "runs" / "run-20261101-000000" / "run.json", json.dumps({"line": "architecture-report", "final": "pass"}))
        write(forge / "created-files.txt", ".github/instructions/dwo-forge.instructions.md\n")
        shutil.copy(FORGE_LAUNCHER, self.project / "__dwo-forge.bat")
        write(self.appdata / "dwo-Forge" / "gui.json", json.dumps({"recent": [str(self.project)]}))
        write(self.project / "CLAUDE.local.md", "# mine\n\n<!-- >>> dwo-forge managed (removed by __dwo-forge.bat uninstall) >>> -->\n"
              "@__dwo-forge/context/AGENT.md\n<!-- <<< dwo-forge managed <<< -->\n")
        write(self.project / ".github" / "instructions" / "dwo-forge.instructions.md",
              "---\n<!-- dwo-forge managed: removed by __dwo-forge.bat uninstall -->\nread __dwo-forge/context/AGENT.md\n")
        if HAS_GIT:
            subprocess.run(["git", "init", "-q", str(self.project)], check=True)
            self.git("add", "Game.uproject")
            self.git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "base")
            exclude = self.project / ".git" / "info" / "exclude"
            exclude.write_text(exclude.read_text(encoding="utf-8") + "\n" + FORGE_BLOCK, encoding="utf-8")
            hooks = self.project / ".git" / "hooks"
            write(hooks / "post-commit", "#!/bin/sh\n# dwo-forge-ci-hook: dwo-Forge DwoBuilder.\nstate=__dwo-forge/ci\n"
                  "[ -x post-commit.dwo-forge-orig ] && ./post-commit.dwo-forge-orig\n")
            write(hooks / "post-commit.dwo-forge-orig", "#!/bin/sh\necho mine\n")

    def test_migrates_a_dwo_forge_project_on_any_command(self):
        self.make_forge_project()
        code, out = self.forge("sm-remove")   # needs no engine; migration runs before every command
        self.assertEqual(code, 0, out)
        kit = self.project / "__dwookit"
        self.assertTrue((kit / "state.json").exists(), out)
        self.assertTrue((kit / "data" / "runs" / "run-20261101-000000" / "run.json").exists())
        self.assertFalse((self.project / "__dwo-forge").exists(), out)
        self.assertFalse((self.project / "__dwo-forge.bat").exists())
        self.assertIn("dwookit project launcher", (self.project / "__dwookit.bat").read_text(encoding="utf-8"))
        self.assertTrue((self.appdata / "dwookit" / "gui.json").exists())
        self.assertFalse((self.appdata / "dwo-Forge").exists())
        self.assertIn("dwookit.instructions.md", (kit / "created-files.txt").read_text(encoding="utf-8"))
        claude = (self.project / "CLAUDE.local.md").read_text(encoding="utf-8")
        self.assertIn("# mine", claude)                                    # the user's own lines stay
        self.assertNotIn("dwo-forge", claude)
        self.assertIn("@__dwookit/context/AGENT.md", claude)
        self.assertFalse((self.project / ".github" / "instructions" / "dwo-forge.instructions.md").exists())
        self.assertTrue((self.project / ".github" / "instructions" / "dwookit.instructions.md").exists())
        if HAS_GIT:
            exclude = (self.project / ".git" / "info" / "exclude").read_text(encoding="utf-8")
            self.assertIn("# >>> dwookit managed: . (do not edit) >>>", exclude)
            self.assertNotIn("dwo-forge managed", exclude)
            self.assertEqual(self.git("status", "--porcelain", "--untracked-files=all"), "", "dwookit files stay hidden")
            hooks = self.project / ".git" / "hooks"
            hook = (hooks / "post-commit").read_text(encoding="utf-8")
            self.assertIn("dwookit-ci-hook", hook)
            self.assertNotIn("dwo-forge", hook)
            self.assertTrue((hooks / "post-commit.dwookit-orig").exists())
        code, out = self.forge("sm-remove")
        self.assertEqual(code, 0, out)
        self.assertNotIn("Migrated", out)

    def test_dwo_forge_launcher_hands_over_to_the_new_one(self):
        """__dwo-forge.bat runs tools\\forge.ps1 (kept as a forwarder) and migrates while it is running."""
        self.make_forge_project()
        old = self.project / "__dwo-forge.bat"
        run = lambda: subprocess.run(["cmd", "/c", str(old), "sm-remove"], capture_output=True, text=True, encoding="utf-8",
                                     errors="replace", env=self.env(), cwd=str(self.project))
        r = run()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue((self.project / "__dwookit" / "state.json").exists())
        self.assertTrue((self.project / "__dwookit.bat").exists())
        self.assertIn("dwookit legacy launcher", old.read_text(encoding="utf-8"), "old launcher replaced by the forwarder")
        r = run()
        self.assertIn("launcher of an earlier name", r.stdout)
        self.assertFalse(old.exists())
        self.assertFalse((self.project / "__dwo-forge").exists())

    def test_migrates_a_dwo_lens_project_on_any_command(self):
        self.make_legacy_project()
        code, out = self.forge("sm-remove")   # needs no engine; migration runs before every command
        self.assertEqual(code, 0, out)
        forge = self.project / "__dwookit"
        self.assertTrue((forge / "state.json").exists(), out)
        self.assertTrue((forge / "data" / "runs" / "run-20260101-000000" / "run.json").exists())
        self.assertEqual(json.loads((forge / "gui.json").read_text(encoding="utf-8"))["mutes"], ["finding:x"])
        self.assertEqual((forge / "home.txt").read_text(encoding="utf-8").strip(), str(ROOT))
        self.assertFalse((self.project / "__dwo-lens").exists())
        self.assertFalse((self.project / "__dwo-lens.bat").exists())
        self.assertIn("dwookit project launcher", (self.project / "__dwookit.bat").read_text(encoding="utf-8"))
        # %LOCALAPPDATA%\dwo-Lens -> dwookit
        self.assertTrue((self.appdata / "dwookit" / "gui.json").exists())
        self.assertTrue((self.appdata / "dwookit" / "uninstalled" / "Old-1" / "data" / "x.txt").exists())
        self.assertFalse((self.appdata / "dwo-Lens").exists())
        if HAS_GIT:
            exclude = (self.project / ".git" / "info" / "exclude").read_text(encoding="utf-8")
            self.assertIn("# >>> dwookit managed: . (do not edit) >>>", exclude)
            self.assertNotIn("dwo-lens managed", exclude)
            self.assertIn("/__dwookit/", exclude)
            self.assertEqual(self.git("status", "--porcelain", "--untracked-files=all"), "", "dwookit files stay hidden")
        # a second run changes nothing
        code, out = self.forge("sm-remove")
        self.assertEqual(code, 0, out)
        self.assertNotIn("Migrated", out)

    def test_old_launcher_hands_over_to_the_new_one(self):
        """The 1.x launcher is running while it migrates: it must replace itself with a forwarder, not break."""
        self.make_legacy_project()
        legacy = self.project / "__dwo-lens.bat"
        r = subprocess.run(["cmd", "/c", str(legacy), "sm-remove"], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", env=self.env(), cwd=str(self.project))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue((self.project / "__dwookit" / "state.json").exists())
        self.assertTrue((self.project / "__dwookit.bat").exists())
        self.assertIn("dwookit legacy launcher", legacy.read_text(encoding="utf-8"), "old launcher replaced by the forwarder")
        # next use: forwards to __dwookit.bat, then the forwarder and the empty __dwo-lens folder are gone
        r = subprocess.run(["cmd", "/c", str(legacy), "sm-remove"], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", env=self.env(), cwd=str(self.project))
        self.assertIn("launcher of an earlier name", r.stdout)
        self.assertFalse(legacy.exists())
        self.assertFalse((self.project / "__dwo-lens").exists())
        self.assertTrue((self.project / "__dwookit.bat").exists())

    def test_uninstall_removes_new_and_old_names(self):
        self.make_legacy_project()
        code, out = self.forge("uninstall", "--delete-data")
        self.assertIn(code, (0, 3), out)
        for name in ("__dwookit", "__dwookit.bat", "__dwo-lens", "__dwo-lens.bat"):
            self.assertFalse((self.project / name).exists(), f"{name} left behind\n{out}")
        if HAS_GIT:
            exclude = (self.project / ".git" / "info" / "exclude").read_text(encoding="utf-8")
            self.assertNotIn("managed", exclude)

    def test_legacy_state_monitor_is_reported_until_update(self):
        self.make_legacy_project()
        sm = self.project / "Plugins" / "__StateMonitor"
        write(sm / "StateMonitor.uplugin", "{}")
        write(sm / ".dwo-lens-managed", "x")
        code, out = self.forge("sm-remove", "--force")
        self.assertEqual(code, 0, out)
        self.assertFalse(sm.exists(), "sm-remove also removes the dwo-Lens 1.x install (marker of 1.x accepted)")

    # ------------------------------------------------------------------ DwoCanvas

    def make_canvas(self, managed=True):
        # Managed: Plugins/__DwoCanvas with the dwookit marker. Otherwise the project's own Plugins/DwoCanvas.
        plugin = self.project / "Plugins" / ("__DwoCanvas" if managed else "DwoCanvas")
        write(plugin / "DwoCanvas.uplugin", json.dumps({"FileVersion": 3, "VersionName": "0.2.0"}))
        if managed:
            write(plugin / ".dwookit-managed", "installed by dwookit")
        return plugin

    def make_widget_user(self):
        asset = self.project / "Content" / "UI" / "WBP_Shop.uasset"
        asset.parent.mkdir(parents=True, exist_ok=True)
        asset.write_bytes(b"\xc1\x83\x2a\x9e" + b"\x00" * 64 + b"/Script/DwoCanvasRuntime\x00DwoCanvasFrame\x00" + b"\x00" * 64)
        return asset

    def test_canvas_2_0_0_install_moves_to_managed_folder(self):
        old = self.project / "Plugins" / "DwoCanvas"
        write(old / "DwoCanvas.uplugin", json.dumps({"FileVersion": 3, "VersionName": "0.2.0"}))
        write(old / ".dwo-forge-installed", "DwoCanvas 0.2.0 installed by dwo-Forge")
        code, out = self.forge("status")
        self.assertEqual(code, 0, out)
        new = self.project / "Plugins" / "__DwoCanvas"
        self.assertFalse(old.exists(), out)
        self.assertTrue((new / ".dwookit-managed").exists())
        self.assertFalse((new / ".dwo-forge-installed").exists())
        self.assertIn("__DwoCanvas", out)

    def test_canvas_remove_refuses_while_widgets_use_the_runtime(self):
        plugin = self.make_canvas()
        self.make_widget_user()
        code, out = self.forge("canvas-remove")
        self.assertNotEqual(code, 0, out)
        self.assertIn("WBP_Shop.uasset", out)
        self.assertTrue(plugin.exists())
        code, out = self.forge("canvas-remove", "--force")
        self.assertEqual(code, 0, out)
        self.assertFalse(plugin.exists())

    def test_canvas_remove_without_users(self):
        plugin = self.make_canvas()
        write(self.project / "Content" / "Maps" / "Main.umap", "no canvas here")
        code, out = self.forge("canvas-remove")
        self.assertEqual(code, 0, out)
        self.assertFalse(plugin.exists())

    def test_canvas_remove_leaves_the_projects_own_copy(self):
        plugin = self.make_canvas(managed=False)
        code, out = self.forge("canvas-remove")
        self.assertNotEqual(code, 0, out)
        self.assertTrue(plugin.exists())

    def test_uninstall_removes_dwo_canvas(self):
        self.make_legacy_project()
        plugin = self.make_canvas()
        code, out = self.forge("uninstall", "--delete-data")
        self.assertIn(code, (0, 3), out)
        self.assertFalse(plugin.exists(), out)
        self.assertFalse((self.project / "__dwookit").exists())

    def test_uninstall_asks_about_generated_widgets(self):
        # Without a choice (and no console to ask on) nothing is changed.
        self.make_legacy_project()
        plugin = self.make_canvas()
        self.make_widget_user()
        code, out = self.forge("uninstall", "--delete-data")
        self.assertNotEqual(code, 0, out)
        self.assertIn("WBP_Shop.uasset", out)
        self.assertIn("--delete-generated", out)
        self.assertTrue(plugin.exists())
        self.assertTrue((self.project / "__dwookit").exists(), "a refusal leaves the attach intact")

    def test_uninstall_in_one_step_deletes_generated_widgets_and_records(self):
        self.make_legacy_project()
        plugin = self.make_canvas()
        widget = self.make_widget_user()
        texture = write(self.project / "Content" / "UI" / "Textures" / "T_DB_0123456789ABCDEF.uasset", "image")
        plain = write(self.project / "Content" / "UI" / "WBP_Row.uasset", "plain umg widget")
        write(self.project / "DwoCanvas" / "Records" / "Game" / "UI" / "WBP_Row.json", json.dumps({"asset": "/Game/UI/WBP_Row"}))
        keep = write(self.project / "Content" / "Maps" / "Main.umap", "not made by canvas-import")
        code, out = self.forge("uninstall", "--delete-data", "--delete-generated")
        self.assertIn(code, (0, 3), out)
        for p in (plugin, widget, texture, plain, self.project / "DwoCanvas"):
            self.assertFalse(p.exists(), f"{p} left behind\n{out}")
        self.assertTrue(keep.exists())

    def test_uninstall_keeps_generated_widgets_on_request(self):
        self.make_legacy_project()
        self.make_canvas()
        widget = self.make_widget_user()
        code, out = self.forge("uninstall", "--delete-data", "--keep-generated")
        self.assertIn(code, (0, 3), out)
        self.assertTrue(widget.exists())
        self.assertFalse((self.project / "Plugins" / "__DwoCanvas").exists())

    def test_uninstall_cleans_project_files_that_name_the_plugins(self):
        self.make_legacy_project()
        self.make_canvas()
        uproject = self.project / "Game.uproject"
        uproject.write_text(
            '{\n\t"FileVersion": 3,\n\t"EngineAssociation": "5.7",\n\t"Plugins": [\n'
            '\t\t{\n\t\t\t"Name": "DwoStateMonitor",\n\t\t\t"Enabled": true\n\t\t},\n'
            '\t\t{\n\t\t\t"Name": "ModelingToolsEditorMode",\n\t\t\t"Enabled": true,\n\t\t\t"TargetAllowList": [\n\t\t\t\t"Editor"\n\t\t\t]\n\t\t},\n'
            '\t\t{\n\t\t\t"Name": "DwoCanvas",\n\t\t\t"Enabled": true\n\t\t}\n\t]\n}\n', encoding="utf-8-sig")   # the engine writes a BOM
        build = write(self.project / "Source" / "Game" / "Game.Build.cs",
                      'PublicDependencyModuleNames.AddRange(new string[] { "Core", "DwoStateMonitor", "Engine" });\n'
                      'PrivateDependencyModuleNames.AddRange(new string[] {\n\t"Slate",\n\t"DwoCanvasRuntime",\n\t"UMG"\n});\n'
                      'PrivateDependencyModuleNames.Add("DwoCanvasEditor");\n')
        settings = write(self.project / "Config" / "DefaultDwoCanvas.ini", "[/Script/DwoCanvasEditor.DwoCanvasSettings]\n")
        ini = write(self.project / "Saved" / "Config" / "WindowsEditor" / "EditorPerProjectUserSettings.ini",
                    "[ModuleFileTracking]\nDwoCanvasEditor.TimeStamp=1\nDwoCanvasEditor.LastCompileMethod=External\nEngine.TimeStamp=1\n"
                    "[PluginBrowser]\nInstalledPlugins=DwoCanvas\nInstalledPlugins=glTFRuntime\n")
        tests = write(self.project / "Content" / "DwoCanvasTests" / "Contract" / "x.uasset", "test leftover")
        reports = write(self.project / "Saved" / "DwoCanvas" / "Reports" / "r.txt", "report")
        code, out = self.forge("uninstall", "--delete-data", "--delete-generated")
        self.assertIn(code, (0, 3), out)
        self.assertTrue(uproject.read_bytes().startswith(b"\xef\xbb\xbf"), "the .uproject keeps its BOM")
        names = [p["Name"] for p in json.loads(uproject.read_text(encoding="utf-8-sig"))["Plugins"]]
        self.assertEqual(names, ["ModelingToolsEditorMode"])
        self.assertIn('\t\t\t"TargetAllowList"', uproject.read_text(encoding="utf-8"), "formatting is kept")
        text = build.read_text(encoding="utf-8")
        self.assertNotIn("Dwo", text)
        self.assertIn('"Core", "Engine"', text)
        self.assertIn('"Slate",\n\t"UMG"', text)
        self.assertFalse(settings.exists())
        self.assertNotIn("DwoCanvasEditor", ini.read_text(encoding="utf-8"))
        self.assertIn("Engine.TimeStamp=1", ini.read_text(encoding="utf-8"))
        self.assertNotIn("InstalledPlugins=DwoCanvas", ini.read_text(encoding="utf-8"))
        self.assertIn("InstalledPlugins=glTFRuntime", ini.read_text(encoding="utf-8"))
        self.assertFalse(tests.exists() or (self.project / "Content" / "DwoCanvasTests").exists())
        self.assertFalse(reports.exists() or (self.project / "Saved" / "DwoCanvas").exists())
        backups = list((self.appdata / "dwookit" / "uninstalled").glob("*/backup/Game.uproject"))
        self.assertEqual(len(backups), 1, "edited project files are backed up")
        self.assertIn("DwoStateMonitor", backups[0].read_text(encoding="utf-8"))

    def test_uninstall_stops_when_code_uses_the_plugins_unless_forced(self):
        self.make_legacy_project()
        plugin = self.make_canvas()
        write(self.project / "Source" / "Game" / "Probe.cpp", '#include "StateMonitorSubsystem.h"\n')
        code, out = self.forge("uninstall", "--delete-data")
        self.assertNotEqual(code, 0, out)
        self.assertIn("Probe.cpp:1", out)
        self.assertTrue(plugin.exists(), "nothing changes before the user agrees")
        code, out = self.forge("uninstall", "--delete-data", "--force")
        self.assertEqual(code, 0, out)
        self.assertFalse(plugin.exists())
        self.assertIn("edit them before building", out)

    def test_plan_json_changes_nothing(self):
        self.make_legacy_project()
        plugin = self.make_canvas()
        self.make_widget_user()
        code, out = self.forge("uninstall", "--plan-json")
        self.assertEqual(code, 0, out)
        scan = json.loads(out[out.index("{"):])
        self.assertIn("Plugins\\__DwoCanvas", scan["Plugins"])
        self.assertTrue(any(g.endswith("WBP_Shop.uasset") for g in scan["Generated"]))
        self.assertTrue(plugin.exists())

    def test_uninstall_keeps_the_projects_own_dwo_canvas(self):
        self.make_legacy_project()
        plugin = self.make_canvas(managed=False)
        code, out = self.forge("uninstall", "--delete-data")
        self.assertIn(code, (0, 3), out)
        self.assertTrue(plugin.exists())

    def test_canvas_import_needs_the_plugin_and_a_file(self):
        code, out = self.forge("canvas-import")
        self.assertNotEqual(code, 0)
        self.assertIn("Usage", out)
        design = write(self.tmp / "x.dwocanvas.json", json.dumps({"schema": "dwocanvas/2", "documents": []}))
        code, out = self.forge("canvas-import", str(design))
        self.assertNotEqual(code, 0)
        self.assertIn("canvas-install", out)

    def test_canvas_validate(self):
        sample = ROOT / "plugin" / "DwoCanvas" / "Samples" / "sample_settings.dwocanvas.json"
        if not sample.exists():
            self.skipTest("DwoCanvas samples not present")
        code, out = self.forge("canvas-validate", str(sample))
        if not (ROOT / "canvas" / "python" / "dwocanvas").exists():
            self.assertNotEqual(code, 0)
            self.assertIn("validator is not available", out)
        else:
            self.assertNotIn("Traceback", out)
            self.assertIn(code, (0, 1), out)

    # ------------------------------------------------------------------ tools (launcher model)

    def connect_fake(self, tools=None, **state):
        """A connected project without running 'connect' (that needs an engine): state.json as connect writes it."""
        doc = {"schema": "forge.state/0.4", "project": "Game", "engineVersion": "", "systemCommit": "2.0.0", "vcs": "none",
               "attachedAt": "2026-01-01T00:00:00", "tools": tools or {}}
        doc.update(state)
        write(self.project / "__dwookit" / "state.json", json.dumps(doc))

    def test_library_selection_is_hidden_from_git_and_removed_by_uninstall(self):
        lib = self.tmp / "library"
        rules = write(self.tmp / "rules.md", "# Rules\nUse UPROPERTY for every UObject pointer.\n")
        skill = write(self.tmp / "bp-review" / "SKILL.md", "---\nname: bp-review\ndescription: Reviews Blueprints.\n---\nSteps.\n")
        code, out = self.forge("library", "add-instruction", str(rules), DWOOKIT_LIBRARY=str(lib))
        self.assertEqual(code, 0, out)
        code, out = self.forge("library", "add-skill", str(skill.parent), DWOOKIT_LIBRARY=str(lib))
        self.assertEqual(code, 0, out)
        self.assertFalse((self.project / "__dwookit").exists(), "the library needs no project")
        if HAS_GIT:
            subprocess.run(["git", "init", "-q", str(self.project)], check=True)
            self.git("add", "Game.uproject")
            self.git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "base")
        self.connect_fake(vcs="git" if HAS_GIT else "none")
        code, out = self.forge("agent", "use", "--instructions", "rules", "--skills", "bp-review", "--targets", "claude,copilot",
                               DWOOKIT_LIBRARY=str(lib))
        self.assertEqual(code, 0, out)
        for rel in (".claude/skills/bp-review/SKILL.md", ".github/skills/bp-review/SKILL.md",
                    ".github/instructions/dwookit-rules.instructions.md", "__dwookit/context/instructions/rules.md"):
            self.assertTrue((self.project / rel).exists(), f"{rel}\n{out}")
        if HAS_GIT:
            self.assertEqual(self.git("status", "--porcelain", "--untracked-files=all"), "", "the selection stays hidden from git")
        code, out = self.forge("uninstall", "--delete-data", DWOOKIT_LIBRARY=str(lib))
        self.assertIn(code, (0, 3), out)
        for rel in (".claude", ".github", "CLAUDE.local.md", "__dwookit"):
            self.assertFalse((self.project / rel).exists(), f"{rel} left behind\n{out}")
        self.assertTrue((lib / "skills" / "bp-review" / "SKILL.md").exists(), "the library itself stays")

    def tools(self):
        code, out = self.forge("tools", "--json")
        self.assertEqual(code, 0, out)
        doc = json.loads(out[out.index("{"):])
        return doc, {t["id"]: t for t in doc["tools"]}

    def test_tools_json_on_a_project_that_is_not_connected(self):
        doc, tools = self.tools()
        self.assertEqual(doc["schema"], "forge.tools/1")
        self.assertFalse(doc["project"]["connected"])
        self.assertEqual(list(tools), ["lens", "canvas", "convert", "builder"])
        self.assertTrue(all(t["state"] == "none" for t in tools.values()))
        self.assertFalse((self.project / "__dwookit").exists(), "tools never writes into the project")
        self.assertIn("jenkins", doc["pc"])

    def test_tool_commands_need_a_connected_project(self):
        code, out = self.forge("tool", "install", "canvas")
        self.assertNotEqual(code, 0)
        self.assertIn("connect", out)
        self.connect_fake()
        code, out = self.forge("tool", "install", "nothing")
        self.assertNotEqual(code, 0)
        self.assertIn("Unknown tool", out)
        code, out = self.forge("tool", "frobnicate", "lens")
        self.assertNotEqual(code, 0)
        self.assertIn("Usage", out)

    def test_installed_tool_is_current_until_its_source_changes(self):
        self.connect_fake()
        self.make_canvas()
        _, tools = self.tools()
        self.assertEqual(tools["canvas"]["state"], "update", "no record (installed by an older dwookit): offer an update")
        self.assertEqual(tools["canvas"]["reason"], "unknown-version")
        current, release = tools["canvas"]["availableHash"], tools["canvas"]["availableVersion"]
        self.connect_fake(tools={"canvas": {"version": release, "hash": current}})
        _, tools = self.tools()
        self.assertEqual(tools["canvas"]["state"], "installed")
        self.connect_fake(tools={"canvas": {"version": "2.0.0", "hash": "000000000000"}})
        _, tools = self.tools()
        self.assertEqual(tools["canvas"]["state"], "update")
        self.assertEqual(tools["canvas"]["reason"], "new-version")
        self.assertEqual(tools["canvas"]["installedVersion"], "2.0.0")

    def test_lens_installed_before_3_0_is_read_from_plugin_hash(self):
        lens = self.project / "Plugins" / "__DwoLensInspector"
        write(lens / "DwoLensInspector.uplugin", "{}")
        write(lens / ".dwookit-managed", "x")
        _, tools = self.tools()
        current = tools["lens"]["availableHash"]
        self.connect_fake(pluginHash=current, systemCommit="2.0.1+abc")
        _, tools = self.tools()
        self.assertEqual(tools["lens"]["installedVersion"], "2.0.1+abc")
        self.assertEqual(tools["lens"]["state"], "update", "installed by an older release: its files are rewritten")
        self.assertEqual(tools["lens"]["reason"], "older-release")

    def test_an_older_project_launcher_is_reported(self):
        self.connect_fake()
        shutil.copy(ROOT / "tools" / "project-launcher.bat", self.project / "__dwookit.bat")
        doc, _ = self.tools()
        self.assertFalse(doc["project"]["launcherOutdated"])
        write(self.project / "__dwookit.bat", "@echo off\nrem a launcher from an older dwookit\n")
        doc, _ = self.tools()
        self.assertTrue(doc["project"]["launcherOutdated"])
        code, out = self.forge("tool", "update", "--all")
        self.assertEqual(code, 0, out)
        self.assertIn("refreshed", out)
        doc, _ = self.tools()
        self.assertFalse(doc["project"]["launcherOutdated"])

    def test_any_command_replaces_files_from_an_older_connection(self):
        self.connect_fake()
        write(self.project / "__dwookit.bat", "@echo off\nrem a launcher from an older dwookit\n")
        write(self.project / "__dwookit" / "home.txt", "C:\\old\\dwo-Lens")
        code, out = self.forge("status")
        self.assertEqual(code, 0, out)
        self.assertIn("updated to this dwookit", out)
        self.assertEqual((self.project / "__dwookit.bat").read_bytes(), (ROOT / "tools" / "project-launcher.bat").read_bytes())
        self.assertEqual((self.project / "__dwookit" / "home.txt").read_text(encoding="utf-8-sig").strip(), str(ROOT))
        code, out = self.forge("status")
        self.assertNotIn("updated to this dwookit", out, "nothing to do the second time")

    def test_tools_json_does_not_touch_an_older_connection(self):
        self.connect_fake()
        old = "@echo off\nrem a launcher from an older dwookit\n"
        write(self.project / "__dwookit.bat", old)
        doc, _ = self.tools()
        self.assertTrue(doc["project"]["launcherOutdated"])
        self.assertEqual((self.project / "__dwookit.bat").read_text(encoding="utf-8"), old, "tools only reads")

    def test_tool_from_an_older_release_is_offered_as_an_update(self):
        self.connect_fake()
        self.make_canvas()
        _, tools = self.tools()
        self.connect_fake(tools={"canvas": {"version": "2.0.1+7fda187", "hash": tools["canvas"]["availableHash"]}})
        _, tools = self.tools()
        self.assertEqual(tools["canvas"]["state"], "update")
        self.assertEqual(tools["canvas"]["reason"], "older-release")

    def run_logged(self, bat_text, stall):
        """Invoke-Logged from dwookit.ps1 on its own (its functions, not the command switch) with a fake build."""
        bat = write(self.project / "fake-build.bat", bat_text)
        log = self.project / "build.log"
        script = write(self.project / "run-logged.ps1", (
            "$ErrorActionPreference = 'Stop'\n"
            "$ast = [Management.Automation.Language.Parser]::ParseFile('" + str(FORGE) + "', [ref]$null, [ref]$null)\n"
            "foreach ($f in $ast.FindAll({ $args[0] -is [Management.Automation.Language.FunctionDefinitionAst] }, $false)) {\n"
            "    if ($f.Name -in 'Invoke-Logged', 'Read-SharedText', 'Say') { . ([scriptblock]::Create($f.Extent.Text)) }\n"
            "}\n"
            "$sw = [Diagnostics.Stopwatch]::StartNew()\n"
            "$code = Invoke-Logged '" + str(bat) + "' 'a b' '" + str(log) + "' 1 " + str(stall) + "\n"
            "Write-Output \"code=$code seconds=$([int]$sw.Elapsed.TotalSeconds)\"\n"))
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90)
        return r.stdout + r.stderr, log

    def test_compile_stops_a_build_that_waits_for_memory_without_compiling(self):
        # UBA printed "Delaying ... due to memory pressure" for 15+ minutes without one compile (ProjectT)
        out, log = self.run_logged(
            "@echo off\r\necho [Upgrade] something\r\n"
            ":loop\r\necho UbaSessionServer - Delaying 1 processes from spawning due to memory pressure (Available: 4gb)\r\n"
            "ping -n 2 127.0.0.1 >nul\r\ngoto loop\r\n", 5)
        self.assertIn("code=-2", out)
        seconds = int(out.split("seconds=")[1].split()[0])
        self.assertLess(seconds, 30, "stopped soon after the stall, not at the timeout")
        self.assertIn("memory pressure", log.read_text(encoding="utf-8", errors="replace"))

    def test_compile_keeps_a_build_that_compiles_while_uba_waits(self):
        # memory waits while actions still finish are not a stall
        out, _ = self.run_logged(
            "@echo off\r\nfor /l %%i in (1,1,6) do (\r\n"
            "  echo UbaSessionServer - Delaying 1 processes from spawning due to memory pressure\r\n"
            "  echo [%%i/6] Compile [x64] F%%i.cpp\r\n  ping -n 2 127.0.0.1 >nul\r\n)\r\nexit /b 0\r\n", 3)
        self.assertIn("code=0", out)

    def test_editor_task_runs_the_steps_until_one_fails_and_leaves_a_result(self):
        # what a tool's editor menu writes before it closes the editor; the steps are dwookit commands run through the
        # project's __dwookit.bat (here a stand-in that fails on "fail")
        # the failing step writes to stderr first, like a Python traceback: the task must still record it
        write(self.project / "__dwookit.bat", '@echo step %*\r\n@if "%1"=="fail" echo Traceback: boom 1>&2\r\n'
                                              '@if "%1"=="fail" exit /b 3\r\n@exit /b 0\r\n')
        task = write(self.project / "__dwookit" / "data" / "editor-task.json", json.dumps({
            "schema": "dwookit.editor-task/1", "title": "C++ migration", "editorPid": 999999, "editor": "", "project": "",
            "report": "r.md", "steps": [["convert", "generate", "/Game/BP_A"], ["fail", "x"], ["never"]]}))
        code, out = self.forge("editor-task", str(task))
        self.assertEqual(code, 1, out)
        result = json.loads((self.project / "__dwookit" / "data" / "editor-task.result.json").read_text(encoding="utf-8-sig"))
        self.assertEqual(result["schema"], "dwookit.editor-task-result/1")
        self.assertFalse(result["ok"])
        self.assertEqual(result["failedStep"], "fail x")
        self.assertEqual([s["command"] for s in result["steps"]], ["convert generate /Game/BP_A", "fail x"])
        self.assertEqual(result["steps"][1]["exitCode"], 3)
        log = Path(result["log"]).read_text(encoding="utf-8-sig")
        self.assertIn("step convert generate /Game/BP_A", log)
        self.assertIn("Traceback: boom", log, "the step's error output is kept")
        self.assertFalse(task.exists(), "the task runs once")

    def test_convert_reports_its_editor_menu_and_an_old_copy_needs_an_update(self):
        dest = self.project / "Plugins" / "__DwoConvert"
        write(dest / "DwoConvert.uplugin", json.dumps({"EnabledByDefault": False}))
        write(dest / ".dwookit-managed", "x")
        _, tools = self.tools()
        current = tools["convert"]["availableHash"]
        version = tools["convert"]["availableVersion"]
        self.connect_fake(tools={"convert": {"version": version, "hash": current}})   # up to date but for the menu
        _, tools = self.tools()
        self.assertEqual(tools["convert"]["state"], "update")
        self.assertEqual(tools["convert"]["reason"], "editor-menu-missing", "a binary-only copy from before the editor menu")
        self.assertEqual(tools["convert"]["detail"], "editor menu: off")

    def test_bp_refresh_brings_in_an_export_made_in_the_editor(self):
        # DwoLens's editor menu exports the open Blueprint into a scratch folder; bp refresh --from takes it in
        self.connect_fake()
        src = ROOT / "tests" / "fixtures" / "bp_export"
        scratch = self.tmp / "lens-export" / "out"
        shutil.copytree(src, scratch)
        manifest = json.loads((src / "export.json").read_text(encoding="utf-8"))
        code, out = self.forge("bp", "refresh", "--from", str(scratch))
        self.assertEqual(code, 0, out)
        bp = self.project / "__dwookit" / "blueprints"
        for e in manifest["exported"]:
            self.assertTrue((bp / e["dir"] / f"{e['name']}.json").exists(), e)
            self.assertTrue((bp / e["dir"] / f"{e['name']}.md").exists(), out)
        self.assertTrue((bp / "index.md").exists())
        self.assertTrue((bp / "facts.json").exists(), "ctx answers from it")
        tracked = (self.project / "__dwookit" / "bp-track.txt").read_text(encoding="utf-8")
        for e in manifest["exported"]:
            self.assertIn(e["package"], tracked, "a later bp export keeps what was exported from the editor")
        merged = json.loads((bp / "export.json").read_text(encoding="utf-8-sig"))
        self.assertEqual(sorted(e["dir"] for e in merged["exported"]), sorted(e["dir"] for e in manifest["exported"]))
        # again: nothing is listed twice
        code, out = self.forge("bp", "refresh", "--from", str(scratch))
        self.assertEqual(code, 0, out)
        merged = json.loads((bp / "export.json").read_text(encoding="utf-8-sig"))
        self.assertEqual(len(merged["exported"]), len(manifest["exported"]))

    def test_projects_own_plugins_are_reported_and_left_alone(self):
        self.connect_fake()
        self.make_canvas(managed=False)
        write(self.project / "Plugins" / "Gameplay" / "DwoStateMonitor" / "DwoStateMonitor.uplugin", "{}")
        _, tools = self.tools()
        self.assertEqual(tools["canvas"]["state"], "own")
        self.assertNotIn("statemonitor", tools, "live state is part of DwoLens, not a tool of its own")
        code, out = self.forge("tool", "remove", "canvas")
        self.assertNotEqual(code, 0, out)
        self.assertTrue((self.project / "Plugins" / "DwoCanvas").exists())

    def test_tool_remove_forgets_the_record(self):
        self.make_canvas()
        self.connect_fake(tools={"canvas": {"version": "3.0.0", "hash": "x"}, "lens": {"version": "3.0.0", "hash": "y"}})
        code, out = self.forge("tool", "remove", "canvas")
        self.assertEqual(code, 0, out)
        self.assertFalse((self.project / "Plugins" / "__DwoCanvas").exists())
        state = json.loads((self.project / "__dwookit" / "state.json").read_text(encoding="utf-8-sig"))
        self.assertEqual(list(state["tools"]), ["lens"])

    def test_tool_names_work_as_ids(self):
        # DwoCanvas / DwoBuilder (and ci, its id before 3.x) name the same tools as canvas / builder.
        self.make_canvas()
        write(self.project / "__dwookit" / "ci.json", json.dumps({"job": "dwookit-Game", "hash": "x"}))
        self.connect_fake(tools={"canvas": {"version": "3.0.0", "hash": "x"}})
        code, out = self.forge("tool", "remove", "DwoCanvas")
        self.assertEqual(code, 0, out)
        self.assertFalse((self.project / "Plugins" / "__DwoCanvas").exists())
        code, out = self.forge("tool", "remove", "ci", DWOOKIT_CI_HOME=str(self.tmp / "no-ci"))
        self.assertEqual(code, 0, out)
        self.assertFalse((self.project / "__dwookit" / "ci.json").exists())

    def test_local_ci_record_lives_in_ci_json(self):
        self.connect_fake()
        _, tools = self.tools()
        current = tools["builder"]["availableHash"]
        write(self.project / "__dwookit" / "ci.json", json.dumps({"job": "dwookit-Game", "version": "2.1.0", "hash": "old"}))
        _, tools = self.tools()
        self.assertEqual(tools["builder"]["state"], "update")
        self.assertEqual(tools["builder"]["detail"], "dwookit-Game")
        write(self.project / "__dwookit" / "ci.json", json.dumps({"job": "dwookit-Game", "version": "3.0.0", "hash": current}))
        _, tools = self.tools()
        self.assertEqual(tools["builder"]["state"], "installed")

    def test_ci_hash_formula_matches_ci_ps1(self):
        # dwookit.ps1 and ci.ps1 each compute the Local CI source hash; they must agree or every CI shows an update.
        import hashlib
        parts = "".join(f"{rel}={hashlib.sha256((ROOT / rel.replace(chr(92), '/')).read_bytes()).hexdigest().upper()};"
                        for rel in ("tools\\dwookit_ci.py", "tools\\ci.ps1"))
        expected = hashlib.sha256(parts.encode("utf-8")).hexdigest()[:12]
        self.connect_fake()
        _, tools = self.tools()
        self.assertEqual(tools["builder"]["availableHash"], expected)
        text = (ROOT / "tools" / "ci.ps1").read_text(encoding="utf-8")
        self.assertIn("foreach ($f in @('tools\\dwookit_ci.py', 'tools\\ci.ps1'))", text)


if __name__ == "__main__":
    unittest.main()

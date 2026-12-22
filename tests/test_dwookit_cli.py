"""Command-line tests of tools/dwookit.ps1 that need no Unreal Engine: migration from dwo-Lens 1.x, the git
exclude block, DwoCanvas install-state rules, and uninstall. Every test works on a throwaway project with
LOCALAPPDATA redirected, so the real %LOCALAPPDATA%\\dwookit is never touched. Windows only.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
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


def find_engine_version(association: str):
    """Version (5.7.x) of the launcher-installed engine dwookit.ps1 resolves for an association, or None."""
    dat = Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "Epic" / "UnrealEngineLauncher" / "LauncherInstalled.dat"
    try:
        entries = json.loads(dat.read_text(encoding="utf-8-sig"))["InstallationList"]
    except (OSError, ValueError, KeyError):
        return None
    for e in entries:
        if e.get("AppName") == f"UE_{association}":
            try:
                v = json.loads((Path(e["InstallLocation"]) / "Engine" / "Build" / "Build.version").read_text(encoding="utf-8-sig"))
            except (OSError, ValueError):
                return None
            return f"{v['MajorVersion']}.{v['MinorVersion']}.{v['PatchVersion']}"
    return None


def plugin_build_hash(name: str) -> str:
    """The plugin-cache key dwookit.ps1 computes (Get-PluginBuildHash), taken from the script itself so the test
    follows its rules: the functions and $PluginBuildDirs are read from the script's syntax tree and run."""
    script = r"""
$want = @('Get-PluginSourceFiles', 'Get-PluginSourceHash', 'Get-PluginDeps', 'Get-PluginBuildHash', 'Get-TextHash')
# dwookit.ps1 and the files it dot-sources (the plugin build functions live in dwookit_plugins.ps1)
foreach ($file in @($args[0]) + @(Get-ChildItem (Split-Path -Parent $args[0]) -Filter 'dwookit_*.ps1' | ForEach-Object FullName)) {
    $ast = [System.Management.Automation.Language.Parser]::ParseFile($file, [ref]$null, [ref]$null)
    foreach ($f in $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] }, $true)) {
        if ($want -contains $f.Name) { . ([scriptblock]::Create($f.Extent.Text)) }
    }
    foreach ($a in $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.AssignmentStatementAst] }, $false)) {
        if ($a.Left.Extent.Text -eq '$PluginBuildDirs') { . ([scriptblock]::Create($a.Extent.Text)) }
    }
}
$SystemDir = $args[1]
Get-PluginBuildHash $args[2]
"""
    with tempfile.TemporaryDirectory() as tmp:
        ps1 = Path(tmp) / "hash.ps1"
        ps1.write_text(script, encoding="utf-8")
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps1), str(FORGE), str(ROOT), name],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
    lines = r.stdout.strip().splitlines()
    if r.returncode != 0 or not lines:
        raise RuntimeError(f"could not compute the build hash of {name}: {r.stderr}")
    return lines[-1]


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
        e["DWOOKIT_PERSONAL"] = str(self.tmp / "personal")    # not the user's own pack (<dwookit>/personal)
        e["DWOOKIT_PACKS"] = str(self.tmp / "no-packs")       # no built-in packs, except where a test asks for them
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

    def make_canvas(self, managed=True, runtime=False):
        # Managed: Plugins/__DwoCanvas with the dwookit marker (the 0.2 one-plugin layout, or with runtime=True the
        # current one with Plugins/__DwoCanvasRuntime). Otherwise the project's own Plugins/DwoCanvas.
        plugin = self.project / "Plugins" / ("__DwoCanvas" if managed else "DwoCanvas")
        write(plugin / "DwoCanvas.uplugin", json.dumps({"FileVersion": 3, "VersionName": "0.2.0"}))
        if managed:
            write(plugin / ".dwookit-managed", "installed by dwookit")
        if runtime:
            rt = self.project / "Plugins" / "__DwoCanvasRuntime"
            write(rt / "DwoCanvasRuntime.uplugin", json.dumps({"FileVersion": 3, "VersionName": "0.3.0", "EnabledByDefault": False}))
            write(rt / ".dwookit-managed", "installed by dwookit")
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

    def test_uninstall_after_the_widgets_were_deleted_by_hand(self):
        # FirstFPS: canvas-import's widget deleted by hand, its record left: uninstall stopped to ask about 0 widgets.
        # Records with no widget follow the data choice; Saved\dwookit (the editor menu's export) goes too.
        self.make_legacy_project()
        plugin = self.make_canvas()
        record = write(self.project / "DwoCanvas" / "Records" / "Game" / "UI" / "WBP_Gone.json", json.dumps({"asset": "/Game/UI/WBP_Gone"}))
        export = write(self.project / "Saved" / "dwookit" / "lens-export" / "out" / "export.json", "{}")
        code, out = self.forge("uninstall", "--delete-data")
        self.assertIn(code, (0, 3), out)
        self.assertNotIn("--delete-generated", out)
        self.assertIn("Saved\\dwookit", out)
        for p in (plugin, record, export.parent.parent.parent, self.project / "__dwookit"):
            self.assertFalse(p.exists(), f"{p} left behind\n{out}")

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

    # DwoCanvas 0.3: editor plugin and runtime plugin. The engine is needed only to resolve the project's
    # engine version; the builds come from a seeded plugin cache, so nothing is compiled.

    def seed_canvas_builds(self):
        version = find_engine_version("5.7")
        if not version:
            self.skipTest("UE 5.7 is not installed (dwookit.ps1 resolves the engine before using the build cache)")
        for name, module in (("DwoCanvas", "DwoCanvasEditor"), ("DwoCanvasRuntime", "DwoCanvasRuntime")):
            build = self.appdata / "dwookit" / "plugin-cache" / f"{version}-{name}-{plugin_build_hash(name)}"
            shutil.copy(ROOT / "plugin" / name / f"{name}.uplugin", write(build / f"{name}.uplugin", ""))
            write(build / "Binaries" / "Win64" / f"UnrealEditor-{module}.dll", "built")

    def uplugin(self, folder, name):
        return json.loads((self.project / "Plugins" / folder / f"{name}.uplugin").read_text(encoding="utf-8-sig"))

    def test_canvas_install_puts_the_runtime_in_its_own_plugin(self):
        self.seed_canvas_builds()
        self.connect_fake()
        old = self.make_canvas()   # 0.2 layout: one plugin with the runtime inside
        write(old / "Source" / "DwoCanvasRuntime" / "DwoCanvasRuntime.Build.cs", "// 0.2")
        code, out = self.forge("tool", "install", "canvas")
        self.assertEqual(code, 0, out)
        editor, runtime = self.project / "Plugins" / "__DwoCanvas", self.project / "Plugins" / "__DwoCanvasRuntime"
        for d in (editor, runtime):
            self.assertTrue((d / ".dwookit-managed").exists(), out)
        self.assertFalse((editor / "Source" / "DwoCanvasRuntime").exists(), "the runtime left the editor plugin")
        self.assertTrue((runtime / "Source" / "DwoCanvasRuntime" / "DwoCanvasRuntime.Build.cs").exists(), "source for game builds")
        self.assertTrue((runtime / "Config" / "DefaultDwoCanvasRuntime.ini").exists(), "CoreRedirects ship with the runtime")
        self.assertTrue((runtime / "Content" / "Materials" / "M_DwoCanvasShape.uasset").exists())
        e = self.uplugin("__DwoCanvas", "DwoCanvas")
        self.assertTrue(e["EnabledByDefault"])
        self.assertFalse(e["Installed"])
        self.assertFalse(e["CanContainContent"], "nothing of the editor plugin is staged")
        self.assertEqual([m["Name"] for m in e["Modules"]], ["DwoCanvasEditor"])
        self.assertEqual(e["Plugins"], [{"Name": "DwoCanvasRuntime", "Enabled": True, "TargetAllowList": ["Editor"]}])
        r = self.uplugin("__DwoCanvasRuntime", "DwoCanvasRuntime")
        self.assertFalse(r["EnabledByDefault"], "nothing uses it: packaged games leave it out")
        self.assertEqual([m["Name"] for m in r["Modules"]], ["DwoCanvasRuntime"])
        self.assertIn("stays out of packaged games", out)
        self.assertIn("replaced by the editor and runtime plugins", out)
        _, tools = self.tools()
        self.assertEqual(tools["canvas"]["state"], "installed", tools["canvas"])
        self.assertEqual(tools["canvas"]["detail"], "runtime in packaged games: no (nothing uses it)")

    def test_canvas_runtime_is_packaged_only_while_something_uses_it(self):
        self.seed_canvas_builds()
        self.connect_fake()
        self.assertEqual(self.forge("tool", "install", "canvas")[0], 0)
        write(self.project / "Content" / "DwoCanvasTests" / "WBP_Test.uasset", "/Script/DwoCanvasRuntime test leftover")
        self.forge("doctor")
        self.assertFalse(self.uplugin("__DwoCanvasRuntime", "DwoCanvasRuntime")["EnabledByDefault"], "test leftovers do not count")
        widget = self.make_widget_user()
        code, out = self.forge("doctor")
        self.assertTrue(self.uplugin("__DwoCanvasRuntime", "DwoCanvasRuntime")["EnabledByDefault"], out)
        self.assertIn("DwoCanvasRuntime is packaged with the game: 1 asset(s) use it (Content\\UI\\WBP_Shop.uasset)", out)
        code, out = self.forge("tool", "update", "canvas")   # a reinstall keeps the decision
        self.assertEqual(code, 0, out)
        self.assertTrue(self.uplugin("__DwoCanvasRuntime", "DwoCanvasRuntime")["EnabledByDefault"], out)
        widget.unlink()
        material = self.project / "Content" / "UI" / "MI_Card.uasset"   # its content counts too, not only its classes
        material.write_bytes(b"\x00/DwoCanvasRuntime/Materials/M_DwoCanvasShape\x00")
        self.forge("doctor")
        self.assertTrue(self.uplugin("__DwoCanvasRuntime", "DwoCanvasRuntime")["EnabledByDefault"])
        material.unlink()
        code, out = self.forge("doctor")
        self.assertFalse(self.uplugin("__DwoCanvasRuntime", "DwoCanvasRuntime")["EnabledByDefault"], out)
        self.assertIn("stays out of packaged games", out)
        write(self.project / "Source" / "Game" / "Game.Build.cs", 'PrivateDependencyModuleNames.Add("DwoCanvasRuntime");\n')
        code, out = self.forge("doctor")
        self.assertTrue(self.uplugin("__DwoCanvasRuntime", "DwoCanvasRuntime")["EnabledByDefault"], out)
        self.assertIn("Game.Build.cs depends on the module", out)

    def test_canvas_one_plugin_install_asks_for_the_runtime_split(self):
        self.make_canvas()   # 0.2 layout, recorded as up to date otherwise
        _, tools = self.tools()
        self.connect_fake(tools={"canvas": {"version": tools["canvas"]["availableVersion"], "hash": tools["canvas"]["availableHash"]}})
        _, tools = self.tools()
        self.assertEqual(tools["canvas"]["state"], "update")
        self.assertEqual(tools["canvas"]["reason"], "runtime-split")
        code, out = self.forge("status")
        self.assertIn("tool update canvas splits off its runtime", out)

    def test_canvas_remove_takes_both_plugins_and_still_guards_users(self):
        self.seed_canvas_builds()
        self.connect_fake()
        self.assertEqual(self.forge("tool", "install", "canvas")[0], 0)
        editor, runtime = self.project / "Plugins" / "__DwoCanvas", self.project / "Plugins" / "__DwoCanvasRuntime"
        self.make_widget_user()
        code, out = self.forge("tool", "remove", "canvas")
        self.assertNotEqual(code, 0, out)
        self.assertIn("WBP_Shop.uasset", out)
        self.assertTrue(editor.exists() and runtime.exists(), "a refusal removes neither")
        code, out = self.forge("canvas-remove", "--force")
        self.assertEqual(code, 0, out)
        self.assertFalse(editor.exists() or runtime.exists(), out)
        self.assertIn("Plugins\\__DwoCanvasRuntime", out)

    def test_canvas_runtime_left_alone_is_still_removed(self):
        runtime = self.project / "Plugins" / "__DwoCanvasRuntime"
        write(runtime / "DwoCanvasRuntime.uplugin", "{}")
        write(runtime / ".dwookit-managed", "x")
        code, out = self.forge("canvas-remove")
        self.assertEqual(code, 0, out)
        self.assertFalse(runtime.exists())

    def test_uninstall_removes_both_canvas_plugins_and_the_runtime_entry(self):
        self.make_legacy_project()
        self.make_canvas()
        runtime = self.project / "Plugins" / "__DwoCanvasRuntime"
        write(runtime / "DwoCanvasRuntime.uplugin", "{}")
        write(runtime / ".dwookit-managed", "x")
        uproject = self.project / "Game.uproject"
        uproject.write_text(json.dumps({"FileVersion": 3, "EngineAssociation": "5.7", "Plugins": [
            {"Name": "DwoCanvasRuntime", "Enabled": True}, {"Name": "Paper2D", "Enabled": True}]}, indent="\t"), encoding="utf-8")
        code, out = self.forge("uninstall", "--plan-json")
        scan = json.loads(out[out.index("{"):])
        self.assertIn("Plugins\\__DwoCanvasRuntime", scan["Plugins"])
        self.assertIn("DwoCanvasRuntime", scan["Uproject"])
        code, out = self.forge("uninstall", "--delete-data")
        self.assertIn(code, (0, 3), out)
        self.assertFalse(runtime.exists(), out)
        self.assertFalse((self.project / "Plugins" / "__DwoCanvas").exists())
        self.assertEqual([p["Name"] for p in json.loads(uproject.read_text(encoding="utf-8-sig"))["Plugins"]], ["Paper2D"])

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

    @unittest.skipUnless(HAS_GIT, "git not installed")
    def test_a_renamed_project_folder_refreshes_the_connection(self):
        # Geosync (2026-12-11): the folder was GeoSync50 when connected; state.json kept the old root and exclude file,
        # so exclude entries went to a file that no longer existed and run records named the old project.
        subprocess.run(["git", "init", "-q", str(self.project)], check=True)
        old = self.tmp / "OldName"
        self.connect_fake(project="OldName", vcs="own", vcsRoot=str(old).replace("\\", "/"),
                          excludeFile=str(old / ".git" / "info" / "exclude"))
        code, out = self.forge("status")
        self.assertEqual(code, 0, out)
        self.assertIn("moved or was renamed", out)
        state = json.loads((self.project / "__dwookit" / "state.json").read_text(encoding="utf-8-sig"))
        self.assertEqual(state["project"], "Game")
        self.assertEqual(Path(state["vcsRoot"]).resolve(), self.project.resolve())
        self.assertIn("dwookit managed", (self.project / ".git" / "info" / "exclude").read_text(encoding="utf-8"))
        code, out = self.forge("status")
        self.assertNotIn("moved or was renamed", out, "refreshed once")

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

    def test_personal_pack_reaches_every_project_and_never_the_team_files(self):
        pack = self.tmp / "personal"
        code, out = self.forge("personal", "init")
        self.assertEqual(code, 0, out)
        self.assertFalse((self.project / "__dwookit").exists(), "the personal pack needs no project")
        write(pack / "instructions" / "my-rules.md", "# Mine\nReport in Korean.\n")
        write(pack / "hooks" / "guard.json", json.dumps({"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "python g.py"}]}]}}))
        write(pack / "hooks" / "guard" / "g.py", "pass\n")
        code, out = self.forge("personal")
        self.assertEqual(code, 0, out)
        self.assertIn("instruction  my-rules", out)
        self.assertIn("hook         guard (PreToolUse)", out)
        team = {"CLAUDE.md": "# team\n", ".claude/settings.json": "{}\n", "AGENTS.md": "# team agents\n"}
        for rel, text in team.items():
            write(self.project / rel, text)
        if HAS_GIT:
            subprocess.run(["git", "init", "-q", str(self.project)], check=True)
            self.git("add", "Game.uproject", *team)
            self.git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "base")
        self.connect_fake(vcs="git" if HAS_GIT else "none")
        packs = str(ROOT / "packs")                              # the built-in best-practice pack too
        code, out = self.forge("personal", DWOOKIT_PACKS=packs)
        self.assertIn("built-in pack best-practice: on", out)
        code, out = self.forge("agent", "use", "claude", "copilot", "codex", DWOOKIT_PACKS=packs)
        self.assertEqual(code, 0, out)
        claude = (self.project / "CLAUDE.local.md").read_text(encoding="utf-8")
        self.assertIn("@__dwookit/context/instructions/personal-my-rules.md", claude)
        self.assertIn("@__dwookit/context/instructions/best-practice-principles.md", claude)
        self.assertIn("PreToolUse", (self.project / ".claude" / "settings.local.json").read_text(encoding="utf-8"))
        self.assertTrue((self.project / ".claude" / "hooks" / "guard" / "g.py").exists())
        self.assertTrue((self.project / ".claude" / "hooks" / "dwookit-guard" / "guard.py").exists())
        self.assertTrue((self.project / ".github" / "instructions" / "dwookit-best-practice-principles.instructions.md").exists())
        self.assertIn("best-practice-principles.md", (self.project / ".codex" / "config.toml").read_text(encoding="utf-8"))
        self.assertIn("dwookit-guard", (self.project / ".codex" / "hooks.json").read_text(encoding="utf-8"))
        for rel, text in team.items():
            self.assertEqual((self.project / rel).read_text(encoding="utf-8"), text, rel)
        if HAS_GIT:
            self.assertEqual(self.git("status", "--porcelain", "--untracked-files=all"), "", "the personal copies stay hidden from git")
        code, out = self.forge("uninstall", "--delete-data", DWOOKIT_PACKS=packs)
        self.assertIn(code, (0, 3), out)
        for rel in (".claude/settings.local.json", ".claude/hooks", "CLAUDE.local.md", "__dwookit", ".codex",
                    ".github/instructions/dwookit-best-practice-principles.instructions.md"):
            self.assertFalse((self.project / rel).exists(), f"{rel} left behind\n{out}")
        for rel, text in team.items():
            self.assertEqual((self.project / rel).read_text(encoding="utf-8"), text, rel)
        self.assertTrue((pack / "instructions" / "my-rules.md").exists(), "the pack itself stays")

    def test_agent_use_takes_bare_agent_names(self):
        # FirstFPS regression: "agent use claude copilot codex gemini" ignored the names and said nothing (exit 0)
        self.connect_fake()
        code, out = self.forge("agent", "use", "gemini")
        self.assertEqual(code, 0, out)
        self.assertTrue((self.project / "GEMINI.md").exists(), out)
        code, out = self.forge("agent", "use", "claud")
        self.assertEqual(code, 1, out)
        self.assertIn("unknown 'claud'", out)
        code, out = self.forge("agent", "use")
        self.assertEqual(code, 1, out)
        self.assertIn("nothing to change", out)

    def tools(self):
        code, out = self.forge("tools", "--json")
        self.assertEqual(code, 0, out)
        doc = json.loads(out[out.index("{"):])
        return doc, {t["id"]: t for t in doc["tools"]}

    def test_tools_json_on_a_project_that_is_not_connected(self):
        doc, tools = self.tools()
        self.assertEqual(doc["schema"], "forge.tools/1")
        self.assertFalse(doc["project"]["connected"])
        self.assertEqual(list(tools), ["lens", "canvas", "convert", "assist", "bridge", "builder"])
        self.assertTrue(all(t["state"] == "none" for t in tools.values()))
        self.assertFalse((self.project / "__dwookit").exists(), "tools never writes into the project")
        self.assertIn("jenkins", doc["pc"])

    def test_assist_needs_your_own_blueprint_assist(self):
        # DwoAssist needs Blueprint Assist: install asks for its folder and refuses one built for another engine
        self.connect_fake()
        empty = self.tmp / "no-ba"
        empty.mkdir()
        code, out = self.forge("tool", "install", "assist", "--from", str(empty))
        self.assertNotEqual(code, 0)
        self.assertIn("--from", out)
        self.assertIn("has no BlueprintAssist.uplugin", out)
        old = self.tmp / "ba-old" / "BlueprintAssist"
        write(old / "BlueprintAssist.uplugin", json.dumps({"VersionName": "4.0.0", "EngineVersion": "5.3.0"}))
        code, out = self.forge("tool", "install", "assist", "--from", str(old.parent))
        self.assertNotEqual(code, 0)
        self.assertIn("built for UE 5.3.0", out, "a Blueprint Assist build for another engine is refused before anything is built")
        self.assertFalse((self.project / "Plugins" / "__BlueprintAssist").exists())
        self.assertFalse((self.project / "Plugins" / "__DwoAssist").exists())

    def test_assist_status_and_removal(self):
        assist, ba = self.project / "Plugins" / "__DwoAssist", self.project / "Plugins" / "__BlueprintAssist"
        write(assist / "DwoAssist.uplugin", "{}")
        write(assist / ".dwookit-managed", "x")
        write(ba / "BlueprintAssist.uplugin", json.dumps({"VersionName": "4.7.4", "EngineVersion": "5.7.0"}))
        write(ba / ".dwookit-managed", "x")
        _, tools = self.tools()
        self.connect_fake(tools={"assist": {"version": tools["assist"]["availableVersion"], "hash": tools["assist"]["availableHash"],
                                            "blueprintAssist": "4.7.4", "blueprintAssistAt": "dwookit"}})
        _, tools = self.tools()
        self.assertEqual(tools["assist"]["state"], "installed")
        self.assertEqual(tools["assist"]["detail"], "Blueprint Assist 4.7.4 (dwookit copy)")
        code, out = self.forge("tool", "remove", "dwoassist")
        self.assertEqual(code, 0, out)
        self.assertFalse(assist.exists())
        self.assertFalse(ba.exists(), "dwookit's copy of Blueprint Assist goes with it")
        _, tools = self.tools()
        self.assertEqual(tools["assist"]["state"], "none")
        # Blueprint Assist the project has of its own is never touched
        own = self.project / "Plugins" / "BlueprintAssist"
        write(own / "BlueprintAssist.uplugin", "{}")
        write(assist / "DwoAssist.uplugin", "{}")
        write(assist / ".dwookit-managed", "x")
        code, out = self.forge("tool", "remove", "assist")
        self.assertEqual(code, 0, out)
        self.assertTrue(own.exists())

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
        self.make_canvas(runtime=True)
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
            "    if ($f.Name -in 'Invoke-Logged', 'Stop-ProcessTree', 'Read-SharedText', 'Say') { . ([scriptblock]::Create($f.Extent.Text)) }\n"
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

    def test_convert_generate_makes_the_module_of_a_blueprint_only_project(self):
        # FirstFPS: a Blueprint-only project had nowhere to put the generated class
        uproject = self.project / "Game.uproject"
        uproject.write_text('{\n\t"FileVersion": 3,\n\t"EngineAssociation": "5.7",\n\t"Category": "",\n'
                            '\t"Plugins": [\n\t\t{\n\t\t\t"Name": "ModelingToolsEditorMode",\n\t\t\t"Enabled": true\n\t\t}\n\t]\n}\n',
                            encoding="utf-8-sig")
        names = ["New-GameModule", "Add-UprojectModule", "Write-ProjectText", "Get-NativeArg", "Say", "Fail"]
        body = ("$NativeDir = Join-Path $ForgeDir 'native'\n"
                "$u = [pscustomobject]@{ Path = '" + str(uproject) + "'; Name = 'Game'; Json = (Get-Content -Raw -Encoding UTF8 '" + str(uproject) + "' | ConvertFrom-Json) }\n"
                "Write-Output \"module=$(New-GameModule $u)\"")
        code, out = self.ps_functions(names, body)
        self.assertEqual(code, 0, out)
        self.assertIn("module=Game", out)
        src = self.project / "Source"
        for rel in ("Game.Target.cs", "GameEditor.Target.cs", "Game/Game.Build.cs", "Game/Game.h", "Game/Game.cpp"):
            self.assertTrue((src / rel).exists(), rel)
        self.assertIn("TargetType.Editor", (src / "GameEditor.Target.cs").read_text(encoding="utf-8"))
        self.assertIn('ExtraModuleNames.Add("Game")', (src / "Game.Target.cs").read_text(encoding="utf-8"))
        self.assertIn("IMPLEMENT_PRIMARY_GAME_MODULE(FDefaultGameModuleImpl, Game, \"Game\")",
                      (src / "Game/Game.cpp").read_text(encoding="utf-8"))
        raw = uproject.read_bytes()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"), "the .uproject keeps its BOM")
        text = uproject.read_text(encoding="utf-8-sig")
        doc = json.loads(text)
        self.assertEqual(doc["Modules"], [{"Name": "Game", "Type": "Runtime", "LoadingPhase": "Default"}])
        self.assertEqual([p["Name"] for p in doc["Plugins"]], ["ModelingToolsEditorMode"])
        self.assertIn('\t"Modules": [\n\t\t{\n\t\t\t"Name": "Game",', text, "the engine's formatting")
        backups = list((self.project / "__dwookit" / "native" / "backup").glob("*-module/Game.uproject"))
        self.assertEqual(len(backups), 1, "the .uproject is backed up first")
        # again: an existing module file and the Modules entry are kept, nothing is listed twice
        write(src / "Game" / "Game.Build.cs", "// mine\n")
        body2 = body.replace("Write-Output", "$null = New-GameModule $u; Write-Output")
        code, out = self.ps_functions(names, body2)
        self.assertEqual(code, 0, out)
        self.assertEqual(len(json.loads(uproject.read_text(encoding="utf-8-sig"))["Modules"]), 1)
        self.assertEqual((src / "Game" / "Game.Build.cs").read_text(encoding="utf-8"), "// mine\n")
        # an empty Modules list, an editor module only, no Plugins: the entry goes in and the file stays valid
        for start in ('{\n\t"FileVersion": 3,\n\t"Modules": []\n}', '{\n\t"FileVersion": 3,\n\t"EngineAssociation": "5.7"\n}',
                      '{\n\t"FileVersion": 3,\n\t"Modules": [\n\t\t{\n\t\t\t"Name": "Tools",\n\t\t\t"Type": "Editor"\n\t\t}\n\t]\n}'):
            uproject.write_text(start, encoding="utf-8")
            code, out = self.ps_functions(["Add-UprojectModule", "Write-ProjectText"],
                                          f"Add-UprojectModule '{uproject}' 'Game'")
            self.assertEqual(code, 0, out)
            mods = json.loads(uproject.read_text(encoding="utf-8"))["Modules"]
            self.assertIn({"Name": "Game", "Type": "Runtime", "LoadingPhase": "Default"}, mods, start)
        # a project name that cannot name a module asks for --module
        code, out = self.ps_functions(names, body.replace("Name = 'Game'", "Name = 'My-Game'"))
        self.assertNotEqual(code, 0, out)
        self.assertIn("--module", out)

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

    # ------------------------------------------------------------------ command line: launcher, help, play, verify, ...

    def launcher(self, *words, timeout=120):
        """The project's __dwookit.bat as a user runs it (cmd), connected to this dwookit through home.txt."""
        bat = self.project / "__dwookit.bat"
        if not bat.exists():
            shutil.copy(ROOT / "tools" / "project-launcher.bat", bat)
            write(self.project / "__dwookit" / "home.txt", str(ROOT))
        line = " ".join(f'"{w}"' if (" " in w or not w) else w for w in words)
        r = subprocess.run(f'cmd.exe /d /s /c ""{bat}" {line}"', capture_output=True, text=True, encoding="utf-8",
                           errors="replace", env=self.env(), timeout=timeout, cwd=str(self.project))
        return r.returncode, r.stdout + r.stderr

    def ps_functions(self, names, body, timeout=90):
        """Functions of dwookit.ps1 on their own (not its command switch), with the script variables they read."""
        script = write(self.tmp / "fn.ps1", (
            "$ErrorActionPreference = 'Stop'\n"
            f"$Project = '{self.project}'; $SystemDir = '{ROOT}'; $ForgeDir = Join-Path $Project '__dwookit'\n"
            "$DataDir = Join-Path $ForgeDir 'data'; $Command = 'test'; $Rest = @()\n"
            "$Utf8 = New-Object System.Text.UTF8Encoding($false)\n"
            "$ast = [Management.Automation.Language.Parser]::ParseFile('" + str(FORGE) + "', [ref]$null, [ref]$null)\n"
            "foreach ($f in $ast.FindAll({ $args[0] -is [Management.Automation.Language.FunctionDefinitionAst] }, $false)) {\n"
            "    if ($f.Name -in @(" + ", ".join(f"'{n}'" for n in names) + ")) { . ([scriptblock]::Create($f.Extent.Text)) }\n"
            "}\n" + body + "\n"))
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", env=self.env(), timeout=timeout)
        return r.returncode, r.stdout + r.stderr

    def busy_port(self):
        """A port held by a listener in this process (the dwookit window holding 47731, in small)."""
        import socket
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.bind(("127.0.0.1", 0))
        s.listen(1)
        self.addCleanup(s.close)
        return s, s.getsockname()[1]

    def test_help_lists_every_command_by_tool_from_the_catalog(self):
        # CM-2: __dwookit.bat help printed nothing; agents had no command-line help
        catalog = json.loads((ROOT / "tools" / "catalog.json").read_text(encoding="utf-8"))
        names = {c["command"] for c in catalog["commands"] if "runs" not in c}   # runs: the launcher sends it elsewhere
        params = FORGE.read_text(encoding="utf-8").split("[ValidateSet(", 1)[1].split(")]", 1)[0]
        accepted = set(re.findall(r"'([^']+)'", params)) - {"-h", "--help"}
        self.assertEqual(accepted - names, set(), "every command of dwookit.ps1 is in catalog.json commands")
        self.assertEqual(names - accepted, set(), "every command in the catalog exists")
        self.connect_fake()
        for word in ("help", "-h", "--help"):
            code, out = self.launcher(word)
            self.assertEqual(code, 0, out)
            for header in ("dwookit (project", "DwoLens (", "DwoConvert (", "DwoCanvas (", "DwoBuilder ("):
                self.assertIn(header, out, word)
            self.assertIn("sm-record [--port N]", out)
            self.assertIn("play [map] [--mode standalone|pie|package]", out)
            self.assertIn("play --modes [--json]", out)
        code, out = self.forge("help")   # straight to dwookit.ps1, on a project that is not connected
        self.assertEqual(code, 0, out)
        self.assertIn("canvas-import <file>", out)
        record = next(t for t in catalog["tools"] if t["id"] == "state-monitor-record")
        self.assertEqual((record["tool"], record.get("feature"), record["surface"]), ("lens", "live state", "명령줄 전용"))

    def test_launcher_keeps_arguments_with_equals_commas_and_spaces(self):
        # cmd's %1 splits at = and , (-StateMonitorPort=47740): the launcher hands the command line over as typed
        self.connect_fake()
        odd = self.project / "Content" / "UI" / "A=B,C"
        odd.mkdir(parents=True)
        spaced = self.project / "Content" / "UI" / "My Menus"
        spaced.mkdir(parents=True)
        code, out = self.launcher("bp", "add", "Content\\UI\\A=B,C", "/Game/UI/My Menus")
        self.assertEqual(code, 0, out)
        tracked = (self.project / "__dwookit" / "bp-track.txt").read_text(encoding="utf-8")
        self.assertIn("/Game/UI/A=B,C/", tracked)
        self.assertIn("/Game/UI/My Menus/", tracked)
        code, out = self.ps_functions(["Split-ArgText"], "$w = Split-ArgText 'play /Game/M -- -a=1,2 \"-T=x y\" \"\"'; $w | ForEach-Object { \"[$_]\" }")
        self.assertEqual(code, 0, out)
        self.assertEqual(out.split(), ["[play]", "[/Game/M]", "[--]", "[-a=1,2]", "[-T=x", "y]", "[]"])

    def test_play_passes_game_arguments_through(self):
        # SM-1: play took only a map
        code, out = self.ps_functions(["Get-PlayLaunch", "ConvertTo-GameArg"], (
            "$l = Get-PlayLaunch @('/Game/Maps/L_X', '--', '-geoareacreate=a,b', '-StateMonitorPort=47740', '-ResX=1920', "
            "'-Title=My Game', 'two words') 'C:\\P\\Game.uproject'\n"
            "Write-Output \"args=$($l.Arguments)\"; Write-Output \"port=$($l.Port)\"; Write-Output \"map=$($l.Map)\"\n"
            "$d = Get-PlayLaunch @() 'C:\\P\\Game.uproject'\n"
            "Write-Output \"default=$($d.Arguments) port=$($d.Port)\""))
        self.assertEqual(code, 0, out)
        args = next(l for l in out.splitlines() if l.startswith("args="))
        self.assertIn('"C:\\P\\Game.uproject" "/Game/Maps/L_X" -game -windowed', args)
        for part in ("-geoareacreate=a,b", "-StateMonitorPort=47740", "-ResX=1920", "-ResY=720", '-Title="My Game"', '"two words"'):
            self.assertIn(part, args)
        self.assertNotIn("-ResX=1280", args, "the caller's resolution wins")
        self.assertIn("port=47740", out)
        self.assertIn("map=/Game/Maps/L_X", out)
        self.assertIn('default="C:\\P\\Game.uproject" -game -windowed -ResX=1280 -ResY=720 -log port=47731', out)

    def test_play_modes_build_the_launch_for_standalone_pie_and_package(self):
        # play ran only the editor with -game; standalone, PIE and the packaged game in each configuration now
        body = (
            "foreach ($w in @(@('--mode', 'pie', '/Game/M', '--', '-StateMonitorPort=47740'), "
            "@('--config', 'DebugGame', '--build'), @('--mode', 'package', '--config', 'shipping'), "
            "@('--mode', 'package', '--config', 'Shipping', '-StateMonitorLive=0'), @('--mode', 'Package'))) {\n"
            "  $l = Get-PlayLaunch $w 'C:\\P\\Game.uproject' 'C:\\P\\__dwookit\\play\\pie.py'\n"
            "  Write-Output \"[$($l.Mode)|$($l.Config)|$($l.Build)|$($l.Map)|$($l.Arguments)]\"\n"
            "}")
        code, out = self.ps_functions(["Get-PlayLaunch", "ConvertTo-GameArg"], body)
        self.assertEqual(code, 0, out)
        lines = [l for l in out.splitlines() if l.startswith("[")]
        pie, debuggame, shipping, live_off, upper = lines
        self.assertTrue(pie.startswith("[pie|Development|False|/Game/M|"), pie)
        self.assertIn('"C:\\P\\Game.uproject" "/Game/M" -EnablePlugins=PythonScriptPlugin -ExecutePythonScript="C:\\P\\__dwookit\\play\\pie.py"', pie)
        self.assertIn("-StateMonitorPort=47740", pie)
        self.assertNotIn("-game", pie, "PIE runs in the editor")
        self.assertNotIn("-ResX", pie)
        self.assertTrue(debuggame.startswith("[standalone|DebugGame|True||"), debuggame)
        self.assertIn("-game -windowed -ResX=1280 -ResY=720 -log", debuggame)
        self.assertTrue(shipping.startswith("[package|Shipping|False||-windowed"), "the packaged game gets no .uproject: " + shipping)
        self.assertIn("-StateMonitorLive=1", shipping, "Shipping connects only when asked")
        self.assertNotIn("-StateMonitorLive=1", live_off, "the caller's choice wins")
        self.assertTrue(upper.startswith("[package|Development|"), upper)

    def test_play_finds_the_newest_packaged_game_and_says_why_it_would_not_reach_the_state_monitor(self):
        self.connect_fake()
        write(self.project / "Source" / "Game.Target.cs", "")
        write(self.project / "Source" / "GameEditor.Target.cs", "")
        write(self.project / "Source" / "GameServer.Target.cs", "")
        old = write(self.project / "Packaged" / "Windows" / "Game" / "Binaries" / "Win64" / "Game.exe", "old")
        staged = write(self.project / "Saved" / "StagedBuilds" / "Windows" / "Game" / "Binaries" / "Win64" / "Game.exe", "staged")
        archived = write(self.project / "Packaged" / "Windows" / "Game" / "Binaries" / "Win64" / "Game-Win64-Shipping.exe", "ship")
        write(self.project / "Packaged" / "Windows" / "Game" / "Binaries" / "Win64" / "GameServer.exe", "server")
        write(self.project / "Packaged" / "Windows" / "Engine" / "Binaries" / "Win64" / "CrashReportClient.exe", "engine")
        now = time.time()
        os.utime(old, (now - 7200, now - 7200))
        os.utime(staged, (now - 60, now - 60))
        os.utime(archived, (now - 60, now - 60))
        names = ["Find-PackagedGame", "Get-PackageRoots", "Get-GameTargetNames", "Get-Config", "Get-ConfigValue", "Get-PlayStateMonitor",
                 "Find-StateMonitor", "Get-InstalledStateMonitor", "Test-RuntimeMode"]
        prelude = ("$SmDest = Join-Path $Project 'Plugins\\__DwoStateMonitor'; $SmLegacyDest = Join-Path $Project 'Plugins\\__StateMonitor'\n"
                   "$u = [pscustomobject]@{ Name = 'Game'; IsCode = $true; Json = [pscustomobject]@{ Plugins = @() } }\n")
        body = prelude + (
            "foreach ($c in 'Development', 'Shipping', 'DebugGame') { $e = Find-PackagedGame $u $c; Write-Output \"$c=$(if ($e) { $e.FullName.Substring($Project.Length + 1) })\" }\n"
            "Write-Output \"sm=$((Get-PlayStateMonitor $u 'package' $null).State)\"\n")
        code, out = self.ps_functions(names, body)
        self.assertEqual(code, 0, out)
        self.assertIn("Development=Saved\\StagedBuilds\\Windows\\Game\\Binaries\\Win64\\Game.exe", out, "the newest build, not the old archive")
        self.assertIn("Shipping=Packaged\\Windows\\Game\\Binaries\\Win64\\Game-Win64-Shipping.exe", out)
        self.assertIn("DebugGame=\n", out.replace("\r", "") + "\n")
        self.assertIn("sm=none", out)
        # editor-only install: packaged games get nothing; runtime install older than the package: fine; newer: stale
        uplugin = write(self.project / "Plugins" / "__DwoStateMonitor" / "DwoStateMonitor.uplugin",
                        json.dumps({"Modules": [{"Name": "DwoStateMonitor", "TargetAllowList": ["Editor"]}]}))
        body = prelude + ("$exe = Find-PackagedGame $u 'Shipping'\n"
                          "Write-Output \"pkg=$((Get-PlayStateMonitor $u 'package' $exe).State) pie=$((Get-PlayStateMonitor $u 'pie' $null).State)\"\n")
        code, out = self.ps_functions(names, body)
        self.assertIn("pkg=editor-only pie=ok", out)
        write(uplugin, json.dumps({"Modules": [{"Name": "DwoStateMonitor"}]}))
        os.utime(uplugin, (now - 3600, now - 3600))
        code, out = self.ps_functions(names, body)
        self.assertIn("pkg=ok", out)
        os.utime(uplugin, (now, now))
        code, out = self.ps_functions(names, body)
        self.assertIn("pkg=stale", out, "a package older than the runtime install may not contain it")
        # Blueprint-only: the package has it only when the .uproject lists it
        os.utime(uplugin, (now - 3600, now - 3600))
        code, out = self.ps_functions(names, body.replace("IsCode = $true", "IsCode = $false"))
        self.assertIn("pkg=not-declared", out)
        code, out = self.ps_functions(names, body.replace("IsCode = $true", "IsCode = $false").replace(
            "Plugins = @()", "Plugins = @([pscustomobject]@{ Name = 'DwoStateMonitor'; Enabled = $true })"))
        self.assertIn("pkg=ok", out)

    def test_play_refuses_modes_it_cannot_start_and_says_what_to_do(self):
        self.connect_fake()
        for words, expected in (
                (("--mode", "vr"), "Unknown play mode 'vr'"),
                (("--mode", "pie", "--config", "Shipping"), "--mode pie runs in Development, DebugGame, Debug"),
                (("--mode", "package", "--config", "Shipping"), "Make one: __dwookit.bat package --config Shipping")):
            code, out = self.launcher("play", *words)
            self.assertNotEqual(code, 0, out)
            self.assertIn(expected, out)
        code, out = self.launcher("play", "--modes", "--json")
        self.assertEqual(code, 0, out)
        modes = json.loads(out[out.index("{"):])
        self.assertEqual(modes["schema"], "dwookit.play-modes/1")
        self.assertEqual([(m["mode"], m["config"]) for m in modes["modes"]],
                         [("standalone", "Development"), ("standalone", "DebugGame"), ("standalone", "Debug"),
                          ("pie", "Development"), ("pie", "DebugGame"), ("pie", "Debug"),
                          ("package", "Development"), ("package", "DebugGame"), ("package", "Shipping")])
        package = next(m for m in modes["modes"] if m["mode"] == "package")
        self.assertEqual((package["available"], package["reason"]), (False, "not-packaged"))

    def test_runtime_state_monitor_note_does_not_ask_cpp_projects_to_edit_build_cs(self):
        # Geosync (2026-12-10): a C++ project's package contained DwoStateMonitor with no Build.cs entry
        code, out = self.ps_functions(["Write-RuntimeStateMonitorNote", "Say"],
                                      "Write-RuntimeStateMonitorNote ([pscustomobject]@{ IsCode = $true }); Write-Output '--'\n"
                                      "Write-RuntimeStateMonitorNote ([pscustomobject]@{ IsCode = $false })")
        self.assertEqual(code, 0, out)
        cpp, bp = out.split("--", 1)
        self.assertNotIn("Build.cs", cpp)
        self.assertIn("no project file needs editing", cpp)
        self.assertIn('{"Name": "DwoStateMonitor", "Enabled": true}', bp)

    def test_play_and_sm_record_say_who_holds_the_state_monitor_port(self):
        # SM-2: the window keeps 47731 open; a game started later streams there and a headless agent gets nothing
        _, port = self.busy_port()
        code, out = self.ps_functions(["Get-PortHolder", "Write-StateMonitorPort", "Say"], f"Write-StateMonitorPort {port}")
        self.assertEqual(code, 0, out)
        self.assertIn(f"127.0.0.1:{port} is held by python", out)
        self.assertIn(f"(pid {os.getpid()})", out)
        self.assertIn("sm-record --port 47740", out)
        self.assertIn("-StateMonitorPort=47740", out)
        self.connect_fake()
        code, out = self.launcher("sm-record")
        self.assertNotEqual(code, 0)
        self.assertIn("tool install lens", out, "without DwoStateMonitor it only says how to install it")
        write(self.project / "Plugins" / "__DwoStateMonitor" / "DwoStateMonitor.uplugin", "{}")
        out_file = self.tmp / "rec dir" / "x.jsonl"
        code, out = self.launcher("sm-record", "--port", str(port), "--out", str(out_file), "--seconds", "1", "--wait", "1")
        self.assertEqual(code, 3, out)
        self.assertIn(f"is held by python", out)
        self.assertIn(f"pid {os.getpid()}", out)
        self.assertIn("--port 47740", out)
        self.assertIn("-StateMonitorPort=47740", out)

    def test_sm_record_writes_what_a_game_streams(self):
        # SM-1: recording the state monitor without the window (the window's 녹화 열기 reads the same file)
        import socket
        import threading
        import time
        self.connect_fake()
        write(self.project / "Plugins" / "__DwoStateMonitor" / "DwoStateMonitor.uplugin", "{}")
        probe = socket.socket(); probe.bind(("127.0.0.1", 0)); port = probe.getsockname()[1]; probe.close()
        received = []

        def game():
            for _ in range(200):
                try:
                    c = socket.create_connection(("127.0.0.1", port), timeout=1)
                    break
                except OSError:
                    time.sleep(0.1)
            else:
                return
            c.sendall(b'{"t":"hello","v":1,"project":"Game","world":"L_X","netMode":"Standalone","pid":1}\n'
                      b'{"t":"snap","id":"GameMode","kind":"object","value":{"a":1}}\nnot json\n')
            c.settimeout(5)
            received.append(c.recv(4096))
            c.sendall(b'{"t":"snap","id":"PC0","kind":"object","value":{"b":2}}\n')
            time.sleep(0.3)
            c.close()

        t = threading.Thread(target=game)
        t.start()
        code, out = self.launcher("sm-record", "--port", str(port), "--seconds", "0", "--wait", "30")
        t.join(10)
        self.assertEqual(code, 0, out)
        self.assertIn(b'"t": "auto"', received[0], "auto-observe is turned on")
        files = list((self.project / "__dwookit" / "data" / "statemonitor").glob("state-*.jsonl"))
        self.assertEqual(len(files), 1, out)
        lines = [json.loads(l) for l in files[0].read_text(encoding="utf-8").splitlines()]
        self.assertEqual([m["t"] for m in lines], ["hello", "snap", "snap"])
        self.assertTrue(all("rt" in m for m in lines))
        self.assertIn("3 message(s)", out)
        self.assertIn("2 source(s)", out)
        self.assertIn("1 unreadable", out)

    def make_test_sources(self):
        write(self.project / "Source" / "Game" / "Private" / "Tests" / "GameTests.cpp",
              'IMPLEMENT_SIMPLE_AUTOMATION_TEST(FA, "Game.Mgrs.UtmMatchesReference",\n    EAutomationTestFlags::EditorContext);\n'
              'IMPLEMENT_CUSTOM_SIMPLE_AUTOMATION_TEST(FB, FBase, "Game.Fix.Net", 0)\n'
              '// IMPLEMENT_SIMPLE_AUTOMATION_TEST(FOld, "Hidden.Old", 0)\n'
              'BEGIN_DEFINE_SPEC(\n    FSpec,\n    "Other.Spec",\n    0)\nEND_DEFINE_SPEC(FSpec)\n')
        write(self.project / "Source" / "Game" / "Private" / "Tests" / "Complex.h", 'IMPLEMENT_COMPLEX_AUTOMATION_TEST(FC, TEXT("Project.Complex"), 0)\n')
        write(self.project / "Plugins" / "Mine" / "Mine.uplugin", "{}")
        write(self.project / "Plugins" / "Mine" / "Source" / "Mine" / "MineTests.cpp", 'DEFINE_SPEC(FM, "Mine.Unit.A", 0)\n')
        write(self.project / "Plugins" / "Cesium" / "Cesium.uplugin", json.dumps({"MarketplaceURL": "com.epicgames.launcher://x"}))
        write(self.project / "Plugins" / "Cesium" / "Source" / "C" / "T.cpp", 'IMPLEMENT_SIMPLE_AUTOMATION_TEST(F, "Cesium.Unit.X", 0)\n')
        write(self.project / "Plugins" / "__DwoCanvas" / "DwoCanvas.uplugin", "{}")
        write(self.project / "Plugins" / "__DwoCanvas" / "Source" / "D" / "T.cpp", 'IMPLEMENT_SIMPLE_AUTOMATION_TEST(F, "DwoCanvas.X", 0)\n')

    def test_verify_runs_the_projects_own_tests(self):
        # LN-1: verify ran "Project." only and passed while the project's "GeoSync50.*" tests never ran
        self.make_test_sources()
        run = self.tmp / "verify-20260101-000000"
        run.mkdir()
        body = ("$v = [pscustomobject]@{{ automationFilters = @('Project.') {extra} }}\n"
                f"$f = Get-AutomationFilters @('Project.', 'StateMonitor.') $v '{run}'\n"
                "Write-Output \"filters=$($f -join '+')\"")
        code, out = self.ps_functions(["Get-AutomationFilters", "Get-ConfigValue", "Say"], body.format(extra=""))
        self.assertEqual(code, 0, out)
        self.assertIn("filters=Project.+StateMonitor.+Game.+Other.+Mine.", out)
        self.assertIn("added filter 'Game.' (2 test(s) in Source/Game, e.g. Game.Mgrs.UtmMatchesReference)", out)
        self.assertIn("added filter 'Mine.' (1 test(s) in Plugins/Mine", out)
        doc = json.loads((run / "automation-filters.json").read_text(encoding="utf-8"))
        self.assertEqual(doc["discovered"], 5, "Hidden.Old is commented out; Cesium and dwookit's own plugins are not the project's")
        self.assertEqual(sorted(p["reason"] for p in doc["skippedPlugins"]), ["dwookit", "marketplace"])
        # recorded in verify.json
        r = subprocess.run([sys.executable, str(ROOT / "tools" / "lens_verify.py"), "verify", "--run", str(run)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        verify = json.loads((run / "out" / "verify.json").read_text(encoding="utf-8"))
        self.assertEqual(verify["automationFilters"], ["Project.", "StateMonitor.", "Game.", "Other.", "Mine."])
        self.assertEqual(verify["discoveredTests"], 5)
        v3 = next(s for s in verify["steps"] if s["id"] == "V3")
        self.assertEqual(v3["discoveredTests"], 5)
        # verify.autoProjectTests = false: the configured filters only, and the tests they miss are named
        code, out = self.ps_functions(["Get-AutomationFilters", "Get-ConfigValue", "Say"], body.format(extra="; autoProjectTests = $false"))
        self.assertEqual(code, 0, out)
        self.assertIn("filters=Project.+StateMonitor.", out)
        self.assertNotIn("Game.+", out)
        self.assertIn("WARNING 4 test(s) of the project match no filter and will not run (verify.autoProjectTests is off)", out)
        self.assertIn("Game.Mgrs.UtmMatchesReference", out)

    def test_compile_lists_each_warning_in_compile_json_and_sarif(self):
        # BD-1: compile counted 2 warnings, compile.json and results.sarif listed none (they were only in the raw log)
        run = self.tmp / "runs" / "compile-20260101-000000"
        h = "C:\\P\\Source\\Game\\Public\\AreaSubsystem.h"
        warn = (f"{h}(46,7): warning C4263: 'void UArea::Rename(const FString &)': member function does not override any base class virtual member function\n"
                f"{h}(30,21): warning C4264: 'bool UObject::Rename(const TCHAR *,UObject *,ERenameFlags)': no override available; function is hidden\n"
                "C:\\UE\\Object.h(701,31): note: see declaration of 'UObject::Rename'\n")
        write(run / "raw" / "compile.log", "[1/3] Compile [x64] A.cpp\n" + warn + "[2/3] Compile [x64] B.cpp\n" + warn + "Result: Succeeded\n")
        write(run / "raw" / "compile-meta.json", json.dumps({"exitCode": 0, "target": "GameEditor"}))
        for args in (["lens_build.py", "compile", "--run", str(run)], ["lens_export.py", "--run", str(run)]):
            if args[0] == "lens_export.py":
                write(run / "run.json", json.dumps({"line": "compile", "final": "warn", "stations": [{"id": "B1", "verdict": "warn"}]}))
            r = subprocess.run([sys.executable, str(ROOT / "tools" / args[0]), *args[1:]], capture_output=True, text=True,
                               encoding="utf-8", errors="replace")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        compiled = json.loads((run / "out" / "compile.json").read_text(encoding="utf-8"))
        self.assertEqual(compiled["verdict"], "warn")
        self.assertEqual(compiled["warnings"], 2, "a header's warnings repeat once per file that includes it")
        self.assertEqual([(w["code"], w["line"]) for w in compiled["warningList"]], [("C4263", 46), ("C4264", 30)])
        self.assertEqual(compiled["warningList"][0]["file"], h)
        results = json.loads((run / "out" / "results.sarif").read_text(encoding="utf-8"))["runs"][0]["results"]
        self.assertEqual([(r["ruleId"], r["level"], r["locations"][0]["physicalLocation"]["region"]["startLine"]) for r in results],
                         [("compile/C4263", "warning", 46), ("compile/C4264", "warning", 30)])
        self.assertIn("Rename", results[0]["message"]["text"])

    def test_bp_add_takes_a_game_folder_and_explains_git_bash_paths(self):
        # LN-7: "bp add /Game/UI/AreaEditor" (a folder) said "No asset at"; Git Bash rewrites /Game/... before cmd sees it
        self.connect_fake()
        (self.project / "Content" / "UI" / "AreaEditor").mkdir(parents=True)
        write(self.project / "Content" / "UI" / "WBP_Main.uasset", "x")
        code, out = self.forge("bp", "add", "/Game/UI/AreaEditor", "/Game/UI/WBP_Main")
        self.assertEqual(code, 0, out)
        tracked = (self.project / "__dwookit" / "bp-track.txt").read_text(encoding="utf-8").splitlines()
        self.assertIn("/Game/UI/AreaEditor/", tracked)
        self.assertIn("/Game/UI/WBP_Main", tracked)
        code, out = self.forge("bp", "add", "C:/Program Files/Git/Game/UI/AreaEditor")
        self.assertNotEqual(code, 0)
        self.assertIn("/Game/UI/AreaEditor rewritten by Git Bash", out)
        self.assertIn("MSYS_NO_PATHCONV=1", out)
        code, out = self.forge("bp", "add", "/Game/UI/Missing")
        self.assertNotEqual(code, 0)
        self.assertIn("No asset or folder at /Game/UI/Missing", out)

    def test_canvas_import_tells_its_errors_from_unreals(self):
        # CV-12: the report said 0 errors, 1 warning; the line said "exit code 1 (errors)" (a Widget Blueprint failed to compile)
        log = ("[2026.12.09-10.00.00:000][  0]LogInit: Display: Engine is initialized.\n"
               "[2026.12.09-10.00.01:000][  0]LogBlueprint: Error: [Compiler] WBP_Area: Variable node X has no type\n"
               "[2026.12.09-10.00.01:000][  0]LogBlueprint: Error: [Compiler] WBP_Area: Variable node X has no type\n"
               "LogTemp: Display: Error: 0 (not an error line)\n")
        write(self.tmp / "engine.log", log)
        body = ("$log = [IO.File]::ReadAllText('" + str(self.tmp / "engine.log") + "')\n"
                "$a = Get-CanvasImportOutcome 1 @('DwoCanvas import - 0 error(s), 1 warning(s)', 'Widgets: 1 created') $log\n"
                "Write-Output \"A outside=$($a.Outside) text=$($a.Text)\"; $a.UnrealErrors | ForEach-Object { Write-Output \"A line=$_\" }\n"
                "$b = Get-CanvasImportOutcome 1 @('DwoCanvas import - 2 error(s), 0 warning(s)') $log\n"
                "Write-Output \"B outside=$($b.Outside) text=$($b.Text)\"\n"
                "$c = Get-CanvasImportOutcome 0 @('DwoCanvas import - 0 error(s), 0 warning(s)') ''\n"
                "Write-Output \"C text=$($c.Text)\"\n"
                "$d = Get-CanvasImportOutcome 1 $null ''\n"
                "Write-Output \"D text=$($d.Text)\"")
        code, out = self.ps_functions(["Get-CanvasImportOutcome"], body)
        self.assertEqual(code, 0, out)
        self.assertIn("A outside=True text=the DwoCanvas report has 0 errors and 1 warning(s); the errors are Unreal's, outside the report", out)
        self.assertEqual([l for l in out.splitlines() if l.startswith("A line=")],
                         ["A line=LogBlueprint: Error: [Compiler] WBP_Area: Variable node X has no type"])
        self.assertIn("B outside=False text=2 error(s) in the DwoCanvas report", out)
        self.assertIn("C text=no errors", out)
        self.assertIn("D text=errors; no DwoCanvas report to say which", out)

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

"""DwoBridge: an MCP server that lets coding agents (Claude Code, Copilot, Codex, Gemini CLI) ask dwookit about a
connected Unreal project (docs/DWOBRIDGE.md).

The server speaks MCP over stdio (JSON-RPC 2.0, one message per line). It answers from dwookit's result files, so it
works with the Unreal Editor closed, and passes the editor tools to the DwoBridge editor plugin (Plugins/__DwoBridge)
over HTTP on 127.0.0.1: the port and the editor session's token are in __dwookit/data/bridge/endpoint.json, written
by the plugin when the editor starts and removed when it closes.

    python bridge_mcp.py serve      --project <dir>    the MCP server (agents start it: __dwookit.bat bridge serve)
    python bridge_mcp.py status     --project <dir> [--json]
    python bridge_mcp.py register   claude|show --project <dir>
    python bridge_mcp.py unregister [claude] --project <dir>
    python bridge_mcp.py allow      edit on|off --project <dir>   (only the user: the window or the command line)
    python bridge_mcp.py on|off     --project <dir>   turn DwoBridge on or off without removing it: off, the server lists
                                    no tools (agents stay registered, it costs them nothing) and the editor plugin stops
                                    answering and takes its endpoint.json away, within a second, while the editor runs

MCP tools (read only; each answer is capped at MAX_TEXT characters):
    dwookit_status                  connection, installed tools, DwoLens export freshness, the editor, what to read first
    bp_find, bp_context, bp_refs    DwoLens's Blueprint queries (`ctx find|bp|refs`), listed only when DwoLens is
                                    installed: DwoBridge runs that command and reads its output (CLAUDE.md 2-4)
    editor_state, asset_find, asset_info, level_actors, object_get, log_tail
                                    the open Unreal Editor, through the plugin (listed when the plugin is installed;
                                    with the editor closed they say so)
    object_set, actor_spawn, actor_delete, bp_compile, pie_start, pie_stop, undo, save
                                    change the open editor: listed only while the user allows editing
                                    (bridge.json "allow": {"edit": true}; the plugin checks it again). Each change is
                                    one undoable transaction, nothing is saved except by save. When the allowed set
                                    changes, the next answer is preceded by notifications/tools/list_changed.

Files: __dwookit/bridge.json (registrations, allowed levels), __dwookit/data/bridge/calls.jsonl (every call: time,
tool, arguments, result size, error, the packages an edit changed). Registering uses the agent's own command and its per-user settings, never a project file:
Claude Code `claude mcp add --scope local` (~/.claude.json, this project only). The other agents get the settings to
paste (register show).

Standard library only; the only connection is to 127.0.0.1 (the editor plugin).
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

SYSTEM = Path(__file__).resolve().parent.parent
SERVER_NAME = "dwookit"
PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")   # newest first
MAX_TEXT = 8000
CALL_LOG_KEEP = 1000
AGENT_NAMES = {"claude": "Claude Code", "copilot": "GitHub Copilot", "codex": "Codex", "gemini": "Gemini CLI"}
INSTRUCTIONS = (
    "dwookit tools for this Unreal project. They answer from dwookit's result files (cheap, editor not needed). "
    "Call dwookit_status first; for Blueprints use bp_find, then bp_context, then bp_refs before opening any "
    "exported file. The editor_* , asset_*, level_actors, object_get and log_tail tools read the open Unreal Editor "
    "(only when the question is about its current state). Editing tools appear only when the user allows editing: "
    "change only what the user asked for, never save unless asked; each change can be undone with undo."
)


def version() -> str:
    f = SYSTEM / "VERSION"
    return f.read_text(encoding="utf-8").strip() if f.exists() else "dev"


def now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


# ------------------------------------------------------------------------------------------------ project

class Project:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.forge = self.root / "__dwookit"

    def state(self) -> dict:
        return load_json(self.forge / "state.json")

    def tools(self) -> list[str]:
        t = self.state().get("tools") or {}
        return sorted(k for k, v in t.items() if v) if isinstance(t, dict) else []

    def installed(self) -> bool:
        return "bridge" in self.tools()

    def has_lens(self) -> bool:
        return "lens" in self.tools()

    def has_plugin(self) -> bool:
        return (self.root / "Plugins" / "__DwoBridge" / "DwoBridge.uplugin").exists()

    def endpoint(self) -> dict:
        return load_json(self.forge / "data" / "bridge" / "endpoint.json")

    def settings(self) -> dict:
        return load_json(self.forge / "bridge.json")

    def save_settings(self, s: dict):
        self.forge.mkdir(parents=True, exist_ok=True)
        (self.forge / "bridge.json").write_text(json.dumps(s, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def enabled(self) -> bool:
        """bridge.json "enabled": false is off (bridge off, the window); missing is on."""
        return self.settings().get("enabled") is not False

    def set_enabled(self, on: bool):
        s = self.settings()
        s["enabled"] = bool(on)
        self.save_settings(s)

    def allowed(self, level: str) -> bool:
        """read is always on; edit and python only when the user turned them on (bridge.json "allow")."""
        if level == "read":
            return True
        allow = self.settings().get("allow")
        return bool(isinstance(allow, dict) and allow.get(level) is True)

    def set_allowed(self, level: str, on: bool):
        s = self.settings()
        allow = s.get("allow") if isinstance(s.get("allow"), dict) else {}
        allow[level] = bool(on)
        s["allow"] = allow
        self.save_settings(s)

    def launcher(self) -> Path:
        return self.root / "__dwookit.bat"

    def targets(self) -> list[str]:
        t = load_json(self.forge / "agent.json").get("targets")
        return [x for x in t if x in AGENT_NAMES] if isinstance(t, list) else ["claude", "copilot"]

    def log_call(self, tool: str, args: dict, text: str, error: bool, ms: int, changed: list | None = None,
                 via: str = "mcp"):
        d = self.forge / "data" / "bridge"
        try:
            d.mkdir(parents=True, exist_ok=True)
            f = d / "calls.jsonl"
            short = {k: (v[:120] if isinstance(v, str) else v) for k, v in (args or {}).items()}
            with f.open("a", encoding="utf-8", newline="\n") as out:
                entry = {"at": now_utc(), "tool": tool, "args": short, "chars": len(text), "error": error, "ms": ms}
                if changed:
                    entry["changed"] = changed[:50]
                if via != "mcp":
                    entry["via"] = via                     # a person or script: dwo, or Dwo in the editor console
                out.write(json.dumps(entry, ensure_ascii=False) + "\n")
            if f.stat().st_size > 400_000:                                    # keep the last CALL_LOG_KEEP calls
                lines = f.read_text(encoding="utf-8").splitlines()[-CALL_LOG_KEEP:]
                f.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
        except OSError:
            pass

    def calls(self, n: int = 20) -> list[dict]:
        f = self.forge / "data" / "bridge" / "calls.jsonl"
        if not f.exists():
            return []
        out = []
        for line in f.read_text(encoding="utf-8").splitlines()[-n:]:
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
        return out


def cap(text: str) -> str:
    if len(text) <= MAX_TEXT:
        return text
    return text[:MAX_TEXT] + f"\n... ({len(text) - MAX_TEXT} more characters cut: ask a narrower question)"


# ------------------------------------------------------------------------------------------------ tools

def run_ctx(p: Project, *args: str) -> tuple[str, bool]:
    """DwoLens's `ctx` command (tools/lens_ctx.py), the same the agents run as __dwookit.bat ctx."""
    root = p.forge / "blueprints"
    if not (root / "facts.json").exists():
        return ("No Blueprint export yet. The user tracks Blueprints with `__dwookit.bat bp add <path>` and exports "
                "them with `__dwookit.bat bp export` (Unreal Editor closed).", True)
    cmd = [sys.executable, str(SYSTEM / "tools" / "lens_ctx.py"), "--root", str(root), "--project", str(p.root), *args]
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=120, cwd=p.root, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as e:
        return f"ctx failed: {e}", True
    out = r.stdout.decode("utf-8", errors="replace").strip()
    err = r.stderr.decode("utf-8", errors="replace").strip()
    if r.returncode != 0:
        return (err or out or f"ctx exited with {r.returncode}")[-2000:], True
    return out or "(no result)", False


def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, pid)              # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = k.GetExitCodeProcess(h, ctypes.byref(code))
        k.CloseHandle(h)
        return bool(ok) and code.value == 259              # STILL_ACTIVE
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


NO_EDITOR = ("The Unreal Editor is not running with this project. The user opens it (DwoBridge starts with it); "
             "until then only dwookit_status and the bp_* tools answer.")


def editor_state_line(p: Project) -> str:
    if not p.enabled():
        return "DwoBridge: off for this project (the user turns it on: dwookit window or __dwookit.bat bridge on)."
    if not p.has_plugin():
        return "Unreal Editor tools: the DwoBridge plugin is not installed (__dwookit.bat tool update bridge)."
    ep = p.endpoint()
    if ep.get("refused"):
        return f"Unreal Editor tools: off in this editor session: {ep['refused']}"
    if not ep or not pid_alive(int(ep.get("pid") or 0)):
        return "Unreal Editor: not running (editor tools answer once the user opens it)."
    return f"Unreal Editor: running (UE {ep.get('engine', '?')}, pid {ep.get('pid')}); editor tools available."


OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # 127.0.0.1 never goes through a proxy
EDITOR_TIMEOUT = 30


def editor_call(p: Project, tool: str, args: dict) -> tuple[dict | None, str]:
    """(result, "") or (None, why): one call to the plugin."""
    if not p.has_plugin():
        return None, "The DwoBridge editor plugin is not installed in this project: the user runs __dwookit.bat tool update bridge."
    ep = p.endpoint()
    if ep.get("refused"):
        return None, f"DwoBridge is off in this editor session: {ep['refused']}"
    if not ep or not pid_alive(int(ep.get("pid") or 0)):
        return None, NO_EDITOR
    url = f"http://127.0.0.1:{int(ep['port'])}{ep.get('path') or '/dwookit/bridge/v1/call'}"
    body = json.dumps({"tool": tool, "args": args or {}}, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=body, method="POST", headers={
        "Content-Type": "application/json", "X-Dwookit-Token": str(ep.get("token") or "")})
    try:
        with OPENER.open(req, timeout=EDITOR_TIMEOUT) as r:
            reply = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read().decode("utf-8")).get("error") or str(e)
        except ValueError:
            msg = str(e)
        return None, f"The editor refused the call ({e.code}): {msg}"
    except (TimeoutError, OSError) as e:
        if "timed out" in str(e) or isinstance(e, TimeoutError):
            return None, (f"The Unreal Editor did not answer in {EDITOR_TIMEOUT} s: it is busy (loading, compiling, "
                          "a dialog open, or Play stopped at a Blueprint breakpoint). Try again when it is idle.")
        return None, "The Unreal Editor is not answering (closed, or still starting). " + NO_EDITOR
    except ValueError:
        return None, "The editor's answer was not JSON."
    if not reply.get("ok"):
        return None, str(reply.get("error") or "the editor tool failed")
    return reply.get("result") or {}, ""


LOG_SINCE: dict[str, int] = {}       # project -> last log line number this server returned (log_tail "since last call")


def run_editor(tool: str):
    def run(p: Project, args: dict) -> tuple[str, bool]:
        args = dict(args or {})
        key = str(p.root)
        if tool == "log_tail" and "since" not in args:
            args["since"] = LOG_SINCE.get(key, 0)
        result, error = editor_call(p, tool, args)
        if result is None:
            return error, True
        if tool == "log_tail":
            LOG_SINCE[key] = int(result.get("last") or 0)
            lines = result.get("lines") or []
            text = "\n".join(lines) if lines else "(no new lines)"
            text += f"\n[last line number {result.get('last')}; the next log_tail returns only newer lines"
            text += f"; {result['note']}]" if result.get("note") else "]"
            return text, False
        changed = [str(c) for c in result.get("changed") or []]
        if tool == "asset_info" and p.has_lens():      # DwoLens's export of a Blueprint, the cheaper read
            path = str(result.get("path") or "")
            md = p.forge / "blueprints" / path.lstrip("/") / (path.rsplit("/", 1)[-1] + ".md")
            if md.exists():
                result["dwookitExport"] = md.relative_to(p.root).as_posix()
        return json.dumps(result, ensure_ascii=False, separators=(",", ":")), False, changed
    return run


def tool_status(p: Project, args: dict) -> tuple[str, bool]:
    s = p.state()
    lines = [f"Project: {s.get('project') or p.root.name} (UE {s.get('engineVersion', '?')}), folder {p.root}",
             f"dwookit {version()}; installed tools: {', '.join(p.tools()) or 'none'}"]
    if p.has_lens():
        facts = load_json(p.forge / "blueprints" / "facts.json")
        n = len(facts.get("blueprints") or [])
        lines.append(f"DwoLens Blueprint export: {n} Blueprint(s)" if n else
                     "DwoLens Blueprint export: none yet (`__dwookit.bat bp add <path>`, then `bp export`)")
        if n:
            stale, _ = run_ctx(p, "stale")                                  # exported when, what changed since
            lines += [f"  {l.strip()}" for l in stale.splitlines()[:6] if l.strip()]
    else:
        lines.append("DwoLens is not installed: no Blueprint queries (`__dwookit.bat tool install lens`).")
    lines.append(editor_state_line(p))
    lines.append("Read first: __dwookit/context/AGENT.md (how to read the exports, what to deliver).")
    return "\n".join(l for l in lines if l), False


def need(args: dict, key: str) -> str:
    v = str((args or {}).get(key) or "").strip()
    if not v:
        raise ValueError(f"'{key}' is required")
    return v


TOOLS = [
    {"name": "dwookit_status", "level": "read", "lens": False, "run": tool_status,
     "description": "This Unreal project as dwookit knows it: engine, installed dwookit tools, whether the Blueprint "
                    "export is fresh, what to read first. Call it first.",
     "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False}},
    {"name": "bp_find", "level": "read", "lens": True, "run": lambda p, a: run_ctx(p, "find", need(a, "text")),
     "description": "Tracked Blueprints and their variables, functions, events and dispatchers whose name contains "
                    "the text.",
     "inputSchema": {"type": "object", "properties": {"text": {"type": "string", "description": "part of a name"}},
                     "required": ["text"], "additionalProperties": False}},
    {"name": "bp_context", "level": "read", "lens": True, "run": lambda p, a: run_ctx(p, "bp", need(a, "name")),
     "description": "One Blueprint: its exported files (pseudocode, parts), which part holds each event and "
                    "function, whether the export is older than the asset, how much DwoConvert can move to C++.",
     "inputSchema": {"type": "object", "properties": {"name": {"type": "string", "description": "Blueprint name, e.g. BP_Player"}},
                     "required": ["name"], "additionalProperties": False}},
    {"name": "bp_refs", "level": "read", "lens": True, "run": lambda p, a: run_ctx(p, "refs", need(a, "symbol")),
     "description": "Every place a variable, function, event or dispatcher is read, written, called, defined, "
                    "implemented, bound, cast to or spawned across the tracked Blueprints, with the part file to open.",
     "inputSchema": {"type": "object", "properties": {"symbol": {"type": "string", "description": "Health, BP_Player.Health or BPI_Touch.Primary Thumbstick"}},
                     "required": ["symbol"], "additionalProperties": False}},
]


PAGE = {"limit": {"type": "integer", "description": "items per page (default 50, at most 200)"},
        "cursor": {"type": "integer", "description": "the 'next' of the previous page"}}


def schema(props: dict, required: list | None = None) -> dict:
    s = {"type": "object", "properties": props, "additionalProperties": False}
    if required:
        s["required"] = required
    return s


EDITOR_TOOLS = [
    {"name": "editor_state", "level": "read", "editor": True,
     "description": "The open Unreal Editor now: map, whether Play In Editor runs, unsaved packages, open asset "
                    "editors, selected actors and assets.",
     "inputSchema": schema({})},
    {"name": "asset_find", "level": "read", "editor": True,
     "description": "Assets in the Asset Registry under a content path, by class and part of the name. Paged.",
     "inputSchema": schema({"path": {"type": "string", "description": "content path, default /Game"},
                            "class": {"type": "string", "description": "class name, e.g. Blueprint, StaticMesh, World"},
                            "name": {"type": "string", "description": "part of the asset name"}, **PAGE})},
    {"name": "asset_info", "level": "read", "editor": True,
     "description": "One asset: class, registry tags, size on disk, what it depends on and what references it "
                    "(and DwoLens's export of it when there is one).",
     "inputSchema": schema({"path": {"type": "string", "description": "/Game/Folder/AssetName"}}, ["path"])},
    {"name": "level_actors", "level": "read", "editor": True,
     "description": "Actors of the level open in the editor (label, class, outliner folder, location), filtered by "
                    "class, name or folder. Paged.",
     "inputSchema": schema({"class": {"type": "string", "description": "part of the class name, e.g. Light"},
                            "name": {"type": "string", "description": "part of the actor label"},
                            "folder": {"type": "string", "description": "outliner folder prefix"}, **PAGE})},
    {"name": "object_get", "level": "read", "editor": True,
     "description": "Property values of an actor in the open level, one of its components, or an asset (a "
                    "Blueprint gives its class defaults). Without 'properties': the editable ones.",
     "inputSchema": schema({"object": {"type": "string", "description": "actor label, or an asset path /Game/..."},
                            "component": {"type": "string", "description": "component name (optional)"},
                            "properties": {"type": "array", "items": {"type": "string"},
                                           "description": "property names, or the names the Details panel shows"}},
                           ["object"])},
    {"name": "log_tail", "level": "read", "editor": True,
     "description": "The editor's output log since the last log_tail call (or since 'since'), optionally only "
                    "warnings or errors.",
     "inputSchema": schema({"level": {"type": "string", "enum": ["all", "warning", "error"]},
                            "contains": {"type": "string", "description": "only lines with this text or category"},
                            "limit": {"type": "integer", "description": "newest lines to return (default 100)"},
                            "since": {"type": "integer", "description": "a line number; 0 = everything kept"}})},
]
TARGET = {"object": {"type": "string", "description": "actor label in the open level, or an asset path /Game/..."},
          "component": {"type": "string", "description": "component name (optional)"}}
EDIT_TOOLS = [
    {"name": "object_set", "level": "edit", "editor": True,
     "description": "Set property values of an actor, one of its components, or an asset (a Blueprint: its class "
                    "defaults), as text the Details panel takes; for actors also location, rotation, scale. One "
                    "undoable change, not saved.",
     "inputSchema": schema({**TARGET, "values": {"type": "object", "description": "{\"Intensity\": \"1.5\", "
                                                 "\"location\": \"0 0 100\"}"}}, ["object", "values"])},
    {"name": "actor_spawn", "level": "edit", "editor": True,
     "description": "Place an actor in the open level (native class like PointLight, or a Blueprint path). "
                    "Undoable, not saved.",
     "inputSchema": schema({"class": {"type": "string"}, "location": {"type": "string", "description": "X Y Z"},
                            "rotation": {"type": "string", "description": "pitch yaw roll"},
                            "label": {"type": "string"}, "folder": {"type": "string"}}, ["class"])},
    {"name": "actor_delete", "level": "edit", "editor": True,
     "description": "Delete actors of the open level by label (all found, or none deleted). Undoable, not saved.",
     "inputSchema": schema({"actors": {"type": "array", "items": {"type": "string"}}}, ["actors"])},
    {"name": "bp_compile", "level": "edit", "editor": True,
     "description": "Compile a Blueprint; its status, errors and warnings. Saves nothing.",
     "inputSchema": schema({"path": {"type": "string", "description": "/Game/Folder/BP_Name"}}, ["path"])},
    {"name": "pie_start", "level": "edit", "editor": True,
     "description": "Start Play In Editor in the level viewport (then log_tail, editor_state).",
     "inputSchema": schema({})},
    {"name": "pie_stop", "level": "edit", "editor": True, "description": "Stop Play In Editor.",
     "inputSchema": schema({})},
    {"name": "undo", "level": "edit", "editor": True,
     "description": "Undo the last change if DwoBridge made it (a change the user made is never undone).",
     "inputSchema": schema({})},
    {"name": "save", "level": "edit", "editor": True,
     "description": "Save the named packages (editor_state lists unsaved ones). Only when the user asked to save.",
     "inputSchema": schema({"packages": {"type": "array", "items": {"type": "string"}}}, ["packages"])},
]
for _t in EDITOR_TOOLS + EDIT_TOOLS:
    _t.update(lens=False, run=run_editor(_t["name"]))
TOOLS += EDITOR_TOOLS + EDIT_TOOLS
for _t in TOOLS:
    _t.setdefault("editor", False)


def offered(p: Project) -> list[dict]:
    """The tools this project gets: Blueprint queries only with DwoLens, editor tools only with the editor plugin
    (later: edit and python only when the user allows them)."""
    if not p.enabled():
        return []
    return [t for t in TOOLS if (not t["lens"] or p.has_lens()) and (not t["editor"] or p.has_plugin())
            and p.allowed(t["level"])]


BRIDGE_OFF = ("DwoBridge is off for this project. Only the user turns it on: dwookit window (tools > DwoBridge) or "
              "__dwookit.bat bridge on. Answer from the project files instead, or ask the user.")


EDIT_OFF = ("Editing is off for this project. Only the user turns it on: dwookit window (tools > DwoBridge > allow "
            "editing) or __dwookit.bat bridge allow edit on. Tell the user what you would change instead.")


def call_tool(p: Project, name: str, args: dict, via: str = "mcp") -> dict:
    tool = next((t for t in offered(p) if t["name"] == name), None)
    start = time.monotonic()
    changed: list = []
    if not tool:
        known = next((t for t in TOOLS if t["name"] == name), None)
        text, error = (BRIDGE_OFF if not p.enabled() else EDIT_OFF if known and not p.allowed(known["level"])
                       else f"Unknown tool '{name}'."), True
    else:
        try:
            out = tool["run"](p, args or {})
            text, error = out[0], out[1]
            changed = list(out[2]) if len(out) > 2 else []
        except ValueError as e:
            text, error = str(e), True
        except Exception as e:          # an answer, not a dead server
            text, error = f"{type(e).__name__}: {e}", True
    text = cap(text)
    p.log_call(name, args or {}, text, error, int((time.monotonic() - start) * 1000), changed, via)
    return {"content": [{"type": "text", "text": text}], "isError": error}


# ------------------------------------------------------------------------------------------------ MCP

class Server:
    def __init__(self, p: Project):
        self.p = p
        self.listed: list[str] | None = None      # the tool names the client last got from tools/list

    def list_changed(self) -> dict | None:
        """notifications/tools/list_changed once the offered tools differ from what the client listed (the user
        allowed or stopped editing, installed DwoLens or the editor plugin)."""
        if self.listed is None:
            return None
        now = [t["name"] for t in offered(self.p)]
        if now == self.listed:
            return None
        self.listed = now                         # announce once; the client lists again
        return {"jsonrpc": "2.0", "method": "notifications/tools/list_changed"}

    def handle(self, msg) -> dict | list | None:
        if isinstance(msg, list):                       # a JSON-RPC batch (older protocol versions)
            out = [r for r in (self.handle(m) for m in msg) if r is not None]
            return out or None
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or "method" not in msg:
            if isinstance(msg, dict) and ("result" in msg or "error" in msg):
                return None                             # a reply to a request of ours: we send none
            return self.error(msg.get("id") if isinstance(msg, dict) else None, -32600, "Invalid Request")
        mid, method, params = msg.get("id"), msg["method"], msg.get("params") or {}
        if mid is None:
            return None                                 # notifications (initialized, cancelled): nothing to say
        try:
            if method == "initialize":
                asked = params.get("protocolVersion")
                return self.result(mid, {
                    "protocolVersion": asked if asked in PROTOCOLS else PROTOCOLS[0],
                    "capabilities": {"tools": {"listChanged": True}},
                    "serverInfo": {"name": SERVER_NAME, "title": "dwookit (DwoBridge)", "version": version()},
                    "instructions": INSTRUCTIONS})
            if method == "ping":
                return self.result(mid, {})
            if method == "tools/list":
                tools = offered(self.p)
                self.listed = [t["name"] for t in tools]
                return self.result(mid, {"tools": [{k: t[k] for k in ("name", "description", "inputSchema")}
                                                   for t in tools]})
            if method == "tools/call":
                return self.result(mid, call_tool(self.p, str(params.get("name") or ""), params.get("arguments") or {}))
            return self.error(mid, -32601, f"Method not found: {method}")
        except Exception as e:
            return self.error(mid, -32603, f"{type(e).__name__}: {e}")

    @staticmethod
    def result(mid, result: dict) -> dict:
        return {"jsonrpc": "2.0", "id": mid, "result": result}

    @staticmethod
    def error(mid, code: int, message: str) -> dict:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}}


def serve(p: Project, stdin=None, stdout=None) -> int:
    stdin = stdin or sys.stdin.buffer
    stdout = stdout or sys.stdout.buffer
    server = Server(p)
    for raw in stdin:
        line = raw.strip()
        if not line:
            continue
        try:
            msg = json.loads(line.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            reply = Server.error(None, -32700, "Parse error")
        else:
            reply = server.handle(msg)
        note = server.list_changed()
        for out in (note, reply):
            if out is not None:
                stdout.write(json.dumps(out, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n")
        stdout.flush()
    return 0


# ------------------------------------------------------------------------------------------------ registration

def serve_command(p: Project) -> list[str]:
    """How an agent starts the server: the project's launcher, through cmd (agents cannot start a .bat directly)."""
    return ["cmd", "/c", str(p.launcher()), "bridge", "serve"]


def claude_exe() -> str | None:
    return shutil.which("claude")


def register_claude(p: Project) -> tuple[list[str], bool]:
    exe = claude_exe()
    cmd = serve_command(p)
    manual = f"claude mcp add --scope local {SERVER_NAME} -- " + " ".join(f'"{c}"' if " " in c else c for c in cmd)
    if not exe:
        return [f"Claude Code (the claude command) was not found. In the project folder, run: {manual}"], False
    run = lambda *a: subprocess.run([exe, "mcp", *a], cwd=p.root, capture_output=True, timeout=60,  # noqa: E731
                                    stdin=subprocess.DEVNULL)
    run("remove", "--scope", "local", SERVER_NAME)                   # a stale entry of the same name
    r = run("add", "--scope", "local", SERVER_NAME, "--", *cmd)
    if r.returncode != 0:
        msg = (r.stderr or r.stdout).decode("utf-8", errors="replace").strip()
        return [f"claude mcp add failed: {msg[-400:]}", f"Run it yourself in the project folder: {manual}"], False
    s = p.settings()
    s.setdefault("registered", {})["claude"] = {"at": now_utc(), "scope": "local", "command": cmd}
    p.save_settings(s)
    return [f"Claude Code: MCP server '{SERVER_NAME}' added for this project (claude mcp add --scope local; your "
            "~/.claude.json, no project file). Start a new Claude Code session in the project to use it."], True


def unregister(p: Project, agents: list[str]) -> list[str]:
    notes = []
    s = p.settings()
    reg = s.get("registered") or {}
    if not any(a in reg for a in agents):   # FirstFPS: "bridge unregister claude" with nothing registered printed nothing
        return ["no agent is registered for this project: nothing to remove"]
    for a in agents:
        if a not in reg:
            continue
        if a == "claude":
            exe = claude_exe()
            if exe:
                r = subprocess.run([exe, "mcp", "remove", "--scope", "local", SERVER_NAME], cwd=p.root,
                                   capture_output=True, timeout=60, stdin=subprocess.DEVNULL)
                ok = r.returncode == 0 or b"No" in (r.stderr + r.stdout)
                notes.append("Claude Code: MCP server removed" if ok else
                             f"Claude Code: claude mcp remove failed; run it in the project folder: claude mcp remove --scope local {SERVER_NAME}")
            else:
                notes.append(f"Claude Code not found: in the project folder run claude mcp remove --scope local {SERVER_NAME}")
        reg.pop(a, None)
    s["registered"] = reg
    p.save_settings(s)
    return notes


def snippets(p: Project) -> dict[str, str]:
    cmd = serve_command(p)
    j = json.dumps
    return {
        "claude": f"claude mcp add --scope local {SERVER_NAME} -- " + " ".join(f'"{c}"' if " " in c else c for c in cmd),
        "copilot": "VS Code: Command Palette > MCP: Add Server > stdio, or in your user mcp.json:\n"
                   + j({"servers": {SERVER_NAME: {"type": "stdio", "command": cmd[0], "args": cmd[1:]}}}, indent=2),
        "codex": "~/.codex/config.toml:\n" + f"[mcp_servers.{SERVER_NAME}]\ncommand = {j(cmd[0])}\nargs = {j(cmd[1:])}",
        "gemini": "~/.gemini/settings.json (or the project's .gemini/settings.json):\n"
                  + j({"mcpServers": {SERVER_NAME: {"command": cmd[0], "args": cmd[1:]}}}, indent=2),
    }


def status(p: Project) -> dict:
    reg = p.settings().get("registered") or {}
    return {"installed": p.installed(), "version": version(), "server": SERVER_NAME, "command": serve_command(p),
            "registered": {a: bool(a in reg) for a in AGENT_NAMES}, "targets": p.targets(),
            "tools": [{"name": t["name"], "level": t["level"], "description": t["description"]} for t in offered(p)],
            "enabled": p.enabled(), "editor": editor_state_line(p), "allow": {lvl: p.allowed(lvl) for lvl in ("read", "edit", "python")},
            "calls": p.calls(20), "snippets": snippets(p)}


# ------------------------------------------------------------------------------------------------ command line

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("serve", "status", "register", "unregister", "allow", "on", "off"):
        sp = sub.add_parser(name)
        sp.add_argument("--project", required=True, type=Path)
        if name == "status":
            sp.add_argument("--json", action="store_true")
        if name == "register":
            sp.add_argument("agent", choices=["claude", "show"])
        if name == "unregister":
            sp.add_argument("agent", nargs="?", choices=["claude", "all"], default="all")
        if name == "allow":
            sp.add_argument("level", choices=["edit"])
            sp.add_argument("state", choices=["on", "off"])
    a = ap.parse_args(argv)
    p = Project(a.project)
    if a.cmd == "serve":
        if not p.installed():
            print("DwoBridge is not installed in this project: __dwookit.bat tool install bridge", file=sys.stderr)
            return 1
        return serve(p)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if a.cmd == "unregister":
        for n in unregister(p, list(AGENT_NAMES) if a.agent == "all" else [a.agent]):
            print(f"bridge: {n}")
        return 0
    if not p.installed():
        print("bridge: DwoBridge is not installed in this project. Install it: __dwookit.bat tool install bridge",
              file=sys.stderr)
        return 1
    if a.cmd in ("on", "off"):
        p.set_enabled(a.cmd == "on")
        if a.cmd == "on":
            print("bridge: on. Registered agents get the dwookit tools again (running ones after their next call); an "
                  "open editor answers within a second.")
        else:
            print("bridge: off. Agents stay registered but get no dwookit tools; an open editor stops answering within "
                  "a second. Turn it on again: bridge on (or the dwookit window).")
        return 0
    if a.cmd == "allow":
        p.set_allowed(a.level, a.state == "on")
        if a.state == "on":
            print("bridge: editing allowed. Agents can now change the open editor's level and assets (object_set, "
                  "actor_spawn, actor_delete, bp_compile, pie_start, pie_stop, undo, save). Each change is undoable "
                  "with Ctrl+Z; nothing is saved unless an agent calls save. Running agents see the new tools after "
                  "their next call.")
        else:
            print("bridge: editing off. Agents can only read.")
        return 0
    if a.cmd == "register":
        if a.agent == "show":
            for agent, text in snippets(p).items():
                print(f"--- {AGENT_NAMES[agent]}\n{text}\n")
            return 0
        notes, ok = register_claude(p)
        for n in notes:
            print(f"bridge: {n}")
        return 0 if ok else 1
    st = status(p)
    if a.json:
        print(json.dumps(st, ensure_ascii=False))
        return 0
    print(f"DwoBridge {st['version']}: MCP server '{SERVER_NAME}' (stdio), started by: {' '.join(st['command'])}")
    print("registered      : " + (", ".join(AGENT_NAMES[x] for x, on in st["registered"].items() if on) or
                                  "none (__dwookit.bat bridge register claude; other agents: bridge register show)"))
    print("bridge          : " + ("on (bridge off to pause it)" if st["enabled"]
                                  else "off: agents get no tools (bridge on to turn it on)"))
    print("tools           : " + (", ".join(t["name"] for t in st["tools"]) or "none"))
    print("editing         : " + ("allowed (bridge allow edit off to stop)" if st["allow"]["edit"]
                                  else "off (bridge allow edit on: agents may then change the open editor)"))
    print(f"editor          : {st['editor']}")
    for c in st["calls"][-5:]:
        print(f"  {c.get('at')} {c.get('tool')} {json.dumps(c.get('args'), ensure_ascii=False)} "
              f"{'ERROR ' if c.get('error') else ''}{c.get('chars')} chars, {c.get('ms')} ms")
    return 0


if __name__ == "__main__":
    sys.exit(main())

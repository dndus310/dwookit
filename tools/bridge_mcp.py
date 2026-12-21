"""DwoBridge: an MCP server that lets coding agents (Claude Code, Copilot, Codex, Gemini CLI) ask dwookit about a
connected Unreal project (docs/DWOBRIDGE.md).

Stage 1 (this file): the server speaks MCP over stdio (JSON-RPC 2.0, one message per line) and answers from dwookit's
result files, so it works with the Unreal Editor closed. The editor tools (stage 2 and later) will reach the
DwoBridge editor plugin over HTTP on 127.0.0.1; they are not here yet.

    python bridge_mcp.py serve      --project <dir>    the MCP server (agents start it: __dwookit.bat bridge serve)
    python bridge_mcp.py status     --project <dir> [--json]
    python bridge_mcp.py register   claude|show --project <dir>
    python bridge_mcp.py unregister [claude] --project <dir>

MCP tools (read only; each answer is capped at MAX_TEXT characters):
    dwookit_status                  connection, installed tools, DwoLens export freshness, what to read first
    bp_find, bp_context, bp_refs    DwoLens's Blueprint queries (`ctx find|bp|refs`), listed only when DwoLens is
                                    installed: DwoBridge runs that command and reads its output (CLAUDE.md 2-4)

Files: __dwookit/bridge.json (registrations), __dwookit/data/bridge/calls.jsonl (every call: time, tool, arguments,
result size, error). Registering uses the agent's own command and its per-user settings, never a project file:
Claude Code `claude mcp add --scope local` (~/.claude.json, this project only). The other agents get the settings to
paste (register show).

Standard library only; no network.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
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
    "exported file. Tools that read or change the open Unreal Editor are not available in this version."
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

    def settings(self) -> dict:
        return load_json(self.forge / "bridge.json")

    def save_settings(self, s: dict):
        self.forge.mkdir(parents=True, exist_ok=True)
        (self.forge / "bridge.json").write_text(json.dumps(s, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def launcher(self) -> Path:
        return self.root / "__dwookit.bat"

    def targets(self) -> list[str]:
        t = load_json(self.forge / "agent.json").get("targets")
        return [x for x in t if x in AGENT_NAMES] if isinstance(t, list) else ["claude", "copilot"]

    def log_call(self, tool: str, args: dict, text: str, error: bool, ms: int):
        d = self.forge / "data" / "bridge"
        try:
            d.mkdir(parents=True, exist_ok=True)
            f = d / "calls.jsonl"
            short = {k: (v[:120] if isinstance(v, str) else v) for k, v in (args or {}).items()}
            with f.open("a", encoding="utf-8", newline="\n") as out:
                out.write(json.dumps({"at": now_utc(), "tool": tool, "args": short, "chars": len(text),
                                      "error": error, "ms": ms}, ensure_ascii=False) + "\n")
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
    lines.append("Read first: __dwookit/context/AGENT.md (how to read the exports, what to deliver).")
    lines.append("Unreal Editor tools: not in this DwoBridge version (results come from files only).")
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


def offered(p: Project) -> list[dict]:
    """The tools this project gets: Blueprint queries only with DwoLens (later: edit and python only when allowed)."""
    return [t for t in TOOLS if not t["lens"] or p.has_lens()]


def call_tool(p: Project, name: str, args: dict) -> dict:
    tool = next((t for t in offered(p) if t["name"] == name), None)
    start = time.monotonic()
    if not tool:
        text, error = f"Unknown tool '{name}'.", True
    else:
        try:
            text, error = tool["run"](p, args or {})
        except ValueError as e:
            text, error = str(e), True
        except Exception as e:          # an answer, not a dead server
            text, error = f"{type(e).__name__}: {e}", True
    text = cap(text)
    p.log_call(name, args or {}, text, error, int((time.monotonic() - start) * 1000))
    return {"content": [{"type": "text", "text": text}], "isError": error}


# ------------------------------------------------------------------------------------------------ MCP

class Server:
    def __init__(self, p: Project):
        self.p = p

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
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": SERVER_NAME, "title": "dwookit (DwoBridge)", "version": version()},
                    "instructions": INSTRUCTIONS})
            if method == "ping":
                return self.result(mid, {})
            if method == "tools/list":
                return self.result(mid, {"tools": [{k: t[k] for k in ("name", "description", "inputSchema")}
                                                   for t in offered(self.p)]})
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
        if reply is not None:
            stdout.write(json.dumps(reply, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n")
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
            "editor": "planned", "calls": p.calls(20), "snippets": snippets(p)}


# ------------------------------------------------------------------------------------------------ command line

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("serve", "status", "register", "unregister"):
        sp = sub.add_parser(name)
        sp.add_argument("--project", required=True, type=Path)
        if name == "status":
            sp.add_argument("--json", action="store_true")
        if name == "register":
            sp.add_argument("agent", choices=["claude", "show"])
        if name == "unregister":
            sp.add_argument("agent", nargs="?", choices=["claude", "all"], default="all")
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
    print("tools           : " + ", ".join(t["name"] for t in st["tools"]))
    print("editor tools    : not in this version")
    for c in st["calls"][-5:]:
        print(f"  {c.get('at')} {c.get('tool')} {json.dumps(c.get('args'), ensure_ascii=False)} "
              f"{'ERROR ' if c.get('error') else ''}{c.get('chars')} chars, {c.get('ms')} ms")
    return 0


if __name__ == "__main__":
    sys.exit(main())

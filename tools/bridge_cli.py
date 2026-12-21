"""DwoBridge's editor tools as short commands, for people and scripts (the MCP tools of tools/bridge_mcp.py).

    Dwo state
    Dwo actors [name] [class=Light] [folder=..]
    Dwo get <actor|asset> [Property ...] [component=Name]
    Dwo set <actor|asset> Property=Value ... [component=Name]
    Dwo spawn <class|Blueprint path> [location="X Y Z"] [rotation="P Y R"] [label=..] [folder=..]
    Dwo delete <label> [label ...]
    Dwo assets [/Game/Folder] [class=..] [name=..]       Dwo asset <path>
    Dwo bpcompile <Blueprint path>                        Dwo pie start|stop
    Dwo undo                                              Dwo save <package> [package ...]
    Dwo tail [warning|error] [contains=..]                Dwo <MCP tool name> key=value ...
    --json prints the answer as the tool gives it.

Dwo.cmd (in the dwookit folder) and the project's __dwookit.bat send these words here without PowerShell; in the
Unreal Editor's console the same words follow Dwo (Dwo actors Light), with the answer in the Output Log.

Same rules as the agents' MCP tools, since agents can run a terminal too: nothing while DwoBridge is off
(bridge off), edits only while the user allows editing (bridge allow edit on), each edit one undoable transaction,
saving only by save. Every call goes to __dwookit/data/bridge/calls.jsonl with "via": "command" (or "editor-console").
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bridge_mcp as bm  # noqa: E402

# verb -> (tool, the argument the positional words fill, how: "one" first word, "list" all words, "props" first
# word is the object and the rest are properties)
VERBS = {
    "state": ("editor_state", None, None),
    "assets": ("asset_find", "path", "one"),
    "asset": ("asset_info", "path", "one"),
    "actors": ("level_actors", "name", "one"),
    "get": ("object_get", "object", "props"),
    "set": ("object_set", "object", "one"),
    "spawn": ("actor_spawn", "class", "one"),
    "delete": ("actor_delete", "actors", "list"),
    "bpcompile": ("bp_compile", "path", "one"),
    "undo": ("undo", None, None),
    "save": ("save", "packages", "list"),
    "tail": ("log_tail", "level", "one"),
}
NUMBERS = {"limit", "cursor", "since"}
OBJECT_SET_KEYS = {"object", "component", "values"}   # every other key=value of 'set' is a property value
HELP = "Usage:\n" + __doc__.split("\n\n")[1]


def verbs() -> list[str]:
    """Every word __dwookit.bat sends here (tools/project-launcher.bat keeps the same list)."""
    return sorted(set(VERBS) | {"pie"} | {t["name"] for t in bm.TOOLS})


def parse(words: list[str]) -> tuple[str, dict]:
    """('tool', args) from the words after 'Dwo'. ValueError says what is wrong."""
    if not words:
        raise ValueError("No command. " + HELP)
    verb, rest = words[0].lower(), words[1:]
    if verb == "pie":
        if not rest or rest[0].lower() not in ("start", "stop"):
            raise ValueError("Usage: Dwo pie start|stop")
        return f"pie_{rest[0].lower()}", {}
    tool, slot, how = VERBS.get(verb, (verb, None, None))
    if tool not in {t["name"] for t in bm.TOOLS}:
        raise ValueError(f"Unknown editor command '{words[0]}'. " + HELP)
    args: dict = {}
    values: dict = {}
    positional: list[str] = []
    for w in rest:
        key, eq, value = w.partition("=")
        if eq and key and not key.startswith("/"):        # /Game/A=B is not a key
            if tool == "object_set" and key not in OBJECT_SET_KEYS:
                values[key] = value
            elif key in NUMBERS:
                try:
                    args[key] = int(value)
                except ValueError:
                    raise ValueError(f"{key} is a number, not '{value}'") from None
            else:
                args[key] = _json_or_text(value)
        else:
            positional.append(w)
    if values:
        args["values"] = {**(args["values"] if isinstance(args.get("values"), dict) else {}), **values}
    if positional:
        if not slot:
            raise ValueError(f"'{verb}' takes only key=value arguments, not '{positional[0]}'")
        if how == "list":
            args[slot] = positional
        elif how == "props":
            args[slot] = positional[0]
            if positional[1:]:
                args["properties"] = positional[1:]
        else:
            if len(positional) > 1:
                raise ValueError(f"'{verb}' takes one {slot}; quote it if it has spaces: \"{' '.join(positional)}\"")
            args[slot] = positional[0]
    return tool, args


def _json_or_text(value: str):
    """values={"A":"1"} or actors=["X","Y"] as JSON; everything else stays text."""
    if value[:1] in "[{":
        try:
            return json.loads(value)
        except ValueError:
            pass
    return value


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    project = None
    raw = False
    words = []
    i = 0
    while i < len(argv):
        if argv[i] == "--project" and i + 1 < len(argv):
            project = Path(argv[i + 1])
            i += 2
            continue
        if argv[i] == "--json":
            raw = True
        else:
            words.append(argv[i])
        i += 1
    if hasattr(sys.stdout, "reconfigure") and not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")       # a pipe (the editor's console reads UTF-8)
    p = bm.Project(project or Path.cwd())
    if words and words[0].lower() in ("help", "-h", "--help"):
        print(HELP)
        return 0
    if not p.installed():
        print("Dwo: DwoBridge is not installed in this project. Install it: __dwookit.bat tool install bridge",
              file=sys.stderr)
        return 1
    try:
        tool, args = parse(words)
    except ValueError as e:
        print(f"Dwo: {e}", file=sys.stderr)
        return 2
    res = bm.call_tool(p, tool, args, via=os.environ.get("DWO_VIA", "command"))
    text = res["content"][0]["text"].replace(" Tell the user what you would change instead.", "")   # said to agents
    if not raw:
        try:
            text = json.dumps(json.loads(text), ensure_ascii=False, indent=2)
        except ValueError:
            pass
    print(text, file=sys.stderr if res["isError"] else sys.stdout)
    return 1 if res["isError"] else 0


if __name__ == "__main__":
    sys.exit(main())

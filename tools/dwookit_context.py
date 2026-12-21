"""dwookit tool contexts: the agent skills and rules each tool ships, copied into the agents' reserved folders of a
connected project while the tool is installed and removed with it (tool remove, agent off, uninstall).

Source, in the dwookit folder (one folder per tool id of tools/catalog.json):

    agent-context/<tool>/skills/<name>/SKILL.md   a skill: loaded by the agent only when the task matches its
                                                  description (front matter name = folder name, description)
    agent-context/<tool>/rules/<name>.md          a rule: always in the agent's context, so a few lines at most;
                                                  prefer a skill (CLAUDE.md 5: cost)

Names start with "dwookit-" so they never meet the user's own skills and rules.

What a project gets, for each agent selected in __dwookit/agent.json (targets; AGENTS below):

    Claude Code      .claude/skills/<name>/                         (a copy, with a .dwookit-tool marker)
                     .claude/rules/<name>.md                        (front matter kept)
    GitHub Copilot   .github/skills/<name>/                         (a copy, with the marker)
                     .github/instructions/<name>.instructions.md    (applyTo from the rule, else "**")
    Codex            .agents/skills/<name>/                         (Codex reads skills only there)
    Gemini CLI       .agents/skills/<name>/                         (the alias Gemini prefers over .gemini/skills;
                                                                     one copy serves Codex and Gemini)
Codex and Gemini have no rules folder: they get the rules through AGENT.md, which their pointer file names.

A tool counts as installed when __dwookit/state.json records it (tool install writes the record, tool remove drops
it). What was written is listed in __dwookit/context/tool-context.json, and lens_agent.py adds the same paths to
installed.json for the git exclude block and uninstall. A path that exists and is not dwookit's, or that git tracks,
is never touched. The marker and the comment are not the library's (lens_library.py), so neither removes the other's.

    python dwookit_context.py list                       what each tool ships
    python dwookit_context.py status --project <dir>     what the project has now

Standard library only, no network.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

SYSTEM = Path(__file__).resolve().parent.parent
SOURCE = "agent-context"
STATE = "context/tool-context.json"
MARKER = ".dwookit-tool"
MARK = "<!-- dwookit tool context ({tool}): removed when the tool is removed -->"
MARK_RE = re.compile(r"<!-- dwookit tool context \(([a-z]+)\): removed when the tool is removed -->")
# The agents dwookit writes for, with the folders each reserves in a repository (from each agent's documentation:
# Claude Code memory/skills, GitHub custom-instructions-support, Codex build-skills and AGENTS.md, Gemini CLI
# skills and GEMINI.md). lens_library.py and lens_agent.py use the same table.
AGENTS = {
    "claude": {"name": "Claude Code", "skills": ".claude/skills", "rules": ".claude/rules"},
    "copilot": {"name": "GitHub Copilot", "skills": ".github/skills", "rules": ".github/instructions"},
    "codex": {"name": "Codex", "skills": ".agents/skills", "rules": ""},
    "gemini": {"name": "Gemini CLI", "skills": ".agents/skills", "rules": ""},
}
TOOL_NAMES = {"lens": "DwoLens", "canvas": "DwoCanvas", "convert": "DwoConvert", "assist": "DwoAssist",
              "builder": "DwoBuilder", "bridge": "DwoBridge"}
NAME_RE = re.compile(r"^dwookit-[a-z0-9]+(-[a-z0-9]+)*$")
SKIP = {".git", "__pycache__", ".DS_Store", "Thumbs.db", MARKER}


# ------------------------------------------------------------------------------------------------ front matter

def split_front_matter(text: str) -> tuple[list[str], str]:
    text = text.replace("\r\n", "\n")
    if text.startswith("---\n"):
        end = text.find("\n---", 4)
        if end >= 0:
            return text[4:end].split("\n"), text[end + 4:].lstrip("\n")
    return [], text


def fm_value(lines: list[str], key: str) -> str:
    for line in lines:
        if line.startswith(f"{key}:"):
            v = line.split(":", 1)[1].strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
                v = v[1:-1]
            return v
    return ""


# ------------------------------------------------------------------------------------------------ sources

def sources(system: Path | None = None) -> dict[str, dict]:
    """{tool: {"skills": {name: folder}, "rules": {name: file}, "problems": [...]}} for every tool folder."""
    base = (system or SYSTEM) / SOURCE
    out = {}
    for d in sorted(base.iterdir()) if base.is_dir() else []:
        if not d.is_dir() or d.name.startswith("."):
            continue
        entry = {"skills": {}, "rules": {}, "problems": []}
        for skill in sorted((d / "skills").glob("*/SKILL.md")) if (d / "skills").is_dir() else []:
            name = skill.parent.name
            fm, _ = split_front_matter(skill.read_text(encoding="utf-8-sig"))
            if not NAME_RE.match(name):
                entry["problems"].append(f"skill '{name}': the name must start with dwookit- (lowercase, digits, -)")
            elif fm_value(fm, "name") != name or not fm_value(fm, "description"):
                entry["problems"].append(f"skill '{name}': SKILL.md needs front matter name: {name} and a description")
            else:
                entry["skills"][name] = skill.parent
        for rule in sorted((d / "rules").glob("*.md")) if (d / "rules").is_dir() else []:
            if not NAME_RE.match(rule.stem):
                entry["problems"].append(f"rule '{rule.stem}': the name must start with dwookit- (lowercase, digits, -)")
            else:
                entry["rules"][rule.stem] = rule
        out[d.name] = entry
    return out


def installed_tools(forge: Path) -> list[str]:
    """Tool ids recorded in __dwookit/state.json (written by tool install, dropped by tool remove)."""
    try:
        state = json.loads((forge / "state.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return []
    tools = state.get("tools") or {}
    return sorted(k for k, v in tools.items() if v) if isinstance(tools, dict) else []


def skill_description(folder: Path) -> str:
    fm, _ = split_front_matter((folder / "SKILL.md").read_text(encoding="utf-8-sig"))
    return fm_value(fm, "description")


# ------------------------------------------------------------------------------------------------ project

def claude_rule(text: str, tool: str) -> str:
    fm, body = split_front_matter(text)
    keep = [l for l in fm if not l.startswith("applyTo:")]     # Copilot's key; Claude Code reads paths
    head = ["---", *keep, "---"] if keep else []
    return "\n".join(head + [MARK.format(tool=tool), body.rstrip("\n"), ""])


def copilot_rule(text: str, tool: str) -> str:
    fm, body = split_front_matter(text)
    head = ["---", f"applyTo: {json.dumps(fm_value(fm, 'applyTo') or '**')}"]
    if fm_value(fm, "description"):
        head.append(f"description: {json.dumps(fm_value(fm, 'description'), ensure_ascii=False)}")
    return "\n".join(head + ["---", MARK.format(tool=tool), body.rstrip("\n"), ""])


def wanted(forge: Path, targets: list[str], system: Path | None = None) -> list[dict]:
    """What the project should have: one entry per path ({tool, rel, src, kind})."""
    out = {}
    src = sources(system)
    agents = [AGENTS[t] | {"id": t} for t in AGENTS if t in targets]
    for tool in installed_tools(forge):
        entry = src.get(tool)
        if not entry:
            continue
        for a in agents:
            for name, folder in entry["skills"].items():
                rel = f"{a['skills']}/{name}/"
                out.setdefault(rel, {"tool": tool, "rel": rel, "src": folder, "kind": "skill"})
            if not a["rules"]:
                continue
            for name, file in entry["rules"].items():
                if a["id"] == "copilot":
                    rel, kind = f"{a['rules']}/{name}.instructions.md", "copilot-rule"
                else:
                    rel, kind = f"{a['rules']}/{name}.md", "claude-rule"
                out.setdefault(rel, {"tool": tool, "rel": rel, "src": file, "kind": kind})
    return list(out.values())


def read_state(forge: Path) -> dict:
    try:
        s = json.loads((forge / STATE).read_text(encoding="utf-8"))
        return s if isinstance(s, dict) else {}
    except (OSError, ValueError):
        return {}


def state_paths(forge: Path) -> set[str]:
    return set(read_state(forge).get("paths") or [])


def write_state(forge: Path, items: list[dict]):
    f = forge / STATE
    if items:
        tools: dict[str, list[str]] = {}
        for i in items:
            tools.setdefault(i["tool"], []).append(i["rel"])
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"paths": sorted(i["rel"] for i in items), "tools": tools}, indent=1) + "\n",
                     encoding="utf-8")
    elif f.exists():
        f.unlink()


def _ours(dest: Path, rel: str, before: set[str]) -> bool:
    if rel.endswith("/"):
        return (dest / MARKER).is_file()
    if rel not in before:
        return False
    try:
        return bool(MARK_RE.search(dest.read_text(encoding="utf-8-sig", errors="replace")))
    except OSError:
        return False


def _remove_empty_up(project: Path, d: Path):
    try:
        while d != project and project in d.parents and d.is_dir() and not any(d.iterdir()):
            d.rmdir()
            d = d.parent
    except OSError:
        pass


def sync(project: Path, forge: Path, targets: list[str], tracked, system: Path | None = None) -> tuple[list[str], list[str]]:
    """Makes the project hold exactly the contexts of its installed tools for the selected agents.
    Returns (notes, paths written outside __dwookit). tracked(rel) says whether git tracks a path."""
    notes, done = [], []
    before = state_paths(forge)
    for item in wanted(forge, targets, system):
        rel = item["rel"]
        dest = project / rel.rstrip("/")
        label = f"{rel.rstrip('/')} ({TOOL_NAMES.get(item['tool'], item['tool'])})"
        if dest.exists() and (not _ours(dest, rel, before) or tracked(rel.rstrip("/"))):
            notes.append(f"{rel.rstrip('/')} exists and is not dwookit's: left alone")
            continue
        if item["kind"] == "skill":
            changed = not dest.exists() or _differs(item["src"], dest)
            if changed:
                if dest.exists():
                    shutil.rmtree(dest)
                shutil.copytree(item["src"], dest, ignore=shutil.ignore_patterns(*SKIP))
                notes.append(f"{label}: written")
            marker = dest / MARKER
            text = (f"{item['tool']}\nCopied by dwookit with {TOOL_NAMES.get(item['tool'], item['tool'])}; "
                    "removed when the tool is removed (tool remove, agent off, uninstall).\n")
            if not marker.exists() or marker.read_text(encoding="utf-8") != text:
                marker.write_text(text, encoding="utf-8", newline="\n")
        else:
            src = item["src"].read_text(encoding="utf-8-sig")
            text = claude_rule(src, item["tool"]) if item["kind"] == "claude-rule" else copilot_rule(src, item["tool"])
            if not dest.exists() or dest.read_text(encoding="utf-8-sig", errors="replace") != text:
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(text, encoding="utf-8", newline="\n")
                notes.append(f"{label}: written")
        done.append(item)
    keep = {i["rel"] for i in done}
    for rel in sorted(before - keep):
        dest = project / rel.rstrip("/")
        if not dest.exists():
            continue
        if tracked(rel.rstrip("/")) or not _ours(dest, rel, before):
            continue
        if dest.is_dir():
            shutil.rmtree(dest, ignore_errors=True)
        else:
            dest.unlink()
        notes.append(f"{rel.rstrip('/')}: removed")
        _remove_empty_up(project, dest.parent)
    write_state(forge, done)
    return notes, sorted(keep)


def _differs(src: Path, dest: Path) -> bool:
    a = {p.relative_to(src).as_posix(): p for p in src.rglob("*") if p.is_file() and not (set(p.relative_to(src).parts) & SKIP)}
    b = {p.relative_to(dest).as_posix(): p for p in dest.rglob("*") if p.is_file() and not (set(p.relative_to(dest).parts) & SKIP)}
    return a.keys() != b.keys() or any(a[k].read_bytes() != b[k].read_bytes() for k in a)


def remove_all(project: Path, forge: Path, tracked) -> list[str]:
    """Removes every tool context dwookit wrote (agent off, uninstall)."""
    return sync(project, forge, [], tracked)[0]


def installed_skills(forge: Path, system: Path | None = None) -> list[tuple[str, str, str]]:
    """(tool name, skill name, description) of the installed tools, for AGENT.md."""
    out = []
    src = sources(system)
    for tool in installed_tools(forge):
        for name, folder in (src.get(tool) or {}).get("skills", {}).items():
            out.append((TOOL_NAMES.get(tool, tool), name, skill_description(folder)))
    return out


# ------------------------------------------------------------------------------------------------ command line

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    st = sub.add_parser("status")
    st.add_argument("--project", required=True, type=Path)
    args = ap.parse_args(argv)
    if args.cmd == "list":
        bad = 0
        for tool, entry in sources().items():
            print(f"{TOOL_NAMES.get(tool, tool)}: skills {', '.join(entry['skills']) or 'none'}; "
                  f"rules {', '.join(entry['rules']) or 'none'}")
            for p in entry["problems"]:
                print(f"  problem: {p}")
                bad += 1
        return 1 if bad else 0
    forge = args.project.resolve() / "__dwookit"
    s = read_state(forge)
    print(f"installed tools : {', '.join(TOOL_NAMES.get(t, t) for t in installed_tools(forge)) or 'none'}")
    for tool, paths in (s.get("tools") or {}).items():
        print(f"{TOOL_NAMES.get(tool, tool):<16}: {', '.join(p.rstrip('/') for p in paths)}")
    if not s.get("paths"):
        print("tool contexts   : none in the project")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())

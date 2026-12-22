"""dwookit library: instruction files and skills kept in the dwookit folder, applied to connected projects.

The agents are Claude Code, GitHub Copilot, Codex and Gemini CLI (dwookit_context.AGENTS), switched on per project.
The library lives in <dwookit>/library (git-ignored, so the files
users upload stay out of the dwookit repository):

    library/instructions/<name>.md        an instruction file (Markdown; front matter optional)
    library/skills/<name>/SKILL.md        a skill: SKILL.md (front matter name + description) and its other files
    library/library.json                  {"defaults": {"instructions": [...], "skills": [...], "files": [...]}, "targets": [...]}

The library also mirrors the folders each agent reserves in a repository (RESERVED below; from the Claude Code and
GitHub Copilot documentation). A file or skill folder found there is copied to the same path in the project:

    library/AGENTS.md                              -> AGENTS.md (both agents)
    library/CLAUDE.md                              -> CLAUDE.md
    library/.claude/rules/**/*.md                  -> .claude/rules/ (front matter paths: optional)
    library/.claude/skills/<name>/SKILL.md         -> .claude/skills/<name>/
    library/.claude/agents/**/*.md                 -> .claude/agents/ (front matter name, description)
    library/.claude/commands/**/*.md               -> .claude/commands/
    library/.claude/hooks/<name>.json              -> merged into .claude/settings.local.json ("hooks"), with the
                                                      folder .claude/hooks/<name>/ (its scripts) copied beside it
    library/.github/copilot-instructions.md        -> .github/copilot-instructions.md
    library/.github/instructions/**/*.instructions.md -> .github/instructions/ (front matter applyTo)
    library/.github/prompts/*.prompt.md            -> .github/prompts/
    library/.github/agents/*.md (*.agent.md)       -> .github/agents/ (front matter description)
    library/.github/skills/<name>/SKILL.md         -> .github/skills/<name>/
    library/.github/hooks/<name>.json              -> .github/hooks/ (with the folder .github/hooks/<name>/)
    library/.agents/skills/<name>/SKILL.md         -> .agents/skills/<name>/ (Codex, Gemini CLI)
    library/GEMINI.md                              -> GEMINI.md (Gemini CLI)

Missing folders are created. A path that already exists in the project and that dwookit did not write (it is not in
installed.json), or that git tracks, is left alone. A project's choice of these is agent.json "files" (library paths).

Upload (add) checks what the agents require: a skill name is lowercase letters, digits and hyphens (64 at most) and
matches its folder; SKILL.md gets name and description front matter when they are missing. Defaults are what a
project gets when it is connected without an explicit choice; a new item is added to the defaults.

What a connected project gets for its selection (__dwookit/agent.json: instructions, skills, targets):

    Claude Code      CLAUDE.local.md block imports __dwookit/context/instructions/<name>.md
                     .claude/skills/<name>/ (a copy, with a .dwookit-managed marker)
    GitHub Copilot   .github/instructions/dwookit-<name>.instructions.md (applyTo from the file, else "**")
                     .github/skills/<name>/ (a copy, with a .dwookit-managed marker)
    Codex            AGENTS.md (lens_agent.py, only when the project has none) names the instruction copies;
                     where the project has its own, .codex/config.toml developer_instructions (lens_agent.py)
                     .agents/skills/<name>/ (a copy, with the marker; Codex reads skills only there)
                     .codex/hooks.json: the personal guidance's hooks (dwookit_personal.py)
    Gemini CLI       GEMINI.md (lens_agent.py, only when the project has none) imports the instruction copies
                     .agents/skills/<name>/ (the same copy as Codex: Gemini reads .agents/skills first)

Without targets in library.json, a project gets Claude Code and GitHub Copilot, plus Codex and Gemini CLI when they
are on this PC (default_targets).

A folder or file that exists without dwookit's marker is never touched. Everything written outside __dwookit is listed
in __dwookit/context/installed.json, which the git exclude block and uninstall read.

    python lens_library.py list [--json]
    python lens_library.py add-instruction <file.md> [--name N]
    python lens_library.py add-skill <folder | SKILL.md | skill.zip> [--name N]
    python lens_library.py add --kind <kind> <file | folder | zip> [--name N]   (kinds: RESERVED ids)
    python lens_library.py import <folder | zip>        every reserved file found in a repository-shaped folder
    python lens_library.py remove instruction|skill|file <name | library path>
    python lens_library.py defaults [--instructions a,b|none] [--skills x|none] [--files p,q|none] [--targets ...]
    python lens_library.py init                         creates the library and its reserved folders

Standard library only, no network.
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

SYSTEM = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import dwookit_context  # noqa: E402

TARGETS = tuple(dwookit_context.AGENTS)
TARGET_NAMES = {t: a["name"] for t, a in dwookit_context.AGENTS.items()}
MANAGED = ".dwookit-managed"
COPILOT_PREFIX = "dwookit-"
INSTRUCTION_MARK = "<!-- dwookit managed: removed by __dwookit.bat uninstall -->"
MAX_INSTRUCTION = 256 * 1024
MAX_SKILL_FILES = 200
MAX_SKILL_BYTES = 20 * 1024 * 1024
SKIP = {".git", "__pycache__", ".DS_Store", "Thumbs.db", MANAGED}
NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
YAML_SPECIAL = r"[:#'\"{}\[\],&*!|>%@`]"


class LibraryError(Exception):
    pass


# ------------------------------------------------------------------------------------------------ text helpers

def slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")
    s = re.sub(r"-{2,}", "-", s)[:64].strip("-")
    return s or "item"


def read_md(path: Path) -> str:
    return path.read_bytes().decode("utf-8-sig", errors="replace").replace("\r\n", "\n")


def split_front_matter(text: str) -> tuple[list[str], str]:
    """(front matter lines without the --- fences, body). No front matter: ([], text)."""
    if not text.startswith("---\n"):
        return [], text
    end = text.find("\n---", 3)
    if end < 0:
        return [], text
    after = text.find("\n", end + 4)
    body = "" if after < 0 else text[after + 1:]
    return text[4:end].split("\n"), body.lstrip("\n")


def fm_value(lines: list[str], key: str) -> str:
    for line in lines:
        m = re.match(rf"^{re.escape(key)}\s*:\s*(.*)$", line)
        if m:
            v = m.group(1).strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
                v = v[1:-1]
            return v
    return ""


def fm_set(lines: list[str], key: str, value: str) -> list[str]:
    needs_quotes = bool(re.search(YAML_SPECIAL, value)) or value != value.strip()
    line = f"{key}: {json.dumps(value, ensure_ascii=False) if needs_quotes else value}"
    out, done = [], False
    for l in lines:
        if re.match(rf"^{re.escape(key)}\s*:", l):
            if not done:
                out.append(line)
                done = True
            continue
        out.append(l)
    return out if done else [line] + out


def first_sentence(body: str) -> str:
    for line in body.split("\n"):
        t = line.strip().lstrip("#").strip()
        if t and not t.startswith(("<!--", "```", "---")):
            return t[:200]
    return ""


def heading(body: str) -> str:
    for line in body.split("\n"):
        if line.startswith("# "):
            return line[2:].strip()
    return ""


# ------------------------------------------------------------------------------------------------ library

def root_of(system: Path | None = None) -> Path:
    """<dwookit>/library; DWOOKIT_LIBRARY points somewhere else (tests, a shared team folder)."""
    if system is None and os.environ.get("DWOOKIT_LIBRARY"):
        return Path(os.environ["DWOOKIT_LIBRARY"])
    return (system or SYSTEM) / "library"


def default_targets() -> list[str]:
    """Claude Code and GitHub Copilot, and the agents used on this PC: Codex and Gemini CLI keep their settings in
    ~/.codex (CODEX_HOME) and ~/.gemini, or run from PATH. DWOOKIT_AGENTS (a comma list) fixes the answer (a team
    setting, tests)."""
    if os.environ.get("DWOOKIT_AGENTS") is not None:
        return [t for t in parse_list(os.environ["DWOOKIT_AGENTS"]) or [] if t in TARGETS]
    out = ["claude", "copilot"]
    home = Path.home()
    if os.environ.get("CODEX_HOME") or (home / ".codex").is_dir() or shutil.which("codex"):
        out.append("codex")
    if (home / ".gemini").is_dir() or shutil.which("gemini"):
        out.append("gemini")
    return out


def load_settings(root: Path) -> dict:
    try:
        s = json.loads((root / "library.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        s = {}
    d = s.get("defaults") or {}
    return {"defaults": {"instructions": list(d.get("instructions") or []), "skills": list(d.get("skills") or []),
                         "files": list(d.get("files") or [])},
            "targets": [t for t in (s.get("targets") if s.get("targets") is not None else default_targets()) if t in TARGETS]}


def save_settings(root: Path, s: dict):
    root.mkdir(parents=True, exist_ok=True)
    (root / "library.json").write_text(json.dumps(s, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def list_items(root: Path) -> dict:
    items = {"instructions": [], "skills": []}
    for f in sorted((root / "instructions").glob("*.md")) if (root / "instructions").is_dir() else []:
        fm, body = split_front_matter(read_md(f))
        items["instructions"].append({"name": f.stem, "title": fm_value(fm, "title") or heading(body) or f.stem,
                                      "description": fm_value(fm, "description") or first_sentence(body),
                                      "applyTo": fm_value(fm, "applyTo"), "bytes": f.stat().st_size})
    for d in sorted(p for p in (root / "skills").iterdir() if p.is_dir()) if (root / "skills").is_dir() else []:
        f = d / "SKILL.md"
        if not f.exists():
            continue
        fm, body = split_front_matter(read_md(f))
        files = [p for p in d.rglob("*") if p.is_file()]
        items["skills"].append({"name": d.name, "description": fm_value(fm, "description") or first_sentence(body),
                                "files": len(files), "bytes": sum(p.stat().st_size for p in files)})
    items["files"] = reserved_items(root)
    s = load_settings(root)
    names = {k: {i["name"] for i in items[k]} for k in ("instructions", "skills")}
    names["files"] = {i["path"] for i in items["files"]}
    items["defaults"] = {k: [n for n in s["defaults"][k] if n in names[k]] for k in ("instructions", "skills", "files")}
    items["targets"] = s["targets"]
    return items


def _add_default(root: Path, kind: str, name: str):
    s = load_settings(root)
    if name not in s["defaults"][kind]:
        s["defaults"][kind].append(name)
        save_settings(root, s)


def add_instruction(root: Path, src: Path, name: str | None = None) -> tuple[str, list[str]]:
    if not src.is_file():
        raise LibraryError(f"{src}: not a file")
    if src.suffix.lower() not in (".md", ".txt", ".markdown"):
        raise LibraryError(f"{src.name}: an instruction file is Markdown (.md) or text (.txt)")
    if src.stat().st_size > MAX_INSTRUCTION:
        raise LibraryError(f"{src.name}: larger than {MAX_INSTRUCTION // 1024} KB; agents read the whole file every time")
    text = read_md(src)
    fm, body = split_front_matter(text)
    if not body.strip():
        raise LibraryError(f"{src.name}: empty")
    stem = re.sub(r"\.instructions$", "", src.stem, flags=re.I)
    n = slug(name or fm_value(fm, "name") or stem)
    dest = root / "instructions" / f"{n}.md"
    notes = [f"instruction '{n}': {'replaced' if dest.exists() else 'added'}"]
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(text.rstrip("\n") + "\n", encoding="utf-8", newline="\n")
    _add_default(root, "instructions", n)
    return n, notes


def _find_skill_dir(src: Path, tmp: Path) -> Path:
    if src.is_file() and src.suffix.lower() == ".zip":
        with zipfile.ZipFile(src) as z:
            for info in z.infolist():
                p = Path(info.filename)
                if p.is_absolute() or ".." in p.parts or ":" in info.filename:
                    raise LibraryError(f"{src.name}: unsafe path inside the zip ({info.filename})")
            total = sum(i.file_size for i in z.infolist())
            if total > MAX_SKILL_BYTES:
                raise LibraryError(f"{src.name}: more than {MAX_SKILL_BYTES // (1024 * 1024)} MB unpacked")
            z.extractall(tmp)
        src = tmp
    if src.is_file():
        if src.name.lower() != "skill.md":
            raise LibraryError(f"{src.name}: a skill is a folder with SKILL.md, that SKILL.md, or a .zip of the folder")
        return src.parent
    if not src.is_dir():
        raise LibraryError(f"{src}: not found")
    if (src / "SKILL.md").is_file():
        return src
    found = sorted((p.parent for p in src.rglob("SKILL.md")), key=lambda p: len(p.parts))
    if not found:
        raise LibraryError(f"{src.name}: no SKILL.md inside")
    if len(found) > 1 and len(found[0].parts) == len(found[1].parts):
        raise LibraryError(f"{src.name}: holds several skills ({', '.join(p.name for p in found[:4])}); add them one by one")
    return found[0]


def add_skill(root: Path, src: Path, name: str | None = None, dest_base: Path | None = None) -> tuple[str, list[str]]:
    notes = []
    with tempfile.TemporaryDirectory(prefix="dwookit-skill-") as t:
        tmp = Path(t)
        skill = _find_skill_dir(src, tmp / "zip")
        files = [p for p in skill.rglob("*") if p.is_file() and not (set(p.relative_to(skill).parts) & SKIP)]
        if len(files) > MAX_SKILL_FILES:
            raise LibraryError(f"{skill.name}: {len(files)} files (at most {MAX_SKILL_FILES})")
        if sum(p.stat().st_size for p in files) > MAX_SKILL_BYTES:
            raise LibraryError(f"{skill.name}: more than {MAX_SKILL_BYTES // (1024 * 1024)} MB")
        fm, body = split_front_matter(read_md(skill / "SKILL.md"))
        wanted = name or fm_value(fm, "name") or (skill.name if skill != tmp / "zip" else src.stem)
        n = slug(wanted)
        if n != wanted:
            notes.append(f"name '{wanted}' -> '{n}' (lowercase letters, digits and hyphens; the folder name must match)")
        desc = fm_value(fm, "description")
        if not desc:
            desc = first_sentence(body) or n
            notes.append("description was missing: taken from the first line (both agents need it to pick the skill)")
        fm = fm_set(fm_set(fm, "description", desc[:1024]), "name", n)
        stage = tmp / "stage" / n
        for p in files:
            rel = p.relative_to(skill)
            (stage / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, stage / rel)
        (stage / "SKILL.md").write_text("---\n" + "\n".join(fm) + "\n---\n\n" + body.lstrip("\n"), encoding="utf-8", newline="\n")
        dest = (dest_base or root / "skills") / n
        notes.insert(0, f"skill '{n}': {'replaced' if dest.exists() else 'added'} ({len(files)} file(s))")
        if dest.exists():
            shutil.rmtree(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(stage, dest)
    if dest_base is None:
        _add_default(root, "skills", n)
    return n, notes


def remove_item(root: Path, kind: str, name: str) -> list[str]:
    if kind == "file":
        return remove_reserved(root, name)
    key = "instructions" if kind.startswith("instruction") else "skills"
    path = root / "instructions" / f"{name}.md" if key == "instructions" else root / "skills" / name
    if not path.exists():
        raise LibraryError(f"{kind} '{name}' is not in the library")
    shutil.rmtree(path) if path.is_dir() else path.unlink()
    s = load_settings(root)
    s["defaults"][key] = [n for n in s["defaults"][key] if n != name]
    save_settings(root, s)
    return [f"{kind} '{name}' removed from the library (projects keep their copy until their selection changes)"]


def parse_list(value: str | None) -> list[str] | None:
    if value is None:
        return None
    v = value.strip()
    return [] if v.lower() in ("", "none", "-") else [x.strip() for x in v.split(",") if x.strip()]


def set_defaults(root: Path, instructions=None, skills=None, targets=None, files=None) -> list[str]:
    s = load_settings(root)
    if files is not None:
        s["defaults"]["files"] = files
    if instructions is not None:
        s["defaults"]["instructions"] = instructions
    if skills is not None:
        s["defaults"]["skills"] = skills
    if targets is not None:
        s["targets"] = [t for t in targets if t in TARGETS]
    save_settings(root, s)
    return [f"defaults: instructions {', '.join(s['defaults']['instructions']) or 'none'}; skills "
            f"{', '.join(s['defaults']['skills']) or 'none'}; files {', '.join(s['defaults']['files']) or 'none'}; agents {', '.join(TARGET_NAMES[t] for t in s['targets']) or 'none'}"]


# ------------------------------------------------------------------------------------------------ reserved folders

# Paths each agent reads in a repository (Claude Code: code.claude.com/docs/en/memory, skills, sub-agents, hooks;
# GitHub Copilot: docs.github.com custom instructions, custom agents, hooks reference; VS Code prompt files and agent
# skills). gui/src/views_agentlib.h keeps the same table for the window; tests check the two agree.
#   id, agent (claude | copilot | both), folder, how an item is found under it, what an item is
RESERVED = [
    {"id": "agents-md", "agent": "both", "label": "AGENTS.md", "dir": "", "glob": "AGENTS.md", "unit": "file"},
    {"id": "agents-skills", "agent": "codex,gemini", "label": "스킬", "dir": ".agents/skills", "glob": "*/SKILL.md", "unit": "dir"},
    {"id": "gemini-md", "agent": "gemini", "label": "GEMINI.md", "dir": "", "glob": "GEMINI.md", "unit": "file"},
    {"id": "claude-md", "agent": "claude", "label": "CLAUDE.md", "dir": "", "glob": "CLAUDE.md", "unit": "file"},
    {"id": "claude-rules", "agent": "claude", "label": "규칙", "dir": ".claude/rules", "glob": "**/*.md", "unit": "file"},
    {"id": "claude-skills", "agent": "claude", "label": "스킬", "dir": ".claude/skills", "glob": "*/SKILL.md", "unit": "dir"},
    {"id": "claude-agents", "agent": "claude", "label": "서브 에이전트", "dir": ".claude/agents", "glob": "**/*.md", "unit": "file"},
    {"id": "claude-commands", "agent": "claude", "label": "명령", "dir": ".claude/commands", "glob": "**/*.md", "unit": "file"},
    {"id": "claude-hooks", "agent": "claude", "label": "훅", "dir": ".claude/hooks", "glob": "*.json", "unit": "hook"},
    {"id": "copilot-md", "agent": "copilot", "label": "copilot-instructions.md", "dir": ".github", "glob": "copilot-instructions.md", "unit": "file"},
    {"id": "copilot-instructions", "agent": "copilot", "label": "지침", "dir": ".github/instructions", "glob": "**/*.instructions.md", "unit": "file"},
    {"id": "copilot-prompts", "agent": "copilot", "label": "프롬프트", "dir": ".github/prompts", "glob": "*.prompt.md", "unit": "file"},
    {"id": "copilot-agents", "agent": "copilot", "label": "사용자 지정 에이전트", "dir": ".github/agents", "glob": "*.md", "unit": "file"},
    {"id": "copilot-skills", "agent": "copilot", "label": "스킬", "dir": ".github/skills", "glob": "*/SKILL.md", "unit": "dir"},
    {"id": "copilot-hooks", "agent": "copilot", "label": "훅", "dir": ".github/hooks", "glob": "*.json", "unit": "hook"},
]
RESERVED_BY_ID = {k["id"]: k for k in RESERVED}
CLAUDE_SETTINGS = ".claude/settings.local.json"
HOOK_STATE = "context/claude-hooks.json"
CODEX_HOOKS = ".codex/hooks.json"           # Codex reads it in a trusted project (after /hooks review)
HOOK_DIR_TOKEN = "${DWOOKIT_HOOK_DIR}"      # in a hook command: the absolute path of .claude/hooks/<name>/


def _kind_items(base: Path, kind: dict) -> list[Path]:
    """Item paths for one kind under base (a library or a repository folder): files, skill folders or hook files."""
    d = base / kind["dir"] if kind["dir"] else base
    if not d.is_dir():
        return []
    found = [p for p in d.glob(kind["glob"]) if p.is_file() and not (set(p.relative_to(base).parts) & SKIP)]
    if kind["unit"] == "dir":
        found = [p.parent for p in found]
    return sorted(set(found))


def kind_applies(kind: dict, targets: list[str]) -> bool:
    """'both' (common: AGENTS.md) goes with any agent; otherwise one agent or a comma list."""
    if kind["agent"] == "both":
        return bool(targets)
    return bool(set(kind["agent"].split(",")) & set(targets))


def kind_of(rel: str) -> dict | None:
    """The reserved kind a library path belongs to (the longest folder that matches)."""
    best = None
    for k in RESERVED:
        if k["unit"] == "dir":
            ok = rel.startswith(k["dir"] + "/") and rel.count("/") == k["dir"].count("/") + 1
        elif k["dir"]:
            tail = rel[len(k["dir"]) + 1:]
            deep = k["glob"].startswith("**/")
            ok = rel.startswith(k["dir"] + "/") and (deep or "/" not in tail) and \
                 fnmatch.fnmatch(tail.rsplit("/", 1)[-1], k["glob"][3:] if deep else k["glob"])
        else:
            ok = rel == k["glob"]
        if ok and (best is None or len(k["dir"]) > len(best["dir"])):
            best = k
    return best


def reserved_items(root: Path) -> list[dict]:
    out = []
    for k in RESERVED:
        for p in _kind_items(root, k):
            rel = p.relative_to(root).as_posix()
            if kind_of(rel) is not k:
                continue   # e.g. .github/copilot-instructions.md is not a .github/instructions file
            main = p / "SKILL.md" if k["unit"] == "dir" else p
            files = [f for f in p.rglob("*") if f.is_file()] if p.is_dir() else [p]
            if k["unit"] == "hook" and (p.parent / p.stem).is_dir():
                files += [f for f in (p.parent / p.stem).rglob("*") if f.is_file()]
            desc, title = "", ""
            if main.suffix == ".md":
                fm, body = split_front_matter(read_md(main))
                desc = fm_value(fm, "description") or first_sentence(body)
                title = fm_value(fm, "name") or heading(body)
            else:
                try:
                    events = sorted((json.loads(main.read_text(encoding="utf-8-sig")).get("hooks") or {}).keys())
                    desc = "이벤트: " + ", ".join(events) if events else ""
                except (OSError, ValueError, AttributeError):
                    desc = "JSON을 읽을 수 없습니다"
            out.append({"path": rel, "kind": k["id"], "agent": k["agent"], "name": p.name, "title": title,
                        "description": desc, "files": len(files), "bytes": sum(f.stat().st_size for f in files)})
    return out


def init_library(root: Path) -> list[str]:
    made = []
    for d in ["instructions", "skills"] + sorted({k["dir"] for k in RESERVED if k["dir"]}):
        if not (root / d).is_dir():
            (root / d).mkdir(parents=True, exist_ok=True)
            made.append(d)
    return [f"{root}" + (f" (created {', '.join(made)})" if made else "")]


def _fix_front_matter(kind: dict, text: str, name: str) -> tuple[str, list[str]]:
    """What each agent needs in the front matter: Claude subagents name + description, Copilot agents a description,
    Copilot path instructions applyTo."""
    need = {"claude-agents": ("name", "description"), "copilot-agents": ("description",),
            "copilot-instructions": ("applyTo",)}.get(kind["id"])
    if not need:
        return text, []
    fm, body = split_front_matter(text)
    notes = []
    for key in need:
        if fm_value(fm, key):
            continue
        value = {"name": name, "applyTo": "**"}.get(key) or first_sentence(body) or name
        fm = fm_set(fm, key, value[:1024])
        notes.append(f"front matter '{key}' was missing: set to {value[:60]!r}")
    return "---\n" + "\n".join(fm) + "\n---\n\n" + body.lstrip("\n"), notes


def _dest_name(kind: dict, src: Path, name: str | None) -> str:
    if kind["dir"] == "" or kind["id"] == "copilot-md":
        return kind["glob"]
    suffix = {"copilot-instructions": ".instructions.md", "copilot-prompts": ".prompt.md", "copilot-agents": ".agent.md",
              "claude-hooks": ".json", "copilot-hooks": ".json"}.get(kind["id"], ".md")
    stem = src.name
    for s in (".instructions.md", ".prompt.md", ".agent.md", ".chatmode.md", ".md", ".json", ".txt", ".markdown"):
        if stem.lower().endswith(s):
            stem = stem[: -len(s)]
            break
    return slug(name or stem) + suffix


def add_reserved(root: Path, kind_id: str, src: Path, name: str | None = None) -> tuple[str, list[str]]:
    kind = RESERVED_BY_ID.get(kind_id)
    if not kind:
        raise LibraryError(f"unknown kind '{kind_id}' (one of: {', '.join(RESERVED_BY_ID)})")
    if kind["unit"] == "dir":
        # a skill: the same checks as add-skill, into this agent's skills folder
        n, notes = add_skill(root, src, name, dest_base=root / kind["dir"])
        return f"{kind['dir']}/{n}", notes
    if not src.is_file():
        raise LibraryError(f"{src}: not a file")
    if src.stat().st_size > MAX_INSTRUCTION:
        raise LibraryError(f"{src.name}: larger than {MAX_INSTRUCTION // 1024} KB")
    dest = root / kind["dir"] / _dest_name(kind, src, name)
    notes = []
    if kind["unit"] == "hook":
        try:
            data = json.loads(src.read_text(encoding="utf-8-sig"))
        except ValueError as e:
            raise LibraryError(f"{src.name}: not JSON ({e})")
        if not isinstance(data, dict) or not isinstance(data.get("hooks"), dict):
            raise LibraryError(f"{src.name}: a hooks file is {{\"hooks\": {{\"<event>\": [...]}}}}")
        if kind["id"] == "copilot-hooks" and "version" not in data:
            data = {"version": 1, **data}
            notes.append("'version': 1 added (GitHub Copilot hooks files need it)")
        text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    else:
        if src.suffix.lower() not in (".md", ".txt", ".markdown"):
            raise LibraryError(f"{src.name}: a Markdown file (.md) is expected here")
        text = read_md(src)
        if not split_front_matter(text)[1].strip():
            raise LibraryError(f"{src.name}: empty")
        text, notes = _fix_front_matter(kind, text, dest.name.split(".")[0])
    rel = dest.relative_to(root).as_posix()
    notes.insert(0, f"{rel}: {'replaced' if dest.exists() else 'added'}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(text.rstrip("\n") + "\n", encoding="utf-8", newline="\n")
    return rel, notes


def import_reserved(root: Path, src: Path) -> list[str]:
    """Copies every reserved file and skill folder found in a repository-shaped folder (or a zip of one)."""
    notes = []
    with tempfile.TemporaryDirectory(prefix="dwookit-import-") as t:
        base = src
        if src.is_file() and src.suffix.lower() == ".zip":
            with zipfile.ZipFile(src) as z:
                for info in z.infolist():
                    p = Path(info.filename)
                    if p.is_absolute() or ".." in p.parts or ":" in info.filename:
                        raise LibraryError(f"{src.name}: unsafe path inside the zip ({info.filename})")
                if sum(i.file_size for i in z.infolist()) > MAX_SKILL_BYTES:
                    raise LibraryError(f"{src.name}: more than {MAX_SKILL_BYTES // (1024 * 1024)} MB unpacked")
                z.extractall(t)
            base = Path(t)
            subs = [p for p in base.iterdir()]
            if len(subs) == 1 and subs[0].is_dir() and not any((base / k["dir"]).exists() for k in RESERVED if k["dir"]):
                base = subs[0]
        if not base.is_dir():
            raise LibraryError(f"{src}: not a folder or zip")
        for k in RESERVED:
            for p in _kind_items(base, k):
                rel = p.relative_to(base).as_posix()
                if kind_of(rel) is not k:
                    continue
                dest = root / rel
                if p.is_dir() or (k["unit"] == "hook" and (p.parent / p.stem).is_dir()):
                    tree = p if p.is_dir() else p.parent / p.stem
                    target = root / tree.relative_to(base)
                    if target.exists():
                        shutil.rmtree(target)
                    shutil.copytree(tree, target, ignore=shutil.ignore_patterns(*SKIP))
                if p.is_file():
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(p, dest)
                notes.append(f"{rel}: imported")
    if not notes:
        raise LibraryError(f"{src.name}: no reserved agent files found (AGENTS.md, CLAUDE.md, .claude/..., .github/...)")
    return notes


def remove_reserved(root: Path, rel: str) -> list[str]:
    kind = kind_of(rel)
    path = root / rel
    if not kind or not path.exists() or ".." in Path(rel).parts:
        raise LibraryError(f"'{rel}' is not in the library")
    shutil.rmtree(path) if path.is_dir() else path.unlink()
    if kind["unit"] == "hook" and (path.parent / path.stem).is_dir():
        shutil.rmtree(path.parent / path.stem)
    s = load_settings(root)
    s["defaults"]["files"] = [n for n in s["defaults"]["files"] if n != rel]
    save_settings(root, s)
    return [f"'{rel}' removed from the library (projects keep their copy until their selection changes)"]


def hook_sets(f: Path, project: Path) -> dict | None:
    """The "hooks" of a hook file ({"hooks": {event: [groups]}}), with ${DWOOKIT_HOOK_DIR} in any string replaced by
    the absolute path of the folder its scripts are copied to (.claude/hooks/<name>/): every agent then finds the script
    without a variable of its own (Copilot and Codex do not set CLAUDE_PROJECT_DIR). None: not JSON."""
    try:
        data = json.loads(f.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    hooks = data.get("hooks") if isinstance(data, dict) else None
    if not isinstance(hooks, dict):
        return {}
    folder = Path(os.path.abspath(project / RESERVED_BY_ID["claude-hooks"]["dir"] / f.stem)).as_posix()

    def sub(v):
        if isinstance(v, str):
            return v.replace(HOOK_DIR_TOKEN, folder)
        if isinstance(v, dict):
            return {k: sub(x) for k, x in v.items()}
        if isinstance(v, list):
            return [sub(x) for x in v]
        return v
    return sub(hooks)


def _sync_codex_hooks(project: Path, hook_files: list[Path], tracked, before: set[str]) -> tuple[list[str], list[str]]:
    """Codex reads hooks from .codex/hooks.json in a trusted project, in the same shape as Claude Code's settings
    ("hooks": {event: [{matcher, hooks: [{type, command, timeout}]}]}). dwookit writes the file only when the project has
    none, or has the one dwookit wrote before (in installed.json, and git does not track it); no hooks: dwookit's goes.
    Returns (notes, paths written)."""
    notes = []
    f = project / CODEX_HOOKS
    ours = CODEX_HOOKS in before and not tracked(CODEX_HOOKS)
    hooks: dict = {}
    for hf in hook_files:
        for event, groups in (hook_sets(hf, project) or {}).items():
            for g in groups if isinstance(groups, list) else []:
                if g not in hooks.setdefault(event, []):
                    hooks[event].append(g)
    if not hooks:
        if f.exists() and ours:
            f.unlink()
            notes.append(f"{CODEX_HOOKS}: removed")
            _remove_empty_up(project, f.parent)
        return notes, []
    if f.exists() and not ours:
        notes.append(f"{CODEX_HOOKS} exists and is not dwookit's: left alone (Codex hooks not added)")
        return notes, []
    text = json.dumps({"hooks": hooks}, ensure_ascii=False, indent=2) + "\n"
    if not f.exists() or f.read_text(encoding="utf-8-sig") != text:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8", newline="\n")
        notes.append(f"{CODEX_HOOKS}: written (Codex runs it in a trusted project after you review it with /hooks)")
    return notes, [CODEX_HOOKS]


def _merge_claude_hooks(project: Path, forge: Path, hook_files: list[Path], tracked) -> tuple[list[str], bool]:
    """Claude Code reads hooks from settings files: the selected hook sets go into .claude/settings.local.json (the
    local, not committed one; GitHub Copilot CLI and VS Code read it too). What dwookit added is kept in
    __dwookit/context/claude-hooks.json so it can take exactly that out again. Returns (notes, whether dwookit created
    the settings file)."""
    notes = []
    state_file = forge / HOOK_STATE
    try:
        state = json.loads(state_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    settings_file = project / CLAUDE_SETTINGS
    if tracked(CLAUDE_SETTINGS):
        if hook_files:
            notes.append(f"{CLAUDE_SETTINGS} is committed to git: hooks not added")
        return notes, False
    try:
        settings = json.loads(settings_file.read_text(encoding="utf-8-sig")) if settings_file.exists() else {}
    except ValueError:
        if hook_files:
            notes.append(f"{CLAUDE_SETTINGS} is not valid JSON: hooks not added")
        return notes, bool(state.get("created"))
    created = bool(state.get("created")) or not settings_file.exists()
    hooks = settings.get("hooks") if isinstance(settings.get("hooks"), dict) else {}
    for event, groups in (state.get("added") or {}).items():   # take out what dwookit added last time
        hooks[event] = [g for g in hooks.get(event, []) if g not in groups]
        if not hooks[event]:
            del hooks[event]
    added = {}
    for f in hook_files:
        data = hook_sets(f, project)
        if data is None:
            notes.append(f"{f.name}: not JSON, skipped")
            continue
        for event, groups in data.items():
            for g in groups if isinstance(groups, list) else []:
                if g not in hooks.setdefault(event, []):
                    hooks[event].append(g)
                    added.setdefault(event, []).append(g)
    if hooks:
        settings["hooks"] = hooks
    else:
        settings.pop("hooks", None)
    if settings or not created:
        settings_file.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(settings, ensure_ascii=False, indent=2) + "\n"
        if not settings_file.exists() or settings_file.read_text(encoding="utf-8-sig") != text:
            settings_file.write_text(text, encoding="utf-8", newline="\n")
            notes.append(f"{CLAUDE_SETTINGS}: hooks {'updated' if added or state.get('added') else 'written'}")
    elif settings_file.exists():
        settings_file.unlink()
        notes.append(f"{CLAUDE_SETTINGS}: removed")
    if added:
        state_file.parent.mkdir(parents=True, exist_ok=True)
        state_file.write_text(json.dumps({"added": added, "created": created}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    elif state_file.exists():
        state_file.unlink()
    return notes, created and settings_file.exists()


def _read_installed(forge: Path) -> set[str]:
    """The paths the library wrote. installed.json lists everything dwookit wrote outside __dwookit ("paths": the
    git exclude block and uninstall read it); "library" is the library's part (the rest are the pointer files and the
    installed tools' contexts, not the library's to remove). An older file has "paths" only, all the library's."""
    try:
        data = json.loads((forge / "context" / "installed.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    return set(data["library"] if "library" in data else (data.get("paths") or []))


def sync_reserved(project: Path, forge: Path, files: list[str], targets: list[str], root: Path, tracked,
                  common: set[str], extra_hooks: list[Path] | None = None) -> tuple[list[str], list[str]]:
    """Copies the selected reserved items to the same paths in the project (folders created as needed) and removes
    the ones dwookit copied before that are no longer selected. common: what the library's common instructions and
    skills wrote this time (kept, and their skill folders are not taken twice). extra_hooks: the personal guidance's
    hook files (built-in packs and the personal pack: hooks/<name>.json, scripts in hooks/<name>/). Their scripts go to
    .claude/hooks/<name>/ for any of Claude Code, Copilot and Codex; the sets are merged into
    .claude/settings.local.json for Claude Code and Copilot (which reads it too) and written to .codex/hooks.json for
    Codex. A library .claude/hooks/<name>.json stays Claude Code's."""
    notes, installed = [], []
    taken = {p.rstrip("/") for p in common if p.endswith("/")}
    before = _read_installed(forge)
    hook_files = []
    for rel in dict.fromkeys(files):
        kind = kind_of(rel)
        if not kind:
            notes.append(f"'{rel}' is not a reserved agent path: skipped")
            continue
        if not kind_applies(kind, targets):
            continue
        src = root / rel
        if not src.exists():
            notes.append(f"'{rel}' is not in the library: skipped")
            continue
        if kind["id"] == "claude-hooks":
            hook_files.append(src)
            extra = src.parent / src.stem
            if extra.is_dir():
                rels = [(extra, extra.relative_to(root).as_posix())]
            else:
                continue
        else:
            rels = [(src, rel)]
            if kind["unit"] == "hook" and (src.parent / src.stem).is_dir():
                rels.append((src.parent / src.stem, (src.parent / src.stem).relative_to(root).as_posix()))
        for s, r in rels:
            dest = project / r
            if s.is_dir():
                key = r + "/"
                if r in taken:
                    notes.append(f"{r}: a library skill of the same name is already applied there; skipped")
                    continue
                if dest.exists() and (not _is_ours_dir(dest) or tracked(r)):
                    notes.append(f"{r} exists and is not dwookit's: left alone")
                    continue
                if dest.exists():
                    shutil.rmtree(dest)
                shutil.copytree(s, dest, ignore=shutil.ignore_patterns(*SKIP))
                (dest / MANAGED).write_text("Copied by dwookit from its library; removed by __dwookit.bat uninstall.\n", encoding="utf-8")
                installed.append(key)
            else:
                if dest.exists() and (r not in before or tracked(r)):
                    notes.append(f"{r} exists and is not dwookit's: left alone")
                    continue
                data = s.read_bytes()
                if not dest.exists() or dest.read_bytes() != data:
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(data)
                    notes.append(f"{r}: written")
                installed.append(r)
    pack_hooks = list(extra_hooks or [])
    on = set(targets)
    for src in pack_hooks if on & {"claude", "copilot", "codex"} else []:
        extra, r = src.parent / src.stem, f"{RESERVED_BY_ID['claude-hooks']['dir']}/{src.stem}"
        if not extra.is_dir():
            continue
        dest = project / r
        if r + "/" in installed:
            notes.append(f"{r}: a library hook of the same name is already applied there; the personal scripts skipped")
            continue
        if dest.exists() and (not _is_ours_dir(dest) or tracked(r)):
            notes.append(f"{r} exists and is not dwookit's: left alone")
            continue
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(extra, dest, ignore=shutil.ignore_patterns(*SKIP))
        (dest / MANAGED).write_text("Copied by dwookit from its personal guidance; removed by __dwookit.bat uninstall.\n", encoding="utf-8")
        installed.append(r + "/")
    settings_hooks = (hook_files if "claude" in on else []) + (pack_hooks if on & {"claude", "copilot"} else [])
    hook_notes, created = _merge_claude_hooks(project, forge, settings_hooks, tracked)
    notes += hook_notes
    if created:
        installed.append(CLAUDE_SETTINGS)
    codex_notes, codex_paths = _sync_codex_hooks(project, pack_hooks if "codex" in on else [], tracked, before)
    notes += codex_notes
    installed += codex_paths
    # what dwookit copied before and is no longer selected
    keep = set(installed)
    for r in sorted(before - keep):
        if r == CLAUDE_SETTINGS or r in common or tracked(r.rstrip("/")):
            continue
        if not kind_of(r.rstrip("/")) and not any(r.startswith(k["dir"] + "/") for k in RESERVED if k["unit"] == "hook"):
            continue
        dest = project / r.rstrip("/")
        if r.endswith("/"):
            if dest.is_dir() and _is_ours_dir(dest):
                shutil.rmtree(dest, ignore_errors=True)
                notes.append(f"{r.rstrip('/')}: removed")
        elif dest.is_file():
            dest.unlink()
            notes.append(f"{r}: removed")
        _remove_empty_up(project, dest.parent)
    return notes, installed


def _remove_empty_up(project: Path, d: Path):
    """Removes empty folders from d up to (not including) the project."""
    try:
        while d != project and project in d.parents and d.is_dir() and not any(d.iterdir()):
            d.rmdir()
            d = d.parent
    except OSError:
        pass


# ------------------------------------------------------------------------------------------------ projects

def instruction_copy(forge: Path, name: str) -> Path:
    return forge / "context" / "instructions" / f"{name}.md"


def copilot_instruction(project: Path, name: str) -> Path:
    return project / ".github" / "instructions" / f"{COPILOT_PREFIX}{name}.instructions.md"


def skill_dirs(project: Path) -> dict[Path, set[str]]:
    """Each agent skills folder and the agents that read it (Codex and Gemini CLI share .agents/skills)."""
    out: dict[Path, set[str]] = {}
    for t, a in dwookit_context.AGENTS.items():
        out.setdefault(project / a["skills"], set()).add(t)
    return out


def _is_ours_dir(d: Path) -> bool:
    return (d / MANAGED).exists()


def _is_ours_file(f: Path) -> bool:
    try:
        return INSTRUCTION_MARK in f.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return False


def _remove_empty(*dirs: Path):
    for d in dirs:
        try:
            if d.is_dir() and not any(d.iterdir()):
                d.rmdir()
        except OSError:
            pass


def sync_project(project: Path, forge: Path, sel: dict, root: Path, tracked,
                 personal: dict | None = None) -> tuple[list[str], list[str], list[str]]:
    """Makes the project match the selection. Returns (notes, Claude import lines, paths written outside __dwookit).
    tracked(rel) says whether git tracks a path: such files are never changed.
    personal: the personal pack (dwookit_personal.collect): its instructions, skills and Claude hooks are added to every
    selection and go only where the library's own instructions, skills and hooks go (CLAUDE.local.md block,
    git-excluded copies, .claude/settings.local.json), never to a team file."""
    notes, imports, installed = [], [], []
    targets = [t for t in sel.get("targets", []) if t in TARGETS]
    personal = personal or {}
    p_instr = dict(personal.get("instructions") or {})       # copy name (personal-<n>) -> file
    p_skills = dict(personal.get("skills") or {})            # skill name -> folder
    names_i = list(dict.fromkeys(list(sel.get("instructions", [])) + list(p_instr)))
    for n in sel.get("skills", []):
        if n in p_skills:
            notes.append(f"skill '{n}': the personal pack has one of the same name; the personal one is applied")
    names_s = list(dict.fromkeys(list(sel.get("skills", [])) + list(p_skills)))
    files = list(dict.fromkeys(sel.get("files", [])))
    # skill folders the reserved selection keeps (the common skills below must not take them away)
    reserved_dirs = {f for f in files if (kind_of(f) or {}).get("unit") == "dir"}

    # instructions: a copy under __dwookit/context/instructions (Claude imports it), a Copilot file per instruction
    cdir = forge / "context" / "instructions"
    for f in cdir.glob("*.md") if cdir.is_dir() else []:
        if f.stem not in names_i:
            f.unlink()
    for n in names_i:
        src = p_instr.get(n) or root / "instructions" / f"{n}.md"
        copy = instruction_copy(forge, n)
        if src.exists():
            fm, body = split_front_matter(read_md(src))
            copy.parent.mkdir(parents=True, exist_ok=True)
            copy.write_text(body.rstrip("\n") + "\n", encoding="utf-8", newline="\n")
        elif not copy.exists():
            notes.append(f"instruction '{n}' is not in the library: skipped")
            continue
        if targets:
            imports.append(f"@__dwookit/context/instructions/{n}.md")
    gi = project / ".github" / "instructions"
    for f in gi.glob(f"{COPILOT_PREFIX}*.instructions.md") if gi.is_dir() else []:
        n = f.name[len(COPILOT_PREFIX):-len(".instructions.md")]
        if _is_ours_file(f) and ("copilot" not in targets or n not in names_i) and not tracked(f.relative_to(project).as_posix()):
            f.unlink()
            notes.append(f"{f.relative_to(project).as_posix()}: removed")
    if "copilot" in targets:
        for n in names_i:
            copy = instruction_copy(forge, n)
            if not copy.exists():
                continue
            src = p_instr.get(n) or root / "instructions" / f"{n}.md"
            fm = split_front_matter(read_md(src))[0] if src.exists() else []
            dest = copilot_instruction(project, n)
            rel = dest.relative_to(project).as_posix()
            if dest.exists() and (not _is_ours_file(dest) or tracked(rel)):
                notes.append(f"{rel} exists and is not dwookit's: left alone")
                continue
            head = ["---", f"applyTo: {json.dumps(fm_value(fm, 'applyTo') or '**')}"]
            if fm_value(fm, "description"):
                head.append(f"description: {json.dumps(fm_value(fm, 'description'), ensure_ascii=False)}")
            text = "\n".join(head + ["---", INSTRUCTION_MARK, ""]) + read_md(copy)
            if not dest.exists() or read_md(dest) != text:
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(text, encoding="utf-8", newline="\n")
                notes.append(f"{rel}: written")
            installed.append(rel)

    # skills: a copy per agent folder, marked so only dwookit's copies are ever replaced or removed
    for base, readers in skill_dirs(project).items():
        on = bool(readers & set(targets))
        for d in sorted(base.iterdir()) if base.is_dir() else []:
            rel_d = d.relative_to(project).as_posix()
            if d.is_dir() and _is_ours_dir(d) and (not on or d.name not in names_s) and \
                    not (rel_d in reserved_dirs and on):
                shutil.rmtree(d, ignore_errors=True)
                notes.append(f"{d.relative_to(project).as_posix()}: removed")
        if not on:
            continue
        for n in names_s:
            src = p_skills.get(n) or root / "skills" / n
            dest = base / n
            rel = dest.relative_to(project).as_posix()
            if not src.is_dir():
                if dest.is_dir() and _is_ours_dir(dest):
                    installed.append(rel + "/")
                else:
                    notes.append(f"skill '{n}' is not in the library: skipped")
                continue
            if dest.exists() and (not _is_ours_dir(dest) or tracked(rel)):
                notes.append(f"{rel} exists and is not dwookit's: left alone")
                continue
            if dest.exists():
                shutil.rmtree(dest)
            shutil.copytree(src, dest, ignore=shutil.ignore_patterns(*SKIP))
            (dest / MANAGED).write_text(f"Copied by dwookit from its {'personal pack' if n in p_skills else 'library'}; "
                                        "removed by __dwookit.bat uninstall.\n", encoding="utf-8")
            installed.append(rel + "/")
        if names_s:
            who = ", ".join(TARGET_NAMES[t] for t in TARGETS if t in readers & set(targets))
            notes.append(f"{who} skills: {', '.join(names_s)}")
    r_notes, r_installed = sync_reserved(project, forge, files, targets, root, tracked, set(installed),
                                         extra_hooks=list(personal.get("hooks") or []))
    notes += r_notes
    installed += r_installed
    _remove_empty(project / ".claude" / "skills", project / ".claude", project / ".github" / "skills",
                  project / ".agents" / "skills", project / ".agents")
    return notes, imports, installed


def remove_from_project(project: Path, tracked) -> list[str]:
    """Removes every dwookit copy (Copilot instruction files, skill folders, reserved files, Claude hooks) whatever
    the selection was."""
    notes, _ = sync_reserved(project, project / "__dwookit", [], [], root_of(), tracked, set())
    gi = project / ".github" / "instructions"
    for f in gi.glob(f"{COPILOT_PREFIX}*.instructions.md") if gi.is_dir() else []:
        if _is_ours_file(f) and not tracked(f.relative_to(project).as_posix()):
            f.unlink()
            notes.append(f"{f.relative_to(project).as_posix()}: removed")
    for base in skill_dirs(project):
        for d in sorted(base.iterdir()) if base.is_dir() else []:
            if d.is_dir() and _is_ours_dir(d):
                shutil.rmtree(d, ignore_errors=True)
                notes.append(f"{d.relative_to(project).as_posix()}: removed")
    _remove_empty(project / ".claude" / "skills", project / ".claude", project / ".github" / "skills",
                  project / ".agents" / "skills", project / ".agents")
    return notes


# ------------------------------------------------------------------------------------------------ command line

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--system", type=Path, help="dwookit folder (default: the one this file is in)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("list")
    p.add_argument("--json", action="store_true")
    for name in ("add-instruction", "add-skill"):
        p = sub.add_parser(name)
        p.add_argument("path", type=Path)
        p.add_argument("--name")
    p = sub.add_parser("add")
    p.add_argument("--kind", required=True, choices=list(RESERVED_BY_ID))
    p.add_argument("path", type=Path)
    p.add_argument("--name")
    p = sub.add_parser("import")
    p.add_argument("path", type=Path)
    sub.add_parser("init")
    p = sub.add_parser("remove")
    p.add_argument("kind", choices=["instruction", "skill", "file"])
    p.add_argument("name")
    p = sub.add_parser("defaults")
    for k in ("instructions", "skills", "files", "targets"):
        p.add_argument(f"--{k}")
    args = ap.parse_args(argv)
    root = root_of(args.system)
    try:
        if args.cmd == "list":
            items = list_items(root)
            if args.json:
                print(json.dumps(items, ensure_ascii=False, indent=1))
                return 0
            print(f"library: {root}")
            print(f"agents : {', '.join(TARGET_NAMES[t] for t in items['targets']) or 'none'}")
            for kind in ("instructions", "skills"):
                print(f"{kind}: {len(items[kind])}")
                for i in items[kind]:
                    mark = "*" if i["name"] in items["defaults"][kind] else " "
                    print(f"  {mark} {i['name']:<28} {i['description'][:90]}")
            print(f"agent folders: {len(items['files'])}")
            for i in items["files"]:
                mark = "*" if i["path"] in items["defaults"]["files"] else " "
                print(f"  {mark} {i['path']:<48} {i['description'][:60]}")
            print("  (* applied by default when a project is connected)")
            return 0
        if args.cmd == "add-instruction":
            _, notes = add_instruction(root, args.path, args.name)
        elif args.cmd == "add-skill":
            _, notes = add_skill(root, args.path, args.name)
        elif args.cmd == "add":
            _, notes = add_reserved(root, args.kind, args.path, args.name)
        elif args.cmd == "import":
            notes = import_reserved(root, args.path)
        elif args.cmd == "init":
            notes = init_library(root)
        elif args.cmd == "remove":
            notes = remove_item(root, args.kind, args.name)
        else:
            notes = set_defaults(root, parse_list(args.instructions), parse_list(args.skills), parse_list(args.targets),
                                 parse_list(args.files))
    except (LibraryError, OSError, zipfile.BadZipFile) as e:
        print(f"library: ERROR: {e}", file=sys.stderr)
        return 1
    for n in notes:
        print(f"library: {n}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())

"""dwookit personal guidance: the built-in packs that ship with dwookit and the user's own personal pack, applied to
every connected project, always, and only where personal settings go. The team's guidance in the project is never
touched.

    <dwookit>/packs/<pack>/              built-in packs, part of dwookit (DWOOKIT_PACKS points somewhere else);
        instructions/<name>.md           on unless turned off (personal off <pack>); copies named <pack>-<name>
        skills/<name>/SKILL.md
        hooks/<name>.json (+ <name>/)
        source.json, README.md           where the pack comes from (best-practice: claude-code-best-practice)
    <dwookit>/personal/                  the user's own pack (git-ignored; DWOOKIT_PERSONAL points somewhere else)
        instructions/<name>.md           personal instructions (Markdown; front matter applyTo/description optional)
        skills/<name>/SKILL.md           personal skills (front matter name + description)
        hooks/<name>.json                hooks: {"hooks": {"PreToolUse": [...], ...}} (Claude Code format, which Copilot
                                         and Codex read too); the scripts they run go in hooks/<name>/ and are copied to
                                         .claude/hooks/<name>/ in the project. ${DWOOKIT_HOOK_DIR} in a command becomes
                                         that folder's absolute path (every agent finds the script without its own
                                         variables)
        settings.json                    {"packs": {"<pack>": false}}: built-in packs turned off on this PC

A personal skill or hook with the same name as a built-in pack's replaces it.

What a connected project gets (lens_agent.py install_pointers -> lens_library.sync_project), on every agent write
(connect, update, analyze, bp export, agent use, tool install|update|remove), whatever the library selection is:

    instructions   __dwookit/context/instructions/<copy>.md (personal-<name>, <pack>-<name>):
                   Claude Code   imported by the CLAUDE.local.md block (a personal file)
                   Copilot       .github/instructions/dwookit-<copy>.instructions.md (git-excluded)
                   Codex         named by dwookit's AGENTS.md; where the project has its own AGENTS.md, by
                                 .codex/config.toml developer_instructions (git-excluded, dwookit's)
                   Gemini CLI    imported by dwookit's GEMINI.md (only where dwookit wrote it)
    skills         the agents' skill folders (.claude/skills/<name>/ ...): git-excluded copies with dwookit's marker
    hooks          scripts copied to .claude/hooks/<name>/ (git-excluded); the hook sets merged into
                   .claude/settings.local.json (Claude Code, and Copilot CLI / VS Code, which read it too) and written
                   to .codex/hooks.json (Codex: trusted projects, after /hooks review)

Never written for it: CLAUDE.md, an AGENTS.md or GEMINI.md that is not dwookit's, .claude/settings.json,
.github/copilot-instructions.md, a .codex file that is not dwookit's, or anything git tracks. Those are the team's.

    python dwookit_personal.py list [--json]
    python dwookit_personal.py init          creates the personal folders and a README
    python dwookit_personal.py path
    python dwookit_personal.py on|off <pack> turns a built-in pack on or off on this PC

Standard library only, no network.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

SYSTEM = Path(__file__).resolve().parent.parent
PREFIX = "personal-"          # instruction copies: __dwookit/context/instructions/personal-<name>.md
PERSONAL = "personal"         # origin of the user's own items
SETTINGS = "settings.json"
NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
TEAM_FILES = ("CLAUDE.md", "AGENTS.md", "GEMINI.md", ".claude/settings.json", ".github/copilot-instructions.md")
HOOK_DIR_TOKEN = "${DWOOKIT_HOOK_DIR}"

README = """# dwookit 개인 지침

이 폴더의 내용은 dwookit로 연결한 모든 프로젝트에 **항상** 적용됩니다. dwookit에 들어 있는 기본 지침
(`<dwookit>/packs`, 예: best-practice)도 함께 들어갑니다. 개인 위치에만 들어가고 팀 지침(커밋된 CLAUDE.md,
AGENTS.md, GEMINI.md, .claude/settings.json, .github/copilot-instructions.md, git이 추적하는 파일)은 건드리지 않습니다.

| 이 폴더 | 프로젝트에 들어가는 곳 |
|---|---|
| `instructions/<이름>.md` | Claude Code: `CLAUDE.local.md`의 dwookit 블록이 불러옴. Copilot: `.github/instructions/dwookit-personal-<이름>.instructions.md`. Codex: dwookit가 만든 `AGENTS.md`, 팀 `AGENTS.md`가 있으면 `.codex/config.toml` (모두 git에서 숨김) |
| `skills/<이름>/SKILL.md` | `.claude/skills/<이름>/`, `.github/skills/<이름>/`, `.agents/skills/<이름>/` (git에서 숨김) |
| `hooks/<이름>.json` | 훅 (Claude Code 형식). `.claude/settings.local.json`에 합치고(Copilot도 읽음) Codex용 `.codex/hooks.json`에도 씀. 스크립트는 `hooks/<이름>/`에 두면 `.claude/hooks/<이름>/`로 복사. 명령의 `${DWOOKIT_HOOK_DIR}`는 그 폴더의 절대 경로로 바뀜 |
| `settings.json` | `{"packs": {"best-practice": false}}`처럼 이 PC에서 끈 기본 지침 (`personal off best-practice`가 씀) |

기본 지침과 같은 이름의 훅·스킬을 여기 두면 이쪽이 대신 들어갑니다.
바꾼 내용은 다음에 dwookit가 프로젝트의 AI 안내를 다시 쓸 때(연결, 업데이트, 분석, `agent refresh`) 반영됩니다.
이 폴더는 dwookit 저장소에 올라가지 않습니다(.gitignore).
"""


def root_of() -> Path:
    """<dwookit>/personal; DWOOKIT_PERSONAL points somewhere else (tests, another folder)."""
    env = os.environ.get("DWOOKIT_PERSONAL")
    return Path(env) if env else SYSTEM / "personal"


def packs_root() -> Path:
    """<dwookit>/packs, the built-in packs; DWOOKIT_PACKS points somewhere else (tests)."""
    env = os.environ.get("DWOOKIT_PACKS")
    return Path(env) if env else SYSTEM / "packs"


def builtin_names(packs: Path | None = None) -> list[str]:
    packs = packs if packs is not None else packs_root()
    return sorted(d.name for d in packs.iterdir() if d.is_dir() and NAME_RE.match(d.name)) if packs.is_dir() else []


def load_settings(root: Path | None = None) -> dict:
    root = root if root is not None else root_of()
    try:
        data = json.loads((root / SETTINGS).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def pack_on(name: str, root: Path | None = None) -> bool:
    packs = load_settings(root).get("packs")
    return not (isinstance(packs, dict) and packs.get(name) is False)


def set_pack(name: str, on: bool, root: Path | None = None) -> Path:
    root = root if root is not None else root_of()
    data = load_settings(root)
    packs = data.get("packs") if isinstance(data.get("packs"), dict) else {}
    if on:
        packs.pop(name, None)
    else:
        packs[name] = False
    if packs:
        data["packs"] = packs
    else:
        data.pop("packs", None)
    f = root / SETTINGS
    if data:
        root.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    elif f.exists():
        f.unlink()
    return f


def _hook_events(f: Path) -> list[str]:
    try:
        return sorted(json.loads(f.read_text(encoding="utf-8-sig")).get("hooks") or {})
    except (OSError, ValueError, AttributeError):
        return []


def _scan(folder: Path, prefix: str, origin: str, out: dict):
    """One pack folder into out. A later folder (the personal pack) replaces an earlier one's skill or hook of the
    same name."""
    label = "personal" if origin == PERSONAL else f"pack '{origin}'"
    idir = folder / "instructions"
    for f in sorted(idir.glob("*.md")) if idir.is_dir() else []:
        if not NAME_RE.match(f.stem):
            out["notes"].append(f"{label} instruction '{f.name}': name must be lowercase letters, digits and hyphens; skipped")
            continue
        out["instructions"][prefix + f.stem] = f
        out["items"].append({"kind": "instruction", "name": f.stem, "key": prefix + f.stem, "origin": origin, "file": f})
    sdir = folder / "skills"
    for d in sorted(sdir.iterdir()) if sdir.is_dir() else []:
        if not d.is_dir():
            continue
        if not NAME_RE.match(d.name) or not (d / "SKILL.md").is_file():
            out["notes"].append(f"{label} skill '{d.name}': needs a lowercase-hyphen name and a SKILL.md; skipped")
            continue
        if d.name in out["skills"]:
            out["notes"].append(f"skill '{d.name}': the {label} one replaces the one before it")
            out["items"] = [i for i in out["items"] if not (i["kind"] == "skill" and i["key"] == d.name)]
        out["skills"][d.name] = d
        out["items"].append({"kind": "skill", "name": d.name, "key": d.name, "origin": origin, "file": d})
    hdir = folder / "hooks"
    for f in sorted(hdir.glob("*.json")) if hdir.is_dir() else []:
        try:
            data = json.loads(f.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            out["notes"].append(f"{label} hook '{f.name}': not JSON; skipped")
            continue
        if not isinstance(data, dict) or not isinstance(data.get("hooks"), dict) or not NAME_RE.match(f.stem):
            out["notes"].append(f"{label} hook '{f.name}': needs a lowercase-hyphen name and {{\"hooks\": {{...}}}}; skipped")
            continue
        if f.stem in out["_hooks"]:
            out["notes"].append(f"hook '{f.stem}': the {label} one replaces the one before it")
            out["items"] = [i for i in out["items"] if not (i["kind"] == "hook" and i["key"] == f.stem)]
        out["_hooks"][f.stem] = f
        out["items"].append({"kind": "hook", "name": f.stem, "key": f.stem, "origin": origin, "file": f})


def collect(root: Path | None = None, packs: Path | None = None) -> dict:
    """What gets applied, as sync_project takes it: instructions {copy name: file}, skills {name: folder},
    hooks [json files], items (kind, name, origin, file) for display, packs (the built-in ones, on or off), and notes on
    what was skipped (bad names, missing SKILL.md, not JSON)."""
    root = root if root is not None else root_of()
    packs = packs if packs is not None else packs_root()
    out = {"root": root, "packsRoot": packs, "packs": [], "instructions": {}, "skills": {}, "hooks": [], "items": [],
           "notes": [], "_hooks": {}}
    for name in builtin_names(packs):
        on = pack_on(name, root)
        out["packs"].append({"name": name, "root": packs / name, "on": on})
        if on:
            _scan(packs / name, f"{name}-", name, out)
    if root.is_dir():
        _scan(root, PREFIX, PERSONAL, out)
    out["hooks"] = list(out.pop("_hooks").values())
    return out


def items_of(pack: dict, origin: str) -> list[dict]:
    return [i for i in pack["items"] if i["origin"] == origin]


def describe(items: list[dict]) -> str:
    return ", ".join(f"{i['kind']} {i['name']}" for i in items)


def summary(pack: dict) -> str:
    parts = []
    for p in pack["packs"]:
        if p["on"]:
            parts.append(f"built-in pack {p['name']}: {describe(items_of(pack, p['name'])) or 'empty'}")
    mine = items_of(pack, PERSONAL)
    if mine:
        parts.append(f"personal pack: {describe(mine)}")
    return "; ".join(parts) + " (personal places only)" if parts else ""


def init(root: Path) -> list[str]:
    made = []
    for d in (root, root / "instructions", root / "skills", root / "hooks"):
        if not d.is_dir():
            d.mkdir(parents=True, exist_ok=True)
            made.append(str(d))
    readme = root / "README.md"
    if not readme.exists():
        readme.write_text(README, encoding="utf-8", newline="\n")
        made.append(str(readme))
    return made


def as_json(pack: dict) -> dict:
    def item(i):
        d = {"kind": i["kind"], "name": i["name"], "origin": i["origin"], "file": str(i["file"])}
        if i["kind"] == "hook":
            d["events"] = _hook_events(i["file"])
        return d
    mine = items_of(pack, PERSONAL)
    return {
        "root": str(pack["root"]),
        "packsRoot": str(pack["packsRoot"]),
        "packs": [{"name": p["name"], "root": str(p["root"]), "on": p["on"],
                   "items": [item(i) for i in items_of(pack, p["name"])]} for p in pack["packs"]],
        "instructions": [{"name": i["name"], "file": str(i["file"])} for i in mine if i["kind"] == "instruction"],
        "skills": [{"name": i["name"], "folder": str(i["file"])} for i in mine if i["kind"] == "skill"],
        "hooks": [{"name": i["name"], "file": str(i["file"]), "events": _hook_events(i["file"])} for i in mine if i["kind"] == "hook"],
        "notes": pack["notes"],
        "teamFilesNeverTouched": list(TEAM_FILES),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="dwookit personal",
                                 description="the built-in packs and the personal pack applied to every connected project")
    sub = ap.add_subparsers(dest="cmd")
    p_list = sub.add_parser("list")
    p_list.add_argument("--json", action="store_true")
    sub.add_parser("init")
    sub.add_parser("path")
    for verb in ("on", "off"):
        sub.add_parser(verb).add_argument("pack")
    args = ap.parse_args(argv)
    root = root_of()
    if args.cmd == "init":
        made = init(root)
        print(f"personal pack: {root}" + ("" if made else " (already there)"))
        for m in made:
            print(f"  created {m}")
        return 0
    if args.cmd == "path":
        print(root)
        return 0
    if args.cmd in ("on", "off"):
        names = builtin_names()
        if args.pack not in names:
            print(f"personal: no built-in pack '{args.pack}' (packs: {', '.join(names) or 'none'})", file=sys.stderr)
            return 1
        f = set_pack(args.pack, args.cmd == "on", root)
        print(f"built-in pack {args.pack}: {args.cmd} ({f}); projects get the change at their next agent write "
              "(connect, update, analyze, agent refresh)")
        return 0
    pack = collect(root)
    if getattr(args, "json", False):
        print(json.dumps(as_json(pack), ensure_ascii=False, indent=1))
        return 0
    print("applied to every connected project, in personal places only; team files are never touched")
    for p in pack["packs"]:
        print(f"built-in pack {p['name']}: {'on' if p['on'] else 'off (personal on ' + p['name'] + ')'} ({p['root']})")
        for i in items_of(pack, p["name"]) if p["on"] else []:
            print(f"  {i['kind']:<12} {i['name']}" + (f" ({', '.join(_hook_events(i['file']))})" if i["kind"] == "hook" else ""))
    print(f"personal pack: {root}{'' if root.is_dir() else ' (not created yet: personal init)'}")
    mine = items_of(pack, PERSONAL)
    for i in mine:
        print(f"  {i['kind']:<12} {i['name']}" + (f" ({', '.join(_hook_events(i['file']))})" if i["kind"] == "hook" else ""))
    for note in pack["notes"]:
        print(f"  ! {note}")
    if not mine:
        print("  (empty)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

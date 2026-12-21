---
name: dwookit-bridge
description: Use the dwookit MCP tools (DwoBridge, installed in this project) to answer questions about this Unreal project's Blueprints, assets, the level open in the Unreal Editor and its log, without opening exported files or asking the user to look. Use when the user asks about a Blueprint, where something is used, what is in the level, a property value, or recent editor errors.
---
# DwoBridge: dwookit's MCP server

DwoBridge is an MCP server named `dwookit`. `dwookit_status` and `bp_*` answer from dwookit's result files with the
Unreal Editor closed; the editor tools read the editor the user has open. If its tools are not in your tool list, the user has not registered it with you: they run
`__dwookit.bat bridge register claude` (Claude Code) or `__dwookit.bat bridge register show` (settings to paste
for Copilot, Codex, Gemini CLI), then start a new session.

## Order (cheapest first)
1. `dwookit_status`: engine, installed dwookit tools, whether the Blueprint export is older than the assets.
2. `bp_find` with part of a name: which tracked Blueprint holds it.
3. `bp_context` with a Blueprint name: its exported files and which part holds each event and function.
4. `bp_refs` with a symbol (`Health`, `BP_Player.Health`): every read, write, call, bind, cast and spawn.
5. Only then open the one part file these answers name. Do not read the whole export.
The `bp_*` tools exist only when DwoLens is installed. If an answer says the export is stale or missing, tell the
user to run `__dwookit.bat bp export` with the editor closed; do not guess from old files.

## The open editor (only when the question is about its current state)
- `editor_state`: map, Play In Editor, unsaved packages, open asset editors, selection.
- `level_actors` (filter by `class`, `name`, `folder`), then `object_get` with the actor label. Light intensity,
  mobility and the like live on components: pass `component` (the answer lists the component names).
- `asset_find` (`path`, `class`, `name`) and `asset_info` (`path`): registry facts; for a Blueprint's logic prefer
  `bp_context` or the `dwookitExport` file it names.
- `log_tail` (`level`: warning or error): only the lines since your last call.
- Lists are paged: pass the `next` of an answer as `cursor`.
- If the editor is closed the tools say so: ask the user to open it, do not start it yourself.

## Changing the editor (only when the user allows editing)
The tools `object_set`, `actor_spawn`, `actor_delete`, `bp_compile`, `pie_start`, `pie_stop`, `undo` and `save`
appear only after the user allows editing in the dwookit window. If they are missing, say what you would change
and that the user can allow editing (tools > DwoBridge); never ask them to edit `bridge.json` for you.
- Change only what the user asked for. Read first (`object_get`, `level_actors`), then change, then read again.
- `object_set`: `values` takes text as the Details panel would (`"1.5"`, `"(R=1,G=0,B=0,A=1)"`, `"Movable"`); actors
  also take `location`, `rotation` (pitch yaw roll), `scale` as `"X Y Z"`. Properties of lights, meshes and the like
  are on components: pass `component`.
- Each change is one undoable step the user sees as a notification. `undo` takes back only your own last change.
- Nothing is saved until `save`, and call `save` only when the user asked to save; list what is unsaved with
  `editor_state`. Tell the user which packages you changed and that they are not saved.
- Stop Play In Editor (`pie_stop`) before other edits; after `pie_start`, read `log_tail`.
- After `bp_compile` report errors from `messages`; do not try to fix graphs (no tool edits Blueprint graphs).

## Rules
- If the dwookit tools are gone or answer that DwoBridge is off, the user turned it off: work from the project
  files and do not ask them to turn it on unless the task needs the open editor.
- `Dwo` / `__dwookit.bat` editor commands (`Dwo set ...`) follow the same rules; never run `bridge allow edit`,
  `bridge on` or `path on` yourself: those are the user's switches.
- Without the editing tools nothing is changed or saved. Do not tell the user you changed something you did not.
- Answers are capped at 8000 characters; ask a narrower question instead of paging through everything.
- Every call is logged in `__dwookit/data/bridge/calls.jsonl` (the user sees it in the dwookit window).

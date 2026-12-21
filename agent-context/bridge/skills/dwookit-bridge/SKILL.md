---
name: dwookit-bridge
description: Use the dwookit MCP tools (DwoBridge, installed in this project) to answer questions about this Unreal project's Blueprints and dwookit state without opening exported files. Use when the user asks about a Blueprint, where a variable, function or event is used, or whether dwookit's results are current.
---
# DwoBridge: dwookit's MCP server

DwoBridge is an MCP server named `dwookit`. It answers from dwookit's result files, so the Unreal Editor may be
closed. If its tools are not in your tool list, the user has not registered it with you: they run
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

## Rules
- These tools only read. Nothing in this version reads or changes the open Unreal Editor.
- Answers are capped at 8000 characters; ask a narrower question instead of paging through everything.
- Every call is logged in `__dwookit/data/bridge/calls.jsonl` (the user sees it in the dwookit window).

---
name: dwookit-assist
description: Format Blueprint graphs, or find the ones that are not formatted, with DwoAssist (the user's Blueprint Assist, installed in this project). Use when the user asks to tidy, arrange or format Blueprint graphs or node layout, or after Blueprint edits the user wants laid out.
---
# DwoAssist: Blueprint graph formatting

Node positions are set by Blueprint Assist inside a real editor window, never by hand: do not compute node
coordinates or ask the user to drag nodes. Use DwoAssist.

## Commands (the user runs them with the Unreal Editor closed: they open the editor themselves and close it)
- `__dwookit.bat assist check [/Game/... ...]`: formats each graph, measures how far nodes moved, undoes it. Saves
  nothing. A graph whose nodes move is not formatted.
- `__dwookit.bat assist format [/Game/... ...]`: formats every event graph, function and macro and **saves the
  Blueprints**. Ask the user before suggesting it on many Blueprints.
- `__dwookit.bat assist status`: the last check and format.
With no path both use `/Game`. In Git Bash prefix the command with `MSYS_NO_PATHCONV=1`.
With the editor open, the user runs the same from the editor console (`DwoAssist.Check /Game/Folder`,
`DwoAssist.Format /Game/Path/BP_A`), the Blueprint editor toolbar (dwookit > 그래프 정리 (DwoAssist)) or a
Content Browser right-click.

## Results to read
- `__dwookit/data/assist/latest-check.json`, `latest-format.json`: which run is the latest.
- `__dwookit/data/assist/<check|format>-<time>.md`: summary, graphs with the most moved nodes first. Read this.
- `<check|format>-<time>.json` (`dwookit.assist/1`): per graph state, node count, moved nodes, max and mean move.
Data-only Blueprints and Blueprint interfaces have no graph to format and are skipped.

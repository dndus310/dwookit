---
name: dwookit-canvas
description: Build or change UMG Widget Blueprints by writing a DwoCanvas design file (*.dwocanvas.json, schema dwocanvas/2) and importing it with DwoCanvas (installed in this project). Use when the user wants a UI screen, menu, HUD or widget layout made or changed from a description, a mockup or another design file.
---
# DwoCanvas: design file -> Widget Blueprint

Widget Blueprints are binary assets: do not try to write them. Write a design file and let DwoCanvas build the
designer tree from it.

## Write the design file
- Format: `Plugins/__DwoCanvas/Schema/dwocanvas.schema.json` (dwocanvas/2). Start from a sample in
  `Plugins/__DwoCanvas/Samples/` (`sample_settings.dwocanvas.json` is v2).
- How each node maps to UMG widgets, roles and tokens: `Plugins/__DwoCanvas/README.md`.
- Keep the file in the project where the user wants it (for example `Design/<Screen>.dwocanvas.json`).

## Check, then import
1. `__dwookit.bat canvas-validate <file>`: schema and rule check in seconds, no engine. Fix every error it prints
   and run it again until it is clean.
2. `__dwookit.bat canvas-import <file>` (the user runs it with the Unreal Editor closed): creates or updates the
   Widget Blueprints. `--doc <Name>` imports one document only.
3. Read the report it prints (`Saved/DwoCanvas/Reports/*.txt`): written assets, errors and warnings.

Importing again updates only what changed in the design and keeps what was edited in Unreal. `--reset` overwrites
those Unreal edits too: only when the user asks for it.
The generated widgets use DwoCanvas's runtime module, so every PC that opens them needs DwoCanvas installed.

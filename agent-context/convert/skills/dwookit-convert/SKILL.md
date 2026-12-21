---
name: dwookit-convert
description: Move Blueprint logic into a C++ base class with DwoConvert (installed in this project) instead of writing that C++ by hand. Use when the user wants a Blueprint, or the heavy part of one, in C++, asks how much of a Blueprint can move to C++, or wants a Blueprint compared before and after such a move.
---
# DwoConvert: Blueprint -> C++

DwoConvert translates a Blueprint into a C++ base class and reparents the Blueprint onto it (rebase), checked value
by value and by running both versions. Assets, references, placed instances and the logic it cannot move stay in
the Blueprint and keep working.

## First: how much moves
`__dwookit.bat ctx bp <Name>` shows the part it moves and why the rest stays. `__dwookit.bat convert plan <bp>`
lists it per variable, component, event and function (it reads the Blueprint export; nothing changes).
For a Blueprint it covers, propose DwoConvert. Write C++ by hand only for what stays, or for new logic.

## Steps (the user runs them with the Unreal Editor closed)
1. `__dwookit.bat convert generate <bp>`: writes `Source/<Module>/DwoNative/<Name>/` and adds modules to
   `<Module>.Build.cs` (backup kept). A Blueprint-only project first gets its C++ module (`.uproject` backed up).
2. `__dwookit.bat compile`
3. `__dwookit.bat convert rebase <bp> --dry-run`, then without `--dry-run`: backs up the asset, reparents it and saves
   only when every value matches.
4. `__dwookit.bat convert verify <bp>`: runs the original and the migrated copy through the same scenario
   (`--last` repeats the previous options, `--net` adds a listen server and a client).
5. Undo: `__dwookit.bat convert restore <bp>` puts the backed-up Blueprint back (the generated C++ stays).
`<bp>` is a `/Game/...` path. In Git Bash prefix the command with `MSYS_NO_PATHCONV=1`.
In the editor the same steps are in the Blueprint editor toolbar: dwookit > C++ 전환 (DwoConvert).

## Results to read (cheapest first)
- `__dwookit.bat convert status`: per Blueprint, generated class, nodes moved, rebased or not.
- `Source/<Module>/DwoNative/<Name>/<Name>.native.md`: what was generated and what stays.
- `__dwookit/native/<Name>.rebase.json`: value differences found by the rebase (0 means it was saved).
- `__dwookit/native/<Name>.behaviour.md`: same behaviour, or every difference.

## Rules
- Do not edit the generated files under `DwoNative/` by hand: generate again instead. Extend in a subclass or in
  the Blueprint.
- These steps change the project (Blueprint assets, `Source/`, `Build.cs`): say so and let the user run them.

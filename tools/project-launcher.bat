@echo off
rem ============================================================================
rem  dwookit project launcher. Placed in the project root by connect and removed
rem  by uninstall. It runs dwookit from its install folder (no copy of the system
rem  lives in the project).
rem    __dwookit.bat                     open dwookit (connect first if needed)
rem    help                    every command, grouped by tool (also -h, --help)
rem    tools                   tool versions and updates (--json for scripts)
rem    tool install^|update^|remove ^<lens^|canvas^|convert^|assist^|bridge^|builder^>   tool update --all
rem    DwoLens         analyze^|verify^|logs^|smoke^|perf^|sizes^|trace^|play [map] [-- game arguments]
rem                    sm-record [--port N] [--out file] [--seconds S]
rem    DwoCanvas       canvas-validate ^<file^>^|canvas-import ^<file^> [--reset] [--doc Name]
rem    DwoBuilder      compile^|package^|ci-trigger [--reason text] [--stages compile,lens,package]^|ci-status
rem    DwoBridge       bridge [status]^|on^|off^|register claude^|show^|unregister^|allow edit on^|off^|serve (serve: the MCP server agents start)
rem                    state^|actors^|get^|set^|spawn^|delete^|assets^|asset^|bpcompile^|pie^|undo^|save^|tail: the open editor
rem    connect^|status^|doctor^|update^|uninstall [--keep-data^|--delete-data] [--force]
rem ============================================================================
setlocal EnableExtensions
set "PROJ=%~dp0"
set "PROJ=%PROJ:~0,-1%"
set "CMD=%~1"
if "%CMD%"=="-h" set "CMD=help"
if "%CMD%"=="--help" set "CMD=help"
if "%CMD%"=="-?" set "CMD=help"
if "%CMD%"=="/?" set "CMD=help"
rem The whole command line goes to dwookit.ps1 as typed, in DWOOKIT_ARGS: cmd would split an argument at = and ,
rem (-StateMonitorPort=47740) and PowerShell would take --out or -- for its own parameters. dwookit.ps1 splits
rem the text itself when it gets the marker argument __dwookit_args_env__.
set "DWOOKIT_ARGS=%*"
if "%CMD%"=="" (
  if exist "%PROJ%\__dwookit\state.json" (set "CMD=gui") else (set "CMD=connect")
)

rem ---- find the dwookit install folder: recorded at attach, else DWOOKIT_HOME (DWO_FORGE_HOME, DWO_LENS_HOME for older installs) ----
set "HOME_DIR="
rem for /f, not set /p with a redirect: started without a standard input (the editor's Dwo command, Live Lens at
rem editor exit), cmd reads the rest of this file as typed input after such a redirect and echoes every line.
if exist "%PROJ%\__dwookit\home.txt" for /f "usebackq delims=" %%H in ("%PROJ%\__dwookit\home.txt") do set "HOME_DIR=%%H"
rem home.txt is UTF-8; for /f reads it in the console code page (949 on Korean Windows), which breaks
rem non-ASCII folder names. Let PowerShell decode it; for /f gets it back in the console code page.
if not exist "%HOME_DIR%\tools\dwookit.ps1" if exist "%PROJ%\__dwookit\home.txt" (
  set "DWOOKIT_HOMEFILE=%PROJ%\__dwookit\home.txt"
  for /f "usebackq delims=" %%H in (`powershell -NoProfile -Command "[IO.File]::ReadAllText($env:DWOOKIT_HOMEFILE).Trim()"`) do set "HOME_DIR=%%H"
  set "DWOOKIT_HOMEFILE="
)
if not exist "%HOME_DIR%\tools\dwookit.ps1" set "HOME_DIR=%DWOOKIT_HOME%"
if not exist "%HOME_DIR%\tools\dwookit.ps1" set "HOME_DIR=%DWO_FORGE_HOME%"
if not exist "%HOME_DIR%\tools\dwookit.ps1" set "HOME_DIR=%DWO_LENS_HOME%"
if not exist "%HOME_DIR%\tools\dwookit.ps1" (
  echo [dwookit] dwookit was not found. Run dwookit.bat in the dwookit folder once, then try again.
  exit /b 1
)
dir /b "%PROJ%\*.uproject" >nul 2>&1 || (echo [dwookit] No .uproject next to this file. & exit /b 1)

rem ---- DwoBridge's MCP server: an agent talks to it over stdin/stdout, so Python runs directly (no PowerShell
rem      between them to re-encode or hold back its output, and it starts fast) ----
if /i "%CMD%"=="bridge" if /i "%~2"=="serve" (
  python "%HOME_DIR%\tools\bridge_mcp.py" serve --project "%PROJ%"
  exit /b
)
rem ---- DwoBridge's editor commands (tools/bridge_cli.py): the same, the line goes to Python as typed (below, not in
rem      a block, where a ) in a value would end it). Works while the editor runs; verbs() in bridge_cli.py keeps this list ----
for %%V in (actor_delete actor_spawn actors asset asset_find asset_info assets bp_compile bp_context bp_find bp_refs bpcompile delete dwookit_status editor_state get level_actors log_tail object_get object_set pie pie_start pie_stop save set spawn state tail undo) do if /i "%CMD%"=="%%V" goto :editor_command

set "DWOOKIT_FROM_BAT=1"
set "DWO_FORGE_FROM_BAT="
set "DWO_LENS_FROM_BAT="
cd /d "%PROJ%"
powershell -NoProfile -ExecutionPolicy Bypass -File "%HOME_DIR%\tools\dwookit.ps1" -Command %CMD% -Project "%PROJ%" __dwookit_args_env__
set "RC=%ERRORLEVEL%"

rem 0 = clean, 3 = removed but something differs; either way dwookit is gone, so is this file.
set "GONE="
if "%RC%"=="0" set "GONE=1"
if "%RC%"=="3" set "GONE=1"
if /i "%CMD%"=="detach" set "CMD=uninstall"
if /i "%CMD%"=="uninstall" if defined GONE (
  echo [dwookit] Removing __dwookit.bat
  (goto) 2>nul & del "%~f0"
)
rem update replaces this file after it finished running
if exist "%PROJ%\__dwookit\launcher.next" (
  (goto) 2>nul & move /y "%PROJ%\__dwookit\launcher.next" "%~f0" >nul
)
exit /b %RC%

:editor_command
python "%HOME_DIR%\tools\bridge_cli.py" --project "%PROJ%" %*
exit /b

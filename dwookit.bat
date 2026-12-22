@echo off
rem ============================================================================
rem  dwookit. Double-click to open the control panel. No setup step is needed:
rem  the first run registers this folder and builds the window (about a minute).
rem    dwookit.bat                                open the control panel
rem    dwookit.bat <project folder or .uproject>  open it on that project (drag and drop works)
rem    dwookit.bat <command> <project folder> [options]
rem        attach, update, status, doctor, tools, uninstall [--keep-data^|--delete-data]
rem        Lens            analyze, verify, logs, smoke, perf, sizes, trace, play
rem        DwoStateMonitor sm-install [--runtime], sm-remove
rem        DwoCanvas       canvas-install, canvas-remove, canvas-validate ^<file^>,
rem                        canvas-import ^<file^> [--reset] [--doc Name]
rem        build           compile, package
rem        DwoBridge       bridge [status] ^| on ^| off ^| register claude^|show ^| unregister ^| allow edit on^|off   (MCP server for coding agents)
rem    dwookit.bat ci-bundle ^| ci-install [--bundle zip] ^| ci-start ^| ci-stop ^| ci-status ^| ci-remove
rem        DwoBuilder (Jenkins on this PC, offline bundle). Per project: __dwookit.bat ci-job / ci-trigger
rem    dwookit.bat library [list] ^| add-instruction ^<file.md^> ^| add-skill ^<folder^|SKILL.md^|zip^> ^| remove ^<kind^> ^<name^>
rem        AI instructions and skills for Claude Code, Copilot, Codex and Gemini CLI, per project on connect
rem    dwookit.bat personal [list] ^| init ^| path ^| on ^<pack^> ^| off ^<pack^>
rem        personal guidance every connected project always gets: the built-in packs (packs\, e.g. best-practice;
rem        on/off per PC) and your personal pack (personal\): instructions, skills and hooks for Claude Code, Copilot
rem        and Codex, in personal places only (CLAUDE.local.md, .claude\settings.local.json, .codex\, git-excluded copies)
rem    dwookit.bat path [status] ^| on ^| off   Dwo (Dwo.cmd: dwookit commands in any project folder, also while the
rem        Unreal Editor runs) in every command window: puts this folder in your user PATH or takes it out
rem ============================================================================
setlocal EnableExtensions
set "HOME_DIR=%~dp0"
set "HOME_DIR=%HOME_DIR:~0,-1%"

rem ---- register this folder for __dwookit.bat launchers in projects ----
if /i not "%DWOOKIT_HOME%"=="%HOME_DIR%" (
  setx DWOOKIT_HOME "%HOME_DIR%" >nul 2>&1
  set "DWOOKIT_HOME=%HOME_DIR%"
)
rem launchers written by dwo-Forge (__dwo-forge.bat) look for DWO_FORGE_HOME until their first run migrates them
if defined DWO_FORGE_HOME if /i not "%DWO_FORGE_HOME%"=="%HOME_DIR%" setx DWO_FORGE_HOME "%HOME_DIR%" >nul 2>&1

set "ARG=%~1"
if "%ARG%"=="" goto :gui
if /i "%~x1"==".uproject" (
  set "ARG=%~dp1"
  goto :project
)
pushd "%ARG%" 2>nul && (popd & goto :project)

rem ---- DwoBuilder on this PC (no project needed): dwookit.bat ci-<command> [options] ----
set "C1=%~1"
if /i "%C1:~0,3%"=="ci-" goto :ci
if /i "%C1%"=="library" goto :library
if /i "%C1%"=="personal" goto :personal
if /i "%C1%"=="path" goto :pathcmd

rem ---- command line: dwookit.bat <command> <project> ----
set "PROJ=%~2"
if "%PROJ%"=="" set "PROJ=%CD%"
powershell -NoProfile -ExecutionPolicy Bypass -File "%HOME_DIR%\tools\dwookit.ps1" -Command %1 -Project "%PROJ%" %3 %4 %5 %6 %7 %8 %9
exit /b %ERRORLEVEL%

:project
if "%ARG:~-1%"=="\" set "ARG=%ARG:~0,-1%"
powershell -NoProfile -ExecutionPolicy Bypass -File "%HOME_DIR%\tools\gui.ps1" -SystemDir "%HOME_DIR%" -ForgeHome "%HOME_DIR%" -Project "%ARG%"
if errorlevel 1 pause
exit /b

:gui
powershell -NoProfile -ExecutionPolicy Bypass -File "%HOME_DIR%\tools\gui.ps1" -SystemDir "%HOME_DIR%" -ForgeHome "%HOME_DIR%"
if errorlevel 1 pause
exit /b

:library
rem ---- AI instructions and skills library (no project needed) ----
powershell -NoProfile -ExecutionPolicy Bypass -File "%HOME_DIR%\tools\dwookit.ps1" -Command library -Project "%HOME_DIR%" %2 %3 %4 %5 %6 %7 %8 %9
exit /b %ERRORLEVEL%

:personal
rem ---- the personal guidance every connected project gets (no project needed) ----
powershell -NoProfile -ExecutionPolicy Bypass -File "%HOME_DIR%\tools\dwookit.ps1" -Command personal -Project "%HOME_DIR%" %2 %3 %4
exit /b %ERRORLEVEL%

:pathcmd
rem ---- Dwo in any command window: this folder in the user PATH (no project needed) ----
powershell -NoProfile -ExecutionPolicy Bypass -File "%HOME_DIR%\tools\dwookit.ps1" -Command path -Project "%HOME_DIR%" %2
exit /b %ERRORLEVEL%

:ci
powershell -NoProfile -ExecutionPolicy Bypass -File "%HOME_DIR%\tools\ci.ps1" -Command %1 %2 %3 %4 %5 %6 %7 %8 %9
exit /b %ERRORLEVEL%

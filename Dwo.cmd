@echo off
rem ============================================================================
rem  Dwo: a dwookit command for the Unreal project you are in, typed in any command window. No dwookit window, and
rem  it works while the Unreal Editor runs.
rem    Dwo help                     every command (the same as __dwookit.bat help)
rem    Dwo status ^| bp find Foo ^| analyze ^| ...   any dwookit command of the project
rem    Dwo state ^| actors ^| get ^| set ^| spawn ^| delete ^| assets ^| asset ^| bpcompile ^| pie ^| undo ^| save ^| tail
rem                                 the open editor, through DwoBridge (edits only while editing is allowed)
rem  The project: the folder you are in or the nearest folder above it with a .uproject, or DWOOKIT_PROJECT.
rem  Anywhere, without the folder's path: dwookit.bat path on (puts this folder in your user PATH; path off).
rem ============================================================================
setlocal EnableExtensions
set "PROJ=%DWOOKIT_PROJECT%"
if defined PROJ goto :found
set "DIR=%CD%"

:up
if exist "%DIR%\*.uproject" goto :here
for %%I in ("%DIR%\..") do set "UP=%%~fI"
if /i "%UP%"=="%DIR%" goto :none
set "DIR=%UP%"
goto :up

:here
set "PROJ=%DIR%"
goto :found

:none
echo [Dwo] No Unreal project here: run Dwo in a project folder (with a .uproject) or set DWOOKIT_PROJECT.
exit /b 1

:found
if "%PROJ:~-1%"=="\" set "PROJ=%PROJ:~0,-1%"
if not exist "%PROJ%\__dwookit.bat" goto :unconnected
if "%~1"=="" goto :help
call "%PROJ%\__dwookit.bat" %*
exit /b

:help
call "%PROJ%\__dwookit.bat" help
exit /b

:unconnected
echo [Dwo] "%PROJ%" is not connected to dwookit. Connect it once: dwookit.bat "%PROJ%"
exit /b 1

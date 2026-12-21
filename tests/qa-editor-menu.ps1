# dwookit's own QA: checks the "dwookit" menu of the Blueprint editors in the QA project without a mouse
# (DwoQA's automation test DwoQA.EditorMenu: opens the Blueprint's editor, generates the toolbar and the menu,
# logs every entry). The editor runs with the null RHI (no window).
#   powershell -File tests\qa-editor-menu.ps1 [-Asset /Game/DwoQA/BP_LabQaSmoke ...]
param(
    [string[]]$Asset = @('/Game/DwoQA/BP_LabQaSmoke'),
    [string]$Project = (Join-Path $PSScriptRoot '..\.qa\selftest\project'),
    [string]$Engine = 'C:\Program Files\Epic Games\UE_5.7'
)
$ErrorActionPreference = 'Stop'
$Project = (Resolve-Path $Project).Path
$uproject = (Get-ChildItem $Project -Filter *.uproject | Select-Object -First 1).FullName
& powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'qa-lab.ps1') -Project $Project -Engine $Engine -BuildOnly
if ($LASTEXITCODE -ne 0) { throw 'DwoQA build failed' }
$editor = Join-Path $Engine 'Engine\Binaries\Win64\UnrealEditor.exe'
$work = Join-Path $env:TEMP 'dwookit-qa-plugin'
# qa-lab.ps1 makes this folder only when it builds DwoQA; an up-to-date build leaves it missing.
New-Item -ItemType Directory -Force $work | Out-Null
$failed = 0
foreach ($a in $Asset) {
    $log = Join-Path $work ("menu-" + ($a -replace '[/\\:]', '_') + '.log')
    & cmd /c "`"$editor`" `"$uproject`" -EnablePlugins=DwoQA -DwoQaMenuAsset=$a -LogCmds=`"LogDwoConvertMenu Verbose, LogDwoLensMenu Verbose`" -ExecCmds=`"Automation RunTests DwoQA.EditorMenu`" -TestExit=`"Automation Test Queue Empty`" -unattended -nullrhi -nosplash -NoSound -stdout -FullStdOutLogOutput > `"$log`" 2>&1"
    Write-Host "== $a"
    Select-String -Path $log -Pattern 'LogDwoQaMenu: |LogDwoConvertMenu: |LogDwoLensMenu: ' | ForEach-Object { '  ' + ($_.Line -replace '^\[[^\]]*\]\[[^\]]*\]', '') }
    $ok = Select-String -Path $log -Pattern 'Test Completed\. Result=\{Success\} Name=\{EditorMenu\}' -Quiet
    if (-not $ok) { $failed++; Write-Host "  FAILED (log $log)"; Select-String -Path $log -Pattern 'Error:' | Select-Object -First 5 | ForEach-Object { '  ' + $_.Line } }
}
exit $failed

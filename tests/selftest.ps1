# dwookit self verification. Runs everything a release must pass and writes .qa\selftest\selftest-result.json.
#
#   powershell -File tests\selftest.ps1 -Project <a UE project folder to copy for the integration cycle>
#
# The given project is never modified: the integration cycle runs on an isolated copy under .qa\.
param(
    [string]$Project = '',
    [switch]$SkipIntegration,
    # Builds every plugin under plugin\ from source (RunUAT BuildPlugin, unity build as in a C++ project).
    # The integration cycle installs prebuilt binaries, so this is the only step that compiles the plugin sources.
    [switch]$SkipPluginBuild,
    [string]$Engine = 'C:\Program Files\Epic Games\UE_5.7',
    # Folder holding BlueprintAssist.uplugin, your own copy (dwookit does not ship it). DwoAssist builds against it;
    # without it that build is skipped.
    [string]$BlueprintAssist = '',
    # Runs the cycle's verify with a renderer (verify.nullrhi false: the editor window opens during the automation
    # tests), for a project whose own tests spawn Niagara effects or draw, such as Lyra's ShooterTests.
    [switch]$VerifyRender,
    # Copies for the no-git and parent-repository cycles must sit outside every git repository.
    [string]$Scratch = (Join-Path $env:SystemDrive 'dwookit-selftest')
)
# Continue: native tools write progress to stderr, which 'Stop' would turn into a terminating error.
# Every step is judged explicitly by Check instead.
$ErrorActionPreference = 'Continue'
$repo = Split-Path -Parent $PSScriptRoot
$qa = Join-Path $repo '.qa\selftest'
if (Test-Path $qa) { Remove-Item -Recurse -Force $qa }
New-Item -ItemType Directory -Force $qa | Out-Null
$checks = New-Object System.Collections.Generic.List[object]
function Check([string]$Group, [string]$Name, [bool]$Ok, [string]$Detail = '', [double]$Seconds = 0, [switch]$Skipped) {
    $checks.Add([ordered]@{ group = $Group; name = $Name; ok = $Ok; skipped = [bool]$Skipped; detail = $Detail; seconds = [math]::Round($Seconds, 1) })
    $mark = if ($Skipped) { 'skip' } elseif ($Ok) { 'ok  ' } else { 'FAIL' }
    Write-Host ("[selftest] [{0}] {1,-12} {2} {3}" -f $mark, $Group, $Name, $Detail)
}
$sw = [Diagnostics.Stopwatch]::new()

# ---------------------------------------------------------------- 1. unit tests
$sw.Restart()
$unit = & python -m unittest discover -s (Join-Path $repo 'tests') 2>&1 | Out-String
$ran = if ($unit -match 'Ran (\d+) tests') { $Matches[1] } else { '?' }
Check 'unit' 'python unittest' ($LASTEXITCODE -eq 0) "$ran tests" $sw.Elapsed.TotalSeconds

# ---------------------------------------------------------------- 2. static checks
foreach ($ps in (Get-ChildItem -Recurse (Join-Path $repo 'tools'), (Join-Path $repo 'tests') -Filter *.ps1)) {
    $errors = $null
    [System.Management.Automation.Language.Parser]::ParseFile($ps.FullName, [ref]$null, [ref]$errors) | Out-Null
    Check 'static' "parse $($ps.Name)" ($errors.Count -eq 0) "$($errors.Count) errors"
}
foreach ($bat in (Get-ChildItem $repo, (Join-Path $repo 'tools'), (Join-Path $repo 'tests') -Filter *.bat)) {
    $bytes = [IO.File]::ReadAllBytes($bat.FullName)
    $lf = 0; $crlf = 0
    for ($i = 0; $i -lt $bytes.Length; $i++) { if ($bytes[$i] -eq 10) { if ($i -gt 0 -and $bytes[$i - 1] -eq 13) { $crlf++ } else { $lf++ } } }
    Check 'static' "crlf $($bat.Name)" ($lf -eq 0) "LF-only lines: $lf"
}
foreach ($json in @('config\default.json', 'tools\catalog.json')) {
    try { Get-Content -Raw -Encoding UTF8 (Join-Path $repo $json) | ConvertFrom-Json | Out-Null; Check 'static' "json $json" $true }
    catch { Check 'static' "json $json" $false $_.Exception.Message }
}

# ---------------------------------------------------------------- 3. GUI build
$sw.Restart()
& powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $repo 'tools\gui.ps1') -SystemDir $repo -BuildOnly | Out-Null
$guiExe = Get-ChildItem (Join-Path $env:LOCALAPPDATA 'dwookit\gui-cache') -Recurse -Filter dwookit-gui.exe -ErrorAction SilentlyContinue |
          Sort-Object LastWriteTime -Descending | Select-Object -First 1
Check 'gui' 'build' ($LASTEXITCODE -eq 0 -and $guiExe -ne $null) "$($guiExe.FullName)" $sw.Elapsed.TotalSeconds

# ---------------------------------------------------------------- 3b. plugin sources build (unity, like a C++ project)
if (-not $SkipPluginBuild) {
    $uat = Join-Path $Engine 'Engine\Build\BatchFiles\RunUAT.bat'
    if (-not (Test-Path $uat)) {
        Check 'plugins' 'source build' $false "RunUAT not found: $uat (pass -Engine or -SkipPluginBuild)"
    } else {
        $ubt = Join-Path $Engine 'Engine\Build\BatchFiles\Build.bat'
        $all = @(Get-ChildItem (Join-Path $repo 'plugin') -Recurse -Depth 1 -Filter *.uplugin)
        $ours = @{}
        foreach ($u in $all) { $ours[$u.BaseName] = $u.DirectoryName }
        # Module types BuildPlugin also builds for the game (UnrealGame Development and Shipping).
        $gameTypes = @('Runtime', 'RuntimeNoCommandlet', 'RuntimeAndProgram', 'CookedOnly', 'ClientOnly', 'ClientOnlyNoCommandlet', 'ServerOnly')
        foreach ($uplugin in $all) {
            if (-not (Test-Path (Join-Path $uplugin.DirectoryName 'Source'))) { continue }
            $sw.Restart()
            $out = Join-Path $qa "plugin-build\$($uplugin.BaseName)"
            $log = Join-Path $qa "plugin-build-$($uplugin.BaseName).log"
            $desc = Get-Content -Raw -Encoding UTF8 $uplugin.FullName | ConvertFrom-Json
            # BuildPlugin puts the plugin alone in a host project. A plugin that needs a plugin the engine does not have
            # (DwoCanvas needs DwoCanvasRuntime, DwoAssist needs Blueprint Assist) is built in a host project that holds
            # both, for the same targets BuildPlugin builds.
            $deps = [ordered]@{}
            $missing = @()
            foreach ($d in @($desc.Plugins)) {
                if (-not $d) { continue }
                if ($ours.ContainsKey($d.Name)) { $deps[$d.Name] = $ours[$d.Name] }
                elseif ($d.Name -eq 'BlueprintAssist') {
                    if ($BlueprintAssist -and (Test-Path (Join-Path $BlueprintAssist 'BlueprintAssist.uplugin'))) { $deps[$d.Name] = $BlueprintAssist }
                    else { $missing += $d.Name }
                }
            }
            if ($missing.Count) {
                Check 'plugins' "build $($uplugin.BaseName)" $true "skipped: needs $($missing -join ', ') (pass -BlueprintAssist <folder with BlueprintAssist.uplugin>)" -Skipped
                continue
            }
            if ($deps.Count -eq 0) {
                & cmd /c "`"$uat`" BuildPlugin -Plugin=`"$($uplugin.FullName)`" -Package=`"$out`" -TargetPlatforms=Win64 -unattended > `"$log`" 2>&1"
                $code = $LASTEXITCODE
            } else {
                $hostDir = Join-Path $out 'HostProject'
                if (Test-Path $hostDir) { Remove-Item -Recurse -Force $hostDir }
                $sources = [ordered]@{ $uplugin.BaseName = $uplugin.DirectoryName }
                foreach ($k in $deps.Keys) { $sources[$k] = $deps[$k] }
                foreach ($k in $sources.Keys) {
                    & robocopy $sources[$k] (Join-Path $hostDir "Plugins\$k") /E /XD Binaries Intermediate /NFL /NDL /NJH /NJS /NP | Out-Null
                }
                $hostProject = Join-Path $hostDir 'HostProject.uproject'
                Set-Content -Encoding ASCII $hostProject "{ `"FileVersion`": 3, `"Plugins`": [ { `"Name`": `"$($uplugin.BaseName)`", `"Enabled`": true } ] }"
                $hostPlugin = Join-Path $hostDir "Plugins\$($uplugin.BaseName)\$($uplugin.Name)"
                $targets = @('UnrealEditor Win64 Development')
                if (@($desc.Modules | Where-Object { $_.Type -in $gameTypes }).Count) { $targets += @('UnrealGame Win64 Development', 'UnrealGame Win64 Shipping') }
                Set-Content -Encoding ASCII $log "host project with $($deps.Keys -join ', ')"
                $code = 0
                foreach ($t in $targets) {
                    & cmd /c "`"$ubt`" $t -Project=`"$hostProject`" -plugin=`"$hostPlugin`" -noubtmakefiles -nohotreload >> `"$log`" 2>&1"
                    if ($LASTEXITCODE -ne 0) { $code = $LASTEXITCODE; break }
                }
            }
            $errors = @(Select-String -Path $log -Pattern ': error [A-Z]+\d+' -ErrorAction SilentlyContinue)
            $first = if ($errors.Count) { $errors[0].Line.Trim() } else { '' }
            $with = if ($deps.Count) { " (with $($deps.Keys -join ', '))" } else { '' }
            $detail = if ($code -eq 0) { "$($errors.Count) compile errors$with" } else { "exit $code, $($errors.Count) compile errors $first$with (log $log)" }
            Check 'plugins' "build $($uplugin.BaseName)" ($code -eq 0 -and $errors.Count -eq 0) $detail $sw.Elapsed.TotalSeconds
        }
    }
}

# ---------------------------------------------------------------- 4. integration cycle on an isolated copy
if (-not $SkipIntegration -and $Project) {
    $copy = Join-Path $qa 'project'
    New-Item -ItemType Directory -Force $copy | Out-Null
    Get-ChildItem $Project | Where-Object { $_.Name -notin @('Intermediate', 'Saved', 'DerivedDataCache', '.git', '.vs', '__dwookit', '__dwookit.bat', '__dwo-forge', '__dwo-forge.bat', '__dwo-lens', '__dwo-lens.bat') -and $_.Name -notlike '*.html' -and $_.Extension -ne '.sln' } |
        ForEach-Object { Copy-Item -Recurse $_.FullName $copy }
    Get-ChildItem -Recurse -Directory -Path (Join-Path $copy 'Plugins') -Filter '__*' -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force
    # The AI guidance an earlier connection wrote (under any of dwookit's names) goes too, so the cycle starts from a
    # project dwookit was never connected to. Migrating such a connection is covered by tests\test_dwookit_cli.py.
    $oldGuide = Join-Path $copy '.github\instructions\dwo-forge.instructions.md'
    if (Test-Path $oldGuide) { Remove-Item -Force $oldGuide }
    foreach ($name in @('CLAUDE.local.md', 'AGENTS.md', 'GEMINI.md')) {
        $file = Join-Path $copy $name
        if (-not (Test-Path $file)) { continue }
        $text = [IO.File]::ReadAllText($file)
        $kept = $text -replace '(?s)<!-- >>> (dwookit|dwo-forge|dwo-lens) managed.*?<!-- <<< (dwookit|dwo-forge|dwo-lens) managed <<< -->\r?\n?', ''
        if ($kept -eq $text) { continue }
        if ($kept.Trim()) { [IO.File]::WriteAllText($file, $kept) } else { Remove-Item -Force $file }
    }
    # A DwoCanvas copy in the source project is its own; the cycle installs the bundled one.
    if (Test-Path (Join-Path $copy 'Plugins\DwoCanvas')) { Remove-Item -Recurse -Force (Join-Path $copy 'Plugins\DwoCanvas') }
    # Widgets a DwoCanvas of the project's own made before (they name DwoCanvasRuntime or the older DesignBridgeRuntime,
    # or are T_DB_ images) belong to that copy: the cycle starts from a project without them, as if DwoCanvas had never
    # been used.
    $latin1 = [Text.Encoding]::GetEncoding(28591)
    Get-ChildItem -Path (Join-Path $copy 'Content') -Recurse -File -Include *.uasset -ErrorAction SilentlyContinue | Where-Object {
        $_.Name -cmatch '^T_DB_[0-9A-F]{16}\.uasset$' -or ($latin1.GetString([IO.File]::ReadAllBytes($_.FullName)) -match 'DwoCanvasRuntime|DesignBridgeRuntime')
    } | Remove-Item -Force
    foreach ($d in @('DwoCanvas', 'DesignBridge')) { if (Test-Path (Join-Path $copy $d)) { Remove-Item -Recurse -Force (Join-Path $copy $d) } }
    & git -C $copy init -q
    # Standard UE ignores so editor work folders do not count as project changes.
    Set-Content -Encoding ASCII (Join-Path $copy '.gitignore') "Saved/`nIntermediate/`nDerivedDataCache/`nBinaries/`n.vs/"
    & git -C $copy add -A
    & git -C $copy -c user.name=selftest -c user.email=selftest@local commit -q -m baseline
    $before = (& git -C $copy status --porcelain) -join "`n"
    $env:DWOOKIT_HOME = $null
    $env:DWO_LENS_HOME = $null
    $launcher = Join-Path $repo 'dwookit.bat'
    $bat = Join-Path $copy '__dwookit.bat'
    function Run([string]$Cmd, [string]$Target = $copy) {
        $sw.Restart()
        # attach goes through dwookit.bat (as a user would); everything after through the project launcher.
        $line = if ($Cmd -like 'attach*') { "`"$launcher`" $Cmd `"$Target`"" } else { "`"$(Join-Path $Target '__dwookit.bat')`" $Cmd" }
        $out = & cmd /c $line 2>&1 | Out-String
        $code = $LASTEXITCODE
        [IO.File]::AppendAllText((Join-Path $qa 'integration.log'), "`n===== $Cmd (exit $code)`n$out")
        return [pscustomobject]@{ Code = $code; Out = $out; Seconds = $sw.Elapsed.TotalSeconds }
    }
    function Latest([string]$Prefix) {
        Get-ChildItem (Join-Path $copy '__dwookit\data\runs') -Directory -Filter "$Prefix-*" | Sort-Object Name -Descending | Select-Object -First 1
    }

    $r = Run 'attach'
    Check 'cycle' 'attach' ($r.Code -eq 0 -and $r.Out -notmatch '\[fail\]' -and (Test-Path $bat)) 'doctor all ok, launcher placed' $r.Seconds
    $hidden = (& git -C $copy status --porcelain) -join "`n"
    Check 'cycle' 'hidden from git' ($hidden -eq $before) 'git status unchanged after attach'

    $r = Run 'analyze'
    $run = Latest 'run'
    Check 'cycle' 'analyze' ($r.Code -ne 2 -and (Test-Path "$($run.FullName)\out\report.html")) ($r.Out -split "`n" | Select-String 'verdict:' | Select-Object -Last 1) $r.Seconds

    if ($VerifyRender) {
        $cfgPath = Join-Path $copy '__dwookit\config.json'
        $cfg = if (Test-Path $cfgPath) { Get-Content -Raw -Encoding UTF8 $cfgPath | ConvertFrom-Json } else { [pscustomobject]@{} }
        if (-not $cfg.PSObject.Properties['verify']) { $cfg | Add-Member -NotePropertyName verify -NotePropertyValue ([pscustomobject]@{}) }
        $cfg.verify | Add-Member -NotePropertyName nullrhi -NotePropertyValue $false -Force
        [IO.File]::WriteAllText($cfgPath, ($cfg | ConvertTo-Json -Depth 8), (New-Object Text.UTF8Encoding($false)))
    }
    $r = Run 'verify'
    $v = Latest 'verify'
    $vj = Get-Content -Raw -Encoding UTF8 "$($v.FullName)\out\verify.json" | ConvertFrom-Json
    # uninstall --delete-data deletes the run later: keep what verify found, for a project whose own tests fail.
    Copy-Item "$($v.FullName)\out\verify.json" (Join-Path $qa 'verify.json')
    $notPassed = @($vj.steps | Where-Object { $_.verdict -eq 'fail' } | ForEach-Object {
        $failedTests = @($_.automation.tests | Where-Object { $_.state -ne 'Success' } | ForEach-Object { $_.name })
        if ($failedTests.Count) { "$($_.id): $($failedTests.Count) test(s) failed, first $($failedTests[0])" } elseif ($_.note) { "$($_.id): $($_.note)" } else { $_.id } })
    $render = ($vj.steps | Where-Object { $_.id -eq 'V3' }).render
    Check 'cycle' 'verify' ($vj.verdict -ne 'fail') "verdict $($vj.verdict)$(if ($render) { " ($render)" }) $($notPassed -join '; ')" $r.Seconds

    $r = Run 'logs'
    Check 'cycle' 'logs' (($r.Code -eq 0 -or $r.Code -eq 2) -and (Latest 'logs') -ne $null) '' $r.Seconds   # 2 = fail verdict, like analyze

    $r = Run 'sm-install'
    Check 'cycle' 'sm-install' ($r.Code -eq 0 -and (Test-Path "$copy\Plugins\__DwoStateMonitor\DwoStateMonitor.uplugin")) '' $r.Seconds
    $r = Run 'analyze'
    $sm = Get-Content -Raw -Encoding UTF8 "$((Latest 'run').FullName)\out\statemonitor.json" | ConvertFrom-Json
    Check 'cycle' 'analyze sees DwoStateMonitor' ($sm.present -and $sm.testFilter -eq 'StateMonitor.') '' $r.Seconds
    $r = Run 'verify'
    $vj = Get-Content -Raw -Encoding UTF8 "$((Latest 'verify').FullName)\out\verify.json" | ConvertFrom-Json
    $auto = ($vj.steps | Where-Object { $_.id -eq 'V3' }).automation
    $smTests = @($auto.tests | Where-Object { $_.name -like 'StateMonitor.*' })
    $smFailed = @($smTests | Where-Object { $_.state -ne 'Success' })
    Check 'cycle' 'DwoStateMonitor tests' ($smTests.Count -ge 6 -and $smFailed.Count -eq 0) "$($smTests.Count) run, $($smFailed.Count) failed" $r.Seconds

    # DwoCanvas: managed like DwoStateMonitor (hidden install, validator, commandlet import, removal guards).
    $r = Run 'canvas-install'
    $canvasDir = Join-Path $copy 'Plugins\__DwoCanvas'
    $canvasRtDir = Join-Path $copy 'Plugins\__DwoCanvasRuntime'
    $visible = (& git -C $copy status --porcelain --untracked-files=normal -- Plugins/__DwoCanvas Plugins/__DwoCanvasRuntime) -join "`n"
    Check 'canvas' 'canvas-install' ($r.Code -eq 0 -and (Test-Path "$canvasDir\Binaries\Win64\UnrealEditor-DwoCanvasEditor.dll") -and (Test-Path "$canvasRtDir\Binaries\Win64\UnrealEditor-DwoCanvasRuntime.dll") -and -not $visible) 'editor and runtime plugins, prebuilt, hidden from git' $r.Seconds
    $rtPlugin = Get-Content -Raw -Encoding UTF8 "$canvasRtDir\DwoCanvasRuntime.uplugin" | ConvertFrom-Json
    Check 'canvas' 'runtime left out of packaged games while unused' (-not $rtPlugin.EnabledByDefault) ''
    $sample = Join-Path $repo 'plugin\DwoCanvas\Samples\sample_settings.dwocanvas.json'
    $r = Run "canvas-validate `"$sample`""
    Check 'canvas' 'canvas-validate sample' ($r.Code -eq 0) '' $r.Seconds
    $r = Run "canvas-import `"$sample`""
    $reportLine = ($r.Out -split "`n" | Where-Object { $_ -match 'Report: ' } | Select-Object -Last 1)
    Check 'canvas' 'canvas-import sample' ($r.Code -eq 0 -and $reportLine) "$reportLine" $r.Seconds
    $rtPlugin = Get-Content -Raw -Encoding UTF8 "$canvasRtDir\DwoCanvasRuntime.uplugin" | ConvertFrom-Json
    Check 'canvas' 'runtime packaged once a widget uses it' ([bool]$rtPlugin.EnabledByDefault) ''
    $r = Run 'canvas-remove'
    Check 'canvas' 'canvas-remove refuses while widgets use it' ($r.Code -ne 0 -and (Test-Path $canvasDir) -and (Test-Path $canvasRtDir)) ''
    $r = Run 'uninstall --delete-data'
    Check 'canvas' 'uninstall asks what to do with generated widgets' ($r.Code -ne 0 -and $r.Out -match '--delete-generated' -and (Test-Path $canvasDir) -and (Test-Path "$copy\__dwookit")) 'nothing changed without a choice'
    # Drop what the import generated (widgets, textures, import records) so the rest of the cycle compares clean.
    & git -C $copy clean -fdq -- Content DwoCanvas 2>$null
    $r = Run 'canvas-remove'
    Check 'canvas' 'canvas-remove once no widget uses it' ($r.Code -eq 0 -and -not (Test-Path $canvasDir) -and -not (Test-Path $canvasRtDir)) ''
    # A 2.0.0 install (visible Plugins\DwoCanvas with .dwo-forge-installed, the marker dwo-Forge 2.0.0 wrote) moves to
    # Plugins\__DwoCanvas.
    $r = Run 'canvas-install'
    $oldCanvas = Join-Path $copy 'Plugins\DwoCanvas'
    Move-Item $canvasDir $oldCanvas
    Remove-Item -Force (Join-Path $oldCanvas '.dwookit-managed')
    Set-Content -Encoding UTF8 (Join-Path $oldCanvas '.dwo-forge-installed') 'DwoCanvas 0.2.0 installed by dwo-Forge'
    $r = Run 'status'
    Check 'canvas' 'status moves a 2.0.0 install' ($r.Code -eq 0 -and -not (Test-Path $oldCanvas) -and (Test-Path "$canvasDir\.dwookit-managed")) '' $r.Seconds

    if ($guiExe) {
        $out = Join-Path $qa 'combined-report.html'
        $p = Start-Process -FilePath $guiExe.FullName -ArgumentList "--project `"$copy`" --export-report `"$out`"" -Wait -PassThru
        $html = if (Test-Path $out) { Get-Content -Raw -Encoding UTF8 $out } else { '' }
        Check 'gui' 'export combined report' ($p.ExitCode -eq 0 -and $html -match '아키텍처 분석' -and $html -match '검증' -and $html -match '로그') "$([math]::Round((Get-Item $out -ErrorAction SilentlyContinue).Length / 1KB)) KB"
    }

    # A project that references StateMonitor must not lose it silently.
    $probe = Join-Path $copy 'Source\Probe\Probe.cpp'
    New-Item -ItemType Directory -Force (Split-Path -Parent $probe) | Out-Null
    Set-Content -Encoding UTF8 $probe '#include "StateMonitorSubsystem.h"'
    $r = Run 'sm-remove'
    Check 'safety' 'sm-remove refuses while referenced' ($r.Code -ne 0 -and (Test-Path "$copy\Plugins\__DwoStateMonitor")) ''
    $r = Run 'uninstall --delete-data'
    Check 'safety' 'uninstall refuses while referenced' ($r.Code -ne 0 -and (Test-Path "$copy\__dwookit")) ''
    Remove-Item -Recurse -Force (Join-Path $copy 'Source\Probe')
    if (-not (Get-ChildItem (Join-Path $copy 'Source') -ErrorAction SilentlyContinue)) { Remove-Item -Force (Join-Path $copy 'Source') -ErrorAction SilentlyContinue }
    $r = Run 'sm-remove'
    Check 'cycle' 'sm-remove' ($r.Code -eq 0 -and -not (Test-Path "$copy\Plugins\__DwoStateMonitor")) '' $r.Seconds

    # A dwo-Lens 1.x StateMonitor install (editor mode) is migrated by update.
    $legacySm = Join-Path $copy 'Plugins\__StateMonitor'
    New-Item -ItemType Directory -Force $legacySm | Out-Null
    Set-Content -Encoding UTF8 (Join-Path $legacySm 'StateMonitor.uplugin') '{"FileVersion": 3, "Modules": [{"Name": "StateMonitor", "Type": "Runtime", "TargetAllowList": ["Editor"]}]}'
    Set-Content -Encoding UTF8 (Join-Path $legacySm '.dwo-lens-managed') 'dwo-Lens 1.x'
    $r = Run 'update'
    $migrated = Join-Path $copy 'Plugins\__DwoStateMonitor\DwoStateMonitor.uplugin'
    Check 'cycle' 'update' ($r.Code -eq 0 -and (Test-Path $bat) -and -not (Test-Path (Join-Path $copy '__dwookit\system'))) 'runs from the install folder' $r.Seconds
    Check 'cycle' 'update migrates __StateMonitor' (-not (Test-Path $legacySm) -and (Test-Path $migrated) -and ((Get-Content -Raw $migrated) -match 'TargetAllowList')) 'same (editor) mode'
    # One-step uninstall with everything a user leaves after real use: installed plugins (no sm-remove /
    # canvas-remove first), generated widgets and records, reports, and the project-file edits made for runtime use.
    $r = Run 'sm-install --runtime'
    $r = Run "canvas-import `"$sample`""
    $uprojectFile = (Get-ChildItem $copy -Filter *.uproject)[0].FullName
    $uprojectBefore = (Get-FileHash $uprojectFile).Hash
    $up = Get-Content -Raw $uprojectFile
    $nl = if ($up -match "`r`n") { "`r`n" } else { "`n" }   # the file's own line endings, as the editor would write them
    $entries = "`"Plugins`": [$nl`t`t{$nl`t`t`t`"Name`": `"DwoStateMonitor`",$nl`t`t`t`"Enabled`": true$nl`t`t},$nl`t`t{$nl`t`t`t`"Name`": `"DwoCanvas`",$nl`t`t`t`"Enabled`": true$nl`t`t},"
    if ($up -match '"Plugins"\s*:\s*\[') { $up = $up -replace '"Plugins"\s*:\s*\[', $entries }
    else { $up = $up.TrimEnd().TrimEnd('}').TrimEnd() + ",$nl`t" + $entries.TrimEnd(',') + "$nl`t]$nl}$nl" }
    $hasBom = ([IO.File]::ReadAllBytes($uprojectFile)[0] -eq 0xEF)
    [IO.File]::WriteAllText($uprojectFile, $up, (New-Object System.Text.UTF8Encoding($hasBom)))
    $probeDir = Join-Path $copy 'Source\Probe'
    New-Item -ItemType Directory -Force $probeDir | Out-Null
    Set-Content -Encoding UTF8 (Join-Path $probeDir 'Probe.Build.cs') 'PublicDependencyModuleNames.AddRange(new string[] { "Core", "DwoStateMonitor", "DwoCanvasRuntime" });'
    Set-Content -Encoding UTF8 (Join-Path $probeDir 'Probe.cpp') '#include "StateMonitorSubsystem.h"'
    $r = Run 'uninstall --delete-data --delete-generated --force'
    $leftovers = @(Get-ChildItem -Force $copy | Where-Object { $_.Name -like '__*' -or $_.Name -eq 'DwoCanvas' }) +
                 @(Get-ChildItem -Force (Join-Path $copy 'Plugins') -ErrorAction SilentlyContinue | Where-Object { $_.Name -like '__*' }) +
                 @(@('Saved\DwoCanvas', 'Saved\DwoCanvasTests', 'Content\DwoCanvasTests', 'Config\DefaultDwoCanvas.ini') | Where-Object { Test-Path (Join-Path $copy $_) })
    $buildCs = Get-Content -Raw (Join-Path $probeDir 'Probe.Build.cs')
    Check 'cycle' 'one-step uninstall cleans project files' ((Get-FileHash $uprojectFile).Hash -eq $uprojectBefore -and $buildCs -notmatch 'Dwo' -and $r.Out -match 'edit them before building') '.uproject restored, Build.cs cleaned, code uses reported'
    Remove-Item -Recurse -Force $probeDir   # the user's own code, not dwookit's
    if (-not (Get-ChildItem (Join-Path $copy 'Source') -ErrorAction SilentlyContinue)) { Remove-Item -Force (Join-Path $copy 'Source') -ErrorAction SilentlyContinue }
    # Plugins that are git repositories of their own (submodule-like) report their own state; both sides skip them.
    $after = (@(& git -C $copy status --porcelain) | Where-Object { $_ -notmatch 'Plugins/' }) -join "`n"
    $beforeOutsidePlugins = (@($before -split "`n") | Where-Object { $_ -and $_ -notmatch 'Plugins/' }) -join "`n"
    $exclude = Get-Content -Raw (Join-Path $copy '.git\info\exclude')
    Check 'cycle' 'uninstall leaves no trace' ($r.Code -eq 0 -and $leftovers.Count -eq 0 -and $after -eq $beforeOutsidePlugins -and $exclude -notmatch 'dwo-(forge|lens) managed') "leftovers $($leftovers.Count) $($leftovers -join ',')" $r.Seconds
    # The folder can hold the project's own widgets; what the imports made (widgets, T_DB_ images) must be gone.
    $madeByImport = @(Get-ChildItem -Path (Join-Path $copy 'Content') -Recurse -File -Include 'WBP_Settings.uasset', 'WBP_SettingRow.uasset', 'T_DB_*.uasset' -ErrorAction SilentlyContinue)
    Check 'canvas' 'uninstall removes DwoCanvas and its widgets' (-not (Test-Path $canvasDir) -and $madeByImport.Count -eq 0) "left $($madeByImport.Count)"
}

# ---------------------------------------------------------------- 5. projects without their own repository
if (-not $SkipIntegration -and $Project) {
    if (Test-Path $Scratch) { Remove-Item -Recurse -Force $Scratch }
    New-Item -ItemType Directory -Force $Scratch | Out-Null
    $env:DWOOKIT_HOME = $null
    $env:DWO_LENS_HOME = $null
    # An install folder without .git, like an extracted GitHub zip.
    $zip = Join-Path $Scratch 'install'
    & robocopy $repo $zip /E /XD .git .qa Saved /NFL /NDL /NJH /NJS /NP | Out-Null
    $zipLauncher = Join-Path $zip 'dwookit.bat'
    function Copy-Clean([string]$Dest) {
        & robocopy $copy $Dest /E /XD .git Saved Intermediate DerivedDataCache __dwookit __dwo-lens /XF __dwookit.bat __dwo-lens.bat .gitignore /NFL /NDL /NJH /NJS /NP | Out-Null
    }
    function Leftovers([string]$Dir) {
        @(Get-ChildItem -Force $Dir | Where-Object { $_.Name -like '__*' }) + @(Get-ChildItem -Force (Join-Path $Dir 'Plugins') -ErrorAction SilentlyContinue | Where-Object { $_.Name -like '__*' })
    }

    $plain = Join-Path $Scratch 'nogit\project'
    Copy-Clean $plain
    $sw.Restart()
    $out = & cmd /c "`"$zipLauncher`" attach `"$plain`"" 2>&1 | Out-String
    Check 'novcs' 'attach without git (zip install)' ($LASTEXITCODE -eq 0 -and $out -match 'No version control' -and (Test-Path (Join-Path $plain '__dwookit.bat'))) '' $sw.Elapsed.TotalSeconds
    $out = & cmd /c "`"$(Join-Path $plain '__dwookit.bat')`" sizes" 2>&1 | Out-String
    Check 'novcs' 'line through the project launcher' ($LASTEXITCODE -eq 0) ''
    $out = & cmd /c "`"$(Join-Path $plain '__dwookit.bat')`" uninstall --delete-data" 2>&1 | Out-String
    $left = Leftovers $plain
    Check 'novcs' 'uninstall leaves no trace' ($LASTEXITCODE -eq 0 -and $left.Count -eq 0) "leftovers $($left.Count)"

    $outer = Join-Path $Scratch 'parent'
    $inner = Join-Path $outer 'games\project'
    Copy-Clean $inner
    & git -C $outer init -q
    Set-Content -Encoding ASCII (Join-Path $outer '.gitignore') "games/*/Saved/`ngames/*/Intermediate/`ngames/*/DerivedDataCache/`ngames/*/Binaries/"
    & git -C $outer add -A 2>$null
    & git -C $outer -c user.name=selftest -c user.email=selftest@local commit -q -m baseline
    $before = (& git -C $outer status --porcelain) -join "`n"
    $excl = Join-Path $outer '.git\info\exclude'
    $exclBefore = Get-Content -Raw $excl
    $out = & cmd /c "`"$zipLauncher`" attach `"$inner`"" 2>&1 | Out-String
    $hidden = ((& git -C $outer status --porcelain) -join "`n") -eq $before
    Check 'parent' 'attach inside a parent repository' ($LASTEXITCODE -eq 0 -and $hidden -and (Get-Content -Raw $excl) -match '/games/project/__dwookit/') 'prefixed exclude, parent status unchanged'
    $null = & cmd /c "`"$(Join-Path $inner '__dwookit.bat')`" sizes" 2>&1   # some run history to keep
    $out = & cmd /c "`"$(Join-Path $inner '__dwookit.bat')`" uninstall --keep-data" 2>&1 | Out-String
    $kept = if ($out -match 'kept at (.+)') { $Matches[1].Trim() } else { '' }
    $left = Leftovers $inner
    $clean = ((& git -C $outer status --porcelain) -join "`n") -eq $before -and (Get-Content -Raw $excl) -eq $exclBefore
    Check 'parent' 'uninstall restores the parent exclude' ($LASTEXITCODE -eq 0 -and $left.Count -eq 0 -and $clean) "leftovers $($left.Count)"
    Check 'parent' 'kept history moved out of the project' ($kept -and (Test-Path $kept)) $kept
    if ($kept -and (Test-Path $kept)) { Remove-Item -Recurse -Force $kept }
    Remove-Item -Recurse -Force $Scratch -ErrorAction SilentlyContinue
}

$failed = @($checks | Where-Object { -not $_.ok })
$skipped = @($checks | Where-Object { $_.skipped })
$summary = [ordered]@{ ok = ($failed.Count -eq 0); total = $checks.Count; failed = $failed.Count; skipped = $skipped.Count; system = (& git -C $repo rev-parse --short HEAD)
             ranAt = (Get-Date).ToString('yyyy-MM-ddTHH:mm:sszzz'); checks = $checks }
Write-Output ($summary | ConvertTo-Json -Depth 5) | Set-Content -Encoding UTF8 (Join-Path $qa 'selftest-result.json')
$skipNote = if ($skipped.Count) { " ($($skipped.Count) skipped)" } else { '' }
Write-Host "[selftest] $($checks.Count - $failed.Count - $skipped.Count)/$($checks.Count - $skipped.Count) passed$skipNote"
if ($failed.Count -gt 0) { exit 1 }

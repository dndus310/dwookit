# DwoAssist: Blueprint graph formatting with Blueprint Assist. Dot-sourced by dwookit.ps1 (uses its paths and helpers).
#
# Blueprint Assist is a paid plugin by fpwong. dwookit never ships it: the user's own copy is used where it already
# is (the project's Plugins or the engine's), or copied from a folder the user names (--from <folder>, remembered per
# PC in %LOCALAPPDATA%\dwookit\assist.json) into Plugins\__BlueprintAssist. DwoAssist (plugin\DwoAssist) is dwookit's
# own editor plugin built against that copy: the "dwookit" menu section and Content Browser entries that format every
# graph of Blueprints, or check which graphs are not formatted (nothing changes).

$AssistDest   = Join-Path $Project 'Plugins\__DwoAssist'
$BaDest       = Join-Path $Project 'Plugins\__BlueprintAssist'
$AssistPcFile = Join-Path $AppDataDir 'assist.json'

function Read-BaPlugin([string]$Dir) {
    # $Dir holds BlueprintAssist.uplugin (or its parent does, as a Fab download unpacks it). Returns $null if neither.
    if (-not $Dir) { return $null }
    foreach ($d in @($Dir, (Join-Path $Dir 'BlueprintAssist'))) {
        $f = Join-Path $d 'BlueprintAssist.uplugin'
        if (Test-Path $f) {
            $j = Get-Content -Raw -Encoding UTF8 $f | ConvertFrom-Json
            $engine = if ($j.PSObject.Properties['EngineVersion']) { "$($j.EngineVersion)" } else { '' }
            return [pscustomobject]@{ Dir = (Resolve-Path $d).Path; Version = "$($j.VersionName)"; Engine = $engine }
        }
    }
    return $null
}

function Find-InstalledBa($Engine) {
    # Blueprint Assist the project or engine already has (not dwookit's copy). Where: project | engine.
    $roots = @(@{ Where = 'project'; Dir = (Join-Path $Project 'Plugins') })
    if ($Engine) { $roots += @{ Where = 'engine'; Dir = (Join-Path $Engine.Root 'Engine\Plugins') } }
    foreach ($r in $roots) {
        if (-not (Test-Path $r.Dir)) { continue }
        $hit = Get-ChildItem -Path $r.Dir -Recurse -Depth 3 -Filter 'BlueprintAssist.uplugin' -File -ErrorAction SilentlyContinue |
            Where-Object { $_.DirectoryName -ne $BaDest } | Select-Object -First 1
        if ($hit) { $p = Read-BaPlugin $hit.DirectoryName; $p | Add-Member -NotePropertyName Where -NotePropertyValue $r.Where; return $p }
    }
    return $null
}

function Get-AssistSourceArg {
    $i = [array]::IndexOf([string[]]@($Rest), '--from')
    if ($i -ge 0 -and $i + 1 -lt @($Rest).Count) { return "$(@($Rest)[$i + 1])" }
    if ($env:DWOOKIT_BLUEPRINT_ASSIST) { return $env:DWOOKIT_BLUEPRINT_ASSIST }
    if (Test-Path $AssistPcFile) { try { return "$((Get-Content -Raw -Encoding UTF8 $AssistPcFile | ConvertFrom-Json).blueprintAssistFrom)" } catch { } }
    return ''
}

function Test-BaEngine($Ba, $Engine) {
    # A Fab build is made for one engine (EngineVersion "5.7.0"): the same major.minor loads, another does not.
    if (-not $Ba.Engine) { return $true }
    return ($Ba.Engine.Split('.')[0..1] -join '.') -eq ($Engine.Version.Split('.')[0..1] -join '.')
}

function Resolve-BlueprintAssist($Engine) {
    # Returns @{ Dir; Version; Where = project|engine|dwookit; From } or fails with what to do.
    $own = Find-InstalledBa $Engine
    if ($own) { return $own }
    $from = Get-AssistSourceArg
    $ba = Read-BaPlugin $from
    if (-not $ba -and (Test-Path (Join-Path $BaDest 'BlueprintAssist.uplugin'))) {
        # an update without the source folder: keep the copy installed before
        $ba = Read-BaPlugin $BaDest
        $ba | Add-Member -NotePropertyName Where -NotePropertyValue 'dwookit'
        return $ba
    }
    if (-not $ba) {
        Fail ("DwoAssist needs Blueprint Assist (a Fab plugin by fpwong; dwookit does not include it). " +
              "Give the folder of your copy: __dwookit.bat tool install assist --from <folder with BlueprintAssist.uplugin>" +
              $(if ($from) { " ('$from' has no BlueprintAssist.uplugin)" } else { '' }))
    }
    if (-not (Test-BaEngine $ba $Engine)) { Fail "That Blueprint Assist is built for UE $($ba.Engine); this project uses UE $($Engine.Version). Download the matching version from Fab." }
    $ba | Add-Member -NotePropertyName Where -NotePropertyValue 'dwookit'
    $ba | Add-Member -NotePropertyName From -NotePropertyValue $ba.Dir
    return $ba
}

function Install-BaCopy($Ba) {
    # Copies the user's Blueprint Assist into Plugins\__BlueprintAssist (git-hidden, removed with DwoAssist).
    if ($Ba.Dir -eq $BaDest) { return }
    if ((Test-Path $BaDest) -and -not (Test-Managed $BaDest)) { Fail "$BaDest exists but is not managed by dwookit. Leaving it untouched." }
    if (Test-Path $BaDest) { Remove-Folder $BaDest 'Plugins\__BlueprintAssist' }
    New-Item -ItemType Directory -Force $BaDest | Out-Null
    Get-ChildItem -Force $Ba.Dir | Where-Object { $_.Name -notin @('Intermediate', 'Saved', '.git') } | ForEach-Object { Copy-Item -Recurse $_.FullName $BaDest }
    Set-PluginRulesTime $BaDest
    [IO.File]::WriteAllText((Join-Path $BaDest $Marker), "Your Blueprint Assist, copied by dwookit (DwoAssist) from $($Ba.Dir). Removed by '__dwookit.bat tool remove assist'.`n", $Utf8)
    New-Item -ItemType Directory -Force $AppDataDir | Out-Null
    Write-Json $AssistPcFile ([ordered]@{ blueprintAssistFrom = $Ba.Dir; version = $Ba.Version; savedAt = (Get-Date).ToString('o') })
}

function Install-Assist($Engine) {
    $ba = Resolve-BlueprintAssist $Engine
    $build = Get-PluginBuild $Engine 'DwoAssist' -Extra @{ BlueprintAssist = $ba.Dir } -ExtraKey "BlueprintAssist=$($ba.Version)"
    if ($ba.Where -eq 'dwookit') { Install-BaCopy $ba }
    if (Test-Path $AssistDest) {
        if (-not (Test-Managed $AssistDest)) { Fail "$AssistDest exists but is not managed by dwookit. Leaving it untouched." }
        Remove-Folder $AssistDest 'Plugins\__DwoAssist'
    }
    New-Item -ItemType Directory -Force $AssistDest | Out-Null
    Get-ChildItem $build.Dir | Where-Object { $_.Name -ne 'Intermediate' } | ForEach-Object { Copy-Item -Recurse $_.FullName $AssistDest }
    Set-PluginRulesTime $AssistDest
    $upluginPath = Join-Path $AssistDest 'DwoAssist.uplugin'
    $uplugin = Get-Content -Raw -Encoding UTF8 $upluginPath | ConvertFrom-Json
    $uplugin | Add-Member -NotePropertyName Installed -NotePropertyValue $false -Force
    [IO.File]::WriteAllText($upluginPath, ($uplugin | ConvertTo-Json -Depth 10), $Utf8)
    [IO.File]::WriteAllText((Join-Path $AssistDest $Marker), "Managed by dwookit (DwoAssist). Removed by '__dwookit.bat tool remove assist' or uninstall.`n", $Utf8)
    Set-ToolInstalled 'assist' @{ engine = $Engine.Version; blueprintAssist = "$($ba.Version)"; blueprintAssistAt = $ba.Where }
    $where = switch ($ba.Where) { 'project' { "the project's own copy ($($ba.Dir))" } 'engine' { "the engine's copy ($($ba.Dir))" } default { 'your copy in Plugins\__BlueprintAssist' } }
    Say "DwoAssist installed: Plugins\__DwoAssist (UE $($Engine.Version), editor-only), using Blueprint Assist $($ba.Version) from $where."
    Say "Blueprint editors: dwookit menu > graph formatting. Content Browser: right-click Blueprints > graph formatting (DwoAssist). Results: __dwookit\data\assist."
}

function Remove-Assist {
    if (-not (Test-Path $AssistDest) -and -not (Test-Path $BaDest)) { Say 'DwoAssist is not installed.'; Save-ToolRecord 'assist' $null; return }
    foreach ($d in @(@{ P = $AssistDest; N = 'Plugins\__DwoAssist' }, @{ P = $BaDest; N = 'Plugins\__BlueprintAssist' })) {
        if (-not (Test-Path $d.P)) { continue }
        if (-not (Test-Managed $d.P)) { Fail "$($d.P) exists but is not managed by dwookit. Leaving it untouched." }
        Remove-Folder $d.P $d.N
    }
    Save-ToolRecord 'assist' $null
    Say 'DwoAssist removed (Plugins\__DwoAssist and dwookit''s copy of Blueprint Assist). Formatted Blueprints stay as they are; Blueprint Assist the project or engine has of its own is not touched.'
}

function Get-AssistStatus($Rec) {
    # state and detail for Get-ToolStatus; $Rec is the tool record (where its Blueprint Assist came from)
    if (-not (Test-Path (Join-Path $AssistDest 'DwoAssist.uplugin'))) { return @{ State = 'none'; Detail = '' } }
    if (-not (Test-Managed $AssistDest)) { return @{ State = 'own'; Detail = '' } }
    $at = if ($Rec -and $Rec.PSObject.Properties['blueprintAssistAt']) { "$($Rec.blueprintAssistAt)" } else { 'dwookit' }
    $ver = if ($Rec -and $Rec.PSObject.Properties['blueprintAssist']) { "$($Rec.blueprintAssist)" } else { '' }
    if ($at -eq 'dwookit' -and -not (Read-BaPlugin $BaDest)) { return @{ State = 'installed'; Detail = 'Blueprint Assist missing: tool update assist --from <folder>' } }
    return @{ State = 'installed'; Detail = "Blueprint Assist $ver ($(switch ($at) { 'project' { 'project' } 'engine' { 'engine' } default { 'dwookit copy' } }))" }
}

function Show-AssistReport([string]$File) {
    $r = Get-Content -Raw -Encoding UTF8 $File | ConvertFrom-Json
    $results = @($r.results | Where-Object { $_ })
    $skipped = @($results | Where-Object { "$($_.status)" -like 'skipped*' }).Count
    Say "assist $($r.mode): $($r.graphs) graph(s), $($r.notFormatted) not formatted, $($r.errors) error(s), $skipped skipped ($($r.finishedUtc))"
    foreach ($g in $results) {
        $bp = ("$($g.blueprint)" -split '\.')[0]
        if ($g.status -eq 'checked' -and [int]$g.moved -ge 1) { Write-Host "  [not formatted] $bp $($g.graph): $($g.moved)/$($g.nodes) nodes move (max $($g.maxMove))" -ForegroundColor Yellow }
        elseif ($g.status -in @('no-handler', 'timeout')) { Write-Host "  [error] $bp $($g.graph): $($g.status)" -ForegroundColor Red }
        elseif ($r.mode -eq 'format' -and $g.status -eq 'formatted' -and [int]$g.moved -ge 1) { Write-Host "  [formatted] $bp $($g.graph): $($g.moved) node(s) moved" }
    }
    $md = Get-ChildItem (Split-Path -Parent $File) -Filter "$($r.mode)-*.md" -ErrorAction SilentlyContinue | Sort-Object Name -Descending | Select-Object -First 1
    if ($md) { Say "assist: report $($md.FullName)" }
    return $r
}

function Invoke-Assist {
    # assist check|format [/Game/Path/BP_X | /Game/Folder ...] (default /Game): opens the Unreal Editor on the project,
    # runs DwoAssist.Check or DwoAssist.Format (the same runs as the editor's dwookit menu) and closes it again.
    # assist status: the last check and format. Check changes nothing; format saves the Blueprints it formats.
    if (-not (Read-State)) { Fail 'Not connected. Connect the project first: __dwookit.bat connect' }
    if (-not (Test-Path (Join-Path $AssistDest 'DwoAssist.uplugin'))) { Fail 'DwoAssist is not installed in this project. Install it: __dwookit.bat tool install assist --from <Blueprint Assist folder>' }
    $mode = if ($Rest.Count) { "$($Rest[0])" } else { 'status' }
    $dir = Join-Path $ForgeDir 'data\assist'
    if ($mode -eq 'status') {
        $any = $false
        foreach ($m in 'check', 'format') {
            $f = Join-Path $dir "latest-$m.json"
            if (Test-Path $f) { $null = Show-AssistReport $f; $any = $true }
        }
        if (-not $any) { Say 'assist: no run yet. Start with: __dwookit.bat assist check' }
        return
    }
    if ($mode -notin @('check', 'format')) { Fail "Unknown assist action '$mode'. Use: assist [status] | check [paths] | format [paths]" }
    $paths = @(); $skip = $false
    foreach ($a in @($Rest | Select-Object -Skip 1)) {
        if ($skip) { $skip = $false; continue }
        if ("$a" -eq '--timeout') { $skip = $true; continue }
        if ($a -and -not "$a".StartsWith('--')) { $paths += "$a" }
    }
    if (-not $paths.Count) { $paths = @('/Game') }
    foreach ($p in $paths) { if ("$p" -notmatch '^/[A-Za-z0-9_]+(/[^\s,"]*)?$') { Fail "Not a content path: $p (use /Game/Folder or /Game/Folder/BP_Name)" } }
    $uproject = Get-UProject
    $engine = Resolve-Engine $uproject.Json.EngineAssociation
    if (Get-OpenEditor $uproject.Path) { Fail 'The Unreal Editor has this project open. Close it, or run it from the editor: dwookit menu > 그래프 정리.' }
    Assert-ModulesBuilt $uproject
    $latest = Join-Path $dir "latest-$mode.json"
    $before = if (Test-Path $latest) { (Get-Item $latest).LastWriteTimeUtc } else { [datetime]::MinValue }
    $exec = "DwoAssist.$((Get-Culture).TextInfo.ToTitleCase($mode)) $($paths -join ' ')"
    $logDir = Join-Path $DataDir 'logs'
    New-Item -ItemType Directory -Force $logDir | Out-Null
    $log = Join-Path $logDir "assist-$mode.log"
    $minutes = [int](Get-NativeArg '--timeout' '30')
    Say "assist ${mode}: $($paths -join ', ') (the Unreal Editor opens and closes by itself; do not use it meanwhile)"
    $p = Start-Process -FilePath (Get-EditorExe $engine) -PassThru -ArgumentList @("`"$($uproject.Path)`"", "-ExecCmds=`"$exec`"", '-DwoAssistQuit',
        '-nosplash', '-NoSound', "-ABSLOG=`"$log`"")
    if (-not $p.WaitForExit($minutes * 60 * 1000)) {
        Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
        Fail "assist ${mode}: no result after $minutes minutes; the editor was closed (log $log)."
    }
    if (-not (Test-Path $latest) -or (Get-Item $latest).LastWriteTimeUtc -le $before) { Fail "assist ${mode}: the editor wrote no report (log $log). Is Blueprint Assist enabled in the project?" }
    $r = Show-AssistReport $latest
    if ([int]$r.errors -gt 0) { exit 1 }
}

Register-Tool 'assist' @{
    Name = 'DwoAssist'; Order = 40; Aliases = @('blueprintassist')
    Hash = { Get-PluginSourceHash 'DwoAssist' }
    HasSource = { Test-Path (Join-Path $SystemDir 'plugin\DwoAssist\DwoAssist.uplugin') }
    Detect = { param($Rec) Get-AssistStatus $Rec }
    Invoke = {
        param($Action)
        if ($Action -eq 'remove') { Remove-Assist; return }
        $null = Set-ExcludeBlock
        Install-Assist (Resolve-Engine (Get-UProject).Json.EngineAssociation)
    }
}

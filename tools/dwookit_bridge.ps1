# DwoBridge: an MCP server for coding agents (docs/DWOBRIDGE.md). Dot-sourced by dwookit.ps1 (uses its paths and helpers).
#
# The server (tools\bridge_mcp.py, stdio) answers from dwookit's result files with the editor closed, and passes the
# editor tools (editor_state, asset_find, ...) to the DwoBridge editor plugin (plugin\DwoBridge, installed prebuilt
# into Plugins\__DwoBridge, hidden from git). The plugin listens on 127.0.0.1 only and writes the port and the
# session token to __dwookit\data\bridge\endpoint.json. It reads only: nothing is changed or saved.
#
#   bridge [status]            registrations, the MCP tools offered, recent calls
#   bridge register claude     claude mcp add --scope local (the user's ~/.claude.json for this project; no project file)
#   bridge register show       the settings to paste for Copilot (VS Code), Codex and Gemini CLI
#   bridge unregister          takes the registrations back out (remove and uninstall do it too)
#   bridge on|off              turns DwoBridge on or off without removing it (agents stay registered, get no tools)
#   bridge allow edit on|off   lets agents change the open editor (undoable transactions, saved only by 'save');
#                              off by default, only the user switches it (here or in the window), never an MCP tool
#   bridge serve               the MCP server itself; agents start it as: cmd /c <project>\__dwookit.bat bridge serve
#                              (the project launcher runs Python directly for it, so nothing else writes to stdout)

$BridgeScript = Join-Path $SystemDir 'tools\bridge_mcp.py'
$BridgeData   = Join-Path $ForgeDir 'data\bridge'
$BridgeConfig = Join-Path $ForgeDir 'bridge.json'
$BridgeDest   = Join-Path $Project 'Plugins\__DwoBridge'

function Get-BridgeHash {
    $sb = New-Object System.Text.StringBuilder
    foreach ($f in @('tools\bridge_mcp.py', 'tools\dwookit_bridge.ps1')) { [void]$sb.Append("$f=$((Get-FileHash -Algorithm SHA256 (Join-Path $SystemDir $f)).Hash);") }
    [void]$sb.Append("plugin=$(Get-PluginSourceHash 'DwoBridge')")
    return Get-TextHash $sb.ToString()
}

function Get-BridgeRegistered {
    # agent ids registered through 'bridge register' (bridge.json)
    if (-not (Test-Path $BridgeConfig)) { return @() }
    try { $c = Get-Content -Raw -Encoding UTF8 $BridgeConfig | ConvertFrom-Json } catch { return @() }
    if (-not $c -or -not $c.PSObject.Properties['registered'] -or -not $c.registered) { return @() }
    return @($c.registered.PSObject.Properties | ForEach-Object { $_.Name })
}

function Invoke-BridgePy([string[]]$PyArgs) {
    & python $BridgeScript @PyArgs --project $Project | Out-Host
    return $LASTEXITCODE
}

function Install-BridgePlugin($Engine) {
    # the prebuilt editor plugin, built once per engine version (Get-PluginBuild) and copied in like DwoAssist
    $build = Get-PluginBuild $Engine 'DwoBridge'
    if (Test-Path $BridgeDest) {
        if (-not (Test-Managed $BridgeDest)) { Fail "$BridgeDest exists but is not managed by dwookit. Leaving it untouched." }
        Remove-Folder $BridgeDest 'Plugins\__DwoBridge'
    }
    New-Item -ItemType Directory -Force $BridgeDest | Out-Null
    Get-ChildItem $build.Dir | Where-Object { $_.Name -ne 'Intermediate' } | ForEach-Object { Copy-Item -Recurse $_.FullName $BridgeDest }
    Set-PluginRulesTime $BridgeDest
    $upluginPath = Join-Path $BridgeDest 'DwoBridge.uplugin'
    $uplugin = Get-Content -Raw -Encoding UTF8 $upluginPath | ConvertFrom-Json
    $uplugin | Add-Member -NotePropertyName Installed -NotePropertyValue $false -Force
    [IO.File]::WriteAllText($upluginPath, ($uplugin | ConvertTo-Json -Depth 10), $Utf8)
    [IO.File]::WriteAllText((Join-Path $BridgeDest $Marker), "Managed by dwookit (DwoBridge). Removed by '__dwookit.bat tool remove bridge' or uninstall.`n", $Utf8)
}

function Remove-Bridge {
    if (@(Get-BridgeRegistered).Count) { $null = Invoke-BridgePy @('unregister', 'all') }
    if (Test-Path $BridgeDest) {
        if (-not (Test-Managed $BridgeDest)) { Fail "$BridgeDest exists but is not managed by dwookit. Leaving it untouched." }
        if (Get-OpenEditor (Get-UProject).Path) { Fail 'The Unreal Editor has this project open and has the DwoBridge plugin loaded. Close it, then remove DwoBridge.' }
        Remove-Folder $BridgeDest 'Plugins\__DwoBridge'
    }
    foreach ($p in @($BridgeData, $BridgeConfig)) { if (Test-Path $p) { Remove-Item -Recurse -Force $p } }
    Save-ToolRecord 'bridge' $null
    Say 'DwoBridge removed: Plugins\__DwoBridge, agent registrations, call log and settings.'
}

function Invoke-Bridge {
    $mode = if ($Rest.Count) { "$($Rest[0])" } else { 'status' }
    if ($mode -eq 'serve') {
        # an agent is on the other end of stdin/stdout: only the server may write there
        & python $BridgeScript serve --project $Project
        exit $LASTEXITCODE
    }
    if (-not (Read-State)) { Fail 'Not connected. Connect the project first: __dwookit.bat connect' }
    if (-not (Get-ToolRecords).Contains('bridge')) { Fail 'DwoBridge is not installed in this project. Install it: __dwookit.bat tool install bridge' }
    switch ($mode) {
        'status' { $a = @('status'); if ($Rest -contains '--json') { $a += '--json' }; exit (Invoke-BridgePy $a) }
        'register' {
            $who = if ($Rest.Count -gt 1) { "$($Rest[1])" } else { 'claude' }
            if ($who -notin @('claude', 'show')) { Fail "bridge register: '$who' is not registered automatically. Use: bridge register claude, or bridge register show for the settings of Copilot, Codex and Gemini CLI." }
            exit (Invoke-BridgePy @('register', $who))
        }
        'unregister' {
            $who = if ($Rest.Count -gt 1) { "$($Rest[1])" } else { 'all' }
            if ($who -notin @('claude', 'all')) { Fail "bridge unregister: '$who' is not registered automatically. Use: bridge unregister [claude]; remove other agents' settings in that agent." }
            exit (Invoke-BridgePy @('unregister', $who))
        }
        'on' { exit (Invoke-BridgePy @('on')) }
        'off' { exit (Invoke-BridgePy @('off')) }
        'allow' {
            $level = if ($Rest.Count -gt 1) { "$($Rest[1])" } else { '' }
            $state = if ($Rest.Count -gt 2) { "$($Rest[2])" } else { '' }
            if ($level -ne 'edit' -or $state -notin @('on', 'off')) { Fail 'Usage: bridge allow edit on|off   (python comes later)' }
            exit (Invoke-BridgePy @('allow', $level, $state))
        }
        default { Fail "Unknown bridge action '$mode'. Use: bridge [status] | on | off | register claude|show | unregister | allow edit on|off | serve" }
    }
}

Register-Tool 'bridge' @{
    # an install from before the editor plugin (stage 1) has no Plugins\__DwoBridge: the update adds it
    UpdateReason = { if (-not (Test-Path (Join-Path $BridgeDest 'DwoBridge.uplugin'))) { 'no-editor-plugin' } else { '' } }
    Name = 'DwoBridge'; Order = 50; Aliases = @('mcp')
    Hash = { Get-BridgeHash }
    HasSource = { (Test-Path $BridgeScript) -and (Test-Path (Join-Path $SystemDir 'plugin\DwoBridge\DwoBridge.uplugin')) }
    Detect = {
        param($Rec)
        if (-not $Rec) { return @{ State = 'none'; Detail = '' } }
        if ((Test-Path $BridgeDest) -and -not (Test-Managed $BridgeDest)) { return @{ State = 'own'; Detail = '' } }
        $reg = @(Get-BridgeRegistered)
        $detail = if ($reg.Count) { "registered: $($reg -join ', ')" } else { 'no agent registered (bridge register claude)' }
        $off = $false
        try { $c = Get-Content -Raw -Encoding UTF8 $BridgeConfig -ErrorAction Stop | ConvertFrom-Json; $off = $c.PSObject.Properties['enabled'] -and $c.enabled -eq $false } catch {}
        if ($off) { $detail = "off (bridge on); $detail" }
        return @{ State = 'installed'; Detail = $detail }
    }
    Invoke = {
        param($Action)
        if ($Action -eq 'remove') { Remove-Bridge; return }
        if (-not (Read-State)) { Fail 'Not connected. Connect the project first: __dwookit.bat connect' }
        $uproject = Get-UProject
        $engine = Resolve-Engine $uproject.Json.EngineAssociation
        if ((Test-Path $BridgeDest) -and (Get-OpenEditor $uproject.Path)) { Fail 'The Unreal Editor has this project open and has the DwoBridge plugin loaded. Close it, then update DwoBridge.' }
        $null = Set-ExcludeBlock
        Install-BridgePlugin $engine
        Set-ToolInstalled 'bridge' @{ engine = $engine.Version }
        New-Item -ItemType Directory -Force $BridgeData | Out-Null
        Say "DwoBridge $(if ($Action -eq 'update') { 'updated' } else { 'installed' }): an MCP server for coding agents, and Plugins\__DwoBridge (UE $($engine.Version), editor only, hidden from git)."
        Say 'Agents read dwookit results with the editor closed; with the editor open they also read its state, assets, level actors, property values and log. They change nothing until you allow editing (window, or bridge allow edit on); then each change is undoable and nothing is saved unless an agent calls save.'
        Say 'An editor that was already open loads the plugin the next time it starts.'
        if (-not @(Get-BridgeRegistered).Count) {
            Say 'Next: register it with your agent: __dwookit.bat bridge register claude   (Copilot, Codex, Gemini CLI: bridge register show)'
        }
    }
}

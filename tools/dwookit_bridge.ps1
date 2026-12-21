# DwoBridge: an MCP server for coding agents (docs/DWOBRIDGE.md). Dot-sourced by dwookit.ps1 (uses its paths and helpers).
#
# Stage 1: the server (tools\bridge_mcp.py, stdio) answers from dwookit's result files, so the editor may be closed.
# Installing puts nothing into the project: the tool record in __dwookit\state.json is the install. The DwoBridge
# editor plugin (Plugins\__DwoBridge, the tools that read and edit the open editor) comes with stage 2.
#
#   bridge [status]            registrations, the MCP tools offered, recent calls
#   bridge register claude     claude mcp add --scope local (the user's ~/.claude.json for this project; no project file)
#   bridge register show       the settings to paste for Copilot (VS Code), Codex and Gemini CLI
#   bridge unregister          takes the registrations back out (remove and uninstall do it too)
#   bridge serve               the MCP server itself; agents start it as: cmd /c <project>\__dwookit.bat bridge serve
#                              (the project launcher runs Python directly for it, so nothing else writes to stdout)

$BridgeScript = Join-Path $SystemDir 'tools\bridge_mcp.py'
$BridgeData   = Join-Path $ForgeDir 'data\bridge'
$BridgeConfig = Join-Path $ForgeDir 'bridge.json'

function Get-BridgeHash {
    $sb = New-Object System.Text.StringBuilder
    foreach ($f in @('tools\bridge_mcp.py', 'tools\dwookit_bridge.ps1')) { [void]$sb.Append("$f=$((Get-FileHash -Algorithm SHA256 (Join-Path $SystemDir $f)).Hash);") }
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

function Remove-Bridge {
    if (@(Get-BridgeRegistered).Count) { $null = Invoke-BridgePy @('unregister', 'all') }
    foreach ($p in @($BridgeData, $BridgeConfig)) { if (Test-Path $p) { Remove-Item -Recurse -Force $p } }
    Save-ToolRecord 'bridge' $null
    Say 'DwoBridge removed: agent registrations taken out, call log and settings deleted.'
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
        'unregister' { exit (Invoke-BridgePy @('unregister', 'all')) }
        default { Fail "Unknown bridge action '$mode'. Use: bridge [status] | register claude|show | unregister | serve" }
    }
}

Register-Tool 'bridge' @{
    Name = 'DwoBridge'; Order = 50; Aliases = @('mcp')
    Hash = { Get-BridgeHash }
    HasSource = { Test-Path $BridgeScript }
    Detect = {
        param($Rec)
        if (-not $Rec) { return @{ State = 'none'; Detail = '' } }
        $reg = @(Get-BridgeRegistered)
        $detail = if ($reg.Count) { "registered: $($reg -join ', ')" } else { 'no agent registered (bridge register claude)' }
        return @{ State = 'installed'; Detail = $detail }
    }
    Invoke = {
        param($Action)
        if ($Action -eq 'remove') { Remove-Bridge; return }
        if (-not (Read-State)) { Fail 'Not connected. Connect the project first: __dwookit.bat connect' }
        Set-ToolInstalled 'bridge'
        New-Item -ItemType Directory -Force $BridgeData | Out-Null
        Say "DwoBridge $(if ($Action -eq 'update') { 'updated' } else { 'installed' }): an MCP server that answers coding agents from dwookit's results (editor not needed)."
        Say 'It changes nothing in the project. Editor tools (read and edit the open Unreal Editor) come in a later version.'
        if (-not @(Get-BridgeRegistered).Count) {
            Say 'Next: register it with your agent: __dwookit.bat bridge register claude   (Copilot, Codex, Gemini CLI: bridge register show)'
        }
    }
}

# The tool registry of dwookit.ps1 (dot-sourced first). Each tool registers itself with Register-Tool where its own
# code lives (DwoLens, DwoCanvas, DwoConvert and DwoBuilder in dwookit.ps1, DwoAssist in dwookit_assist.ps1); the
# functions below work on any registered tool, so adding a tool adds one Register-Tool call and changes nothing here.
#
# A tool is:
#   Name, Scope       shown in 'tools' and the window ('project' or 'project+pc')
#   Order             place in the list ('tools --json' keeps it)
#   Aliases           other names 'tool install <name>' accepts
#   Hidden            a part of another tool with its own record (DwoLens's live state): not listed, not installable by id
#   Hash              { } -> the source hash recorded at install; a different one means "update"
#   HasSource         { } -> $true when this dwookit install carries the tool
#   Detect            { param($Rec) } -> @{ State = none|installed|own|legacy; Detail = '...'; Rec = (optional) the record to use }
#   UpdateReason      { } -> '' or why an up-to-date record still needs an update (an older layout of the tool)
#   Invoke            { param($Action) } install | update | remove

$ToolDefs = [ordered]@{}

function Register-Tool([string]$Id, [hashtable]$Def) {
    foreach ($k in @('Name', 'Hash', 'HasSource', 'Detect', 'Invoke')) {
        if (-not $Def.ContainsKey($k)) { throw "Register-Tool ${Id}: '$k' is missing" }
    }
    if (-not $Def.ContainsKey('Scope')) { $Def.Scope = 'project' }
    if (-not $Def.ContainsKey('Order')) { $Def.Order = 100 }
    if (-not $Def.ContainsKey('Aliases')) { $Def.Aliases = @() }
    if (-not $Def.ContainsKey('Hidden')) { $Def.Hidden = $false }
    $script:ToolDefs[$Id] = $Def
}

function Get-ToolIds {
    # the tools 'tools' lists and 'tool' accepts, in their order
    return @($ToolDefs.Keys | Where-Object { -not $ToolDefs[$_].Hidden } | Sort-Object { $ToolDefs[$_].Order }, { $_ })
}

function Resolve-ToolId([string]$Name) {
    # an id, a tool name (DwoLens) or an alias ('ci' is DwoBuilder's id before 3.x); '' when unknown
    $n = $Name.ToLowerInvariant()
    foreach ($id in $ToolDefs.Keys) {
        $d = $ToolDefs[$id]
        if ($n -eq $id -or $n -eq $d.Name.ToLowerInvariant() -or $d.Aliases -contains $n) {
            if (-not $d.Hidden) { return $id }
        }
    }
    foreach ($id in $ToolDefs.Keys) {   # a hidden part's names lead to the tool that carries it
        $d = $ToolDefs[$id]
        if ($d.Hidden -and $d.PartOf -and ($n -eq $id -or $n -eq $d.Name.ToLowerInvariant() -or $d.Aliases -contains $n)) { return $d.PartOf }
    }
    return ''
}

function Get-ToolSourceHash([string]$Id) { return & $ToolDefs[$Id].Hash }

function Test-ToolSource([string]$Id) {
    if (-not $ToolDefs.Contains($Id)) { return $false }
    return [bool](& $ToolDefs[$Id].HasSource)
}

function Get-ToolStatus([string]$Id, $EngineVersion) {
    # state: none | installed (up to date) | update | own (part of the project, never touched) | legacy (dwo-Lens 1.x install)
    $def = $ToolDefs[$Id]
    $rec = (Get-ToolRecords)[$Id]
    $found = & $def.Detect $rec
    if ($found.ContainsKey('Rec')) { $rec = $found.Rec }   # DwoBuilder keeps its record in __dwookit\ci.json
    $state = if ($found.State) { $found.State } else { 'none' }
    $detail = "$($found.Detail)"
    $source = Test-ToolSource $Id
    $availableHash = if ($source) { Get-ToolSourceHash $Id } else { '' }
    $reason = ''
    if ($state -eq 'installed') {
        $hash = if ($rec -and $rec.PSObject.Properties['hash']) { "$($rec.hash)" } else { '' }
        $engine = if ($rec -and $rec.PSObject.Properties['engine']) { "$($rec.engine)" } else { '' }
        $version = if ($rec -and $rec.PSObject.Properties['version']) { "$($rec.version)".Split('+')[0] } else { '' }
        if (-not $hash) { $state = 'update'; $reason = 'unknown-version' }
        elseif ($source -and $hash -ne $availableHash) { $state = 'update'; $reason = 'new-version' }
        # Installed by an older release: same plugin source, but its files (descriptor, marker, record) are
        # rewritten so the project carries nothing from the old version.
        elseif ($version -and $version -ne (Get-SystemVersion)) { $state = 'update'; $reason = 'older-release' }
        elseif ($engine -and $EngineVersion -and $engine -ne $EngineVersion) { $state = 'update'; $reason = 'engine-changed' }
    }
    # an older layout of the tool (no editor menu, runtime inside the editor plugin, no live state...): only when no
    # other reason was found, the update fixes it all the same
    if ($state -eq 'installed' -and $def.UpdateReason) {
        $why = "$(& $def.UpdateReason)"
        if ($why) { $state = 'update'; $reason = $why }
    }
    return [ordered]@{
        id = $Id; name = $def.Name; scope = $def.Scope; state = $state; reason = $reason; detail = $detail
        partOf = "$($def.PartOf)"; feature = "$($def.Feature)"
        installedVersion = $(if ($rec -and $rec.PSObject.Properties['version']) { "$($rec.version)" } else { '' })
        availableVersion = Get-SystemVersion
        availableHash = $availableHash
        installedHash = $(if ($rec -and $rec.PSObject.Properties['hash']) { "$($rec.hash)" } else { '' })
        installedEngine = $(if ($rec -and $rec.PSObject.Properties['engine']) { "$($rec.engine)" } else { '' })
        installedAt = $(if ($rec -and $rec.PSObject.Properties['installedAt']) { "$($rec.installedAt)" } elseif ($rec -and $rec.PSObject.Properties['registeredAt']) { "$($rec.registeredAt)" } else { '' })
        available = $source
    }
}

function Invoke-ToolAction([string]$Action, [string]$Id) {
    if ($Action -ne 'remove' -and -not (Test-ToolSource $Id)) { Fail "$($ToolDefs[$Id].Name) is not part of this dwookit install." }
    & $ToolDefs[$Id].Invoke $Action
    # The tool's agent skills and rules (agent-context\<tool>) follow its record: copied into the agents' reserved
    # folders once it is installed, removed with it (tools\dwookit_context.py, run by the agent context write).
    Update-AgentContext
}

function Get-ToolUsage {
    $ids = (Get-ToolIds) -join '|'
    return "Usage: __dwookit.bat tool install|update|remove <$ids> [--runtime: lens live state also in packaged games] [--from <folder>: your Blueprint Assist, for assist]   or   tool update --all"
}

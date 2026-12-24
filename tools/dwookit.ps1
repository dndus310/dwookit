# dwookit control script. Runs from the dwookit install folder (a git clone or an extracted zip);
# invoked by dwookit.bat, the GUI, or the project's __dwookit.bat launcher.
# Windows PowerShell 5.1 compatible. Never modifies tracked project files, except DwoConvert, which the user runs
# to migrate a Blueprint (it backs the asset up, writes Source\<Module>\DwoNative\ and adds modules to Build.cs; a
# Blueprint-only project first gets a C++ module: Source\ and a Modules entry in the .uproject, backed up).
#
# dwookit is a launcher: 'connect' prepares a project, then tools are installed, updated and removed one by one
# ('tool install|update|remove <id>', 'tools' lists versions and updates):
#   lens          DwoLens: analysis lines (analyze, verify, logs, smoke, perf, sizes, trace) + DwoLensInspector commandlet
#   convert       DwoConvert: Blueprint -> C++ migration (convert ..., also 'native ...') + DwoConvert commandlet
#   statemonitor  DwoStateMonitor: live runtime state viewer plugin (also sm-install, sm-remove)
#   canvas        DwoCanvas: design file -> UMG Widget Blueprint importer (also canvas-install, canvas-remove, canvas-import)
#   ci            DwoBuilder: compile and package (run here, need nothing installed) + Jenkins job and git hooks for
#                 automatic builds (tools\ci.ps1; the Jenkins itself is PC-wide)
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('connect', 'tool', 'attach', 'update', 'status', 'analyze', 'verify', 'logs', 'smoke', 'perf', 'sizes', 'trace', 'play', 'tools', 'gui',
                 'sm-install', 'sm-remove', 'sm-record', 'help', '-h', '--help', 'canvas-install', 'canvas-remove', 'canvas-import', 'canvas-validate',
                 'doctor', 'uninstall', 'detach', 'compile', 'package', 'bp', 'ctx', 'agent', 'live', 'live-ingest', 'library', 'personal', 'path', 'native', 'convert', 'assist', 'bridge',
                 'editor-task', 'ci-job', 'ci-trigger', 'ci-hook', 'ci-hooks', 'ci-status', 'ci-install', 'ci-start', 'ci-stop', 'ci-remove', 'ci-bundle')]
    [string]$Command,
    [Parameter(Mandatory = $true)]
    [string]$Project,
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$Rest
)

$ErrorActionPreference = 'Stop'
$Utf8 = New-Object System.Text.UTF8Encoding($false)
if ($Command -in @('-h', '--help')) { $Command = 'help' }

function Split-ArgText([string]$Text) {
    # A command line as cmd passed it: spaces separate, double quotes group (and are dropped), like %~1.
    $out = New-Object System.Collections.Generic.List[string]
    $cur = New-Object System.Text.StringBuilder
    $quoted = $false; $has = $false
    foreach ($ch in $Text.ToCharArray()) {
        if ($ch -eq '"') { $quoted = -not $quoted; $has = $true; continue }
        if (-not $quoted -and [char]::IsWhiteSpace($ch)) {
            if ($has) { $out.Add($cur.ToString()); [void]$cur.Clear(); $has = $false }
            continue
        }
        [void]$cur.Append($ch); $has = $true
    }
    if ($has) { $out.Add($cur.ToString()) }
    return , $out.ToArray()
}
# __dwookit.bat passes the arguments in DWOOKIT_ARGS, the whole command line as typed (tools\project-launcher.bat):
# cmd splits %1 at = and , and PowerShell would bind --out or -- itself. The first word is the command.
if ($null -ne $Rest -and @($Rest).Count -eq 1 -and $Rest[0] -eq '__dwookit_args_env__') {
    $words = Split-ArgText "$env:DWOOKIT_ARGS"
    $Rest = @($words | Select-Object -Skip 1)
}

$SystemDir   = Split-Path -Parent $PSScriptRoot
$Project     = (Resolve-Path $Project).Path.TrimEnd('\')
$ForgeDir    = Join-Path $Project '__dwookit'
$DataDir     = Join-Path $ForgeDir 'data'
$StatePath   = Join-Path $ForgeDir 'state.json'
$PluginDest  = Join-Path $Project 'Plugins\__DwoLensInspector'
$Marker      = '.dwookit-managed'
$Markers     = @('.dwookit-managed', '.dwo-forge-managed', '.dwo-lens-managed')   # dwo-Forge 2.x and dwo-Lens 1.x wrote the older ones
$BlockEnd    = '# <<< dwookit managed <<<'
$SmDest      = Join-Path $Project 'Plugins\__DwoStateMonitor'
$SmLegacyDest = Join-Path $Project 'Plugins\__StateMonitor'      # dwo-Lens 1.x install location
$CanvasDest  = Join-Path $Project 'Plugins\__DwoCanvas'           # DwoCanvas editor plugin (importer)
$CanvasRtDest = Join-Path $Project 'Plugins\__DwoCanvasRuntime'   # its runtime widgets, packaged only when used
$ConvertDest = Join-Path $Project 'Plugins\__DwoConvert'
$CanvasOldDest = Join-Path $Project 'Plugins\DwoCanvas'           # 2.0.0 installed it here, visible to git
$CanvasOldMarker = '.dwo-forge-installed'                      # ... with this marker
# Legacy names stay listed so leftovers of a migration in progress never show up in git.
# CLAUDE.local.md and the Copilot instructions files point coding agents at __dwookit\context\AGENT.md and the
# user's own project.instructions.md (tools\lens_agent.py). A file committed to git is never changed or removed.
$ManagedPaths = @('__dwookit/', '__dwookit.bat', 'Plugins/__DwoLensInspector/', 'Plugins/__DwoStateMonitor/', 'Plugins/__DwoConvert/', 'Plugins/__DwoAssist/', 'Plugins/__BlueprintAssist/', 'Plugins/__DwoBridge/',
                  'Plugins/__DwoCanvas/', 'Plugins/__DwoCanvasRuntime/', '__dwo-forge/', '__dwo-forge.bat', '__dwo-lens/', '__dwo-lens.bat', 'Plugins/__StateMonitor/',
                  '.github/instructions/dwo-forge.instructions.md',
                  'CLAUDE.local.md', '.github/instructions/dwookit.instructions.md',
                  '.github/instructions/project.instructions.md')
$LauncherPath = Join-Path $Project '__dwookit.bat'
$LedgerPath  = Join-Path $ForgeDir 'created-files.txt'   # files dwookit caused outside __dwookit (removed by uninstall)
$AppDataDir  = Join-Path $env:LOCALAPPDATA 'dwookit'
. (Join-Path $PSScriptRoot 'dwookit_tools.ps1')    # tool registry: Register-Tool, status, install/update/remove
. (Join-Path $PSScriptRoot 'dwookit_plugins.ps1')  # plugin builds: source hashes, the build cache
. (Join-Path $PSScriptRoot 'dwookit_assist.ps1')   # DwoAssist (Blueprint Assist formatting)
. (Join-Path $PSScriptRoot 'dwookit_bridge.ps1')   # DwoBridge (MCP server for coding agents)
# Earlier names, migrated on the first command run against the project: dwo-Forge 2.x, then dwo-Lens 1.x.
# FromBat: that version's launcher is the one running this command (it cannot be deleted while cmd reads it).
$LegacyGens = @(
    [pscustomobject]@{ Name = 'dwo-Forge'; Block = 'dwo-forge'; Dir = (Join-Path $Project '__dwo-forge')
                       Launcher = (Join-Path $Project '__dwo-forge.bat'); AppData = (Join-Path $env:LOCALAPPDATA 'dwo-Forge')
                       FromBat = ($env:DWO_FORGE_FROM_BAT -eq '1') -and ($env:DWOOKIT_FROM_BAT -ne '1') }
    [pscustomobject]@{ Name = 'dwo-Lens 1.x'; Block = 'dwo-lens'; Dir = (Join-Path $Project '__dwo-lens')
                       Launcher = (Join-Path $Project '__dwo-lens.bat'); AppData = (Join-Path $env:LOCALAPPDATA 'dwo-Lens')
                       FromBat = ($env:DWO_LENS_FROM_BAT -eq '1') -and ($env:DWO_FORGE_FROM_BAT -ne '1') -and ($env:DWOOKIT_FROM_BAT -ne '1') }
)
$BlockNames = '(dwookit|dwo-forge|dwo-lens)'

function Say([string]$Message) { Write-Host "[dwookit] $Message" }
function Fail([string]$Message) { Write-Host "[dwookit] ERROR: $Message" -ForegroundColor Red; exit 1 }

function Write-Json($Path, $Object) {
    $dir = Split-Path -Parent $Path
    if (-not (Test-Path $dir)) { New-Item -ItemType Directory -Force $dir | Out-Null }
    [IO.File]::WriteAllText($Path, ($Object | ConvertTo-Json -Depth 10), $Utf8)
}

function Read-State {
    if (-not (Test-Path $StatePath)) { return $null }
    $s = Get-Content -Raw -Encoding UTF8 $StatePath | ConvertFrom-Json
    if (-not $script:StateChecked) {
        $script:StateChecked = $true
        $s = Repair-MovedState $s
    }
    return $s
}

# The project folder was moved or renamed (GeoSync50 -> Geosync, 2026-12-11) or the .uproject renamed: state.json
# kept the old name, repository root and exclude file, so new exclude entries went to a file that no longer existed
# (installed tools showed up in git) and uninstall would clean the wrong file. Refreshed on the first read.
function Repair-MovedState($s) {
    $files = @(Get-ChildItem -Path $Project -Filter *.uproject -File -ErrorAction SilentlyContinue)
    if ($files.Count -ne 1) { return $s }
    $name = $files[0].BaseName
    $rootGone = $s.vcs -and $s.vcs -ne 'none' -and $s.vcsRoot -and -not (Test-Path -LiteralPath "$($s.vcsRoot)")
    if ($s.project -eq $name -and -not $rootGone) { return $s }
    $was = "$($s.project) at $($s.vcsRoot)"
    $vcs = Set-ExcludeBlock
    $set = @{ project = $name; vcs = $vcs.Kind; vcsRoot = $vcs.Top; excludeFile = $vcs.Exclude; updatedAt = (Get-Date).ToString('o') }
    foreach ($k in $set.Keys) { $s | Add-Member -NotePropertyName $k -NotePropertyValue $set[$k] -Force }
    Write-Json $StatePath $s
    # stderr: commands with --json print only JSON on stdout
    [Console]::Error.WriteLine("[dwookit] The project moved or was renamed (was $was): connection refreshed for $name$(if ($vcs.Top) { " in $($vcs.Top)" }).")
    return $s
}

# ---------------------------------------------------------------- project / engine
function Get-UProject {
    $files = @(Get-ChildItem -Path $Project -Filter *.uproject -File)
    if ($files.Count -ne 1) { Fail "Expected exactly one .uproject in $Project, found $($files.Count)." }
    $json = Get-Content -Raw -Encoding UTF8 $files[0].FullName | ConvertFrom-Json
    return [pscustomobject]@{ Path = $files[0].FullName; Name = $files[0].BaseName; Json = $json;
                              IsCode = (Test-Path (Join-Path $Project 'Source')) }
}

function Resolve-Engine([string]$Association) {
    $e = Find-Engine $Association
    if (-not $e) {
        $have = @(Get-InstalledEngines | ForEach-Object { $_.version } | Sort-Object { [version]$_ } -Unique)
        $installed = if ($have.Count) { "Engines on this PC: $($have -join ', ')." } else { 'No Unreal Engine is installed on this PC.' }
        Fail ("Cannot find the engine for EngineAssociation '$Association'. $installed " +
              "Install UE $Association, or open the project once in an installed engine (Unreal offers to convert it) " +
              "or change EngineAssociation in the .uproject, then run this again.")
    }
    return $e
}

function Get-InstalledEngines {
    # Every engine this PC knows: launcher installs and source builds registered by UnrealVersionSelector.
    $list = @()
    $dat = Join-Path $env:ProgramData 'Epic\UnrealEngineLauncher\LauncherInstalled.dat'
    if (Test-Path $dat) {
        foreach ($i in @((Get-Content -Raw $dat | ConvertFrom-Json).InstallationList | Where-Object { $_.AppName -like 'UE_*' })) {
            $list += [ordered]@{ association = $i.AppName.Substring(3); root = $i.InstallLocation }
        }
    }
    $key = 'HKCU:\Software\Epic Games\Unreal Engine\Builds'
    if (Test-Path $key) {
        foreach ($p in (Get-ItemProperty $key).PSObject.Properties | Where-Object { $_.Name -match '^\{.+\}$' }) {
            $list += [ordered]@{ association = $p.Name; root = "$($p.Value)" }
        }
    }
    foreach ($e in $list) {
        $f = Join-Path $e.root 'Engine\Build\Build.version'
        $e['version'] = $(if (Test-Path $f) { $v = Get-Content -Raw $f | ConvertFrom-Json; "$($v.MajorVersion).$($v.MinorVersion).$($v.PatchVersion)" } else { '' })
    }
    return @($list | Where-Object { $_.version })
}

function Find-Engine([string]$Association) {
    # Like Resolve-Engine, but $null instead of stopping (status and tool listings must work without an engine).
    $root = $null
    if ($Association -match '^\{.+\}$') {
        $key = 'HKCU:\Software\Epic Games\Unreal Engine\Builds'
        if (Test-Path $key) { $root = (Get-ItemProperty $key).$Association }
    } else {
        $dat = Join-Path $env:ProgramData 'Epic\UnrealEngineLauncher\LauncherInstalled.dat'
        if (Test-Path $dat) {
            $entry = (Get-Content -Raw $dat | ConvertFrom-Json).InstallationList |
                     Where-Object { $_.AppName -eq "UE_$Association" } | Select-Object -First 1
            if ($entry) { $root = $entry.InstallLocation }
        }
        if (-not $root) {
            $key = "HKLM:\SOFTWARE\EpicGames\Unreal Engine\$Association"
            if (Test-Path $key) { $root = (Get-ItemProperty $key).InstalledDirectory }
        }
    }
    if (-not $root -or -not (Test-Path $root)) { return $null }
    $root = (Resolve-Path $root).Path
    $versionFile = Join-Path $root 'Engine\Build\Build.version'
    if (-not (Test-Path $versionFile)) { return $null }
    $v = Get-Content -Raw $versionFile | ConvertFrom-Json
    return [pscustomobject]@{
        Root    = $root
        Version = "$($v.MajorVersion).$($v.MinorVersion).$($v.PatchVersion)"
        Cmd     = Join-Path $root 'Engine\Binaries\Win64\UnrealEditor-Cmd.exe'
        RunUAT  = Join-Path $root 'Engine\Build\BatchFiles\RunUAT.bat'
    }
}

# ---------------------------------------------------------------- git
function Invoke-Utf8([scriptblock]$Block) {
    # git and Python (PYTHONUTF8) print UTF-8, but Windows PowerShell decodes captured native output with the
    # console code page (949 on Korean Windows), which garbles non-ASCII paths. Decode as UTF-8 for this call only.
    $prev = [Console]::OutputEncoding
    try { [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false) } catch { }
    try { & $Block } finally { try { [Console]::OutputEncoding = $prev } catch { } }
}
function Invoke-Git([string[]]$GitArgs) {
    # git is optional: a project without version control (or a PC without git) simply has no repository.
    if (-not (Get-Command git -ErrorAction SilentlyContinue)) { return $null }
    $ErrorActionPreference = 'Continue'
    $out = Invoke-Utf8 { & git -C $Project @GitArgs 2>$null }
    if ($LASTEXITCODE -ne 0) { return $null }
    return $out
}

# How the project is version controlled:
#   own    - the project folder is a git repository root
#   parent - the project sits inside a larger git repository (paths are prefixed in that repository's exclude)
#   none   - no git; nothing to hide, so no exclude is written
function Get-Vcs {
    $top = Invoke-Git @('rev-parse', '--show-toplevel')
    if (-not $top) { return [pscustomobject]@{ Kind = 'none'; Top = $null; Prefix = ''; Exclude = $null; Ignored = $false } }
    # Prefix comparison stays correct through junctions, symlinks and redirected profile paths.
    $prefix = ((Invoke-Utf8 { & git -C $Project rev-parse --show-prefix 2>$null }) | Out-String).Trim()
    $excl = Invoke-Git @('rev-parse', '--path-format=absolute', '--git-path', 'info/exclude')
    $exclude = $(if ($excl) { ("$excl" -replace '/', '\') } else { $null })
    # A repository at the user folder or a drive root (dotfiles, or a git init there by mistake) is not the project's:
    # no exclude entries go there. Ignored = $true still names its exclude file so a block written before is removed.
    $topWin = ("$top" -replace '/', '\').TrimEnd('\')
    $userDir = "$env:USERPROFILE".TrimEnd('\')
    if ($prefix -and (($userDir -and $topWin -ieq $userDir) -or $topWin -match '^[A-Za-z]:$')) {
        return [pscustomobject]@{ Kind = 'none'; Top = "$top"; Prefix = $prefix; Exclude = $exclude; Ignored = $true }
    }
    return [pscustomobject]@{ Kind = $(if ($prefix) { 'parent' } else { 'own' }); Top = "$top"; Prefix = $prefix; Exclude = $exclude; Ignored = $false }
}

function Get-ExcludeLines([string]$Path) {
    if (-not (Test-Path $Path)) { return @() }
    return @([IO.File]::ReadAllLines($Path))
}

# One block per project, so several projects inside one parent repository keep separate entries.
function Get-BlockId($Vcs) { if ($Vcs.Prefix) { return $Vcs.Prefix } else { return '.' } }

function Set-ExcludeBlock {
    $vcs = Get-Vcs
    if ($vcs.Ignored) { $null = Clear-ExcludeBlock; return $vcs }
    if ($vcs.Kind -eq 'none' -or -not $vcs.Exclude) { return $vcs }
    $id = Get-BlockId $vcs
    $lines = Get-ExcludeLines $vcs.Exclude
    $kept = Remove-Block $lines $id
    $block = @("# >>> dwookit managed: $id (do not edit) >>>") + @(@($ManagedPaths) + @(Get-InstalledPaths) | ForEach-Object { '/' + $vcs.Prefix + $_ }) + @($BlockEnd)
    $all = @($kept | Where-Object { $_ -ne $null }) + @('') + $block
    $dir = Split-Path -Parent $vcs.Exclude
    if (-not (Test-Path $dir)) { New-Item -ItemType Directory -Force $dir | Out-Null }
    [IO.File]::WriteAllText($vcs.Exclude, (($all -join "`n").Trim() + "`n"), $Utf8)
    return $vcs
}

# Removes this project's block, whether written by dwookit or an earlier name ('# >>> dwo-forge managed: <id> ...',
# '# >>> dwo-lens managed: <id> ...').
# The unnamed block of the oldest versions belongs to the repository root project.
function Remove-Block([string[]]$Lines, [string]$Id) {
    $out = New-Object System.Collections.Generic.List[string]
    $inside = $false
    foreach ($line in $Lines) {
        if ($line -match "^# >>> $BlockNames managed") {
            $legacy = $line -notmatch "^# >>> $BlockNames managed: "
            $mine = ($legacy -and $Id -eq '.') -or $line -match ("^# >>> $BlockNames managed: " + [regex]::Escape($Id) + ' ')
            if ($mine) { $inside = $true; continue }
        }
        if ($inside) {
            if ($line -match "^# <<< $BlockNames managed") { $inside = $false }
            continue
        }
        $out.Add($line)
    }
    while ($out.Count -gt 0 -and [string]::IsNullOrWhiteSpace($out[$out.Count - 1])) { $out.RemoveAt($out.Count - 1) }
    return ,$out.ToArray()
}

function Clear-ExcludeBlock {
    $vcs = Get-Vcs
    if (($vcs.Kind -eq 'none' -and -not $vcs.Ignored) -or -not $vcs.Exclude -or -not (Test-Path $vcs.Exclude)) { return $false }
    $lines = Get-ExcludeLines $vcs.Exclude
    $kept = Remove-Block $lines (Get-BlockId $vcs)
    if ($kept.Count -eq ($lines | Where-Object { $_ -ne $null }).Count) { return $false }
    $text = ''
    if ($kept.Count -gt 0) { $text = ($kept -join "`n") + "`n" }
    [IO.File]::WriteAllText($vcs.Exclude, $text, $Utf8)
    return $true
}

function Test-BlockPresent([switch]$Legacy) {
    # Default: the current dwookit block. -Legacy: a block written by an earlier name (dwo-Forge, dwo-Lens 1.x).
    $vcs = Get-Vcs
    if (($vcs.Kind -eq 'none' -and -not $vcs.Ignored) -or -not $vcs.Exclude -or -not (Test-Path $vcs.Exclude)) { return $false }
    $id = Get-BlockId $vcs
    $text = Get-Content -Raw $vcs.Exclude
    if (-not $text) { return $false }
    if ($Legacy) {
        foreach ($g in $LegacyGens) {
            if (($text -like "*# >>> $($g.Block) managed: $id *") -or ($id -eq '.' -and $text -like "*# >>> $($g.Block) managed (do not edit)*")) { return $true }
        }
        return $false
    }
    return ($text -like "*# >>> dwookit managed: $id *")
}

# Folders the engine itself rewrites whenever an editor or commandlet runs (ignored by the standard UE .gitignore).
$VolatileDirs = @('Saved/', 'Intermediate/', 'DerivedDataCache/', 'Binaries/', '.vs/')

function Get-ProjectStatus {
    # Porcelain status of the project folder, used to prove attach/uninstall leave no trace.
    # Engine work folders are excluded: running the editor always touches them.
    # Porcelain paths are relative to the repository root; strip the project prefix (parent repository case).
    $prefix = ((Invoke-Utf8 { & git -C $Project rev-parse --show-prefix 2>$null }) | Out-String).Trim()
    $s = Invoke-Git @('status', '--porcelain', '--untracked-files=all', '--', '.')
    if (-not $s) { return '' }
    $kept = @($s) | Where-Object {
        $path = $_.Substring(3).Trim('"')
        if ($prefix -and $path.StartsWith($prefix)) { $path = $path.Substring($prefix.Length) }
        -not ($VolatileDirs | Where-Object { $path.StartsWith($_) })
    }
    return (@($kept) -join "`n")
}

function Read-SharedText([string]$Path) {
    # Reads a log that a lingering engine child process may still hold open for writing.
    $share = [IO.FileShare]([int][IO.FileShare]::ReadWrite -bor [int][IO.FileShare]::Delete)
    $fs = New-Object IO.FileStream -ArgumentList $Path, ([IO.FileMode]::Open), ([IO.FileAccess]::Read), $share
    try { $sr = New-Object IO.StreamReader($fs, [Text.Encoding]::UTF8); return $sr.ReadToEnd() } finally { $fs.Dispose() }
}

function Test-Managed([string]$Dir) {
    # A plugin folder dwookit (or dwo-Lens 1.x) installed: it carries one of the marker files.
    foreach ($m in $Markers) { if (Test-Path (Join-Path $Dir $m)) { return $true } }
    return $false
}

# DwoLens's editor plugin: a source plugin with prebuilt editor binaries (like DwoConvert and DwoStateMonitor), so
# the editor loads it without compiling and a C++ project's own build finds its source when it is enabled (an enabled
# binary-only project plugin stops UnrealBuildTool). Editor module only: cooks and packages never contain it, and the
# project needs no .uproject entry. Enabled when its editor menu is on (default; --no-editor-menu turns it off) or
# Live Lens is on; otherwise it loads only for dwookit's commandlet runs (-EnablePlugins=DwoLensInspector).
$LensNoMenuMarker = '.dwookit-no-editor-menu'

function Test-LensMenu {
    return (Test-Path (Join-Path $PluginDest 'DwoLensInspector.uplugin')) -and -not (Test-Path (Join-Path $PluginDest $LensNoMenuMarker))
}

function Install-Plugin($Build) {
    # the menu choice survives an update unless this command changes it
    $menu = if ($Rest -contains '--no-editor-menu') { $false } elseif ($Rest -contains '--editor-menu') { $true }
            elseif (Test-Path (Join-Path $PluginDest 'DwoLensInspector.uplugin')) { -not (Test-Path (Join-Path $PluginDest $LensNoMenuMarker)) } else { $true }
    Remove-Plugin
    New-Item -ItemType Directory -Force $PluginDest | Out-Null
    Get-ChildItem $Build.Dir | Where-Object { $_.Name -ne 'Intermediate' } | ForEach-Object { Copy-Item -Recurse $_.FullName $PluginDest }
    Set-PluginRulesTime $PluginDest
    $upluginPath = Join-Path $PluginDest 'DwoLensInspector.uplugin'
    $uplugin = Get-Content -Raw -Encoding UTF8 $upluginPath | ConvertFrom-Json
    $uplugin | Add-Member -NotePropertyName EnabledByDefault -NotePropertyValue ($menu -or (Test-LiveEnabled)) -Force
    $uplugin | Add-Member -NotePropertyName Installed -NotePropertyValue $false -Force
    [IO.File]::WriteAllText($upluginPath, ($uplugin | ConvertTo-Json -Depth 10), $Utf8)
    if (-not $menu) { [IO.File]::WriteAllText((Join-Path $PluginDest $LensNoMenuMarker), "DwoLens's editor menu is off (tool install lens --editor-menu turns it on).`n", $Utf8) }
    [IO.File]::WriteAllText((Join-Path $PluginDest $Marker), "Managed by dwookit (DwoLens inspector). Removed by '__dwookit.bat uninstall'.`n", $Utf8)
}

function Remove-EmptyPluginsFolder {
    # Remove Plugins\ only when attach created it (it did not exist before) and nothing else is in it now.
    $plugins = Join-Path $Project 'Plugins'
    $state = Read-State
    $existed = $state -and $state.PSObject.Properties['pluginsFolderExisted'] -and [bool]$state.pluginsFolderExisted
    if (-not $existed -and (Test-Path $plugins) -and -not (Get-ChildItem -Force $plugins)) { Remove-Item -Force $plugins }
}

function Remove-Plugin {
    if (-not (Test-Path $PluginDest)) { return }
    if (-not (Test-Managed $PluginDest)) {
        Fail "$PluginDest exists but is not managed by dwookit. Leaving it untouched."
    }
    Remove-Folder $PluginDest 'Plugins\__DwoLensInspector'
    Remove-EmptyPluginsFolder
}

function Remove-Folder([string]$Path, [string]$What) {
    # Removes a folder; a file held open (an editor using a plugin DLL) stops the command with a clear message.
    try { Remove-Item -Recurse -Force $Path -ErrorAction Stop }
    catch { Fail "Cannot remove $What ($Path): $($_.Exception.Message) Close the Unreal Editor and try again." }
}

# ---------------------------------------------------------------- DwoStateMonitor (provided tool)
function Get-StateMonitorReferences {
    # Project code that includes or calls the state monitor. Removing the plugin would break those builds.
    $refs = @()
    foreach ($dir in @('Source', 'Plugins')) {
        $path = Join-Path $Project $dir
        if (-not (Test-Path $path)) { continue }
        $refs += Get-ChildItem -Path $path -Recurse -File -Include *.h, *.cpp, *.cs -ErrorAction SilentlyContinue |
                 Where-Object { $_.FullName -notlike '*\Plugins\__*' } |
                 Select-String -Pattern 'StateMonitor' -List | ForEach-Object { $_.Path.Substring($Project.Length + 1) + ':' + $_.LineNumber }
    }
    return $refs
}

function Get-StaleStateMonitorDeps {
    # Places that still name the module/plugin 'StateMonitor' (dwo-Lens 1.x). With DwoStateMonitor they must say
    # 'DwoStateMonitor'; class names and headers did not change, so nothing else in the code needs editing.
    $hits = @()
    foreach ($dir in @('Source', 'Plugins')) {
        $path = Join-Path $Project $dir
        if (-not (Test-Path $path)) { continue }
        $hits += Get-ChildItem -Path $path -Recurse -File -Filter *.Build.cs -ErrorAction SilentlyContinue |
                 Where-Object { $_.FullName -notlike '*\Plugins\__*' -and $_.Name -ne 'StateMonitor.Build.cs' } |
                 Select-String -Pattern '"StateMonitor"' | ForEach-Object { $_.Path.Substring($Project.Length + 1) + ':' + $_.LineNumber + '  (Build.cs dependency)' }
    }
    $files = @(Get-ChildItem -Path $Project -Filter *.uproject -File)
    if ($files.Count -eq 1) {
        $json = Get-Content -Raw -Encoding UTF8 $files[0].FullName | ConvertFrom-Json
        if (@($json.Plugins | Where-Object { $_.Name -eq 'StateMonitor' }).Count -gt 0) { $hits += "$($files[0].Name)  (Plugins entry)" }
    }
    return $hits
}

function Write-StaleDepsWarning {
    # Returns $true when something still names the old module.
    if (Find-OwnStateMonitor) { return $false }   # the project ships its own plugin; its names are its business
    $stale = @(Get-StaleStateMonitorDeps)
    if ($stale.Count -eq 0) { return $false }
    Write-Host '[dwookit] WARNING: the plugin is now named DwoStateMonitor, but the project still refers to "StateMonitor":' -ForegroundColor Yellow
    $stale | Select-Object -First 15 | ForEach-Object { Write-Host "    $_" -ForegroundColor Yellow }
    Say '  Replace "StateMonitor" with "DwoStateMonitor" in those Build.cs dependency lists / .uproject Plugins entries.'
    Say '  Class names (UStateMonitorSubsystem, ...) and includes stay the same; saved Blueprints load through CoreRedirects.'
    return $true
}

function Find-OwnStateMonitor {
    # A state monitor that belongs to the project itself (not installed by dwookit/dwo-Lens).
    $plugins = Join-Path $Project 'Plugins'
    if (-not (Test-Path $plugins)) { return $null }
    return Get-ChildItem -Path $plugins -Recurse -Include 'DwoStateMonitor.uplugin', 'StateMonitor.uplugin' -ErrorAction SilentlyContinue |
           Where-Object { $_.FullName -notlike '*\Plugins\__*' } | Select-Object -First 1
}

function Get-InstalledStateMonitor {
    # The managed install: DwoStateMonitor (current) or __StateMonitor (dwo-Lens 1.x, migrated by update/sm-install).
    if (Test-Path $SmDest) { return [pscustomobject]@{ Dir = $SmDest; Legacy = $false; Uplugin = (Join-Path $SmDest 'DwoStateMonitor.uplugin') } }
    if (Test-Path $SmLegacyDest) { return [pscustomobject]@{ Dir = $SmLegacyDest; Legacy = $true; Uplugin = (Join-Path $SmLegacyDest 'StateMonitor.uplugin') } }
    return $null
}

function Test-RuntimeMode([string]$UpluginPath) {
    if (-not (Test-Path $UpluginPath)) { return $false }
    return -not ((Get-Content -Raw -Encoding UTF8 $UpluginPath) -match 'TargetAllowList')
}

function Install-StateMonitor($Engine, [bool]$Runtime) {
    $build = Get-PluginBuild $Engine 'DwoStateMonitor'
    if (Test-Path $SmDest) { Remove-Folder $SmDest 'Plugins\__DwoStateMonitor' }
    New-Item -ItemType Directory -Force $SmDest | Out-Null
    # Installed as a source plugin with prebuilt editor binaries: the editor opens without compiling, and
    # packaging (including Blueprint-only projects) builds a game target that contains DwoStateMonitor.
    Get-ChildItem $build.Dir | Where-Object { $_.Name -ne 'Intermediate' } | ForEach-Object { Copy-Item -Recurse $_.FullName $SmDest }
    Set-PluginRulesTime $SmDest
    Copy-PluginExtras 'DwoStateMonitor' $SmDest   # Config\Engine.ini: CoreRedirects /Script/StateMonitor -> /Script/DwoStateMonitor
    $upluginPath = Join-Path $SmDest 'DwoStateMonitor.uplugin'
    $uplugin = Get-Content -Raw -Encoding UTF8 $upluginPath | ConvertFrom-Json
    $uplugin | Add-Member -NotePropertyName EnabledByDefault -NotePropertyValue $true -Force
    $uplugin | Add-Member -NotePropertyName Installed -NotePropertyValue $false -Force
    if (-not $Runtime) {
        # Default: editor and PIE only. Packaged games never load the module, so installing it cannot
        # change or break a package. (A Blueprint-only package uses the stock UnrealGame executable,
        # which cannot contain a plugin the .uproject does not list.)
        foreach ($m in $uplugin.Modules) { $m | Add-Member -NotePropertyName TargetAllowList -NotePropertyValue @('Editor') -Force }
    }
    [IO.File]::WriteAllText($upluginPath, ($uplugin | ConvertTo-Json -Depth 10), $Utf8)
    [IO.File]::WriteAllText((Join-Path $SmDest $Marker), "DwoStateMonitor installed by dwookit as DwoLens's live state. Removed with '__dwookit.bat tool remove lens'.`n", $Utf8)
    Set-ToolInstalled 'statemonitor' @{ engine = $Engine.Version; mode = $(if ($Runtime) { 'runtime' } else { 'editor' }) }
}

function Write-RuntimeStateMonitorNote($UProject) {
    # What a runtime install changes for packaged games. A C++ project's game target builds every project plugin that
    # is enabled by default, so the next package contains it with no project file edited (checked on Geosync,
    # 2026-12-10). A Blueprint-only package uses the stock UnrealGame executable: only a plugin the .uproject lists
    # gets in.
    if ($UProject.IsCode) {
        Say 'Packaged games contain it from the next package on (__dwookit.bat package); no project file needs editing.'
        Say 'Start one with: __dwookit.bat play --mode package (Shipping connects only with -StateMonitorLive=1, which play adds).'
    } else {
        Say 'Blueprint-only project: packaged games contain it only when the .uproject lists it:'
        Say '  add {"Name": "DwoStateMonitor", "Enabled": true} to Plugins in the .uproject, then package again.'
        Say 'Remove that entry before removing DwoLens.'
    }
}

function Move-LegacyStateMonitor($Engine) {
    # dwo-Lens 1.x installed the plugin as Plugins\__StateMonitor (module StateMonitor). Replace it with
    # Plugins\__DwoStateMonitor in the same mode. Saved assets resolve through the plugin's CoreRedirects.
    if (-not (Test-Path $SmLegacyDest)) { return $false }
    if (-not (Test-Managed $SmLegacyDest)) { Say 'Plugins\__StateMonitor is not managed by dwookit; leaving it.'; return $false }
    $runtime = Test-RuntimeMode (Join-Path $SmLegacyDest 'StateMonitor.uplugin')
    Say "Migrating Plugins\__StateMonitor (dwo-Lens 1.x) to Plugins\__DwoStateMonitor ($(if ($runtime) { 'runtime' } else { 'editor and PIE' }))..."
    Install-StateMonitor $Engine $runtime
    Remove-Folder $SmLegacyDest 'Plugins\__StateMonitor'
    Say 'StateMonitor migrated to DwoStateMonitor.'
    $null = Write-StaleDepsWarning
    return $true
}

function Invoke-SmInstall {
    if (-not (Read-State)) { Fail 'Not connected. Connect the project first: __dwookit.bat connect' }
    # DwoStateMonitor is DwoLens's live state now: installing it is installing (or updating) DwoLens
    if (-not (Find-OwnStateMonitor)) { Say 'DwoStateMonitor is part of DwoLens now (live state): installing DwoLens with it.'; Invoke-ToolAction 'install' 'lens'; return }
    $own = Find-OwnStateMonitor
    if ($own) { Fail "The project already contains a state monitor plugin ($($own.FullName.Substring($Project.Length + 1))). Nothing to install." }
    $uproject = Get-UProject
    $engine = Resolve-Engine $uproject.Json.EngineAssociation
    $null = Set-ExcludeBlock
    $runtime = $Rest -contains '--runtime'
    $legacy = (Test-Path $SmLegacyDest) -and (Test-Managed $SmLegacyDest)
    if ($legacy -and -not $runtime) { $runtime = Test-RuntimeMode (Join-Path $SmLegacyDest 'StateMonitor.uplugin') }
    Install-StateMonitor $engine $runtime
    if ($legacy) { Remove-Folder $SmLegacyDest 'Plugins\__StateMonitor'; Say 'Replaced the dwo-Lens 1.x install (Plugins\__StateMonitor).' }
    if ($runtime) {
        Say "DwoStateMonitor installed for runtime: Plugins\__DwoStateMonitor (UE $($engine.Version))"
        Write-RuntimeStateMonitorNote $uproject
    } else {
        Say "DwoStateMonitor installed for editor and PIE: Plugins\__DwoStateMonitor (UE $($engine.Version))"
        Say 'Packaged builds are not affected. For packaged games use: __dwookit.bat tool install lens --runtime'
    }
    Say 'Live view: open dwookit > DwoStateMonitor, then Play in the editor or run __dwookit.bat play. No project code needed.'
    Say 'Optional: Blueprint Watch State Object / Submit State Snapshot. C++: UStateMonitorSubsystem::Get(this)->Submit(TEXT("Id"), State).'
    $null = Write-StaleDepsWarning
}

function Remove-StateMonitor([bool]$Force) {
    $installed = @(@($SmDest, $SmLegacyDest) | Where-Object { Test-Path $_ })
    if ($installed.Count -eq 0) { return $true }
    foreach ($dir in $installed) { if (-not (Test-Managed $dir)) { Fail "$dir is not managed by dwookit. Leaving it untouched." } }
    $refs = @(Get-StateMonitorReferences)
    if ($refs.Count -gt 0 -and -not $Force) {
        Say 'Project code still uses the state monitor. Removing the plugin would break the build:'
        $refs | Select-Object -First 15 | ForEach-Object { Write-Host "    $_" }
        Say 'Remove those references first, or run again with --force.'
        return $false
    }
    foreach ($dir in $installed) { Remove-Folder $dir (Split-Path -Leaf $dir) }
    Remove-EmptyPluginsFolder
    Save-ToolRecord 'statemonitor' $null
    Say 'DwoStateMonitor removed.'
    return $true
}

function Invoke-SmRemove {
    if (-not (Get-InstalledStateMonitor)) { Say 'DwoStateMonitor is not installed by dwookit.'; return }
    if (-not (Remove-StateMonitor ($Rest -contains '--force'))) { exit 1 }
}

# ---------------------------------------------------------------- DwoCanvas (provided tool)
# Managed like DwoStateMonitor: the source stays in dwookit and is installed as two plugins, both git-excluded:
#   Plugins\__DwoCanvas         DwoCanvasEditor: importer, commandlet, menus, tests. Editor only, never packaged.
#   Plugins\__DwoCanvasRuntime  DwoCanvasRuntime: the widgets (UDwoCanvasShape, UDwoCanvasFrame) and the shape
#                               material that generated Widget Blueprints use in the game.
# The editor plugin enables the runtime for the editor (a plugin dependency limited to Editor targets). Packaged
# games get it only when something in the project uses it: Sync-CanvasRuntime sets its EnabledByDefault from the
# Content assets (and project code) that name DwoCanvasRuntime, after an install, after canvas-import and before
# every package. Removal is refused while such assets exist (unless --force). DwoCanvas 0.2 and earlier shipped one
# plugin with both modules in Plugins\__DwoCanvas; tool update canvas replaces it with the two.
function Get-CanvasState {
    # none | managed (installed by dwookit) | own (the project's own copy)
    if (Test-Path (Join-Path $CanvasDest 'DwoCanvas.uplugin')) {
        if (Test-Managed $CanvasDest) { return 'managed' }
        return 'own'
    }
    if (Test-Path (Join-Path $CanvasOldDest $CanvasOldMarker)) { return 'managed' }   # 2.0.0 install, not moved yet
    $plugins = Join-Path $Project 'Plugins'
    if ((Test-Path $plugins) -and (Get-ChildItem -Path $plugins -Recurse -Include 'DwoCanvas.uplugin', 'DwoCanvasRuntime.uplugin' -ErrorAction SilentlyContinue |
                                   Where-Object { $_.FullName -notlike '*\Plugins\__*' } | Select-Object -First 1)) { return 'own' }
    # Only the runtime left (the editor plugin was deleted by hand): still ours to update or remove.
    if ((Test-Path (Join-Path $CanvasRtDest 'DwoCanvasRuntime.uplugin')) -and (Test-Managed $CanvasRtDest)) { return 'managed' }
    return 'none'
}

function Test-CanvasSplit {
    # $true when the managed install has the separate runtime plugin (DwoCanvas 0.3 and later).
    return (Test-Path (Join-Path $CanvasRtDest 'DwoCanvasRuntime.uplugin')) -and (Test-Managed $CanvasRtDest)
}

function Get-CanvasUsers([switch]$SkipTests) {
    # Assets that reference DwoCanvasRuntime: its classes (/Script/DwoCanvasRuntime, widgets generated by canvas-import
    # or placed by hand) or its content (/DwoCanvasRuntime/Materials). -SkipTests leaves out what the DwoCanvas
    # automation tests leave in Content\DwoCanvasTests.
    $content = Join-Path $Project 'Content'
    if (-not (Test-Path $content)) { return @() }
    $users = New-Object System.Collections.Generic.List[string]
    $latin1 = [Text.Encoding]::GetEncoding(28591)   # one char per byte
    foreach ($f in (Get-ChildItem -Path $content -Recurse -File -Include *.uasset, *.umap -ErrorAction SilentlyContinue)) {
        if ($SkipTests -and $f.FullName -match '\\Content\\(DwoCanvasTests|DesignBridgeTests)\\') { continue }
        # Imported class and package names live in the package header (name and import tables) at the start
        # of the file; the first 8 MB cover it for any realistic widget, and the bulk data after it never matters.
        $stream = [IO.File]::OpenRead($f.FullName)
        try {
            $buffer = New-Object byte[] ([Math]::Min($stream.Length, 8MB))
            $read = $stream.Read($buffer, 0, $buffer.Length)
        } finally { $stream.Dispose() }
        if ($latin1.GetString($buffer, 0, $read).Contains('DwoCanvasRuntime')) { $users.Add($f.FullName.Substring($Project.Length + 1)) }
    }
    return $users.ToArray()
}

function Get-CanvasRuntimeNeeds {
    # Why a packaged game needs DwoCanvasRuntime: assets that use it, or project code that depends on the module.
    $why = @()
    $users = @(Get-CanvasUsers -SkipTests)
    if ($users.Count) { $why += "$($users.Count) asset(s) use it ($(($users | Select-Object -First 3) -join ', ')$(if ($users.Count -gt 3) { ', ...' }))" }
    foreach ($hit in @(Find-BuildCsDeps @('DwoCanvasRuntime'))) { $why += "$($hit.File) depends on the module" }
    return $why
}

function Sync-CanvasRuntime([switch]$Always) {
    # Packaged games include DwoCanvasRuntime only when the project uses it. The editor always loads it (DwoCanvas
    # depends on it for Editor targets), so this changes nothing in the editor. Prints a line when the setting
    # changes, or always with -Always.
    if (-not (Test-CanvasSplit)) { return }
    $path = Join-Path $CanvasRtDest 'DwoCanvasRuntime.uplugin'
    $json = Get-Content -Raw -Encoding UTF8 $path | ConvertFrom-Json
    $was = $json.PSObject.Properties['EnabledByDefault'] -and [bool]$json.EnabledByDefault
    $why = @(Get-CanvasRuntimeNeeds)
    $want = $why.Count -gt 0
    if ($want -ne $was -or -not $json.PSObject.Properties['EnabledByDefault']) {
        $json | Add-Member -NotePropertyName EnabledByDefault -NotePropertyValue $want -Force
        [IO.File]::WriteAllText($path, ($json | ConvertTo-Json -Depth 10), $Utf8)
    }
    if ($want -eq $was -and -not $Always) { return }
    if ($want) { Say "DwoCanvasRuntime is packaged with the game: $($why -join '; ')." }
    else { Say 'DwoCanvasRuntime stays out of packaged games: no asset or project code uses it.' }
}

function Install-CanvasPlugin($Build, [string]$Name, [string]$Dest, [bool]$EnabledByDefault, [string]$Note) {
    New-Item -ItemType Directory -Force $Dest | Out-Null
    Get-ChildItem $Build.Dir | Where-Object { $_.Name -ne 'Intermediate' } | ForEach-Object { Copy-Item -Recurse $_.FullName $Dest }
    Set-PluginRulesTime $Dest
    Copy-PluginExtras $Name $Dest     # Config\ (CoreRedirects), Schema\, Samples\, Tools\, README
    $upluginPath = Join-Path $Dest "$Name.uplugin"
    $uplugin = Get-Content -Raw -Encoding UTF8 $upluginPath | ConvertFrom-Json
    $uplugin | Add-Member -NotePropertyName EnabledByDefault -NotePropertyValue $EnabledByDefault -Force
    $uplugin | Add-Member -NotePropertyName Installed -NotePropertyValue $false -Force
    [IO.File]::WriteAllText($upluginPath, ($uplugin | ConvertTo-Json -Depth 10), $Utf8)
    [IO.File]::WriteAllText((Join-Path $Dest $Marker),
        "$Name $($uplugin.VersionName) installed by dwookit ($(Get-SystemCommit)) as $Note. Removed by '__dwookit.bat canvas-remove' or uninstall.`n", $Utf8)
}

function Invoke-CanvasInstall {
    if (-not (Read-State)) { Fail 'Not connected. Connect the project first: __dwookit.bat connect' }
    $state = Get-CanvasState
    if ($state -eq 'own') { Fail 'The project already contains its own DwoCanvas plugin. Nothing to install.' }
    foreach ($name in @('DwoCanvas', 'DwoCanvasRuntime')) {
        $src = Join-Path $SystemDir "plugin\$name\$name.uplugin"
        if (-not (Test-Path $src)) { Fail "DwoCanvas is not part of this dwookit install ($src missing)." }
    }
    $uproject = Get-UProject
    $engine = Resolve-Engine $uproject.Json.EngineAssociation
    # Prebuilt editor binaries, like DwoStateMonitor: Blueprint-only projects open without compiling. Both are built
    # before anything is replaced, so a failed build leaves the current install as it was.
    $runtime = Get-PluginBuild $engine 'DwoCanvasRuntime' 'DwoCanvasRuntime'
    $editor = Get-PluginBuild $engine 'DwoCanvas' 'DwoCanvasEditor'
    $null = Set-ExcludeBlock
    $split = Test-CanvasSplit
    $combined = (Test-Path (Join-Path $CanvasDest 'DwoCanvas.uplugin')) -and -not $split
    if (Test-Path $CanvasDest) { Remove-Folder $CanvasDest 'Plugins\__DwoCanvas' }
    if (Test-Path $CanvasRtDest) { Remove-Folder $CanvasRtDest 'Plugins\__DwoCanvasRuntime' }
    if (Test-Path (Join-Path $CanvasOldDest $CanvasOldMarker)) { Remove-Folder $CanvasOldDest 'Plugins\DwoCanvas (2.0.0 install)'; $combined = $true }
    Install-CanvasPlugin $runtime 'DwoCanvasRuntime' $CanvasRtDest $false "DwoCanvas's runtime widgets (packaged only when used)"
    Install-CanvasPlugin $editor 'DwoCanvas' $CanvasDest $true 'DwoCanvas (editor)'
    Set-ToolInstalled 'canvas' @{ engine = $engine.Version }
    if ($combined) { Say 'The earlier DwoCanvas (one plugin with the runtime inside) was replaced by the editor and runtime plugins.' }
    Say "DwoCanvas installed (UE $($engine.Version)), hidden from git like the other dwookit plugins:"
    Say '  Plugins\__DwoCanvas         importer, editor only'
    Say '  Plugins\__DwoCanvasRuntime  widgets that generated Widget Blueprints use in the game'
    Sync-CanvasRuntime -Always
    if (-not $uproject.IsCode) { Say 'Blueprint-only project: prebuilt editor binaries are included, so the editor opens without compiling.' }
    Say 'Widget Blueprints made by canvas-import use DwoCanvasRuntime: anyone opening them needs DwoCanvas installed too.'
    Say 'Next: __dwookit.bat canvas-validate <file.dwocanvas.json>, then canvas-import <file>.'
}

function Move-OldCanvasInstall {
    # 2.0.0 installed DwoCanvas visibly as Plugins\DwoCanvas; move it to the managed, git-excluded location.
    # It is still the one-plugin layout: tool update canvas splits it.
    if (-not (Test-Path (Join-Path $CanvasOldDest $CanvasOldMarker))) { return }
    if (Test-Path $CanvasDest) { return }
    try { Move-Item $CanvasOldDest $CanvasDest -ErrorAction Stop }
    catch { Say "Plugins\DwoCanvas (2.0.0 install) could not be moved to Plugins\__DwoCanvas: $($_.Exception.Message) Close the editor and run any command again."; return }
    Remove-Item -Force (Join-Path $CanvasDest $CanvasOldMarker) -ErrorAction SilentlyContinue
    [IO.File]::WriteAllText((Join-Path $CanvasDest $Marker), "DwoCanvas installed by dwookit. Removed by '__dwookit.bat canvas-remove' or uninstall.`n", $Utf8)
    $null = Set-ExcludeBlock
    Say 'Moved Plugins\DwoCanvas to Plugins\__DwoCanvas (managed by dwookit, hidden from git).'
    Say 'Run __dwookit.bat tool update canvas to move its runtime widgets into their own plugin (Plugins\__DwoCanvasRuntime).'
}

function Get-CanvasDirs {
    # Every managed DwoCanvas folder: editor, runtime and a 2.0.0 install not moved yet. Never the project's own.
    return @(@($CanvasDest, $CanvasRtDest, $CanvasOldDest) | Where-Object { (Test-Path $_) -and ((Test-Managed $_) -or (Test-Path (Join-Path $_ $CanvasOldMarker))) })
}

function Remove-Canvas([bool]$Force) {
    # $true when nothing managed is left. The project's own DwoCanvas is never touched.
    $dirs = @(Get-CanvasDirs)
    if ($dirs.Count -eq 0) { return $true }
    $users = @(Get-CanvasUsers)
    if ($users.Count -gt 0 -and -not $Force) {
        Say "$($users.Count) asset(s) still use DwoCanvasRuntime (generated widgets). Removing the plugin would break them:"
        $users | Select-Object -First 15 | ForEach-Object { Write-Host "    $_" }
        Say 'Delete or rebuild those widgets first, or run again with --force.'
        return $false
    }
    foreach ($dir in $dirs) { Remove-Folder $dir (Split-Path -Leaf $dir) }
    Remove-EmptyPluginsFolder
    Save-ToolRecord 'canvas' $null
    Say "DwoCanvas removed ($(($dirs | ForEach-Object { 'Plugins\' + (Split-Path -Leaf $_) }) -join ', '))."
    if ($Command -ne 'uninstall') { Say 'Generated widgets, import records (DwoCanvas\Records) and reports (Saved\DwoCanvas) stay; uninstall removes them on request.' }
    return $true
}

function Invoke-CanvasRemove {
    $state = Get-CanvasState
    if ($state -eq 'none') { Say 'DwoCanvas is not installed.'; return }
    if ($state -eq 'own') { Fail 'DwoCanvas in this project was not installed by dwookit. Leaving it untouched.' }
    if (-not (Remove-Canvas ($Rest -contains '--force'))) { exit 1 }
}

function Get-FileArg {
    # First argument that is not an option (and not the value of --doc).
    $skip = $false
    foreach ($a in $Rest) {
        if ($skip) { $skip = $false; continue }
        if (-not $a) { continue }
        if ($a -eq '--doc') { $skip = $true; continue }
        if ($a.StartsWith('--')) { continue }
        return $a
    }
    return $null
}

function Resolve-DesignFile {
    $file = Get-FileArg
    if (-not $file) { Fail "Usage: $Command <file.dwocanvas.json>" }
    foreach ($candidate in @($file, (Join-Path $Project $file))) {
        if ($candidate -and (Test-Path -LiteralPath $candidate -PathType Leaf)) { return (Resolve-Path -LiteralPath $candidate).Path }
    }
    Fail "Design file not found: $file"
}

function Get-CanvasReports([datetime]$Since) {
    $dir = Join-Path $Project 'Saved\DwoCanvas\Reports'
    if (-not (Test-Path $dir)) { return @() }
    return @(Get-ChildItem $dir -Filter *.txt -File | Where-Object { $_.LastWriteTime -ge $Since } | Sort-Object LastWriteTime -Descending)
}

function Get-CanvasImportOutcome([int]$Code, [string[]]$ReportLines, [string]$LogText) {
    # What the exit code means. The DwoCanvas commandlet returns 1 only when its report has errors, but Unreal also
    # exits non-zero when anything else logged an error (a Widget Blueprint failing to compile), so a report with
    # "0 error(s)" and exit code 1 means errors outside the report: those are the log's "LogX: Error:" lines.
    $errors = $null; $warnings = $null
    foreach ($l in @($ReportLines)) {
        if ($l -match '(\d+)\s+error\(s\),\s*(\d+)\s+warning\(s\)') { $errors = [int]$Matches[1]; $warnings = [int]$Matches[2]; break }
    }
    $unreal = @()
    $outside = $Code -ne 0 -and $errors -eq 0
    if ($outside) {
        $unreal = @(($LogText -split "`r?`n") | Where-Object { $_ -match '\bLog\w+:\s+Error:\s' } |
                    ForEach-Object { ($_ -replace '^\[[^\]]*\]\[\s*\d+\]', '').Trim() } | Select-Object -Unique | Select-Object -First 10)
    }
    $text = if ($Code -eq 0) { 'no errors' }
            elseif ($null -eq $errors) { 'errors; no DwoCanvas report to say which' }
            elseif ($errors -gt 0) { "$errors error(s) in the DwoCanvas report" }
            else { "the DwoCanvas report has 0 errors$(if ($warnings) { " and $warnings warning(s)" }); the errors are Unreal's, outside the report" }
    return [pscustomobject]@{ ReportErrors = $errors; ReportWarnings = $warnings; Outside = $outside; UnrealErrors = $unreal; Text = $text }
}

function Invoke-CanvasImport {
    $file = Resolve-DesignFile
    if ((Get-CanvasState) -eq 'none') { Fail 'DwoCanvas is not installed in this project. Run canvas-install first.' }
    $uproject = Get-UProject
    $engine = Resolve-Engine $uproject.Json.EngineAssociation
    $reset = ($Rest -contains '--reset') -or ($Rest -contains '--reset-overrides')
    $doc = $null
    $list = @($Rest)
    for ($k = 0; $k -lt $list.Count - 1; $k++) { if ($list[$k] -eq '--doc') { $doc = $list[$k + 1] } }
    $logDir = if (Test-Path $ForgeDir) { Join-Path $DataDir 'canvas' } else { Join-Path $Project 'Saved\DwoCanvas\Logs' }
    New-Item -ItemType Directory -Force $logDir | Out-Null
    $log = Join-Path $logDir ('import-' + (Get-Date).ToString('yyyyMMdd-HHmmss') + '.log')
    $arguments = "`"$($uproject.Path)`" -run=DwoCanvasImport -File=`"$file`""
    if ($reset) { $arguments += ' -ResetOverrides' }
    if ($doc) { $arguments += " -Doc=`"$doc`"" }
    Say "canvas-import $(Split-Path -Leaf $file)$(if ($reset) { ' (reset overrides)' })$(if ($doc) { " (document $doc)" })"
    Say 'Close the Unreal Editor first: the import saves Widget Blueprints an open editor may hold.'
    $since = (Get-Date).AddSeconds(-2)
    $sw = [Diagnostics.Stopwatch]::StartNew()
    & cmd /c "`"$($engine.Cmd)`" $arguments -unattended -nullrhi -nosplash -nopause -NoSound -stdout -FullStdOutLogOutput > `"$log`" 2>&1"
    $code = $LASTEXITCODE
    $report = $null
    if (Test-Path $log) {
        foreach ($line in ((Read-SharedText $log) -split "`r?`n")) { if ($line -match 'Report:\s*(.+\.txt)\s*$') { $report = $Matches[1].Trim() } }
    }
    # The commandlet prints the path relative to the engine's working folder (Engine\Binaries\Win64).
    if ($report -and -not [IO.Path]::IsPathRooted($report)) { $report = [IO.Path]::GetFullPath((Join-Path (Split-Path -Parent $engine.Cmd) $report)) }
    if (-not $report -or -not (Test-Path -LiteralPath $report)) { $r = Get-CanvasReports $since | Select-Object -First 1; $report = if ($r) { $r.FullName } else { $null } }
    if ($report) {
        $report = (Resolve-Path -LiteralPath $report).Path
        $lines = [IO.File]::ReadAllLines($report, [Text.Encoding]::UTF8)
        $lines | Select-Object -First 2 | ForEach-Object { Say $_ }
        $lines | Where-Object { $_ -like 'ERROR*' } | Select-Object -First 10 | ForEach-Object { Write-Host "    $_" -ForegroundColor Red }
        $lines | Where-Object { $_ -like 'WARN*' } | Select-Object -First 10 | ForEach-Object { Write-Host "    $_" -ForegroundColor Yellow }
    }
    $outcome = Get-CanvasImportOutcome $code $(if ($report) { $lines } else { $null }) $(if (Test-Path $log) { Read-SharedText $log } else { '' })
    if (Test-Path $ForgeDir) {
        Write-Json (Join-Path $DataDir 'canvas\last.json') ([ordered]@{
            schema = 'forge.canvas/0.1'; file = $file; reset = [bool]$reset; doc = $doc; exitCode = $code; report = $report
            reportErrors = $outcome.ReportErrors; reportWarnings = $outcome.ReportWarnings; unrealErrors = @($outcome.UnrealErrors)
            log = $log; seconds = [math]::Round($sw.Elapsed.TotalSeconds, 1); finishedAt = (Get-Date).ToString('o') })
    }
    Say "canvas-import finished in $([math]::Round($sw.Elapsed.TotalSeconds)) s, exit code $code ($($outcome.Text))"
    if ($outcome.Outside) {
        Say 'Unreal logged errors outside the DwoCanvas report (for example a Widget Blueprint that does not compile):'
        if ($outcome.UnrealErrors.Count) { $outcome.UnrealErrors | ForEach-Object { Write-Host "    $_" -ForegroundColor Red } }
        Say "Engine log: $log"
    }
    if ($report) { Say "Report: $report" } else { Say "No report was written. Engine log: $log" }
    Sync-CanvasRuntime   # the import may have made the first (or removed the last) widget that uses DwoCanvasRuntime
    if ($code -ne 0) { exit $code }
}

function Invoke-CanvasValidate {
    $file = Resolve-DesignFile
    $pyRoot = Join-Path $SystemDir 'canvas\python'
    if (-not (Test-Path (Join-Path $pyRoot 'dwocanvas'))) { Fail "The DwoCanvas validator is not available in this install ($pyRoot\dwocanvas missing)." }
    if (-not (Get-Command python -ErrorAction SilentlyContinue)) { Fail 'Python 3.10+ is required for canvas-validate.' }
    $previous = $env:PYTHONPATH
    $env:PYTHONPATH = if ($previous) { "$pyRoot;$previous" } else { $pyRoot }
    $pyArgs = @('-m', 'dwocanvas', 'validate', $file)
    if ($Rest -contains '--json') { $pyArgs += '--json' } else { Say "canvas-validate $(Split-Path -Leaf $file)" }
    $ErrorActionPreference = 'Continue'
    & python @pyArgs
    $code = $LASTEXITCODE
    $env:PYTHONPATH = $previous
    if ($code -ne 0) { exit $code }
}

function Get-SystemCommit {
    # Version of the install folder: VERSION file, plus the commit when it is a git clone.
    $versionFile = Join-Path $SystemDir 'VERSION'
    $v = if (Test-Path $versionFile) { (Get-Content -Raw $versionFile).Trim() } else { 'dev' }
    if (Test-Path (Join-Path $SystemDir '.git')) {
        $c = & git -C $SystemDir rev-parse --short HEAD 2>$null
        if ($LASTEXITCODE -eq 0 -and $c) { return "$v+$c" }
    }
    return $v
}

function Add-Created([string]$Path) {
    # Remembers a file dwookit caused outside __dwookit so uninstall can offer to remove it.
    if (-not $Path -or -not (Test-Path $ForgeDir)) { return }
    [IO.File]::AppendAllText($LedgerPath, $Path.Substring($Project.Length + 1) + "`n", $Utf8)
}

function Test-LauncherOutdated {
    # The project's __dwookit.bat differs from the one this dwookit writes (older connection).
    if (-not (Test-Path $LauncherPath)) { return $false }
    $src = Join-Path $SystemDir 'tools\project-launcher.bat'
    return [Convert]::ToBase64String([IO.File]::ReadAllBytes($LauncherPath)) -ne [Convert]::ToBase64String([IO.File]::ReadAllBytes($src))
}

function Install-Launcher {
    # The project's __dwookit.bat: a small launcher that finds this install folder (home.txt) and runs dwookit.ps1.
    $src = Join-Path $SystemDir 'tools\project-launcher.bat'
    $existing = if (Test-Path $LauncherPath) { [IO.File]::ReadAllBytes($LauncherPath) } else { $null }
    $new = [IO.File]::ReadAllBytes($src)
    if (-not $existing -or [Convert]::ToBase64String($existing) -ne [Convert]::ToBase64String($new)) {
        # A running __dwookit.bat is read line by line by cmd; replace it only after it finished.
        if ($env:DWOOKIT_FROM_BAT -eq '1' -and $existing) {
            $oldText = [Text.Encoding]::ASCII.GetString($existing)
            if ($oldText -match '(?m)^:dwookit_args\b' -and $oldText -match '(?m)^shift\s*$') {
                # Launchers up to 3.0.0 read their arguments with a bare 'shift', which also shifts %0: their
                # own "move launcher.next over %~f0" then wrote a file named after the last argument (compile,
                # verify, ...) next to the project and never updated themselves. Replace this one from a
                # hidden process once the cmd running it has exited, and clean up what the old swap left.
                $cmdPid = (Get-CimInstance Win32_Process -Filter "ProcessId=$PID" -ErrorAction SilentlyContinue).ParentProcessId
                Remove-Item (Join-Path $ForgeDir 'launcher.next') -Force -ErrorAction SilentlyContinue
                foreach ($stray in Get-ChildItem $Project -File -ErrorAction SilentlyContinue | Where-Object { $_.Extension -eq '' -and $_.Length -lt 20000 }) {
                    $text = [IO.File]::ReadAllText($stray.FullName)
                    if ($text.StartsWith('@echo off') -and $text.Contains('dwookit project launcher')) {
                        Remove-Item $stray.FullName -Force
                        Say "Removed '$($stray.Name)': a copy of __dwookit.bat that an older launcher wrote by mistake."
                    }
                }
                $script = "try { Wait-Process -Id $cmdPid -Timeout 3600 -ErrorAction SilentlyContinue } catch {}; Copy-Item -LiteralPath '$($src -replace "'", "''")' -Destination '$($LauncherPath -replace "'", "''")' -Force"
                Start-Process powershell -WindowStyle Hidden -ArgumentList @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', $script) | Out-Null
            } else {
                Copy-Item $src (Join-Path $ForgeDir 'launcher.next') -Force
            }
        }
        else { Copy-Item $src $LauncherPath -Force }
    }
}

# ---------------------------------------------------------------- migration from earlier names (dwo-Forge 2.x, dwo-Lens 1.x)
function Merge-Folder([string]$From, [string]$To) {
    # Moves what is missing in $To; anything $To already has wins. Locked files are left for the next run.
    New-Item -ItemType Directory -Force $To | Out-Null
    foreach ($c in @(Get-ChildItem -Force $From -ErrorAction SilentlyContinue)) {
        if ($c.Name -eq 'launcher.next') { Remove-Item -Force $c.FullName -ErrorAction SilentlyContinue; continue }
        $target = Join-Path $To $c.Name
        try {
            if (-not (Test-Path $target)) { Move-Item $c.FullName $target -ErrorAction Stop }
            elseif ($c.PSIsContainer) { Merge-Folder $c.FullName $target }
            else { Remove-Item -Force $c.FullName -ErrorAction Stop }
        } catch { }
    }
    if (-not (Get-ChildItem -Force $From -ErrorAction SilentlyContinue)) { Remove-Item -Force -Recurse $From -ErrorAction SilentlyContinue }
}

function Move-LegacyAppData {
    # %LOCALAPPDATA%\dwo-Forge and \dwo-Lens (plugin and GUI caches, GUI settings, kept run histories) -> \dwookit.
    # 2.0.0's GUI launcher could leave a FILE named dwo-Forge (a copied gui.json); it blocks every cache below.
    foreach ($g in $LegacyGens) {
        if (Test-Path $g.AppData -PathType Leaf) { Remove-Item -Force $g.AppData -ErrorAction SilentlyContinue }
        if (-not (Test-Path $g.AppData)) { continue }
        $moved = $false
        if (-not (Test-Path $AppDataDir)) {
            try { Move-Item $g.AppData $AppDataDir -ErrorAction Stop; $moved = $true } catch { }
        }
        if (-not $moved) { Merge-Folder $g.AppData $AppDataDir }    # files in use (a running old window) stay for the next run
        if (-not (Test-Path $g.AppData)) { Say "Moved %LOCALAPPDATA%\$(Split-Path -Leaf $g.AppData) to %LOCALAPPDATA%\dwookit." }
    }
}

function Test-OurLauncher([string]$Path) {
    if (-not (Test-Path $Path)) { return $false }
    $text = [IO.File]::ReadAllText($Path)
    # 'dwo-Lens bootstrap': the 1.x file users copied into the project themselves (it cloned the system into __dwo-lens)
    return ($text -match '(dwo-Lens|dwo-Forge|dwookit) project launcher' -or $text -match '(dwo-Forge|dwookit) legacy launcher' -or $text -match 'dwo-Lens bootstrap')
}

function Update-LegacyHooks {
    # DwoBuilder git hooks written under the dwo-Forge name: same hook, new mark, state folder and kept-original name.
    if (-not (Get-Command git -ErrorAction SilentlyContinue)) { return }
    $ErrorActionPreference = 'Continue'
    $d = & git -C $Project rev-parse --git-path hooks 2>$null
    if ($LASTEXITCODE -ne 0 -or -not $d) { return }
    if (-not [IO.Path]::IsPathRooted($d)) { $d = Join-Path $Project $d }
    if (-not (Test-Path $d)) { return }
    $n = 0
    foreach ($f in @(Get-ChildItem -File $d -ErrorAction SilentlyContinue)) {
        if ($f.Name -like '*.dwo-forge-orig') {
            $to = $f.FullName -replace '\.dwo-forge-orig$', '.dwookit-orig'
            if (-not (Test-Path $to)) { Move-Item $f.FullName $to -ErrorAction SilentlyContinue }
            continue
        }
        $text = [IO.File]::ReadAllText($f.FullName)
        if ($text -notmatch 'dwo-forge-ci-hook') { continue }
        $text = $text.Replace('dwo-forge-ci-hook', 'dwookit-ci-hook').Replace('.dwo-forge-orig', '.dwookit-orig').Replace('__dwo-forge', '__dwookit').Replace('dwo-Forge', 'dwookit')
        [IO.File]::WriteAllText($f.FullName, $text, $Utf8)
        $n++
    }
    if ($n) { Say "DwoBuilder git hooks moved to the dwookit name ($n)." }
}

function Update-LegacyLedger {
    # created-files.txt names the Copilot pointer file by its dwo-Forge name; lens_agent.py now writes dwookit's.
    if (-not (Test-Path $LedgerPath)) { return }
    $text = [IO.File]::ReadAllText($LedgerPath)
    $new = $text.Replace('dwo-forge.instructions.md', 'dwookit.instructions.md')
    if ($new -ne $text) { [IO.File]::WriteAllText($LedgerPath, $new, $Utf8) }
}

function Invoke-Migration {
    # Renames what an earlier version (dwo-Forge 2.x, dwo-Lens 1.x) put into the project. Runs before every
    # command, so a project connected with an earlier version is migrated the first time any dwookit command (or
    # the GUI) touches it. Run history, settings and the connection are kept.
    Move-LegacyAppData
    Move-OldCanvasInstall
    $any = $false
    foreach ($g in $LegacyGens) {
        $dirName = Split-Path -Leaf $g.Dir
        $batName = Split-Path -Leaf $g.Launcher
        if (-not ((Test-Path $g.Dir) -or (Test-OurLauncher $g.Launcher))) { continue }
        $any = $true
        if (Test-Path $g.Dir) {
            $moved = $false
            if (-not (Test-Path $ForgeDir)) {
                try { Move-Item $g.Dir $ForgeDir -ErrorAction Stop; $moved = $true } catch { }
            }
            if (-not $moved) { Merge-Folder $g.Dir $ForgeDir }
            if (Test-Path $g.Dir) {
                $left = @(Get-ChildItem -Force -Recurse -File $g.Dir -ErrorAction SilentlyContinue | Where-Object { $_.Name -ne 'launcher.next' }).Count
                if ($left) { Say "Moved $dirName to __dwookit except $left file(s) in use (an Unreal editor or an old $($g.Name) window). They move on the next command." }
            } else { Say "Migrated $dirName to __dwookit (run history, settings and connection kept)." }
        }
        if (Test-OurLauncher $g.Launcher) {
            if ($g.FromBat) {
                # The old launcher is running (cmd reads it line by line), so it cannot be deleted now. It moves
                # <old folder>\launcher.next over itself when it finishes: hand it a forwarder to __dwookit.bat
                # that deletes itself on its next use.
                New-Item -ItemType Directory -Force $g.Dir | Out-Null
                Copy-Item (Join-Path $SystemDir 'tools\legacy-project-launcher.bat') (Join-Path $g.Dir 'launcher.next') -Force
            } else {
                Remove-Item -Force $g.Launcher -ErrorAction SilentlyContinue
            }
            if ((Test-Path $StatePath) -and -not (Test-Path $LauncherPath)) { Copy-Item (Join-Path $SystemDir 'tools\project-launcher.bat') $LauncherPath -Force }
            Say "Project launcher renamed: $batName -> __dwookit.bat."
        }
    }
    $attached = Test-Path $StatePath
    if ($attached -and ($any -or (Test-BlockPresent -Legacy))) {
        [IO.File]::WriteAllText((Join-Path $ForgeDir 'home.txt'), $SystemDir, $Utf8)
        if (Test-BlockPresent -Legacy) { $null = Set-ExcludeBlock; Say 'Replaced the git exclude block of the earlier name with the dwookit block.' }
    }
    if ($attached -and $any) {
        Update-LegacyLedger
        Update-LegacyHooks
        Update-AgentContext                                 # CLAUDE.local.md and the Copilot file under the new name
    }
    if (Test-Path $SmLegacyDest) { Say 'Plugins\__StateMonitor (dwo-Lens 1.x) is still installed. Run __dwookit.bat update to migrate it to DwoStateMonitor.' }
}

function Sync-ConnectionFiles {
    # The small files a connection puts into the project follow the dwookit that runs: the launcher and
    # home.txt are rewritten as soon as any command touches a project connected by an older version. Tool
    # plugins are not swapped here (the editor may have their DLLs loaded); they show as updates instead.
    if (-not (Test-Path $StatePath)) { return }
    if (Test-LauncherOutdated) {
        Install-Launcher
        Say 'Project launcher (__dwookit.bat) updated to this dwookit.'
    }
    $homeFile = Join-Path $ForgeDir 'home.txt'
    if (-not (Test-Path $homeFile) -or ([IO.File]::ReadAllText($homeFile).Trim() -ne $SystemDir)) { [IO.File]::WriteAllText($homeFile, $SystemDir, $Utf8) }
}

function Invoke-Attach([string]$Mode) {
    $uproject = Get-UProject
    $engine = Resolve-Engine $uproject.Json.EngineAssociation
    $previous = Read-State
    $baseline = $null
    if ($previous -and $previous.gitStatusBeforeAttach -ne $null) { $baseline = $previous.gitStatusBeforeAttach }
    $pluginsExisted = if ($previous -and $previous.PSObject.Properties['pluginsFolderExisted']) { [bool]$previous.pluginsFolderExisted } else { Test-Path (Join-Path $Project 'Plugins') }

    # Hide everything before it exists (git only).
    if ($baseline -eq $null -and (Get-Vcs).Kind -ne 'none') { $baseline = Get-ProjectStatus }
    $vcs = Set-ExcludeBlock
    switch ($vcs.Kind) {
        'own'    { Say "git repository: dwookit files are hidden through .git\info\exclude (local only, never committed)." }
        'parent' { Say "The project is inside the git repository $($vcs.Top). dwookit files are hidden there under /$($vcs.Prefix)." }
        'none'   { Say 'No version control: nothing to hide, so no exclude entry is written.' }
    }

    New-Item -ItemType Directory -Force $ForgeDir | Out-Null
    # Older versions kept a git clone of the system inside the project. The system now runs from the install folder.
    $legacy = Join-Path $ForgeDir 'system'
    if (Test-Path $legacy) {
        Get-ChildItem $legacy -Recurse -Force -File | ForEach-Object { if ($_.IsReadOnly) { $_.IsReadOnly = $false } }
        Remove-Item -Recurse -Force $legacy
        Say 'Removed the old system copy (__dwookit\system); the system now runs from the dwookit folder.'
    }
    [IO.File]::WriteAllText((Join-Path $ForgeDir 'home.txt'), $SystemDir, $Utf8)
    Install-Launcher

    # Connecting prepares the project only; tools are installed separately ('tool install <id>').
    # attach (dwo-Lens compatible) = connect + DwoLens; update = connect again + update every installed tool.
    $records = Get-ToolRecords
    $state = [ordered]@{
        schema                = 'forge.state/0.4'
        project               = $uproject.Name
        projectType           = $(if ($uproject.IsCode) { 'code' } else { 'blueprint-only' })
        engineVersion         = $engine.Version
        engineRoot            = $engine.Root
        systemCommit          = Get-SystemCommit
        systemHome            = $SystemDir
        vcs                   = $vcs.Kind
        vcsRoot               = $vcs.Top
        excludeFile           = $vcs.Exclude
        pluginsFolderExisted  = $pluginsExisted
        attachedAt            = $(if ($previous) { $previous.attachedAt } else { (Get-Date).ToString('o') })
        updatedAt             = (Get-Date).ToString('o')
        gitStatusBeforeAttach = $baseline
        tools                 = [pscustomobject]$records
    }
    Write-Json $StatePath $state
    Update-AgentContext -Selection
    Say "$(if ($Mode -eq 'update') { 'Connection refreshed' } else { 'Connected' }): $($uproject.Name) / UE $($engine.Version) / dwookit $($state.systemCommit)"
    if ($Mode -eq 'attach') { Install-Lens $engine }
    elseif ($Mode -eq 'update') { Update-AllTools }
    else { Say "Install tools from the dwookit window or: __dwookit.bat tool install <$((Get-ToolIds) -join '|')>" }
    Say "Open the control panel: dwookit.bat (or __dwookit.bat in the project). Disconnect and remove everything: __dwookit.bat uninstall"
    Invoke-Doctor | Out-Null
}

# ---------------------------------------------------------------- tools (dwookit is their launcher)
# Each tool is installed, updated and removed on its own. state.json 'tools' records, per tool, the dwookit
# version, the source hash and the engine it was installed from; a different hash or engine means "update".
# DwoBuilder keeps its record in __dwookit\ci.json (written by ci.ps1).
Register-Tool 'lens' @{
    Name = 'DwoLens'; Order = 10; Aliases = @('dwolens')
    Hash = { Get-TextHash "lens=$(Get-PluginSourceHash 'DwoLensInspector');live=$(Get-PluginSourceHash 'DwoStateMonitor')" }
    HasSource = { Test-Path (Join-Path $SystemDir 'plugin\DwoLensInspector\DwoLensInspector.uplugin') }
    Detect = {
        $state = 'none'
        if (Test-Path (Join-Path $PluginDest 'DwoLensInspector.uplugin')) { $state = $(if (Test-Managed $PluginDest) { 'installed' } else { 'own' }) }
        $sm = Get-InstalledStateMonitor
        $detail = if (Find-OwnStateMonitor) { "live state: the project's own plugin" } elseif ($sm -and -not $sm.Legacy) { "live state: $(if (Test-RuntimeMode $sm.Uplugin) { 'runtime' } else { 'editor and PIE' })" } else { '' }
        if ($state -ne 'none') { $detail = (@($detail, "editor menu: $(if (Test-LensMenu) { 'on' } else { 'off' })") | Where-Object { $_ }) -join '; ' }
        @{ State = $state; Detail = $detail }
    }
    UpdateReason = {
        # installed before its editor menu (binary-only copy), or before it carried its live state (or the dwo-Lens 1.x copy)
        if (-not (Test-Path (Join-Path $PluginDest 'Source'))) { return 'editor-menu-missing' }
        if (-not (Find-OwnStateMonitor)) { $sm = Get-InstalledStateMonitor; if (-not $sm -or $sm.Legacy) { return 'live-state-missing' } }
        ''
    }
    Invoke = { param($Action) Invoke-LensAction $Action }
}
# DwoLens's live state: the DwoStateMonitor plugin, recorded on its own (mode, engine) but installed with DwoLens
Register-Tool 'statemonitor' @{
    Name = 'DwoStateMonitor'; Hidden = $true; PartOf = 'lens'; Aliases = @('dwostatemonitor')
    Hash = { Get-PluginSourceHash 'DwoStateMonitor' }
    HasSource = { Test-Path (Join-Path $SystemDir 'plugin\DwoStateMonitor\DwoStateMonitor.uplugin') }
    Detect = {
        $sm = Get-InstalledStateMonitor
        if ($sm -and $sm.Legacy) { return @{ State = 'legacy' } }
        if ($sm) { return @{ State = 'installed'; Detail = $(if (Test-RuntimeMode $sm.Uplugin) { 'runtime' } else { 'editor' }) } }
        if (Find-OwnStateMonitor) { return @{ State = 'own' } }
        @{ State = 'none' }
    }
    Invoke = {
        param($Action)
        switch ($Action) {
            'install' { Invoke-SmInstall }
            'update'  { $null = Set-ExcludeBlock; Update-StateMonitor (Resolve-Engine (Get-UProject).Json.EngineAssociation) }
            'remove'  { Invoke-SmRemove }
        }
    }
}
Register-Tool 'canvas' @{
    Name = 'DwoCanvas'; Order = 20
    Hash = { Get-TextHash "canvas=$(Get-PluginSourceHash 'DwoCanvas');runtime=$(Get-PluginSourceHash 'DwoCanvasRuntime')" }
    HasSource = { (Test-Path (Join-Path $SystemDir 'plugin\DwoCanvas\DwoCanvas.uplugin')) -and (Test-Path (Join-Path $SystemDir 'plugin\DwoCanvasRuntime\DwoCanvasRuntime.uplugin')) }
    Detect = {
        $state = switch (Get-CanvasState) { 'managed' { 'installed' } 'own' { 'own' } default { 'none' } }
        $detail = ''
        if ($state -eq 'installed' -and (Test-CanvasSplit)) {
            $rt = Get-Content -Raw -Encoding UTF8 (Join-Path $CanvasRtDest 'DwoCanvasRuntime.uplugin') | ConvertFrom-Json
            $detail = "runtime in packaged games: $(if ($rt.PSObject.Properties['EnabledByDefault'] -and [bool]$rt.EnabledByDefault) { 'yes' } else { 'no (nothing uses it)' })"
        }
        @{ State = $state; Detail = $detail }
    }
    # DwoCanvas 0.2 and earlier: one plugin with the runtime inside, so packaged games always mounted it. Update splits it.
    UpdateReason = { if (-not (Test-CanvasSplit)) { 'runtime-split' } else { '' } }
    Invoke = { param($Action) if ($Action -eq 'remove') { Invoke-CanvasRemove } else { Invoke-CanvasInstall } }
}
Register-Tool 'convert' @{
    Name = 'DwoConvert'; Order = 30
    Hash = { Get-PluginSourceHash 'DwoConvert' }
    HasSource = { Test-Path (Join-Path $SystemDir 'plugin\DwoConvert\DwoConvert.uplugin') }
    Detect = {
        if (-not (Test-Path (Join-Path $ConvertDest 'DwoConvert.uplugin'))) { return @{ State = 'none' } }
        @{ State = $(if (Test-Managed $ConvertDest) { 'installed' } else { 'own' }); Detail = $(if (Test-ConvertMenu) { 'editor menu: on' } else { 'editor menu: off' }) }
    }
    # installed before its editor menu (binary-only copy): update installs the source plugin
    UpdateReason = { if (-not (Test-Path (Join-Path $ConvertDest 'Source'))) { 'editor-menu-missing' } else { '' } }
    Invoke = {
        param($Action)
        if ($Action -eq 'remove') { Remove-Convert; return }
        $null = Set-ExcludeBlock
        Install-Convert (Resolve-Engine (Get-UProject).Json.EngineAssociation)
    }
}
# DwoBuilder keeps its record in __dwookit\ci.json (written by ci.ps1)
Register-Tool 'builder' @{
    Name = 'DwoBuilder'; Scope = 'project+pc'; Order = 90; Aliases = @('ci')
    Hash = { Get-CiSourceHash }
    HasSource = { Test-Path (Join-Path $SystemDir 'tools\ci.ps1') }
    Detect = {
        $ciFile = Join-Path $ForgeDir 'ci.json'
        if (-not (Test-Path $ciFile)) { return @{ State = 'none' } }
        $ci = Get-Content -Raw -Encoding UTF8 $ciFile | ConvertFrom-Json
        @{ State = 'installed'; Detail = "$($ci.job)"; Rec = $ci }
    }
    Invoke = { param($Action) Invoke-CiTool $Action }
}

function Get-SystemVersion {
    $f = Join-Path $SystemDir 'VERSION'
    if (Test-Path $f) { return (Get-Content -Raw $f).Trim() }
    return 'dev'
}

function Get-TextHash([string]$Text) {
    $bytes = [Security.Cryptography.SHA256]::Create().ComputeHash([Text.Encoding]::UTF8.GetBytes($Text))
    return (($bytes | ForEach-Object { $_.ToString('x2') }) -join '').Substring(0, 12)
}

function Get-CiSourceHash {
    # Same formula as Get-CiSourceHash in ci.ps1: the CI job and git hooks are generated from these two files.
    $sb = New-Object System.Text.StringBuilder
    foreach ($f in @('tools\dwookit_ci.py', 'tools\ci.ps1')) { [void]$sb.Append("$f=$((Get-FileHash -Algorithm SHA256 (Join-Path $SystemDir $f)).Hash);") }
    return Get-TextHash $sb.ToString()
}

function Get-ToolRecords {
    $s = Read-State
    $r = [ordered]@{}
    if ($s -and $s.PSObject.Properties['tools'] -and $s.tools) { foreach ($p in $s.tools.PSObject.Properties) { $r[$p.Name] = $p.Value } }
    # Projects connected before 3.0 recorded only the DwoLens inspector hash.
    if (-not $r.Contains('lens') -and $s -and $s.PSObject.Properties['pluginHash'] -and (Test-Path $PluginDest)) {
        $r['lens'] = [pscustomobject]@{ version = "$($s.systemCommit)"; hash = "$($s.pluginHash)"; engine = "$($s.engineVersion)" }
    }
    return $r
}

function Save-ToolRecord([string]$Id, $Record) {
    # $Record $null forgets the tool. Not connected: nothing to record.
    $s = Read-State
    if (-not $s) { return }
    $tools = [ordered]@{}
    $current = Get-ToolRecords
    foreach ($k in $current.Keys) { if ($k -ne $Id) { $tools[$k] = $current[$k] } }
    if ($Record) { $tools[$Id] = $Record }
    $s | Add-Member -NotePropertyName tools -NotePropertyValue ([pscustomobject]$tools) -Force
    if ($s.PSObject.Properties['pluginHash']) { $s.PSObject.Properties.Remove('pluginHash') }
    Write-Json $StatePath $s
}

function Set-ToolInstalled([string]$Id, [hashtable]$Extra = @{}) {
    $rec = [ordered]@{ version = Get-SystemVersion; hash = Get-ToolSourceHash $Id; installedAt = (Get-Date).ToString('o') }
    foreach ($k in $Extra.Keys) { $rec[$k] = $Extra[$k] }
    Save-ToolRecord $Id ([pscustomobject]$rec)
}

function Get-CiHome {
    # Same rule as ci.ps1: DWOOKIT_CI_HOME, else %LOCALAPPDATA%\dwookit\ci.
    if ($env:DWOOKIT_CI_HOME) { return $env:DWOOKIT_CI_HOME.TrimEnd('\') }
    return Join-Path $AppDataDir 'ci'
}

function Get-PcStatus {
    # Machine-wide parts the tools use: the local Jenkins (DwoBuilder), its offline bundle, the installed engines.
    $ciHome = Get-CiHome
    $st = $null
    $f = Join-Path $ciHome 'ci.json'
    if (Test-Path $f) { $st = Get-Content -Raw -Encoding UTF8 $f | ConvertFrom-Json }
    $bundle = Get-ChildItem (Join-Path $SystemDir 'bundles') -Filter 'dwookit-ci-bundle-*.zip' -File -ErrorAction SilentlyContinue |
              Sort-Object LastWriteTime -Descending | Select-Object -First 1
    $bundleVersion = if ($bundle -and $bundle.BaseName -match 'bundle-(.+)$') { $Matches[1] } else { '' }
    return [ordered]@{
        jenkins = [ordered]@{ installed = [bool](Test-Path (Join-Path $ciHome 'runtime\jenkins.war'))
                              version = $(if ($st) { "$($st.jenkinsVersion)" } else { '' })
                              port = $(if ($st -and $st.port) { [int]$st.port } else { 0 })
                              home = $ciHome }
        bundle  = [ordered]@{ file = $(if ($bundle) { $bundle.Name } else { '' }); version = $bundleVersion }
        engines = @(Get-InstalledEngines)
    }
}

function Get-ToolsDocument {
    $state = Read-State
    $files = @(Get-ChildItem -Path $Project -Filter *.uproject -File -ErrorAction SilentlyContinue)
    $association = ''
    if ($files.Count -eq 1) { $association = "$((Get-Content -Raw -Encoding UTF8 $files[0].FullName | ConvertFrom-Json).EngineAssociation)" }
    $engine = if ($association) { Find-Engine $association } else { $null }
    $engineVersion = if ($engine) { $engine.Version } else { '' }
    return [ordered]@{
        schema  = 'forge.tools/1'
        forge   = [ordered]@{ version = Get-SystemVersion; commit = Get-SystemCommit; home = $SystemDir }
        project = [ordered]@{
            name = $(if ($files.Count -eq 1) { $files[0].BaseName } else { '' }); path = $Project; connected = [bool]$state
            legacy = [bool]@($LegacyGens | Where-Object { Test-Path (Join-Path $_.Dir 'state.json') }).Count
            type = $(if (Test-Path (Join-Path $Project 'Source')) { 'code' } else { 'blueprint-only' })
            engineAssociation = $association; engine = $engineVersion
            connectedEngine = $(if ($state) { "$($state.engineVersion)" } else { '' })
            vcs = $(if ($state) { "$($state.vcs)" } else { '' })
            connectedAt = $(if ($state) { "$($state.attachedAt)" } else { '' })
            connectedWith = $(if ($state) { "$($state.systemCommit)" } else { '' })
            launcherOutdated = [bool]($state -and (Test-LauncherOutdated))
        }
        tools   = @(Get-ToolIds | ForEach-Object { Get-ToolStatus $_ $engineVersion })
        pc      = Get-PcStatus
    }
}

function Install-Lens($Engine) {
    $build = Get-PluginBuild $Engine
    Install-Plugin $build
    Set-ToolInstalled 'lens' @{ engine = $Engine.Version }
    if (Test-LensMenu) { Say "DwoLens installed: Plugins\__DwoLensInspector (UE $($Engine.Version), editor-only). Blueprint editors show a 'dwookit' toolbar menu (--no-editor-menu turns it off)." }
    else { Say "DwoLens installed: Plugins\__DwoLensInspector (UE $($Engine.Version), editor-only, no editor menu: loaded only for dwookit's runs$(if (Test-LiveEnabled) { ' and Live Lens' }))." }
}

# DwoConvert (Blueprint -> C++ migration): its own editor plugin. Installed as a source plugin with prebuilt editor
# binaries, like DwoStateMonitor: enabled, the editor loads it without compiling and shows its "dwookit" menu in the
# Blueprint editors, and a C++ project's own build finds its source (a binary-only project plugin that is enabled
# stops UnrealBuildTool: "Could not find definition for module"). Editor module only: packages never contain it.
# --no-editor-menu leaves it disabled: it then loads only for dwookit's runs (-EnablePlugins=DwoConvert).
# Removing it leaves the generated C++ and rebased Blueprints: they are the project's code now.
function Install-Convert($Engine) {
    $build = Get-PluginBuild $Engine 'DwoConvert'
    $menu = $Rest -notcontains '--no-editor-menu'
    if (Test-Path $ConvertDest) {
        if (-not (Test-Managed $ConvertDest)) { Fail "$ConvertDest exists but is not managed by dwookit. Leaving it untouched." }
        # an update keeps the choice made at install
        if ($Rest -notcontains '--editor-menu' -and $Rest -notcontains '--no-editor-menu' -and (Test-Path (Join-Path $ConvertDest 'Source'))) { $menu = Test-ConvertMenu }
        Remove-Folder $ConvertDest 'Plugins\__DwoConvert'
    }
    New-Item -ItemType Directory -Force $ConvertDest | Out-Null
    Get-ChildItem $build.Dir | Where-Object { $_.Name -ne 'Intermediate' } | ForEach-Object { Copy-Item -Recurse $_.FullName $ConvertDest }
    Set-PluginRulesTime $ConvertDest
    $upluginPath = Join-Path $ConvertDest 'DwoConvert.uplugin'
    $uplugin = Get-Content -Raw -Encoding UTF8 $upluginPath | ConvertFrom-Json
    $uplugin | Add-Member -NotePropertyName EnabledByDefault -NotePropertyValue $menu -Force
    $uplugin | Add-Member -NotePropertyName Installed -NotePropertyValue $false -Force
    [IO.File]::WriteAllText($upluginPath, ($uplugin | ConvertTo-Json -Depth 10), $Utf8)
    [IO.File]::WriteAllText((Join-Path $ConvertDest $Marker), "Managed by dwookit (DwoConvert). Removed by '__dwookit.bat tool remove convert' or uninstall.`n", $Utf8)
    Set-ToolInstalled 'convert' @{ engine = $Engine.Version }
    if ($menu) { Say "DwoConvert installed: Plugins\__DwoConvert (UE $($Engine.Version), editor-only). Blueprint editors show a 'dwookit' toolbar menu (--no-editor-menu turns it off)." }
    else { Say "DwoConvert installed: Plugins\__DwoConvert (UE $($Engine.Version), editor-only, no editor menu: loaded only for dwookit's runs)." }
}

function Test-ConvertMenu {
    $path = Join-Path $ConvertDest 'DwoConvert.uplugin'
    if (-not (Test-Path $path)) { return $false }
    return [bool](Get-Content -Raw -Encoding UTF8 $path | ConvertFrom-Json).EnabledByDefault
}

function Remove-Convert {
    if (-not (Test-Path $ConvertDest)) { Say 'DwoConvert is not installed.'; Save-ToolRecord 'convert' $null; return }
    if (-not (Test-Managed $ConvertDest)) { Fail "$ConvertDest exists but is not managed by dwookit. Leaving it untouched." }
    Remove-Folder $ConvertDest 'Plugins\__DwoConvert'
    Save-ToolRecord 'convert' $null
    Say 'DwoConvert removed (Plugins\__DwoConvert). Generated C++ and rebased Blueprints stay: they are the project''s code.'
}

function Assert-ConvertInstalled {
    if (-not (Test-Path (Join-Path $ConvertDest 'DwoConvert.uplugin'))) { Fail 'DwoConvert is not installed in this project. Install it: __dwookit.bat tool install convert' }
}

# DwoLens's live state: the DwoStateMonitor runtime plugin, a plugin of its own because it may ship in a packaged
# game (--runtime) and DwoLens's editor plugin must not. Installed, updated and removed with DwoLens.
function Install-LensLiveState($Engine) {
    if (Find-OwnStateMonitor) { Say "DwoLens live state: the project has its own state monitor plugin; DwoLens uses it as it is."; return }
    if (Move-LegacyStateMonitor $Engine) { return }
    $sm = Get-InstalledStateMonitor
    $runtime = ($Rest -contains '--runtime') -or ($sm -and (Test-RuntimeMode $sm.Uplugin) -and ($Rest -notcontains '--editor-only'))
    Install-StateMonitor $Engine $runtime
    if (-not $runtime) {
        Say 'DwoLens live state: Plugins\__DwoStateMonitor for editor and PIE (packaged games are not affected; --runtime includes it in them).'
        return
    }
    Say 'DwoLens live state: Plugins\__DwoStateMonitor for runtime.'
    Write-RuntimeStateMonitorNote (Get-UProject)
}

function Update-StateMonitor($Engine) {
    if (Move-LegacyStateMonitor $Engine) { return }
    $sm = Get-InstalledStateMonitor
    if (-not $sm) { Fail 'DwoLens live state is not installed. Install or update DwoLens: __dwookit.bat tool update lens' }
    $runtime = Test-RuntimeMode $sm.Uplugin
    Install-StateMonitor $Engine $runtime
    Say "DwoStateMonitor updated ($(if ($runtime) { 'runtime' } else { 'editor and PIE' }), UE $($Engine.Version))."
}

function Invoke-CiTool([string]$Action) {
    $ci = Join-Path $SystemDir 'tools\ci.ps1'
    if ($Action -eq 'install' -and -not (Get-PcStatus).jenkins.installed) {
        Say 'DwoBuilder needs the PC-wide Jenkins first: installing it on this PC (127.0.0.1 only), from the offline bundle in bundles\ or, without one, from a bundle it downloads now...'
        $pass = @()
        $a = @($Rest)
        for ($i = 0; $i -lt $a.Count; $i++) {
            if ($a[$i] -in @('--offline', '--no-start')) { $pass += $a[$i] }
            elseif ($a[$i] -in @('--bundle', '--port') -and $i + 1 -lt $a.Count) { $pass += @($a[$i], $a[$i + 1]); $i++ }
        }
        & $ci -Command ci-install -Project $Project -Rest $pass
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
    $rest = if ($Action -eq 'remove') { @('--remove') } else { @() }
    & $ci -Command ci-job -Project $Project -Rest $rest
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

function Invoke-LensAction([string]$Action) {
    if ($Action -eq 'remove') {
        if (-not (Test-Path $PluginDest)) { Say 'DwoLens is not installed.'; Save-ToolRecord 'lens' $null; return }
        # its live state goes with it (refused while project code still uses that plugin)
        if (-not (Remove-StateMonitor ($Rest -contains '--force'))) { exit 1 }
        Remove-Plugin
        Save-ToolRecord 'lens' $null
        Say 'DwoLens removed (Plugins\__DwoLensInspector). Run history in __dwookit\data stays; uninstall removes it.'
        return
    }
    $engine = Resolve-Engine (Get-UProject).Json.EngineAssociation
    $null = Set-ExcludeBlock
    Install-Lens $engine
    Install-LensLiveState $engine
}

function Update-AllTools {
    $engine = Find-Engine (Get-UProject).Json.EngineAssociation
    $done = 0
    foreach ($id in Get-ToolIds) {
        $s = Get-ToolStatus $id $(if ($engine) { $engine.Version } else { '' })
        if ($s.state -in @('update', 'legacy')) { Say "updating $($s.name) ..."; Invoke-ToolAction 'update' $id; $done++ }
        elseif ($s.state -eq 'installed') { Say "$($s.name): up to date" }
    }
    if ((Read-State) -and (Test-LauncherOutdated)) { Install-Launcher; Say 'Project launcher (__dwookit.bat) refreshed.'; $done++ }
    if (-not $done) { Say 'Every installed tool is up to date.' }
}

function Invoke-Tool {
    $a = @($Rest)
    $action = if ($a.Count) { $a[0] } else { '' }
    $name = if ($a.Count -gt 1) { "$($a[1])" } else { '' }
    # Tool names and aliases work too (Resolve-ToolId): DwoLens, DwoCanvas, 'ci' for DwoBuilder. DwoStateMonitor became
    # DwoLens's live state (installed, updated and removed with DwoLens)
    $usage = Get-ToolUsage
    if ($action -notin @('install', 'update', 'remove')) { Fail $usage }
    if (-not (Read-State)) { Fail 'This project is not connected. Connect it first: __dwookit.bat connect' }
    if ($action -eq 'update' -and $name -eq '--all') { Update-AllTools; return }
    $id = Resolve-ToolId $name
    if (-not $id) { Fail "Unknown tool '$name'. $usage" }
    Invoke-ToolAction $action $id
}

function Invoke-ToolList {
    if ($Rest -contains '--catalog') { Invoke-Tools; return }
    $doc = Get-ToolsDocument
    if ($Rest -contains '--json') {
        [Console]::OutputEncoding = [Text.Encoding]::UTF8
        Write-Output (ConvertTo-Json -InputObject $doc -Depth 6 -Compress)
        return
    }
    Say "$($doc.project.name): $(if ($doc.project.connected) { "connected (dwookit $($doc.project.connectedWith))" } else { 'not connected' }) - dwookit $($doc.forge.version)"
    foreach ($t in $doc.tools) {
        $text = switch ($t.state) {
            'none'      { 'not installed' }
            'installed' { "up to date ($($t.installedVersion))" }
            'update'    {
                $from = if ($t.installedVersion) { $t.installedVersion } else { 'unknown' }
                # Same version number, other plugin files (a dwookit between two releases): say so, not "3.0.0 -> 3.0.0".
                $why = switch ($t.reason) {
                    'engine-changed'      { ', engine changed' }
                    'live-state-missing'  { ', live state plugin missing' }
                    'editor-menu-missing' { ', adds the editor menu' }
                    'runtime-split'       { ', splits the runtime plugin' }
                    'new-version'         { if ("$from".Split('+')[0] -eq "$($t.availableVersion)".Split('+')[0]) { ', plugin files changed' } else { '' } }
                    default               { '' }
                }
                "update available ($from -> $($t.availableVersion)$why)"
            }
            'own'       { 'part of the project itself (not managed)' }
            'legacy'    { 'dwo-Lens 1.x install (update migrates it)' }
        }
        $label = if ($t.partOf) { "  > $($t.feature)" } else { $t.name }      # a feature of the tool above it
        Say ("  {0,-16} {1}{2}" -f $label, $text, $(if ($t.detail) { " - $($t.detail)" } else { '' }))
    }
    if ($doc.project.launcherOutdated) { Say ("  {0,-16} {1}" -f 'Project launcher', 'older version (update refreshes __dwookit.bat)') }
    $j = $doc.pc.jenkins
    Say "  PC: Jenkins $(if ($j.installed) { "$($j.version) (port $($j.port))" } else { 'not installed' }); bundle $(if ($doc.pc.bundle.file) { $doc.pc.bundle.version } else { 'none' }); engines $(@($doc.pc.engines | ForEach-Object { $_.version }) -join ', ')"
}

function Get-ToolSummary {
    # One line per provided tool, shared by status and doctor.
    $sm = Get-InstalledStateMonitor
    $smText = if ($sm -and $sm.Legacy) { 'installed by dwo-Lens 1.x as Plugins\__StateMonitor (run update to migrate)' }
              elseif ($sm) { "installed (Plugins\__DwoStateMonitor, $(if (Test-RuntimeMode $sm.Uplugin) { 'runtime' } else { 'editor and PIE' }))" }
              elseif (Find-OwnStateMonitor) { 'part of the project itself' }
              else { 'not installed (installed with DwoLens: tool install lens)' }
    $canvasText = switch (Get-CanvasState) {
        'managed' { if (Test-CanvasSplit) { 'installed (Plugins\__DwoCanvas, runtime Plugins\__DwoCanvasRuntime)' } else { 'installed as one plugin (Plugins\__DwoCanvas): tool update canvas splits off its runtime' } }
        'own'     { 'part of the project itself' }
        default   { 'not installed (optional: tool install canvas)' }
    }
    return [pscustomobject]@{ StateMonitor = $smText; Canvas = $canvasText }
}

function Invoke-Status {
    $state = Read-State
    if (-not $state) {
        Say 'Not connected.'
        Say "DwoCanvas      : $((Get-ToolSummary).Canvas)"
        return
    }
    $tools = Get-ToolSummary
    Say "Project        : $($state.project) ($($state.projectType))"
    Say "Engine         : UE $($state.engineVersion)"
    Say "dwookit      : $(Get-SystemCommit) at $SystemDir"
    if (Test-LauncherOutdated) { Say "Project launcher: from an older dwookit ($($state.systemCommit)). Run update to refresh it." }
    Say "Version control: $((Get-Vcs).Kind)"
    $uproject = Get-UProject
    $engine = Resolve-Engine $uproject.Json.EngineAssociation
    if ($engine.Version -ne $state.engineVersion) { Say "Engine changed to $($engine.Version). Run __dwookit.bat update." }
    Say "Attached at    : $($state.attachedAt)"
    Say "DwoLens        : $(if (Test-Path $PluginDest) { 'installed (Plugins\__DwoLensInspector)' } else { 'not installed (optional: tool install lens)' })"
    Say "  live state   : $($tools.StateMonitor)"
    Say "DwoCanvas      : $($tools.Canvas)"
    Say "DwoConvert     : $(if (Test-Path $ConvertDest) { 'installed (Plugins\__DwoConvert)' } else { 'not installed (optional: tool install convert)' })"
    Say "DwoAssist      : $(if (Test-Path $AssistDest) { 'installed (Plugins\__DwoAssist)' } else { 'not installed (optional: tool install assist --from <your Blueprint Assist>)' })"
    Say "DwoBuilder     : $(if (Test-Path (Join-Path $ForgeDir 'ci.json')) { 'installed' } else { 'not installed (optional: tool install builder)' })"
    Say 'Versions and updates: __dwookit.bat tools'
    $null = Write-StaleDepsWarning
}

function Invoke-Doctor {
    function Check([string]$Name, [bool]$Pass, [string]$Hint) {
        if ($Pass) { Write-Host "  [ok]   $Name" } else { Write-Host "  [fail] $Name - $Hint" -ForegroundColor Yellow; $script:doctorFailed = $true }
    }
    $script:doctorFailed = $false
    Say 'doctor'
    $uproject = Get-UProject
    $engine = Resolve-Engine $uproject.Json.EngineAssociation
    Check "engine UE $($engine.Version)" (Test-Path $engine.Cmd) 'UnrealEditor-Cmd.exe not found'
    $vcs = Get-Vcs
    if ($vcs.Ignored) { Write-Host "  [info] inside the git repository $($vcs.Top) (your user folder or a drive root): not the project's, exclude not written there" }
    elseif ($vcs.Kind -eq 'none') { Write-Host '  [info] no version control: exclude not needed' }
    else {
        if ($vcs.Kind -eq 'parent') { Write-Host "  [info] inside the git repository $($vcs.Top) (entries prefixed /$($vcs.Prefix))" }
        Check 'exclude block present' (Test-BlockPresent) 'run: __dwookit.bat connect'
        Check 'no exclude block of an earlier name left (dwo-Forge, dwo-Lens)' (-not (Test-BlockPresent -Legacy)) 'run update'
        $leaks = Invoke-Git @('status', '--porcelain', '--untracked-files=all', '--', '__dwookit', '__dwookit.bat', 'Plugins/__DwoLensInspector', 'Plugins/__DwoStateMonitor', 'Plugins/__DwoCanvas', 'Plugins/__DwoCanvasRuntime', 'Plugins/__DwoConvert', 'Plugins/__DwoAssist', 'Plugins/__BlueprintAssist', 'Plugins/__DwoBridge', '__dwo-forge', '__dwo-forge.bat', '__dwo-lens', '__dwo-lens.bat', 'Plugins/__StateMonitor')
        Check 'dwookit files hidden from git' (-not $leaks) "visible to git: $leaks"
    }
    if (Test-Path $PluginDest) { Check 'DwoLens inspector complete' (Test-Path (Join-Path $PluginDest 'Binaries\Win64\UnrealEditor-DwoLensInspector.dll')) 'run: tool update lens' }
    else { Write-Host '  [info] DwoLens: not installed (optional: tool install lens)' }
    Check 'project launcher' (Test-Path $LauncherPath) 'run: __dwookit.bat connect'
    $py = Get-Command python -ErrorAction SilentlyContinue
    Check 'python available' ($py -ne $null) 'install Python 3.10+'
    if ($uproject.IsCode) {
        Write-Host '  [note] code project: Plugins/__DwoLensInspector is prebuilt, editor-only and disabled by default.'
    }
    $tools = Get-ToolSummary
    Write-Host "  [info] DwoStateMonitor: $($tools.StateMonitor)"
    Check 'no "StateMonitor" module references left' (-not (Write-StaleDepsWarning)) 'rename them to DwoStateMonitor (see above)'
    Write-Host "  [info] DwoCanvas: $($tools.Canvas)"
    if ((Get-CanvasState) -ne 'none') {
        Check 'DwoCanvas validator available' (Test-Path (Join-Path $SystemDir 'canvas\python\dwocanvas')) 'canvas\python missing from the dwookit install'
        if ((Get-CanvasState) -eq 'managed') {
            Check 'DwoCanvas runtime in its own plugin (packaged only when used)' (Test-CanvasSplit) 'run: tool update canvas'
            if (Test-CanvasSplit) { Sync-CanvasRuntime -Always }
        }
    }
    return (-not $script:doctorFailed)
}

# ---------------------------------------------------------------- config / engine runs
function Get-ConfigFiles {
    $files = @(Join-Path $SystemDir 'config\default.json')
    $override = Join-Path $ForgeDir 'config.json'
    if (Test-Path $override) { $files += $override }
    return $files
}

function Get-Config {
    # Two-level merge: project config.json overrides keys inside each section of default.json.
    $cfg = Get-Content -Raw -Encoding UTF8 (Join-Path $SystemDir 'config\default.json') | ConvertFrom-Json
    $override = Join-Path $ForgeDir 'config.json'
    if (Test-Path $override) {
        $o = Get-Content -Raw -Encoding UTF8 $override | ConvertFrom-Json
        foreach ($section in $o.PSObject.Properties) {
            if ($cfg.PSObject.Properties[$section.Name] -and $section.Value -is [pscustomobject]) {
                foreach ($k in $section.Value.PSObject.Properties) {
                    $cfg.($section.Name) | Add-Member -NotePropertyName $k.Name -NotePropertyValue $k.Value -Force
                }
            } else {
                $cfg | Add-Member -NotePropertyName $section.Name -NotePropertyValue $section.Value -Force
            }
        }
    }
    return $cfg
}

function Invoke-Engine($Engine, [string]$Arguments, [string]$RunDir, [string]$Name, [int]$TimeoutMinutes, [switch]$Render) {
    # Runs UnrealEditor-Cmd with its log routed into the run folder: without a renderer (-nullrhi), or with -Render
    # a real renderer in an editor window. Not -RenderOffscreen: it brings a null platform application, and engine
    # plugins cast that to FWindowsApplication (Reflex's latency stats, which Lyra turns on at start-up, and RawInput),
    # so the editor crashes before the first test. -nocefaccelpaint: a web browser created with accelerated paint
    # before the tests start fails check(BUseSupportedRHIRenderer()) when it paints during them (that check is false
    # while GIsAutomationTesting), which ended Lyra's Project.Maps.PIE. Returns exit code, -1 on timeout.
    $log = Join-Path $RunDir "$Name.log"
    $rhi = if ($Render) { ' -nocefaccelpaint' } else { ' -nullrhi' }
    $all = "$Arguments -unattended$rhi -nosplash -nopause -NoSound -ABSLOG=`"$log`""
    $p = Start-Process -FilePath $Engine.Cmd -ArgumentList $all -NoNewWindow -PassThru `
         -RedirectStandardOutput (Join-Path $RunDir "$Name.stdout.txt") -RedirectStandardError (Join-Path $RunDir "$Name.stderr.txt")
    $null = $p.Handle
    if (-not $p.WaitForExit($TimeoutMinutes * 60000)) {
        try { $p.Kill() } catch { }
        Say "$Name timed out after $TimeoutMinutes min"
        return -1
    }
    return $p.ExitCode
}

function Find-StateMonitor($Config) {
    # The state monitor plugin in any form (installed by dwookit, dwo-Lens 1.x, or the project's own copy).
    $names = @($Config.stateMonitor.pluginName) | Where-Object { $_ } | ForEach-Object { "$_.uplugin" }
    if (-not $names) { $names = @('DwoStateMonitor.uplugin', 'StateMonitor.uplugin') }
    $plugins = Join-Path $Project 'Plugins'
    if (-not (Test-Path $plugins)) { return $null }
    return Get-ChildItem -Path $plugins -Recurse -Include $names -ErrorAction SilentlyContinue |
           Where-Object { $_.FullName -notlike '*\__DwoLensInspector\*' } | Select-Object -First 1
}

function New-RunDir([string]$Prefix) {
    $runId = "$Prefix-" + (Get-Date).ToString('yyyyMMdd-HHmmss')
    $dir = Join-Path $DataDir "runs\$runId"
    New-Item -ItemType Directory -Force $dir | Out-Null
    return [pscustomobject]@{ Id = $runId; Dir = $dir }
}

function Get-PreviousOutput([string]$Prefix, [string]$File, [string]$ExceptId) {
    $runs = Join-Path $DataDir 'runs'
    if (-not (Test-Path $runs)) { return $null }
    return Get-ChildItem $runs -Directory -Filter "$Prefix-*" | Where-Object { $_.Name -ne $ExceptId } |
           Sort-Object Name -Descending | ForEach-Object { Join-Path $_.FullName "out\$File" } |
           Where-Object { Test-Path $_ } | Select-Object -First 1
}

function Write-Run($Run, [string]$Line, $Stations, [string]$Final, $Engine) {
    $state = Read-State
    Write-Json (Join-Path $Run.Dir 'run.json') ([ordered]@{
        schema = 'lens.run/0.1'; runId = $Run.Id; line = $Line; project = $state.project
        engineVersion = $Engine.Version; systemCommit = Get-SystemCommit
        finishedAt = (Get-Date).ToString('o'); stations = $Stations; final = $Final
    })
    Complete-RunOutputs $Run.Dir
}

function Complete-RunOutputs([string]$RunDir) {
    # Every finished run: JUnit + SARIF for CI (compared with the previous run of the same check), a copy into
    # DWOOKIT_CI_OUT when a CI job runs us, then the retention limit (oldest runs beyond it are removed).
    $id = Split-Path -Leaf $RunDir
    $prefix = $id.Split('-')[0]
    $pyArgs = @((Join-Path $SystemDir 'tools\lens_export.py'), '--run', $RunDir)
    $baseline = Get-PreviousOutput $prefix 'results.sarif' $id
    if ($baseline) { $pyArgs += @('--baseline', $baseline) }
    if ($env:DWOOKIT_CI_OUT) { $pyArgs += @('--copy-to', $env:DWOOKIT_CI_OUT) }
    & python @pyArgs
    & python (Join-Path $SystemDir 'tools\dwookit_ci.py') prune --runs (Join-Path $DataDir 'runs') --config @(Get-ConfigFiles)
}

# ---------------------------------------------------------------- build lines (compile, package)
function Get-EditorTarget($UProject) {
    # <Name>Editor.Target.cs under Source; the UE convention is <Project>Editor.
    $src = Join-Path $Project 'Source'
    $t = @(Get-ChildItem $src -Filter '*Editor.Target.cs' -File -ErrorAction SilentlyContinue | Select-Object -First 1)
    if ($t.Count) { return $t[0].Name -replace '\.Target\.cs$', '' }
    return "$($UProject.Name)Editor"
}

function Stop-ProcessTree([int]$Id) {
    # taskkill /T stops at a child that exited between listing and killing ("could not be terminated") and can leave
    # the parent running (a build script looping on), and with $ErrorActionPreference = 'Stop' its stderr line ended
    # the command before it reported the timeout or stall. List the tree first, stop the root so it starts nothing
    # new, then the rest; a process that is already gone is fine.
    $ErrorActionPreference = 'Continue'
    $all = @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Select-Object ProcessId, ParentProcessId)
    $tree = New-Object System.Collections.Generic.List[int]
    $tree.Add($Id)
    for ($i = 0; $i -lt $tree.Count; $i++) {
        foreach ($c in $all) { if ($c.ParentProcessId -eq $tree[$i] -and $c.ProcessId -ne $tree[$i] -and -not $tree.Contains([int]$c.ProcessId)) { $tree.Add([int]$c.ProcessId) } }
    }
    foreach ($procId in $tree) { try { Stop-Process -Id $procId -Force -ErrorAction Stop } catch {} }
}

function Invoke-Logged([string]$Exe, [string]$Arguments, [string]$Log, [int]$TimeoutMinutes, [int]$StallSeconds = 0) {
    # Console tools (Build.bat, RunUAT.bat) with stdout+stderr in one log. Returns the exit code, -1 on timeout,
    # -2 when the build stalled for memory: with StallSeconds > 0, Unreal Build Accelerator still printing "Delaying N
    # processes from spawning due to memory pressure" while no action ("[n/m] ...") has finished for that long. UBA
    # holds every compile until enough memory is free and can sit like that for the whole timeout (ProjectT: 15+ min
    # without one compile while an IDE held 8 GB).
    $p = Start-Process -FilePath 'cmd.exe' -ArgumentList "/d /s /c `"`"$Exe`" $Arguments > `"$Log`" 2>&1`"" -NoNewWindow -PassThru
    $null = $p.Handle
    $deadline = (Get-Date).AddMinutes($TimeoutMinutes)
    $done = -1; $doneAt = Get-Date; $waits = 0; $waitAt = [datetime]::MinValue
    while (-not $p.WaitForExit(2000)) {
        if ((Get-Date) -gt $deadline) {
            Stop-ProcessTree $p.Id
            Say "timed out after $TimeoutMinutes min"
            return -1
        }
        if ($StallSeconds -le 0 -or -not (Test-Path $Log)) { continue }
        $text = try { Read-SharedText $Log } catch { '' }
        $n = ([regex]::Matches($text, '(?m)^\[\d+/\d+\]')).Count
        if ($n -ne $done) { $done = $n; $doneAt = Get-Date }
        $w = ([regex]::Matches($text, 'due to memory pressure')).Count
        if ($w -ne $waits) { $waits = $w; $waitAt = Get-Date }
        if ($waits -gt 0 -and ((Get-Date) - $waitAt).TotalSeconds -lt 30 -and ((Get-Date) - $doneAt).TotalSeconds -ge $StallSeconds) {
            Stop-ProcessTree $p.Id
            return -2
        }
    }
    return $p.ExitCode
}

function Get-BuildJobs {
    # Compiles at a time without UBA: about 1.5 GB each (what UnrealBuildTool asks per action), 1 to 4.
    $free = try { [double](Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1MB } catch { 0 }
    return [int][math]::Max(1, [math]::Min(4, [math]::Floor($free / 1.5)))
}

function Invoke-Compile {
    if (-not (Read-State)) { Fail 'Not connected. Connect the project first: __dwookit.bat connect' }
    $uproject = Get-UProject
    $engine = Resolve-Engine $uproject.Json.EngineAssociation
    $cfg = Get-Config
    $run = New-RunDir 'compile'
    $raw = Join-Path $run.Dir 'raw'
    New-Item -ItemType Directory -Force $raw | Out-Null
    $py = Join-Path $SystemDir 'tools\lens_build.py'
    if (-not $uproject.IsCode) {
        Say "[$($run.Id)] B1 compile: Blueprint-only project, nothing to compile"
        & python $py compile --run $run.Dir --skipped blueprint-only
        Write-Run $run 'compile' @([ordered]@{ id = 'B1'; name = 'compile'; verdict = 'pass'; ms = 0 }) 'pass' $engine
        Say "[$($run.Id)] verdict: pass"
        return
    }
    $target = Get-EditorTarget $uproject
    $timeout = [int](Get-ConfigValue $cfg.build 'compileTimeoutMinutes' 60)
    $buildBat = Join-Path $engine.Root 'Engine\Build\BatchFiles\Build.bat'
    Say "[$($run.Id)] B1 compile: $target Win64 Development (UnrealBuildTool)"
    $stall = [int](Get-ConfigValue $cfg.build 'memoryStallSeconds' 180)
    $ubtArgs = "$target Win64 Development -Project=`"$($uproject.Path)`" -WaitMutex -NoHotReloadFromIDE"
    $log = Join-Path $raw 'compile.log'
    $sw = [Diagnostics.Stopwatch]::StartNew()
    $code = Invoke-Logged $buildBat $ubtArgs $log $timeout $stall
    $meta = [ordered]@{ target = $target; platform = 'Win64'; configuration = 'Development' }
    if ($code -eq -2) {
        # stalled waiting for memory: the same build without UBA, as many compiles at a time as free memory allows
        Move-Item -Force $log (Join-Path $raw 'compile-uba-stalled.log')
        $jobs = Get-BuildJobs
        Say "[$($run.Id)] B1 compile: no compile started for $stall s (Unreal Build Accelerator waiting for free memory). Building again without it, $jobs at a time."
        $code = Invoke-Logged $buildBat "$ubtArgs -NoUBA -MaxParallelActions=$jobs" $log $timeout
        $meta['memoryStall'] = [ordered]@{ seconds = $stall; retry = "-NoUBA -MaxParallelActions=$jobs"; firstLog = 'compile-uba-stalled.log' }
    }
    $sw.Stop()
    $meta['exitCode'] = $code; $meta['seconds'] = [math]::Round($sw.Elapsed.TotalSeconds, 1)
    Write-Json (Join-Path $raw 'compile-meta.json') $meta
    & python $py compile --run $run.Dir
    $result = Read-LineResult (Join-Path $run.Dir 'out\compile.json')
    Complete-Line $run 'compile' @([ordered]@{ id = 'B1'; name = $target; exitCode = $code; ms = $sw.ElapsedMilliseconds; verdict = $result.verdict; log = 'raw\compile.log' }) $result $engine
}

function Clear-SpaceForPackage($Retention) {
    # A packaged build can take many GB: below minFreeDiskGB, drop the oldest kept packages first.
    $min = [double](Get-ConfigValue $Retention 'minFreeDiskGB' 20)
    $drive = [IO.DriveInfo]::new([IO.Path]::GetPathRoot($Project))
    $free = $drive.AvailableFreeSpace / 1GB
    if ($free -ge $min) { return }
    $old = @(Get-ChildItem (Join-Path $DataDir 'runs') -Directory -Filter 'package-*' -ErrorAction SilentlyContinue | Sort-Object Name)
    foreach ($d in $old) {
        Say "Low disk space ($([math]::Round($free, 1)) GB free, minimum $min GB): removing old package run $($d.Name)"
        Remove-Item -Recurse -Force $d.FullName -ErrorAction SilentlyContinue
        $free = $drive.AvailableFreeSpace / 1GB
        if ($free -ge $min) { return }
    }
    Say "Warning: only $([math]::Round($free, 1)) GB free on $($drive.Name) (retention.minFreeDiskGB = $min)."
}

function Invoke-Package {
    if (-not (Read-State)) { Fail 'Not connected. Connect the project first: __dwookit.bat connect' }
    $uproject = Get-UProject
    $engine = Resolve-Engine $uproject.Json.EngineAssociation
    $cfg = Get-Config
    $platform = [string](Get-ConfigValue $cfg.build 'platform' 'Win64')
    $config = [string](Get-ConfigValue $cfg.build 'configuration' 'Development')
    $asked = Get-NativeArg '--config'   # package --config DebugGame|Shipping|...: this build only (play --mode package)
    if ($asked) {
        $match = @(@('Development', 'DebugGame', 'Shipping', 'Test') | Where-Object { $_ -eq $asked })
        if (-not $match.Count) { Fail "package --config takes Development, DebugGame, Shipping or Test, not '$asked'." }
        $config = $match[0]
    }
    $timeout = [int](Get-ConfigValue $cfg.build 'packageTimeoutMinutes' 180)
    Clear-SpaceForPackage $cfg.retention
    if ((Get-CanvasState) -eq 'managed') {
        # Packaged games include DwoCanvasRuntime only when an asset or project code uses it (decided now, before UBT reads it).
        if (Test-CanvasSplit) { Sync-CanvasRuntime -Always }
        else { Say 'DwoCanvas is installed as one plugin, so the game includes it even when nothing uses it. tool update canvas splits it.' }
    }
    $run = New-RunDir 'package'
    $raw = Join-Path $run.Dir 'raw'
    $archive = Join-Path $run.Dir 'build'
    New-Item -ItemType Directory -Force $raw | Out-Null
    $flags = "-project=`"$($uproject.Path)`" -noP4 -platform=$platform -clientconfig=$config -cook -stage -pak -archive -archivedirectory=`"$archive`" -unattended -utf8output -nocompileeditor"
    if ($uproject.IsCode) { $flags += ' -build' }
    $extra = [string](Get-ConfigValue $cfg.build 'extraPackageArgs' '')
    if ($extra) { $flags += " $extra" }
    Say "[$($run.Id)] P1 package: $platform $config (RunUAT BuildCookRun)"
    $sw = [Diagnostics.Stopwatch]::StartNew()
    $code = Invoke-Logged $engine.RunUAT "BuildCookRun $flags" (Join-Path $raw 'package.log') $timeout
    $sw.Stop()
    Write-Json (Join-Path $raw 'package-meta.json') ([ordered]@{ platform = $platform; configuration = $config; exitCode = $code
                                                                 seconds = [math]::Round($sw.Elapsed.TotalSeconds, 1) })
    & python (Join-Path $SystemDir 'tools\lens_build.py') package --run $run.Dir --archive $archive
    $result = Read-LineResult (Join-Path $run.Dir 'out\package.json')
    Complete-Line $run 'package' @([ordered]@{ id = 'P1'; name = "$platform $config"; exitCode = $code; ms = $sw.ElapsedMilliseconds; verdict = $result.verdict; log = 'raw\package.log' }) $result $engine
}

function Get-AutomationFilters([string[]]$Filters, $Verify, [string]$RunDir) {
    # The project's own C++ tests (IMPLEMENT_*_AUTOMATION_TEST, DEFINE_SPEC in Source\ and its own plugins) run too:
    # each name's first part ("GeoSync50.") joins the filters. verify.autoProjectTests = false turns it off; then
    # the tests no filter matches are listed. The result goes to <run>\automation-filters.json (and verify.json).
    $auto = [bool](Get-ConfigValue $Verify 'autoProjectTests' $true)
    $out = Join-Path $RunDir 'automation-filters.json'
    $pyArgs = @((Join-Path $SystemDir 'tools\lens_verify.py'), 'filters', '--project', $Project, '--out', $out)
    if (-not $auto) { $pyArgs += '--no-auto' }
    $pyArgs += '--filters'
    $pyArgs += @($Filters | Where-Object { $_ })
    & python @pyArgs | ForEach-Object { Write-Host $_ }
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $out)) {
        Say "verify: could not look for the project's own tests; running the configured filters only."
        return @($Filters)
    }
    return @((Get-Content -Raw -Encoding UTF8 $out | ConvertFrom-Json).filters)
}

function Invoke-Verify {
    if (-not (Read-State)) { Fail 'Not connected. Connect the project first: __dwookit.bat connect' }
    $uproject = Get-UProject
    $engine = Resolve-Engine $uproject.Json.EngineAssociation
    $cfg = Get-Config
    $v = $cfg.verify
    $run = New-RunDir 'verify'
    $stations = New-Object System.Collections.Generic.List[object]
    $up = "`"$($uproject.Path)`""

    if ($v.compileBlueprints) {
        Say "[$($run.Id)] V1 CompileAllBlueprints"
        $sw = [Diagnostics.Stopwatch]::StartNew()
        $code = Invoke-Engine $engine "$up -run=CompileAllBlueprints -ShowResultsOnly" $run.Dir 'compile' $v.timeoutMinutes
        $stations.Add([ordered]@{ id = 'V1'; name = 'compile-blueprints'; exitCode = $code; ms = $sw.ElapsedMilliseconds; verdict = $null })
    }
    if ($v.dataValidation) {
        Say "[$($run.Id)] V2 DataValidation"
        $sw = [Diagnostics.Stopwatch]::StartNew()
        $code = Invoke-Engine $engine "$up -run=DataValidation" $run.Dir 'datavalidation' $v.timeoutMinutes
        $stations.Add([ordered]@{ id = 'V2'; name = 'data-validation'; exitCode = $code; ms = $sw.ElapsedMilliseconds; verdict = $null })
    }
    if ($v.automation) {
        $filters = @($v.automationFilters)
        $sm = Find-StateMonitor $cfg
        if ($sm) {
            $filters += $cfg.stateMonitor.testFilter
            Say "DwoStateMonitor detected ($($sm.FullName.Substring($Project.Length + 1))): adding '$($cfg.stateMonitor.testFilter)' tests"
        }
        $filters = Get-AutomationFilters $filters $v $run.Dir
        $filterText = ($filters | Select-Object -Unique) -join '+'
        # verify.nullrhi false: a real renderer in an editor window, for tests that need one (Niagara only spawns
        # effects when the engine can render, so a test that uses the spawned component fails under -nullrhi).
        $render = -not [bool](Get-ConfigValue $v 'nullrhi' $true)
        $renderMode = if ($render) { 'window' } else { 'nullrhi' }
        Say "[$($run.Id)] V3 Automation RunTests $filterText ($(if ($render) { 'rendered: the editor window opens' } else { 'no renderer: -nullrhi' }))"
        $report = Join-Path $run.Dir 'automation'
        New-Item -ItemType Directory -Force $report | Out-Null
        $sw = [Diagnostics.Stopwatch]::StartNew()
        $code = Invoke-Engine $engine "$up -ExecCmds=`"Automation RunTests $filterText;Quit`" -testexit=`"Automation Test Queue Empty`" -ReportExportPath=`"$report`"" $run.Dir 'automation' $v.timeoutMinutes -Render:$render
        $stations.Add([ordered]@{ id = 'V3'; name = 'automation'; filter = $filterText; render = $renderMode; exitCode = $code; ms = $sw.ElapsedMilliseconds; verdict = $null })
        [IO.File]::WriteAllText((Join-Path $run.Dir 'automation-render.txt'), $renderMode, $Utf8)
    }

    & python (Join-Path $SystemDir 'tools\lens_verify.py') verify --run $run.Dir
    $result = Get-Content -Raw -Encoding UTF8 (Join-Path $run.Dir 'out\verify.json') | ConvertFrom-Json
    foreach ($s in $stations) {
        $step = $result.steps | Where-Object { $_.id -eq $s.id } | Select-Object -First 1
        if ($step) { $s.verdict = $step.verdict }
    }
    Write-Run $run 'verify' $stations $result.verdict $engine
    Say "[$($run.Id)] verdict: $($result.verdict)"
    Say "Report: $(Join-Path $run.Dir 'out\report.html')"
    if ($result.verdict -eq 'fail') { exit 2 }
}

function Invoke-Logs {
    if (-not (Read-State)) { Fail 'Not connected. Connect the project first: __dwookit.bat connect' }
    $uproject = Get-UProject
    $engine = Resolve-Engine $uproject.Json.EngineAssociation
    $cfg = Get-Config
    $run = New-RunDir 'logs'
    $logDir = Join-Path $Project 'Saved\Logs'
    $files = @()
    if (Test-Path $logDir) {
        $files = @(Get-ChildItem $logDir -Filter *.log -File | Sort-Object LastWriteTime -Descending |
                   Select-Object -First $cfg.logs.maxFiles | ForEach-Object { $_.FullName })
    }
    Say "[$($run.Id)] ST-4 logs: $($files.Count) log files"
    $pyArgs = @((Join-Path $SystemDir 'tools\lens_verify.py'), 'logs', '--run', $run.Dir, '--crashes', (Join-Path $Project 'Saved\Crashes'))
    if ($files.Count -gt 0) { $pyArgs += '--files'; $pyArgs += $files }
    $baseline = Get-PreviousOutput 'logs' 'logs.json' $run.Id
    if ($baseline) { $pyArgs += @('--baseline', $baseline) }
    $ignore = @($cfg.logs.ignoreCategories)
    if ($ignore.Count -gt 0) { $pyArgs += '--ignore'; $pyArgs += $ignore }
    $sw = [Diagnostics.Stopwatch]::StartNew()
    & python @pyArgs
    $sw.Stop()
    $summary = Get-Content -Raw -Encoding UTF8 (Join-Path $run.Dir 'out\logs.json') | ConvertFrom-Json
    Write-Run $run 'logs' @([ordered]@{ id = 'ST-4'; name = 'logs'; verdict = $summary.verdict; files = $files.Count; ms = $sw.ElapsedMilliseconds }) $summary.verdict $engine
    Say "[$($run.Id)] verdict: $($summary.verdict)"
    Say "Report: $(Join-Path $run.Dir 'out\report.html')"
    if ($summary.verdict -eq 'fail') { exit 2 }
}

# ---------------------------------------------------------------- runtime lines (smoke, perf, sizes, trace, play)
function Get-EditorExe($Engine) { return (Join-Path $Engine.Root 'Engine\Binaries\Win64\UnrealEditor.exe') }

function Get-MapArg([string]$Fallback) {
    # First non-option argument after the command, e.g. __dwookit.bat perf /Game/Maps/L_Main
    $m = @($Rest | Where-Object { $_ -and -not $_.StartsWith('--') }) | Select-Object -First 1
    if ($m) { return $m }
    if ($Fallback) { return $Fallback }
    return (Get-DefaultMap)
}

function Get-DefaultMap {
    # GameDefaultMap from Config\DefaultEngine.ini ("/Game/Maps/Main.Main" -> "/Game/Maps/Main").
    $ini = Join-Path $Project 'Config\DefaultEngine.ini'
    if (-not (Test-Path $ini)) { return '' }
    foreach ($line in [IO.File]::ReadAllLines($ini)) {
        if ($line -match '^\s*GameDefaultMap\s*=\s*(\S+)') { return ($Matches[1] -replace '\.[^/]*$', '') }
    }
    return ''
}

function Get-ConfigValue($Section, [string]$Key, $Default) {
    if ($Section -and $Section.PSObject.Properties[$Key] -and $Section.$Key -ne $null -and "$($Section.$Key)" -ne '') { return $Section.$Key }
    return $Default
}

function Invoke-Timed([string]$Exe, [string]$Arguments, [string]$RunDir, [string]$Name, [int]$Seconds, [switch]$Window) {
    # Runs a game process for a fixed time, then stops it: window close first (windowed runs), then the whole
    # process tree. ExitCode is $null when dwookit stopped the process, the real code when it exited on its own.
    $started = Get-Date
    $sp = @{ FilePath = $Exe; ArgumentList = $Arguments; PassThru = $true }
    if (-not $Window) {
        $sp.NoNewWindow = $true
        $sp.RedirectStandardOutput = Join-Path $RunDir "$Name.stdout.txt"
        $sp.RedirectStandardError = Join-Path $RunDir "$Name.stderr.txt"
    }
    $p = Start-Process @sp
    $null = $p.Handle
    $killed = $false
    if (-not $p.WaitForExit($Seconds * 1000)) {
        $killed = $true
        if ($Window) { try { [void]$p.CloseMainWindow() } catch { }; [void]$p.WaitForExit(15000) }
        if (-not $p.HasExited) { Stop-ProcessTree $p.Id; [void]$p.WaitForExit(15000) }
    }
    $ended = Get-Date
    $code = $null
    if (-not $killed) { $code = $p.ExitCode }
    return [pscustomobject]@{
        ExitCode = $code; Killed = $killed; Seconds = ($ended - $started).TotalSeconds
        StartedAt = [DateTimeOffset]::new($started).ToUnixTimeSeconds(); EndedAt = [DateTimeOffset]::new($ended).ToUnixTimeSeconds()
    }
}

function Read-LineResult([string]$Path) {
    if (Test-Path $Path) { return (Get-Content -Raw -Encoding UTF8 $Path | ConvertFrom-Json) }
    return [pscustomobject]@{ verdict = 'fail' }
}

function Complete-Line($Run, [string]$Line, $Stations, $Result, $Engine) {
    Write-Run $Run $Line $Stations $Result.verdict $Engine
    Say "[$($Run.Id)] verdict: $($Result.verdict)"
    Say "Report: $(Join-Path $Run.Dir 'out\report.html')"
    if ($Result.verdict -eq 'fail') { exit 2 }
}

function Invoke-Smoke {
    if (-not (Read-State)) { Fail 'Not connected. Connect the project first: __dwookit.bat connect' }
    $uproject = Get-UProject
    $engine = Resolve-Engine $uproject.Json.EngineAssociation
    $cfg = Get-Config
    $seconds = [int](Get-ConfigValue $cfg.smoke 'seconds' 15)
    $run = New-RunDir 'smoke'
    $raw = Join-Path $run.Dir 'raw'
    New-Item -ItemType Directory -Force $raw | Out-Null
    $py = Join-Path $SystemDir 'tools\lens_runtime.py'
    $mapsFile = Join-Path $raw 'maps.json'
    & python $py maps --project $Project --out $mapsFile --config @(Get-ConfigFiles)
    $maps = @()
    if (Test-Path $mapsFile) { foreach ($m in (Get-Content -Raw -Encoding UTF8 $mapsFile | ConvertFrom-Json)) { $maps += [string]$m } }
    Say "[$($run.Id)] smoke: $($maps.Count) maps, $seconds s each"

    $entries = New-Object System.Collections.Generic.List[object]
    $stations = New-Object System.Collections.Generic.List[object]
    $i = 0
    foreach ($m in $maps) {
        $i++
        $name = "smoke-$i"
        $log = Join-Path $raw "$name.log"
        Say "[$($run.Id)] SM-$i $m"
        $r = Invoke-Timed $engine.Cmd "`"$($uproject.Path)`" `"$m`" -game -nullrhi -nosound -unattended -nosplash -nopause -log -ABSLOG=`"$log`"" $raw $name $seconds
        $entries.Add([ordered]@{ map = $m; log = $log; exitCode = $r.ExitCode; killed = $r.Killed; seconds = [math]::Round($r.Seconds, 1)
                                 startedAt = $r.StartedAt; endedAt = $r.EndedAt })
        $stations.Add([ordered]@{ id = "SM-$i"; name = $m; exitCode = $r.ExitCode; ms = [int]($r.Seconds * 1000); verdict = $null; log = "raw\$name.log" })
    }
    $runsFile = Join-Path $raw 'smoke-runs.json'
    if ($entries.Count -eq 0) { [IO.File]::WriteAllText($runsFile, '[]', $Utf8) }
    else { [IO.File]::WriteAllText($runsFile, (ConvertTo-Json -InputObject $entries.ToArray() -Depth 5), $Utf8) }

    & python $py smoke --run $run.Dir --project $Project --config @(Get-ConfigFiles)
    $result = Read-LineResult (Join-Path $run.Dir 'out\smoke.json')
    for ($k = 0; $k -lt $stations.Count; $k++) {
        if ($result.maps -and $k -lt @($result.maps).Count) { $stations[$k].verdict = @($result.maps)[$k].verdict }
    }
    Complete-Line $run 'smoke' $stations $result $engine
}

function Invoke-Perf {
    if (-not (Read-State)) { Fail 'Not connected. Connect the project first: __dwookit.bat connect' }
    $uproject = Get-UProject
    $engine = Resolve-Engine $uproject.Json.EngineAssociation
    $cfg = Get-Config
    $p = $cfg.perf
    $map = Get-MapArg (Get-ConfigValue $p 'map' '')
    $nullrhi = [bool](Get-ConfigValue $p 'nullrhi' $false)
    $frames = [int](Get-ConfigValue $p 'frames' 600) + [int](Get-ConfigValue $p 'warmupFrames' 60)
    $timeout = [int](Get-ConfigValue $p 'timeoutSeconds' 600)
    $run = New-RunDir 'perf'
    $raw = Join-Path $run.Dir 'raw'
    $out = Join-Path $run.Dir 'out'
    New-Item -ItemType Directory -Force $raw, $out | Out-Null
    $stations = New-Object System.Collections.Generic.List[object]

    # CSV profiler: the capture starts on the first frame after the map loaded (-ExecCmds run then) and the
    # game exits by itself when the frame count is reached (csvprofile exitoncompletion / -ExitAfterCsvProfiling).
    $csvName = "$($run.Id).csv"
    $exec = "csvprofile startfile=$csvName,csvprofile exitoncompletion,csvprofile frames=$frames"
    $log = Join-Path $raw 'perf.log'
    $common = "`"$($uproject.Path)`" `"$map`" -game -nosound -unattended -nosplash -nopause -log -ABSLOG=`"$log`" -csvCompression=0 -ExitAfterCsvProfiling -ExecCmds=`"$exec`""
    Say "[$($run.Id)] P1 capture $frames frames on $map ($(if ($nullrhi) { 'nullrhi' } else { 'rendered' }))"
    if ($nullrhi) { $r = Invoke-Timed $engine.Cmd "$common -nullrhi" $raw 'perf' $timeout }
    else {
        $resX = [int](Get-ConfigValue $p 'resX' 960); $resY = [int](Get-ConfigValue $p 'resY' 540)
        $r = Invoke-Timed (Get-EditorExe $engine) "$common -windowed -ResX=$resX -ResY=$resY" $raw 'perf' $timeout -Window
    }
    $csvDir = Join-Path $Project 'Saved\Profiling\CSV'
    $csv = Join-Path $csvDir $csvName
    if (-not (Test-Path $csv) -and (Test-Path $csvDir)) {
        $since = [DateTimeOffset]::FromUnixTimeSeconds($r.StartedAt).LocalDateTime
        $found = Get-ChildItem $csvDir -Filter *.csv -File | Where-Object { $_.LastWriteTime -ge $since } | Sort-Object LastWriteTime -Descending | Select-Object -First 1
        if ($found) { $csv = $found.FullName }
    }
    $copied = Join-Path $out 'perf.csv'
    if (Test-Path $csv) { Copy-Item $csv $copied -Force; Add-Created $csv }
    if ($r.Killed) { Say "P1 did not finish in $timeout s; stopped" }
    $stations.Add([ordered]@{ id = 'P1'; name = 'csv-capture'; exitCode = $r.ExitCode; ms = [int]($r.Seconds * 1000)
                              verdict = $(if (Test-Path $copied) { 'pass' } else { 'fail' }); log = 'raw\perf.log' })

    $sw = [Diagnostics.Stopwatch]::StartNew()
    $pyArgs = @((Join-Path $SystemDir 'tools\lens_runtime.py'), 'perf', '--run', $run.Dir, '--map', $map, '--config') + @(Get-ConfigFiles)
    if (Test-Path $copied) { $pyArgs += @('--csv', $copied) }
    if ($r.ExitCode -ne $null) { $pyArgs += @('--exit-code', "$($r.ExitCode)") }
    & python @pyArgs
    $result = Read-LineResult (Join-Path $out 'perf.json')
    $stations.Add([ordered]@{ id = 'P2'; name = 'frame-stats'; ms = $sw.ElapsedMilliseconds; verdict = $result.verdict })
    Complete-Line $run 'perf' $stations $result $engine
}

function Invoke-Sizes {
    $state = Read-State
    if (-not $state) { Fail 'Not connected. Connect the project first: __dwookit.bat connect' }
    $run = New-RunDir 'sizes'
    $sw = [Diagnostics.Stopwatch]::StartNew()
    $pyArgs = @((Join-Path $SystemDir 'tools\lens_runtime.py'), 'sizes', '--run', $run.Dir, '--project', $Project, '--config') + @(Get-ConfigFiles)
    $graph = Get-PreviousOutput 'run' 'graph.json' ''
    if ($graph) { $pyArgs += @('--graph', $graph) } else { Say 'No analyze run yet: hard-reference closure weights skipped (run __dwookit.bat analyze).' }
    Say "[$($run.Id)] Z1 content sizes"
    & python @pyArgs
    $result = Read-LineResult (Join-Path $run.Dir 'out\sizes.json')
    $stations = @([ordered]@{ id = 'Z1'; name = 'content-sizes'; ms = $sw.ElapsedMilliseconds; verdict = $result.verdict; graph = $graph })
    # No engine run: the version recorded at attach is enough for run.json.
    Complete-Line $run 'sizes' $stations $result ([pscustomobject]@{ Version = $state.engineVersion })
}

function Invoke-Trace {
    if (-not (Read-State)) { Fail 'Not connected. Connect the project first: __dwookit.bat connect' }
    $uproject = Get-UProject
    $engine = Resolve-Engine $uproject.Json.EngineAssociation
    $cfg = Get-Config
    $t = $cfg.trace
    $map = Get-MapArg (Get-ConfigValue $cfg.perf 'map' '')
    $seconds = [int](Get-ConfigValue $t 'seconds' 20)
    $channels = [string](Get-ConfigValue $t 'channels' 'default,counters,loadtime,task')
    $nullrhi = [bool](Get-ConfigValue $t 'nullrhi' $false)
    $run = New-RunDir 'trace'
    $raw = Join-Path $run.Dir 'raw'
    $out = Join-Path $run.Dir 'out'
    New-Item -ItemType Directory -Force $raw, $out | Out-Null
    $file = Join-Path $out 'trace.utrace'
    $log = Join-Path $raw 'trace.log'
    $common = "`"$($uproject.Path)`" `"$map`" -game -nosound -unattended -nosplash -nopause -log -ABSLOG=`"$log`" -trace=$channels -tracefile=`"$file`" -statnamedevents"
    Say "[$($run.Id)] T1 trace $seconds s on $map (channels $channels)"
    if ($nullrhi) { $r = Invoke-Timed $engine.Cmd "$common -nullrhi" $raw 'trace' $seconds }
    else { $r = Invoke-Timed (Get-EditorExe $engine) "$common -windowed -ResX=960 -ResY=540" $raw 'trace' $seconds -Window }
    $insights = Join-Path $engine.Root 'Engine\Binaries\Win64\UnrealInsights.exe'
    $pyArgs = @((Join-Path $SystemDir 'tools\lens_runtime.py'), 'trace', '--run', $run.Dir, '--file', $file, '--seconds', "$([math]::Round($r.Seconds, 1))", '--config') + @(Get-ConfigFiles)
    if (Test-Path $insights) { $pyArgs += @('--insights', $insights) }
    if (-not $r.Killed) { $pyArgs += @('--exited', '--exit-code', "$($r.ExitCode)") }
    & python @pyArgs
    $result = Read-LineResult (Join-Path $out 'trace.json')
    $stations = @([ordered]@{ id = 'T1'; name = 'insights-trace'; exitCode = $r.ExitCode; ms = [int]($r.Seconds * 1000); verdict = $result.verdict; channels = $channels })
    Complete-Line $run 'trace' $stations $result $engine
}

function ConvertTo-GameArg([string]$Word) {
    # One argument for the game's command line, quoted when it holds a space: -Key="a b" (FParse::Value reads it), "a b".
    if ($Word -notmatch '[\s"]') { return $Word }
    if ($Word -match '^(-[^=\s"]+=)(.*)$') { return $Matches[1] + '"' + ($Matches[2] -replace '"', '\"') + '"' }
    return '"' + ($Word -replace '"', '\"') + '"'
}

function Get-PlayLaunch([string[]]$Words, [string]$UProjectPath, [string]$PieScript = '') {
    # play [map] [--mode standalone|pie|package] [--config Development|DebugGame|Debug|Shipping] [--build] [-GameArg ...]
    # [-- game arguments ...]: the map is the first word that is not an option; single-dash words and every word after
    # -- go to the game as they are. Port: the game's state monitor port (-StateMonitorPort=N, else 47731).
    #   standalone  UnrealEditor[-Win64-<config>] <uproject> [map] -game, a window of 1280x720 unless -ResX/-ResY or
    #               -fullscreen are given
    #   pie         the editor opens the project (and map) and presses Play once it is ready: PythonScriptPlugin is
    #               enabled for this run only (-EnablePlugins) and runs PieScript (-ExecutePythonScript)
    #   package     the packaged game (Find-PackagedGame) with [map] and the same window size; Shipping connects to the
    #               state monitor only with -StateMonitorLive=1, so it is added
    $map = $null; $game = @(); $after = $false; $mode = 'standalone'; $config = ''; $skip = ''
    foreach ($w in @($Words)) {
        if ($null -eq $w -or $w -eq '') { continue }
        if ($after) { $game += $w; continue }
        if ($skip) {
            if ($skip -eq '--mode') { $mode = $w.ToLowerInvariant() } else { $config = $w }
            $skip = ''; continue
        }
        if ($w -eq '--' -or $w -eq '--game-args') { $after = $true; continue }
        if ($w -eq '--mode' -or $w -eq '--config') { $skip = $w; continue }
        if ($w.StartsWith('--')) { continue }
        if ($w.StartsWith('-')) { $game += $w; continue }
        if (-not $map) { $map = $w } else { $game += $w }
    }
    $known = @('Development', 'DebugGame', 'Debug', 'Shipping', 'Test')
    $match = @($known | Where-Object { $_ -eq $config })
    $config = if (-not $config) { 'Development' } elseif ($match.Count) { $match[0] } else { $config }
    $arguments = ''
    if ($mode -ne 'package') { $arguments = "`"$UProjectPath`"" }
    if ($map) { $arguments = ("$arguments `"$map`"").Trim() }
    if ($mode -eq 'pie') {
        $arguments += " -EnablePlugins=PythonScriptPlugin -ExecutePythonScript=`"$PieScript`""
    } else {
        if ($mode -eq 'standalone') { $arguments += ' -game' }
        if (-not ($game | Where-Object { $_ -match '^-(fullscreen|windowed)$' })) { $arguments += ' -windowed' }
        if (-not ($game | Where-Object { $_ -match '^-ResX[=]?' })) { $arguments += ' -ResX=1280' }
        if (-not ($game | Where-Object { $_ -match '^-ResY[=]?' })) { $arguments += ' -ResY=720' }
    }
    if (-not ($game | Where-Object { $_ -eq '-log' })) { $arguments += ' -log' }
    if ($mode -eq 'package' -and $config -eq 'Shipping' -and -not ($game | Where-Object { $_ -match '^-StateMonitorLive=' })) { $arguments += ' -StateMonitorLive=1' }
    foreach ($g in $game) { $arguments += ' ' + (ConvertTo-GameArg $g) }
    $arguments = $arguments.Trim()
    $port = 47731
    foreach ($g in $game) { if ($g -match '^-StateMonitorPort=(\d+)$') { $port = [int]$Matches[1] } }
    return [pscustomobject]@{ Mode = $mode; Config = $config; Build = (@($Words) -contains '--build'); Map = $map
                              Arguments = $arguments; GameArgs = $game; Port = $port }
}

function Get-EditorBuild($UProject, $Engine, [string]$Config) {
    # The editor that runs standalone and PIE in a configuration: Development is UnrealEditor.exe, DebugGame and Debug
    # are UnrealEditor-Win64-<config>.exe (a launcher engine has DebugGame, only a source-built engine has Debug). They
    # load the project's modules and its plugins' modules built in that configuration: the editor target's receipt
    # Binaries\Win64\<Target>-Win64-<config>.target says they were built.
    $exeName = if ($Config -eq 'Development') { 'UnrealEditor.exe' } else { "UnrealEditor-Win64-$Config.exe" }
    $exe = Join-Path $Engine.Root "Engine\Binaries\Win64\$exeName"
    $target = Get-EditorTarget $UProject
    $receipt = Join-Path $Project "Binaries\Win64\$target-Win64-$Config.target"
    $built = ($Config -eq 'Development') -or (Test-Path $receipt)
    $reason = ''
    if (-not (Test-Path $exe)) { $reason = 'engine' }
    elseif (-not $UProject.IsCode -and $Config -ne 'Development') { $reason = 'blueprint-only' }
    return [pscustomobject]@{ Exe = $exe; ExeName = $exeName; Target = $target; Built = $built; Reason = $reason }
}

function Get-GameTargetNames($UProject) {
    # Game targets in Source (not Editor, Server or Client), then the project name (a Blueprint-only package is named
    # after the project).
    $names = @(Get-ChildItem (Join-Path $Project 'Source') -Filter '*.Target.cs' -File -ErrorAction SilentlyContinue |
               ForEach-Object { $_.Name -replace '\.Target\.cs$', '' } | Where-Object { $_ -notmatch '(Editor|Server)$' })
    return @($names + @($UProject.Name)) | Select-Object -Unique
}

function Get-PackageRoots {
    # Where packaged builds of this project are: dwookit's package runs (newest first), then the folders RunUAT
    # -archivedirectory usually gets, the staging folder every package passes through, then play.packageDirs.
    $roots = @()
    $runs = Join-Path $DataDir 'runs'
    if (Test-Path $runs) {
        $roots += @(Get-ChildItem $runs -Directory -Filter 'package-*' | Sort-Object Name -Descending | ForEach-Object { Join-Path $_.FullName 'build\Windows' })
    }
    $roots += @((Join-Path $Project 'Packaged\Windows'), (Join-Path $Project 'Saved\StagedBuilds\Windows'))
    $cfg = Get-Config
    foreach ($d in @(Get-ConfigValue $cfg.play 'packageDirs' @())) {
        if (-not $d) { continue }
        $roots += $(if ([IO.Path]::IsPathRooted($d)) { $d } else { Join-Path $Project $d })
    }
    return @($roots | Where-Object { Test-Path $_ } | Select-Object -Unique)
}

function Find-PackagedGame($UProject, [string]$Config) {
    # The newest packaged game of this project in a configuration: <root>\<Target>\Binaries\Win64\<Target>.exe for
    # Development, <Target>-Win64-<config>.exe otherwise (the <root>\<Target>.exe beside it only starts that one).
    $suffix = if ($Config -eq 'Development') { '' } else { "-Win64-$Config" }
    $names = @(Get-GameTargetNames $UProject)
    $found = @()
    $roots = @(Get-PackageRoots)
    for ($i = 0; $i -lt $roots.Count; $i++) {
        $bins = @(Get-ChildItem $roots[$i] -Directory -ErrorAction SilentlyContinue | ForEach-Object { Join-Path $_.FullName 'Binaries\Win64' } | Where-Object { Test-Path $_ })
        foreach ($exe in @($bins | ForEach-Object { Get-ChildItem $_ -Filter '*.exe' -File -ErrorAction SilentlyContinue })) {
            $base = $exe.BaseName
            if ($suffix) {
                if (-not $base.EndsWith($suffix)) { continue }
                $base = $base.Substring(0, $base.Length - $suffix.Length)
            } elseif ($base -match '-Win64-') { continue }
            if ($names -contains $base) { $found += [pscustomobject]@{ Exe = $exe; Root = $i } }
        }
    }
    # newest build first; the same build in two places (archive and staging, minutes apart) is taken from the earlier root
    if (-not $found.Count) { return $null }
    $newest = ($found | ForEach-Object { $_.Exe.LastWriteTime } | Sort-Object -Descending | Select-Object -First 1)
    return ($found | Where-Object { ($newest - $_.Exe.LastWriteTime).TotalMinutes -le 10 } | Sort-Object Root | Select-Object -First 1).Exe
}

function Get-PlayStateMonitor($UProject, [string]$Mode, $Exe) {
    # Whether a game started this way streams to the state monitor, and what to do when it does not:
    #   ok, none (no plugin), editor-only (installed for editor and PIE), not-declared (a Blueprint-only package needs
    #   the .uproject entry), stale (the package is older than the runtime install)
    $sm = Find-StateMonitor (Get-Config)
    if (-not $sm) { return [pscustomobject]@{ State = 'none'; Fix = 'tool install lens' } }
    if ($Mode -ne 'package') { return [pscustomobject]@{ State = 'ok'; Fix = '' } }
    $managed = Get-InstalledStateMonitor
    if ($managed -and -not (Test-RuntimeMode $managed.Uplugin)) { return [pscustomobject]@{ State = 'editor-only'; Fix = 'tool install lens --runtime' } }
    if (-not $UProject.IsCode) {
        $declared = @($UProject.Json.Plugins | Where-Object { $_.Name -eq [IO.Path]::GetFileNameWithoutExtension($sm.Name) -and $_.Enabled }).Count
        if (-not $declared) { return [pscustomobject]@{ State = 'not-declared'; Fix = '.uproject Plugins: {"Name": "DwoStateMonitor", "Enabled": true}' } }
    }
    $uplugin = if ($managed) { $managed.Uplugin } else { $sm.FullName }
    if ($Exe -and (Test-Path $uplugin) -and $Exe.LastWriteTime -lt (Get-Item $uplugin).LastWriteTime) {
        return [pscustomobject]@{ State = 'stale'; Fix = 'package' }
    }
    return [pscustomobject]@{ State = 'ok'; Fix = '' }
}

function Get-OpenEditor([string]$UProjectPath) {
    # An Unreal Editor that has this project open (not a -game, -server or commandlet process of it).
    $name = [IO.Path]::GetFileName($UProjectPath)
    return Get-CimInstance Win32_Process -Filter "Name LIKE 'UnrealEditor%'" -ErrorAction SilentlyContinue |
           Where-Object { $_.CommandLine -and $_.CommandLine -like "*$name*" -and $_.CommandLine -notmatch '\s-(game|server|run=)' } |
           Select-Object -First 1
}

function Get-PlayModes {
    # Every way 'play' can start the game, for the window's launch menu (--modes --json): standalone and PIE in the
    # editor configurations, the packaged game in its configurations. Each says whether it can start now, why not,
    # whether it needs a compile first, and whether it reaches the state monitor.
    $uproject = Get-UProject
    $engine = Resolve-Engine $uproject.Json.EngineAssociation
    $open = Get-OpenEditor $uproject.Path
    $managed = Get-InstalledStateMonitor
    $smMode = if (-not (Find-StateMonitor (Get-Config))) { 'none' } elseif (-not $managed) { 'own' } elseif (Test-RuntimeMode $managed.Uplugin) { 'runtime' } else { 'editor' }
    $list = @()
    foreach ($mode in @('standalone', 'pie')) {
        foreach ($config in @('Development', 'DebugGame', 'Debug')) {
            $b = Get-EditorBuild $uproject $engine $config
            $reason = $b.Reason
            if (-not $reason -and $mode -eq 'pie' -and $open) { $reason = 'editor-open' }
            $sm = Get-PlayStateMonitor $uproject $mode $null
            $list += [ordered]@{ mode = $mode; config = $config; available = (-not $reason); reason = $reason
                                 needsBuild = (-not $reason -and -not $b.Built); exe = $b.Exe; target = $b.Target
                                 editorPid = $(if ($open) { [int]$open.ProcessId } else { 0 })
                                 stateMonitor = $sm.State; fix = $sm.Fix }
        }
    }
    foreach ($config in @('Development', 'DebugGame', 'Shipping')) {
        $exe = Find-PackagedGame $uproject $config
        $sm = Get-PlayStateMonitor $uproject 'package' $exe
        $list += [ordered]@{ mode = 'package'; config = $config; available = [bool]$exe; reason = $(if ($exe) { '' } else { 'not-packaged' })
                             needsBuild = $false; exe = $(if ($exe) { $exe.FullName } else { '' })
                             builtAt = $(if ($exe) { $exe.LastWriteTime.ToString('o') } else { '' })
                             stateMonitor = $sm.State; fix = $sm.Fix }
    }
    return [ordered]@{ schema = 'dwookit.play-modes/1'; project = $uproject.Name; isCode = $uproject.IsCode
                       engine = $engine.Version; stateMonitor = $smMode; port = 47731; modes = $list }
}

function Invoke-EditorBuild($UProject, $Engine, [string]$Config, [string]$Who = 'play') {
    # Compiles the editor target in a configuration so standalone and PIE can run in it (play --build); also the new
    # module of a Blueprint-only project (convert generate).
    $cfg = Get-Config
    $target = Get-EditorTarget $UProject
    $logDir = Join-Path $DataDir 'logs'
    New-Item -ItemType Directory -Force $logDir | Out-Null
    $log = Join-Path $logDir "$(($Who -split ' ')[0])-build-$Config-$(Get-Date -Format 'yyyyMMdd-HHmmss').log"
    $buildBat = Join-Path $Engine.Root 'Engine\Build\BatchFiles\Build.bat'
    $timeout = [int](Get-ConfigValue $cfg.build 'compileTimeoutMinutes' 60)
    $stall = [int](Get-ConfigValue $cfg.build 'memoryStallSeconds' 180)
    $ubtArgs = "$target Win64 $Config -Project=`"$($UProject.Path)`" -WaitMutex -NoHotReloadFromIDE"
    Say "${Who}: compiling $target Win64 $Config$(if ($Who -eq 'play') { ' before starting it' }) (log $log)..."
    $code = Invoke-Logged $buildBat $ubtArgs $log $timeout $stall
    if ($code -eq -2) {
        $jobs = Get-BuildJobs
        Say "${Who}: no compile started for $stall s (Unreal Build Accelerator waiting for free memory). Building again without it, $jobs at a time."
        $code = Invoke-Logged $buildBat "$ubtArgs -NoUBA -MaxParallelActions=$jobs" $log $timeout
    }
    if ($code -ne 0) {
        $errors = @(Select-String -Path $log -Pattern 'error [A-Z]+\d+:|: error:|ERROR:' -ErrorAction SilentlyContinue | Select-Object -First 5 | ForEach-Object { $_.Line.Trim() })
        foreach ($e in $errors) { Say "  $e" }
        Fail "Compiling $target $Config failed (exit $code). Log: $log"
    }
    Say "${Who}: $target $Config compiled."
}

# Starts a program that must outlive this command. The dwookit window runs every command in a job object that kills
# all its processes when the command ends, so a game started with Start-Process closed as soon as play returned
# (2026-12-11: every play from the window's button). The window allows breaking away; from a console it is a plain start.
function Start-Detached([string]$FilePath, [string]$Arguments) {
    if (-not ('DwoDetached' -as [type])) {
        Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class DwoDetached {
    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    struct STARTUPINFO { public int cb; public string lpReserved, lpDesktop, lpTitle; public int dwX, dwY, dwXSize, dwYSize, dwXCountChars, dwYCountChars, dwFillAttribute, dwFlags; public short wShowWindow, cbReserved2; public IntPtr lpReserved2, hStdInput, hStdOutput, hStdError; }
    [StructLayout(LayoutKind.Sequential)]
    struct PROCESS_INFORMATION { public IntPtr hProcess, hThread; public int dwProcessId, dwThreadId; }
    [DllImport("kernel32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    static extern bool CreateProcessW(string app, System.Text.StringBuilder cmd, IntPtr pa, IntPtr ta, bool inherit, uint flags, IntPtr env, string dir, ref STARTUPINFO si, out PROCESS_INFORMATION pi);
    [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr h);
    // returns the pid, or minus the Win32 error
    public static int Start(string file, string args, string dir, bool breakaway) {
        var si = new STARTUPINFO(); si.cb = Marshal.SizeOf(si);
        PROCESS_INFORMATION pi;
        uint flags = 0x00000010 | 0x00000400 | (breakaway ? 0x01000000u : 0u);   // new console, unicode environment, break away from job
        if (!CreateProcessW(file, new System.Text.StringBuilder("\"" + file + "\" " + args), IntPtr.Zero, IntPtr.Zero, false, flags, IntPtr.Zero, dir, ref si, out pi))
            return -Marshal.GetLastWin32Error();
        CloseHandle(pi.hThread); CloseHandle(pi.hProcess);
        return pi.dwProcessId;
    }
}
'@
    }
    $dir = Split-Path -Parent $FilePath
    $id = [DwoDetached]::Start($FilePath, $Arguments, $dir, $true)
    if ($id -lt 0) { $id = [DwoDetached]::Start($FilePath, $Arguments, $dir, $false) }   # a job that forbids breaking away
    if ($id -lt 0) { throw "Could not start $FilePath (Windows error $(-$id))" }
    $id
}

function Invoke-Play {
    # Not a run: starts the game detached (e.g. for the StateMonitor viewer) and returns immediately.
    if (-not (Read-State)) { Fail 'Not connected. Connect the project first: __dwookit.bat connect' }
    if ($Rest -contains '--modes') {
        $m = Get-PlayModes
        if ($Rest -contains '--json') { Write-Output ($m | ConvertTo-Json -Depth 6); return }
        Write-Output "play modes for $($m.project) (UE $($m.engine)); state monitor: $($m.stateMonitor)"
        foreach ($e in $m.modes) {
            $state = if ($e.available) { if ($e.needsBuild) { 'compile first (--build)' } else { 'ready' } } else { "unavailable: $($e.reason)" }
            $sm = if ($e.stateMonitor -eq 'ok') { 'state monitor connects' } else { "state monitor: $($e.stateMonitor) ($($e.fix))" }
            Write-Output ("  {0,-10} {1,-11} {2,-28} {3}" -f $e.mode, $e.config, $state, $sm)
        }
        return
    }
    $uproject = Get-UProject
    $engine = Resolve-Engine $uproject.Json.EngineAssociation
    $pie = Join-Path $ForgeDir 'play\pie.py'
    $launch = Get-PlayLaunch $Rest $uproject.Path $pie
    $configs = @{ standalone = @('Development', 'DebugGame', 'Debug'); pie = @('Development', 'DebugGame', 'Debug'); package = @('Development', 'DebugGame', 'Shipping', 'Test') }
    if (-not $configs.ContainsKey($launch.Mode)) { Fail "Unknown play mode '$($launch.Mode)'. Use --mode standalone, pie or package (play --modes lists them)." }
    if ($configs[$launch.Mode] -notcontains $launch.Config) { Fail "--mode $($launch.Mode) runs in $($configs[$launch.Mode] -join ', '), not '$($launch.Config)'." }
    $exe = $null
    if ($launch.Mode -eq 'package') {
        $found = Find-PackagedGame $uproject $launch.Config
        if (-not $found) {
            $where = (@(Get-PackageRoots) | ForEach-Object { $_.Substring([Math]::Min($_.Length, $Project.Length + 1)) }) -join ', '
            Fail "No packaged $($launch.Config) build of this project found$(if ($where) { " (looked in $where)" }). Make one: __dwookit.bat package$(if ($launch.Config -ne 'Development') { " --config $($launch.Config)" })"
        }
        $exe = $found.FullName
        Say "play: packaged $($launch.Config) build of $($found.LastWriteTime.ToString('yyyy-MM-dd HH:mm')): $exe"
    } else {
        $b = Get-EditorBuild $uproject $engine $launch.Config
        if ($b.Reason -eq 'engine') { Fail "This engine (UE $($engine.Version)) has no $($b.ExeName). $($launch.Config) needs an engine built from source; a launcher engine has Development and DebugGame." }
        if ($b.Reason -eq 'blueprint-only') { Fail "This is a Blueprint-only project: $($launch.Config) debugs C++ code, and it has none. Use Development." }
        if (-not $b.Built) {
            if (-not $launch.Build) { Fail "$($b.Target) is not compiled for $($launch.Config) yet. Compile and start: __dwookit.bat play --mode $($launch.Mode) --config $($launch.Config) --build" }
        }
        if ($launch.Build -and $uproject.IsCode) { Invoke-EditorBuild $uproject $engine $launch.Config }
        if ($launch.Mode -eq 'pie') {
            $open = Get-OpenEditor $uproject.Path
            if ($open) { Fail "The Unreal Editor already has this project open (pid $($open.ProcessId)): press Play there. A second editor would open the same assets." }
            New-Item -ItemType Directory -Force (Split-Path -Parent $pie) | Out-Null
            [IO.File]::WriteAllText($pie, (@(
                '# Written by dwookit (play --mode pie): presses Play once the editor is ready and keeps the editor open.',
                'import unreal',
                'unreal.EditorPythonScripting.set_keep_python_script_alive(True)',
                'unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).editor_request_begin_play()',
                '') -join "`n"), $Utf8)
        }
        $exe = $b.Exe
    }
    $sm = Get-PlayStateMonitor $uproject $launch.Mode $(if ($launch.Mode -eq 'package') { Get-Item $exe } else { $null })
    switch ($sm.State) {
        'none'         { Say 'State monitor: DwoStateMonitor is not in this project, so this game sends no state. Install it: __dwookit.bat tool install lens' }
        'editor-only'  { Say 'State monitor: DwoStateMonitor is installed for the editor and PIE only, so this packaged game sends no state. Install it for packaged games (__dwookit.bat tool install lens --runtime), then package again.' }
        'not-declared' { Say 'State monitor: a Blueprint-only package contains DwoStateMonitor only when the .uproject lists it: add {"Name": "DwoStateMonitor", "Enabled": true} to Plugins, then package again.' }
        'stale'        { Say 'State monitor: this package is older than the DwoStateMonitor install, so it may not contain it. Package again: __dwookit.bat package' }
    }
    if ($sm.State -ne 'none') { Write-StateMonitorPort $launch.Port }
    $gamePid = Start-Detached $exe $launch.Arguments
    $what = switch ($launch.Mode) { 'pie' { 'the editor (Play starts when it is ready)' } 'package' { 'the packaged game' } default { 'the game' } }
    Say "play: started $what, $($launch.Config), $(if ($launch.Map) { $launch.Map } else { 'default map' }) (pid $gamePid)$(if ($launch.GameArgs.Count) { " with $($launch.GameArgs -join ' ')" })"
    Write-Output "pid=$gamePid"
}

function Get-PortHolder([int]$Port) {
    # The process listening on 127.0.0.1:<Port> as {pid, name}, $null when none (tools\lens_statemonitor.py holder).
    $text = & python (Join-Path $SystemDir 'tools\lens_statemonitor.py') holder --port $Port --json 2>$null
    if ($LASTEXITCODE -ne 0 -or -not $text) { return $null }
    try { return (($text -join "`n") | ConvertFrom-Json).holder } catch { return $null }
}

function Write-StateMonitorPort([int]$Port) {
    # Where the game's DwoStateMonitor will stream: a viewer already listening (the dwookit window keeps 47731 while
    # it is open), or nothing yet. Tells a headless caller how to record it instead.
    $other = if ($Port -eq 47740) { 47741 } else { 47740 }
    $holder = Get-PortHolder $Port
    if ($holder) {
        Say "State monitor: 127.0.0.1:$Port is held by $($holder.name) (pid $($holder.pid)); the game streams its state there."
        Say "  To record it on the command line instead: __dwookit.bat sm-record --port $other, then play with -- -StateMonitorPort=$other"
    } else {
        Say "State monitor: nothing listens on 127.0.0.1:$Port yet. Record the game's state: __dwookit.bat sm-record$(if ($Port -ne 47731) { " --port $Port" }) (the game retries the connection)."
    }
}

function Invoke-SmRecord {
    # sm-record [--port N] [--out file] [--seconds S] [--wait S]: what the window's DwoStateMonitor view records, without
    # the window (tools\lens_statemonitor.py). Command line only.
    if (-not (Find-StateMonitor (Get-Config))) { Fail 'DwoStateMonitor (DwoLens live state) is not in this project, so no game would connect. Install it: __dwookit.bat tool install lens' }
    $pyArgs = @((Join-Path $SystemDir 'tools\lens_statemonitor.py'), 'record') + @($Rest | Where-Object { $_ })
    if (@($Rest) -notcontains '--out') {
        $dir = if (Test-Path $ForgeDir) { Join-Path $DataDir 'statemonitor' } else { Join-Path $Project 'Saved\dwookit\statemonitor' }
        $pyArgs += @('--dir', $dir)
    }
    & python @pyArgs
    exit $LASTEXITCODE
}

function Invoke-Help {
    # help, -h, --help: every command grouped by tool, from the "commands" list of tools\catalog.json.
    $catalog = Get-Content -Raw -Encoding UTF8 (Join-Path $SystemDir 'tools\catalog.json') | ConvertFrom-Json
    $groups = [ordered]@{ forge = 'dwookit (project, tools, window)'; lens = 'DwoLens (analysis, verify, Blueprints, live state)  - tool install lens'
                          convert = 'DwoConvert (Blueprint -> C++, changes the project)  - tool install convert'
                          canvas = 'DwoCanvas (design file -> Widget Blueprints)  - tool install canvas'
                          assist = 'DwoAssist (Blueprint Assist graph formatting)  - tool install assist --from <folder>'
                          bridge = 'DwoBridge (MCP server for coding agents)  - tool install bridge'
                          builder = 'DwoBuilder (compile and package need no install; local Jenkins jobs: tool install builder)' }
    Write-Output "dwookit $(Get-SystemVersion): __dwookit.bat <command> [options] in the project folder"
    Write-Output '  (or dwookit.bat <command> <project folder> [options] in the dwookit folder)'
    foreach ($key in $groups.Keys) {
        $cmds = @($catalog.commands | Where-Object { $_.tool -eq $key })
        if (-not $cmds.Count) { continue }
        Write-Output ''
        Write-Output $groups[$key]
        foreach ($c in $cmds) {
            if ($c.usage.Length -le 40) { Write-Output ('  {0,-40} {1}' -f $c.usage, $c.summary) }
            else { Write-Output "  $($c.usage)"; Write-Output ('  {0,-40} {1}' -f '', $c.summary) }
        }
    }
    Write-Output ''
    Write-Output 'A command of a tool that is not installed only says how to install it. More: README.md in the dwookit folder.'
}

function Invoke-Tools {
    $catalog = Get-Content -Raw -Encoding UTF8 (Join-Path $SystemDir 'tools\catalog.json') | ConvertFrom-Json
    foreach ($t in $catalog.tools) {
        Write-Host ("  {0,-5} {1,-24} {2,-6} {3,-10} {4}" -f $t.station, $t.id, $t.kind, $t.status, $t.command)
    }
}

function Invoke-Analyze {
    $state = Read-State
    if (-not $state) { Fail 'Not connected. Connect the project first: __dwookit.bat connect' }
    if (-not (Test-Path (Join-Path $PluginDest 'DwoLensInspector.uplugin'))) { Fail 'DwoLens is not installed in this project. Install it: __dwookit.bat tool install lens' }
    $uproject = Get-UProject
    $engine = Resolve-Engine $uproject.Json.EngineAssociation
    Assert-ModulesBuilt $uproject
    $startedAt = Get-Date
    $runId = 'run-' + $startedAt.ToString('yyyyMMdd-HHmmss')
    $runDir = Join-Path $DataDir "runs\$runId"
    $rawDir = Join-Path $runDir 'raw'
    $outDir = Join-Path $runDir 'out'
    New-Item -ItemType Directory -Force $rawDir, $outDir | Out-Null
    $stations = New-Object System.Collections.Generic.List[object]

    Say "[$runId] ST-1 collect: running DwoLensInspector commandlet"
    $log = Join-Path $runDir 'commandlet.log'
    # Tracked Blueprints are refreshed in the same editor start.
    $bpArgs = ''
    if (@(Get-BpTracked).Count) {
        New-Item -ItemType Directory -Force $BpDir | Out-Null
        $bpArgs = " -LensBpList=`"$BpTrackPath`" -LensBpOut=`"$BpDir`""
    }
    $sw = [Diagnostics.Stopwatch]::StartNew()
    & cmd /c "`"$($engine.Cmd)`" `"$($uproject.Path)`" -run=DwoLensInspector -EnablePlugins=DwoLensInspector -LensOut=`"$rawDir`"$bpArgs -ABSLOG=`"$(Join-Path $runDir 'editor.log')`" -unattended -nullrhi -nosplash -nopause -NoSound -stdout -FullStdOutLogOutput > `"$log`" 2>&1"
    $code = $LASTEXITCODE
    $sw.Stop()
    $collected = Test-Path (Join-Path $rawDir 'meta.json')
    # Output written but a non-zero exit (errors or ensures while loading assets): usable, but flag it.
    $collectVerdict = if (-not $collected) { 'fail' } elseif ($code -ne 0) { 'warn' } else { 'pass' }
    $stations.Add([ordered]@{ id = 'ST-1'; name = 'collect'; verdict = $collectVerdict; exitCode = $code; ms = $sw.ElapsedMilliseconds; log = 'commandlet.log' })
    if ($collected -and $code -ne 0) { Say "[$runId] ST-1 collect: the editor exited with code $code (errors while loading the project). See $log" }
    if (-not $collected) { Write-Json (Join-Path $runDir 'run.json') @{ runId = $runId; stations = $stations; final = 'fail' }; Fail "Commandlet produced no output. See $log" }

    Say "[$runId] ST-2/3 analyze and gate"
    $sw = [Diagnostics.Stopwatch]::StartNew()
    & python (Join-Path $SystemDir 'tools\lens_analyze.py') --raw $rawDir --project $uproject.Path --out $outDir --run-id $runId --config @(Get-ConfigFiles)
    $pyCode = $LASTEXITCODE
    $sw.Stop()
    $findingsPath = Join-Path $outDir 'findings.json'
    $verdict = 'fail'
    if ($pyCode -eq 0 -and (Test-Path $findingsPath)) { $verdict = (Get-Content -Raw -Encoding UTF8 $findingsPath | ConvertFrom-Json).verdict }
    $stations.Add([ordered]@{ id = 'ST-2'; name = 'analyze+gate'; verdict = $verdict; exitCode = $pyCode; ms = $sw.ElapsedMilliseconds })

    $run = [ordered]@{
        schema = 'lens.run/0.1'; runId = $runId; line = 'architecture-report'
        project = $state.project; engineVersion = $engine.Version; systemCommit = Get-SystemCommit
        startedAt = $startedAt.ToString('o'); finishedAt = (Get-Date).ToString('o'); stations = $stations; final = $verdict
    }
    Write-Json (Join-Path $runDir 'run.json') $run
    Complete-RunOutputs $runDir
    if ($bpArgs) { Invoke-BpMarkdown }
    Update-AgentContext
    Say "[$runId] verdict: $verdict"
    $report = Join-Path $outDir 'report.html'
    if (Test-Path $report) { Say "Report: $report" }
    else { Say "No report: the analyzer stopped (exit code $pyCode) before writing one. The error is printed above." }
    if ($verdict -eq 'fail') { exit 2 }
}

# ---------------------------------------------------------------- tracked Blueprints (bp)
# The user picks Blueprints (files or folders) to follow. 'bp export' runs the DwoLensInspector commandlet for
# them only and writes one folder per Blueprint under __dwookit\blueprints: <Name>.json (every graph, node, pin
# and link) and <Name>.md (compressed pseudocode for agents), plus index.md. 'analyze' refreshes them too.
$BpTrackPath = Join-Path $ForgeDir 'bp-track.txt'
$BpDir       = Join-Path $ForgeDir 'blueprints'

function Get-BpTracked {
    if (-not (Test-Path $BpTrackPath)) { return @() }
    return @(Get-Content -Encoding UTF8 $BpTrackPath | ForEach-Object { $_.Trim() } | Where-Object { $_ -and -not $_.StartsWith('#') })
}

function Set-BpTracked([string[]]$Entries) {
    $lines = @('# Blueprints followed by dwookit (bp add / bp remove). One package path or folder (ending with /) per line.') +
             @($Entries | Sort-Object -Unique)
    [IO.File]::WriteAllText($BpTrackPath, (($lines -join "`n") + "`n"), $Utf8)
}

function ConvertTo-BpEntry([string]$Arg) {
    # Accepts /Game/A/BP_X, /Game/A/BP_X.BP_X, /Game/A/ (folder), Content\A\BP_X.uasset, a folder on disk,
    # or a plugin's Content path. Returns the package path ('/Game/A/BP_X') or folder ('/Game/A/').
    $a = $Arg.Trim().Trim('"')
    if (-not $a) { return $null }
    # Git Bash (MSYS) turns an argument that starts with / into a Windows path under its install folder before cmd
    # sees it: /Game/UI -> C:/Program Files/Git/Game/UI. Say so instead of "not found".
    if ($a -match '^[A-Za-z]:[\\/](?:.*[\\/])?Git[\\/](?:usr[\\/])?(?<rest>[^\\/].*)$' -and -not (Test-Path -LiteralPath $a)) {
        $orig = '/' + ($Matches['rest'] -replace '\\', '/')
        Fail "'$Arg' looks like $orig rewritten by Git Bash (MSYS path conversion). Run the command from PowerShell or cmd, or in Git Bash as: MSYS_NO_PATHCONV=1 ./__dwookit.bat $Command ... $orig"
    }
    if ($a.StartsWith('/')) {
        $a = $a -replace '\\', '/'
        if ($a.EndsWith('/')) { return $a }
        $leaf = $a.Substring($a.LastIndexOf('/') + 1)
        if ($leaf.Contains('.')) { $a = $a.Substring(0, $a.LastIndexOf('/') + 1) + $leaf.Substring(0, $leaf.IndexOf('.')) }
        # /Game/UI/AreaEditor without the trailing /: a folder when Content\UI\AreaEditor is one and no asset has the name
        elseif ($a.StartsWith('/Game/')) {
            $rel = 'Content\' + ($a.Substring(6) -replace '/', '\')
            if (-not (Test-Path -LiteralPath (Join-Path $Project "$rel.uasset")) -and (Test-Path -LiteralPath (Join-Path $Project $rel) -PathType Container)) { return "$a/" }
        }
        return $a
    }
    $full = $null
    foreach ($candidate in @($a, (Join-Path $Project $a))) {
        if (Test-Path $candidate) { $full = (Resolve-Path $candidate).Path.TrimEnd('\'); break }
    }
    if (-not $full) { Fail "Not found: $Arg (give /Game/... or a path to a .uasset or folder in this project)" }
    if (-not $full.StartsWith($Project + '\', [StringComparison]::OrdinalIgnoreCase)) { Fail "$Arg is outside the project." }
    $rel = $full.Substring($Project.Length + 1) -replace '\\', '/'
    $isDir = (Get-Item $full).PSIsContainer
    if ($rel -match '^Content(/|$)(.*)$') { $mount = '/Game'; $inner = $Matches[2] }
    elseif ($rel -match '^(Plugins/(?:.+/)?)([^/]+)/Content(/|$)(.*)$') {
        $pluginDir = Join-Path $Project (($Matches[1] + $Matches[2]) -replace '/', '\')
        $uplugin = @(Get-ChildItem $pluginDir -Filter '*.uplugin' -File -ErrorAction SilentlyContinue | Select-Object -First 1)
        $mount = '/' + $(if ($uplugin.Count) { $uplugin[0].BaseName } else { $Matches[2] }); $inner = $Matches[4]
    }
    else { Fail "$Arg is not under Content\ or a plugin's Content\ folder." }
    if ($isDir) { return ($mount + '/' + $inner).TrimEnd('/') + '/' }
    if ($inner -notmatch '\.uasset$') { Fail "$Arg is not a .uasset file." }
    return $mount + '/' + ($inner -replace '\.uasset$', '')
}

function Test-BpEntryExists([string]$Entry) {
    # Only /Game paths can be checked on disk; plugin mounts are checked by the export.
    if (-not $Entry.StartsWith('/Game/')) { return $true }
    $rel = 'Content\' + ($Entry.Substring(6).TrimEnd('/') -replace '/', '\')
    if ($Entry.EndsWith('/')) { return Test-Path (Join-Path $Project $rel) -PathType Container }
    return Test-Path (Join-Path $Project "$rel.uasset")
}

function Assert-ModulesBuilt($UProject) {
    # The commandlet loads the project's own C++ modules; unbuilt ones make the editor stop with a dialog-less error.
    if (-not $UProject.IsCode) { return }
    $bin = Join-Path $Project 'Binaries\Win64'
    $missing = @()
    foreach ($m in @($UProject.Json.Modules)) {
        if (-not $m -or -not $m.Name) { continue }
        if ("$($m.Type)" -match 'Program|Server') { continue }
        if (-not (Get-ChildItem $bin -Filter "UnrealEditor-$($m.Name)*.dll" -ErrorAction SilentlyContinue)) { $missing += $m.Name }
    }
    if ($missing.Count) { Fail "The project's C++ modules are not built for the editor ($($missing -join ', ')). Build them first: __dwookit.bat compile (editor closed)" }
}

function Invoke-BpMarkdown {
    if (-not (Test-Path (Join-Path $BpDir 'export.json'))) { return }
    & python (Join-Path $SystemDir 'tools\lens_bp.py') md --dir $BpDir --project $Project
    if ($LASTEXITCODE -ne 0) { Say 'bp: writing the pseudocode (.md) failed; the .json files are there.' }
}

function Invoke-BpExport {
    $tracked = @(Get-BpTracked)
    if ($tracked.Count -eq 0) { Fail 'No Blueprint is tracked. Add some first: __dwookit.bat bp add <Content\...\BP_X.uasset | /Game/... | folder>' }
    if (-not (Read-State)) { Fail 'Not connected. Connect the project first: __dwookit.bat connect' }
    if (-not (Test-Path (Join-Path $PluginDest 'DwoLensInspector.uplugin'))) { Fail 'DwoLens is not installed in this project. Install it: __dwookit.bat tool install lens' }
    $uproject = Get-UProject
    $engine = Resolve-Engine $uproject.Json.EngineAssociation
    Assert-ModulesBuilt $uproject
    $logDir = Join-Path $DataDir 'logs'
    New-Item -ItemType Directory -Force $logDir, $BpDir | Out-Null
    $log = Join-Path $logDir 'bp-export.log'
    Say "bp export: $($tracked.Count) entr$(if ($tracked.Count -eq 1) { 'y' } else { 'ies' }) -> $BpDir"
    # unchanged Blueprints (same .uasset, dependencies and build) keep their export; --all writes every one again
    $all = if ($Rest -contains '--all') { ' -LensBpAll' } else { '' }
    & cmd /c "`"$($engine.Cmd)`" `"$($uproject.Path)`" -run=DwoLensInspector -EnablePlugins=DwoLensInspector -LensBpList=`"$BpTrackPath`" -LensBpOut=`"$BpDir`"$all -ABSLOG=`"$(Join-Path $logDir 'bp-export-editor.log')`" -unattended -nullrhi -nosplash -nopause -NoSound -stdout -FullStdOutLogOutput > `"$log`" 2>&1"
    $code = $LASTEXITCODE
    if (-not (Test-Path (Join-Path $BpDir 'export.json'))) { Fail "The commandlet exported nothing (exit code $code). See $log" }
    # DwoConvert, when installed, says how much of each Blueprint it would move; DwoLens shows its result file
    if (Test-Path (Join-Path $ConvertDest 'DwoConvert.uplugin')) {
        & python (Join-Path $SystemDir 'tools\convert_native.py') coverage --root $BpDir --out (Join-Path $ForgeDir 'convert\coverage.json') | Out-Null
    }
    Invoke-BpMarkdown
    Update-AgentContext
    $manifest = Get-Content -Raw -Encoding UTF8 (Join-Path $BpDir 'export.json') | ConvertFrom-Json
    foreach ($m in @($manifest.missing)) { if ($m) { Say "bp: no Blueprint found at $m" } }
    foreach ($f in @($manifest.failed)) { if ($f) { Say "bp: could not export $f (see $log)" } }
    $reused = if ($manifest.reused) { " ($($manifest.reused) unchanged, kept)" } else { '' }
    Say "bp export: $(@($manifest.exported).Count) Blueprint(s)$reused. Start here: $(Join-Path $BpDir 'index.md')"
    if ($code -ne 0) { exit 2 }
}

# bp refresh [--from <dir>]: what bp export does after its commandlet, without one (safe while the editor is open).
# --from: an export made elsewhere (DwoLens's editor menu exports the open Blueprint into Saved\dwookit\lens-export\out):
# its Blueprint folders replace those in __dwookit\blueprints, its entries join export.json, and Blueprints that are not
# tracked yet are added to the tracking list (a later bp export keeps them).
function Invoke-BpRefresh {
    if (-not (Read-State)) { Fail 'Not connected. Connect the project first: __dwookit.bat connect' }
    $i = [array]::IndexOf(@($Rest), '--from')
    if ($i -ge 0) {
        if ($i + 1 -ge @($Rest).Count -or -not (Test-Path (Join-Path $Rest[$i + 1] 'export.json'))) { Fail 'bp refresh --from <folder with export.json>' }
        $from = (Resolve-Path $Rest[$i + 1]).Path
        $new = Get-Content -Raw -Encoding UTF8 (Join-Path $from 'export.json') | ConvertFrom-Json
        New-Item -ItemType Directory -Force $BpDir | Out-Null
        $manifestPath = Join-Path $BpDir 'export.json'
        $manifest = if (Test-Path $manifestPath) { Get-Content -Raw -Encoding UTF8 $manifestPath | ConvertFrom-Json } else { $new }
        $exported = [Collections.ArrayList]@(@($manifest.exported) | Where-Object { $_ })
        $tracked = @(Get-BpTracked)
        foreach ($e in @($new.exported)) {
            if (-not $e) { continue }
            $dest = Join-Path $BpDir $e.dir
            New-Item -ItemType Directory -Force $dest | Out-Null
            Get-ChildItem (Join-Path $from $e.dir) -File | ForEach-Object { Copy-Item $_.FullName $dest -Force }
            if (-not ($exported | Where-Object { $_.dir -eq $e.dir })) { [void]$exported.Add($e) }
            $covered = $tracked | Where-Object { $_ -eq $e.package -or ($_.EndsWith('/') -and $e.package.StartsWith($_)) }
            if (-not $covered) { $tracked += $e.package; Say "tracking: $($e.package)" }
            Say "bp refresh: $($e.package)"
        }
        Set-BpTracked $tracked
        $manifest | Add-Member -NotePropertyName exported -NotePropertyValue @($exported) -Force
        Write-Json $manifestPath $manifest
    }
    if (-not (Test-Path (Join-Path $BpDir 'export.json'))) { Fail 'No Blueprint export yet. Run: __dwookit.bat bp export (editor closed), or export one from the dwookit menu of a Blueprint editor.' }
    if (Test-Path (Join-Path $ConvertDest 'DwoConvert.uplugin')) {
        & python (Join-Path $SystemDir 'tools\convert_native.py') coverage --root $BpDir --out (Join-Path $ForgeDir 'convert\coverage.json') | Out-Null
    }
    Invoke-BpMarkdown
    Update-AgentContext
    Say "bp refresh: done. Start here: $(Join-Path $BpDir 'index.md')"
}

function Invoke-Ctx {
    # ctx bp|refs|find|stale|stats: small answers from the Blueprint export for coding agents (tools/lens_ctx.py)
    if (-not (Test-Path (Join-Path $BpDir 'facts.json'))) { Fail 'No Blueprint export yet (or one from an older dwookit). Run: __dwookit.bat bp export' }
    & python (Join-Path $SystemDir 'tools\lens_ctx.py') --root $BpDir --project $Project @Rest
    exit $LASTEXITCODE
}

function Invoke-Bp {
    $action = if ($Rest.Count) { $Rest[0] } else { 'list' }
    $args_ = @($Rest | Select-Object -Skip 1 | Where-Object { $_ })
    if (-not (Read-State)) { Fail 'Not connected. Connect the project first: __dwookit.bat connect' }
    switch ($action) {
        'add' {
            if (-not $args_.Count) { Fail 'Usage: bp add <Content\...\BP_X.uasset | /Game/.../BP_X | /Game/folder | Content\folder> [...]' }
            $tracked = @(Get-BpTracked)
            foreach ($a in $args_) {
                $e = ConvertTo-BpEntry $a
                if (-not (Test-BpEntryExists $e)) {
                    $rel = 'Content\' + ($e.Substring([math]::Min(6, $e.Length)).TrimEnd('/') -replace '/', '\')
                    Fail "No asset or folder at $e (looked for $rel.uasset and the folder $rel)"
                }
                if ($tracked -contains $e) { Say "already tracked: $e" } else { $tracked += $e; Say "tracking: $e" }
            }
            Set-BpTracked $tracked
            Say 'Run __dwookit.bat bp export (editor closed) to write the files.'
        }
        'remove' {
            if (-not $args_.Count) { Fail 'Usage: bp remove <path> [...]' }
            $tracked = @(Get-BpTracked)
            foreach ($a in $args_) {
                $e = if ($a.Trim().StartsWith('/')) { ConvertTo-BpEntry $a } else { try { ConvertTo-BpEntry $a } catch { $a } }
                if ($tracked -contains $e) { $tracked = @($tracked | Where-Object { $_ -ne $e }); Say "no longer tracked: $e" }
                else { Say "not tracked: $e" }
            }
            Set-BpTracked $tracked
            Say 'Its files are removed at the next bp export.'
        }
        'list' {
            $tracked = @(Get-BpTracked)
            if (-not $tracked.Count) { Say 'No Blueprint is tracked. Add: __dwookit.bat bp add <path>'; return }
            Say "tracked ($($tracked.Count)):"
            $tracked | ForEach-Object { Write-Host "  $_" }
            if (Test-Path (Join-Path $BpDir 'export.json')) {
                & python (Join-Path $SystemDir 'tools\lens_bp.py') status --dir $BpDir --project $Project
            } else {
                Say 'Not exported yet: __dwookit.bat bp export'
            }
        }
        'export' { Invoke-BpExport }
        'refresh' { Invoke-BpRefresh }
        default { Fail "Unknown bp action '$action'. Use: bp add | remove | list | export" }
    }
}

# ---------------------------------------------------------------- DwoConvert: Blueprint -> C++ (convert, also native)
# Blueprint -> C++ base class (tools\convert_native.py, from DwoLens's Blueprint export), then the Blueprint is rebased
# onto it by the DwoConvert commandlet (DwoConvertRebase.cpp), which verifies every class default and component value
# and saves only when nothing differs. Needs DwoConvert and DwoLens installed. Steps, editor closed:
#   convert plan <bp>                 export it and show what moves to C++, and why the rest stays in Blueprint
#   convert generate <bp> [--module M] [--class-name N] [--no-export]
#                                    Source\<Module>\DwoNative\<Name>\ (your code from now on: commit it) and the
#                                    modules it needs in <Module>.Build.cs (a backup is kept); a Blueprint-only
#                                    project first gets the module (New-GameModule, --module names it)
#   compile                          build the editor target with the new class
#   convert rebase <bp> [--dry-run] [--force]
#                                    back up the .uasset, rebase, verify; the backup goes back when it fails
#   convert restore <bp>              put the last backup of the .uasset back (and of Build.cs)
#   convert verify <bp> [--frames N] [--record-every N] [--no-probe] [--probe-offset X:Y:Z] [--pawn <bp>] [--call [Child.]Function@Frame[@Arg...] ...]
#                                    behaviour check: runs the rebased Blueprint and its pre-migration backup through
#                                    the same scenario in a headless world (DwoConvertBehaviour.cpp) and compares them;
#                                    --probe-offset: where the probe lands, from the actor (cm);
#                                    --call runs an event or function on the actor at that frame (an implementable
#                                    event its C++ parent fires in the game); arguments as text in parameter order
#                                    (quote values with commas), the rest value-initialized. Actors, widgets
#                                    (created and ticked through Slate) and anim Blueprints (on a launched Character).
#                                    Child.Name: a function or dispatcher of a child widget or component (fires a
#                                    button's OnPressed, a child widget's dispatcher). --pawn: the pawn a widget's
#                                    owning player possesses (recorded). A pawn subject is possessed by a player.
#                                    Behavior tree nodes (task, decorator, service) run in a tree made for the check:
#                                    a Sequence over the task (or a short Wait) with the decorators and services,
#                                    run by an AIController on a pawn. --blackboard Name:Type,... (Int, Float, Bool,
#                                    String, Name, Vector, Object) makes its keys; --bt-node <bp> adds another node.
#                                    --net: an actor on a listen server and one client (PIE in the editor, null RHI),
#                                    spawned on the server and owned by the client; --call client:F@N / server:F@N
#                                    picks the copy that calls; both copies are recorded and compared. Frames are
#                                    paced at dt in real time, each world waits a moment before it reads the network,
#                                    the random net update delay is off and the random seed fixed: the same code gives
#                                    the same values. The original runs twice anyway (--once: one run): a value that
#                                    still differs between those two runs is allowed twice that gap.
#   convert status                    what was generated and rebased
$NativeDir = Join-Path $ForgeDir 'native'

function Get-NativeArg([string]$Name, [string]$Default = '') {
    $i = [array]::IndexOf(@($Rest), $Name)
    if ($i -ge 0 -and $i + 1 -lt @($Rest).Count) { return $Rest[$i + 1] }
    return $Default
}

function Get-GameModule($UProject, $Target = $null, [switch]$Planning) {
    # The module the generated class goes into: --module, else the project module that declares the Blueprint's
    # nearest C++ parent (the generated header includes the parent's, and a module cannot include from a module that
    # depends on it: Geosync's widgets derive from Geosync classes, and its first module GeoMgrs is a math library),
    # else the module named like the project, else the first runtime module.
    $chosen = Get-NativeArg '--module'
    if ($chosen) { return $chosen }
    $runtime = @($UProject.Json.Modules | Where-Object { "$($_.Type)" -eq 'Runtime' } | ForEach-Object { "$($_.Name)" })
    if (-not $runtime.Count) {
        # plan only names the module (its export macro); generate makes it (New-GameModule)
        if ($Planning) { Say "No runtime C++ module yet: convert generate makes the module '$($UProject.Name)' (Source\$($UProject.Name)\, listed in the .uproject)."; return $UProject.Name }
        Fail 'This project has no runtime C++ module. Add C++ to it first (File > New C++ Class in the editor), then try again.'
    }
    if ($Target -and (Test-Path $Target.Export)) {
        $doc = Get-Content -Raw -Encoding UTF8 $Target.Export | ConvertFrom-Json
        foreach ($path in @($doc.parentChain) + @($doc.parent)) {
            if ("$path" -match '^/Script/([^.]+)\.' -and $runtime -contains $Matches[1]) { return $Matches[1] }
        }
    }
    $named = $runtime | Where-Object { $_ -eq $UProject.Name }
    if ($named) { return @($named)[0] }
    return $runtime[0]
}

function New-GameModule($UProject) {
    # A Blueprint-only project gets the C++ module the editor's File > New C++ Class makes: <Name>.Target.cs and
    # <Name>Editor.Target.cs, Source\<Name>\ (Build.cs, the primary game module) and its Modules entry in the .uproject
    # (backed up first). Files already there are kept. Returns the module name.
    $name = Get-NativeArg '--module'
    if (-not $name) { $name = $UProject.Name }
    if ($name -notmatch '^[A-Za-z_][A-Za-z0-9_]*$') {
        Fail "The project name '$name' cannot name a C++ module. Pass one: convert generate <Blueprint> --module <Name> (letters, digits, _)."
    }
    $src = Join-Path $Project 'Source'
    $dir = Join-Path $src $name
    $bk = Join-Path $NativeDir ('backup\' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '-module')
    New-Item -ItemType Directory -Force $dir, $bk | Out-Null
    Copy-Item $UProject.Path (Join-Path $bk (Split-Path -Leaf $UProject.Path)) -Force
    $files = [ordered]@{}
    if (-not (Get-ChildItem $src -Filter '*.Target.cs' -File -ErrorAction SilentlyContinue)) {
        foreach ($t in @(@($UProject.Name, 'Game'), @("$($UProject.Name)Editor", 'Editor'))) {
            $files["$($t[0]).Target.cs"] = @'
using UnrealBuildTool;
using System.Collections.Generic;

public class {0}Target : TargetRules
{{
	public {0}Target(TargetInfo Target) : base(Target)
	{{
		Type = TargetType.{1};
		DefaultBuildSettings = BuildSettingsVersion.Latest;
		ExtraModuleNames.Add("{2}");
	}}
}}
'@ -f $t[0], $t[1], $name
        }
    }
    $files["$name\$name.Build.cs"] = @'
using UnrealBuildTool;

public class {0} : ModuleRules
{{
	public {0}(ReadOnlyTargetRules Target) : base(Target)
	{{
		PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs;
		PublicDependencyModuleNames.AddRange(new string[] {{ "Core", "CoreUObject", "Engine", "InputCore" }});
	}}
}}
'@ -f $name
    $files["$name\$name.h"] = "#pragma once`r`n`r`n#include `"CoreMinimal.h`"`r`n"
    $files["$name\$name.cpp"] = "#include `"$name.h`"`r`n#include `"Modules/ModuleManager.h`"`r`n`r`nIMPLEMENT_PRIMARY_GAME_MODULE(FDefaultGameModuleImpl, $name, `"$name`");`r`n"
    $made = @()
    foreach ($rel in $files.Keys) {
        $path = Join-Path $src $rel
        if (Test-Path $path) { continue }
        [IO.File]::WriteAllText($path, ($files[$rel] -replace "(?<!`r)`n", "`r`n"), $Utf8)
        $made += "Source\$rel"
    }
    if (-not (@($UProject.Json.Modules) | Where-Object { $_ -and "$($_.Name)" -eq $name })) {
        Add-UprojectModule $UProject.Path $name
        $made += "$(Split-Path -Leaf $UProject.Path) (Modules: $name)"
    }
    Say "Blueprint-only project: made the C++ module '$name' (the project builds from now on):"
    foreach ($m in $made) { Say "  $m" }
    Say "  .uproject backup: $bk"
    return $name
}

function Add-UprojectModule([string]$Path, [string]$Name) {
    # Adds a runtime module to the .uproject's Modules as text, so the rest keeps the engine's formatting and BOM.
    $text = [IO.File]::ReadAllText($Path)
    $nl = if ($text -match "`r`n") { "`r`n" } else { "`n" }
    $ind = if ($text -match '(?m)^([ \t]+)"FileVersion"') { $Matches[1] } else { "`t" }
    $i2 = $ind + $ind; $i3 = $i2 + $ind
    $obj = $i2 + '{' + $nl + $i3 + '"Name": "' + $Name + '",' + $nl + $i3 + '"Type": "Runtime",' + $nl +
           $i3 + '"LoadingPhase": "Default"' + $nl + $i2 + '}'
    $empty = [regex]::Match($text, '"Modules"\s*:\s*\[\s*\]')
    $list = [regex]::Match($text, '"Modules"\s*:\s*\[')
    $plugins = [regex]::Match($text, '(?m)^[ \t]*"Plugins"\s*:')
    if ($empty.Success) {
        $text = $text.Remove($empty.Index, $empty.Length).Insert($empty.Index, '"Modules": [' + $nl + $obj + $nl + $ind + ']')
    } elseif ($list.Success) {
        $at = $list.Index + $list.Length
        $text = $text.Insert($at, $nl + $obj + ',')
    } elseif ($plugins.Success) {
        $text = $text.Insert($plugins.Index, $ind + '"Modules": [' + $nl + $obj + $nl + $ind + '],' + $nl)
    } else {
        $end = $text.LastIndexOf('}')
        $last = $text.Substring(0, $end).TrimEnd().Length
        $text = $text.Insert($last, ',' + $nl + $ind + '"Modules": [' + $nl + $obj + $nl + $ind + ']')
    }
    $null = $text | ConvertFrom-Json   # stop with an error rather than write a broken .uproject
    Write-ProjectText $Path $text
}

function Get-NativeTarget([string]$Arg) {
    $entry = ConvertTo-BpEntry $Arg
    if ($entry.EndsWith('/')) { Fail 'convert works on one Blueprint at a time, not a folder.' }
    if (-not (Test-BpEntryExists $entry)) { Fail "No asset at $entry" }
    $name = Split-Path -Leaf $entry
    return [pscustomobject]@{ Entry = $entry; Name = $name
                              Export = Join-Path $BpDir ($entry.TrimStart('/') + '/' + $name + '.json')
                              Asset = Join-Path $Project ('Content' + $entry.Substring(5).Replace('/', '\') + '.uasset')
                              Map = Join-Path $NativeDir "$name.native.json" }
}

function Update-NativeExport($Target) {
    $tracked = @(Get-BpTracked)
    if ($tracked -notcontains $Target.Entry) { Set-BpTracked ($tracked + $Target.Entry); Say "tracking: $($Target.Entry)" }
    Invoke-BpExport
    if (-not (Test-Path $Target.Export)) { Fail "The export of $($Target.Entry) is missing: $($Target.Export)" }
}

# convert verify --last: the options of the previous check of this Blueprint (its scenario.json), for the options not
# given on this command line. Without a previous check the defaults apply.
function Use-LastScenario($Target) {
    $file = Join-Path $NativeDir "behaviour\$($Target.Name)\scenario.json"
    if (-not (Test-Path $file)) { Say "convert verify --last: no earlier check of $($Target.Name); using the defaults."; return }
    $s = Get-Content -Raw -Encoding UTF8 $file | ConvertFrom-Json
    $add = @()
    $has = { param($k) $Rest -contains $k }
    if (-not (& $has '--frames') -and $s.frames) { $add += @('--frames', "$($s.frames)") }
    if (-not (& $has '--record-every') -and $s.recordEvery) { $add += @('--record-every', "$($s.recordEvery)") }
    if (-not (& $has '--no-probe') -and $s.probe -eq 'none') { $add += '--no-probe' }
    $o = @($s.probeOffset)
    if (-not (& $has '--probe-offset') -and $o.Count -eq 3 -and ($o[0] -ne 0 -or $o[1] -ne 0 -or $o[2] -ne 0)) { $add += @('--probe-offset', "$($o[0]):$($o[1]):$($o[2])") }
    if (-not (& $has '--pawn') -and $s.pawn) { $add += @('--pawn', "$($s.pawn)") }
    if (-not (& $has '--blackboard') -and $s.blackboard) { $add += @('--blackboard', (@($s.blackboard) -join ',')) }
    if (-not (& $has '--bt-node')) { foreach ($b in @($s.btNodes)) { if ($b) { $add += @('--bt-node', "$b") } } }
    $net = [bool]$s.net
    if (-not (& $has '--call')) {
        foreach ($c in @($s.calls)) {
            if (-not $c) { continue }
            $side = if ($c.side) { $net = $true; "$($c.side):" } else { '' }
            $add += @('--call', ((@("$side$($c.function)", "$($c.frame)") + @($c.args | Where-Object { $_ -ne $null })) -join '@'))
        }
    }
    if ($net -and -not (& $has '--net')) { $add += '--net' }
    $script:Rest = @($Rest) + $add
    Say "convert verify --last: $(if ($add.Count) { $add -join ' ' } else { 'the defaults (as last time)' })"
}

function Invoke-NativeRebase($Target, $UProject) {
    if (-not (Test-Path $Target.Map)) { Fail "Generate first: __dwookit.bat convert generate $($Target.Entry)" }
    $engine = Resolve-Engine $UProject.Json.EngineAssociation
    Assert-ModulesBuilt $UProject
    $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
    $backup = Join-Path $NativeDir "backup\$stamp"
    New-Item -ItemType Directory -Force $backup | Out-Null
    Copy-Item $Target.Asset (Join-Path $backup (Split-Path -Leaf $Target.Asset)) -Force
    [IO.File]::WriteAllText((Join-Path $NativeDir "$($Target.Name).last-backup.txt"), $backup, $Utf8)
    $report = Join-Path $NativeDir "$($Target.Name).rebase.json"
    Remove-Item -Force (Join-Path $NativeDir "$($Target.Name).restored.json") -ErrorAction SilentlyContinue
    Remove-Item -Force $report -ErrorAction SilentlyContinue
    $flags = @()
    if ($Rest -contains '--dry-run') { $flags += '-ConvertDryRun' }
    if ($Rest -contains '--force') { $flags += '-ConvertForce' }
    $logDir = Join-Path $DataDir 'logs'
    New-Item -ItemType Directory -Force $logDir | Out-Null
    $log = Join-Path $logDir "native-rebase-$($Target.Name).log"
    Say "convert rebase: $($Target.Entry) (backup $backup)"
    & cmd /c "`"$($engine.Cmd)`" `"$($UProject.Path)`" -run=DwoConvert -EnablePlugins=DwoConvert -ConvertRebase=`"$($Target.Map)`" -ConvertRebaseReport=`"$report`" $($flags -join ' ') -unattended -nullrhi -nosplash -nopause -NoSound -stdout -FullStdOutLogOutput > `"$log`" 2>&1"
    if (-not (Test-Path $report)) { Fail "The rebase wrote no report (see $log). The Blueprint was not saved." }
    $r = Get-Content -Raw -Encoding UTF8 $report | ConvertFrom-Json
    foreach ($s_ in @($r.steps)) { Write-Host "  $s_" }
    foreach ($p_ in @($r.problems)) { if ($p_) { Write-Host "  [problem] $p_" -ForegroundColor Yellow } }
    $diffs = @($r.diffs)
    foreach ($d in ($diffs | Select-Object -First 20)) { if ($d) { Write-Host "  [differs] $($d.scope) $($d.property): $($d.before) -> $($d.after)" -ForegroundColor Yellow } }
    if ($diffs.Count -gt 20) { Write-Host "  ... $($diffs.Count - 20) more in $report" }
    if ($r.ok -and $r.saved) { Say "convert rebase: $($Target.Name) now derives from $($r.class). Backup: $backup"; return }
    if ($r.ok -and $r.dryRun) { Say 'convert rebase: dry run passed; nothing was saved. Run it again without --dry-run.'; return }
    # not saved: the file on disk is the original; put the backup back anyway in case a save happened half-way
    Copy-Item (Join-Path $backup (Split-Path -Leaf $Target.Asset)) $Target.Asset -Force
    Fail "convert rebase failed; the Blueprint is unchanged (report: $report)."
}

# A behaviour run with a time limit: something that waits for a person (a dialog, a Blueprint breakpoint the
# project still has) must not leave the command waiting forever. convert.timeoutMinutes in config.json, default 20.
function Invoke-TimedEditorRun([string]$CommandLine, [string]$Log) {
    $minutes = 20
    $cfg = Get-Config
    if ($cfg -and $cfg.convert -and $cfg.convert.timeoutMinutes) { $minutes = [int]$cfg.convert.timeoutMinutes }
    $p = Start-Process -FilePath $env:ComSpec -ArgumentList @('/d', '/s', '/c', "`"$CommandLine > `"$Log`" 2>&1`"") -WindowStyle Hidden -PassThru
    if ($p.WaitForExit($minutes * 60 * 1000)) { return $true }
    & taskkill /PID $p.Id /T /F 2>$null | Out-Null
    Say "convert verify: stopped the editor after $minutes minute(s) without a result. Something waited for a person: a dialog, or a Blueprint breakpoint in the map it plays (see $Log). The limit is convert.timeoutMinutes in __dwookit\config.json."
    return $false
}

function Invoke-BehaviourRun($UProject, $Engine, [string]$Scenario, [string]$Out, [string]$Log) {
    Remove-Item -Force $Out -ErrorAction SilentlyContinue
    $null = Invoke-TimedEditorRun "`"$($Engine.Cmd)`" `"$($UProject.Path)`" -run=DwoConvert -EnablePlugins=DwoConvert -ConvertBehave=`"$Scenario`" -ConvertBehaveOut=`"$Out`" -unattended -nullrhi -nosplash -nopause -NoSound -stdout -FullStdOutLogOutput" $Log
    if (-not (Test-Path $Out)) { return $false }
    return $true
}

function Invoke-NetRun($UProject, $Engine, [string]$Scenario, [string]$Out, [string]$Log) {
    # the network check needs PIE, so the editor itself (no window, null RHI) runs it as an automation test
    Remove-Item -Force $Out -ErrorAction SilentlyContinue
    $editor = Join-Path (Split-Path -Parent $Engine.Cmd) 'UnrealEditor.exe'
    $null = Invoke-TimedEditorRun "`"$editor`" `"$($UProject.Path)`" -EnablePlugins=DwoConvert -ConvertNetScenario=`"$Scenario`" -ConvertNetOut=`"$Out`" -ExecCmds=`"Automation RunTests DwoConvert.NetCheck`" -TestExit=`"Automation Test Queue Empty`" -unattended -nullrhi -nosplash -NoSound -stdout -FullStdOutLogOutput" $Log
    return (Test-Path $Out)
}

function Invoke-NativeVerify($Target, $UProject) {
    $last = Join-Path $NativeDir "$($Target.Name).last-backup.txt"
    $rb = Join-Path $NativeDir "$($Target.Name).rebase.json"
    if (-not (Test-Path $last) -or -not (Test-Path $rb)) { Fail "Rebase it first: __dwookit.bat convert rebase $($Target.Entry)" }
    $r = Get-Content -Raw -Encoding UTF8 $rb | ConvertFrom-Json
    if (-not $r.saved) { Fail "The last rebase of $($Target.Name) was not saved; nothing to compare." }
    $original = Join-Path ((Get-Content -Raw $last).Trim()) (Split-Path -Leaf $Target.Asset)
    if (-not (Test-Path $original)) { Fail "The pre-migration backup is missing: $original" }
    $engine = Resolve-Engine $UProject.Json.EngineAssociation
    Assert-ModulesBuilt $UProject
    if ($Rest -contains '--last') { Use-LastScenario $Target }
    $frames = [int](Get-NativeArg '--frames' '90')
    $dir = Join-Path $NativeDir "behaviour\$($Target.Name)"
    New-Item -ItemType Directory -Force $dir | Out-Null
    $scenario = Join-Path $dir 'scenario.json'
    $j = Get-Content -Raw -Encoding UTF8 $Target.Map | ConvertFrom-Json
    $doc = [ordered]@{ blueprint = $j.blueprint; frames = $frames; dt = 0.0333333; recordEvery = 10
                       probe = $(if ($Rest -contains '--no-probe') { 'none' } else { 'character' }); probeFrame = 20; probeOffset = @(0, 0, 0)
                       calls = @(); net = ($Rest -contains '--net') }
    $pawn = Get-NativeArg '--pawn'
    if ($pawn) { $doc.pawn = $pawn }
    $board = Get-NativeArg '--blackboard'
    if ($board) { $doc.blackboard = @($board -split ',' | ForEach-Object { $_.Trim() } | Where-Object { $_ }) }
    $others = @()
    for ($i = 0; $i -lt @($Rest).Count - 1; $i++) { if ($Rest[$i] -eq '--bt-node') { $others += (Get-NativeTarget "$($Rest[$i + 1])").Entry } }
    if ($others.Count) { $doc.btNodes = $others }
    $every = Get-NativeArg '--record-every'
    if ($every) {
        if ($every -notmatch '^\d+$' -or [int]$every -lt 1) { Fail "--record-every takes a frame count, for example --record-every 1" }
        $doc.recordEvery = [int]$every
    }
    $offset = Get-NativeArg '--probe-offset'
    if ($offset) {
        $o = @($offset -split '[,:]' | ForEach-Object { [double]$_ })
        if ($o.Count -ne 3) { Fail "--probe-offset takes X:Y:Z, for example --probe-offset 0:200:50" }
        $doc.probeOffset = $o
    }
    for ($i = 0; $i -lt @($Rest).Count - 1; $i++) {
        if ($Rest[$i] -ne '--call') { continue }
        $c = @("$($Rest[$i + 1])" -split '@')
        if ($c.Count -lt 2 -or $c[1] -notmatch '^\d+$') { Fail "--call takes Function@Frame[@Arg...], for example --call SetLifePercentage@5@0.35" }
        $call = [ordered]@{ function = $c[0]; frame = [int]$c[1]; args = @($c | Select-Object -Skip 2) }
        if ($c[0] -match '^(client|server):(.+)$') { $call.side = $Matches[1]; $call.function = $Matches[2] }   # --net: which copy calls it
        $doc.calls += $call
    }
    Write-Json $scenario $doc
    $logDir = Join-Path $DataDir 'logs'
    New-Item -ItemType Directory -Force $logDir | Out-Null
    $what = switch ("$($j.kind)") { 'widget' { 'widget created and ticked' } 'anim' { 'on a Character launched at frame 20' } 'object' { 'in a behavior tree run by an AI (a behavior tree node)' } default { "probe $($doc.probe)" } }
    Say "convert verify: $($Target.Name), $frames frames, $what$(if ($doc.calls.Count) { ", $($doc.calls.Count) call(s)" })"
    $after = Join-Path $dir 'after.json'
    $before = Join-Path $dir 'before.json'
    $net = $Rest -contains '--net'
    if ($net) { $what = 'listen server + 1 client (PIE in the editor, a few minutes)' }
    $run = { param($out, $log) if ($net) { Invoke-NetRun $UProject $engine $scenario $out $log } else { Invoke-BehaviourRun $UProject $engine $scenario $out $log } }
    if ($net) { Say "convert verify: network check, $what" }
    if (-not (& $run $after (Join-Path $logDir "native-verify-after-$($Target.Name).log"))) { Fail "The migrated run wrote no trace (see $logDir)." }
    # the original: its backup in place of the migrated asset for one run, then the migrated asset back no matter what
    $keep = Join-Path $dir 'migrated.uasset'
    Copy-Item $Target.Asset $keep -Force
    # a network run depends on when frames and messages land: the original runs twice, and what differs between its
    # two runs is timing, not code (the comparison allows twice that gap)
    $again = Join-Path $dir 'before-again.json'
    Remove-Item -Force $again -ErrorAction SilentlyContinue
    try {
        Copy-Item $original $Target.Asset -Force
        $ok = & $run $before (Join-Path $logDir "native-verify-before-$($Target.Name).log")
        if ($ok -and $net -and $Rest -notcontains '--once') {
            Say 'convert verify: the original once more, to tell timing from code'
            $null = & $run $again (Join-Path $logDir "native-verify-again-$($Target.Name).log")
        }
    } finally {
        Copy-Item $keep $Target.Asset -Force
        Remove-Item -Force $keep -ErrorAction SilentlyContinue
    }
    if (-not $ok) { Fail "The original run wrote no trace (see $logDir)." }
    $cmp = @('compare', $before, $after, '--map', $Target.Map, '--out', (Join-Path $NativeDir "$($Target.Name).behaviour"))
    if (Test-Path $again) { $cmp += @('--again', $again) }
    & python (Join-Path $SystemDir 'tools\convert_native.py') @cmp
    $code = $LASTEXITCODE
    Say "  report: $(Join-Path $NativeDir "$($Target.Name).behaviour.md")"
    if ($code -ne 0) { exit 1 }
}

# ---------------------------------------------------------------- editor-task
# A dwookit tool's editor menu (DwoConvert's "C++로 전환") writes __dwookit\data\editor-task.json and starts
# 'editor-task <file>' in its own console before it closes the editor: wait for that editor to exit, run the steps
# (dwookit commands, stop at the first that fails), write editor-task.result.json (dwookit.editor-task-result/1,
# shown by the editor on its next start) and open the editor again.
function Invoke-EditorTask {
    if (-not $Rest.Count -or -not (Test-Path $Rest[0])) { Fail 'Usage: __dwookit.bat editor-task <editor-task.json> (written by a dwookit editor menu)' }
    $file = (Resolve-Path $Rest[0]).Path
    $t = Get-Content -Raw -Encoding UTF8 $file | ConvertFrom-Json
    $resultFile = Join-Path (Split-Path -Parent $file) 'editor-task.result.json'
    $logDir = Join-Path $DataDir 'logs'
    New-Item -ItemType Directory -Force $logDir | Out-Null
    $log = Join-Path $logDir "editor-task-$(Get-Date -Format 'yyyyMMdd-HHmmss').log"
    $bat = Join-Path $Project '__dwookit.bat'
    $steps = @()
    $ok = $true
    $failed = ''
    $failedNames = @()
    # several Blueprints converted from the Content Browser are independent: one that is not converted leaves the
    # project as it was (convert run removes its code), so the others still run and each result is reported
    $runs = @(@($t.steps) | Where-Object { @($_).Count -ge 3 -and "$(@($_)[0])" -eq 'convert' -and "$(@($_)[1])" -eq 'run' })
    $independent = $runs.Count -gt 1 -and $runs.Count -eq @($t.steps).Count
    Say "editor-task: $($t.title)"
    Say 'editor-task: started from the Unreal Editor menu. Leave this window open: it runs the steps once the editor has closed, then opens the editor again.'
    if ($t.editorPid) {
        $p = Get-Process -Id ([int]$t.editorPid) -ErrorAction SilentlyContinue
        if ($p) {
            Say 'editor-task: waiting for the Unreal Editor to close...'
            if (-not $p.WaitForExit(15 * 60 * 1000)) { $ok = $false; $failed = 'the editor did not close within 15 minutes' }
            Start-Sleep -Seconds 2   # let it release the files it had open
        }
    }
    if ($ok) {
        foreach ($step in @($t.steps)) {
            $args_ = @($step | ForEach-Object { "$_" })
            $line = $args_ -join ' '
            Say "editor-task: > __dwookit.bat $line"
            Add-Content -Path $log -Value "> __dwookit.bat $line" -Encoding utf8
            $sw = [Diagnostics.Stopwatch]::StartNew()
            # cmd merges the step's error output into its output: in PowerShell a native command's stderr line is an
            # error record, and with this script's 'Stop' preference the first one (a Python traceback) ended the
            # whole task without a result or reopening the editor. Shown here and kept in the log line by line
            # (UTF-8; Tee-Object -Append would write UTF-16).
            $quoted = ($args_ | ForEach-Object { if ($_ -match '[\s&|<>^]') { '"' + $_ + '"' } else { $_ } }) -join ' '
            $stepStart = (Get-Date).ToUniversalTime()
            $stepError = ''
            try {
                & cmd /c "`"$bat`" $quoted 2>&1" | ForEach-Object {
                    $l = "$_"; Write-Host $l; Add-Content -Path $log -Value $l -Encoding utf8
                    if ($l -match 'ERROR:\s*(.+)$') { $stepError = $Matches[1].Trim() }
                }
                $code = $LASTEXITCODE
            } catch {
                $code = -1
                Add-Content -Path $log -Value "editor-task: $($_.Exception.Message)" -Encoding utf8
            }
            $record = [ordered]@{ command = $line; exitCode = $code; seconds = [math]::Round($sw.Elapsed.TotalSeconds, 1) }
            if ($args_.Count -ge 3 -and $args_[0] -eq 'convert' -and $args_[1] -eq 'run') {
                # how that Blueprint's run ended (run.json), for the editor's notification and the combined report
                $name = if ($args_[2] -match '([^/]+?)(\.[^/.]+)?$') { $Matches[1] } else { $args_[2] }
                $runFile = Join-Path $NativeDir "$name.run.json"
                # this run's, not one left by an earlier run (a step that failed before convert run wrote it)
                $fresh = (Test-Path $runFile) -and (Get-Item $runFile).LastWriteTimeUtc -ge $stepStart.AddSeconds(-2)
                $run = if ($fresh) { try { Get-Content -Raw -Encoding UTF8 $runFile | ConvertFrom-Json } catch { $null } } else { $null }
                $record.blueprint = $name
                $record.converted = [bool]($run -and $run.converted -and $code -eq 0)
                $record.summary = if ($run) { "$($run.summary)" } elseif ($stepError) { "전환하지 못했습니다: $stepError" } else { '' }
                $record.report = if ($run -and (Test-Path (Join-Path $NativeDir "$name.run.md"))) { Join-Path $NativeDir "$name.run.md" } else { '' }
            }
            $steps += $record
            if ($code -ne 0) {
                $ok = $false
                $failedNames += $(if ($record.blueprint) { $record.blueprint } else { $line })
                $failed = $failedNames -join ', '
                if (-not $independent) { break }
            }
        }
    }
    $summary = ''
    $report = "$($t.report)"
    $runSteps = @($steps | Where-Object { $_.blueprint })
    if ($runSteps.Count -eq 1) { $summary = "$($runSteps[0].summary)" }
    elseif ($runSteps.Count -gt 1) {
        $done = @($runSteps | Where-Object { $_.converted }).Count
        $summary = "블루프린트 $($runSteps.Count)개 중 $($done)개를 C++로 전환했습니다." + $(if ($failedNames.Count) { " 전환하지 못함: $($failedNames -join ', ')." } else { '' })
        # one report for all of them: each Blueprint's line, and its own report
        $md = @("# $($t.title)", '', $summary, '', '| 블루프린트 | 결과 | 보고서 |', '|---|---|---|')
        foreach ($s in $runSteps) {
            $cell = ("$($s.summary)" -replace '\|', '/') -replace '\r?\n', ' '
            $leaf = if ($s.report) { '`' + (Split-Path -Leaf $s.report) + '`' } else { '-' }
            $md += "| $($s.blueprint) | $cell | $leaf |"
        }
        $report = Join-Path $NativeDir 'editor-task.runs.md'
        New-Item -ItemType Directory -Force $NativeDir | Out-Null
        [IO.File]::WriteAllText($report, ($md -join "`n") + "`n", $Utf8)
    }
    Write-Json $resultFile ([ordered]@{
        schema = 'dwookit.editor-task-result/1'; title = "$($t.title)"; ok = $ok; failedStep = $failed; summary = $summary
        steps = $steps; log = $log; report = $report; finishedUtc = (Get-Date).ToUniversalTime().ToString('o')
    })
    Remove-Item -Force $file -ErrorAction SilentlyContinue
    Say "editor-task: $(if ($ok) { 'done' } else { "failed: $failed" }) (log $log)"
    if ($t.editor -and (Test-Path "$($t.editor)") -and $t.project -and $Rest -notcontains '--no-reopen') {
        Say 'editor-task: opening the Unreal Editor again.'
        $null = Start-Detached "$($t.editor)" "`"$($t.project)`""
    }
    if (-not $ok) { Start-Sleep -Seconds 5; exit 1 }
}

# ---------------------------------------------------------------- convert: where the class goes, its names, convert run
# The settings of one Blueprint's class (like an IDE's "new C++ class" dialog), kept in native\<Name>.options.json and
# used again by the next generate or run: --module M, --dir <folder in the module, or a full path in it>, --split
# (header in <Module>\Public\<dir>, .cpp in <Module>\Private\<dir>) or --no-split, --class-name, --file-name.

function Get-ConvertModules($UProject) {
    # The project's runtime modules with a Build.cs, and whether each keeps its code in Public and Private folders.
    $list = @()
    foreach ($m in @($UProject.Json.Modules)) {
        if (-not $m -or "$($m.Type)" -notlike 'Runtime*') { continue }
        $dir = Join-Path $Project "Source\$($m.Name)"
        if (-not (Test-Path (Join-Path $dir "$($m.Name).Build.cs"))) { continue }
        # keeps its code in Public and Private: both folders, and no code of its own beside the Build.cs
        $rootCode = @(Get-ChildItem $dir -File -ErrorAction SilentlyContinue | Where-Object { $_.Extension -in @('.h', '.cpp') })
        $list += [pscustomobject]@{ name = "$($m.Name)"; dir = $dir
                                    publicPrivate = ((Test-Path (Join-Path $dir 'Public')) -and (Test-Path (Join-Path $dir 'Private')) -and -not $rootCode.Count) }
    }
    return $list
}

function Test-CppName([string]$Name, [string]$What) {
    if ($Name -and $Name -notmatch '^[A-Za-z_][A-Za-z0-9_]*$') { Fail "$What '$Name' is not a C++ name (letters, digits, _; not starting with a digit)." }
}

function Resolve-ConvertLayout($UProject, $Target, [switch]$Planning) {
    $file = Join-Path $NativeDir "$($Target.Name).options.json"
    $saved = if (Test-Path $file) { Get-Content -Raw -Encoding UTF8 $file | ConvertFrom-Json } else { $null }
    $pick = { param($flag, $key) $v = Get-NativeArg $flag; if ($v) { $v } elseif ($saved -and $saved.$key) { "$($saved.$key)" } else { '' } }
    $module = & $pick '--module' 'module'
    $dir = & $pick '--dir' 'dir'
    $class = & $pick '--class-name' 'className'
    $fileName = & $pick '--file-name' 'fileName'
    # a module picked now that differs from the saved one: its own layout, not the old module's split
    $otherModule = (Get-NativeArg '--module') -and $saved -and "$($saved.module)" -and "$($saved.module)" -ne (Get-NativeArg '--module')
    $flagSplit = if ($Rest -contains '--split') { $true } elseif ($Rest -contains '--no-split') { $false } else { $null }
    $split = if ($null -ne $flagSplit) { $flagSplit } elseif ($saved -and $null -ne $saved.split -and -not $otherModule) { [bool]$saved.split } else { $null }
    if ($dir -and [IO.Path]::IsPathRooted($dir)) {
        # a folder picked on disk: it names the module, and Public or Private in it the split layout
        $full = [IO.Path]::GetFullPath($dir).TrimEnd('\')
        $src = [IO.Path]::GetFullPath((Join-Path $Project 'Source')).TrimEnd('\') + '\'
        if (-not $full.StartsWith($src, [StringComparison]::OrdinalIgnoreCase)) { Fail "Pick a folder inside a C++ module of this project (Source\<Module>\...): $dir" }
        $parts = @($full.Substring($src.Length).Split('\') | Where-Object { $_ })
        $module = $parts[0]
        $parts = @($parts | Select-Object -Skip 1)
        # the folder says the layout, not the saved settings: Public or Private in it splits; the module folder itself
        # takes the module's own layout (below); --split / --no-split still win
        if ($parts.Count -and $parts[0] -in @('Public', 'Private')) { $split = $true; $parts = @($parts | Select-Object -Skip 1) }
        elseif ($null -ne $flagSplit) { $split = $flagSplit }
        elseif ($parts.Count) { $split = $false }
        else { $split = $null }
        $dir = if ($parts.Count) { $parts -join '/' } else { '.' }
    }
    $dir = ($dir -replace '\\', '/').Trim('/')
    if ($dir -match '(^|/)\.\.(/|$)' -or $dir -match ':') { Fail "--dir is a folder inside the module, without '..': $dir" }
    $modules = @(Get-ConvertModules $UProject)
    if (-not $module) { $module = if ($modules.Count -or -not $Planning) { Get-GameModule $UProject $Target -Planning:$Planning } else { $UProject.Name } }
    $info = $modules | Where-Object { $_.name -eq $module } | Select-Object -First 1
    if (-not $info -and $modules.Count) { Fail "No runtime C++ module '$module' in this project (Source\$module\$module.Build.cs). Modules: $(($modules | ForEach-Object { $_.name }) -join ', ')" }
    if ($null -eq $split) { $split = [bool]($info -and $info.publicPrivate) }   # like the module's own code
    if ($split -and $dir -match '^(Public|Private)(/|$)') { $dir = ($dir -replace '^(Public|Private)/?', '') }
    if (-not $dir) { $dir = "DwoNative/$($Target.Name)" }
    Test-CppName $class 'The class name'
    Test-CppName $fileName 'The file name'
    $root = Join-Path $Project "Source\$module"
    $sub = if ($dir -eq '.') { '' } else { $dir.Replace('/', '\') }
    $hdir = if ($split) { Join-Path (Join-Path $root 'Public') $sub } else { Join-Path $root $sub }
    $sdir = if ($split) { Join-Path (Join-Path $root 'Private') $sub } else { Join-Path $root $sub }
    return [pscustomobject]@{ Module = $module; Dir = $dir; Split = [bool]$split; ClassName = $class; FileName = $fileName
                              HeaderDir = $hdir.TrimEnd('\'); SourceDir = $sdir.TrimEnd('\'); Modules = $modules }
}

function Save-ConvertOptions($Target, $Layout) {
    Write-Json (Join-Path $NativeDir "$($Target.Name).options.json") ([ordered]@{
        schema = 'dwoconvert.options/1'; module = $Layout.Module; dir = $Layout.Dir; split = $Layout.Split
        className = $Layout.ClassName; fileName = $Layout.FileName })
}

function Get-ConvertNames($Target) {
    # the class and file names generate picks by default (convert_native.py names)
    if (-not (Test-Path $Target.Export)) { return $null }
    $out = & python (Join-Path $SystemDir 'tools\convert_native.py') names $Target.Export 2>$null
    if ($LASTEXITCODE -ne 0) { return $null }
    try { return ($out -join "`n") | ConvertFrom-Json } catch { return $null }
}

function Get-GeneratedFiles($Map) {
    # header and .cpp of an earlier generate (native.json); older ones did not record them: Source\<Module>\DwoNative\<Name>
    if (-not (Test-Path $Map)) { return @() }
    $j = Get-Content -Raw -Encoding UTF8 $Map | ConvertFrom-Json
    if ($j.header -and $j.source) { return @((Join-Path $Project $j.header), (Join-Path $Project $j.source)) }
    $dir = Join-Path $Project "Source\$($j.module)\DwoNative\$($j.name)"
    return @((Join-Path $dir "$("$($j.class)".Substring(1)).h"), (Join-Path $dir "$("$($j.class)".Substring(1)).cpp"))
}

function Test-GeneratedByUs([string]$File) {
    if (-not (Test-Path $File)) { return $false }
    return ((Get-Content -TotalCount 1 -Encoding UTF8 $File) -like '// Generated by dwookit native migration*')
}

function Invoke-NativeGenerate($Target, $UProject, [string[]]$Keep = @()) {
    $layout = Resolve-ConvertLayout $UProject $Target
    $names = Get-ConvertNames $Target
    $cls = if ($layout.ClassName) { $layout.ClassName } elseif ($names) { "$($names.className)" } else { '' }
    if ($cls -and $names -and -not ($cls[0] -ceq "$($names.prefix)" -and $cls.Length -gt 1 -and [char]::IsUpper($cls[1]))) {
        $cls = "$($names.prefix)" + $cls.Substring(0, 1).ToUpper() + $cls.Substring(1)   # the prefix UHT wants: A actors, U objects
    }
    $fileName = if ($layout.FileName) { $layout.FileName } elseif ($cls) { $cls.Substring(1) } else { '' }
    $header = Join-Path $layout.HeaderDir "$fileName.h"
    $source = Join-Path $layout.SourceDir "$fileName.cpp"
    # files there that dwookit did not write are someone's code: never overwritten
    foreach ($f in @($header, $source)) {
        if ((Test-Path $f) -and -not (Test-GeneratedByUs $f)) { Fail "$f already exists and is not a file dwookit generated. Pick another file name or folder." }
    }
    # a class of that name elsewhere in the project would not build (UHT: one class, one name)
    if ($cls) {
        $pattern = "^\s*(class|struct)\s+(\w+_API\s+)?$cls\b\s*(:|\{|$)"
        $clash = Get-ChildItem (Join-Path $Project 'Source') -Recurse -Include '*.h' -File -ErrorAction SilentlyContinue |
                 Where-Object { $_.FullName -ne $header -and -not (Test-GeneratedByUs $_.FullName) } |
                 Select-String -Pattern $pattern -List | Select-Object -First 1
        if ($clash) { Fail "The class name $cls is already used in $($clash.Path). Pick another class name." }
    }
    if ($layout.ClassName) { $layout.ClassName = $cls }   # saved as it is used: with its prefix
    Save-ConvertOptions $Target $layout
    $old = @(Get-GeneratedFiles $Target.Map)
    $generated = @(Get-ChildItem $NativeDir -Filter '*.native.json' -ErrorAction SilentlyContinue | ForEach-Object {
        try { "$((Get-Content -Raw -Encoding UTF8 $_.FullName | ConvertFrom-Json).class)" } catch { '' } } | Where-Object { $_ })
    $py = Join-Path $SystemDir 'tools\convert_native.py'
    $pyArgs = @($py, 'generate', $Target.Export, '--module', $layout.Module, '--out', $layout.SourceDir, '--header-dir', $layout.HeaderDir)
    if ($cls) { $pyArgs += @('--class-name', $cls) }
    if ($fileName) { $pyArgs += @('--file-name', $fileName) }
    if ($generated.Count) { $pyArgs += @('--generated', ($generated -join ',')) }
    if ($Keep.Count) { $pyArgs += @('--keep', ($Keep -join ',')) }
    & python @pyArgs
    if ($LASTEXITCODE -ne 0) { Fail 'convert generate failed (see above).' }
    # moved or renamed since the last generate: the old files go (only files dwookit generated), once the new ones are there
    foreach ($f in $old) {
        if (-not $f -or $f -eq $header -or $f -eq $source -or -not (Test-GeneratedByUs $f)) { continue }
        Remove-Item -Force $f -ErrorAction SilentlyContinue
        Say "convert generate: removed the earlier $f"
        $d = Split-Path -Parent $f
        if ($d -eq $layout.SourceDir -or $d -eq $layout.HeaderDir) { continue }
        foreach ($x in @('DwoNativeLiterals.h', "$($Target.Name).native.json", "$($Target.Name).native.md")) {
            $p = Join-Path $d $x
            if ((Test-Path $p) -and ($x -ne 'DwoNativeLiterals.h' -or (Get-Content -Raw $p) -match 'forwards|one folder up|shared copy')) { Remove-Item -Force $p -ErrorAction SilentlyContinue }
        }
        # the folders left empty, up to the module (a folder in use stays)
        $moduleDir = Join-Path $Project "Source\$($layout.Module)"
        while ($d -and $d.Length -gt $moduleDir.Length -and $d.StartsWith((Join-Path $Project 'Source'), [StringComparison]::OrdinalIgnoreCase)) {
            if (Get-ChildItem $d -Force -ErrorAction SilentlyContinue) { break }
            try { Remove-Item -Force $d -ErrorAction Stop } catch { break }
            $d = Split-Path -Parent $d
        }
    }
    Copy-Item (Join-Path $layout.SourceDir "$($Target.Name).native.json") $Target.Map -Force
    $j = Get-Content -Raw -Encoding UTF8 $Target.Map | ConvertFrom-Json
    $mods = @($j.modules | Where-Object { $_ })
    if ($mods.Count) {
        $buildCs = Join-Path $Project "Source\$($layout.Module)\$($layout.Module).Build.cs"
        $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
        $bk = Join-Path $NativeDir "backup\$stamp"
        New-Item -ItemType Directory -Force $bk | Out-Null
        Copy-Item $buildCs (Join-Path $bk "$($layout.Module).Build.cs") -Force
        & python $py modules $buildCs ($mods -join ',')
    }
    Say "convert generate: $($j.class) -> $header$(if ($layout.Split) { " + $source" })"
    Say "  report: $(Join-Path $Project $j.report)"
    return $j
}

function Invoke-ConvertOptions($Target, $UProject) {
    # convert options <bp> [--module ...] [--json]: the settings, saved when any is given; --json for the windows
    $layout = Resolve-ConvertLayout $UProject $Target -Planning
    $given = @('--module', '--dir', '--class-name', '--file-name', '--split', '--no-split') | Where-Object { $Rest -contains $_ }
    if ($given) { Save-ConvertOptions $Target $layout }
    $names = Get-ConvertNames $Target
    $rebased = Test-NativeRebased $Target
    if ($Rest -contains '--json') {
        $o = [ordered]@{ schema = 'dwoconvert.options/1'; blueprint = $Target.Entry; module = $layout.Module; dir = $layout.Dir
                         split = $layout.Split; className = $layout.ClassName; fileName = $layout.FileName
                         prefix = $(if ($names) { "$($names.prefix)" } else { '' }); defaultClassName = $(if ($names) { "$($names.className)" } else { '' })
                         defaultDir = "DwoNative/$($Target.Name)"; rebased = $rebased
                         parent = $(Get-ConvertLinkProblem $Target '')
                         modules = @($layout.Modules | ForEach-Object { [ordered]@{ name = $_.name; publicPrivate = $_.publicPrivate } }) }
        [Console]::OutputEncoding = $Utf8
        Write-Output ($o | ConvertTo-Json -Depth 5 -Compress)
        return
    }
    $cls = if ($layout.ClassName) { $layout.ClassName } elseif ($names) { "$($names.className)" } else { '(default)' }
    $fn = if ($layout.FileName) { $layout.FileName } elseif ($cls -ne '(default)') { $cls.Substring(1) } else { '(class name)' }
    Say "convert options: $($Target.Name)$(if ($given) { ' (saved)' })"
    Write-Host "  class   $cls"
    Write-Host "  module  $($layout.Module)"
    Write-Host "  header  $(Join-Path $layout.HeaderDir "$fn.h")"
    Write-Host "  source  $(Join-Path $layout.SourceDir "$fn.cpp")"
    $l = Get-ConvertLinkProblem $Target $layout.Module
    if ($l) { Write-Host "  problem $($l.problem)" -ForegroundColor Yellow }
}

function Test-NativeRebased($Target) {
    $rb = Join-Path $NativeDir "$($Target.Name).rebase.json"
    if (-not (Test-Path $rb)) { return $false }
    try { return [bool]((Get-Content -Raw -Encoding UTF8 $rb | ConvertFrom-Json).saved) } catch { return $false }
}

function Restore-NativeBackup($Target) {
    # the Blueprint as it was before the last rebase (the backup rebase made); false when there is none
    $last = Join-Path $NativeDir "$($Target.Name).last-backup.txt"
    if (-not (Test-Path $last)) { return $false }
    $file = Join-Path ((Get-Content -Raw $last).Trim()) (Split-Path -Leaf $Target.Asset)
    if (-not (Test-Path $file)) { return $false }
    Copy-Item $file $Target.Asset -Force
    $rb = Join-Path $NativeDir "$($Target.Name).rebase.json"
    if (Test-Path $rb) { Move-Item -Force $rb (Join-Path $NativeDir "$($Target.Name).restored.json") }
    return $true
}

function Invoke-ConvertStep([string[]]$Words) {
    # one dwookit command in its own process (a failing step ends only itself), shown as it runs
    $bat = Join-Path $Project '__dwookit.bat'
    $quoted = ($Words | ForEach-Object { if ($_ -match '[\s&|<>^]') { '"' + $_ + '"' } else { $_ } }) -join ' '
    Write-Host "[dwookit] > $($Words -join ' ')" -ForegroundColor DarkGray
    & cmd /c "`"$bat`" $quoted 2>&1" | ForEach-Object { Write-Host "  $_" }
    return $LASTEXITCODE
}

# convert run <bp> [--module ... --dir ... --split --class-name ... --file-name ...] [--rounds N] [--close-editor]
# The one step the windows offer ("C++로 전환"): generate, compile, rebase and compare the behaviour; when the
# behaviour differs, put the Blueprint back, leave the parts that differed in Blueprint (convert_native.py culprits)
# and go again, up to --rounds (default 4). It ends on the round that behaved the same, or else on the one with the
# fewest differences, and writes native\<Name>.run.json/.md. A Blueprint converted before is converted again from its
# backup, unless it was changed after that conversion (those changes would be lost). --close-editor: closes the
# Unreal Editor that has the project open (it asks to save) and opens it again at the end.
function Get-ConvertLinkProblem($Target, [string]$Module) {
    # a project class without <MODULE>_API cannot be derived from in another module (convert_native.py link): the
    # parent before the conversion (native.json) for a converted Blueprint, else the export's. No module: the parent
    # itself ({module, class, exported, api, header}).
    $words = @((Join-Path $SystemDir 'tools\convert_native.py'), 'link', '--source', (Join-Path $Project 'Source'))
    if ($Module) { $words += @('--module', $Module) }
    if ((Test-NativeRebased $Target) -and (Test-Path $Target.Map)) { $words += @('--native', $Target.Map) }
    elseif (Test-Path $Target.Export) { $words += @('--export', $Target.Export) }
    else { return $null }
    $out = (@(& python @words 2>$null) -join '').Trim()
    if (-not $out) { return $null }
    try { return $out | ConvertFrom-Json } catch { return $null }
}

function Stop-NativeRun($Target, [string]$Summary, [string]$Why) {
    # convert run ends before its rounds: run.json and run.md say why (the windows show them, not the last run's)
    $runFile = Join-Path $NativeDir "$($Target.Name).run.json"
    $prev = if (Test-Path $runFile) { try { Get-Content -Raw -Encoding UTF8 $runFile | ConvertFrom-Json } catch { $null } } else { $null }
    $converted = Test-NativeRebased $Target
    Write-Json $runFile ([ordered]@{
        schema = 'dwoconvert.run/1'; blueprint = $Target.Entry; name = $Target.Name; finishedUtc = (Get-Date).ToUniversalTime().ToString('o')
        seconds = 0; converted = $converted; verdict = 'stopped'; differences = 0; nodes = 0; migrated = 0; kept = @(); rounds = @()
        summary = $Summary; class = $(if ($prev) { "$($prev.class)" }); header = $(if ($prev) { "$($prev.header)" }); source = $(if ($prev) { "$($prev.source)" })
        assetHash = $(if ($prev -and $converted) { "$($prev.assetHash)" } else { '' }) })
    [IO.File]::WriteAllText((Join-Path $NativeDir "$($Target.Name).run.md"), "# $($Target.Name): C++ 전환`n`n$Summary`n", $Utf8)
    Say "convert run: $Summary"
    Fail $Why
}

function Invoke-NativeRun($Target, $UProject) {
    $sw = [Diagnostics.Stopwatch]::StartNew()
    $maxRounds = [int](Get-NativeArg '--rounds' '4')
    $runFile = Join-Path $NativeDir "$($Target.Name).run.json"
    # the class's location and names: checked (and saved for each round's generate) before anything closes or changes
    $layout = Resolve-ConvertLayout $UProject $Target -Planning
    if (@('--module', '--dir', '--class-name', '--file-name', '--split', '--no-split') | Where-Object { $Rest -contains $_ }) { Save-ConvertOptions $Target $layout }
    $stopForLink = {
        $l = Get-ConvertLinkProblem $Target $layout.Module
        if ($l) {
            $now = if (Test-NativeRebased $Target) { '블루프린트와 C++는 그대로입니다.' } else { '블루프린트는 그대로입니다.' }
            Stop-NativeRun $Target ("C++로 전환하지 못했습니다: 부모 클래스 $($l.class)가 $($l.module) 모듈 밖으로 내보내져 있지 않아($($l.api) 없음) " +
                "$($layout.Module) 모듈의 클래스가 상속할 수 없습니다. 모듈을 $($l.module)(으)로 고르거나 $($l.header)의 $($l.class) 선언에 $($l.api)를 붙이세요. $now") $l.problem
        }
    }
    & $stopForLink          # before anything closes or changes
    # the module's Build.cs as it was: it goes back when the generated code is removed (generate adds modules to it)
    $buildCs = Join-Path $Project "Source\$($layout.Module)\$($layout.Module).Build.cs"
    $buildBefore = if (Test-Path $buildCs) { [IO.File]::ReadAllBytes($buildCs) } else { $null }
    $reopen = $null
    $open = Get-OpenEditor $UProject.Path
    if ($open) {
        if ($Rest -notcontains '--close-editor') {
            Fail 'The Unreal Editor has this project open. C++ 전환 builds the project and saves the Blueprint: close the editor, or run it from the editor''s dwookit menu (it closes and reopens the editor).'
        }
        $p = Get-Process -Id ([int]$open.ProcessId) -ErrorAction SilentlyContinue
        if ($p) {
            Say 'convert run: closing the Unreal Editor (it asks whether to save what is not saved)...'
            $reopen = @{ exe = $p.Path; project = $UProject.Path }
            $null = $p.CloseMainWindow()
            if (-not $p.WaitForExit(10 * 60 * 1000)) { Stop-NativeRun $Target 'C++로 전환하지 못했습니다: 10분 안에 언리얼 에디터가 닫히지 않았습니다. 에디터를 닫고 다시 시도하세요.' 'The Unreal Editor did not close within 10 minutes. Close it and try again.' }
            Start-Sleep -Seconds 2
        }
    }
    $wasConverted = $false
    try {
        # converted before: start again from the backup, but never over changes made after that conversion
        if (Test-NativeRebased $Target) {
            $wasConverted = $true
            $rb = Get-Item (Join-Path $NativeDir "$($Target.Name).rebase.json")
            $prev = if (Test-Path $runFile) { Get-Content -Raw -Encoding UTF8 $runFile | ConvertFrom-Json } else { $null }
            $hash = (Get-FileHash -Algorithm SHA256 $Target.Asset).Hash
            $changed = if ($prev -and $prev.assetHash) { $prev.assetHash -ne $hash } else { (Get-Item $Target.Asset).LastWriteTimeUtc -gt $rb.LastWriteTimeUtc.AddSeconds(30) }
            if ($changed) { Stop-NativeRun $Target '다시 전환하지 않았습니다: 전환한 뒤 블루프린트를 고쳤습니다. 다시 전환하면 전환 전 백업에서 시작하므로 그 변경이 사라집니다. 되돌린 뒤 다시 전환하거나 지금대로 두세요. 블루프린트와 C++는 그대로입니다.' "$($Target.Name) was changed after it was converted. Converting again starts from the backup made before that conversion, so those changes would be lost. Restore it (되돌리기) and convert again, or keep it as it is." }
            if (-not (Restore-NativeBackup $Target)) { Stop-NativeRun $Target '다시 전환하지 않았습니다: 전환 전 백업이 없습니다. 블루프린트와 C++는 그대로입니다.' "$($Target.Name) is converted but its backup is missing; it cannot be converted again." }
            Say "convert run: $($Target.Name) was converted before; starting again from its backup."
        }
        Update-NativeExport $Target
        if (-not $wasConverted) { & $stopForLink }   # the fresh export (a Blueprint not converted before)
        # a Blueprint with RPCs is compared on a listen server and a client too
        $names = Get-ConvertNames $Target
        $verify = @('convert', 'verify', $Target.Entry, '--last')
        if ($names -and $names.net) { $verify += '--net' }
        $keep = @()
        $rounds = @()
        $best = $null
        $noise = $false
        $bfile = Join-Path $NativeDir "$($Target.Name).behaviour.json"
        for ($i = 1; $i -le $maxRounds; $i++) {
            Say "convert run: round $i of at most $maxRounds$(if ($keep.Count) { ", kept in Blueprint: $($keep -join ', ')" })"
            $round = [ordered]@{ round = $i; keep = @($keep); stage = 'generate'; verdict = ''; differences = 0; nodes = 0; migrated = 0; why = '' }
            $words = @('convert', 'generate', $Target.Entry, '--no-export')
            if ($keep.Count) { $words += @('--keep', ($keep -join ',')) }
            if ((Invoke-ConvertStep $words) -ne 0) { $round.verdict = 'error'; $round.why = 'generate failed'; $rounds += $round; break }
            $map = Get-Content -Raw -Encoding UTF8 $Target.Map | ConvertFrom-Json
            $round.nodes = [int]$map.coverage.nodes; $round.migrated = [int]$map.coverage.migrated
            if ($round.migrated -eq 0) { $round.verdict = 'nothing'; $round.why = 'nothing left to move to C++'; $rounds += $round; break }
            $round.stage = 'compile'
            if ((Invoke-ConvertStep @('compile')) -ne 0) {
                $log = Get-ChildItem (Join-Path $DataDir 'runs') -Directory -Filter 'compile-*' | Sort-Object Name -Descending | Select-Object -First 1
                $log = if ($log) { Join-Path $log.FullName 'raw\compile.log' } else { '' }
                $round.verdict = 'compile-error'; $rounds += $round
                $c = & python (Join-Path $SystemDir 'tools\convert_native.py') culprits $Target.Export $Target.Map --compile-log $log --source (Join-Path $Project $map.source) | ConvertFrom-Json
                $round.why = "$($c.why)"
                if ($c.why -notlike 'the C++ did not compile*') {
                    # not inside one moved function (a link error, a missing header): the compiler's first error says why
                    # MSVC "x.cpp(12): error C2065", the linker "x.obj : error LNK2019", UHT "x.h(23): Error: ..."
                    $err = if ($log -and (Test-Path $log)) { Select-String -Path $log -Pattern '(\): (fatal )?error\b|: (fatal )?error [A-Z]+\d+)' -Encoding UTF8 | Select-Object -First 1 } else { $null }
                    if ($err) { $round.why = ($err.Line.Trim() -replace '\s+', ' ').Substring(0, [Math]::Min(240, ($err.Line.Trim() -replace '\s+', ' ').Length)) }
                }
                $add = @($c.keep | Where-Object { $_ -and $keep -notcontains $_ })
                if (-not $add.Count -or $c.why -notlike 'the C++ did not compile*') { break }
                $keep += $add
                continue
            }
            $round.stage = 'rebase'
            if ((Invoke-ConvertStep @('convert', 'rebase', $Target.Entry)) -ne 0) {
                # why: the first problem the rebase wrote (a Blueprint compile error, a value that differed ...)
                $rr = Join-Path $NativeDir "$($Target.Name).rebase.json"
                $first = if (Test-Path $rr) { @((Get-Content -Raw -Encoding UTF8 $rr | ConvertFrom-Json).problems | Where-Object { $_ })[0] } else { $null }
                $round.verdict = 'rebase-failed'; $round.why = if ($first) { "$first" } else { 'the rebase did not save the Blueprint' }
                $rounds += $round; break
            }
            $round.stage = 'verify'
            Remove-Item -Force $bfile -ErrorAction SilentlyContinue   # this round's result only
            $null = Invoke-ConvertStep $verify
            $b = if (Test-Path $bfile) { Get-Content -Raw -Encoding UTF8 $bfile | ConvertFrom-Json } else { $null }
            $round.verdict = if ($b) { "$($b.verdict)" } else { 'error' }
            $round.differences = if ($b -and $b.differences) { @($b.differences).Count } else { 0 }
            $round.stage = 'done'
            $rounds += $round
            if ($round.verdict -eq 'same') { $best = $round; break }
            # leaving parts in Blueprint did not lower the differences: they do not come from the moved code (counts
            # that depend on when a frame or a network message lands): stop, and keep the round that moved the most
            if ($best -and $best.verdict -eq 'different' -and $round.verdict -eq 'different' -and $round.differences -ge $best.differences) {
                $round.why = 'leaving these parts in Blueprint did not lower the differences'
                $noise = $true
                break
            }
            if (-not $best -or ($round.verdict -eq 'different' -and ($best.verdict -ne 'different' -or $round.differences -lt $best.differences))) { $best = $round }
            if ($round.verdict -ne 'different' -or $i -eq $maxRounds) { break }
            $c = & python (Join-Path $SystemDir 'tools\convert_native.py') culprits $Target.Export $Target.Map --behaviour $bfile | ConvertFrom-Json
            $round.why = "$($c.why)"
            $add = @($c.keep | Where-Object { $_ -and $keep -notcontains $_ })
            if (-not $add.Count) { break }
            $keep += $add
            $null = Restore-NativeBackup $Target   # the next round starts from the Blueprint as it was
        }
        $last = $rounds[-1]
        # the best round is not the one on disk (a later round differed more, did not build, or had nothing left to
        # move): build it again
        if ($best -and $best -ne $last) {
            Say "convert run: going back to round $($best.round) ($($best.differences) difference(s))"
            if ($last.stage -eq 'done') { $null = Restore-NativeBackup $Target }
            $words = @('convert', 'generate', $Target.Entry, '--no-export')
            if ($best.keep.Count) { $words += @('--keep', ($best.keep -join ',')) }
            $ok = (Invoke-ConvertStep $words) -eq 0 -and (Invoke-ConvertStep @('compile')) -eq 0 -and
                  (Invoke-ConvertStep @('convert', 'rebase', $Target.Entry)) -eq 0
            # the result is what this last comparison says (the report on disk), not what that round said before
            $last = [ordered]@{}
            foreach ($k in $best.Keys) { $last[$k] = $best[$k] }
            if ($ok) {
                Remove-Item -Force $bfile -ErrorAction SilentlyContinue
                $null = Invoke-ConvertStep $verify
                $b = if (Test-Path $bfile) { Get-Content -Raw -Encoding UTF8 $bfile | ConvertFrom-Json } else { $null }
                if ($b) { $last.verdict = "$($b.verdict)"; $last.differences = if ($b.differences) { @($b.differences).Count } else { 0 } }
            }
        }
        $converted = Test-NativeRebased $Target
        if (-not $converted) {
            # nothing stands: the Blueprint is as it was; generated code that does not build must not break the project,
            # and a class nothing moved into is not left for the next build to compile
            if ($last.verdict -in @('compile-error', 'nothing')) {
                foreach ($f in @(Get-GeneratedFiles $Target.Map)) { if (Test-GeneratedByUs $f) { Remove-Item -Force $f } }
                if ($null -ne $buildBefore -and (Test-Path $buildCs) -and [Convert]::ToBase64String([IO.File]::ReadAllBytes($buildCs)) -ne [Convert]::ToBase64String($buildBefore)) {
                    [IO.File]::WriteAllBytes($buildCs, $buildBefore)
                    Say "convert run: $($layout.Module).Build.cs is as it was before this run."
                }
                if ($last.verdict -eq 'compile-error') {
                    Say 'convert run: the generated C++ did not build; it was removed so the project builds as before.'
                    $null = Invoke-ConvertStep @('compile')
                } else {
                    Say 'convert run: nothing moved to C++; the generated class was removed.'
                }
            }
        }
        $map = if (Test-Path $Target.Map) { Get-Content -Raw -Encoding UTF8 $Target.Map | ConvertFrom-Json } else { $null }
        $kept = @($last.keep)
        $bpNow = if ($wasConverted) { '블루프린트는 전에 전환하기 전의 백업으로 돌아갔습니다.' } else { '블루프린트는 그대로입니다.' }
        $summary = if (-not $converted) {
            switch ($last.verdict) {
                'compile-error' { "C++로 전환하지 못했습니다: 생성한 C++가 빌드되지 않았습니다 ($($last.why)). $bpNow" }
                'rebase-failed' { "C++로 전환하지 못했습니다: 블루프린트를 전환하지 못해 저장하지 않았습니다 ($($last.why)). $bpNow" }
                'nothing' { "C++로 옮길 수 있는 부분이 없습니다. $bpNow" }
                default { "C++로 전환하지 못했습니다 ($($last.why)). $bpNow" }
            }
        } elseif ($last.verdict -eq 'same') {
            "C++로 전환했습니다: 동작이 같습니다 (노드 $($last.migrated)/$($last.nodes)개 이동$(if ($kept.Count) { ", 블루프린트에 남김: $($kept -join ', ')" }), $($rounds.Count)회 시도)."
        } elseif ($noise) {
            "C++로 전환했습니다: 동작 차이 $($last.differences)개가 남았지만, 다르게 나온 부분을 블루프린트에 남겨도 차이가 줄지 않았습니다. 옮긴 코드가 아니라 실행 시점(프레임, 네트워크 메시지 도착 시각)에 따라 달라지는 값으로 보입니다 (노드 $($last.migrated)/$($last.nodes)개 이동, $($rounds.Count)회 시도). 동작 비교 보고서를 확인하세요."
        } else {
            "C++로 전환했습니다: 동작 차이 $($last.differences)개가 남았습니다 (노드 $($last.migrated)/$($last.nodes)개 이동, $($rounds.Count)회 시도). 동작 비교 보고서를 확인하거나 되돌리세요."
        }
        $result = [ordered]@{
            schema = 'dwoconvert.run/1'; blueprint = $Target.Entry; name = $Target.Name; finishedUtc = (Get-Date).ToUniversalTime().ToString('o')
            seconds = [math]::Round($sw.Elapsed.TotalSeconds); converted = $converted; verdict = $last.verdict; differences = $last.differences
            nodes = $last.nodes; migrated = $last.migrated; kept = $kept; rounds = $rounds; summary = $summary
            class = $(if ($map) { "$($map.class)" }); header = $(if ($map) { "$($map.header)" }); source = $(if ($map) { "$($map.source)" })
            assetHash = $(if ($converted) { (Get-FileHash -Algorithm SHA256 $Target.Asset).Hash } else { '' })
        }
        Write-Json $runFile $result
        $md = @("# $($Target.Name): C++ 전환", '', $summary, '', '| 회차 | 블루프린트에 남김 | 결과 | 차이 | 이동한 노드 | 다음 회차 이유 |', '|---|---|---|---|---|---|')
        foreach ($r in $rounds) { $md += "| $($r.round) | $(if ($r.keep.Count) { $r.keep -join ', ' } else { '-' }) | $($r.verdict) | $($r.differences) | $($r.migrated)/$($r.nodes) | $($r.why) |" }
        if ($map -and $converted) { $md += @('', "C++: ``$($map.header)``, ``$($map.source)`` (클래스 $($map.class))") }
        [IO.File]::WriteAllText((Join-Path $NativeDir "$($Target.Name).run.md"), ($md -join "`n") + "`n", $Utf8)
        Say "convert run: $summary"
        Say "  report: $(Join-Path $NativeDir "$($Target.Name).run.md")"
        if (-not $converted) { $script:RunFailed = $true }
    } finally {
        if ($reopen -and $reopen.exe) {
            Say 'convert run: opening the Unreal Editor again.'
            $null = Start-Detached $reopen.exe "`"$($reopen.project)`""
        }
    }
    if ($script:RunFailed) { exit 1 }
}

function Invoke-Native {
    if (-not (Read-State)) { Fail 'Not connected. Connect the project first: __dwookit.bat connect' }
    Assert-ConvertInstalled
    $action = if ($Rest.Count) { $Rest[0] } else { 'status' }
    $uproject = Get-UProject
    New-Item -ItemType Directory -Force $NativeDir | Out-Null
    $py = Join-Path $SystemDir 'tools\convert_native.py'
    if ($action -eq 'status') {
        $maps = @(Get-ChildItem $NativeDir -Filter '*.native.json' -ErrorAction SilentlyContinue)
        if (-not $maps.Count) { Say 'convert: nothing generated yet. Start with: __dwookit.bat convert plan <Blueprint>'; return }
        foreach ($m in $maps) {
            $j = Get-Content -Raw -Encoding UTF8 $m.FullName | ConvertFrom-Json
            $rb = Join-Path $NativeDir ($m.Name -replace '\.native\.json$', '.rebase.json')
            $state = if (Test-Path (Join-Path $NativeDir ($m.Name -replace '\.native\.json$', '.restored.json')))  { 'restored' } elseif (Test-Path $rb) { $r = Get-Content -Raw -Encoding UTF8 $rb | ConvertFrom-Json; if ($r.saved) { 'rebased' } elseif ($r.dryRun -and $r.ok) { 'dry run passed' } else { 'rebase failed' } } else { 'generated' }
            Write-Host ("  {0,-34} {1,-30} {2}/{3} nodes  {4}" -f $j.name, $j.class, $j.coverage.migrated, $j.coverage.nodes, $state)
        }
        return
    }
    if ($Rest.Count -lt 2) { Fail "Usage: convert $action <Blueprint: /Game/... or Content\...\X.uasset>" }
    $target = Get-NativeTarget $Rest[1]
    switch ($action) {
        'plan' {
            Update-NativeExport $target
            & python $py plan $target.Export --module (Get-GameModule $uproject $target -Planning)
        }
        'generate' {
            # --no-export: use the current export (after one bp export of everything, for several Blueprints in a row)
            if ($Rest -notcontains '--no-export' -or -not (Test-Path $target.Export)) { Update-NativeExport $target }
            $hasRuntime = @($uproject.Json.Modules | Where-Object { "$($_.Type)" -eq 'Runtime' }).Count -gt 0
            if (-not $hasRuntime) {
                $null = New-GameModule $uproject
                # Exports load the project's modules (Assert-ModulesBuilt): build the empty one now, so another
                # Blueprint can be generated before the next compile (the editor menu generates several, then compiles once)
                $uproject = Get-UProject
                Invoke-EditorBuild $uproject (Resolve-Engine $uproject.Json.EngineAssociation) 'Development' 'convert generate'
            }
            $keep = @("$(Get-NativeArg '--keep')".Split(',') | Where-Object { $_ })
            $null = Invoke-NativeGenerate $target $uproject $keep
            Say "  next: __dwookit.bat compile (editor closed), then __dwookit.bat convert rebase $($target.Entry) [--dry-run]"
        }
        'options' { Invoke-ConvertOptions $target $uproject }
        'run' { Invoke-NativeRun $target $uproject }
        'rebase' { Invoke-NativeRebase $target $uproject }
        'verify' { Invoke-NativeVerify $target $uproject }
        'restore' {
            $last = Join-Path $NativeDir "$($target.Name).last-backup.txt"
            if (-not (Test-Path $last)) { Fail "No backup of $($target.Name)." }
            $dir = (Get-Content -Raw $last).Trim()
            Copy-Item (Join-Path $dir (Split-Path -Leaf $target.Asset)) $target.Asset -Force
            $rb = Join-Path $NativeDir "$($target.Name).rebase.json"
            if (Test-Path $rb) { Move-Item -Force $rb (Join-Path $NativeDir "$($target.Name).restored.json") }
            $files = @(Get-GeneratedFiles $target.Map) -join ', '
            Say "convert restore: $($target.Asset) is back as it was before the rebase ($dir). The generated C++ stays ($files); delete it yourself if you no longer want it."
        }
        default { Fail "Unknown convert action '$action'. Use: convert run | options | plan | generate | rebase | verify | restore | status" }
    }
}

# ---------------------------------------------------------------- agent context (agent)
# __dwookit\context\AGENT.md tells coding agents what dwookit knows and how to work here (read the tracked
# Blueprints' pseudocode cheaply, deliver C++ or an editor checklist, short output).
# .github\instructions\project.instructions.md is the user's own (created as an empty shell, never overwritten).
# CLAUDE.local.md (a managed block) and .github\instructions\dwookit.instructions.md make Claude Code and VS
# Code Copilot read both. Uninstall backs the user's file up before removing it. Rewritten on connect, update, analyze and bp export.
# Instruction files and skills from the dwookit library (tools\lens_library.py) go to the agents the project picked
# (Claude Code, GitHub Copilot): connect --instructions a,b --skills x --targets claude,copilot, or 'agent use', or the
# GUI. Without a choice a newly connected project gets the library defaults.
function Get-SelectionArgs {
    $out = @()
    foreach ($k in @('--instructions', '--skills', '--files', '--targets')) {
        $i = [array]::IndexOf(@($Rest), $k)
        if ($i -ge 0 -and $i + 1 -lt @($Rest).Count) { $out += @($k, $Rest[$i + 1]) }
    }
    return $out
}

function Get-InstalledPaths {
    # Files and folders written outside __dwookit for the library selection (lens_agent.py keeps the list).
    $f = Join-Path $ForgeDir 'context\installed.json'
    if (-not (Test-Path $f)) { return @() }
    try { return @((Get-Content -Raw -Encoding UTF8 $f | ConvertFrom-Json).paths) } catch { return @() }
}

function Update-AgentContext([switch]$Selection) {
    if (-not (Read-State)) { return }
    $sel = if ($Selection) { @(Get-SelectionArgs) } else { @() }
    $script = Join-Path $SystemDir 'tools\lens_agent.py'
    if ($sel.Count) { & python $script use --project $Project @sel }
    else { & python $script write --project $Project }
    if ($LASTEXITCODE -ne 0) { Say 'agent: writing the agent context failed (see above).' }
    $null = Set-ExcludeBlock          # after the write: the block lists what the selection put outside __dwookit
}

function Invoke-Library {
    # The library needs no project: <dwookit>\library (git-ignored). list, add-instruction, add-skill, add --kind <k>,
    # import <folder|zip>, init, remove, defaults.
    $pyArgs = @((Join-Path $SystemDir 'tools\lens_library.py')) + @($Rest)
    if (-not $Rest.Count) { $pyArgs += 'list' }
    & python @pyArgs
    exit $LASTEXITCODE
}

function Invoke-Personal {
    # Personal guidance needs no project: the built-in packs (<dwookit>\packs, e.g. best-practice; DWOOKIT_PACKS moves
    # them) and the personal pack (<dwookit>\personal, git-ignored; DWOOKIT_PERSONAL moves it). Their instructions,
    # skills and hooks go to every connected project on each agent write, in personal places only (CLAUDE.local.md
    # block, git-excluded copies, .claude\settings.local.json, .codex\config.toml and hooks.json); team files are never
    # touched. list [--json], init, path, on|off <pack>.
    $pyArgs = @((Join-Path $SystemDir 'tools\dwookit_personal.py')) + @($Rest)
    if (-not $Rest.Count) { $pyArgs += 'list' }
    & python @pyArgs
    exit $LASTEXITCODE
}

function Invoke-Path {
    # path [status] | on | off: the dwookit folder in the user's PATH, so Dwo (Dwo.cmd) runs in any command window.
    # Changes HKCU\Environment Path only (kept as an expandable string, other entries untouched); new windows see it.
    $mode = if ($Rest.Count) { "$($Rest[0])" } else { 'status' }
    if ($mode -notin @('status', 'on', 'off')) { Fail 'Usage: dwookit.bat path [status] | on | off' }
    $folder = $SystemDir.TrimEnd('\')
    $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey('Environment', $true)
    try {
        $raw = [string]$key.GetValue('Path', '', [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames)
        $parts = @($raw -split ';' | Where-Object { $_ })
        $ours = @($parts | Where-Object { [Environment]::ExpandEnvironmentVariables($_).TrimEnd('\') -ieq $folder })
        if ($mode -eq 'status') {
            if ($ours.Count) { Say "path: on. Dwo runs in any new command window ($folder is in your user PATH)." }
            else { Say "path: off. Dwo runs as $folder\dwo.cmd, or in any window after: dwookit.bat path on" }
            return
        }
        if ($mode -eq 'on' -and $ours.Count) { Say 'path: already on.'; return }
        if ($mode -eq 'off' -and -not $ours.Count) { Say 'path: already off.'; return }
        $new = if ($mode -eq 'on') { @($parts) + $folder } else { @($parts | Where-Object { $_ -notin $ours }) }
        $key.SetValue('Path', ($new -join ';'), [Microsoft.Win32.RegistryValueKind]::ExpandString)
    } finally { $key.Close() }
    # Tell Explorer and new windows that the environment changed (SetEnvironmentVariable broadcasts WM_SETTINGCHANGE).
    [Environment]::SetEnvironmentVariable('DWOOKIT_HOME', $folder, 'User')
    if ($mode -eq 'on') { Say "path: on. Open a new command window and type Dwo in a project folder (Dwo help lists the commands)." }
    else { Say 'path: off. dwookit is no longer in your user PATH (new windows).' }
}

function Invoke-Agent {
    $action = if ($Rest.Count) { $Rest[0] } else { 'refresh' }
    if (-not (Read-State)) { Fail 'Not connected. Connect the project first: __dwookit.bat connect' }
    $script = Join-Path $SystemDir 'tools\lens_agent.py'
    switch ($action) {
        'refresh' { Update-AgentContext; Say "agent: $(Join-Path $ForgeDir 'context\AGENT.md') (your instructions: $(Join-Path $Project '.github\instructions\project.instructions.md'))" }
        'status'  { & python $script status --project $Project }
        'on'      { $null = Set-ExcludeBlock; & python $script on --project $Project }
        'off'     { & python $script off --project $Project; Say 'agent: pointer files removed; AGENT.md stays in __dwookit\context.' }
        'use'     {
            # Words that are not an option or its value: agent names (agent use claude gemini) mean --targets;
            # anything else is a mistake, not something to ignore.
            $sel = @(Get-SelectionArgs)
            $loose = @()
            $a = @($Rest | Select-Object -Skip 1)
            for ($i = 0; $i -lt $a.Count; $i++) {
                if ($a[$i] -in @('--instructions', '--skills', '--files', '--targets')) { $i++; continue }
                $loose += @("$($a[$i])" -split ',' | Where-Object { $_ })
            }
            $usage = 'Use: agent use [--targets claude,copilot,codex,gemini|none] [--instructions a,b|none] [--skills x|none] [--files p,q|none]'
            if ($loose.Count) {
                $agents = @('claude', 'copilot', 'codex', 'gemini')
                $bad = @($loose | Where-Object { $_.ToLowerInvariant() -notin $agents })
                if ($bad.Count -or $sel -contains '--targets') { Fail "agent use: unknown '$($bad -join ' ')'. $usage" }
                $sel += @('--targets', (($loose | ForEach-Object { $_.ToLowerInvariant() }) -join ','))
            }
            if (-not $sel.Count) { Fail "agent use: nothing to change. $usage" }
            & python $script use --project $Project @sel; $null = Set-ExcludeBlock
        }
        default   { Fail "Unknown agent action '$action'. Use: agent [refresh] | status | on | off | use [--instructions a,b|none] [--skills x|none] [--files p,q|none] [--targets claude,copilot|none]" }
    }
}

# ---------------------------------------------------------------- Live Lens (live)
# The DwoLensInspector plugin also runs inside the editor (DwoLensLive.cpp) and collects raw data per editor
# session; after the editor closes, live-ingest merges it into __dwookit\live\base and analyses it like
# 'analyze' (a run with source 'live'). Settings: __dwookit\live-lens.json.
$LiveDir = Join-Path $ForgeDir 'live'
$LiveConfigPath = Join-Path $ForgeDir 'live-lens.json'
$LiveTimings = @('changes', 'exit', 'save')
$LiveKeeps = @('latest', 'history', 'snapshot')
$LiveCollect = @('structure', 'logs', 'pie', 'work')

function Get-LiveConfig {
    $c = [ordered]@{ enabled = $false; timing = 'changes'; keep = 'history'
                     collect = [ordered]@{ structure = $true; logs = $true; pie = $true; work = $true } }
    if (Test-Path $LiveConfigPath) {
        try {
            $j = Get-Content -Raw -Encoding UTF8 $LiveConfigPath | ConvertFrom-Json
            if ($j.PSObject.Properties['enabled']) { $c.enabled = [bool]$j.enabled }
            if ($LiveTimings -contains "$($j.timing)") { $c.timing = "$($j.timing)" }
            if ($LiveKeeps -contains "$($j.keep)") { $c.keep = "$($j.keep)" }
            if ($j.collect) { foreach ($k in $LiveCollect) { if ($j.collect.PSObject.Properties[$k]) { $c.collect[$k] = [bool]$j.collect.$k } } }
        } catch { }
    }
    return $c
}

function Test-LiveEnabled { return [bool](Get-LiveConfig).enabled }

function Set-LivePluginEnabled([bool]$On) {
    $path = Join-Path $PluginDest 'DwoLensInspector.uplugin'
    if (-not (Test-Path $path)) { return $false }
    $u = Get-Content -Raw -Encoding UTF8 $path | ConvertFrom-Json
    $u | Add-Member -NotePropertyName EnabledByDefault -NotePropertyValue ($On -or (Test-LensMenu)) -Force   # the editor menu needs it too
    [IO.File]::WriteAllText($path, ($u | ConvertTo-Json -Depth 10), $Utf8)
    return $true
}

function Invoke-Live {
    $action = if ($Rest.Count) { $Rest[0] } else { 'status' }
    if (-not (Read-State)) { Fail 'Not connected. Connect the project first: __dwookit.bat connect' }
    $c = Get-LiveConfig
    # options: --timing changes|exit|save  --keep latest|history|snapshot  --collect structure,logs,pie,work
    for ($i = 1; $i -lt $Rest.Count; $i++) {
        switch ($Rest[$i]) {
            '--timing'  { $v = $Rest[++$i]; if ($LiveTimings -notcontains $v) { Fail "--timing: $($LiveTimings -join ' | ')" }; $c.timing = $v }
            '--keep'    { $v = $Rest[++$i]; if ($LiveKeeps -notcontains $v) { Fail "--keep: $($LiveKeeps -join ' | ')" }; $c.keep = $v }
            '--collect' { $v = @("$($Rest[++$i])".Split(',') | Where-Object { $_ }); foreach ($k in $LiveCollect) { $c.collect[$k] = $v -contains $k } }
        }
    }
    switch ($action) {
        'on' {
            if (-not (Test-Path (Join-Path $PluginDest 'DwoLensInspector.uplugin'))) { Fail 'DwoLens is not installed. Install it first: __dwookit.bat tool install lens' }
            $c.enabled = $true
            Write-Json $LiveConfigPath $c
            $null = Set-LivePluginEnabled $true
            Say "Live Lens on (collect: $(@($LiveCollect | Where-Object { $c.collect[$_] }) -join ', '); timing: $($c.timing); keep: $($c.keep))."
            Say 'Restart the Unreal Editor. Every editor run is collected; results are processed in the background after it closes.'
            if (-not (Test-Path (Join-Path $LiveDir 'base\meta.json'))) { Say 'The first session collects everything when the editor closes (this takes longer once).' }
        }
        'off' {
            $c.enabled = $false
            Write-Json $LiveConfigPath $c
            $null = Set-LivePluginEnabled $false
            Say 'Live Lens off. The editor stops loading DwoLens after its next restart; the cache stays.'
        }
        'config' { Write-Json $LiveConfigPath $c; Say "Live Lens settings saved (timing: $($c.timing); keep: $($c.keep)). They apply from the next editor start." }
        'rebuild' {
            Remove-Item -Recurse -Force (Join-Path $LiveDir 'base') -ErrorAction SilentlyContinue
            Say 'Live Lens cache dropped: the next editor session collects everything again.'
        }
        'status' {
            Say "Live Lens: $(if ($c.enabled) { 'on' } else { 'off' })  timing=$($c.timing)  keep=$($c.keep)  collect=$(@($LiveCollect | Where-Object { $c.collect[$_] }) -join ',')"
            Say "cache: $(if (Test-Path (Join-Path $LiveDir 'base\meta.json')) { 'ready' } else { 'empty (next session collects everything)' })"
            $sessions = @(Get-ChildItem (Join-Path $LiveDir 'sessions') -Directory -ErrorAction SilentlyContinue | Sort-Object Name -Descending | Select-Object -First 8)
            foreach ($d in $sessions) {
                $j = $null
                if (Test-Path (Join-Path $d.FullName 'session.json')) { $j = Get-Content -Raw -Encoding UTF8 (Join-Path $d.FullName 'session.json') | ConvertFrom-Json }
                $state = if (-not $j) { 'running' } elseif ($j.ingested) { "-> $($j.ingested)" } elseif ($j.ended -eq 'crashed') { 'crashed' } else { 'waiting for processing' }
                Write-Host ("  {0}  {1}  collected={2}  exit={3:N1}s  {4}" -f $d.Name, $(if ($j) { $j.ended } else { '' }), $(if ($j) { $j.collected } else { '' }), $(if ($j -and $j.exitSeconds) { [double]$j.exitSeconds } else { 0 }), $state)
            }
        }
        default { Fail "Unknown live action '$action'. Use: live on | off | status | config | rebuild  [--timing changes|exit|save] [--keep latest|history|snapshot] [--collect structure,logs,pie,work]" }
    }
}

function Invoke-LiveIngest {
    # Started by the editor plugin at exit (hidden, detached): wait for the editor, then process every session.
    $waitPid = 0
    for ($i = 0; $i -lt $Rest.Count; $i++) { if ($Rest[$i] -eq '--wait-pid') { $waitPid = [int]$Rest[++$i] } }
    New-Item -ItemType Directory -Force $LiveDir | Out-Null
    $log = Join-Path $LiveDir 'ingest.log'
    $lock = Join-Path $LiveDir 'ingest.lock'
    try { $lockStream = [IO.File]::Open($lock, 'OpenOrCreate', 'ReadWrite', 'None') } catch { Say 'live-ingest: already running.'; return }
    try {
        Start-Transcript -Path $log -Append | Out-Null
        if ($waitPid) { try { Wait-Process -Id $waitPid -Timeout 900 -ErrorAction Stop } catch { } }
        $c = Get-LiveConfig
        $uproject = Get-UProject
        $engine = Resolve-Engine $uproject.Json.EngineAssociation
        $sessions = @(Get-ChildItem (Join-Path $LiveDir 'sessions') -Directory -ErrorAction SilentlyContinue | Sort-Object Name)
        foreach ($d in $sessions) {
            $sj = Join-Path $d.FullName 'session.json'
            if (-not (Test-Path $sj)) { continue }                       # still running (or crashed and not yet closed)
            $summary = Get-Content -Raw -Encoding UTF8 $sj | ConvertFrom-Json
            if ($summary.PSObject.Properties['ingested'] -and $summary.ingested) { continue }
            Say "live-ingest: session $($d.Name) ($($summary.ended))"
            $base = Join-Path $LiveDir 'base'
            & python (Join-Path $SystemDir 'tools\lens_live.py') merge --session $d.FullName --base $base
            $merged = $LASTEXITCODE
            if ($merged -ne 0 -or -not (Test-Path (Join-Path $base 'meta.json'))) {
                # nothing structural to process (crashed session, structure off): keep the activity record only
                $summary | Add-Member -NotePropertyName ingested -NotePropertyValue 'activity-only' -Force
                Write-Json $sj $summary
                continue
            }
            $startedAt = Get-Date
            $runId = 'run-' + $startedAt.ToString('yyyyMMdd-HHmmss')
            $runDir = Join-Path $DataDir "runs\$runId"
            $rawDir = Join-Path $runDir 'raw'
            $outDir = Join-Path $runDir 'out'
            New-Item -ItemType Directory -Force $rawDir, $outDir | Out-Null
            Copy-Item (Join-Path $base '*') $rawDir
            $sw = [Diagnostics.Stopwatch]::StartNew()
            & python (Join-Path $SystemDir 'tools\lens_analyze.py') --raw $rawDir --project $uproject.Path --out $outDir --run-id $runId --config @(Get-ConfigFiles)
            $pyCode = $LASTEXITCODE
            $sw.Stop()
            $verdict = 'fail'
            $findings = Join-Path $outDir 'findings.json'
            if ($pyCode -eq 0 -and (Test-Path $findings)) { $verdict = (Get-Content -Raw -Encoding UTF8 $findings | ConvertFrom-Json).verdict }
            $state = Read-State
            Write-Json (Join-Path $runDir 'run.json') ([ordered]@{
                schema = 'lens.run/0.1'; runId = $runId; line = 'architecture-report'; source = 'live'; session = $d.Name
                project = $state.project; engineVersion = $engine.Version; systemCommit = Get-SystemCommit
                startedAt = $startedAt.ToString('o'); finishedAt = (Get-Date).ToString('o'); final = $verdict
                stations = @([ordered]@{ id = 'ST-1'; name = "collect (Live Lens, $($summary.collected))"; verdict = 'pass'; ms = [int]([double]$summary.exitSeconds * 1000) },
                             [ordered]@{ id = 'ST-2'; name = 'analyze+gate'; verdict = $verdict; exitCode = $pyCode; ms = $sw.ElapsedMilliseconds })
            })
            Complete-RunOutputs $runDir
            & python (Join-Path $SystemDir 'tools\lens_live.py') accumulate --project $Project --run $runDir --session $d.FullName --keep $c.keep
            # the flow again, now with this session's play-tested classes (runtime.json was just updated)
            & python (Join-Path $SystemDir 'tools\lens_flow.py') --raw $rawDir --out $outDir --project $Project | Out-Null
            & python (Join-Path $SystemDir 'tools\lens_report.py') --out $outDir --project $Project | Out-Null
            Invoke-BpMarkdown
            Update-AgentContext
            Say "live-ingest: $runId ($verdict)"
        }
        # session logs and crashes, compared with the previous logs run (its own process: it may stop on errors)
        if ($c.collect.logs -and $sessions.Count) {
            & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $SystemDir 'tools\dwookit.ps1') -Command logs -Project $Project
        }
    } finally {
        try { Stop-Transcript | Out-Null } catch { }
        $lockStream.Dispose()
    }
}

# ---------------------------------------------------------------- uninstall
# One command removes everything dwookit put into the project or caused there. Nothing has to be removed
# first (no sm-remove / canvas-remove step). It works in two passes: a scan that lists every trace, grouped by
# what the user has to decide, then the removal. The scan is also printed as JSON (uninstall --plan-json) for
# the GUI dialog.

# Plugin and module names dwookit provides now or provided before (dwo-Lens 1.x, DesignBridge).
$OurPlugins = @('DwoStateMonitor', 'StateMonitor', 'DwoCanvas', 'DwoCanvasRuntime', 'DesignBridge', 'DwoLensInspector', 'DwoConvert', 'DwoBridge')
$OurModules = @('DwoStateMonitor', 'StateMonitor', 'DwoCanvasRuntime', 'DwoCanvasEditor', 'DesignBridgeRuntime', 'DesignBridgeEditor', 'DwoLensInspector', 'DwoConvert', 'DwoBridge')
# Folders only dwookit tools write: reports, logs and test leftovers. Removed with the run history choice.
# Saved\dwookit: DwoLens's editor menu exports the open Blueprint there, and sm-record saves there before connect
# (FirstFPS: uninstall left Saved\dwookit\lens-export behind).
$OurArtifacts = @('Saved\DwoCanvas', 'Saved\DwoCanvasTests', 'Saved\DesignBridge', 'Saved\DesignBridgeTests', 'Saved\dwookit',
                  'Content\DwoCanvasTests', 'Content\DesignBridgeTests')
# Import records: committed next to generated widgets, so they follow the generated-widgets choice.
$OurRecords = @('DwoCanvas\Records', 'DesignBridge\Records')
# Project settings files the plugins create when their settings page is edited.
$OurConfigs = @('Config\DefaultDwoCanvas.ini', 'Config\DefaultDesignBridge.ini')

function Get-ForeignNames {
    # Names that belong to the project itself (its own copy of a plugin) must never be touched.
    $skip = @()
    if (Find-OwnStateMonitor) { $skip += @('DwoStateMonitor', 'StateMonitor') }
    if ((Get-CanvasState) -eq 'own') { $skip += @('DwoCanvas', 'DwoCanvasRuntime', 'DwoCanvasEditor') }
    return $skip
}

function Get-ProjectCodeFiles([string[]]$Include) {
    # The project's own code: Source\ and plugins that are not dwookit installs.
    $files = @()
    foreach ($dir in @('Source', 'Plugins')) {
        $path = Join-Path $Project $dir
        if (-not (Test-Path $path)) { continue }
        $files += Get-ChildItem -Path $path -Recurse -File -Include $Include -ErrorAction SilentlyContinue |
                  Where-Object { $_.FullName -notlike '*\Plugins\__*' -and $_.FullName -notmatch '\\(Intermediate|Binaries)\\' }
    }
    return $files
}

function Find-UprojectEntries([string[]]$Plugins) {
    $files = @(Get-ChildItem -Path $Project -Filter *.uproject -File)
    if ($files.Count -ne 1) { return @() }
    $json = Get-Content -Raw -Encoding UTF8 $files[0].FullName | ConvertFrom-Json
    return @($json.Plugins | Where-Object { $Plugins -contains $_.Name } | ForEach-Object { $_.Name })
}

function Find-BuildCsDeps([string[]]$Modules) {
    # "Module" strings in Build.cs files (dependency lists). One entry per file and module.
    $hits = @()
    foreach ($f in (Get-ProjectCodeFiles @('*.Build.cs'))) {
        $text = [IO.File]::ReadAllText($f.FullName)
        foreach ($m in $Modules) {
            if ($f.Name -eq "$m.Build.cs") { continue }
            if ($text -match ('"' + [regex]::Escape($m) + '"')) {
                $hits += [pscustomobject]@{ File = $f.FullName.Substring($Project.Length + 1); Module = $m }
            }
        }
    }
    return $hits
}

function Find-CodeUses([string[]]$Skip) {
    # Includes and types of the plugins in project code. These cannot be removed automatically.
    $patterns = @()
    if ($Skip -notcontains 'DwoStateMonitor') { $patterns += @('StateMonitor\w*\.h"', '\b[UFS]StateMonitor\w+') }
    if ($Skip -notcontains 'DwoCanvas') { $patterns += @('DwoCanvas\w*\.h"', '\b[UFIS]DwoCanvas\w+', 'DesignBridge\w*\.h"', '\b[UFIS]DesignBridge\w+') }
    if ($patterns.Count -eq 0) { return @() }
    $regex = ($patterns -join '|')
    $hits = @()
    foreach ($f in (Get-ProjectCodeFiles @('*.h', '*.hpp', '*.cpp', '*.inl'))) {
        foreach ($m in (Select-String -Path $f.FullName -Pattern $regex)) {
            $hits += "$($f.FullName.Substring($Project.Length + 1)):$($m.LineNumber): $($m.Line.Trim())"
        }
    }
    return $hits
}

function Find-GeneratedWidgets {
    # Assets made by canvas-import: they reference the DwoCanvasRuntime (or older DesignBridgeRuntime) module.
    if ((Get-CanvasState) -eq 'own') { return @() }
    $content = Join-Path $Project 'Content'
    if (-not (Test-Path $content)) { return @() }
    $users = New-Object System.Collections.Generic.List[string]
    $latin1 = [Text.Encoding]::GetEncoding(28591)
    foreach ($f in (Get-ChildItem -Path $content -Recurse -File -Include *.uasset, *.umap -ErrorAction SilentlyContinue)) {
        if ($f.FullName -match '\\Content\\(DwoCanvasTests|DesignBridgeTests)\\') { continue }   # test leftovers, removed anyway
        # Images the importer created: T_DB_<first 16 hex of the content hash> (DwoCanvasImporter.cpp).
        if ($f.Name -cmatch '^T_DB_[0-9A-F]{16}\.uasset$') { $users.Add($f.FullName.Substring($Project.Length + 1)); continue }
        $stream = [IO.File]::OpenRead($f.FullName)
        try {
            $buffer = New-Object byte[] ([Math]::Min($stream.Length, 8MB))
            $read = $stream.Read($buffer, 0, $buffer.Length)
        } finally { $stream.Dispose() }
        $head = $latin1.GetString($buffer, 0, $read)
        if ($head.Contains('DwoCanvasRuntime') -or $head.Contains('DesignBridgeRuntime')) { $users.Add($f.FullName.Substring($Project.Length + 1)) }
    }
    # Widgets an import made without DwoCanvas widgets inside (plain UMG) are known only from the import records.
    foreach ($dir in $OurRecords) {
        $records = Join-Path $Project $dir
        if (-not (Test-Path $records)) { continue }
        foreach ($r in (Get-ChildItem $records -Recurse -File -Filter *.json -ErrorAction SilentlyContinue)) {
            try { $asset = (Get-Content -Raw -Encoding UTF8 $r.FullName | ConvertFrom-Json).asset } catch { continue }
            if ("$asset" -notlike '/Game/*') { continue }
            $rel = 'Content\' + ("$asset".Substring(6) -replace '/', '\') + '.uasset'
            if ((Test-Path (Join-Path $Project $rel)) -and -not $users.Contains($rel)) { $users.Add($rel) }
        }
    }
    return $users.ToArray()
}

function Get-EditorIniRegex {
    # Module time stamps / settings keys, and the plugin browser's "seen plugins" records.
    $keys = '^(' + (($OurModules + @('DwoCanvasSettings', 'DesignBridgeSettings')) -join '|') + ')[.=]'
    $seen = '^InstalledPlugins=(' + ($OurPlugins -join '|') + ')\s*$'
    return "$keys|$seen"
}

function Find-EditorIniLines {
    # Per-user editor settings the engine writes for loaded plugin modules (compile time stamps, panel state).
    $hits = @()
    $saved = Join-Path $Project 'Saved\Config'
    if (-not (Test-Path $saved)) { return @() }
    $regex = Get-EditorIniRegex
    foreach ($f in (Get-ChildItem $saved -Recurse -File -Filter *.ini -ErrorAction SilentlyContinue)) {
        $n = @([IO.File]::ReadAllLines($f.FullName) | Where-Object { $_ -match $regex }).Count
        if ($n -gt 0) { $hits += [pscustomobject]@{ File = $f.FullName.Substring($Project.Length + 1); Lines = $n } }
    }
    return $hits
}

function Get-FolderBytes([string]$Path) {
    if (-not (Test-Path $Path)) { return 0 }
    return [long](Get-ChildItem $Path -Recurse -File -Force -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum
}

function Get-AgentPointers {
    # Agent pointer files written by lens_agent.py (only dwookit's: a block or the managed marker inside).
    $found = @()
    $claude = Join-Path $Project 'CLAUDE.local.md'
    if ((Test-Path $claude) -and ([IO.File]::ReadAllText($claude) -like '*>>> dwookit managed (removed by*')) { $found += 'CLAUDE.local.md (block)' }
    $copilot = Join-Path $Project '.github\instructions\dwookit.instructions.md'
    if ((Test-Path $copilot) -and ([IO.File]::ReadAllText($copilot) -like '*dwookit managed: removed by*')) { $found += '.github\instructions\dwookit.instructions.md' }
    $user = Join-Path $Project '.github\instructions\project.instructions.md'
    if ((Test-Path $user) -and ([IO.File]::ReadAllText($user) -like '*<!-- dwookit: project instructions*')) { $found += '.github\instructions\project.instructions.md (yours: backed up, then removed)' }
    foreach ($rel in @(Get-InstalledPaths)) { if (Test-Path (Join-Path $Project $rel)) { $found += ($rel -replace '/', '\') } }
    return $found
}

function Get-UninstallScan {
    $skip = @(Get-ForeignNames)
    $plugins = @($OurPlugins | Where-Object { $skip -notcontains $_ })
    $modules = @($OurModules | Where-Object { $skip -notcontains $_ })
    $runs = @()
    $runsDir = Join-Path $DataDir 'runs'
    if (Test-Path $runsDir) { $runs = @(Get-ChildItem $runsDir -Directory) }
    $created = @()
    if (Test-Path $LedgerPath) {
        $created = @(Get-Content -Encoding UTF8 $LedgerPath | Where-Object { $_ } | Select-Object -Unique |
                     Where-Object { Test-Path (Join-Path $Project $_) })
    }
    $canvas = Get-CanvasState
    $installed = @(@($PluginDest, $SmDest, $SmLegacyDest, $BridgeDest) | Where-Object { Test-Path $_ })
    if ($canvas -eq 'managed') { $installed += @(Get-CanvasDirs) }
    # FirstFPS: the list left out DwoConvert and DwoAssist, which uninstall removes too
    $installed += @(@($ConvertDest, $AssistDest, $BaDest) | Where-Object { (Test-Path $_) -and (Test-Managed $_) })
    return [pscustomobject]@{
        Plugins     = @($installed | ForEach-Object { $_.Substring($Project.Length + 1) })
        Launchers   = @(@(@($LauncherPath) + @($LegacyGens | ForEach-Object { $_.Launcher })) | Where-Object { Test-Path $_ } | ForEach-Object { Split-Path -Leaf $_ })
        Exclude     = $(if ((Test-BlockPresent) -or (Test-BlockPresent -Legacy)) { (Get-Vcs).Exclude } else { $null })
        Runs        = $runs.Count
        DataBytes   = (Get-FolderBytes $DataDir)
        Created     = $created
        Artifacts   = @($OurArtifacts | Where-Object { Test-Path (Join-Path $Project $_) })
        Records     = @($OurRecords | Where-Object { Test-Path (Join-Path $Project $_) })
        Generated   = @(Find-GeneratedWidgets)
        Uproject    = @(Find-UprojectEntries $plugins)
        BuildCs     = @(Find-BuildCsDeps $modules)
        Configs     = @($OurConfigs | Where-Object { Test-Path (Join-Path $Project $_) })
        EditorIni   = @(Find-EditorIniLines)
        CodeUses    = @(Find-CodeUses $skip)
        Agent       = @(Get-AgentPointers)
        Bridge      = @(Get-BridgeRegistered)
        SkipNames   = $skip
    }
}

function Write-UninstallScan($Scan) {
    Say 'uninstall: removes everything dwookit added to this project or created in it'
    Write-Host "  always removed"
    Write-Host "    plugins          : $(if ($Scan.Plugins.Count) { $Scan.Plugins -join ', ' } else { 'none' })"
    Write-Host "    launcher, state  : $((@($Scan.Launchers) + @('__dwookit\')) -join ', ')"
    Write-Host "    git exclude      : $(if ($Scan.Exclude) { "dwookit block in $($Scan.Exclude)" } else { 'none' })"
    Write-Host "    agent pointers   : $(if ($Scan.Agent.Count) { $Scan.Agent -join ', ' } else { 'none' })"
    if ($Scan.Bridge.Count) { Write-Host "    MCP registration : DwoBridge in $($Scan.Bridge -join ', ') (your agent settings)" }
    Write-Host "    test leftovers   : $(@($Scan.Artifacts | Where-Object { $_ -like 'Content\*' -or $_ -like '*Tests' }) -join ', ')"
    Write-Host "  project files that name dwookit plugins (backed up, then cleaned)"
    Write-Host "    .uproject        : $(if ($Scan.Uproject.Count) { $Scan.Uproject -join ', ' } else { 'none' })"
    Write-Host "    Build.cs         : $(if ($Scan.BuildCs.Count) { ($Scan.BuildCs | ForEach-Object { "$($_.Module) in $($_.File)" }) -join '; ' } else { 'none' })"
    Write-Host "    settings files   : $(if ($Scan.Configs.Count) { $Scan.Configs -join ', ' } else { 'none' })"
    Write-Host "    editor settings  : $(if ($Scan.EditorIni.Count) { ($Scan.EditorIni | ForEach-Object { "$($_.Lines) line(s) in $($_.File)" }) -join '; ' } else { 'none' })"
    Write-Host "  your choice"
    Write-Host ("    run history      : {0} runs, {1:N1} MB, reports in {2}, {3} other file(s)" -f $Scan.Runs, ($Scan.DataBytes / 1MB),
                $(@($Scan.Artifacts | Where-Object { $_ -like 'Saved\*' -and $_ -notlike '*Tests' }) -join ', ' | ForEach-Object { if ($_) { $_ } else { '-' } }), $Scan.Created.Count)
    Write-Host "    generated widgets: $($Scan.Generated.Count) asset(s) made by canvas-import$(if ($Scan.Records.Count) { ", records in $($Scan.Records -join ', ')" })"
    $Scan.Generated | Select-Object -First 10 | ForEach-Object { Write-Host "        $_" }
    if ($Scan.CodeUses.Count) {
        Write-Host "  project code that uses the plugins (cannot be removed automatically; the build fails until you edit it)" -ForegroundColor Yellow
        $Scan.CodeUses | Select-Object -First 15 | ForEach-Object { Write-Host "    $_" -ForegroundColor Yellow }
    }
}

function Read-Choice([string]$Flag1, [string]$Flag2, [string]$Question, [string]$Default) {
    # $Flag1 / $Flag2 answer the question on the command line. Returns 1 or 2.
    if ($Rest -contains $Flag1) { return 1 }
    if ($Rest -contains $Flag2) { return 2 }
    $interactive = [Environment]::UserInteractive -and -not [Console]::IsInputRedirected
    if (-not $interactive) { return [int]$Default }
    while ($true) {
        $answer = Read-Host "[dwookit] $Question"
        if ($answer -match '^1') { return 1 }
        if ($answer -match '^2') { return 2 }
    }
}

function Backup-ProjectFile([string]$Relative, [string]$BackupDir) {
    $target = Join-Path $BackupDir $Relative
    New-Item -ItemType Directory -Force (Split-Path -Parent $target) | Out-Null
    Copy-Item -LiteralPath (Join-Path $Project $Relative) $target -Force
}

function Remove-UprojectEntries([string[]]$Names) {
    # Removes the plugin objects from the Plugins array as text, so the rest of the file keeps its formatting.
    $file = @(Get-ChildItem -Path $Project -Filter *.uproject -File)[0]
    $text = [IO.File]::ReadAllText($file.FullName)
    foreach ($n in $Names) {
        $obj = '\{[^{}]*?"Name"\s*:\s*"' + [regex]::Escape($n) + '"[^{}]*\}'
        $before = $text
        $text = [regex]::Replace($text, ',\s*' + $obj, '')          # not the first entry
        if ($text -eq $before) { $text = [regex]::Replace($text, $obj + '\s*,\s*', '') }   # first of several
        if ($text -eq $before) { $text = [regex]::Replace($text, $obj, '') }               # the only entry
    }
    # An empty Plugins array goes away completely.
    $text = [regex]::Replace($text, ',\s*"Plugins"\s*:\s*\[\s*\]', '')
    $text = [regex]::Replace($text, '"Plugins"\s*:\s*\[\s*\]\s*,?', '')
    $null = $text | ConvertFrom-Json   # stop with an error rather than write a broken .uproject
    Write-ProjectText $file.FullName $text
}

function Write-ProjectText([string]$Path, [string]$Text) {
    # Project files keep their encoding: the engine writes .uproject with a UTF-8 BOM, and dropping it would show
    # up as a change in the user's version control.
    $bytes = [IO.File]::ReadAllBytes($Path)
    $bom = $bytes.Length -ge 3 -and $bytes[0] -eq 0xEF -and $bytes[1] -eq 0xBB -and $bytes[2] -eq 0xBF
    [IO.File]::WriteAllText($Path, $Text, (New-Object System.Text.UTF8Encoding($bom)))
}

function Remove-BuildCsDep([string]$Relative, [string]$Module) {
    # Removes "Module" from dependency lists: as a list item ("A", "Module", "B") or a single Add("Module") call.
    $path = Join-Path $Project $Relative
    $text = [IO.File]::ReadAllText($path)
    $q = [regex]::Escape('"' + $Module + '"')
    $text = [regex]::Replace($text, '(?m)^[ \t]*[A-Za-z]+DependencyModuleNames\.Add\(\s*' + $q + '\s*\);[ \t]*\r?\n', '')
    $text = [regex]::Replace($text, '(?m)^[ \t]*' + $q + '[ \t]*,?[ \t]*(//[^\r\n]*)?\r?\n', '')   # one item per line
    $text = [regex]::Replace($text, '\s*,\s*' + $q, '')                                           # "A", "Module"
    $text = [regex]::Replace($text, $q + '\s*,\s*', '')                                           # "Module", "B"
    $text = [regex]::Replace($text, '\{\s*' + $q + '\s*\}', '{ }')                               # { "Module" }
    Write-ProjectText $path $text
}

function Remove-EditorIniLines($Hits) {
    $regex = Get-EditorIniRegex
    foreach ($h in $Hits) {
        $path = Join-Path $Project $h.File
        $lines = @([IO.File]::ReadAllLines($path) | Where-Object { $_ -notmatch $regex })
        Write-ProjectText $path (($lines -join "`r`n") + "`r`n")
    }
}

function Remove-EmptyParents([string]$Path) {
    $dir = Split-Path -Parent $Path
    while ($dir -and $dir.Length -gt $Project.Length -and (Test-Path $dir) -and -not (Get-ChildItem -Force $dir)) {
        Remove-Item -Force $dir
        $dir = Split-Path -Parent $dir
    }
}

function Move-OrDelete([string]$Relative, [bool]$Keep, [string]$KeepDir) {
    $path = Join-Path $Project $Relative
    if (-not (Test-Path -LiteralPath $path)) { return }
    if ($Keep) {
        $target = Join-Path $KeepDir $Relative
        New-Item -ItemType Directory -Force (Split-Path -Parent $target) | Out-Null
        try { Move-Item -LiteralPath $path $target -Force -ErrorAction Stop }
        catch { Fail "Cannot move $Relative`: $($_.Exception.Message) Close the Unreal Editor and try again." }
    } else {
        if (Test-Path -LiteralPath $path -PathType Container) { Remove-Folder $path $Relative }
        else {
            try { Remove-Item -LiteralPath $path -Force -ErrorAction Stop }
            catch { Fail "Cannot remove $Relative`: $($_.Exception.Message) Close the Unreal Editor and try again." }
        }
    }
    Remove-EmptyParents $path
}

function Remove-LegacyLeftovers {
    # Earlier names that a migration in progress may have left (an empty __dwo-forge or __dwo-lens, a launcher).
    foreach ($g in $LegacyGens) {
        if (Test-Path $g.Dir) {
            Get-ChildItem $g.Dir -Recurse -Force -File | ForEach-Object { if ($_.IsReadOnly) { $_.IsReadOnly = $false } }
            Remove-Item -Recurse -Force $g.Dir
        }
        # The old launcher deletes itself when it is the one running this uninstall.
        if (-not $g.FromBat -and (Test-OurLauncher $g.Launcher)) { Remove-Item -Force $g.Launcher }
    }
}

function Test-AnythingLeft($Scan) {
    return ($Scan.Plugins.Count + $Scan.Launchers.Count + $Scan.Artifacts.Count + $Scan.Records.Count + $Scan.Generated.Count +
            $Scan.Uproject.Count + $Scan.BuildCs.Count + $Scan.Configs.Count + $Scan.EditorIni.Count + $Scan.Runs + $Scan.Created.Count +
            $Scan.Agent.Count) -gt 0 -or
           $Scan.Exclude -or (Test-Path $ForgeDir) -or [bool]@($LegacyGens | Where-Object { Test-Path $_.Dir }).Count
}

function Invoke-Uninstall {
    $state = Read-State
    $scan = Get-UninstallScan
    if ($Rest -contains '--plan-json') {
        # For the GUI dialog: the scan only, nothing is changed.
        [Console]::OutputEncoding = [Text.Encoding]::UTF8
        Write-Output ($scan | ConvertTo-Json -Depth 5 -Compress)
        return
    }
    if (-not (Test-AnythingLeft $scan)) {
        Say 'dwookit is not attached and left nothing in this project.'
        if ($env:DWOOKIT_FROM_BAT -ne '1' -and (Test-Path $LauncherPath)) { Remove-Item -Force $LauncherPath }
        return
    }
    Write-UninstallScan $scan

    # Decide everything before changing anything, so an answer of "no" leaves the project as it was.
    if ($scan.CodeUses.Count -gt 0 -and -not ($Rest -contains '--force')) {
        $go = Read-Choice '--force' '--no-force' 'Project code still uses the plugins. Uninstall anyway? 1 = yes, 2 = no' '2'
        if ($go -ne 1) { Fail 'Uninstall stopped. Edit the code listed above (or run again with --force).' }
    }
    $hasHistory = $scan.Runs -gt 0 -or $scan.Created.Count -gt 0 -or ($scan.Artifacts | Where-Object { $_ -like 'Saved\*' -and $_ -notlike '*Tests' })
    $keepData = $false
    if ($hasHistory) {
        $keepData = (Read-Choice '--keep-data' '--delete-data' 'Run history, logs and reports: 1 = keep (moved out of the project), 2 = delete' '1') -eq 1
    }
    $keepGenerated = $false
    # Import records with no widget left (FirstFPS: the widget was deleted by hand) are history: they follow the data choice.
    $orphanRecords = $scan.Generated.Count -eq 0 -and $scan.Records.Count -gt 0
    if ($orphanRecords -and -not $hasHistory) {
        $keepData = (Read-Choice '--keep-data' '--delete-data' 'canvas-import records (no widget left): 1 = keep (moved out of the project), 2 = delete' '1') -eq 1
    }
    if ($scan.Generated.Count -gt 0) {
        $answer = Read-Choice '--keep-generated' '--delete-generated' 'Widgets made by canvas-import (they stop working without DwoCanvas): 1 = keep in the project, 2 = delete' '0'
        if ($answer -eq 0) { Fail 'Uninstall stopped. Choose what happens to the widgets made by canvas-import: --keep-generated or --delete-generated.' }
        $keepGenerated = $answer -eq 1
    }
    $cleanRefs = -not ($Rest -contains '--keep-references')

    $stamp = (Split-Path -Leaf $Project) + '-' + (Get-Date).ToString('yyyyMMdd-HHmmss')
    $keepDir = Join-Path $AppDataDir "uninstalled\$stamp"
    $backupDir = Join-Path $keepDir 'backup'

    # 1. Project files that name the plugins (backed up first).
    if ($cleanRefs) {
        $uprojectRel = (@(Get-ChildItem -Path $Project -Filter *.uproject -File)[0]).Name
        if ($scan.Uproject.Count -gt 0) {
            Backup-ProjectFile $uprojectRel $backupDir
            Remove-UprojectEntries $scan.Uproject
            Say "Removed from $uprojectRel Plugins: $($scan.Uproject -join ', ')"
        }
        foreach ($group in ($scan.BuildCs | Group-Object File)) {
            Backup-ProjectFile $group.Name $backupDir
            foreach ($hit in $group.Group) { Remove-BuildCsDep $group.Name $hit.Module }
            Say "Removed from $($group.Name): $(@($group.Group | ForEach-Object { $_.Module }) -join ', ')"
        }
        foreach ($c in $scan.Configs) { Backup-ProjectFile $c $backupDir; Move-OrDelete $c $false $keepDir; Say "Removed $c" }
        if ($scan.EditorIni.Count -gt 0) {
            foreach ($h in $scan.EditorIni) { Backup-ProjectFile $h.File $backupDir }
            Remove-EditorIniLines $scan.EditorIni
            Say "Removed dwookit module entries from the editor settings ($(@($scan.EditorIni | ForEach-Object { $_.File }) -join ', '))."
        }
    }

    # 1b. DwoBuilder: this project's Jenkins job and the git hooks (Jenkins itself is per PC and stays).
    if (Test-Path (Join-Path $ForgeDir 'ci.json')) {
        & (Join-Path $SystemDir 'tools\ci.ps1') -Command 'ci-job' -Project $Project -Rest @('--remove')
    }

    # 2. Plugins: checks already happened above, so remove unconditionally.
    $null = Remove-StateMonitor $true
    if ((Get-CanvasState) -eq 'managed') { $null = Remove-Canvas $true }
    if ((Test-Path $ConvertDest) -and (Test-Managed $ConvertDest)) { Remove-Folder $ConvertDest 'Plugins\__DwoConvert' }
    foreach ($d in @($AssistDest, $BaDest, $BridgeDest)) { if ((Test-Path $d) -and (Test-Managed $d)) { Remove-Folder $d (Split-Path -Leaf $d) } }
    Remove-Plugin

    # 3. Generated widgets and their import records.
    foreach ($g in $scan.Generated) { if (-not $keepGenerated) { Move-OrDelete $g $false $keepDir } }
    foreach ($r in $scan.Records) {
        if ($orphanRecords) { Move-OrDelete $r $keepData $keepDir }
        elseif (-not $keepGenerated) { Move-OrDelete $r $false $keepDir }
    }
    if ($scan.Generated.Count -gt 0) {
        if ($keepGenerated) { Say "Kept $($scan.Generated.Count) generated widget(s); they need DwoCanvas to open." }
        else { Say "Deleted $($scan.Generated.Count) generated widget(s) and the import records." }
    }

    # 4. Run history, reports, files dwookit runs left, test leftovers.
    if ($keepData -and (Test-Path $DataDir)) {
        New-Item -ItemType Directory -Force $keepDir | Out-Null
        Move-Item $DataDir (Join-Path $keepDir 'data')
    }
    foreach ($f in $scan.Created) { Move-OrDelete $f $keepData $keepDir }
    foreach ($a in $scan.Artifacts) {
        $isTest = $a -like 'Content\*' -or $a -like '*Tests'
        Move-OrDelete $a ($keepData -and -not $isTest) $keepDir
    }
    if ($keepData) { Say "Run history and reports kept at $keepDir" } elseif ($hasHistory) { Say 'Run history and reports deleted.' }
    if ($cleanRefs -and (Test-Path $backupDir)) { Say "Backup of edited project files: $backupDir" }

    # 5. Agent registrations of DwoBridge (the agent's own settings), agent pointer files, attach state, launcher, exclude block.
    if (@(Get-BridgeRegistered).Count) { $null = Invoke-BridgePy @('unregister', 'all') }
    if ($scan.Agent.Count) { & python (Join-Path $SystemDir 'tools\lens_agent.py') remove --project $Project --backup (Join-Path $keepDir 'instructions') }
    $cleared = Clear-ExcludeBlock
    Set-Location $Project
    if (Test-Path $ForgeDir) {
        Get-ChildItem $ForgeDir -Recurse -Force -File | ForEach-Object { if ($_.IsReadOnly) { $_.IsReadOnly = $false } }
        Remove-Folder $ForgeDir '__dwookit'
    }
    Remove-LegacyLeftovers
    # A launcher run by itself deletes its own file after this script returns.
    if ($env:DWOOKIT_FROM_BAT -ne '1' -and (Test-Path $LauncherPath)) { Remove-Item -Force $LauncherPath }
    $plugins = Join-Path $Project 'Plugins'
    $existed = $state -and $state.PSObject.Properties['pluginsFolderExisted'] -and [bool]$state.pluginsFolderExisted
    if (-not $existed -and (Test-Path $plugins) -and -not (Get-ChildItem -Force $plugins)) { Remove-Item -Force $plugins }
    if ($cleared) { Say 'Exclude entries removed.' }

    # 6. Verify with a fresh scan.
    $after = Get-UninstallScan
    $left = @()
    $left += $after.Plugins
    $running = @($LegacyGens | Where-Object { $_.FromBat } | ForEach-Object { Split-Path -Leaf $_.Launcher })
    $left += @($after.Launchers | Where-Object { -not ($_ -eq '__dwookit.bat' -and $env:DWOOKIT_FROM_BAT -eq '1') -and $_ -notin $running })
    if ($after.Exclude) { $left += "exclude block in $($after.Exclude)" }
    $left += @($after.Agent)
    if (Test-Path $ForgeDir) { $left += '__dwookit' }
    $left += @($after.Artifacts)
    if ($cleanRefs) { $left += @($after.Uproject | ForEach-Object { ".uproject entry $_" }) + @($after.BuildCs | ForEach-Object { "$($_.Module) in $($_.File)" }) + @($after.Configs) }
    if (-not $keepGenerated) { $left += @($after.Generated) + @($after.Records) }
    if ($left.Count -gt 0) { Say "Uninstalled, but these remain: $($left -join ', ')"; exit 3 }
    if ($scan.CodeUses.Count -gt 0) {
        Say "Uninstalled. Project code still names the plugins in $($scan.CodeUses.Count) place(s) listed above; edit them before building."
        exit 0
    }
    $vcs = Get-Vcs
    if ($vcs.Kind -ne 'none' -and $state -and $state.gitStatusBeforeAttach -ne $null -and -not $keepGenerated -and $scan.Uproject.Count -eq 0 -and $scan.BuildCs.Count -eq 0) {
        $now = (@((Get-ProjectStatus) -split "`n") | Where-Object { $_ -and $_ -notmatch '__dwo-(forge|lens)\.bat"?$' -and $_ -notmatch 'Plugins/DwoCanvas/' }) -join "`n"
        $before = (@("$($state.gitStatusBeforeAttach)" -split "`n") | Where-Object { $_ -and $_ -notmatch 'Plugins/DwoCanvas/' }) -join "`n"
        if ($now -ne $before) { Say 'Uninstalled. No dwookit files remain; git status differs from before attach (your own changes since then). Review: git status'; exit 0 }
        Say 'Uninstalled. No dwookit files remain and git status matches the state before attach.'
    } else {
        Say 'Uninstalled. No dwookit files remain in the project.'
    }
}

# Every command first migrates what dwo-Lens 1.x left in the project ('tools' does not touch a project).
# 'bridge serve' is the MCP server: an agent reads its stdout, so nothing else may write there.
if ($Command -eq 'bridge' -and $Rest.Count -and "$($Rest[0])" -eq 'serve') { Invoke-Bridge }
if ($Command -notin @('tools', 'tool', 'library', 'personal', 'path', 'help') -and $Command -notlike 'ci-*') { Invoke-Migration }
if ($Command -notin @('tools', 'tool', 'library', 'personal', 'path', 'help', 'uninstall', 'detach', 'connect', 'attach', 'update') -and $Command -notlike 'ci-*') { Sync-ConnectionFiles }

switch ($Command) {
    'connect' { Invoke-Attach 'connect' }
    'attach'  { Invoke-Attach 'attach' }
    'tool'    { Invoke-Tool }
    'update'  { Invoke-Attach 'update' }
    'status'  { Invoke-Status }
    'doctor'  { if (-not (Invoke-Doctor)) { exit 1 } }
    'analyze' { Invoke-Analyze }
    'bp'      { Invoke-Bp }
    'ctx'     { Invoke-Ctx }
    'native'  { Invoke-Native }
    'convert' { Invoke-Native }
    'assist'  { Invoke-Assist }
    'bridge'  { Invoke-Bridge }
    'editor-task' { Invoke-EditorTask }
    'agent'   { Invoke-Agent }
    'library' { Invoke-Library }
    'personal' { Invoke-Personal }
    'path'    { Invoke-Path }
    'live'    { Invoke-Live }
    'live-ingest' { Invoke-LiveIngest }
    'compile' { Invoke-Compile }
    'package' { Invoke-Package }
    { $_ -like 'ci-*' } {
        # DwoBuilder lives in ci.ps1 (machine-wide Jenkins + this project's job and git hooks).
        & (Join-Path $SystemDir 'tools\ci.ps1') -Command $Command -Project $Project -Rest $Rest
        exit $LASTEXITCODE
    }
    'verify'  { Invoke-Verify }
    'logs'    { Invoke-Logs }
    'smoke'   { Invoke-Smoke }
    'perf'    { Invoke-Perf }
    'sizes'   { Invoke-Sizes }
    'trace'   { Invoke-Trace }
    'play'    { Invoke-Play }
    'sm-record' { Invoke-SmRecord }
    'help'    { Invoke-Help }
    'tools'   { Invoke-ToolList }
    'sm-install' { Invoke-SmInstall }
    'sm-remove'  { Invoke-SmRemove }
    # same as tool install|remove canvas, so the agents' reserved folders get or lose the DwoCanvas skill right away
    'canvas-install'  { Invoke-ToolAction 'install' 'canvas' }
    'canvas-remove'   { Invoke-ToolAction 'remove' 'canvas' }
    'canvas-import'   { Invoke-CanvasImport }
    'canvas-validate' { Invoke-CanvasValidate }
    'gui'     { & (Join-Path $SystemDir 'tools\gui.ps1') -SystemDir $SystemDir -Project $Project -ForgeHome $SystemDir }
    'uninstall' { Invoke-Uninstall }
    'detach'  { Invoke-Uninstall }
}

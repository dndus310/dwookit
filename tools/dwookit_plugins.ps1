# Plugin builds of dwookit.ps1 (dot-sourced): the source hash of a dwookit plugin, the plugins it is built against,
# and one build per engine version and source hash, cached under %LOCALAPPDATA%\dwookit\plugin-cache and reused by
# every project. Installing a tool copies a cached build into the project (the tool's own Install-* function).

# ---------------------------------------------------------------- plugin builds (shared by every provided tool)
# Build products a developer may have next to the plugin source; never part of the hash or the build input.
$PluginBuildDirs = @('Binaries', 'Intermediate', 'Saved', '__pycache__')

function Get-PluginSourceFiles([string]$Src) {
    return Get-ChildItem -Recurse -File $Src | Where-Object {
        $rel = $_.FullName.Substring($Src.Length + 1)
        -not ($PluginBuildDirs | Where-Object { $rel -like "$_\*" -or $rel -like "*\$_\*" })
    }
}

function Get-PluginSourceHash([string]$Name = 'DwoLensInspector') {
    $src = Join-Path $SystemDir "plugin\$Name"
    $sha = [Security.Cryptography.SHA256]::Create()
    $sb = New-Object System.Text.StringBuilder
    Get-PluginSourceFiles $src | Sort-Object FullName | ForEach-Object {
        $rel = $_.FullName.Substring($src.Length)
        $h = (Get-FileHash -Algorithm SHA256 $_.FullName).Hash
        [void]$sb.Append("$rel=$h;")
    }
    $bytes = $sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($sb.ToString()))
    return (($bytes | ForEach-Object { $_.ToString('x2') }) -join '').Substring(0, 12)
}

function Get-PluginDeps([string]$Name) {
    # Other dwookit plugins this one needs (its .uplugin "Plugins" list): DwoCanvas needs DwoCanvasRuntime.
    $file = Join-Path $SystemDir "plugin\$Name\$Name.uplugin"
    if (-not (Test-Path $file)) { return @() }
    $json = Get-Content -Raw -Encoding UTF8 $file | ConvertFrom-Json
    if (-not $json.PSObject.Properties['Plugins']) { return @() }
    return @($json.Plugins | ForEach-Object { "$($_.Name)" } | Where-Object { Test-Path (Join-Path $SystemDir "plugin\$_\$_.uplugin") })
}

function Get-PluginBuildHash([string]$Name) {
    # The source hash, plus the hashes of the dwookit plugins it is built against (their headers are compiled in).
    $deps = @(Get-PluginDeps $Name)
    if ($deps.Count -eq 0) { return Get-PluginSourceHash $Name }
    return Get-TextHash ("$Name=$(Get-PluginSourceHash $Name);" + (($deps | ForEach-Object { "$_=$(Get-PluginSourceHash $_)" }) -join ';'))
}

function Copy-PluginSource([string]$Src, [string]$Dest) {
    foreach ($f in (Get-PluginSourceFiles $Src)) {
        $target = Join-Path $Dest $f.FullName.Substring($Src.Length + 1)
        New-Item -ItemType Directory -Force (Split-Path -Parent $target) | Out-Null
        Copy-Item $f.FullName $target
    }
}

# Builds plugin\<Name> once per engine version and source hash, cached under %LOCALAPPDATA%\dwookit\plugin-cache.
# $Module is the editor module whose DLL proves the build worked. A plugin on its own is built with RunUAT
# BuildPlugin. BuildPlugin copies only that plugin into its host project, so a plugin that needs another dwookit
# plugin (DwoCanvas needs DwoCanvasRuntime) is built the same way by hand: a host project holding both, then
# UnrealBuildTool for the editor (an editor-only plugin has nothing to build for the game).
function Get-PluginBuild($Engine, [string]$Name = 'DwoLensInspector', [string]$Module = '', [hashtable]$Extra = @{}, [string]$ExtraKey = '') {
    # $Extra: plugins from outside dwookit it is built against (name -> folder; DwoAssist needs the user's Blueprint
    # Assist), copied into the host project only. $ExtraKey (their versions) goes into the cache key.
    if (-not $Module) { $Module = $Name }
    $deps = @(Get-PluginDeps $Name)
    $hash = Get-PluginBuildHash $Name
    if ($ExtraKey) { $hash = Get-TextHash "$hash;$ExtraKey" }
    $cacheRoot = Join-Path $AppDataDir 'plugin-cache'
    $cache = Join-Path $cacheRoot "$($Engine.Version)-$Name-$hash"
    $dll = Join-Path $cache "Binaries\Win64\UnrealEditor-$Module.dll"
    if (Test-Path $dll) { return [pscustomobject]@{ Dir = $cache; Hash = $hash } }

    Say "Building $Name for UE $($Engine.Version) (first time for this engine/plugin version, takes a few minutes)..."
    $staging = Join-Path $cacheRoot "staging-$Name-$hash"
    if (Test-Path $staging) { Remove-Item -Recurse -Force $staging }
    $logDir = if (Test-Path $ForgeDir) { Join-Path $DataDir 'logs' } else { Join-Path $cacheRoot 'logs' }
    $log = Join-Path $logDir "build-$Name.log"
    New-Item -ItemType Directory -Force $logDir | Out-Null
    # Build from a copy: BuildPlugin writes files (Config/FilterPlugin.ini) into the plugin folder,
    # and the install folder must stay as shipped.
    $src = Join-Path $SystemDir "plugin\$Name"
    $srcCopy = Join-Path $cacheRoot "src-$Name-$hash"
    if (Test-Path $srcCopy) { Remove-Item -Recurse -Force $srcCopy }
    if ($deps.Count -eq 0 -and $Extra.Count -eq 0) {
        Copy-PluginSource $src $srcCopy
        $uplugin = Join-Path $srcCopy "$Name.uplugin"
        $buildCmd = "`"$($Engine.RunUAT)`" BuildPlugin -Plugin=`"$uplugin`" -Package=`"$staging`" -HostPlatforms=Win64 -TargetPlatforms=Win64"
    } else {
        $hostProject = Join-Path $srcCopy 'HostProject.uproject'
        foreach ($p in @($Name) + $deps) { Copy-PluginSource (Join-Path $SystemDir "plugin\$p") (Join-Path $srcCopy "Plugins\$p") }
        foreach ($k in $Extra.Keys) {
            $to = Join-Path $srcCopy "Plugins\$k"
            New-Item -ItemType Directory -Force $to | Out-Null
            Get-ChildItem -Force $Extra[$k] | Where-Object { $_.Name -notin @('Intermediate', 'Saved', '.git') } | ForEach-Object { Copy-Item -Recurse $_.FullName $to }
        }
        [IO.File]::WriteAllText($hostProject, "{ `"FileVersion`": 3, `"Plugins`": [ { `"Name`": `"$Name`", `"Enabled`": true } ] }", $Utf8)
        $uplugin = Join-Path $srcCopy "Plugins\$Name\$Name.uplugin"
        $buildBat = Join-Path $Engine.Root 'Engine\Build\BatchFiles\Build.bat'
        $buildCmd = "`"$buildBat`" UnrealEditor Win64 Development -Project=`"$hostProject`" -Plugin=`"$uplugin`" -NoUBTMakefiles -NoHotReload"
    }
    & cmd /c "$buildCmd > `"$log`" 2>&1"
    $code = $LASTEXITCODE
    # Another UnrealBuildTool (an editor's build, another plugin build) can hold its shared rules assembly for a moment,
    # or its machine-wide lock for the whole build (ConflictingInstance): wait for it, up to about 20 minutes.
    for ($try = 1; $try -le 40 -and $code -ne 0 -and (Test-Path $log) -and
         (Select-String -Path $log -Pattern 'being used by another process|ConflictingInstance' -Quiet); $try++) {
        if ($try -eq 1) { Say "The build tools are busy with another build; waiting for it to finish..." }
        Start-Sleep -Seconds 30
        Remove-Item -Recurse -Force $staging -ErrorAction SilentlyContinue
        & cmd /c "$buildCmd > `"$log`" 2>&1"
        $code = $LASTEXITCODE
    }
    if (($deps.Count -gt 0 -or $Extra.Count -gt 0) -and $code -eq 0) {
        # The package is the built plugin folder: source, Binaries, Config and the rest, without Intermediate.
        $built = Join-Path $srcCopy "Plugins\$Name"
        New-Item -ItemType Directory -Force $staging | Out-Null
        Get-ChildItem -Force $built | Where-Object { $_.Name -notin @('Intermediate', 'Saved') } | ForEach-Object { Copy-Item -Recurse $_.FullName $staging }
    }
    Remove-Item -Recurse -Force $srcCopy -ErrorAction SilentlyContinue
    if ($code -ne 0 -or -not (Test-Path (Join-Path $staging "Binaries\Win64\UnrealEditor-$Module.dll"))) {
        if (Test-Path $log) { Select-String -Path $log -Pattern ': (fatal )?error ' | Select-Object -First 5 | ForEach-Object { Write-Host "    $($_.Line.Trim())" -ForegroundColor Red } }
        Remove-Item -Recurse -Force $staging -ErrorAction SilentlyContinue
        Fail "Plugin build failed. See $log"
    }
    if (Test-Path $cache) { Remove-Item -Recurse -Force $cache }
    Move-Item $staging $cache
    return [pscustomobject]@{ Dir = $cache; Hash = $hash }
}

function Set-PluginRulesTime([string]$Dest) {
    # Copy-Item keeps a file's write time, and UnrealBuildTool recompiles a project's module rules only when a
    # *.Build.cs is newer than its rules assembly. A changed Build.cs that is older than the project's last build
    # would be ignored (its new module dependencies missing at link time), so installed ones count as written now.
    $now = Get-Date
    Get-ChildItem -Recurse -File -Filter *.Build.cs $Dest -ErrorAction SilentlyContinue | ForEach-Object { $_.LastWriteTime = $now }
}

function Copy-PluginExtras([string]$Name, [string]$Dest) {
    # BuildPlugin packages only Binaries, Source, Content, Resources and what FilterPlugin.ini lists. Everything else
    # the plugin ships next to them is needed at run time too: Config\Engine.ini carries [CoreRedirects],
    # DwoCanvas reads Schema\*.json while importing, and README/Samples belong with the plugin. Copy whatever the
    # build output lacks from the shipped source (never overwriting built files).
    $src = Join-Path $SystemDir "plugin\$Name"
    foreach ($item in (Get-ChildItem -Force $src)) {
        if ($PluginBuildDirs -contains $item.Name) { continue }
        $target = Join-Path $Dest $item.Name
        if (-not $item.PSIsContainer) { if (-not (Test-Path $target)) { Copy-Item $item.FullName $target }; continue }
        foreach ($f in (Get-PluginSourceFiles $item.FullName)) {
            $t = Join-Path $target $f.FullName.Substring($item.FullName.Length + 1)
            if (Test-Path $t) { continue }
            New-Item -ItemType Directory -Force (Split-Path -Parent $t) | Out-Null
            Copy-Item $f.FullName $t
        }
    }
}

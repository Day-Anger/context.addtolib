# build_zip.ps1 — сборка релизного zip без Python (только .NET, есть в любой Windows).
# Запуск: build_zip.bat (или powershell -ExecutionPolicy Bypass -File build_zip.ps1 [-Suffix r12])
# Результат: Target/context.addtolib-<version>[-suffix].zip (первая запись — папка
# context.addtolib/). Версия читается из addon.xml; суффикс даёт уникальное имя
# (обход устаревших кэшей Kodi, ключеванных по URL zip).
# ВНИМАНИЕ: .NET-сборка может не установиться в Kodi (см. build_zip.bat);
# предпочтителен python build_zip.py.
param([string]$Suffix = '')

$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent $MyInvocation.MyCommand.Path

# D6: версия из addon.xml, не хардкод
$addonXml = Get-Content -LiteralPath (Join-Path $root 'addon.xml') -Raw -Encoding UTF8
if ($addonXml -notmatch '<addon\b[^>]*\bversion="([^"]+)"') {
    throw 'build_zip.ps1: no version attribute in addon.xml'
}
$version = $Matches[1]
$name = if ($Suffix) { "context.addtolib-$version-$Suffix.zip" } else { "context.addtolib-$version.zip" }
$out = Join-Path $root "Target\$name"

$manifestPath = Join-Path $root 'build_exclusions.json'
$manifest = Get-Content -LiteralPath $manifestPath -Raw -Encoding UTF8 | ConvertFrom-Json
$excludeDirs = @($manifest.dirs)
$excludeFiles = @($manifest.files)

if (Test-Path -LiteralPath $out) { Remove-Item -LiteralPath $out -Force }
New-Item -ItemType Directory -Force -Path (Split-Path $out) | Out-Null

Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem

$zip = [System.IO.Compression.ZipFile]::Open($out, 'Create')
try {
    # папка аддона первой записью — требование Kodi (AddonInstaller.cpp)
    $zip.CreateEntry('context.addtolib/') | Out-Null

    Get-ChildItem -LiteralPath $root -Recurse -File | ForEach-Object {
        $rel = $_.FullName.Substring($root.Length + 1)
        $parts = $rel -split '[\\/]'
        foreach ($p in $parts) {
            if ($excludeDirs -ccontains $p) { return }
        }
        if ($excludeFiles -contains $_.Name) { return }
        $entry = 'context.addtolib/' + $rel.Replace('\', '/')
        [System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, $_.FullName, $entry, 'Optimal') | Out-Null
    }
} finally {
    $zip.Dispose()
}

Write-Host ("OK: {0} ({1} bytes)" -f $out, (Get-Item -LiteralPath $out).Length)

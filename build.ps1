<#
.SYNOPSIS
  AutoPlant Zero-Python Standalone Batch Builder (Windows PowerShell)
.DESCRIPTION
  Executes multi-threaded batch SVG compilation, unified preset/custom .puml theme rendering,
  dual-theme output, and .zip packaging using ONLY Java + utils/src/plantuml.jar (0 Python required).
.EXAMPLE
  .\build.ps1
  .\build.ps1 --theme vermilion_paper --dual
  .\build.ps1 --import-theme .\my_brand.puml --dual --zip .\dist\brand_svgs.zip
  .\build.ps1 --list-themes
#>
$ErrorActionPreference = "Stop"
$RootDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$JarPath = Join-Path $RootDir "utils\src\plantuml.jar"
$JavaSrc = Join-Path $RootDir "scripts\AutoPlantStandalone.java"

if (-not (Get-Command java -ErrorAction SilentlyContinue)) {
    Write-Error "Java 11+ runtime ('java') is required in PATH to execute PlantUML standalone batch builds."
    exit 1
}
if (-not (Test-Path $JarPath)) {
    Write-Error "Missing bundled PlantUML engine at $JarPath"
    exit 1
}

Push-Location $RootDir
try {
    try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch {}
    & java "-Dfile.encoding=UTF-8" "-Dsun.stdout.encoding=UTF-8" "-Dsun.stderr.encoding=UTF-8" -cp $JarPath $JavaSrc @args
    exit $LASTEXITCODE
} finally {
    Pop-Location
}

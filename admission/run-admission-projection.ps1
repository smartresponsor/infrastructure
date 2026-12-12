param(
    [Parameter(Mandatory=$true)][string] $CatalogRoot,
    [Parameter(Mandatory=$true)][string] $PolicyRoot
)
$ErrorActionPreference='Stop'
& (Join-Path $PSScriptRoot 'console-tool-admission-projection.ps1') -Mode write -CatalogRoot $CatalogRoot -PolicyRoot $PolicyRoot
if($LASTEXITCODE -ne 0){exit $LASTEXITCODE}

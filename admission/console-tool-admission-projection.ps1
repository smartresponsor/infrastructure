param(
    [ValidateSet('check','write')]
    [string] $Mode = 'check',
    [Parameter(Mandatory=$true)][string] $CatalogRoot,
    [Parameter(Mandatory=$true)][string] $PolicyRoot
)
$ErrorActionPreference = 'Stop'
$catalog = (Resolve-Path -LiteralPath $CatalogRoot).Path
$policy = (Resolve-Path -LiteralPath $PolicyRoot).Path
$node = (Get-Command node -CommandType Application -ErrorAction Stop).Source
$arg = if ($Mode -eq 'write') { '--write' } else { '--check' }
& $node (Join-Path $PSScriptRoot 'console-tool-admission-projection-cli.mjs') $arg $catalog $policy
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

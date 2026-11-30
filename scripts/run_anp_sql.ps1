param([Parameter(Mandatory)][string]$SqlFile)
$ErrorActionPreference = 'Stop'
Import-Module Microsoft.PowerShell.Security -ErrorAction Stop
$resolved = (Resolve-Path -LiteralPath $SqlFile).Path
if (-not $resolved.StartsWith('C:\', [StringComparison]::OrdinalIgnoreCase)) { throw 'SQL precisa estar na unidade C:.' }
$wslSql = '/mnt/c/' + $resolved.Substring(3).Replace('\', '/')
$vaultPath = Join-Path $env:LOCALAPPDATA 'BotaliBackup\credentials.json'
if (-not (Test-Path -LiteralPath $vaultPath)) { throw 'Cofre local do backup ausente.' }
$vault = Get-Content -LiteralPath $vaultPath -Raw | ConvertFrom-Json
$secure = ConvertTo-SecureString -String $vault.database_password
$pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
try {
    $password = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer)
    $runner = Join-Path $PSScriptRoot 'run_anp_sql.sh'
    $wslRunner = '/mnt/' + $runner.Substring(0, 1).ToLower() + $runner.Substring(2).Replace('\', '/')
    $password | wsl.exe -d Ubuntu --user ningas --exec bash $wslRunner $wslSql
    if ($LASTEXITCODE -ne 0) { throw "SQL ANP falhou: $resolved" }
} finally {
    $password = $null
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer)
}

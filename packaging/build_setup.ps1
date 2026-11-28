# Gera dist\AlflorStudio-<versão>-Setup.exe: instalador gráfico (C#, csc.exe do Windows) + zip anexado.
# Uso: powershell -ExecutionPolicy Bypass -File packaging\build_setup.ps1 -Zip dist\AlflorStudio-0.3.1-win64.zip -Version 0.3.1
param([Parameter(Mandatory)] [string]$Zip, [Parameter(Mandatory)] [string]$Version)
$ErrorActionPreference = 'Stop'
$here = $PSScriptRoot
$root = Split-Path $here -Parent
$csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not (Test-Path $csc)) { $csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework\v4.0.30319\csc.exe' }
$work = Join-Path $root 'build\setup'
New-Item -ItemType Directory -Force $work | Out-Null
$v4 = ($Version -split '\.' | Select-Object -First 3) -join '.'
Set-Content (Join-Path $work 'version.cs') -Encoding UTF8 -Value @"
[assembly: System.Reflection.AssemblyVersion("$v4.0")]
[assembly: System.Reflection.AssemblyFileVersion("$v4.0")]
[assembly: System.Reflection.AssemblyInformationalVersion("$Version")]
"@
$stub = Join-Path $work 'stub.exe'
$icon = Join-Path $root 'build\alflor_studio.ico'
$fw = Split-Path $csc -Parent
& $csc /nologo /target:winexe /optimize+ /codepage:65001 "/out:$stub" "/win32icon:$icon" "/win32manifest:$(Join-Path $here 'setup\setup.manifest')" `
    "/r:$fw\System.IO.Compression.dll" "/r:$fw\System.IO.Compression.FileSystem.dll" /r:System.Windows.Forms.dll /r:System.Drawing.dll `
    (Join-Path $here 'setup\AlflorSetup.cs') (Join-Path $work 'version.cs')
if ($LASTEXITCODE -ne 0) { throw "csc falhou ($LASTEXITCODE)" }
$out = Join-Path (Split-Path $Zip -Parent) "AlflorStudio-$Version-Setup.exe"
$fs = [IO.File]::Create($out)
try {
    foreach ($part in @($stub, $Zip)) {
        $in = [IO.File]::OpenRead($part); try { $in.CopyTo($fs, 4MB) } finally { $in.Dispose() }
    }
    $len = (Get-Item $Zip).Length
    $fs.Write([BitConverter]::GetBytes([int64]$len), 0, 8)
    $magic = [Text.Encoding]::ASCII.GetBytes('ALFLORZ1')
    $fs.Write($magic, 0, 8)
} finally { $fs.Dispose() }
$mb = [math]::Round((Get-Item $out).Length / 1MB, 1)
Write-Host "== instalador: $out ($mb MB)"

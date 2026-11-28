# Desinstala o Alflor Studio deste utilizador. As definições (%APPDATA%\AlflorStudio) e as
# fotos/vídeos gravados NÃO são apagados.
# a pasta onde este script está (o instalador gráfico permite escolher outra pasta)
$dst = $PSScriptRoot
if (-not (Test-Path (Join-Path $dst 'Alflor Studio.exe'))) {
    Write-Host 'Este script tem de estar na pasta do Alflor Studio instalado.' -ForegroundColor Red
    exit 1
}
Get-Process -Name 'Alflor Studio' -ErrorAction SilentlyContinue | ForEach-Object { $_.CloseMainWindow() | Out-Null }
Start-Sleep 2
foreach ($lnk in @((Join-Path ([Environment]::GetFolderPath('Desktop')) 'Alflor Studio.lnk'),
                   (Join-Path ([Environment]::GetFolderPath('Programs')) 'Alflor Studio.lnk'))) {
    Remove-Item $lnk -ErrorAction SilentlyContinue
}
Remove-Item 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\AlflorStudio' -Recurse -ErrorAction SilentlyContinue
# a pasta é apagada depois de este script terminar (o próprio script está lá dentro)
Start-Process cmd -ArgumentList '/c', "timeout /t 2 /nobreak >nul & rmdir /s /q `"$dst`"" -WindowStyle Hidden
Write-Host 'Alflor Studio desinstalado. As suas definições e gravações foram mantidas.'

# Narração do tutorial com a voz pt-PT do Windows (OneCore, offline): um WAV por cena.
# Uso: powershell -ExecutionPolicy Bypass -File tools\tutorial\tts.ps1 -Roteiro tools\tutorial\roteiro.json -Saida <pasta>
param([Parameter(Mandatory)] [string]$Roteiro, [Parameter(Mandatory)] [string]$Saida, [double]$Ritmo = 1.0)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[void][Windows.Media.SpeechSynthesis.SpeechSynthesizer, Windows.Media.SpeechSynthesis, ContentType = WindowsRuntime]
[void][Windows.Storage.Streams.DataReader, Windows.Storage.Streams, ContentType = WindowsRuntime]
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($op, [type]$t) { $task = $asTask.MakeGenericMethod($t).Invoke($null, @($op)); $task.Wait(-1) | Out-Null; $task.Result }

$synth = New-Object Windows.Media.SpeechSynthesis.SpeechSynthesizer
$voice = [Windows.Media.SpeechSynthesis.SpeechSynthesizer]::AllVoices | Where-Object { $_.Language -eq 'pt-PT' } | Select-Object -First 1
if (-not $voice) { throw 'Não há voz pt-PT instalada (Definições › Hora e idioma › Voz).' }
$synth.Voice = $voice
$synth.Options.SpeakingRate = $Ritmo
New-Item -ItemType Directory -Force $Saida | Out-Null
$json = Get-Content $Roteiro -Raw -Encoding UTF8 | ConvertFrom-Json
foreach ($c in $json.cenas) {
    $stream = Await ($synth.SynthesizeTextToStreamAsync($(if ($c.fala) { $c.fala } else { $c.texto }))) ([Windows.Media.SpeechSynthesis.SpeechSynthesisStream])
    $size = [uint32]$stream.Size
    $reader = New-Object Windows.Storage.Streams.DataReader($stream.GetInputStreamAt(0))
    [void](Await ($reader.LoadAsync($size)) ([uint32]))
    $bytes = New-Object byte[] $size
    $reader.ReadBytes($bytes)
    $out = Join-Path $Saida ($c.id + '.wav')
    [IO.File]::WriteAllBytes($out, $bytes)
    Write-Host ("{0}: {1:N1} s" -f $c.id, (($size - 44) / [double][BitConverter]::ToUInt32($bytes, 28)))
}
Write-Host "voz: $($voice.DisplayName)"

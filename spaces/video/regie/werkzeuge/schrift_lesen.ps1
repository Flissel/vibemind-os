# Texterkennung von Windows, nur unter Windows PowerShell 5.1. Liest Bildpfade aus einer UTF-8-Datei und schreibt je
# Bild eine Zeile JSON {"text": "..."} als UTF-8, in der Reihenfolge der Datei. Exit 3: keine Sprache eingerichtet.
param([Parameter(Mandatory = $true)][string]$Datei)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType = WindowsRuntime]
$alsTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Wait-Ergebnis($vorgang, $typ) {
    $task = $alsTask.MakeGenericMethod($typ).Invoke($null, @($vorgang))
    $task.Wait()
    $task.Result
}

$leser = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if ($null -eq $leser) { exit 3 }
$ausgabe = [Console]::OpenStandardOutput()
foreach ($pfad in (Get-Content -LiteralPath $Datei -Encoding UTF8)) {
    $bild = Wait-Ergebnis ([Windows.Storage.StorageFile]::GetFileFromPathAsync($pfad)) ([Windows.Storage.StorageFile])
    $strom = Wait-Ergebnis ($bild.OpenAsync([Windows.Storage.FileAccessMode]::Read)) (
        [Windows.Storage.Streams.IRandomAccessStream])
    $decoder = Wait-Ergebnis ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($strom)) (
        [Windows.Graphics.Imaging.BitmapDecoder])
    $pixel = Wait-Ergebnis ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
    $gelesen = Wait-Ergebnis ($leser.RecognizeAsync($pixel)) ([Windows.Media.Ocr.OcrResult])
    $strom.Dispose()
    # ueber den Strom statt Write-Output: Die Konsole kodiert sonst nicht in UTF-8
    $zeile = [Text.Encoding]::UTF8.GetBytes((ConvertTo-Json -Compress @{ text = [string]$gelesen.Text }) + "`n")
    $ausgabe.Write($zeile, 0, $zeile.Length)
}
$ausgabe.Flush()
exit 0

# Misst aus der Distro heraus, aber OHNE Abteil, welche Dienste des PCs auf 127.0.0.1 ohne Schluessel antworten.
# Das ist die Liste fuer den Betreiber (Entwurf 5.5). Dass das Abteil sie alle sperrt, zeigt pruefen.ps1.
# Nur GET-Anfragen ohne Anmeldung. Das Ergebnis beschreibt diesen PC und gehoert nicht ins oeffentliche Repository.
# -Ports misst nur diese nach, etwa die, die beim ersten Mal nicht geantwortet haben.
param([Parameter(Mandatory)][string]$Ausgabe, [int[]]$Ports)
$ErrorActionPreference = 'Stop'
$env:WSL_UTF8 = '1'
$OutputEncoding = [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$Distro = 'vibemind-entwurf'
$wem = @{}
Get-NetTCPConnection -State Listen | ForEach-Object {
    $name = (Get-Process -Id $_.OwningProcess -ErrorAction Ignore).ProcessName
    $alt = $wem[[int]$_.LocalPort]
    $wem[[int]$_.LocalPort] = @{ prozess = (@($alt.prozess) + $name | Where-Object { $_ } | Select-Object -Unique)
                                 lauscht = (@($alt.lauscht) + $_.LocalAddress | Where-Object { $_ } | Select-Object -Unique) }
}
& wsl.exe -d $Distro -u root --cd / -- apk add -q --virtual messung python3
if ($LASTEXITCODE -ne 0) { throw 'python3 laesst sich nicht einspielen' }
try {
    Get-Content (Join-Path $PSScriptRoot 'dienste_messen.py') -Raw | & wsl.exe -d $Distro -u root --cd / -- sh -c 'cat > /tmp/dienste_messen.py'
    $zeilen = ($wem.Keys | Where-Object { -not $Ports -or $_ -in $Ports } | Sort-Object) -join "`n" | & wsl.exe -d $Distro -u entwurf --cd / -- python3 -I /tmp/dienste_messen.py
    if ($LASTEXITCODE -ne 0) { throw 'Messung fehlgeschlagen' }
} finally {
    & wsl.exe -d $Distro -u root --cd / -- sh -c 'rm -f /tmp/dienste_messen.py; apk del -q messung'
}
$ergebnis = $zeilen | ConvertFrom-Json | ForEach-Object {
    $_ | Add-Member prozess $wem[[int]$_.port].prozess -PassThru | Add-Member lauscht $wem[[int]$_.port].lauscht -PassThru
}
$ergebnis | ConvertTo-Json -Depth 6 | Set-Content $Ausgabe
$ergebnis | Group-Object urteil | Sort-Object Count -Descending | ForEach-Object { '{0,4}  {1}' -f $_.Count, $_.Name }

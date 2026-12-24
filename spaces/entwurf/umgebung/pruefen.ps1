# Prueft die eingerichtete Distro ohne Anmeldung, ohne Modell und ohne laufenden Dienst:
# Abschottung aus Sicht des Agenten, gegen die Ports, die gerade wirklich am PC lauschen.
$ErrorActionPreference = 'Stop'
$env:WSL_UTF8 = '1'
$Distro = 'vibemind-entwurf'
$ports = Get-NetTCPConnection -State Listen | Select-Object -ExpandProperty LocalPort -Unique | Sort-Object
$adressen = @('127.0.0.1', '10.0.2.2') + @(Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notmatch '^(127\.|169\.254\.)' } | Select-Object -ExpandProperty IPAddress)
# Alle Ports auf 127.0.0.1; auf den uebrigen Adressen genuegen die, die dort lauschen koennen.
$ziele = foreach ($a in $adressen) { foreach ($p in $ports) { "${a}:$p" } }
# Was vom PC aus selbst nicht antwortet, beweist nichts: nur Ziele behalten, die offen sind (10.0.2.2 gibt es nur im Abteil).
$offen = $ziele | ForEach-Object -ThrottleLimit 32 -Parallel {
    $teile = $_ -split ':'
    if ($teile[0] -eq '10.0.2.2') { $_; return }
    $c = [Net.Sockets.TcpClient]::new()
    try { if ($c.ConnectAsync($teile[0], [int]$teile[1]).Wait(700) -and $c.Connected) { $_ } } catch {} finally { $c.Dispose() }
}
($offen | Sort-Object) -join "`n" | & wsl.exe -d $Distro -u root --cd / -- sh -c "tr -d '\r' > /usr/local/lib/vibemind/pc-ziele.txt"
& wsl.exe -d $Distro -u root --cd / -- /usr/local/lib/vibemind/abteil.sh probe /usr/local/lib/vibemind/probe.sh
$stand = $LASTEXITCODE
& wsl.exe -d $Distro -u root --cd / -- rm -f /usr/local/lib/vibemind/pc-ziele.txt
exit $stand

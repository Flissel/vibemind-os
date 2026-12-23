# Startet Open Design in seinem Abteil und laeuft im Vordergrund, bis es endet. Ende: stoppen.ps1 oder Strg+C.
# Den Schluessel liest es aus OD_API_TOKEN oder der Datei in OD_API_TOKEN_FILE, demselben wie der Entwurfsdienst.
# Er geht ueber die Standardeingabe in die Distro, nie ueber die Kommandozeile, und wird dort nicht gespeichert.
$ErrorActionPreference = 'Stop'
$schluessel = if ($env:OD_API_TOKEN_FILE) { (Get-Content $env:OD_API_TOKEN_FILE -Raw).Trim() } else { "$env:OD_API_TOKEN".Trim() }
if ($schluessel.Length -lt 16) { [Console]::Error.WriteLine('OD_API_TOKEN fehlt oder ist kuerzer als 16 Zeichen'); exit 2 }
if (Get-NetTCPConnection -LocalPort 7456 -State Listen -ErrorAction Ignore) { [Console]::Error.WriteLine('Port 7456 ist belegt'); exit 2 }
$schluessel | & wsl.exe -d vibemind-entwurf -u root --cd / -- /usr/local/lib/vibemind/abteil.sh dienst
exit $LASTEXITCODE

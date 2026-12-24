# Richtet die WSL2-Distro `vibemind-entwurf` ein oder zieht sie nach: Open Design ohne Oberflaeche und die Agenten-CLI,
# beide in der Fassung aus fassung.env. Braucht keine Adminrechte, beruehrt weder `.wslconfig` noch andere Distros,
# faehrt WSL nicht herunter, startet keinen Dienst und meldet die CLI nicht an.
#
#   pwsh -File einrichten.ps1 -Ordner E:\VibeMind\entwurf-werkstatt   # anlegen; der Ordner braucht rund 10 GB
#   pwsh -File einrichten.ps1                                         # vorhandene Distro nachziehen
param([string]$Ordner = (Join-Path $env:LOCALAPPDATA 'VibeMind\entwurf-werkstatt'), [double]$MindestensFreiGB = 6)

$ErrorActionPreference = 'Stop'
$env:WSL_UTF8 = '1'
$Distro = 'vibemind-entwurf'

$fassung = @{}
Get-Content (Join-Path $PSScriptRoot 'fassung.env') | Where-Object { $_ -match '^(\w+)=(.*)$' } | ForEach-Object { $fassung[$Matches[1]] = $Matches[2].Trim() }

function Speicher-Pruefen { param([string]$Schritt)
    $frei = (Get-CimInstance Win32_OperatingSystem).FreeVirtualMemory / 1MB
    "[{0:HH:mm:ss}] {1}: {2:N1} GB Speicherzusage frei" -f (Get-Date), $Schritt, $frei | Out-Host
    if ($frei -lt $MindestensFreiGB) { throw "Zu wenig Speicher fuer '$Schritt' (unter $MindestensFreiGB GB). Spaeter erneut starten, das Skript macht weiter." }
}
function Einspielen { param([string]$Name, [string]$Rechte = '644')
    $ziel = "/usr/local/lib/vibemind/$Name"
    (Get-Content (Join-Path $PSScriptRoot $Name) -Raw) | & wsl.exe -d $Distro -u root --cd / -- sh -c "mkdir -p /usr/local/lib/vibemind && tr -d '\r' > $ziel && chown root:root $ziel && chmod $Rechte $ziel"
    if ($LASTEXITCODE -ne 0) { throw "$Name nicht eingespielt" }
}
function Schritt { param([string]$Datei, [string]$Benutzer = 'root')
    & wsl.exe -d $Distro -u $Benutzer --cd / -- "/usr/local/lib/vibemind/$Datei" | Out-Host
    if ($LASTEXITCODE -ne 0) { throw "$Datei fehlgeschlagen ($LASTEXITCODE)" }
}

$vorhanden = (& wsl.exe -l -q | ForEach-Object { $_.Trim() }) -contains $Distro
if (-not $vorhanden) {
    Speicher-Pruefen 'Distro anlegen'
    New-Item -ItemType Directory -Force $Ordner | Out-Null
    $archiv = Join-Path $Ordner $fassung.ALPINE_DATEI
    Invoke-WebRequest "https://dl-cdn.alpinelinux.org/alpine/$($fassung.ALPINE_ZWEIG)/releases/x86_64/$($fassung.ALPINE_DATEI)" -OutFile $archiv -TimeoutSec 180
    if ((Get-FileHash $archiv -Algorithm SHA256).Hash.ToLower() -ne $fassung.ALPINE_SHA256) { throw 'Pruefsumme des Grundsystems stimmt nicht' }
    & wsl.exe --import $Distro (Join-Path $Ordner 'distro') $archiv --version 2 | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'wsl --import fehlgeschlagen' }
}

foreach ($name in 'fassung.env', 'netz.nft', 'app-config.json', 'vermittler.py', 'attrappe.py') { Einspielen $name }
foreach ($name in 'grundlage.sh', 'cli.sh', 'bauen.sh', 'einspielen.sh', 'abteil.sh', 'probe.sh', 'verkehr.sh', 'anmelden.sh') { Einspielen $name '755' }

Speicher-Pruefen 'Pakete'
Schritt 'grundlage.sh'
& wsl.exe --terminate $Distro | Out-Null   # wsl.conf gilt erst nach dem Neustart dieser einen Distro

Speicher-Pruefen 'CLI laden'
Schritt 'cli.sh'

$gebaut = (& wsl.exe -d $Distro -u root --cd / -- sh -c 'cat /opt/open-design/aktuell/COMMIT 2>/dev/null; true') -join ''
if ($gebaut.Trim() -ne $fassung.OD_COMMIT) {
    Speicher-Pruefen 'Open Design holen und bauen'
    & wsl.exe -d $Distro -u root --cd / -- apk add -q --virtual bauzeug pnpm make g++ python3
    if ($LASTEXITCODE -ne 0) { throw 'Bauwerkzeug nicht installiert' }
    Schritt 'bauen.sh' 'bau'
    Schritt 'einspielen.sh'
}
"Eingerichtet: $Distro, Open Design $($fassung.OD_TAG) ($($fassung.OD_COMMIT.Substring(0,8))), CLI $($fassung.CLI_FASSUNG). Als Naechstes: pruefen.ps1, dann die Anmeldung (README.md)."

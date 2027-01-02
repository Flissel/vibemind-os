<#
.SYNOPSIS
  Baut den Rowboat-Server ohne Oberflaeche (dist-headless) und uebertraegt ihn auf offload-vm.

.DESCRIPTION
  1. In -Quelle (apps/x des Betriebs-Checkouts): npm run deps, dann in apps/server npm run build:headless.
  2. Ohne -NurBauen: legt auf der VM ~/rowboat-headless/app und ~/rowboat-data (0700) an, falls sie fehlen,
     kopiert dist-headless nach -Ziel und Dockerfile, .dockerignore, compose.yml, start.sh,
     rowboat-firewall.nft eine Ebene darueber. Ein -Ziel im Arbeitsordner rowboat-data wird verweigert.
  3. Ohne -NurBauen ausserdem den Bau-Kontext des Claude-Shims nach ~/rowboat-headless/shim/:
     Dockerfile, start.sh, rowboat_shim_huelle.py aus shim/ hier, dazu als KOPIEN (nicht im Repo)
     claude_code_openai_shim.py und claude_code_openai_tools.py aus -ShimQuelle sowie
     scripts/claude_budget.py und config/agent_budget.yaml aus -BudgetRepo. Legt ~/rowboat-headless/budget
     (0700) an. Bricht vor dem Bauen ab, wenn eine Datei fehlt oder agent_budget.yaml rowboat-server nicht kennt.
  4. Ohne -NurBauen ausserdem den Bau-Kontext der Bedeutungssuche nach ~/rowboat-headless/wissen/:
     Dockerfile und requirements.txt aus wissen/ hier, das Paket spaces/rowboat/wissen_suche (*.py) nach
     wissen/wissen_suche/. Legt ~/rowboat-headless/wissen-index (0700) fuer den Index an.
  5. Ohne -NurBauen ausserdem die Disk-Skills skills/wissen-suchen/SKILL.md,
     skills/zentrale-werkzeuge/SKILL.md, skills/kurzvideo-konzept/SKILL.md,
     skills/strich-reel/SKILL.md, skills/song-reel/SKILL.md und skills/vorbilder/SKILL.md nach
     ~/rowboat-data/skills/<name>/ (nur diese Ordner; andere Skills bleiben unberuehrt). Von kurzvideo-konzept
     nur SKILL.md: die Muster-Bauanleitungen daneben legt der Betreiber selbst unter knowledge/Bauanleitungen/ ab.
  6. Ohne -NurBauen ausserdem den Bau-Kontext des Werkzeug-Containers (rowboat-werkzeuge) nach
     ~/rowboat-headless/werkzeuge/ (Dockerfile, server.py, github_lesen.py, gitea_lesen.py, pc_suche_relay.py,
     pc_browser_relay.py) sowie
     werkzeuge-zugang-eintragen.sh, werkzeuge-dienstschluessel.sh und mcp-eintrag.json nach ~/rowboat-headless/.
     Die Zugangsdatei dort legt dieses Skript NIE an (sie kommt nur per rowboat-zugang ueber ssh-stdin; den
     Dienstschluessel erzeugt werkzeuge-dienstschluessel.sh erst auf dem Rechner der Zentrale, README
     "Dienstschluessel einrichten").
  7. Ohne -NurBauen ausserdem den Bau-Kontext des Auftraege-Containers (rowboat-auftraege) nach
     ~/rowboat-headless/auftraege/ (Dockerfile, server.py, konzept_lesen.py, kurzvideo_lesen.py, strich_lesen.py,
     song_lesen.py) und legt
     ~/rowboat-headless/auftraege-log (0700) fuer das Protokoll an. Schluesseldateien und auftraege.env legt dieses Skript NIE an (README "Auftraege").
     Schluesseldateien heissen ueberall auftraege-zugang und sales-schluessel. Reihenfolge beim Ausrollen: SQL in Sales,
     Sales-Code, dieser Dienst mit --profile auftraege, zuletzt der mcp.json-Eintrag (README "Reihenfolge beim Ausrollen").
  8. Ohne -NurBauen ausserdem den Bau-Kontext der Vorbilder-Suche (rowboat-vorbilder) nach
     ~/rowboat-headless/vorbilder/ (Dockerfile und die sechs Module) und legt ~/rowboat-headless/vorbilder-daten (0700)
     fuer die Datenablage an, dazu ~/rowboat-headless/zahlen-daten (0700) fuer die Zahlen-Tafel (rowboat-zahlen). Schluesseldateien (vorbilder-zugang, youtube-schluessel), vorbilder.env, den Ordner
     knowledge/Vorbilder und die Hintergrund-Aufgabe legt dieses Skript NIE an (README "Vorbilder").
  Mit -NurWerkzeuge: kein npm-Bau; kopiert nur Schritt 6 plus compose.yml und .dockerignore.
  Mit -NurAuftraege: kein npm-Bau; kopiert nur Schritt 7 plus compose.yml, .dockerignore und mcp-eintrag.json.
  Mit -NurVorbilder: kein npm-Bau; kopiert nur Schritt 8 plus den Skill vorbilder, compose.yml, .dockerignore und
  mcp-eintrag.json.
  Mit -NurGedaechtnis: kein npm-Bau; kopiert den Bau-Kontext des Gedaechtnisses (gedaechtnis/: Dockerfile,
  requirements.txt, constraints.txt, start.sh) sowie die Kontexte von Shim (Schritt 3) und Bedeutungssuche (Schritt 4),
  dazu compose.yml, compose.gedaechtnis.yml und .dockerignore. Legt gedaechtnis-daten, wissen-modelle, wissen-geheim,
  wissen-index und budget (je 0700) an. Bricht ab, wenn agent_budget.yaml rowboat-gedaechtnis nicht kennt.
  Modell-Dateien, Sperrliste und Token-Datei legt dieses Skript NIE an (README "Gedaechtnis ausrollen").
  Loescht nichts auf der VM; vorhandene Dateien gleichen Namens werden ueberschrieben.
  Der Container wird hier NICHT gestartet (siehe README.md).

.EXAMPLE
  pwsh -File spaces/rowboat/deploy/headless/bauen.ps1 -NurBauen
#>
param(
    [switch]$NurBauen,
    [switch]$NurWerkzeuge,
    [switch]$NurAuftraege,
    [switch]$NurVorbilder,
    [switch]$NurGedaechtnis,
    [string]$Quelle = 'C:/Users/User/ClaudeWork/vibemind-betrieb/spaces/rowboat/rowboat/apps/x',
    [string]$Ziel = 'offload-vm:~/rowboat-headless/app/',
    [string]$ShimQuelle = (Join-Path $HOME '.local/bin'),
    [string]$BudgetRepo = 'C:/Users/User/Desktop/Vibemind_V1'
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

function Invoke-Schritt([string]$Ort, [string[]]$Befehl) {
    Write-Host "==> ($Ort) $($Befehl -join ' ')"
    Push-Location $Ort
    try {
        $exe = $Befehl[0]
        # npm.ps1 liest seine Argumente aus der Aufrufzeile, nicht aus $args -> npm.cmd nehmen.
        if ($IsWindows -and $exe -eq 'npm') { $exe = 'npm.cmd' }
        $rest = @($Befehl | Select-Object -Skip 1)
        & $exe @rest
        if ($LASTEXITCODE -ne 0) { throw "Fehlgeschlagen (Exit $LASTEXITCODE): $($Befehl -join ' ')" }
    } finally {
        Pop-Location
    }
}

function Get-ZielTeile([string]$Ziel) {
    if ($Ziel -notmatch '^(?<host>[^:]+):(?<pfad>.+?)/?$') { throw "Ziel muss host:pfad sein: $Ziel" }
    return @($Matches.host, $Matches.pfad, ($Matches.pfad -replace '/[^/]+$', ''))
}

# Werkzeug-Container (Teil D): Bau-Kontext unter ~/rowboat-headless/werkzeuge/, Begleitdateien eine Ebene darueber.
$werkzeugeOrdner = Join-Path $PSScriptRoot 'werkzeuge'
$werkzeugeDateien = @('Dockerfile', 'server.py', 'github_lesen.py', 'gitea_lesen.py', 'pc_suche_relay.py', 'pc_browser_relay.py')
$werkzeugeOben = @('werkzeuge-zugang-eintragen.sh', 'werkzeuge-dienstschluessel.sh', 'mcp-eintrag.json')
function Test-WerkzeugeKontext {
    foreach ($datei in $werkzeugeDateien) {
        if (-not (Test-Path (Join-Path $werkzeugeOrdner $datei))) { throw "Werkzeug-Kontext unvollstaendig: $werkzeugeOrdner/$datei" }
    }
    foreach ($datei in $werkzeugeOben) {
        if (-not (Test-Path (Join-Path $PSScriptRoot $datei))) { throw "Werkzeug-Kontext unvollstaendig: $datei" }
    }
}

# Auftraege-Container (Konzept-Flaeche Teil B): Bau-Kontext unter ~/rowboat-headless/auftraege/, Protokoll-Ordner daneben.
$auftraegeOrdner = Join-Path $PSScriptRoot 'auftraege'
$auftraegeDateien = @('Dockerfile', 'server.py', 'konzept_lesen.py', 'kurzvideo_lesen.py', 'strich_lesen.py', 'song_lesen.py')
function Test-AuftraegeKontext {
    foreach ($datei in $auftraegeDateien) {
        if (-not (Test-Path (Join-Path $auftraegeOrdner $datei))) { throw "Auftraege-Kontext unvollstaendig: $auftraegeOrdner/$datei" }
    }
}

# Vorbilder-Container: Bau-Kontext unter ~/rowboat-headless/vorbilder/, Datenablage daneben, dazu der Skill fuer den Chat.
$vorbilderOrdner = Join-Path $PSScriptRoot 'vorbilder'
$vorbilderDateien = @('Dockerfile', 'server.py', 'vorbilder_ablage.py', 'vorbilder_seite.py', 'vorbilder_themen.py', 'vorbilder_youtube.py', 'youtube_zahlen.py')
$vorbilderSkillOrdner = Join-Path $PSScriptRoot 'skills/vorbilder'
$vorbilderSkillZiel = '~/rowboat-data/skills/vorbilder'
function Test-VorbilderKontext {
    foreach ($datei in $vorbilderDateien) {
        if (-not (Test-Path (Join-Path $vorbilderOrdner $datei))) { throw "Vorbilder-Kontext unvollstaendig: $vorbilderOrdner/$datei" }
    }
    if (-not (Test-Path (Join-Path $vorbilderSkillOrdner 'SKILL.md'))) { throw "Skill fehlt: $vorbilderSkillOrdner/SKILL.md" }
}

# Shim-Kontext vor dem langen Bau pruefen: (Ordner, Datei) - scp laeuft je Ordner mit relativen Namen.
$shimTeile = @(
    @((Join-Path $PSScriptRoot 'shim'), @('Dockerfile', 'start.sh', 'rowboat_shim_huelle.py')),
    @($ShimQuelle, @('claude_code_openai_shim.py', 'claude_code_openai_tools.py')),
    @((Join-Path $BudgetRepo 'scripts'), @('claude_budget.py')),
    @((Join-Path $BudgetRepo 'config'), @('agent_budget.yaml'))
)
# Bau-Kontext der Bedeutungssuche (rowboat-wissen): (Ordner, Dateien, Unterordner unter ~/rowboat-headless).
# Vom Paket nur die *.py-Dateien (kein __pycache__ aus lokalen Testlaeufen).
$wissenPaket = Join-Path $PSScriptRoot '../../wissen_suche'
$wissenTeile = @(
    @((Join-Path $PSScriptRoot 'wissen'), @('Dockerfile', 'requirements.txt'), 'wissen'),
    @($wissenPaket, @(Get-ChildItem -LiteralPath $wissenPaket -Filter '*.py' -Name), 'wissen/wissen_suche')
)
# Gedaechtnis (Hindsight): Bau-Kontext unter ~/rowboat-headless/gedaechtnis/.
$gedaechtnisOrdner = Join-Path $PSScriptRoot 'gedaechtnis'
$gedaechtnisDateien = @('Dockerfile', 'requirements.txt', 'constraints.txt', 'start.sh')

if ($Ziel -match 'rowboat-data') { throw "Ziel darf nicht im Arbeitsordner rowboat-data liegen: $Ziel" }
if ($NurGedaechtnis) {
    # Kein npm-Bau: Kontexte von Gedaechtnis, Shim und Bedeutungssuche, compose.yml, compose.gedaechtnis.yml, .dockerignore.
    foreach ($datei in $gedaechtnisDateien) {
        if (-not (Test-Path (Join-Path $gedaechtnisOrdner $datei))) { throw "Gedaechtnis-Kontext unvollstaendig: $gedaechtnisOrdner/$datei" }
    }
    foreach ($teil in ($shimTeile + $wissenTeile)) {
        foreach ($datei in $teil[1]) {
            if (-not (Test-Path (Join-Path $teil[0] $datei))) { throw "Kontext unvollstaendig: $(Join-Path $teil[0] $datei)" }
        }
    }
    $budgetYaml = Get-Content -Raw (Join-Path $BudgetRepo 'config/agent_budget.yaml')
    if ($budgetYaml -notmatch '(?m)^\s+rowboat-gedaechtnis:') { throw 'agent_budget.yaml kennt rowboat-gedaechtnis nicht (ohne Eintrag lehnt der Waechter jeden Aufruf ab)' }
    $vmHost, $appPfad, $basis = Get-ZielTeile $Ziel
    Invoke-Schritt $PSScriptRoot @('ssh', $vmHost, "mkdir -p $basis/gedaechtnis $basis/shim $basis/wissen/wissen_suche && mkdir -p -m 0700 $basis/gedaechtnis-daten && mkdir -p -m 0700 $basis/wissen-modelle && mkdir -p -m 0700 $basis/wissen-geheim && mkdir -p -m 0700 $basis/wissen-index && mkdir -p -m 0700 $basis/budget")
    Invoke-Schritt $gedaechtnisOrdner (@('scp', '-q') + $gedaechtnisDateien + @("${vmHost}:$basis/gedaechtnis/"))
    foreach ($teil in $shimTeile) {
        Invoke-Schritt $teil[0] (@('scp', '-q') + $teil[1] + @("${vmHost}:$basis/shim/"))
    }
    foreach ($teil in $wissenTeile) {
        Invoke-Schritt $teil[0] (@('scp', '-q') + $teil[1] + @("${vmHost}:$basis/$($teil[2])/"))
    }
    Invoke-Schritt $PSScriptRoot @('scp', '-q', 'compose.yml', 'compose.gedaechtnis.yml', '.dockerignore', "${vmHost}:$basis/")
    Write-Host "Gedaechtnis uebertragen nach ${vmHost}:$basis - nichts gestartet. Weiter nach README 'Gedaechtnis ausrollen' (Modell-Dateien, Sperrliste, dann: docker compose --profile gedaechtnis up -d --build rowboat-gedaechtnis-shim rowboat-gedaechtnis)"
    return
}
if ($NurAuftraege) {
    # Kein npm-Bau: nur Auftraege-Kontext, compose.yml, .dockerignore und mcp-eintrag.json uebertragen.
    Test-AuftraegeKontext
    $vmHost, $appPfad, $basis = Get-ZielTeile $Ziel
    Invoke-Schritt $PSScriptRoot @('ssh', $vmHost, "mkdir -p $basis/auftraege && mkdir -p -m 0700 $basis/auftraege-log")
    Invoke-Schritt $auftraegeOrdner (@('scp', '-q') + $auftraegeDateien + @("${vmHost}:$basis/auftraege/"))
    Invoke-Schritt $PSScriptRoot @('scp', '-q', 'compose.yml', '.dockerignore', 'mcp-eintrag.json', "${vmHost}:$basis/")
    Write-Host "Auftraege uebertragen nach ${vmHost}:$basis - Start: ssh $vmHost 'cd $basis && docker compose --profile auftraege up -d --build rowboat-auftraege'"
    return
}
if ($NurVorbilder) {
    # Kein npm-Bau: nur Vorbilder-Kontext, Skill, compose.yml, .dockerignore und mcp-eintrag.json uebertragen.
    Test-VorbilderKontext
    $vmHost, $appPfad, $basis = Get-ZielTeile $Ziel
    Invoke-Schritt $PSScriptRoot @('ssh', $vmHost, "mkdir -p $basis/vorbilder $vorbilderSkillZiel && mkdir -p -m 0700 $basis/vorbilder-daten $basis/zahlen-daten")
    Invoke-Schritt $vorbilderOrdner (@('scp', '-q') + $vorbilderDateien + @("${vmHost}:$basis/vorbilder/"))
    Invoke-Schritt $vorbilderSkillOrdner @('scp', '-q', 'SKILL.md', "${vmHost}:$vorbilderSkillZiel/")
    Invoke-Schritt $PSScriptRoot @('scp', '-q', 'compose.yml', '.dockerignore', 'mcp-eintrag.json', "${vmHost}:$basis/")
    Write-Host "Vorbilder uebertragen nach ${vmHost}:$basis - Start: ssh $vmHost 'cd $basis && docker compose --profile vorbilder up -d --build rowboat-vorbilder'"
    return
}
if ($NurWerkzeuge) {
    # Kein npm-Bau: nur Werkzeug-Kontext, compose.yml und .dockerignore uebertragen.
    Test-WerkzeugeKontext
    $vmHost, $appPfad, $basis = Get-ZielTeile $Ziel
    Invoke-Schritt $PSScriptRoot @('ssh', $vmHost, "mkdir -p $basis/werkzeuge")
    Invoke-Schritt $werkzeugeOrdner (@('scp', '-q') + $werkzeugeDateien + @("${vmHost}:$basis/werkzeuge/"))
    Invoke-Schritt $PSScriptRoot (@('scp', '-q', 'compose.yml', '.dockerignore') + $werkzeugeOben + @("${vmHost}:$basis/"))
    Write-Host "Werkzeuge uebertragen nach ${vmHost}:$basis - rowboat-werkzeuge erst nach werkzeuge-dienstschluessel.sh neu bauen (README 'Dienstschluessel einrichten'). Start: ssh $vmHost 'cd $basis && docker compose up -d --build rowboat-werkzeuge'"
    return
}
if (-not (Test-Path (Join-Path $Quelle 'package.json'))) { throw "Keine Rowboat-Quelle: $Quelle" }
$server = Join-Path $Quelle 'apps/server'

# Disk-Skill fuer Rowboat: nur dieser eine Ordner unter ~/rowboat-data/skills/ wird ueberschrieben.
$skillOrdner = Join-Path $PSScriptRoot 'skills/wissen-suchen'
$skillZiel = '~/rowboat-data/skills/wissen-suchen'
# Teil D: Skill zentrale-werkzeuge (GitHub lesen, Docs, Dashboard, PC-Suche), ebenfalls nur sein eigener Ordner.
$werkzeugSkillOrdner = Join-Path $PSScriptRoot 'skills/zentrale-werkzeuge'
$werkzeugSkillZiel = '~/rowboat-data/skills/zentrale-werkzeuge'
# Skill kurzvideo-konzept (Reel-Konzept als Seite): nur SKILL.md, nur sein eigener Ordner.
$kurzvideoSkillOrdner = Join-Path $PSScriptRoot 'skills/kurzvideo-konzept'
$kurzvideoSkillZiel = '~/rowboat-data/skills/kurzvideo-konzept'
# Skill strich-reel (Strichmaennchen-Reel als Seite, bestellt es selbst): nur SKILL.md, nur sein eigener Ordner.
$strichSkillOrdner = Join-Path $PSScriptRoot 'skills/strich-reel'
$strichSkillZiel = '~/rowboat-data/skills/strich-reel'
# Skill song-reel (Musikvideo zu einem eigenen Song als Seite, bestellt nach dem Ja): nur SKILL.md, nur sein eigener Ordner.
$songSkillOrdner = Join-Path $PSScriptRoot 'skills/song-reel'
$songSkillZiel = '~/rowboat-data/skills/song-reel'
if (-not $NurBauen) {
    foreach ($teil in $shimTeile) {
        foreach ($datei in $teil[1]) {
            if (-not (Test-Path (Join-Path $teil[0] $datei))) { throw "Shim-Kontext unvollstaendig: $(Join-Path $teil[0] $datei)" }
        }
    }
    foreach ($teil in $wissenTeile) {
        foreach ($datei in $teil[1]) {
            if (-not (Test-Path (Join-Path $teil[0] $datei))) { throw "Wissen-Kontext unvollstaendig: $(Join-Path $teil[0] $datei)" }
        }
    }
    if (-not (Test-Path (Join-Path $skillOrdner 'SKILL.md'))) { throw "Skill fehlt: $skillOrdner/SKILL.md" }
    Test-WerkzeugeKontext
    Test-AuftraegeKontext
    Test-VorbilderKontext
    if (-not (Test-Path (Join-Path $werkzeugSkillOrdner 'SKILL.md'))) { throw "Skill fehlt: $werkzeugSkillOrdner/SKILL.md" }
    if (-not (Test-Path (Join-Path $kurzvideoSkillOrdner 'SKILL.md'))) { throw "Skill fehlt: $kurzvideoSkillOrdner/SKILL.md" }
    if (-not (Test-Path (Join-Path $strichSkillOrdner 'SKILL.md'))) { throw "Skill fehlt: $strichSkillOrdner/SKILL.md" }
    if (-not (Test-Path (Join-Path $songSkillOrdner 'SKILL.md'))) { throw "Skill fehlt: $songSkillOrdner/SKILL.md" }
    if ($wissenTeile[1][1] -notcontains 'server.py') { throw "Paket wissen_suche ohne server.py: $wissenPaket" }
    $budgetYaml = Get-Content -Raw (Join-Path $BudgetRepo 'config/agent_budget.yaml')
    if ($budgetYaml -notmatch '(?m)^\s+rowboat-server:') { throw 'agent_budget.yaml kennt rowboat-server nicht (ohne Eintrag lehnt der Waechter jeden Aufruf ab)' }
}

# Rowboats npm-Skripte nutzen rm -rf; unter Windows laeuft npm sonst ueber cmd.exe ohne rm.
if ($IsWindows) {
    $bash = Join-Path (Split-Path (Split-Path (Get-Command git).Source)) 'bin/bash.exe'
    if (-not (Test-Path $bash)) { $bash = 'C:/Program Files/Git/bin/bash.exe' }
    if (-not (Test-Path $bash)) { throw 'Git Bash nicht gefunden (Rowboats npm-Skripte brauchen eine POSIX-Shell)' }
    $env:npm_config_script_shell = $bash
}

Invoke-Schritt $Quelle @('npm', 'run', 'deps')
Invoke-Schritt $server @('npm', 'run', 'build:headless')

$dist = Join-Path $server 'dist-headless'
$bundle = Join-Path $dist 'rowboat-server.cjs'
if (-not (Test-Path $bundle)) { throw "Bau ohne Ergebnis: $bundle fehlt" }
Write-Host "OK: $bundle ($([math]::Round((Get-Item $bundle).Length / 1MB, 1)) MB)"
if ($NurBauen) { return }

$vmHost, $appPfad, $basis = Get-ZielTeile $Ziel

Invoke-Schritt $PSScriptRoot @('ssh', $vmHost, "mkdir -p $appPfad $basis/shim $basis/wissen/wissen_suche $basis/werkzeuge $basis/auftraege $basis/vorbilder && mkdir -p -m 0700 ~/rowboat-data && mkdir -p -m 0700 $basis/budget && mkdir -p -m 0700 $basis/wissen-index && mkdir -p -m 0700 $basis/auftraege-log && mkdir -p -m 0700 $basis/vorbilder-daten $basis/zahlen-daten && mkdir -p $skillZiel $werkzeugSkillZiel $kurzvideoSkillZiel $strichSkillZiel $songSkillZiel $vorbilderSkillZiel")
# Relative Namen aus dist-headless heraus (Invoke-Schritt wechselt hinein und zurueck): kein Laufwerks-
# Doppelpunkt, den scp als host: deuten koennte; jedes Element ein eigenes Argument.
$namen = @(Get-ChildItem -LiteralPath $dist -Name)
Invoke-Schritt $dist (@('scp', '-q', '-r') + $namen + @("${vmHost}:$appPfad/"))
Invoke-Schritt $PSScriptRoot (@('scp', '-q', 'Dockerfile', '.dockerignore', 'compose.yml', 'start.sh', 'rowboat-firewall.nft', 'rowboat-firewall.service') + $werkzeugeOben + @("${vmHost}:$basis/"))
Invoke-Schritt $werkzeugeOrdner (@('scp', '-q') + $werkzeugeDateien + @("${vmHost}:$basis/werkzeuge/"))
Invoke-Schritt $auftraegeOrdner (@('scp', '-q') + $auftraegeDateien + @("${vmHost}:$basis/auftraege/"))
Invoke-Schritt $vorbilderOrdner (@('scp', '-q') + $vorbilderDateien + @("${vmHost}:$basis/vorbilder/"))
foreach ($teil in $shimTeile) {
    Invoke-Schritt $teil[0] (@('scp', '-q') + $teil[1] + @("${vmHost}:$basis/shim/"))
}
foreach ($teil in $wissenTeile) {
    Invoke-Schritt $teil[0] (@('scp', '-q') + $teil[1] + @("${vmHost}:$basis/$($teil[2])/"))
}
Invoke-Schritt $skillOrdner @('scp', '-q', 'SKILL.md', "${vmHost}:$skillZiel/")
Invoke-Schritt $werkzeugSkillOrdner @('scp', '-q', 'SKILL.md', "${vmHost}:$werkzeugSkillZiel/")
Invoke-Schritt $kurzvideoSkillOrdner @('scp', '-q', 'SKILL.md', "${vmHost}:$kurzvideoSkillZiel/")
Invoke-Schritt $strichSkillOrdner @('scp', '-q', 'SKILL.md', "${vmHost}:$strichSkillZiel/")
Invoke-Schritt $songSkillOrdner @('scp', '-q', 'SKILL.md', "${vmHost}:$songSkillZiel/")
Invoke-Schritt $vorbilderSkillOrdner @('scp', '-q', 'SKILL.md', "${vmHost}:$vorbilderSkillZiel/")
Write-Host "Uebertragen nach ${vmHost}:$basis - Beim ersten Ausrollen mit Dienstschluessel zuerst werkzeuge-dienstschluessel.sh laufen lassen, dann erst bauen (README 'Dienstschluessel einrichten'); der Befehl baut auch rowboat-werkzeuge. Start: ssh $vmHost 'cd $basis && docker compose up -d --build' (rowboat-auftraege und rowboat-vorbilder liegen in eigenen Profilen und starten so NICHT mit; dafuer: docker compose --profile auftraege up -d --build rowboat-auftraege bzw. docker compose --profile vorbilder up -d --build rowboat-vorbilder)"

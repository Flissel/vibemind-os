<#
.SYNOPSIS
    Startet die Host-Dienste der Marketing-Kette, falls sie nicht laufen.
    ComfyUI hat sein eigenes venv (E:\ComfyUI\.venv), der Eintrag nennt es in `Python`.

.BESCHREIBUNG
    WARUM ES DIESES SKRIPT GIBT (gemessen 15.09.2026):
    Marketing lag vom 12. bis zum 15.09. still, waehrend sales durchlief. Der
    Unterschied war nicht die Qualitaet, sondern die Betriebsform: sales-claws
    Dienste stehen als Container mit `restart: unless-stopped` im Compose und
    kommen nach jedem Neustart von selbst zurueck. Die Marketing-Dienste sind
    `Start-Process`-Kinder einer PowerShell-Sitzung - sie sterben mit ihr, und
    NIEMAND MERKT ES. Drei Tage lang konnte der Agent nichts erzeugen, und
    aufgefallen ist es erst, als jemand danach fragte.

    Dieses Skript ist idempotent: es prueft je Dienst den Port und startet nur,
    was schweigt. Es ist gefahrlos mehrfach aufrufbar - von Hand, aus einer
    geplanten Aufgabe, oder nach dem Launcher (der dieselben Dienste startet
    und ebenfalls ueberspringt, was schon laeuft).

    ES ERSETZT DEN LAUNCHER NICHT. Der startet den ganzen Stack; dieses Skript
    kuemmert sich um genau die drei Dienste, ohne die marketing-claw nichts tun
    kann. Die uebrigen Sidecars (bubble_*, laura_rowboat_export) bleiben
    unberuehrt - sie gehoeren zu anderen Ketten, und ein Starter, der mehr
    anfasst als noetig, wird zum zweiten Launcher.

    AUSGABE IN DATEIEN, NICHT IN EINE PIPE. Gemessen am 03.09.2026: Prozesse,
    deren Ausgabe an die startende PowerShell gepumpt wird, sterben mit ihr.
    `-RedirectStandard*` auf Dateien ueberlebt.

.PARAMETER Pruefen
    Nur nachsehen und berichten, nichts starten.

.PARAMETER Liste
    Die Dienstliste als JSON ausgeben (Name, Port, Args, Was) und nichts starten. Liest der
    Marketing-Waechter (claw/dienst_waechter.py) - die Liste steht so nur an dieser einen Stelle.

.PARAMETER Nur
    Nur diese Dienste (Namen, kommagetrennt) betrachten. Der Waechter startet damit gezielt.

.PARAMETER MitBedarf
    Auch die Dienste aus logs\marketing\bei_bedarf.txt betrachten (sonst bleiben sie aus).

.PARAMETER SperreWartenS
    So lange wartet ein Start auf einen anderen, der gerade laeuft (Sekunden). Danach Abbruch ohne Start,
    Ausgang 3. Unter der Frist des Waechters (180 s fuer -Nur) halten.
#>
[CmdletBinding()]
param([switch]$Pruefen, [switch]$Liste, [string[]]$Nur, [switch]$MitBedarf, [int]$SperreWartenS = 120)

$ErrorActionPreference = 'Stop'

# Zwei Ebenen hoch aus claw/scripts/ ist der Space, vier Ebenen das Repo.
$SpaceRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)   # spaces/marketing
$OsRoot    = Split-Path -Parent (Split-Path -Parent $SpaceRoot)      # vibemind-os
$Root      = Split-Path -Parent $OsRoot                             # Vibemind_V1
$Venv      = Join-Path $Root '.venv\Scripts\python.exe'
$LogDir    = Join-Path $Root 'logs\marketing'
$LauraVenv = Join-Path $OsRoot 'spaces\video\laura\services\local-api\.venv\Scripts'   # Laura-Umgebung (Vorbild-Uebernahme)

$Dienste = @(
    @{
        Name = 'marketing_api'
        Port = 5510
        Args = @('-u', '-m', 'spaces.marketing.api.server')
        Cwd  = $OsRoot
        Env  = @{}
        Was  = 'Marketing-API (Entwuerfe, Vorlagen, Versandauftraege)'
    },
    @{
        Name = 'marketing_claw_mcp'
        Port = 8130
        Args = @('-u', '-m', 'spaces.marketing.claw.server')
        Cwd  = $OsRoot
        # MARKETING_PRUEFADRESSE und die Schluessel holt der Sidecar selbst aus
        # der Repo-.env (claw/server.py::_load_env_fallback) - hier steht
        # bewusst nichts davon, sonst gaebe es zwei Wahrheiten.
        Env  = @{}
        Was  = 'MCP-Sidecar (die Werkzeuge des Agenten)'
    },
    @{
        Name = 'marketing_claw_shim'
        Port = 8117
        Args = @((Join-Path $SpaceRoot 'claw\shim\marketing_shim.py'),
                 '--host', '127.0.0.1', '--port', '8117')
        Cwd  = $Root
        Env  = @{
            # Ohne diese Datei sieht die Claude-CLI die Marketing-Werkzeuge
            # nicht, und der Agent kann nur reden.
            SHIM_EXTRA_MCP_CONFIG = (Join-Path $SpaceRoot 'claw\shim\marketing-mcp.json')
            # Budget-Waechter (Spec 2026-10-06): ohne VIBEMIND_AGENT ist er aus.
            VIBEMIND_AGENT = 'marketing-chat'
            VIBEMIND_BUDGET_MODUL = 'C:\Users\User\Desktop\Vibemind_V1\scripts\claude_budget.py'
        }
        Was  = 'Modell-Tuer :8117 (eigene Shim-Instanz, :8114 bleibt unberuehrt)'
    },
    @{
        Name = 'marketing_vorlagen_arbeiter'
        Port = 8132
        Args = @('-u', '-m', 'spaces.marketing.workers.vorlagen_worker')
        Cwd  = $OsRoot
        Env  = @{}
        Was  = 'Vorlagen-Arbeiter (Terminkarten-Auftraege aus Sales)'
    },
    @{
        Name   = 'comfyui'
        Port   = 8188
        Python = 'E:\ComfyUI\.venv\Scripts\python.exe'
        Args   = @('main.py', '--listen', '127.0.0.1', '--port', '8188')
        Cwd    = 'E:\ComfyUI'
        Env    = @{}
        Was    = 'ComfyUI (Bildmodell FLUX.1-schnell, nur lokal)'
    },
    @{
        Name = 'marketing_bild_arbeiter'
        Port = 8133
        Args = @('-u', '-m', 'spaces.marketing.workers.bild_worker')
        Cwd  = $OsRoot
        Env  = @{}
        Was  = 'Bild-Arbeiter (Newsletter-Bilder, holt Auftraege von der VM)'
    },
    @{
        Name = 'marketing_chat_arbeiter'
        Port = 8134
        Args = @('-u', '-m', 'spaces.marketing.workers.chat_worker')
        Cwd  = $OsRoot
        # Unterlagen-Stil (15.12.2026): der Marken-Arbeiter im Chat-Arbeiter legt das Stilprofil
        # je Marke hier ab. Nie unter den Rowboat-Wissensordner. Leer = kein Stilprofil, nur ein Hinweis.
        Env  = @{ MARKETING_STIL_ABLAGE = 'E:\marketing-stil' }
        Was  = 'Chat-Arbeiter (Gestaltungs-Agent, fragt Claude ueber den Shim :8117)'
    },
    @{
        # Podcast (17.10.2026): Chatterbox Multilingual in eigener venv (Torch+CUDA).
        # Video-Claw (E5): zusaetzlich auf der Tailscale-Adresse des PCs, damit Laura auf der VM
        # ueber /voiceover sprechen laesst - angenommen nur von der VM (Firewall-Regel ebenso eng).
        # Port 8138 (19.10.2026): 8899 gehoert Lauras LivePortrait-Container (seit Juni, unless-stopped).
        # Solange der nicht lief, fiel die Doppelbelegung nicht auf.
        Name   = 'marketing_ton_dienst'
        Port   = 8138
        Python = 'C:\Users\User\ClaudeWork\chatterbox-venv\Scripts\python.exe'
        Args   = @('-u', '-m', 'spaces.marketing.claw.ton_dienst')
        Cwd    = $OsRoot
        Env    = @{
            HF_HOME             = 'E:\huggingface'
            TON_STIMMEN_ORDNER  = 'E:\marketing-stimmen'
            TON_DIENST_ADRESSEN = '100.84.127.84'
            TON_DIENST_ERLAUBT  = '100.67.177.45'
            # Standardstimme (User-Wahl 19.10.2026): Probe C aus den Poetry-Aufnahmen; 'eingebaut' = Modellstimme.
            TON_STANDARD_STIMME = 'eigene-c'
            # 24.10.2026: Gewichte-Kopie auf der SSD (E: kalt ~6 min). Vorladen + nie freigeben: Laden bei
            # Bedarf scheiterte am Commit-Limit des PCs (os error 1455), Stimmen muessen zuverlaessig sein.
            TON_MODELL_ORDNER   = 'C:\Users\User\.cache\chatterbox-mtl'
            TON_VORLADEN        = '1'
            TON_LEERLAUF_S      = '0'
        }
        Was    = 'Sprech-Dienst (Chatterbox Multilingual, kein API-Budget; Laura auf der VM via Tailscale)'
    },
    @{
        Name = 'marketing_ton_arbeiter'
        Port = 8135
        Args = @('-u', '-m', 'spaces.marketing.workers.ton_worker')
        Cwd  = $OsRoot
        Env  = @{ TON_STIMMEN_ORDNER = 'E:\marketing-stimmen' }
        Was  = 'Ton-Arbeiter (Podcast-Auftraege von der VM, spricht ueber :8138, MP3 in die Medien)'
    },
    # Video-Claw (17.10.2026, Plan 2026-10-17-video-claw-reels): Werkzeuge (nur loopback), eigene Shim mit
    # genau diesen Werkzeugen, Arbeiter. Laura-Schreibrechte gibt es nur hier, nicht beim Marketing-Agenten.
    @{
        Name = 'marketing_video_werkzeuge'
        Port = 8137
        Args = @('-u', '-m', 'spaces.marketing.video_claw.server')
        Cwd  = $OsRoot
        Env  = @{}
        Was  = 'Video-Claw MCP-Sidecar (enge Laura-Huellen, 127.0.0.1)'
    },
    @{
        Name = 'marketing_video_shim'
        Port = 8118
        Args = @((Join-Path $SpaceRoot 'claw\shim\marketing_shim.py'),
                 '--host', '127.0.0.1', '--port', '8118', '--timeout', '1800')
        Cwd  = $Root
        Env  = @{
            SHIM_EXTRA_MCP_CONFIG = (Join-Path $SpaceRoot 'video_claw\video-mcp.json')
            # reel_bauen wartet bis zu 10 min auf Laura; Vorgabe der CLI fuer MCP-Aufrufe ist kuerzer.
            MCP_TOOL_TIMEOUT      = '900000'
            VIBEMIND_AGENT        = 'marketing-video'
            VIBEMIND_BUDGET_MODUL = 'C:\Users\User\Desktop\Vibemind_V1\scripts\claude_budget.py'
        }
        Was  = 'Modell-Tuer :8118 nur fuer den Video-Claw (eigene Werkzeugliste, Budget marketing-video)'
    },
    @{
        Name = 'marketing_video_claw'
        Port = 8136
        Args = @('-u', '-m', 'spaces.marketing.workers.video_claw')
        Cwd  = $OsRoot
        Env  = @{}
        Was  = 'Video-Claw-Arbeiter (Reel-Auftraege von der VM, baut mit Laura, MP4 in die Medien)'
    },
    @{
        Name = 'marketing_auftrag_arbeiter'
        Port = 8147
        Args = @('-u', '-m', 'spaces.marketing.workers.auftrag_arbeiter')
        Cwd  = $OsRoot
        Env  = @{}
        Was  = 'Auftrags-Arbeiter (Auftragsbuch: Drehbuch + Reel + Beitragstexte, fragt Claude ueber den Shim :8117), dazu Verteiler und Kalender, beide per Schalter an der API'
    },
    @{
        # Telegram (20.10.2026): eigene Modell-Tuer mit eigenem Budget-Namen, damit der Telegram-Assistent
        # die Tagesgrenze des Pult-Chats (marketing-chat) nicht mitbenutzt. Werkzeuge wie :8117.
        Name = 'marketing_telegram_shim'
        Port = 8143
        Args = @((Join-Path $SpaceRoot 'claw\shim\marketing_shim.py'),
                 '--host', '127.0.0.1', '--port', '8143', '--timeout', '900')
        Cwd  = $Root
        Env  = @{
            SHIM_EXTRA_MCP_CONFIG = (Join-Path $SpaceRoot 'claw\shim\marketing-mcp.json')
            VIBEMIND_AGENT        = 'marketing-telegram'
            VIBEMIND_BUDGET_MODUL = 'C:\Users\User\Desktop\Vibemind_V1\scripts\claude_budget.py'
        }
        Was  = 'Modell-Tuer :8143 nur fuer den Telegram-Assistenten (Budget marketing-telegram)'
    },
    @{
        Name = 'marketing_telegram_bot'
        Port = 8144
        Args = @('-u', '-m', 'spaces.marketing.workers.telegram_bot')
        Cwd  = $OsRoot
        Env  = @{}
        Was  = 'Telegram-Assistent @VibeMindMarketingBot (nur der Betreiber, fragt ueber :8143)'
    },
    # Video-Werkbank (11.11.2026): eigene Modell-Tuer mit eigenem Budget-Namen (Gliederung und Szenentexte
    # sollen die Tagesgrenzen der anderen Agenten nicht aufbrauchen) und der Arbeiter, der schreibt, spricht,
    # rendert und hochlaedt. 8147 = Auftrags-Arbeiter, 8149 = pc_suche und 8150/8151 = Lern-Huelle sind belegt.
    @{
        Name = 'marketing_werkbank_shim'
        Port = 8154
        Args = @((Join-Path $SpaceRoot 'claw\shim\marketing_shim.py'),
                 '--host', '127.0.0.1', '--port', '8154', '--timeout', '900')
        Cwd  = $Root
        Env  = @{
            SHIM_EXTRA_MCP_CONFIG = (Join-Path $SpaceRoot 'claw\shim\marketing-mcp.json')
            VIBEMIND_AGENT        = 'marketing-werkbank'
            VIBEMIND_BUDGET_MODUL = 'C:\Users\User\Desktop\Vibemind_V1\scripts\claude_budget.py'
        }
        Was  = 'Modell-Tuer :8154 nur fuer die Video-Werkbank (Budget marketing-werkbank)'
    },
    @{
        Name = 'marketing_werkbank_arbeiter'
        Port = 8155
        Args = @('-u', '-m', 'spaces.marketing.workers.werkbank_arbeiter')
        Cwd  = $OsRoot
        # WERKBANK_ROWBOAT_QUELLEN: Namen der Rowboat-Wissensquellen, die Videos nutzen duerfen (kommagetrennt, leer = keine)
        # WERKBANK_ERKLAER: '1' = jede Szene im Rahmen des Erklaervideos (Kopfzeile, Stufe, Figur mit Mund im Takt)
        # WERKBANK_FIGUR: Figur im Kreis (Ordner video_werkbank\figuren\<name>), Vorgabe tux
        # WERKBANK_CODE_WURZELN: Code-Ordner fuer Code-Folien, 'name=C:\pfad;name2=D:\pfad' (leer = keine Code-Folien)
        # Eingeschaltet am 26.11.2026 (Felix): Rahmen an, Figur Tux, Code aus dem Checkout von la_fungus_search.
        # Stimme (Felix 29.11.2026): die Werkbank spricht direkt ueber ElevenLabs, der Sprech-Dienst :8138 bleibt aus.
        # WERKBANK_STIMME = '' stellt auf den Sprech-Dienst zurueck. Schluessel: ELEVENLABS_API_KEY in Vibemind_V1\.env.
        # Stimme "standard" = Daniel. Tonformat MP3, weil pcm_44100 erst ab dem Pro-Tarif geliefert wird.
        # WERKBANK_ELEVENLABS_TAG: Szenen am Tag ueber ElevenLabs (Zaehler %LOCALAPPDATA%\VibeMind\elevenlabs_tag);
        # der Wert wird beim Ausrollen von Felix festgelegt, bis dahin gilt die Vorgabe im Code (40).
        # Strich-Reels (31.12.2026): WERKBANK_STRICH, _ZEICHEN, _TAG, _EIGENE_STIMME, _STIMMEN stehen NICHT hier, sondern
        # in der Benutzer-Umgebung (Stimm-Kennungen nie ins Repo). Ohne WERKBANK_STRICH = '1' ist die Form aus.
        # docs/operations/2026-12-31-strich-reel-anschluss-ausrollen.md
        Env  = @{ TON_STIMMEN_ORDNER = 'E:\marketing-stimmen'; WERKBANK_ROWBOAT_QUELLEN = ''; WERKBANK_ERKLAER = '1';
                  WERKBANK_STIMME = 'elevenlabs'; ELEVENLABS_FORMAT = 'mp3_44100_192'
                  # Lippen-Bewegung fuer Personen-Figuren: nur wenn die Lippen-Laufzeit am selben Rechner laeuft.
                  # Ohne die Zeile ist der Baustein aus; Videos einer Marke mit einer Person als Figur warten dann.
                  # WERKBANK_LIPPEN_URL = 'http://127.0.0.1:8901'
                  TON_ELEVENLABS_STIMMEN = '{"standard": "onwK4e9ZLuTAKqWW03F9"}'
                  WERKBANK_FIGUR = 'tux'
                  # Stilprofil der Marke (15.12.2026): dieselbe Ablage wie der Marken-Assistent; leer = ohne Unterlagen-Stil
                  MARKETING_STIL_ABLAGE = 'E:\marketing-stil'
                  WERKBANK_CODE_WURZELN = 'la_fungus_search=C:\Users\User\ClaudeWork\wt-fungus-gate1'
                  # Bildordner fuer Bildschirm-Folien, gleiches Format (leer oder leerer Ordner = keine Bildschirm-Folien).
                  # Eingeschaltet 08.12.2026 (Felix 'Ja, ausrollen'): eigener Ordner, nur was dort liegt, darf ins Video.
                  WERKBANK_BILD_WURZELN = 'vibemind=C:\Users\User\AppData\Local\VibeMind\werkbank\bilder'
                  # Die Marke des Videos steht seit Welle 1c am Auftrag; ein fremdes Aussehen wird hier nicht mehr gesetzt.
                }
        Was  = 'Werkbank-Arbeiter (Video-Auftraege: schreibt, spricht, rendert, laedt Clips hoch; fragt ueber :8154)'
    },
    # Higgsfield-Uebergaenge der Werkbank (24.11.2026, Migration 102): schlaegt je Stelle einen Uebergang vor
    # (Standbilder, Auftragstext, Preis) und bestellt erst, wenn ein Mensch den Clip auf der Sales-Seite freigegeben
    # hat. Nutzt das am PC angemeldete Programm `higgsfield` (Abo); ohne Anmeldung meldet er das und bestellt nichts.
    @{
        Name = 'marketing_werkbank_hf'
        # 8158, nicht 8156: 8156 traegt auf dem Mini-PC rowboat-auftraege (04.12.2026)
        Port = 8158
        Args = @('-u', '-m', 'spaces.marketing.workers.werkbank_hf')
        Cwd  = $OsRoot
        Env  = @{}
        Was  = 'Higgsfield-Arbeiter der Werkbank (schlaegt Uebergaenge vor, bestellt nur nach Freigabe je Clip)'
    },
    # Vorbild-Uebernahme (25.12.2026, docs/operations/2026-12-25-vorbild-uebernahme-stufe-1.md): eigene Modell-Tuer
    # mit eigenem Budget-Namen, ohne Werkzeug-Server (kein SHIM_EXTRA_MCP_CONFIG, kein CAPTAIN_ARTIFACT_ROOT), und der
    # Arbeiter, der ein vom Betreiber ausgewaehltes Vorbild laedt, mit Laura vermisst, die Kopie loescht und eine
    # Bauanleitung ablegt. Das Lade-Programm ist die Kopie aus Lauras Umgebung; es wird nichts eigens eingerichtet.
    # 8166, nicht 8162: 8162 trug am PC schon ein anderer Dienst.
    @{
        Name = 'marketing_vorbild_shim'
        Port = 8160
        Args = @((Join-Path $SpaceRoot 'claw\shim\marketing_shim.py'),
                 '--host', '127.0.0.1', '--port', '8160', '--timeout', '900')
        Cwd  = $Root
        Env  = @{
            VIBEMIND_AGENT              = 'vorbild-uebernahme'
            VIBEMIND_BUDGET_MODUL       = (Join-Path $Root 'scripts\claude_budget.py')
            ENABLE_CLAUDEAI_MCP_SERVERS = 'false'
        }
        Was  = 'Modell-Tuer :8160 nur fuer die Vorbild-Uebernahme (Budget vorbild-uebernahme)'
    },
    @{
        Name = 'marketing_vorbild_arbeiter'
        Port = 8166
        Args = @('-u', '-m', 'spaces.marketing.workers.vorbild_arbeiter')
        Cwd  = $OsRoot
        # VORBILD_UEBERNAHME: nur der genaue Wert 'an' schaltet ein; sonst liest und laedt der Arbeiter nichts.
        Env  = @{
            VORBILD_UEBERNAHME      = 'an'
            VORBILD_LADEPROGRAMM    = (Join-Path $LauraVenv 'yt-dlp.exe')
            VORBILD_LAURA_PYTHON    = (Join-Path $LauraVenv 'python.exe')
            VORBILD_UEBERNAHME_TUER = 'http://127.0.0.1:8160'
            VIDEO_SKILL_ABLAGE      = 'E:\video-skills'
            VORBILD_WISSEN          = (Join-Path $env:USERPROFILE '.rowboat\knowledge')
        }
        Was  = 'Vorbild-Uebernahme: laden, vermessen, Kopie loeschen, Bauanleitung (Gesundheit :8166)'
    }
)

# Markenwissen-Vorlagen (Spec 2026-10-06): je Firma ohne Ordner eine leere Marke.md in der Rowboat-Ablage
# (ROWBOAT_WISSEN_ORDNER bleibt ungesetzt, es gilt die Vorgabe). Bestehendes bleibt unberuehrt; ein Fehler
# wird nur protokolliert und bricht den Start nicht ab.
function Initialize-Markenwissen {
    try {
        Push-Location $OsRoot
        $ausgabe = & $Venv -m spaces.marketing.claw.markenwissen vorlagen VibeMind fin2gether 2>&1
        if ($LASTEXITCODE -ne 0) { throw ($ausgabe | Out-String) }
        $ausgabe | ForEach-Object { Write-Output "  $_" }
    } catch {
        Write-Warning ("  Markenwissen-Vorlagen nicht angelegt: " + $_.Exception.Message.Trim())
    } finally {
        Pop-Location
    }
}

# Dienste nur bei Bedarf (24.11.2026): Namen in logs\marketing\bei_bedarf.txt (eine Zeile je Name, # = Kommentar)
# starten weder beim Anmelden noch ueber den Waechter. Sie belegen zusammen mehrere GB (Sprech-Dienst allein
# rund 7 GB) und der PC lief damit ans Commit-Limit. Gestartet werden sie mit -Nur <Namen> oder -MitBedarf.
$BedarfDatei = Join-Path $LogDir 'bei_bedarf.txt'
if (-not $Nur -and -not $MitBedarf -and (Test-Path $BedarfDatei)) {
    $beiBedarf = @(Get-Content $BedarfDatei | ForEach-Object { ($_ -replace '#.*$', '').Trim() } | Where-Object { $_ })
    $Dienste = @($Dienste | Where-Object { $_.Name -notin $beiBedarf })
}

if ($Liste) {
    # -InputObject statt Pipe: so bleibt es auch in Windows PowerShell 5.1 ein JSON-Array.
    ConvertTo-Json -Depth 3 -Compress -InputObject @($Dienste | ForEach-Object {
        [pscustomobject]@{ name = $_.Name; port = $_.Port; args = @($_.Args); was = $_.Was }
    })
    return
}
if ($Nur) {
    $namen = @($Nur | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ })
    $unbekannt = @($namen | Where-Object { $_ -notin $Dienste.Name })
    if ($unbekannt) { throw "Unbekannte Dienste: $($unbekannt -join ', ')" }
    $Dienste = @($Dienste | Where-Object { $_.Name -in $namen })
}

# Nur ein Start zur Zeit (15.12.2026). Am 14.12. liefen Anmelde-Aufgabe und Waechter in derselben Sekunde:
# beide lasen die Prozessliste, bevor einer etwas gestartet hatte, und sechs Dienste liefen doppelt. Ein
# zweiter Start wartet jetzt, bis der erste fertig ist, und liest die Prozessliste erst danach (Test-Kopie
# sieht dann die frischen Kopien). Global, weil der Waechter als geplante Aufgabe laeuft. Nur nachsehen
# (-Pruefen, -Liste) braucht die Sperre nicht.
$SperrName = 'Global\VibeMind-Marketing-Dienste-Starter'
$Sperre = $null
if (-not $Pruefen) {
    $Sperre = [System.Threading.Mutex]::new($false, $SperrName)
    try {
        $bekommen = $Sperre.WaitOne([TimeSpan]::FromSeconds($SperreWartenS))
    } catch [System.Threading.AbandonedMutexException] {
        $bekommen = $true   # der vorige Start ist ohne Freigabe gestorben; die Sperre gehoert jetzt uns
    }
    if (-not $bekommen) {
        $Sperre.Dispose()
        Write-Warning "Ein anderer Start haelt die Sperre seit ueber $SperreWartenS s - Abbruch ohne Start."
        exit 3
    }
}
try {

# reportlab liegt NUR im gemeinsamen venv. Gemessen 12.09.2026: mit
# pyenv-Python gestartet, meldete der Agent korrekt „No module named
# 'reportlab'" - und konnte kein einziges PDF setzen.
if (-not (Test-Path $Venv)) {
    throw "Das gemeinsame venv fehlt: $Venv (ohne reportlab kann der Sidecar kein PDF setzen)"
}
if (-not (Test-Path $LogDir)) { New-Item -ItemType Directory -Path $LogDir -Force | Out-Null }

# Nur eine echte Verbindung zaehlt. Get-NetTCPConnection -State Listen lieferte auf diesem PC fuer
# lauschende Ports nichts (30.10.2026), psutil meldete sie als NONE (03.11.2026).
function Test-Port([int]$Port) {
    $c = [System.Net.Sockets.TcpClient]::new()
    try { $c.ConnectAsync('127.0.0.1', $Port).Wait(2000) -and $c.Connected } catch { $false } finally { $c.Dispose() }
}

# Lebt schon eine Kopie (laedt noch, Port noch zu), wird keine zweite gestartet: Windows laesst mehrere
# Prozesse denselben Port binden; am 03.11.2026 lief ton_dienst dreimal (je ~6 GB). Gleiche Regel wie
# prozess_passt im Waechter: jedes Startargument ausser -u steht als eigenes Wort in der Kommandozeile.
$Kommandozeilen = @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine } | ForEach-Object {
        , @([regex]::Matches($_.CommandLine, '"[^"]*"|\S+') | ForEach-Object { $_.Value.Trim('"') })
    })
function Test-Kopie($d) {
    $noetig = @($d.Args | Where-Object { $_ -ne '-u' })
    foreach ($woerter in $Kommandozeilen) {
        if (@($noetig | Where-Object { $woerter -notcontains $_ }).Count -eq 0) { return $true }
    }
    $false
}

$gestartet = 0
$liefen = 0
foreach ($d in $Dienste) {
    if (Test-Port $d.Port) {
        Write-Output ("  laeuft   :{0,-5} {1}" -f $d.Port, $d.Was)
        $liefen++
        continue
    }
    if (Test-Kopie $d) {
        Write-Output ("  laeuft   :{0,-5} {1} (Prozess lebt, Port noch zu - kein zweiter Start)" -f $d.Port, $d.Was)
        $liefen++
        continue
    }
    if ($Pruefen) {
        Write-Output ("  FEHLT    :{0,-5} {1}" -f $d.Port, $d.Was)
        continue
    }

    # Alten Stand wegrollen, damit die neue Ausgabe fuer sich steht.
    foreach ($suf in '.log', '.err.log') {
        $f = Join-Path $LogDir "$($d.Name)$suf"
        if (Test-Path $f) {
            $ziel = Join-Path $LogDir "$($d.Name)$($suf -replace '\.log$', '.prev.log')"
            Move-Item $f $ziel -Force -ErrorAction SilentlyContinue
        }
    }

    if ($d.Name -eq 'marketing_chat_arbeiter') { Initialize-Markenwissen }

    $env:PYTHONUNBUFFERED = '1'
    $env:PYTHONIOENCODING = 'utf-8'
    # Nur der gestartete Dienst soll diese Schluessel erben: alten Stand merken
    # und direkt nach Start-Process zurueckrollen (sonst erbt z. B. der Chat-
    # Arbeiter VIBEMIND_AGENT des Shims und bucht unter dessen Namen).
    $vorher = @{}
    foreach ($k in $d.Env.Keys) {
        $vorher[$k] = [Environment]::GetEnvironmentVariable($k, 'Process')
        Set-Item -Path "env:$k" -Value $d.Env[$k]
    }

    $p = Start-Process -FilePath $(if ($d.Python) { $d.Python } else { $Venv }) -ArgumentList $d.Args -WorkingDirectory $d.Cwd `
        -RedirectStandardOutput (Join-Path $LogDir "$($d.Name).log") `
        -RedirectStandardError  (Join-Path $LogDir "$($d.Name).err.log") `
        -WindowStyle Hidden -PassThru
    foreach ($k in $d.Env.Keys) {
        if ($null -eq $vorher[$k]) { Remove-Item -Path "env:$k" -ErrorAction SilentlyContinue }
        else { Set-Item -Path "env:$k" -Value $vorher[$k] }
    }
    Write-Output ("  gestartet :{0,-5} PID {1,-6} {2}" -f $d.Port, $p.Id, $d.Was)
    $gestartet++
}

if ($gestartet -and -not $Pruefen) {
    # Kurz warten und nachsehen, ob sie auch stehenbleiben: ein Prozess, der
    # sofort stirbt, ist kein gestarteter Dienst. Der Log sagt dann warum.
    Start-Sleep -Seconds 8
    foreach ($d in $Dienste) {
        if (-not (Test-Port $d.Port)) {
            Write-Warning ("  :{0} antwortet nicht - siehe {1}" -f $d.Port,
                           (Join-Path $LogDir "$($d.Name).err.log"))
        }
    }
}
Write-Output ("  -> {0} liefen, {1} gestartet" -f $liefen, $gestartet)
} finally {
    if ($Sperre) { $Sperre.ReleaseMutex(); $Sperre.Dispose() }
}

#Requires -Version 7
<#
.SYNOPSIS
    Browser-Brücke für Rowboat: legt die Aufgabe "VibeMind PC-Browser" (bei Anmeldung) an, entfernt oder stoppt sie,
    oder läuft im Vordergrund.
.DESCRIPTION
    Anlegen (-Install) nur nach Betreiber-OK. Dieses Skript wird im Bau-Plan nicht ausgeführt.

    Die Aufgabe startet
    `pythonw spaces\rowboat\pc_browser\pc_browser.py --log <VIBEMIND_ROOT>\logs\rowboat\pc_browser.log`
    im vibemind-os-Checkout, in dem dieses Skript liegt. Als Datei, nicht per `-m`: spaces\rowboat\__init__.py
    bricht den Paket-Import ab; der Dienst braucht nur stdlib. Der Dienst lauscht nur auf der Tailnet-Adresse des PCs,
    Port 8159, und nimmt nur Anfragen der VM mit Schlüssel an (Tresor: ROWBOAT_PC_BROWSER_KEY); Adresse und Absender
    sind dieselben wie bei der PC-Suche. Log: Start, Stopp, Fehlertyp und je Aufruf eine Zeile ohne Inhalte.
    Ohne Schalter: Vordergrundlauf (python, Log auf der Konsole, Strg+C beendet).
    -Stop beendet die laufende Aufgabe per Stop-ScheduledTask (nie per Prozessmuster: ein Muster traf schon die
    eigene Shell).
    Zum Anlegen gehört eine Firewall-Regel für 8159 nur von der VM, die dieses Skript NICHT anlegt.
.EXAMPLE
    pwsh -File spaces\rowboat\pc_browser\pc_browser_aufgabe.ps1 -Install
    pwsh -File spaces\rowboat\pc_browser\pc_browser_aufgabe.ps1 -Stop
    pwsh -File spaces\rowboat\pc_browser\pc_browser_aufgabe.ps1 -Remove
#>
[CmdletBinding()]
param([switch]$Install, [switch]$Remove, [switch]$Stop)
$ErrorActionPreference = 'Stop'
$taskName = 'VibeMind PC-Browser'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..')).Path   # vibemind-os
$outer = Split-Path $root -Parent                                     # Vibemind_V1
$vibemind = if ($env:VIBEMIND_ROOT) { $env:VIBEMIND_ROOT } else { 'C:\Users\User\Desktop\Vibemind_V1' }
$logDatei = Join-Path $vibemind 'logs\rowboat\pc_browser.log'
$dienst = Join-Path $PSScriptRoot 'pc_browser.py'

function Find-BrowserPython {
    param([Parameter(Mandatory)][string]$Exe)   # 'pythonw.exe' oder 'python.exe'
    # Wie pc_suche_aufgabe.ps1: eigener Checkout, äußeres Repo, dann VIBEMIND_ROOT.
    foreach ($venv in @((Join-Path $root '.venv'), (Join-Path $outer '.venv'), (Join-Path $vibemind '.venv'))) {
        $p = Join-Path $venv "Scripts\$Exe"
        if (Test-Path -LiteralPath $p) { return $p }
    }
    throw "Kein $Exe in $root\.venv, $outer\.venv oder $vibemind\.venv gefunden"
}

if ($Remove) {
    Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
    Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue
    Write-Output "Aufgabe entfernt: $taskName"
} elseif ($Stop) {
    Stop-ScheduledTask -TaskName $taskName
    Write-Output "Aufgabe gestoppt: $taskName"
} elseif ($Install) {
    $pyw = Find-BrowserPython -Exe 'pythonw.exe'
    $argument = '"{0}" --log "{1}"' -f $dienst, $logDatei
    $action = New-ScheduledTaskAction -Execute $pyw -Argument $argument -WorkingDirectory $root
    $logon = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
    # Dauerdienst: kein Zeitlimit, nie zwei Instanzen, bei Absturz jede Minute neu (bis 999 Mal).
    # Priorität 4 = normal. Die Vorgabe der Aufgabenplanung (7) ist niedrig und vererbt sich an den Dienst und an
    # das Browser-Programm, das er startet; unter Last reichen dann die Fristen eines Aufrufs nicht.
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -Hidden `
        -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Seconds 0) `
        -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -Priority 4
    Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $logon -Settings $settings -Force | Out-Null
    Write-Output ("Aufgabe angelegt: $taskName -> $pyw $argument (in $root); " +
        'Start mit Start-ScheduledTask oder bei Anmeldung')
} else {
    $py = Find-BrowserPython -Exe 'python.exe'
    Push-Location $root
    try {
        & $py $dienst
        $code = $LASTEXITCODE
    } finally {
        Pop-Location
    }
    Write-Output "PC-Browser: exit=$code"
    exit $code
}

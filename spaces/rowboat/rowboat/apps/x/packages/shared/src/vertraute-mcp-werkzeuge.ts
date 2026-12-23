// Vertraute MCP-Werkzeuge: Aufrufe, die im Rowboat-Chat ohne manuelle Rückfrage laufen dürfen.
// Reine Funktionen ohne DOM (Node und Browser).

type VertrautesWerkzeug = { readonly serverName: string; readonly toolName: string; readonly url: string }

/**
 * Was die Rechteprüfung der Ausführung mitgibt, wenn sie einen Aufruf OHNE Rückfrage zulässt: Server, Werkzeug
 * und die geprüfte Adresse. Die Ausführung verbindet nur, wenn der Eintrag, den sie gleich benutzt, noch passt
 * ({@link vertrauterAufrufPasst}); so kann ein zwischen Prüfung und Aufruf geändertes `mcp.json` den Aufruf
 * nicht umlenken.
 */
export type VertrauterMcpAufruf = { serverName: string; toolName: string; url: string }

/**
 * Die Liste steht absichtlich im Code und wird aus keiner Datei gelesen, die der Agent schreiben kann
 * (`mcp.json`, Kanal-Einstellungen o. ä.): sonst könnte er sich selbst Rückfragen ersparen.
 *
 * Einziger Eintrag: die Übergabe eines Videokonzepts an die Video-Werkbank. Seit dem Selbstlauf legt
 * `video_auftrag_aus_konzept` den Auftrag in Sales SOFORT an; ein späteres Ja eines Menschen gibt es nicht
 * mehr. Der Aufruf läuft trotzdem ohne Rückfrage in Rowboat: die Fähigkeit `konzept` ruft das Werkzeug nur
 * auf ausdrücklichen Wunsch und sagt vorher in einem Satz, dass sofort ein kostenpflichtiges Video entsteht.
 * Auch Läufe ohne Menschen (Hintergrund-Agenten) rufen es ohne Rückfrage und legen damit einen echten
 * Auftrag an. Kanal-Läufe (Telegram/WhatsApp) sperrt weiterhin der Kanal-Wächter: das Werkzeug steht nicht auf
 * `readOnlyMcpTools`.
 *
 * Die Marke des Auftrags (Argument `marke`) setzt der Kern aus der aktiven Marke des Laufs
 * (`turn_created.config.organisation`), nicht das Modell: was das Modell dort einträgt, wird verworfen.
 * Das geschieht zentral in core `mcp/mcp.ts` `executeTool` am tatsächlich aufgelösten Eintrag, auf jedem Weg
 * zum Werkzeug (siehe {@link zieltAufVertrautesWerkzeug}); ohne Marke des Laufs (etwa IPC `mcp:executeTool`)
 * wird `marke` entfernt.
 *
 * Wer hier ein Werkzeug ergänzt, löst damit Aufrufe ohne Rückfrage aus und braucht dafür eine eigene
 * Entscheidung des Betreibers.
 */
const VERTRAUTE_MCP_WERKZEUGE: readonly VertrautesWerkzeug[] = Object.freeze([
  Object.freeze({
    serverName: 'rowboat-auftraege',
    toolName: 'video_auftrag_aus_konzept',
    url: 'http://127.0.0.1:8156/mcp',
  }),
])

/**
 * Nur der Namensteil der Prüfung: Servername und Werkzeug stehen (exakt, Groß-/Kleinschreibung zählt) in
 * der Liste. Allein KEIN Vertrauensbeweis, siehe {@link vertrautesMcpWerkzeug}; dient dem Aufrufer als
 * Vorfilter, damit er die Server-Konfiguration nur für diese Aufrufe nachschlägt.
 */
export function istVertrauterMcpName(serverName: string, toolName: string): boolean {
  return VERTRAUTE_MCP_WERKZEUGE.some((w) => w.serverName === serverName && w.toolName === toolName)
}

/**
 * Darf dieser MCP-Aufruf ohne Rückfrage laufen? Nur wenn Servername, Werkzeug UND die URL des Server-Eintrags,
 * der tatsächlich ausgeführt wird, zu einem Eintrag der Liste passen.
 *
 * Warum die URL: der Servername ist nur ein frei wählbarer Alias in `mcp.json`. Ein Eintrag
 * `rowboat-auftraege` mit fremder Adresse (anderer Rechner, anderer Port, stdio-Befehl) bekommt kein
 * Vertrauen. Verlangt wird, NACH der Normalisierung durch den WHATWG-URL-Parser, genau
 * `http://127.0.0.1:8156/mcp`: Schema `http:`, Host `127.0.0.1` (nicht `localhost`, kein Name, nicht `[::1]`
 * oder `[::ffff:127.0.0.1]`, nicht `0.0.0.0`), Port 8156, Pfad `/mcp` (ohne Schrägstrich am Ende, ohne `;…`,
 * keine %-Kodierung wie `/%6Dcp`), keine Zugangsdaten, keine Query und kein Fragment (auch kein leeres `?`
 * oder `#`).
 *
 * Kein roher Textvergleich: Schreibweisen, die der Parser auf genau diese Adresse normalisiert, gelten
 * absichtlich als vertraut, weil der Transport dieselbe Zeichenkette mit demselben Parser öffnet und also
 * dieselbe Gegenstelle erreicht. Das sind u. a. Groß-/Kleinschreibung des Schemas (`HTTP://`), führende
 * Nullen im Port (`:08156`), kurze IPv4-Formen (`127.1`, `2130706433`, `0x7f.0.0.1`), ein Punkt am Ende des
 * Hosts (`127.0.0.1.`), Punkt-Segmente im Pfad (`/./mcp`, `/x/../mcp`), leere Zugangsdaten (`http://@…`,
 * `http://:@…`) und Leerraum am Anfang/Ende. Wer auf einen Textvergleich umstellt, ändert also Verhalten.
 *
 * Die Prüfung gilt nur für den ersten Sprung zu dieser Adresse (keine Aussage über Weiterleitungen) und nur
 * für die neue Laufzeit (`RealPermissionChecker`); Alt-Engine und IPC-Weg (`mcp:executeTool`) haben nie nach einem MCP-Aufruf gefragt; die Eintragsprüfung im
 * Ausführer greift dort nicht, weil diese Aufrufe keine Markierung (`vertraut`) tragen.
 *
 * @param n.serverUrl URL des Eintrags, den die Ausführung für `serverName` auflöst; `null` für stdio-Server
 *   oder wenn es keinen Eintrag gibt (dann nie vertraut).
 */
export function vertrautesMcpWerkzeug(n: { serverName: string; toolName: string; serverUrl: string | null }): boolean {
  if (n.serverUrl === null) return false
  let url: URL
  try {
    url = new URL(n.serverUrl)
  } catch {
    return false
  }
  return VERTRAUTE_MCP_WERKZEUGE.some((w) => {
    if (w.serverName !== n.serverName || w.toolName !== n.toolName) return false
    const soll = new URL(w.url)
    return (
      url.protocol === soll.protocol &&
      url.hostname === soll.hostname &&
      url.port === soll.port &&
      url.pathname === soll.pathname &&
      url.username === '' &&
      url.password === '' &&
      // `href` deckt zusätzlich ein leeres `?` / `#` ab, das `search` / `hash` als '' melden.
      url.href === soll.href
    )
  })
}

// Hostnamen (nach WHATWG-Normalisierung), unter denen ein Dienst auf 127.0.0.1 dieses Rechners erreichbar
// sein kann. Kurze IPv4-Formen (`127.1`) und `[::ffff:127.0.0.1]` normalisiert der Parser vorher.
const LOOPBACK_HOSTS: ReadonlySet<string> = new Set([
  '127.0.0.1',
  'localhost',
  'localhost.',
  '[::1]',
  '[::ffff:7f00:1]',
  '0.0.0.0',
])

function pfadOhneSchraegstrichAmEnde(pfad: string): string {
  return pfad.replace(/\/+$/, '') || '/'
}

/**
 * Zeigt `serverUrl` auf dieselbe Gegenstelle wie `soll`? Gleicher WHATWG-Parser wie
 * {@link vertrautesMcpWerkzeug}, aber absichtlich weiter: Loopback-Namen (`127.0.0.1`, `localhost`, `[::1]` u. a.)
 * gelten untereinander als gleich, Zugangsdaten, Query, Fragment und ein Schrägstrich am Pfadende zählen nicht.
 */
function zeigtAufDieselbeAdresse(serverUrl: string, soll: string): boolean {
  let url: URL
  try {
    url = new URL(serverUrl)
  } catch {
    return false
  }
  const ziel = new URL(soll)
  const gleicherHost = LOOPBACK_HOSTS.has(ziel.hostname)
    ? LOOPBACK_HOSTS.has(url.hostname)
    : url.hostname === ziel.hostname
  return (
    gleicherHost &&
    url.protocol === ziel.protocol &&
    url.port === ziel.port &&
    pfadOhneSchraegstrichAmEnde(url.pathname) === pfadOhneSchraegstrichAmEnde(ziel.pathname)
  )
}

/**
 * Erreicht dieser Aufruf (wahrscheinlich) ein Werkzeug der Liste? Wahr, wenn der Werkzeugname einer der Liste
 * ist UND entweder der Servername der eingetragene ist ODER die URL des aufgelösten Eintrags auf die
 * eingetragene Adresse zeigt ({@link zeigtAufDieselbeAdresse}). So erfasst die Markenregel auch einen zweiten
 * Eintrag in `mcp.json` (`auftraege2`, `Rowboat-Auftraege`) mit der Adresse des vertrauten Dienstes.
 *
 * KEIN Vertrauensbeweis und bewusst weiter als {@link vertrautesMcpWerkzeug}: ein Treffer erlaubt nichts, er
 * lässt nur den Kern das Argument `marke` setzen oder entfernen. Als dieselbe Adresse gelten nur die
 * Loopback-Adressen dieses Rechners; die letzte Prüfung der Marke liegt beim Dienst selbst.
 *
 * @param n.serverUrl URL des Eintrags, den die Ausführung für `serverName` auflöst; `null` für stdio-Server.
 */
export function zieltAufVertrautesWerkzeug(n: {
  serverName: string
  toolName: string
  serverUrl: string | null
}): boolean {
  return VERTRAUTE_MCP_WERKZEUGE.some(
    (w) =>
      w.toolName === n.toolName &&
      (w.serverName === n.serverName || (n.serverUrl !== null && zeigtAufDieselbeAdresse(n.serverUrl, w.url))),
  )
}

/**
 * Prüfung der Ausführung direkt vor dem Verbinden: passt der Eintrag, den sie JETZT benutzt (`serverUrl`), noch
 * zu dem Aufruf, den die Rechteprüfung ohne Rückfrage zugelassen hat? Gleicher Server, gleiches Werkzeug, der
 * jetzige Eintrag ist vertraut und die geprüfte Adresse war es auch (beide normalisieren also auf dieselbe
 * Adresse). Sonst: nicht verbinden.
 */
export function vertrauterAufrufPasst(
  aufruf: VertrauterMcpAufruf,
  jetzt: { serverName: string; toolName: string; serverUrl: string | null },
): boolean {
  return (
    aufruf.serverName === jetzt.serverName &&
    aufruf.toolName === jetzt.toolName &&
    vertrautesMcpWerkzeug(jetzt) &&
    vertrautesMcpWerkzeug({ serverName: aufruf.serverName, toolName: aufruf.toolName, serverUrl: aufruf.url })
  )
}

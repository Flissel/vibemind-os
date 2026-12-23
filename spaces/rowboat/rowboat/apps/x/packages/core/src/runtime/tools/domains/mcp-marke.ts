// Modified for VibeMind (Flissel/rowboat vibemind): the brand of the trusted video handover comes from the run, never from the model.
import { TurnOrganisation } from "@x/shared/dist/turns.js";
import { zieltAufVertrautesWerkzeug } from "@x/shared/dist/vertraute-mcp-werkzeuge.js";

/**
 * Argumente für einen MCP-Aufruf, bei dem der Kern das Argument `marke` selbst
 * setzt. Gilt für jeden Aufruf, der das vertraute Werkzeug erreicht
 * ({@link zieltAufVertrautesWerkzeug}: Werkzeugname aus der Liste, und
 * Servername aus der Liste ODER die aufgelöste Adresse ist die des vertrauten
 * Dienstes). Dort wird das `marke` des Aufrufers (Modell, IPC-Rumpf) verworfen
 * und durch die Marke des Laufs ersetzt; fehlt sie oder ist sie kein gültiger
 * Kurzname, bleibt `marke` weg. Alle anderen Aufrufe bekommen ihre Argumente
 * unverändert.
 *
 * Aufgerufen nur von `mcp/mcp.ts` `executeTool`, mit der URL des Eintrags, den
 * die Ausführung tatsächlich benutzt. Gibt immer ein neues Objekt zurück, wenn
 * die Regel greift; die Eingabe wird nie verändert.
 */
export function argumenteMitMarke(
    ziel: { serverName: string; toolName: string; serverUrl: string | null },
    args: Record<string, unknown>,
    organisation: string | undefined,
): Record<string, unknown> {
    if (!zieltAufVertrautesWerkzeug(ziel)) {
        return args;
    }
    const ohneMarke = { ...args };
    delete ohneMarke.marke;
    return TurnOrganisation.safeParse(organisation).success
        ? { ...ohneMarke, marke: organisation }
        : ohneMarke;
}

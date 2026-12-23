// Modified for VibeMind (Flissel/rowboat vibemind): new module. MCP entries are
// shown to a model only with their secret values hidden (header values, env
// values, command arguments, everything in a URL after the host), and those
// values are removed from error texts. Pure functions; the entry used to
// connect (getClient) is never changed.
import z from "zod";
import { McpServerDefinition } from "@x/shared/dist/mcp.js";

type Eintrag = z.infer<typeof McpServerDefinition>;

export const VERDECKT = "[hidden]";
/** Shorter values are too common to be removed from a text without garbling it. */
export const MIN_GEHEIM = 8;

function felder(config: Eintrag): {
    url?: unknown; headers?: unknown; args?: unknown; env?: unknown; command?: unknown;
} {
    return config as unknown as Record<string, unknown>;
}

function stringWerte(obj: unknown): string[] {
    if (!obj || typeof obj !== "object" || Array.isArray(obj)) return [];
    return Object.values(obj).filter((v): v is string => typeof v === "string");
}

function stringListe(list: unknown): string[] {
    return Array.isArray(list) ? list.filter((v): v is string => typeof v === "string") : [];
}

function alleNamenVerdeckt(obj: unknown): Record<string, string> {
    const out: Record<string, string> = {};
    if (!obj || typeof obj !== "object" || Array.isArray(obj)) return out;
    for (const name of Object.keys(obj)) out[name] = VERDECKT;
    return out;
}

export function verdeckeUrl(url: string): string {
    let parsed: URL;
    try {
        parsed = new URL(url);
    } catch {
        return VERDECKT;
    }
    const basis = `${parsed.protocol}//${parsed.host}`;
    const mehr =
        parsed.username !== "" ||
        parsed.password !== "" ||
        (parsed.pathname !== "" && parsed.pathname !== "/") ||
        parsed.search !== "" ||
        parsed.hash !== "";
    return mehr ? `${basis}/${VERDECKT}` : basis;
}

/** A NEW, hidden copy of the entry; the input is never changed. */
export function verdeckeEintrag(config: Eintrag): Eintrag {
    const f = felder(config);
    if ("command" in config) {
        const out: Record<string, unknown> = {};
        if (config.type !== undefined) out.type = config.type;
        out.command = config.command;
        if (f.args !== undefined) out.args = Array.isArray(f.args) ? f.args.map(() => VERDECKT) : [];
        if (f.env !== undefined) out.env = alleNamenVerdeckt(f.env);
        return out as Eintrag;
    }
    const out: Record<string, unknown> = {};
    if (config.type !== undefined) out.type = config.type;
    out.url = typeof f.url === "string" ? verdeckeUrl(f.url) : VERDECKT;
    if (f.headers !== undefined) out.headers = alleNamenVerdeckt(f.headers);
    return out as Eintrag;
}

function dekodiert(wert: string): string[] {
    try {
        return [wert, decodeURIComponent(wert)];
    } catch {
        return [wert];
    }
}

// A value whole, its parts separated by whitespace, ";" or "," ("Bearer
// <token>", cookies, lists) and, for parts like "--token=<value>", what
// follows the first "=".
function mitTeilen(wert: string): string[] {
    const out = [wert];
    for (const teil of wert.split(/[\s;,]+/)) {
        out.push(teil);
        const gleich = teil.indexOf("=");
        if (gleich >= 0) out.push(teil.slice(gleich + 1));
    }
    return out;
}

function urlTeile(url: string): string[] {
    const out = [url];
    let parsed: URL;
    try {
        parsed = new URL(url);
    } catch {
        return out;
    }
    out.push(...dekodiert(parsed.username), ...dekodiert(parsed.password));
    for (const stueck of parsed.pathname.split("/")) out.push(...dekodiert(stueck));
    const abfrage = parsed.search.replace(/^\?/, "");
    for (const paar of abfrage.split("&")) {
        const gleich = paar.indexOf("=");
        // A query part without "=" ("?<key>") counts as a value itself.
        out.push(...dekodiert(gleich >= 0 ? paar.slice(gleich + 1) : paar));
    }
    for (const wert of parsed.searchParams.values()) out.push(wert);
    out.push(...dekodiert(parsed.hash.replace(/^#/, "")));
    return out;
}

/**
 * Every value to remove from an error text: header, env and argument values
 * (whole and in parts) and the URL with its user, password, path pieces,
 * query values and fragment, raw and decoded. Collected from every field
 * present, whatever kind the entry is. At least MIN_GEHEIM long, unique,
 * longest first.
 */
export function geheimeWerte(config: Eintrag): string[] {
    const f = felder(config);
    const roh: string[] = [];
    for (const wert of [...stringWerte(f.headers), ...stringWerte(f.env), ...stringListe(f.args)]) {
        roh.push(...mitTeilen(wert));
    }
    if (typeof f.url === "string") roh.push(...urlTeile(f.url));
    const eindeutig = [...new Set(roh)].filter((w) => w.length >= MIN_GEHEIM);
    return eindeutig.sort((a, b) => b.length - a.length);
}

/** Replaces every literal occurrence of each value (longest first) with VERDECKT. */
export function verdeckeText(text: string, werte: readonly string[]): string {
    const sortiert = [...werte].filter((w) => w.length > 0).sort((a, b) => b.length - a.length);
    let out = text;
    for (const wert of sortiert) {
        out = out.split(wert).join(VERDECKT);
    }
    return out;
}

/**
 * An error text cleaned for one entry, still readable: the entry's whole
 * address (raw and as URL.href) first becomes verdeckeUrl(url), so the text
 * keeps "protocol//host/[hidden]"; then every other secret value goes
 * (verdeckeText with geheimeWerte).
 */
export function verdeckeFehlertext(text: string, config: Eintrag): string {
    const f = felder(config);
    let out = text;
    if (typeof f.url === "string" && f.url.length > 0) {
        const formen = [f.url];
        try {
            formen.push(new URL(f.url).href);
        } catch {
            // unreadable address: only the raw form
        }
        const ersatz = verdeckeUrl(f.url);
        for (const form of [...new Set(formen)].sort((a, b) => b.length - a.length)) {
            out = out.split(form).join(ersatz);
        }
    }
    return verdeckeText(out, geheimeWerte(config));
}

/** True when a definition carries a VERDECKT placeholder in a value field. */
export function enthaeltVerdecktes(config: Eintrag): boolean {
    const f = felder(config);
    const werte = [
        ...(typeof f.url === "string" ? [f.url] : []),
        ...(typeof f.command === "string" ? [f.command] : []),
        ...stringWerte(f.headers),
        ...stringWerte(f.env),
        ...stringListe(f.args),
    ];
    return werte.some((w) => w.includes(VERDECKT));
}

// Modified for VibeMind (Flissel/rowboat vibemind): MCP entries are only ever
// shown to a model with their secret values hidden (verdeckt.ts).
import { describe, expect, it } from "vitest";
import {
    MIN_GEHEIM,
    VERDECKT,
    enthaeltVerdecktes,
    geheimeWerte,
    verdeckeEintrag,
    verdeckeFehlertext,
    verdeckeText,
    verdeckeUrl,
} from "./verdeckt.js";

const HTTP = {
    type: "http" as const,
    url: "https://u-probe-wert:p-probe-wert@h.example/pfad-probe-wert/mcp?token=probe-wert-abfrage#probe-wert-fragment",
    headers: { Authorization: "Bearer probe-wert-bearer-1234", "X-Api-Key": "probe-wert-kopf" },
};
const STDIO = {
    type: "stdio" as const,
    command: "node",
    args: ["server.js", "--token=probe-wert-argument"],
    env: { API_KEY: "probe-wert-umgebung", LEER: "" },
};

describe("verdeckeUrl", () => {
    it.each([
        ["http://127.0.0.1:8156/mcp", "http://127.0.0.1:8156/[hidden]"],
        ["https://u:p@h.example/x?token=abc#f", "https://h.example/[hidden]"],
        ["https://h.example/", "https://h.example"],
        ["https://h.example", "https://h.example"],
        ["https://h.example?x=1", "https://h.example/[hidden]"],
        ["https://h.example#frag", "https://h.example/[hidden]"],
        ["https://user@h.example/", "https://h.example/[hidden]"],
    ])("%s -> %s", (input, expected) => {
        expect(verdeckeUrl(input)).toBe(expected);
    });

    it("an unreadable address is hidden completely", () => {
        expect(verdeckeUrl("kein url probe-wert-adresse")).toBe(VERDECKT);
        expect(verdeckeUrl("")).toBe(VERDECKT);
    });
});

describe("verdeckeEintrag", () => {
    it("http: type stays, url reduced, every header value hidden, names kept", () => {
        expect(verdeckeEintrag(HTTP)).toEqual({
            type: "http",
            url: "https://h.example/[hidden]",
            headers: { Authorization: VERDECKT, "X-Api-Key": VERDECKT },
        });
    });

    it("stdio: type and command stay, args same length all hidden, env names kept values hidden", () => {
        expect(verdeckeEintrag(STDIO)).toEqual({
            type: "stdio",
            command: "node",
            args: [VERDECKT, VERDECKT],
            env: { API_KEY: VERDECKT, LEER: VERDECKT },
        });
    });

    it("never changes its input (getClient keys its cache on JSON.stringify of the entry)", () => {
        for (const config of [HTTP, STDIO]) {
            const before = structuredClone(config);
            const out = verdeckeEintrag(config);
            expect(config).toEqual(before);
            expect(out).not.toBe(config);
        }
    });

    it("missing fields stay missing (no undefined keys)", () => {
        const http = verdeckeEintrag({ url: "http://127.0.0.1:8156/mcp" });
        expect(Object.keys(http)).toEqual(["url"]);
        const stdio = verdeckeEintrag({ command: "node" });
        expect(Object.keys(stdio)).toEqual(["command"]);
    });

    it("foreign fields are not taken over", () => {
        const odd = { url: "http://127.0.0.1:8156/mcp", extra: "probe-wert-fremd" } as unknown as Parameters<typeof verdeckeEintrag>[0];
        expect(JSON.stringify(verdeckeEintrag(odd))).not.toContain("probe-wert-fremd");
        const mixed = { command: "node", url: "https://h.example/probe-wert-gemischt" } as unknown as Parameters<typeof verdeckeEintrag>[0];
        expect(verdeckeEintrag(mixed)).toEqual({ command: "node" });
    });
});

describe("geheimeWerte", () => {
    it("header values whole and the bearer part alone", () => {
        const werte = geheimeWerte(HTTP);
        expect(werte).toContain("Bearer probe-wert-bearer-1234");
        expect(werte).toContain("probe-wert-bearer-1234");
        expect(werte).toContain("probe-wert-kopf");
        // "Bearer" alone is shorter than MIN_GEHEIM.
        expect(werte).not.toContain("Bearer");
    });

    it("the whole url, user, password, query values, path pieces, raw and decoded", () => {
        const werte = geheimeWerte({
            url: "https://u-probe-wert:p%40probe-wert@h.example/pfad%2Fprobe-wert/mcp?token=probe-wert%20abfrage",
        });
        expect(werte).toContain("https://u-probe-wert:p%40probe-wert@h.example/pfad%2Fprobe-wert/mcp?token=probe-wert%20abfrage");
        expect(werte).toContain("u-probe-wert");
        expect(werte).toContain("p%40probe-wert");
        expect(werte).toContain("p@probe-wert");
        expect(werte).toContain("pfad%2Fprobe-wert");
        expect(werte).toContain("pfad/probe-wert");
        expect(werte).toContain("probe-wert%20abfrage");
        expect(werte).toContain("probe-wert abfrage");
    });

    it("a broken percent sequence is ignored, the raw value still counts", () => {
        const werte = geheimeWerte({ url: "https://h.example/probe-wert%E0%A4%A" });
        expect(werte).toContain("probe-wert%E0%A4%A");
    });

    it("stdio: every env value and every argument", () => {
        const werte = geheimeWerte(STDIO);
        expect(werte).toContain("probe-wert-umgebung");
        expect(werte).toContain("--token=probe-wert-argument");
        expect(werte).toContain("server.js");
    });

    it("the part after '=' of an argument alone, and the fragment of a URL", () => {
        expect(geheimeWerte({ command: "node", args: ["--token=probe-wert-argument"] })).toContain("probe-wert-argument");
        expect(geheimeWerte({ url: "https://h.example/mcp#probe-wert-fragment" })).toContain("probe-wert-fragment");
    });

    it("parts are also split at ';' and ',' (cookies, lists)", () => {
        const werte = geheimeWerte({
            url: "https://h.example/mcp",
            headers: { Cookie: "sid=probe-wert-sitzung; x=1", Liste: "a=probe-wert-eins,b=probe-wert-zwei" },
        });
        expect(werte).toContain("probe-wert-sitzung");
        expect(werte).toContain("probe-wert-eins");
        expect(werte).toContain("probe-wert-zwei");
        expect(werte.filter((w) => w !== "sid=probe-wert-sitzung; x=1" && w !== "a=probe-wert-eins,b=probe-wert-zwei")
            .some((w) => w.includes(";") || w.includes(","))).toBe(false);
    });

    it("a query without '=' counts as a value", () => {
        expect(geheimeWerte({ url: "https://h.example/mcp?abcdef0123456789" })).toContain("abcdef0123456789");
    });

    it("minimum length, no duplicates, longest first", () => {
        const werte = geheimeWerte({
            url: "https://h.example/mcp",
            headers: { a: "kurz", b: "1234567", c: "12345678", d: "probe-wert-lang", e: "probe-wert-lang" },
        });
        expect(werte.every((w) => w.length >= MIN_GEHEIM)).toBe(true);
        expect(werte).not.toContain("kurz");
        expect(werte).not.toContain("1234567");
        expect(werte).toContain("12345678");
        expect(new Set(werte).size).toBe(werte.length);
        for (let i = 1; i < werte.length; i++) {
            expect(werte[i - 1].length).toBeGreaterThanOrEqual(werte[i].length);
        }
    });
});

describe("verdeckeText", () => {
    it("replaces every literal occurrence, special characters included", () => {
        const wert = "probe.*+?$()[]wert";
        const text = `a ${wert} b ${wert} c probeXXwert`;
        expect(verdeckeText(text, [wert])).toBe(`a ${VERDECKT} b ${VERDECKT} c probeXXwert`);
    });

    it("$-patterns in the value are not interpreted", () => {
        expect(verdeckeText("x $& y $1 z", ["$&", "$1"])).toBe(`x ${VERDECKT} y ${VERDECKT} z`);
    });

    it("longer values are replaced before their parts", () => {
        const text = "Authorization: Bearer probe-wert-bearer-1234";
        expect(verdeckeText(text, ["probe-wert-bearer-1234", "Bearer probe-wert-bearer-1234"])).toBe(`Authorization: ${VERDECKT}`);
    });

    it("an empty value changes nothing", () => {
        expect(verdeckeText("abc", [""])).toBe("abc");
    });
});

describe("verdeckeFehlertext", () => {
    const config = {
        url: "https://h.example/probe-wert-pfad/mcp?token=probe-wert-abfrage",
        headers: { Authorization: "Bearer probe-wert-bearer-1234" },
    };

    it("the whole address becomes protocol//host/[hidden]", () => {
        expect(verdeckeFehlertext(`fetch ${config.url} failed`, config)).toBe("fetch https://h.example/[hidden] failed");
    });

    it("also in its normalized form (URL.href)", () => {
        const roh = { url: "HTTPS://H.Example/probe-wert-pfad" };
        expect(new URL(roh.url).href).toBe("https://h.example/probe-wert-pfad");
        expect(verdeckeFehlertext("GET https://h.example/probe-wert-pfad: 404", roh)).toBe("GET https://h.example/[hidden]: 404");
    });

    it("then every other secret value as before", () => {
        const text = verdeckeFehlertext("401 Bearer probe-wert-bearer-1234 for https://h.example/probe-wert-pfad/mcp", config);
        expect(text).toBe(`401 ${VERDECKT} for https://h.example/${VERDECKT}/mcp`);
    });

    it("an entry without url: only the values", () => {
        expect(verdeckeFehlertext("x probe-wert-umgebung", STDIO)).toBe(`x ${VERDECKT}`);
    });
});

describe("enthaeltVerdecktes", () => {
    it.each([
        ["url", { url: `https://h.example/${VERDECKT}` }],
        ["header", { url: "https://h.example/mcp", headers: { Authorization: VERDECKT } }],
        ["header part", { url: "https://h.example/mcp", headers: { Authorization: `Bearer ${VERDECKT}` } }],
        ["env", { command: "node", env: { A: VERDECKT } }],
        ["arg", { command: "node", args: ["x.js", VERDECKT] }],
        ["command", { command: `node ${VERDECKT}` }],
    ])("%s", (_label, config) => {
        expect(enthaeltVerdecktes(config)).toBe(true);
    });

    it("false without the placeholder", () => {
        expect(enthaeltVerdecktes(HTTP)).toBe(false);
        expect(enthaeltVerdecktes(STDIO)).toBe(false);
        expect(enthaeltVerdecktes({ url: "https://h.example/mcp" })).toBe(false);
    });
});

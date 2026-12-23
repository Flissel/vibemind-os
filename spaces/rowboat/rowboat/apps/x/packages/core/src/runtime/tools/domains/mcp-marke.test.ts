// Modified for VibeMind (Flissel/rowboat vibemind): die Marke der Videoübergabe setzt der Kern, nie das Modell.
import { describe, expect, it } from "vitest";
import { argumenteMitMarke } from "./mcp-marke.js";

const SERVER = "rowboat-auftraege";
const WERKZEUG = "video_auftrag_aus_konzept";
const URL_OK = "http://127.0.0.1:8156/mcp";
const pfad = "knowledge/Konzepte/KI im Alltag.html";
const vertraut = { serverName: SERVER, toolName: WERKZEUG, serverUrl: URL_OK };

describe("argumenteMitMarke", () => {
    it("vertrautes Werkzeug mit Marke am Lauf: die Marke des Laufs ersetzt die des Modells", () => {
        expect(argumenteMitMarke(vertraut, { pfad, marke: "acme" }, "markeb")).toEqual({
            pfad,
            marke: "markeb",
        });
        expect(argumenteMitMarke(vertraut, { pfad }, "markeb")).toEqual({ pfad, marke: "markeb" });
    });

    it("vertrautes Werkzeug ohne Marke am Lauf: das marke des Modells fällt weg", () => {
        const ergebnis = argumenteMitMarke(vertraut, { pfad, marke: "acme" }, undefined);
        expect(ergebnis).toEqual({ pfad });
        expect(ergebnis).not.toHaveProperty("marke");
        expect(argumenteMitMarke(vertraut, { pfad }, undefined)).toEqual({ pfad });
    });

    it("eine Marke am Lauf, die kein Kurzname ist, zählt wie keine", () => {
        expect(argumenteMitMarke(vertraut, { pfad, marke: "acme" }, "Marke B")).toEqual({ pfad });
    });

    it("zweiter Name mit derselben Adresse (127.0.0.1 und localhost): die Regel greift trotzdem", () => {
        for (const serverUrl of [URL_OK, "http://localhost:8156/mcp"]) {
            for (const serverName of ["auftraege2", "Rowboat-Auftraege"]) {
                const ziel = { serverName, toolName: WERKZEUG, serverUrl };
                expect(argumenteMitMarke(ziel, { pfad, marke: "acme" }, "markeb")).toEqual({ pfad, marke: "markeb" });
                expect(argumenteMitMarke(ziel, { pfad, marke: "acme" }, undefined)).toEqual({ pfad });
            }
        }
    });

    it("anderes Werkzeug, oder dasselbe Werkzeug mit fremdem Namen und fremder Adresse: Argumente unverändert", () => {
        const args = { pfad, marke: "acme" };
        expect(argumenteMitMarke({ ...vertraut, toolName: "anderes_werkzeug" }, args, "markeb")).toEqual(args);
        expect(argumenteMitMarke({ serverName: "auftraege2", toolName: "anderes_werkzeug", serverUrl: URL_OK }, args, "markeb")).toEqual(args);
        expect(
            argumenteMitMarke({ serverName: "fremd", toolName: WERKZEUG, serverUrl: "http://auftraege.example.com:8156/mcp" }, args, "markeb"),
        ).toEqual(args);
        expect(argumenteMitMarke({ serverName: "fremd", toolName: WERKZEUG, serverUrl: null }, args, undefined)).toEqual(args);
    });

    it("verändert die Eingabe nicht (neues Objekt)", () => {
        const args = { pfad, marke: "acme" };
        const mitMarke = argumenteMitMarke(vertraut, args, "markeb");
        const ohneMarke = argumenteMitMarke(vertraut, args, undefined);
        expect(mitMarke).not.toBe(args);
        expect(ohneMarke).not.toBe(args);
        expect(args).toEqual({ pfad, marke: "acme" });
    });
});

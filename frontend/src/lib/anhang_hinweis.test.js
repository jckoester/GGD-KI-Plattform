import { describe, expect, it } from "vitest";
import {
    ANHANG_HINWEIS_SCHLUESSEL,
    ANHANG_HINWEIS_TEXT,
    anhangHinweisAn,
    zeigeAnhangHinweis,
} from "./anhang_hinweis.js";

describe("Hinweis bei Dateien im Chat", () => {
    it("ist ohne Einstellung eingeschaltet", () => {
        expect(anhangHinweisAn(undefined)).toBe(true);
        expect(anhangHinweisAn({})).toBe(true);
    });

    it("lässt sich abschalten", () => {
        expect(anhangHinweisAn({ [ANHANG_HINWEIS_SCHLUESSEL]: false })).toBe(false);
        expect(anhangHinweisAn({ [ANHANG_HINWEIS_SCHLUESSEL]: true })).toBe(true);
    });

    it("erscheint nur mit angehängter Datei", () => {
        expect(zeigeAnhangHinweis({}, [])).toBe(false);
        expect(zeigeAnhangHinweis({}, [{ id: "a", status: "uploading" }])).toBe(true);
        expect(zeigeAnhangHinweis({ [ANHANG_HINWEIS_SCHLUESSEL]: false }, [{ id: "a" }])).toBe(false);
    });

    it("sagt, dass Dateien nicht geprüft werden und an den Anbieter gehen", () => {
        expect(ANHANG_HINWEIS_TEXT).toMatch(/keine Dateien/);
        expect(ANHANG_HINWEIS_TEXT).toMatch(/KI-Anbieter/);
    });
});

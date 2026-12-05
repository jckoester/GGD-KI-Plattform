import { describe, it, expect } from "vitest";
import { SEITENTEXTE, TEXTGRUPPEN, textAusTab, gruppeVon } from "./seitentexte.js";

describe("Seitentexte", () => {
    it("jeder Text steht in genau einer Gruppe", () => {
        const alle = TEXTGRUPPEN.flatMap((g) => g.schluessel);
        expect(alle.sort()).toEqual(Object.keys(SEITENTEXTE).sort());
    });

    it("die Hinweise sind eine Gruppe mit vier Texten", () => {
        expect(gruppeVon("zugang_abgeschaltet").titel).toBe("Hinweise");
        expect(gruppeVon("hilfe").schluessel).toHaveLength(4);
    });

    it("unbekannte Angaben in der Adresse führen zum Impressum", () => {
        expect(textAusTab("regeln")).toBe("regeln");
        expect(textAusTab(null)).toBe("impressum");
        expect(textAusTab("toString")).toBe("impressum");
    });
});

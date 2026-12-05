import { describe, expect, it } from "vitest";
import { buchungAus, reserveVorschlag } from "./schultopf.js";

describe("reserveVorschlag", () => {
    it("Wochen × Ø-Betrag × Personen, aufgerundet", () => {
        expect(reserveVorschlag(3, 0.065, 750)).toBe(147); // 146,25
        expect(reserveVorschlag(3, 1.0, "75")).toBe(225);
    });
    it("unbrauchbare Personenzahl", () => {
        expect(reserveVorschlag(3, 1, "")).toBeNull();
        expect(reserveVorschlag(3, 1, "7,5")).toBeNull();
        expect(reserveVorschlag(3, 1, -1)).toBeNull();
    });
});

describe("buchungAus", () => {
    const basis = { topf: "schueler", art: "reserve", betrag: "120", grund: "Haushalt 2027" };
    it("gültige Reserve", () => {
        expect(buchungAus(basis)).toEqual({
            buchung: { topf: "schueler", art: "reserve", betrag_eur: 120, grund: "Haushalt 2027" },
        });
    });
    it("negative Korrektur erlaubt, negative Reserve nicht", () => {
        expect(buchungAus({ ...basis, art: "korrektur", betrag: "-5,50" }).buchung.betrag_eur).toBe(-5.5);
        expect(buchungAus({ ...basis, betrag: "-5" }).fehler).toMatch(/Korrektur/);
    });
    it.each([
        [{ betrag: "" }, /Betrag/],
        [{ betrag: "0" }, /Betrag/],
        [{ grund: " a " }, /Grund/],
        [{ betrag: "200000" }, /unplausibel/],
    ])("Fehler %o", (aenderung, muster) => {
        expect(buchungAus({ ...basis, ...aenderung }).fehler).toMatch(muster);
    });
});

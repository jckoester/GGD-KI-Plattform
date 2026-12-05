import { describe, expect, it } from "vitest";
import {
    feldwert,
    jahresStatus,
    summe,
    systemVorschlag,
    vorschlag,
    zahl,
    zeitraumText,
} from "./haushaltsansatz.js";

const GRUNDLAGE = {
    unterrichtswochen: 40,
    schueler_wochenbetrag_eur: 0.065,
    schueler_konten: 400,
    lehrkraefte_wochenbetrag_eur: 1.0,
    lehrkraefte_konten: 70,
    system_anteil: 0.15,
};

describe("zahl", () => {
    it.each([
        ["1234,5", 1234.5],
        ["1.234,50", 1234.5],
        ["1234.5", 1234.5],
        [" 900 € ", 900],
        ["0", 0],
        ["", null],
        ["viel", null],
        [null, null],
    ])("%s → %s", (ein, aus) => expect(zahl(ein)).toBe(aus));
});

it("feldwert mit Komma und zwei Stellen", () => {
    expect(feldwert(1234.5)).toBe("1234,50");
    expect(feldwert(null)).toBe("");
});

it("Zeitraum Dezember bis November", () => {
    expect(zeitraumText("2026-12-01", "2027-11-30")).toBe("Dez. 2026 – Nov. 2027");
});

it("Status der Jahre", () => {
    expect(jahresStatus(2027, 2027)).toBe("läuft");
    expect(jahresStatus(2028, 2027)).toBe("nächstes");
    expect(jahresStatus(2026, 2027)).toBe("abgeschlossen");
});

describe("vorschlag", () => {
    it("Wochenbetrag × Personen × Wochen, System als Anteil", () => {
        expect(vorschlag(GRUNDLAGE, 750, 75)).toEqual({
            schueler_eur: 1950,
            lehrkraefte_eur: 3000,
            system_eur: 292.5,
        });
    });
    it("ohne Unterrichtswochen kein Vorschlag", () => {
        expect(vorschlag({ ...GRUNDLAGE, unterrichtswochen: null }, 750, 75)).toBeNull();
    });
    it("unbrauchbare Personenzahl", () => {
        expect(vorschlag(GRUNDLAGE, "", 75)).toBeNull();
        expect(vorschlag(GRUNDLAGE, "0", 75)).not.toBeNull();
        expect(vorschlag(GRUNDLAGE, -1, 75)).toBeNull();
        expect(vorschlag(GRUNDLAGE, 7.5, 75)).toBeNull();
    });
});

it("Systemvorschlag folgt dem Schüleransatz", () => {
    expect(systemVorschlag(1000, 0.15)).toBe(150);
    expect(systemVorschlag(null, 0.15)).toBeNull();
});

it("Summe nur bei drei gültigen Eingaben", () => {
    expect(summe("1000", "500,5", "150")).toBe(1650.5);
    expect(summe("1000", "", "150")).toBeNull();
    expect(summe("1000", "-1", "150")).toBeNull();
});

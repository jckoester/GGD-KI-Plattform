import { describe, expect, it } from "vitest";
import {
    anteilProzent,
    feldwert,
    jahresStatus,
    verfuegbar,
    verteilung,
    zahl,
    zeitraumText,
    hinweise,
    grundlagenText,
    planAusEingaben,
    bremsText,
    waechterText,
    weichtAb,
} from "./haushaltsansatz.js";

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

describe("verteilung", () => {
    it("Rest an die Schüler:innen, System als Anteil davon, Summe geht auf", () => {
        expect(verteilung("4000", "1240", "15")).toEqual({
            schueler_eur: 2400,
            lehrkraefte_eur: 1240,
            system_eur: 360,
        });
        const v = verteilung("1000", "333,33", "15");
        expect(v.schueler_eur + v.lehrkraefte_eur + v.system_eur).toBeCloseTo(1000, 2);
    });
    it("Anteil 0 → kein Systemposten", () => {
        expect(verteilung("100", "40", "0")).toEqual({
            schueler_eur: 60,
            lehrkraefte_eur: 40,
            system_eur: 0,
        });
    });
    it.each([
        ["", "10", "15"],
        ["100", "120", "15"],
        ["100", "10", "150"],
        ["100", "-1", "15"],
    ])("unbrauchbar: %s / %s / %s", (g, l, a) => expect(verteilung(g, l, a)).toBeNull());
});

it("Anteil aus dem Eintrag oder der Vorgabe", () => {
    expect(anteilProzent({ eingetragen: true, schueler_eur: 2400, system_eur: 360 }, 0.15)).toBe(15);
    expect(anteilProzent({ eingetragen: false }, 0.15)).toBe(15);
    expect(anteilProzent(null, 0.2)).toBe(20);
});

describe("verfuegbar", () => {
    it("je Woche, Jahr, Bedarf und Rest", () => {
        expect(verfuegbar(2400, 38, 50)).toEqual({
            jeWoche: 63.16,
            jahr: 2400,
            bedarfJahr: 1900,
            rest: 500,
        });
    });
    it("Überschreitung als negativer Rest", () => {
        expect(verfuegbar(1000, 40, 30).rest).toBe(-200);
    });
    it("ohne Ansatz oder Wochen nichts", () => {
        expect(verfuegbar(null, 38, 50)).toBeNull();
        expect(verfuegbar(100, null, 50)).toBeNull();
    });
});

const SICHT = {
    haushaltsjahr: 2027,
    eingetragen: true,
    vorsprung_wochen: 5,
    wochen_vergangen: 2,
    wochen_gesamt: 40,
    wochen_geschaetzt: 11,
    schueler_konten: 400,
    lehrkraefte_konten: 70,
    posten: [
        { posten: "schueler", ueber_ansatz: false, hoechstfall_ueber_ansatz: false },
        { posten: "lehrkraefte", ueber_ansatz: true, hoechstfall_ueber_ansatz: true },
        { posten: "system", ueber_ansatz: true, hoechstfall_ueber_ansatz: false },
        { posten: "summe", ueber_ansatz: false, hoechstfall_ueber_ansatz: true },
    ],
};

describe("hinweise", () => {
    it("Warnungen je Posten, System eigens, Höchstfall als Info", () => {
        const h = hinweise(SICHT);
        expect(h.map((x) => x.art)).toEqual(["warnung", "warnung", "info"]);
        expect(h[0].text).toMatch(/^Lehrkräfte/);
        expect(h[1].text).toMatch(/Systemansatz/);
        expect(h[2].text).toMatch(/5 Wochen/);
    });
    it("ohne Ansatz nur der Hinweis darauf", () => {
        const h = hinweise({ ...SICHT, eingetragen: false });
        expect(h).toHaveLength(1);
        expect(h[0].text).toMatch(/kein Haushaltsansatz/);
    });
    it("nichts ohne Daten", () => expect(hinweise(null)).toEqual([]));
});

it("Grundlagen nennen Wochen, Schätzung und Konten", () => {
    expect(grundlagenText(SICHT)).toBe(
        "2 von 40 Unterrichtswochen vergangen; 11 davon nach dem Kalender des laufenden Schuljahres geschätzt; Zusage mit 400 Schüler:innen- und 70 Lehrkräfte-Konten (angemeldet).",
    );
    expect(grundlagenText({ ...SICHT, wochen_gesamt: null })).toMatch(/nicht ermittelbar/);
});

const GRADES = [
    { key: "jahrgang-5", max_budget_eur: 0.04 },
    { key: "lehrkraefte", max_budget_eur: 1.0 },
];

describe("planAusEingaben", () => {
    it("Zahlen je Schlüssel", () => {
        expect(planAusEingaben(GRADES, { "jahrgang-5": "0,05", lehrkraefte: 1.2 },
                               { "jahrgang-5": "90", lehrkraefte: 70 })).toEqual({
            betraege: { "jahrgang-5": 0.05, lehrkraefte: 1.2 },
            personen: { "jahrgang-5": 90, lehrkraefte: 70 },
        });
    });
    it("unvollständig oder unsinnig → null", () => {
        expect(planAusEingaben(GRADES, { "jahrgang-5": "0" , lehrkraefte: 1 }, { "jahrgang-5": 1, lehrkraefte: 1 })).toBeNull();
        expect(planAusEingaben(GRADES, { "jahrgang-5": 1, lehrkraefte: 1 }, { "jahrgang-5": "1,5", lehrkraefte: 1 })).toBeNull();
        expect(planAusEingaben(GRADES, { "jahrgang-5": 1 }, { "jahrgang-5": 1, lehrkraefte: 1 })).toBeNull();
    });
});

it("weichtAb vergleicht nur geplante Schlüssel", () => {
    expect(weichtAb(null, GRADES)).toBe(false);
    expect(weichtAb({ betraege: { "jahrgang-5": 0.04 } }, GRADES)).toBe(false);
    expect(weichtAb({ betraege: { lehrkraefte: 1.2 } }, GRADES)).toBe(true);
});

describe("Haushaltsbremse", () => {
    const fmt = (x) => `${x} €`;
    it("Texte je Zustand", () => {
        expect(bremsText({ topf: "schueler", eingetragen: false }, fmt)).toMatch(/ohne Haushaltsansatz/);
        expect(bremsText({ topf: "schueler", eingetragen: true, gebremst: false, spielraum_eur: 240 }, fmt))
            .toBe("Schüler:innen: Nachschläge möglich — Spielraum 240 €");
        expect(bremsText({ topf: "lehrkraefte", eingetragen: true, gebremst: true, spielraum_eur: -20 }, fmt))
            .toBe("Lehrkräfte: Nachschläge pausiert — es fehlen 20 €");
    });
    it("gebremster Topf erscheint als Warnung", () => {
        const h = hinweise({ ...SICHT, bremse: [{ topf: "schueler", gebremst: true }] });
        expect(h.some((x) => /Schüler:innen sind pausiert/.test(x.text))).toBe(true);
    });
});

describe("Wächter", () => {
    const w = { geprueft_am: "2026-12-07T05:00:00+00:00", eingetragen: true, verletzt: false, unvollstaendig: 0 };
    it("Texte", () => {
        expect(waechterText(null)).toBeNull();
        expect(waechterText(w)).toBe("Montagslauf vom 7.12.2026: Zusagen innerhalb des Ansatzes.");
        expect(waechterText({ ...w, verletzt: true, unvollstaendig: 2 })).toMatch(/übersteigen.*2 Fehler/);
        expect(waechterText({ ...w, eingetragen: false })).toMatch(/nicht geprüft/);
    });
    it("Verletzung erscheint als Warnung", () => {
        const h = hinweise({ ...SICHT, waechter: { ...w, verletzt: true } });
        expect(h.some((x) => /Montagslauf hat festgestellt/.test(x.text))).toBe(true);
    });
});

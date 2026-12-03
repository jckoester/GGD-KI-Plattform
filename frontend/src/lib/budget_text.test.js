import { describe, it, expect } from "vitest";
import {
    budgetSegmente,
    nachschlagAngaben,
    zuwachsText,
    zuwachsRegel,
    naechsteAufbuchung,
    zuwachsKurz,
    uebertragText,
    kostenAnzeige,
    kostenErklaerung,
    zuschlagText,
} from "./budget_text.js";
import { text as einheitenText } from "./einheiten.js";

describe("zuwachsText", () => {
    it("nennt Betrag und Termin", () => {
        const text = zuwachsText({
            wochenbetrag_eur: 0.04,
            naechste_aufstockung: "2026-09-21", // Montag
        });
        // Kein zweiter Punkt am Ende: „Mo., 21.09." bringt ihn schon mit.
        expect(text).toBe(
            `Jede Unterrichtswoche kommen ${einheitenText(400)} dazu — das nächste Mal am Mo., 21.09.`,
        );
        expect(text).not.toMatch(/\.\.$/);
    });

    it("sagt am Schuljahresende, dass nichts mehr kommt", () => {
        // Ohne Folgetermin wäre „wächst jede Woche" eine falsche Zusage.
        expect(zuwachsText({ wochenbetrag_eur: 0.04, naechste_aufstockung: null })).toBe(
            "Bis zum Schuljahresende kommt kein Guthaben mehr dazu.",
        );
    });

    it("schweigt, wenn die Angaben fehlen", () => {
        // Lieber nichts sagen als etwas Halbes — der Restbetrag steht daneben.
        expect(zuwachsText(null)).toBeNull();
        expect(zuwachsText({})).toBeNull();
        expect(zuwachsText({ wochenbetrag_eur: 0 })).toBeNull();
        expect(zuwachsText({ wochenbetrag_eur: null, naechste_aufstockung: "2026-09-21" }))
            .toBeNull();
    });

    it("hält ein kaputtes Datum aus", () => {
        expect(
            zuwachsText({ wochenbetrag_eur: 0.04, naechste_aufstockung: "kein-datum" }),
        ).toBe("Bis zum Schuljahresende kommt kein Guthaben mehr dazu.");
    });
});

describe("naechsteAufbuchung", () => {
    it("Termin und Betrag, für die Zeile unter dem Balken", () => {
        expect(naechsteAufbuchung({ wochenbetrag_eur: 0.04, naechste_aufstockung: "2026-09-21" }))
            .toBe(`Nächste Aufbuchung: Mo., 21.09. (+${einheitenText(400)})`);
    });

    it("am Schuljahresende ehrlich, ohne Angaben nichts", () => {
        expect(naechsteAufbuchung({ wochenbetrag_eur: 0.04, naechste_aufstockung: null }))
            .toBe("Bis zum Schuljahresende kommt kein Guthaben mehr dazu.");
        expect(naechsteAufbuchung({})).toBeNull();
    });
});

describe("zuwachsRegel", () => {
    it("allgemein, ohne Betrag; ohne Wochenbetrag nichts", () => {
        expect(zuwachsRegel({ wochenbetrag_eur: 0.04 })).toBe(
            "Jede Unterrichtswoche kommt ein Wochenbetrag dazu.",
        );
        expect(zuwachsRegel({ wochenbetrag_eur: 0 })).toBeNull();
        expect(zuwachsRegel(null)).toBeNull();
    });
});

describe("zuwachsKurz", () => {
    it("passt in die Seitenleiste", () => {
        expect(
            zuwachsKurz({ wochenbetrag_eur: 0.31, naechste_aufstockung: "2026-09-21" }),
        ).toBe(`+${einheitenText(3100)} am Mo., 21.09.`);
    });

    it("schweigt ohne Termin", () => {
        expect(zuwachsKurz({ wochenbetrag_eur: 0.31, naechste_aufstockung: null })).toBeNull();
        expect(zuwachsKurz({})).toBeNull();
    });
});

describe("uebertragText", () => {
    it("nennt Wochenzahl und Betrag statt „einige Wochen“", () => {
        expect(uebertragText({ wochenbetrag_eur: 0.04, vorsprung_wochen: 3 })).toBe(
            `Ungenutztes bleibt dir erhalten — bis zu ${einheitenText(1200)}, dem Betrag von 3 Wochen. ` +
                "Mehr sammelt sich nicht an.",
        );
    });

    it("beugt den Singular", () => {
        expect(uebertragText({ wochenbetrag_eur: 0.5, vorsprung_wochen: 1 })).toBe(
            `Ungenutztes bleibt dir erhalten — bis zu ${einheitenText(5000)}, dem Betrag von einer Woche. ` +
                "Mehr sammelt sich nicht an.",
        );
    });

    it("nennt ohne Wochenbetrag wenigstens die Wochen", () => {
        expect(uebertragText({ vorsprung_wochen: 3 })).toBe(
            "Ungenutztes bleibt dir erhalten, höchstens aber der Betrag von 3 Wochen.",
        );
    });

    it("schweigt ohne konfigurierten Vorsprung", () => {
        expect(uebertragText({ wochenbetrag_eur: 0.04 })).toBeNull();
        expect(uebertragText({ vorsprung_wochen: 0 })).toBeNull();
        expect(uebertragText(null)).toBeNull();
    });
});

describe("kostenAnzeige", () => {
    it("meldet den ausstehenden Zustand statt zu schweigen", () => {
        // Nichts anzuzeigen wäre von „hat nichts gekostet" nicht zu unterscheiden.
        expect(kostenAnzeige(null, "ausstehend")).toEqual({
            text: "Kosten werden ermittelt …",
            unsicher: true,
        });
    });

    it("meldet ausstehend auch dann, wenn schon ein Teilbetrag dasteht", () => {
        // Bildkosten sind sofort bekannt, die Textkosten noch nicht.
        expect(kostenAnzeige(einheitenText(4), "ausstehend").unsicher).toBe(true);
    });

    it("kennzeichnet eine Teilsumme als Untergrenze", () => {
        expect(kostenAnzeige(einheitenText(1), "unvollstaendig")).toEqual({
            text: `mindestens ${einheitenText(1)}`,
            unsicher: true,
        });
    });

    it("zeigt den belastbaren Betrag schlicht", () => {
        expect(kostenAnzeige(einheitenText(2), "vollstaendig")).toEqual({
            text: einheitenText(2),
            unsicher: false,
        });
    });

    it("behandelt fehlenden Zustand wie belastbar", () => {
        // Bestandszeilen vor Migration 0058 tragen `null` — für sie gab es die
        // Unterscheidung nicht, und eine Warnung wäre eine erfundene Aussage.
        expect(kostenAnzeige(einheitenText(2), null)).toEqual({ text: einheitenText(2), unsicher: false });
    });

    it("zeigt ohne Betrag und ohne Zustand gar nichts", () => {
        expect(kostenAnzeige(null, null)).toBeNull();
        expect(kostenAnzeige(undefined)).toBeNull();
    });
});

describe("kostenErklaerung", () => {
    it("erklärt beide unsicheren Zustände", () => {
        expect(kostenErklaerung("ausstehend")).toContain("Verzögerung");
        expect(kostenErklaerung("unvollstaendig")).toContain("höher");
    });

    it("erklärt nichts, wo es nichts zu erklären gibt", () => {
        expect(kostenErklaerung("vollstaendig")).toBeNull();
        expect(kostenErklaerung(null)).toBeNull();
    });
});


describe("zuschlagText", () => {
    it("nennt den Zuschlag in Einheiten und dass er mit dem Schuljahr endet", () => {
        // 0,55 USD / 1,1 × 10 000 = 5 000 Einheiten
        expect(zuschlagText({ zuschlag_usd: 0.55, eur_usd_rate: 1.1, einheiten_je_euro: 10000 }))
            .toBe(`Darin enthalten: ${einheitenText(5000)} als Zuschlag in diesem Schuljahr.`);
    });

    it("schweigt ohne Zuschlag", () => {
        expect(zuschlagText({ zuschlag_usd: 0, eur_usd_rate: 1.1 })).toBeNull();
        expect(zuschlagText({ zuschlag_usd: null, eur_usd_rate: 1.1 })).toBeNull();
        expect(zuschlagText({})).toBeNull();
    });

    it("schweigt ohne Kurs, statt eine falsche Zahl zu nennen", () => {
        expect(zuschlagText({ zuschlag_usd: 0.55 })).toBeNull();
    });
});

describe("budgetSegmente", () => {
    // Wochenbetrag 0,10 € bei Kurs 1 → 0,10 je Segment, fünf Segmente
    const basis = { wochenbetrag_eur: 0.1, eur_usd_rate: 1, vorsprung_wochen: 5 };

    it("ein volles Wochenguthaben ist ein volles Segment", () => {
        const s = budgetSegmente({ ...basis, remaining_usd: 0.1 });
        expect(s.segmente).toEqual([1]);
        expect(s.knapp).toBe(false);
    });

    it("Angespartes füllt weitere Segmente, das letzte anteilig", () => {
        expect(budgetSegmente({ ...basis, remaining_usd: 0.25 }).segmente).toEqual([1, 1, 0.5]);
    });

    it("nur Segmente mit Guthaben — leere werden nicht gezeichnet", () => {
        expect(budgetSegmente({ ...basis, remaining_usd: 0.04 }).segmente).toEqual([0.4]);
        expect(budgetSegmente({ ...basis, remaining_usd: 0.2 }).segmente).toEqual([1, 1]);
        // Rundungsrest öffnet kein weiteres Segment
        expect(budgetSegmente({ ...basis, remaining_usd: 0.1004 }).segmente).toEqual([1]);
    });

    it("mehr als alle Segmente zeigt `ueber`", () => {
        const s = budgetSegmente({ ...basis, remaining_usd: 0.8 });
        expect(s.segmente).toEqual([1, 1, 1, 1, 1]);
        expect(s.ueber).toBe(true);
    });

    it("rot erst unter der Nachschlag-Schwelle", () => {
        const mit = { ...basis, nachschlag: { schwelle_usd: 0.015 } };
        expect(budgetSegmente({ ...mit, remaining_usd: 0.02 }).knapp).toBe(false);
        expect(budgetSegmente({ ...mit, remaining_usd: 0.01 }).knapp).toBe(true);
        // ohne Angabe: 15 % eines Wochenbetrags
        expect(budgetSegmente({ ...basis, remaining_usd: 0.014 }).knapp).toBe(true);
    });

    it("negativer Rest ist leer, nicht negativ", () => {
        const s = budgetSegmente({ ...basis, remaining_usd: -0.1 });
        expect(s.segmente).toEqual([0]);
        expect(s.knapp).toBe(true);
    });

    it("ohne Wochenbetrag kein Balken", () => {
        expect(budgetSegmente({ remaining_usd: 2, max_budget_usd: 4 })).toBe(null);
        expect(budgetSegmente({})).toBe(null);
    });
});

describe("nachschlagAngaben", () => {
    const b = (n) => ({ eur_usd_rate: 1, einheiten_je_euro: 10000, nachschlag: n });
    const basis = { genutzt: 1, kontingent: 5, topf: "gut", betrag_usd: 0.04, moeglich: false, grund: "genug" };

    it("nennt Kontingent und Topf", () => {
        const a = nachschlagAngaben(b(basis));
        expect(a.genutzt).toBe("Du hast 1 von 5 Nachschlägen in diesem Halbjahr genutzt.");
        expect(a.topf).toBe("Der Schultopf ist gerade gut gefüllt.");
        expect(a.regel).toMatch(/einmal je Woche und 5-mal je Halbjahr\.$/);
    });

    it("Knopf mit Betrag, wenn möglich", () => {
        expect(nachschlagAngaben(b({ ...basis, moeglich: true, grund: null })).knopf)
            .toBe("Nachschlag holen (+400 Einheiten)");
    });

    it("„genug“ wird nicht erklärt, andere Gründe schon", () => {
        expect(nachschlagAngaben(b(basis)).hinweis).toBe(null);
        expect(nachschlagAngaben(b({ ...basis, grund: "topf_leer", grund_text: "Topf leer." })).hinweis)
            .toBe("Topf leer.");
    });

    it("ohne Angaben nichts", () => {
        expect(nachschlagAngaben({})).toBe(null);
    });
});

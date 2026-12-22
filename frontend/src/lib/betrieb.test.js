import { describe, expect, it } from "vitest";
import { dauer, gesamtstatus, groesse, GUARDRAIL, hinweis, TAKT, WECHSEL, ZUSTAND } from "./betrieb.js";

describe("betrieb", () => {
  it("kennt alle Zustände und Takte des Backends", () => {
    expect(Object.keys(ZUSTAND).sort()).toEqual(["fehler", "nie", "ok", "ueberfaellig"]);
    expect(Object.keys(TAKT).sort()).toEqual(["monatlich", "taeglich", "werktags", "woechentlich"]);
    expect(Object.keys(GUARDRAIL).sort()).toEqual(["gestoert", "kein_bericht", "ok", "veraltet"]);
  });

  it("schreibt Größen", () => {
    expect(groesse(123_600_000_000)).toBe("124 GB");
    expect(groesse(4_500_000_000)).toBe("4,5 GB");
    expect(groesse(250_000_000)).toBe("250 MB");
    expect(groesse(null)).toBe("–");
  });

  it("schreibt Dauern", () => {
    const t = "2026-11-30T02:00:00+00:00";
    expect(dauer(t, "2026-11-30T02:00:03+00:00")).toBe("3 s");
    expect(dauer(t, "2026-11-30T02:04:10+00:00")).toBe("4 min");
    expect(dauer(t, "2026-11-30T03:05:00+00:00")).toBe("1 h 5 min");
    expect(dauer(t, null)).toBe("–");
  });

  it("Hinweis nur, wenn etwas nicht in Ordnung ist", () => {
    expect(hinweis(null)).toBeNull();
    expect(hinweis({ in_ordnung: true, laeufe: [] })).toBeNull();
    const l = (zustand) => ({ zustand });
    expect(hinweis({ in_ordnung: false, laeufe: [l("fehler"), l("nie")], speicher: { knapp: false } }))
      .toBe("Betrieb: Ein automatischer Lauf ist gescheitert oder überfällig.");
    expect(hinweis({ in_ordnung: false, laeufe: [l("fehler"), l("ueberfaellig")], speicher: { knapp: true } }))
      .toBe("Betrieb: 2 automatische Läufe sind gescheitert oder überfällig, und der Speicherplatz auf dem Server wird knapp.");
    expect(hinweis({ in_ordnung: false, laeufe: [], speicher: { knapp: true } }))
      .toBe("Betrieb: Der Speicherplatz auf dem Server wird knapp.");
    expect(hinweis({ in_ordnung: false, laeufe: [], speicher: null, guardrail: { zustand: "veraltet" } }))
      .toBe("Betrieb: Der Jugendschutz-Filter meldet sich nicht mehr.");
    expect(hinweis({ in_ordnung: false, laeufe: [l("fehler")], guardrail: { zustand: "gestoert" } }))
      .toBe("Betrieb: Ein automatischer Lauf ist gescheitert oder überfällig, und der Jugendschutz-Filter ist gestört.");
    // „kein Bericht“ ist kein Problem: ohne andere Befunde kein Hinweis
    expect(hinweis({ in_ordnung: false, laeufe: [], guardrail: { zustand: "kein_bericht" } })).toBeNull();
    expect(hinweis({ in_ordnung: false, laeufe: [], budget: { eingetragen: true, verletzt: true } }))
      .toBe("Betrieb: Die Budget-Zusagen übersteigen den Haushaltsansatz.");
    expect(hinweis({ in_ordnung: false, laeufe: [], buchungen: { anzahl: 25 } }))
      .toBe("Betrieb: 25 Buchungen von Systemkosten gingen verloren.");
    expect(hinweis({ in_ordnung: false, laeufe: [], konfiguration: [{ zaehlt: true }] }))
      .toBe("Betrieb: In der Konfiguration fehlt ein Sicherheitsauslöser oder ist nicht prüfbar.");
    expect(hinweis({ in_ordnung: true, laeufe: [], konfiguration: [{ zaehlt: false }] })).toBeNull();
    expect(hinweis({ in_ordnung: false, laeufe: [], buchungen: { anzahl: 1 } }))
      .toBe("Betrieb: Eine Buchung von Systemkosten ging verloren.");
    // Q: Befunde zum Schuljahr, nur die zählenden.
    expect(hinweis({ in_ordnung: false, laeufe: [], schuljahr: [{ zaehlt: true }, { zaehlt: false }] }))
      .toBe("Betrieb: Zum Schuljahr ist ein Punkt offen.");
    expect(hinweis({ in_ordnung: false, laeufe: [], schuljahr: [{ zaehlt: true }, { zaehlt: true }] }))
      .toBe("Betrieb: Zum Schuljahr sind 2 Punkte offen.");
  });

  it("jede Marke der Checkliste zum Schuljahreswechsel hat ein Wort", () => {
    for (const z of ["ok", "offen", "pruefen", "wartet"]) expect(WECHSEL[z].label).toBeTruthy();
  });

  it("ein Gesamtstatus für die ganze Seite", () => {
    const ok = { in_ordnung: true, laeufe: [], speicher: { knapp: false }, guardrail: { zustand: "ok" } };
    expect(gesamtstatus(ok)).toEqual({
      art: "ok", text: "Alles in Ordnung: Speicherplatz, Jugendschutz-Filter und automatische Läufe." });
    expect(gesamtstatus({ ...ok, guardrail: { zustand: "kein_bericht" }, verzeichnis_fehlt: true }).text)
      .toBe("Kein Problem gefunden — aber vom Jugendschutz-Filter liegt kein Bericht vor, und noch kein automatischer Lauf hat eine Statusdatei geschrieben.");
    expect(gesamtstatus({ ...ok, in_ordnung: false, guardrail: { zustand: "gestoert" } }))
      .toEqual({ art: "warnung", text: "Betrieb: Der Jugendschutz-Filter ist gestört." });
  });
});

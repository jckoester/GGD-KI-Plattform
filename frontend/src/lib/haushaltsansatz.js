/**
 * Haushaltsansatz auf `/budget` (seit 0.86, Päckchen AI Teil B).
 *
 * Drei Posten je Haushaltsjahr in Euro (Schüler:innen, Lehrkräfte, System). Das Haushaltsjahr
 * 2027 zählt den Verbrauch von Dezember 2026 bis November 2027. Die Schulleitung geht vom festen
 * Gesamtbetrag aus und verteilt ihn; die Wochenbeträge folgen daraus (Tabelle auf `/budget`,
 * Zeile „Verfügbar laut Ansatz“).
 */

const MONATE = ["Jan.", "Feb.", "März", "Apr.", "Mai", "Juni", "Juli", "Aug.", "Sep.", "Okt.", "Nov.", "Dez."];

function cent(x) {
    return Math.round(x * 100) / 100;
}

/** Deutsche oder englische Schreibweise → Zahl; leer oder Unsinn → null. */
export function zahl(eingabe) {
    if (eingabe === null || eingabe === undefined) return null;
    let t = String(eingabe).trim().replace(/\s|€/g, "");
    if (t === "") return null;
    if (t.includes(",")) t = t.replace(/\./g, "").replace(",", ".");
    const z = Number(t);
    return Number.isFinite(z) ? z : null;
}

/** Eingabefeld-Text für einen Betrag: „1234,5“ → „1234,50“. */
export function feldwert(eur) {
    return eur == null ? "" : eur.toFixed(2).replace(".", ",");
}

/** „Dez. 2026 – Nov. 2027“ aus ISO-Daten. */
export function zeitraumText(von, bis) {
    const [vj, vm] = von.split("-").map(Number);
    const [bj, bm] = bis.split("-").map(Number);
    return `${MONATE[vm - 1]} ${vj} – ${MONATE[bm - 1]} ${bj}`;
}

/** „läuft“, „nächstes“ oder „abgeschlossen“. */
export function jahresStatus(jahr, laufend) {
    if (jahr === laufend) return "läuft";
    if (jahr === laufend + 1) return "nächstes";
    return "abgeschlossen";
}

/**
 * Verteilt einen festen Gesamtbetrag (so denkt die Schulleitung): Lehrkräfte und der
 * Systemanteil (in Prozent des Schülerpostens, E22) sind eingestellt, die Schüler:innen
 * bekommen den Rest — Schüler = (Gesamt − Lehrkräfte) ÷ (1 + Anteil). Die Posten gehen
 * centgenau in der Summe auf. `null` bei unbrauchbaren Eingaben oder Lehrkräften über dem
 * Gesamtbetrag.
 */
export function verteilung(gesamt, lehrkraefte, anteilProzent) {
    const g = zahl(gesamt);
    const l = zahl(lehrkraefte);
    const a = zahl(anteilProzent);
    if (g === null || l === null || a === null) return null;
    if (g < 0 || l < 0 || a < 0 || a > 100 || l > g) return null;
    const schueler = cent((g - l) / (1 + a / 100));
    return {
        schueler_eur: schueler,
        lehrkraefte_eur: cent(l),
        system_eur: cent(g - l - schueler),
    };
}

/** Systemanteil eines eingetragenen Ansatzes in Prozent (eine Nachkommastelle). */
export function anteilProzent(jahr, vorgabe) {
    if (!jahr?.eingetragen || !jahr.schueler_eur) return Math.round(vorgabe * 1000) / 10;
    return Math.round((jahr.system_eur / jahr.schueler_eur) * 1000) / 10;
}

/**
 * Was ein Posten je Woche hergibt, gegen den Bedarf der Wochenbeträge.
 * `bedarfJeWoche` = Σ Wochenbetrag × Personen. `null` ohne Ansatz oder ohne Wochenzahl.
 */
export function verfuegbar(postenEur, wochen, bedarfJeWoche) {
    if (postenEur === null || postenEur === undefined || !wochen) return null;
    const bedarfJahr = bedarfJeWoche * wochen;
    return {
        jeWoche: cent(postenEur / wochen),
        jahr: cent(postenEur),
        bedarfJahr: cent(bedarfJahr),
        rest: cent(postenEur - bedarfJahr),
    };
}

/**
 * Planung aus den Eingaben der Tabelle: `{ betraege, personen }` oder `null`, solange ein
 * Wochenbetrag fehlt, nicht positiv ist oder eine Nutzerzahl keine ganze Zahl ≥ 0 ist.
 */
export function planAusEingaben(grades, budgets, counts) {
    const betraege = {};
    const personen = {};
    for (const g of grades) {
        const b = zahl(budgets[g.key]);
        if (b === null || b <= 0) return null;
        betraege[g.key] = b;
        const n = zahl(counts[g.key]);
        if (n === null || n < 0 || !Number.isInteger(n)) return null;
        personen[g.key] = n;
    }
    return { betraege, personen };
}

/** Weicht eine gespeicherte Planung von den geltenden Wochenbeträgen ab? */
export function weichtAb(planung, grades) {
    if (!planung?.betraege) return false;
    return grades.some(
        (g) => g.key in planung.betraege && planung.betraege[g.key] !== g.max_budget_eur,
    );
}

// ── Haushaltsjahr-Sicht (Schritt 2) ──────────────────────────────────────────

export const POSTEN_NAME = {
    schueler: "Schüler:innen",
    lehrkraefte: "Lehrkräfte",
    system: "System",
    summe: "Summe",
};

export const ZWECK_NAME = {
    aufgabe: "Aufgabenerkennung",
    vorschlag: "Assistenten-Vorschlag",
    einbettung: "Einbettungen (Suche, Import)",
    hilfesuche: "Hilfesuche",
    messung: "Messungen",
    unbekannt: "ohne Angabe (vor 0.81)",
};

/**
 * Hinweise zur Haushaltsjahr-Sicht: `{ art: "warnung" | "info", text }`.
 * Warnungen, wenn die Hochrechnung einen Posten übersteigt (beim System eigens, weil es
 * dafür kein Limit gibt, E22); Info zum Höchstfall (E21) und zum fehlenden Ansatz (E34).
 */
export function hinweise(sicht) {
    if (!sicht) return [];
    const aus = [];
    if (!sicht.eingetragen) {
        aus.push({
            art: "warnung",
            text: `Für ${sicht.haushaltsjahr} ist kein Haushaltsansatz eingetragen — der Verbrauch lässt sich nicht einordnen.`,
        });
        return aus;
    }
    const p = Object.fromEntries(sicht.posten.map((x) => [x.posten, x]));
    for (const k of ["schueler", "lehrkraefte"]) {
        if (p[k]?.ueber_ansatz) {
            aus.push({
                art: "warnung",
                text: `${POSTEN_NAME[k]}: Bei diesem Tempo wird der Ansatz überschritten.`,
            });
        }
    }
    if (p.system?.ueber_ansatz) {
        aus.push({
            art: "warnung",
            text: "System: Bei diesem Tempo wird der Systemansatz überschritten. Ein Limit gibt es dafür bewusst nicht — sonst fielen Suche und Aufgabenerkennung aus. Den Ansatz anheben oder die Schätzung prüfen.",
        });
    }
    for (const b of sicht.bremse ?? []) {
        if (b.gebremst) {
            aus.push({
                art: "warnung",
                text: `Nachschläge für ${POSTEN_NAME[b.topf]} sind pausiert: Der Ansatz reicht nur noch für die zugesagten Wochenbeträge.`,
            });
        }
    }
    if (sicht.waechter?.eingetragen && sicht.waechter?.verletzt) {
        aus.push({
            art: "warnung",
            text: "Der Montagslauf hat festgestellt: Die Zusagen (Verbrauch, offene Guthaben, künftige Wochenbeträge, Schultopf) übersteigen den Ansatz. Einzelheiten unter „Wächter“.",
        });
    }
    if (p.summe?.hoechstfall_ueber_ansatz) {
        aus.push({
            art: "info",
            text: `Im Höchstfall reicht der Ansatz nicht: Wer den Vorsprung von ${sicht.vorsprung_wochen} Wochen stehen lässt und am Ende verbraucht, braucht mehr als die Zusage. Ob die Schule das einplant, entscheidet sie.`,
        });
    }
    return aus;
}

/** Satz zu den Annahmen der Rechnung (E33). */
export function grundlagenText(sicht) {
    if (!sicht) return "";
    const teile = [];
    if (sicht.wochen_gesamt) {
        teile.push(`${sicht.wochen_vergangen} von ${sicht.wochen_gesamt} Unterrichtswochen vergangen`);
        if (sicht.wochen_geschaetzt) {
            teile.push(`${sicht.wochen_geschaetzt} davon nach dem Kalender des laufenden Schuljahres geschätzt`);
        }
    } else {
        teile.push("Unterrichtswochen nicht ermittelbar (Schuljahre auf der Ferienseite prüfen)");
    }
    teile.push(
        `Zusage mit ${sicht.schueler_konten} Schüler:innen- und ${sicht.lehrkraefte_konten} Lehrkräfte-Konten (angemeldet)`,
    );
    return teile.join("; ") + ".";
}

/**
 * Eine Zeile zur Haushaltsbremse eines Topfs, z. B.
 * „Schüler:innen: Nachschläge möglich — Spielraum 240,00 €“.
 */
export function bremsText(b, fmt) {
    const name = POSTEN_NAME[b.topf];
    if (!b.eingetragen) return `${name}: keine Bremse ohne Haushaltsansatz`;
    if (b.gebremst) return `${name}: Nachschläge pausiert — es fehlen ${fmt(-b.spielraum_eur)}`;
    return `${name}: Nachschläge möglich — Spielraum ${fmt(b.spielraum_eur)}`;
}

/** „Montagslauf vom 07.12.2026: Zusagen innerhalb des Ansatzes.“ — oder `null` ohne Prüfung. */
export function waechterText(w) {
    if (!w) return null;
    const am = new Date(w.geprueft_am).toLocaleDateString("de-DE");
    if (!w.eingetragen) return `Montagslauf vom ${am}: nicht geprüft — kein Ansatz eingetragen.`;
    const satz = w.verletzt
        ? "Zusagen übersteigen den Ansatz."
        : "Zusagen innerhalb des Ansatzes.";
    const rest = w.unvollstaendig ? ` (${w.unvollstaendig} Fehler im Lauf — Guthaben können fehlen)` : "";
    return `Montagslauf vom ${am}: ${satz}${rest}`;
}

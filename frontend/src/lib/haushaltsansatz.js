/**
 * Haushaltsansatz auf `/budget` (seit 0.86, Päckchen AI Teil B).
 *
 * Drei Posten je Haushaltsjahr in Euro (Schüler:innen, Lehrkräfte, System). Das Haushaltsjahr
 * 2027 zählt den Verbrauch von Dezember 2026 bis November 2027. Den Vorschlag rechnet die Seite
 * hier: Wochenbetrag × Personen × Unterrichtswochen; der Systemposten ist ein Anteil des
 * Schüleransatzes (Vorgabe 15 %). Die Personenzahl lässt sich überschreiben — angemeldet haben
 * sich meist noch nicht alle.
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

/** Systemposten zum Schüleransatz (E22). */
export function systemVorschlag(schuelerEur, anteil) {
    return schuelerEur == null ? null : cent(schuelerEur * anteil);
}

/**
 * Vorschlag für alle drei Posten. `null`, wenn die Unterrichtswochen fehlen
 * (`school_year.yaml` unlesbar) oder eine Personenzahl unbrauchbar ist.
 */
export function vorschlag(grundlage, personenSchueler, personenLehrkraefte) {
    const wochen = grundlage?.unterrichtswochen;
    if (!wochen) return null;
    const leer = (x) => x === null || x === undefined || String(x).trim() === "";
    if (leer(personenSchueler) || leer(personenLehrkraefte)) return null;
    const s = Number(personenSchueler);
    const l = Number(personenLehrkraefte);
    if (!Number.isInteger(s) || !Number.isInteger(l) || s < 0 || l < 0) return null;
    const schueler = cent(grundlage.schueler_wochenbetrag_eur * s * wochen);
    return {
        schueler_eur: schueler,
        lehrkraefte_eur: cent(grundlage.lehrkraefte_wochenbetrag_eur * l * wochen),
        system_eur: systemVorschlag(schueler, grundlage.system_anteil),
    };
}

/** Summe der drei Eingaben oder null, solange eine fehlt oder negativ ist. */
export function summe(schueler, lehrkraefte, system) {
    const werte = [schueler, lehrkraefte, system].map(zahl);
    if (werte.some((w) => w === null || w < 0)) return null;
    return cent(werte[0] + werte[1] + werte[2]);
}

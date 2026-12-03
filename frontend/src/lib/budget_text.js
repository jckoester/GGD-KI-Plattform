import { ausEuro, ausUsd, text as einheitenText } from "./einheiten.js";

// Wie das Budget Nutzer:innen erklärt wird.
//
// Seit dem Wochenmodell wird nichts zurückgesetzt: Das Guthaben **wächst** jede
// Unterrichtswoche. Die Oberfläche muss das sagen, sonst wirkt ein aufgebrauchtes Budget
// endgültig — und die Schülerin hört auf, das Werkzeug zu nutzen, obwohl am Montag wieder
// etwas da ist.
//
// Ferienwochen bekommen keine Zuteilung. Das ist kein Fehler, es muss nur dastehen.

/** Datum als „Mo, 15.09." — kurz genug für die Seitenleiste. */
function wochentag(iso) {
    const d = new Date(`${iso}T00:00:00`);
    if (Number.isNaN(d.getTime())) return null;
    return d.toLocaleDateString("de-DE", {
        weekday: "short",
        day: "2-digit",
        month: "2-digit",
    });
}

/** Ein in Euro konfigurierter Betrag als Einheiten-Text — `null`, wenn er fehlt. */
function einheiten(eur, faktor) {
    if (typeof eur !== "number") return null;
    return einheitenText(ausEuro(eur, faktor ?? undefined));
}

/**
 * Die Regel für den Infokasten über dem Balken — gilt für alle, deshalb ohne Betrag.
 *
 * @param {{ wochenbetrag_eur?: number|null }} b
 * @returns {string|null}
 */
export function zuwachsRegel(b) {
    return b?.wochenbetrag_eur > 0 ? "Jede Unterrichtswoche kommt ein Wochenbetrag dazu." : null;
}

/**
 * Wann und wie viel als Nächstes dazukommt — unter dem Balken, beim eigenen Budget.
 *
 * Gibt `null` zurück, wenn die Angaben fehlen — dann lässt die Oberfläche den Hinweis
 * weg, statt etwas Halbes zu behaupten. Der verbleibende Betrag steht ohnehin daneben.
 *
 * @param {{ wochenbetrag_eur?: number|null, naechste_aufstockung?: string|null }} b
 * @returns {string|null}
 */
export function naechsteAufbuchung(b) {
    const wochenbetrag = einheiten(b?.wochenbetrag_eur, b?.einheiten_je_euro);
    if (!wochenbetrag || b?.wochenbetrag_eur <= 0) return null;

    const tag = b?.naechste_aufstockung ? wochentag(b.naechste_aufstockung) : null;
    if (!tag) {
        // Kein Folgetermin: letzte Ferien des Schuljahres. Das offen zu sagen ist
        // ehrlicher als „wächst jede Woche" — diesmal eben nicht mehr.
        return "Bis zum Schuljahresende kommt kein Guthaben mehr dazu.";
    }
    return `Nächste Aufbuchung: ${tag} (+${wochenbetrag})`;
}

/**
 * Ein Satz, der sagt, wann und wie viel dazukommt — für Fließtext (Einrichtung).
 *
 * @param {{ wochenbetrag_eur?: number|null, naechste_aufstockung?: string|null }} b
 * @returns {string|null}
 */
export function zuwachsText(b) {
    const wochenbetrag = einheiten(b?.wochenbetrag_eur, b?.einheiten_je_euro);
    if (!wochenbetrag || b?.wochenbetrag_eur <= 0) return null;

    const tag = b?.naechste_aufstockung ? wochentag(b.naechste_aufstockung) : null;
    if (!tag) return "Bis zum Schuljahresende kommt kein Guthaben mehr dazu.";
    // Ohne Schlusspunkt: Das Datum endet in de-DE bereits auf einen („Mo., 21.09."),
    // ein zweiter ergäbe „21.09...".
    return `Jede Unterrichtswoche kommen ${wochenbetrag} dazu — das nächste Mal am ${tag}`;
}


/**
 * Wie viel sich höchstens ansammelt.
 *
 * Die Zahl steht in `budget_tiers.yaml` (`vorsprung_wochen`) — „einige Wochen" zu schreiben
 * hieße, eine konfigurierte Größe zu verschweigen. Mit dem Wochenbetrag daneben lässt sich
 * sogar der Euro-Betrag nennen, und das ist die Zahl, die man im Kopf behält.
 *
 * @param {{ wochenbetrag_eur?: number|null, vorsprung_wochen?: number|null }} b
 * @returns {string|null}
 */
export function uebertragText(b) {
    const wochen = b?.vorsprung_wochen;
    if (!Number.isFinite(wochen) || wochen < 1) return null;

    const wocheWort = wochen === 1 ? "einer Woche" : `${wochen} Wochen`;
    const grenze = einheiten(b?.wochenbetrag_eur * wochen, b?.einheiten_je_euro);

    // Ohne Wochenbetrag nur die Wochen nennen — halb ist besser als falsch.
    if (!grenze || !(b?.wochenbetrag_eur > 0)) {
        return `Ungenutztes bleibt dir erhalten, höchstens aber der Betrag von ${wocheWort}.`;
    }
    return `Ungenutztes bleibt dir erhalten — bis zu ${grenze}, dem Betrag von ${wocheWort}. Mehr sammelt sich nicht an.`;
}

/**
 * Kurzform für die Seitenleiste, wo kein ganzer Satz hinpasst.
 * @returns {string|null}
 */
export function zuwachsKurz(b) {
    const wochenbetrag = einheiten(b?.wochenbetrag_eur, b?.einheiten_je_euro);
    if (!wochenbetrag || b?.wochenbetrag_eur <= 0) return null;
    const tag = b?.naechste_aufstockung ? wochentag(b.naechste_aufstockung) : null;
    return tag ? `+${wochenbetrag} am ${tag}` : null;
}

/**
 * Ein von Hand aufgebuchter Zuschlag (0.12) — oder `null`, wenn es keinen gibt.
 *
 * Eine Grenze, die ohne Erklärung höher liegt als die der anderen, ist keine Auskunft;
 * wer sie sieht, soll wissen, woher sie kommt — und dass sie mit dem Schuljahr endet.
 *
 * @param {{ zuschlag_usd?: number|null, eur_usd_rate?: number, einheiten_je_euro?: number }} b
 * @returns {string|null}
 */
export function zuschlagText(b) {
    if (!(b?.zuschlag_usd > 0)) return null;
    const betrag = einheitenText(ausUsd(b.zuschlag_usd, b.eur_usd_rate, b?.einheiten_je_euro));
    if (!betrag) return null;
    return `Darin enthalten: ${betrag} als Zuschlag in diesem Schuljahr.`;
}

// ── Kostenangabe an einer Chat-Antwort ──────────────────────────────────────
//
// Der Betrag steht beim Ende des Streams **nicht** fest: LiteLLM schreibt seine
// SpendLogs verzögert, und der Chat wartet darauf seit 09/2026 nicht mehr (er hing
// dafür bis zu 15 s). Nachgetragen wird im Hintergrund — und solange das läuft,
// muss die Anzeige sagen, dass sie noch nichts weiß.
//
// ⚠️ Der Fehler, den das vermeidet: Ein noch nicht ermittelter Betrag als „—" oder
// als nichts zu zeigen, ist von „hat nichts gekostet" nicht zu unterscheiden.

/**
 * Was unter der Antwortblase steht.
 *
 * @param {string|null} betrag  fertiger Betragstext („8 Einheiten") oder `null`
 * @param {string|null} status  `ausstehend` | `vollstaendig` | `unvollstaendig` | `null`
 * @returns {{text: string, unsicher: boolean}|null} `null` = gar nichts anzeigen
 */
export function kostenAnzeige(betrag, status = null) {
    if (status === "ausstehend") {
        return { text: "Kosten werden ermittelt …", unsicher: true };
    }
    if (betrag === null || betrag === undefined) return null;
    if (status === "unvollstaendig") {
        // „mindestens", weil mindestens ein SpendLog fehlt: Der echte Betrag ist
        // höher, nie niedriger.
        return { text: `mindestens ${betrag}`, unsicher: true };
    }
    return { text: `${betrag}`, unsicher: false };
}

/** Erklärung zum unsicheren Zustand — als Titel-Attribut, nicht als Dauertext. */
export function kostenErklaerung(status) {
    if (status === "ausstehend") {
        return "Der Abrechnungsdienst meldet den Betrag mit kurzer Verzögerung.";
    }
    if (status === "unvollstaendig") {
        return (
            "Für mindestens eine Teilanfrage dieser Antwort liegt keine Abrechnung " +
            "vor. Der tatsächliche Betrag ist höher."
        );
    }
    return null;
}

/**
 * Der Budgetbalken in **Wochen-Segmenten** (Päckchen AI, E29).
 *
 * Ein Segment ist ein Wochenbetrag. **Gezeigt werden nur Segmente mit Guthaben**, gestreckt
 * auf die ganze Breite: Ein volles Wochenguthaben füllt den Balken — so startet jedes Schuljahr,
 * und das ist „voll“. Angespartes zeigt sich als Lücken (zwei, drei … Segmente), höchstens
 * `vorsprung_wochen`; das letzte ist anteilig gefüllt. Mehr als alle (Zuschlag, Nachschlag)
 * zeigt `ueber`. Ohne Guthaben bleibt ein leeres Segment stehen, damit der Balken nicht verschwindet.
 *
 * **Rot erst unter der Nachschlag-Schwelle** (E28) — genau dann, wenn der Knopf erscheint.
 * Rot heißt damit immer: Du kannst etwas tun. Fehlt die Angabe, gilt 15 % eines Wochenbetrags.
 *
 * @returns {{ segmente: number[], knapp: boolean, ueber: boolean } | null}
 *   `segmente`: Füllstand je Segment, 0–1.
 */
export function budgetSegmente(b) {
    const rest = b?.remaining_usd;
    if (typeof rest !== "number") return null;
    if (!(b?.wochenbetrag_eur > 0) || !(b?.eur_usd_rate > 0)) return null;
    const anzahl = Number.isFinite(b?.vorsprung_wochen) && b.vorsprung_wochen >= 1
        ? Math.round(b.vorsprung_wochen) : 1;

    const woche = b.wochenbetrag_eur * b.eur_usd_rate;
    const wochen = Math.max(0, rest) / woche;
    // Nur angebrochene Segmente; Rundungsreste (1,004 Wochen) machen kein zweites auf.
    const sichtbar = Math.max(1, Math.min(anzahl, Math.ceil(wochen - 0.005)));
    const segmente = Array.from({ length: sichtbar }, (_, i) =>
        Math.round(Math.max(0, Math.min(1, wochen - i)) * 100) / 100,
    );
    const schwelle = b?.nachschlag?.schwelle_usd ?? woche * 0.15;
    return { segmente, knapp: rest < schwelle, ueber: wochen > anzahl + 0.005 };
}

/** Schultopf in Worten (E17, E30). */
const TOPF = { gut: "gut gefüllt", knapp: "knapp", leer: "leer" };

/**
 * Die Zeilen zum Nachschlag im Profil — oder `null`, wenn es keine Angaben gibt.
 *
 * `regel` und `topf` sind allgemein (Infokasten über dem Balken), `genutzt`, `knopf` und
 * `hinweis` betreffen das eigene Budget (unter dem Balken).
 *
 * @returns {{ regel: string, genutzt: string, topf: string|null, knopf: string|null, hinweis: string|null } | null}
 *   `knopf`: Beschriftung, wenn ein Nachschlag jetzt möglich ist. `hinweis`: warum nicht —
 *   nur, wenn das Guthaben knapp ist; „du hast noch genug“ muss niemand lesen.
 */
export function nachschlagAngaben(b) {
    const n = b?.nachschlag;
    if (!n || !Number.isFinite(n.kontingent)) return null;
    const regel = "Ist dein Guthaben fast aufgebraucht, kannst du dir aus dem Schultopf einen " +
        `Wochenbetrag nachholen — höchstens einmal je Woche und ${n.kontingent}-mal je Halbjahr.`;
    const genutzt = `Du hast ${n.genutzt} von ${n.kontingent} Nachschlägen in diesem Halbjahr genutzt.`;
    const topf = TOPF[n.topf] ? `Der Schultopf ist gerade ${TOPF[n.topf]}.` : null;
    const betrag = typeof n.betrag_usd === "number"
        ? einheitenText(ausUsd(n.betrag_usd, b?.eur_usd_rate, b?.einheiten_je_euro))
        : null;
    const knopf = n.moeglich ? `Nachschlag holen${betrag ? ` (+${betrag})` : ""}` : null;
    const hinweis = !n.moeglich && n.grund && n.grund !== "genug" ? n.grund_text : null;
    return { regel, genutzt, topf, knopf, hinweis };
}

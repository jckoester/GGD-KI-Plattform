/**
 * Zustimmungsseite für KI-Programme (0.55, Päckchen AX Schritt 4) — die Logik ohne Oberfläche.
 *
 * Ohne Sitzung führt die Seite zur Anmeldung und kommt danach mit derselben Anfrage zurück
 * (`/?return_to=…`, nur lokale Pfade — dieselbe Regel wie beim „Kurz neu anmelden“).
 */

/** Die Anfrage aus der Adresse, oder null. */
export function anfrageAusUrl(search) {
  const anfrage = new URLSearchParams(search).get("anfrage");
  return anfrage && anfrage.trim() ? anfrage.trim() : null;
}

/** Wohin ohne Anmeldung: zur Anmeldeseite, mit Rücksprung auf genau diese Zustimmung. */
export function anmeldeZiel(anfrage) {
  const zurueck = `/oauth/consent?anfrage=${encodeURIComponent(anfrage)}`;
  return `/?return_to=${encodeURIComponent(zurueck)}`;
}

/** Meldung für einen Fehler beim Laden — je nach Status. */
export function fehlerText(status, detail) {
  if (status === 403) return "KI-Programme verbinden können nur Lehrkräfte und Admins.";
  if (status === 404) return "Die Schnittstelle für KI-Programme ist an dieser Schule nicht eingeschaltet.";
  return detail || "Die Anfrage ließ sich nicht laden. Bitte im Programm neu verbinden.";
}

// ── Kästchen je Berechtigung (0.75, Päckchen BC, F4 a) ──────────────────────────────
// `curriculum:read` ist Pflicht; die Planung nur mit Nutzungsvereinbarung. Ändern schließt Lesen
// ein: Wer „ändern“ ankreuzt, liest mit; wer „lesen“ abwählt, verliert „ändern“.
export const PLANUNG_LESEN = "planning:read";
export const PLANUNG_AENDERN = "planning:write";

/** Vorauswahl: Pflicht und, was das Programm angefragt hat und verfügbar ist. */
export function startWahl(berechtigungen) {
  return new Set((berechtigungen || []).filter((b) => b.pflicht || (b.angefragt && b.verfuegbar)).map((b) => b.scope));
}

/** Neue Wahl nach einem Klick auf `scope` (Pflicht bleibt). */
export function umschalten(wahl, scope, berechtigungen) {
  const b = (berechtigungen || []).find((x) => x.scope === scope);
  if (!b || b.pflicht || !b.verfuegbar) return new Set(wahl);
  const neu = new Set(wahl);
  if (neu.has(scope)) {
    neu.delete(scope);
    if (scope === PLANUNG_LESEN) neu.delete(PLANUNG_AENDERN);
  } else {
    neu.add(scope);
    if (scope === PLANUNG_AENDERN) neu.add(PLANUNG_LESEN);
  }
  return neu;
}

/** Ob die Wahl die Planung freigibt — dann braucht es die bestätigte Vereinbarung. */
export function brauchtVereinbarung(wahl) {
  return wahl.has(PLANUNG_LESEN) || wahl.has(PLANUNG_AENDERN);
}

/** Ob „Zulassen“ geht. */
export function zulassenMoeglich(wahl, bestaetigt) {
  return !brauchtVereinbarung(wahl) || bestaetigt;
}

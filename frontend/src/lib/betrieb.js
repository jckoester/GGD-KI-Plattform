/**
 * Anzeige der Seite „Betrieb“ (0.76, `/settings/operations`): Zustände, Takte, Größen.
 * Die Bewertung selbst macht das Backend (`app/betrieb/zustand.py`).
 */

/** Zustand → Marke. Status immer mit Wort, nie nur Farbe. */
export const ZUSTAND = {
  ok: { label: "ok", klasse: "bg-light-gr-bg dark:bg-dark-gr-bg text-light-tx dark:text-dark-tx border-light-gr dark:border-dark-gr" },
  fehler: { label: "Fehler", klasse: "bg-light-re-bg dark:bg-dark-re-bg text-light-tx dark:text-dark-tx border-light-re dark:border-dark-re" },
  ueberfaellig: { label: "überfällig", klasse: "bg-light-or-bg dark:bg-dark-or-bg text-light-tx dark:text-dark-tx border-light-or dark:border-dark-or" },
  nie: { label: "noch nie gelaufen", klasse: "bg-light-ui-2 dark:bg-dark-ui-2 text-light-tx-2 dark:text-dark-tx-2 border-light-ui-3 dark:border-dark-ui-3" },
};

/** Zustand des Jugendschutz-Filters (`app/betrieb/guardrail.py`) → Marke. */
export const GUARDRAIL = {
  ok: { label: "ok", klasse: ZUSTAND.ok.klasse },
  gestoert: { label: "gestört", klasse: ZUSTAND.fehler.klasse },
  veraltet: { label: "kein aktueller Bericht", klasse: ZUSTAND.ueberfaellig.klasse },
  kein_bericht: { label: "kein Bericht", klasse: ZUSTAND.nie.klasse },
};

/** Zeile der Checkliste zum Schuljahreswechsel (Q, `app/betrieb/schuljahreswechsel.py`) → Marke. */
export const WECHSEL = {
  ok: { label: "erledigt", klasse: ZUSTAND.ok.klasse },
  offen: { label: "offen", klasse: ZUSTAND.fehler.klasse },
  pruefen: { label: "prüfen", klasse: ZUSTAND.ueberfaellig.klasse },
  wartet: { label: "steht an", klasse: ZUSTAND.nie.klasse },
};

export const TAKT = {
  taeglich: "täglich",
  werktags: "werktags",
  woechentlich: "wöchentlich",
  monatlich: "monatlich",
};

/** Bytes → „123 GB“ (10^9, wie DISK_WARN_GB). */
export function groesse(bytes) {
  if (bytes == null) return "–";
  const gb = bytes / 1e9;
  if (gb >= 10) return `${Math.round(gb)} GB`;
  if (gb >= 1) return `${gb.toFixed(1).replace(".", ",")} GB`;
  return `${Math.round(bytes / 1e6)} MB`;
}

/** ISO-Zeitpunkt → „30.11.2026, 02:00“ in der Zeitzone des Browsers. */
export function zeitpunkt(iso) {
  if (!iso) return "–";
  return new Date(iso).toLocaleString("de-DE", {
    day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit",
  });
}

/** Verlorene Buchungen der Systemkosten (seit 10.12.2026): „3 Buchungen von Systemkosten gingen verloren“. */
export function buchungenText(b) {
  return b.anzahl === 1
    ? "eine Buchung von Systemkosten ging verloren"
    : `${b.anzahl} Buchungen von Systemkosten gingen verloren`;
}

/** Dauer zwischen zwei ISO-Zeitpunkten → „3 s“, „4 min“, „1 h 5 min“. */
export function dauer(beginn, ende) {
  if (!beginn || !ende) return "–";
  const s = Math.max(0, Math.round((new Date(ende) - new Date(beginn)) / 1000));
  if (s < 60) return `${s} s`;
  const min = Math.round(s / 60);
  if (min < 60) return `${min} min`;
  return `${Math.floor(min / 60)} h ${min % 60} min`;
}

/**
 * Der eine Gesamtstatus oben auf dem System-Status (0.76): gelb mit den Problemen oder grün.
 * Die Abschnitte darunter tragen nur Marken, keine eigenen Banner.
 */
export function gesamtstatus(betrieb) {
  const warnung = hinweis(betrieb);
  if (warnung) return { art: "warnung", text: warnung };
  const ohne = [];
  if (betrieb?.guardrail?.zustand === "kein_bericht") ohne.push("vom Jugendschutz-Filter liegt kein Bericht vor");
  if (betrieb?.verzeichnis_fehlt) ohne.push("noch kein automatischer Lauf hat eine Statusdatei geschrieben");
  if (ohne.length) return { art: "ok", text: `Kein Problem gefunden — aber ${ohne.join(", und ")}.` };
  return { art: "ok", text: "Alles in Ordnung: Speicherplatz, Jugendschutz-Filter und automatische Läufe." };
}

/** Ein Satz für den Hinweis auf `/operations`; `null`, wenn alles in Ordnung ist. */
export function hinweis(betrieb) {
  if (!betrieb || betrieb.in_ordnung) return null;
  const teile = [];
  const laeufe = betrieb.laeufe.filter((l) => l.zustand === "fehler" || l.zustand === "ueberfaellig");
  if (laeufe.length === 1) teile.push("ein automatischer Lauf ist gescheitert oder überfällig");
  else if (laeufe.length > 1) teile.push(`${laeufe.length} automatische Läufe sind gescheitert oder überfällig`);
  if (betrieb.speicher?.knapp) teile.push("der Speicherplatz auf dem Server wird knapp");
  const g = betrieb.guardrail?.zustand;
  if (g === "gestoert") teile.push("der Jugendschutz-Filter ist gestört");
  if (g === "veraltet") teile.push("der Jugendschutz-Filter meldet sich nicht mehr");
  if (betrieb.budget?.eingetragen && betrieb.budget?.verletzt)
    teile.push("die Budget-Zusagen übersteigen den Haushaltsansatz");
  if (betrieb.buchungen) teile.push(buchungenText(betrieb.buchungen));
  const sicherheit = (betrieb.konfiguration ?? []).filter((b) => b.zaehlt).length;
  if (sicherheit === 1) teile.push("in der Konfiguration fehlt ein Sicherheitsauslöser oder ist nicht prüfbar");
  else if (sicherheit > 1) teile.push(`in der Konfiguration fehlen ${sicherheit} Sicherheitsauslöser oder sind nicht prüfbar`);
  const jahr = (betrieb.schuljahr ?? []).filter((b) => b.zaehlt).length;
  if (jahr === 1) teile.push("zum Schuljahr ist ein Punkt offen");
  else if (jahr > 1) teile.push(`zum Schuljahr sind ${jahr} Punkte offen`);
  if (!teile.length) return null;
  const satz = teile.join(", und ");
  return `Betrieb: ${satz.charAt(0).toUpperCase()}${satz.slice(1)}.`;
}

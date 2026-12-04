/**
 * Neue Version der Oberfläche (Päckchen BU, Schritt 3, F3).
 *
 * SvelteKit fragt alle fünf Minuten `/_app/version.json` ab (`kit.version.pollInterval` in
 * `svelte.config.js`); gibt es eine neue Fassung, wird `updated.current` wahr. Dann lädt der
 * **nächste Seitenwechsel** die Seite ganz neu — still, ohne Rückfrage. Bis dahin zeigt
 * `NeueVersionHinweis.svelte` einen Hinweis mit Knopf „Neu laden“. Erzwungen wird nie etwas.
 */

/** Alle fünf Minuten nachsehen (F3). */
export const PRUEF_ABSTAND_MS = 5 * 60 * 1000;

/**
 * Soll dieser Seitenwechsel die Seite ganz neu laden?
 *
 * Nur bei einem Wechsel auf einen **anderen Pfad**: Ein `goto` mit neuen Suchparametern
 * (Filter, `?id=` nach der ersten Chat-Nachricht, Ansicht im Planer) bleibt auf der Seite —
 * ein Neuladen risse dort eine laufende Antwort oder ein Eingabefeld ab. Seitenwechsel, die
 * ohnehin die Seite verlassen (`willUnload`, etwa fremde Adressen), brauchen nichts.
 *
 * @param {{ willUnload?: boolean, from?: { url: URL } | null, to?: { url: URL } | null }} nav
 * @param {boolean} neueVersion
 */
export function sollNeuLaden(nav, neueVersion) {
    if (!neueVersion || nav.willUnload || !nav.to?.url) return false;
    return nav.from?.url?.pathname !== nav.to.url.pathname;
}

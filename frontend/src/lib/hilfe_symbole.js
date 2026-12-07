/**
 * Symbole der Oberfläche in der Hilfe (Hilfe-Durchsicht Teil D, Schritt 7; Jan 07.12.2026).
 *
 * In `docs/user` steht `{{symbol:voll}}` statt einer Beschreibung wie „✓ im Kreis“. Die
 * Hilfeseite zeichnet daraus dasselbe Lucide-Symbol in derselben Farbe wie die Oberfläche
 * (`AbdeckungSymbol.svelte`); wer vorliest, hört das Wort. Überall sonst — Chat, Bausteine,
 * Suchtreffer, der Hilfe-Kontext für das Modell — steht statt des Symbols nur sein Wort.
 *
 * Neue Symbole: hier eintragen (Name, Wort, Farbe, Pfade aus `@lucide/svelte/dist/icons/…`).
 * Der Wächter `hilfe_symbole.test.js` meldet unbekannte Namen in `docs/user`.
 */

const _svg = (inhalt) =>
    `<svg xmlns="http://www.w3.org/2000/svg" width="14" height="14" viewBox="0 0 24 24" fill="none" ` +
    `stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${inhalt}</svg>`

/** Name → Wort (Bildschirmleser, Textfassung), Farbe wie `AbdeckungSymbol`, Lucide-Pfade. */
export const SYMBOLE = {
    voll: {
        wort: 'eingetragen',
        farbe: 'text-light-gr dark:text-dark-gr',
        svg: _svg('<circle cx="12" cy="12" r="10"/><path d="m16 9-5.5 5.5L8 12"/>'), // circle-check
    },
    teil: {
        wort: 'teilweise',
        farbe: 'text-light-or-2 dark:text-dark-or',
        svg: _svg('<path d="M12 2a10 10 0 017.38 16.75"/><path d="m16 9-5.5 5.5L8 12"/><path d="M2.5 8.875a10 10 0 00-.5 3"/><path d="M2.83 16a10 10 0 002.43 3.4"/><path d="M4.636 5.235a10 10 0 01.891-.857"/><path d="M8.644 21.42a10 10 0 007.631-.38"/>'), // circle-fading-check
    },
    bereich: {
        wort: 'über den Bereich',
        farbe: 'text-light-bl dark:text-dark-bl',
        svg: _svg('<circle cx="12" cy="12" r="1"/><circle cx="12" cy="12" r="10"/>'), // circle-dot
    },
    fehlt: {
        wort: 'fehlt',
        farbe: 'text-light-re dark:text-dark-re',
        svg: _svg('<path d="M10.1 2.182a10 10 0 013.8 0"/><path d="M13.9 21.818a10 10 0 01-3.8 0"/><path d="m16 9-5.5 5.5L8 12"/><path d="M17.609 3.721a10 10 0 012.69 2.7"/><path d="M2.182 13.9a10 10 0 010-3.8"/><path d="M20.279 17.609a10 10 0 01-2.7 2.69"/><path d="M21.818 10.1a10 10 0 010 3.8"/><path d="M3.721 6.391a10 10 0 012.7-2.69"/><path d="M6.391 20.279a10 10 0 01-2.69-2.7"/>'), // circle-dashed-check
    },
}

/** `{{symbol:name}}` — dieselbe Schreibweise wie `{{plattform}}` und `{{abbildung:…}}`. */
export const SYMBOL_MUSTER = /\{\{symbol:([a-z]+)\}\}/g

/** HTML für die Hilfeseite; unbekannter Name → `null` (dann bleibt der Text stehen). */
export function symbolHtml(name) {
    const s = SYMBOLE[name]
    if (!s) return null
    return `<span class="hilfe-symbol inline-flex align-middle ${s.farbe}" role="img" aria-label="${s.wort}" title="${s.wort}">${s.svg}</span>`
}

/** Text ohne Symbole: jedes `{{symbol:name}}` wird sein Wort (Suchtreffer u. Ä.). */
export function ohneSymbole(text) {
    return (text ?? '').replace(SYMBOL_MUSTER, (ganz, name) => SYMBOLE[name]?.wort ?? ganz)
}

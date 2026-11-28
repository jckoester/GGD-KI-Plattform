/**
 * Anzeige bis zum ersten Wort (Päckchen BG, Schritt 4; Plan `Denk-Animation-BG-Plan`).
 *
 * Rein, ohne Oberfläche und ohne eigene Uhr: Die Zeiten kommen als `jetzt` (ms) herein.
 *
 * - `beginnen(jetzt)` beim Absenden: bis der Strom beginnt, gilt „Antwort wird vorbereitet“
 *   (F1 a — vorher kann das Backend nichts melden).
 * - `weiter(z, ereignis, jetzt)` für jedes Stück aus `streamChat`: ein Ereignis `phase` setzt
 *   die Phase, ein Wort (String) beendet sie. Ein neuer Aufruf mitten in der Antwort beginnt
 *   eine neue.
 * - `anzeige(z, jetzt)`: was zu zeigen ist — erst nach `VERZOEGERUNG` ohne neues Wort, damit
 *   schnelle Antworten nicht flackern; nach `HINWEIS_NACH` (bei einem Bild
 *   `HINWEIS_NACH_BILD`) ohne neues Wort ein zweiter Satz.
 */

export const VERZOEGERUNG = 500
export const HINWEIS_NACH = 25_000   // Sichtprobe Jan 28.11.2026: 15 s kam zu früh
export const HINWEIS_NACH_BILD = 45_000
export const VORBEREITET_TEXT = 'Antwort wird vorbereitet'
export const HINWEIS_TEXT = 'Das dauert länger als sonst. Du kannst warten oder mit Stopp abbrechen.'
export const HINWEIS_BILD_TEXT = 'Bilder brauchen oft eine halbe Minute.'

const BILD = 'generate_image'

export function beginnen(jetzt) {
  return { phase: { art: 'vorbereitet', text: VORBEREITET_TEXT, werkzeug: null }, wartetSeit: jetzt, bild: false }
}

export function weiter(z, ereignis, jetzt) {
  if (!z) return z
  if (typeof ereignis === 'string') {
    if (!ereignis) return z
    // Das erste (neue) Wort: keine Phase mehr; die Wartezeit beginnt von vorn
    return { ...z, phase: null, wartetSeit: jetzt, bild: false }
  }
  if (ereignis?.type === 'phase' && ereignis.text) {
    const bild = z.bild || ereignis.werkzeug === BILD
    return { ...z, phase: { art: ereignis.phase, text: ereignis.text, werkzeug: ereignis.werkzeug ?? null }, bild }
  }
  return z
}

/** `null` (nichts zeigen) oder `{ art, text, hinweis }`. */
export function anzeige(z, jetzt) {
  if (!z?.phase) return null
  const gewartet = jetzt - z.wartetSeit
  if (gewartet < VERZOEGERUNG) return null
  const schwelle = z.bild ? HINWEIS_NACH_BILD : HINWEIS_NACH
  const hinweis = gewartet >= schwelle ? (z.bild ? `${HINWEIS_BILD_TEXT} ${HINWEIS_TEXT}` : HINWEIS_TEXT) : null
  return { art: z.phase.art, text: z.phase.text, hinweis }
}

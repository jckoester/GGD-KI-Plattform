/**
 * Der Satz der Überhang-Hinweisleiste im Planer (UP-6 Schritt 8, `ReflowAssistbar.svelte`).
 *
 * Das Datum endet auf einen Punkt („1.7.“) — dann kommt kein zweiter dazu. Bis 09.12.2026 stand
 * dort „… bis zur Klassenarbeit am 1.7..“ (Fund der Bildschirmfotos).
 */

/** „2027-07-01“ → „1.7.“ */
export function kurzdatum(iso) {
  if (!iso) return ''
  const [, m, d] = iso.split('-')
  return `${+d}.${+m}.`
}

/** `{titel, ueberhang, fixpunkt_datum}` → „UE „Mol“ hat 2 Stunden Überhang bis zur Klassenarbeit am 1.7.“ */
export function befundText(f) {
  const ka = f.fixpunkt_datum ? ` bis zur Klassenarbeit am ${kurzdatum(f.fixpunkt_datum)}` : ''
  const std = `${f.ueberhang} Stunde${f.ueberhang === 1 ? '' : 'n'} Überhang`
  const satz = `UE „${f.titel}“ hat ${std}${ka}`
  return satz.endsWith('.') ? satz : `${satz}.`
}

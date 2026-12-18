/**
 * Eingaben für eine Verlegung und eine zusätzliche Stunde (0.93.0).
 *
 * Hier steht nur die Prüfung der Form. Ob der Zieltermin frei ist, entscheidet der Server;
 * seine Meldung zeigt der Dialog.
 */

/** Fehlertext für eine unvollständige Eingabe, sonst `null`. */
export function zielEingabeFehler({ datum, stunde }) {
  if (!datum) return 'Bitte einen Termin wählen.'
  const n = Number(stunde)
  if (!Number.isInteger(n) || n < 1) return 'Bitte eine Stunde ab 1 angeben.'
  return null
}

/** „13.4.2027“ aus „2027-04-13“. */
export function datumKurz(iso) {
  const [j, m, t] = (iso || '').split('-')
  return t ? `${+t}.${+m}.${j}` : ''
}

/**
 * Hilfen für den Verlegungs-Hinweis (0.93.0).
 */

/** „13.4.2027“ aus „2027-04-13“. */
export function datumKurz(iso) {
  const [j, m, t] = (iso || '').split('-')
  return t ? `${+t}.${+m}.${j}` : ''
}

/**
 * Wie die Rollen in der Oberfläche heißen (Jan, 09.12.2026) — die Schlüssel bleiben die des
 * Backends (`VergebbareRolle`, `backend/app/auth/config.py`). Reihenfolge = Reihenfolge im Filter.
 */
export const ROLLEN = [
  ["student", "Schüler:in"],
  ["teacher", "Lehrkraft"],
  ["admin", "Administration"],
  ["review", "Krisenteam"],
  ["budget", "Budget"],
  ["statistics", "Statistik"],
  ["fachvorsitz", "Fachvorsitz"],
];

const NAMEN = Object.fromEntries(ROLLEN);

/** Beschriftung einer Rolle; eine unbekannte bleibt, wie sie ist, statt zu verschwinden. */
export function rolleText(rolle) {
  return NAMEN[rolle] ?? rolle ?? "";
}

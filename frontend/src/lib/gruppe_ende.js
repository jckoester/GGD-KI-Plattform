/**
 * Halbjahreswechsel (Päckchen BT): Gruppe zum Halbjahr beenden, Hinweise aus dem Abgleich.
 *
 * Rein, ohne Oberfläche — Daten kommen herein: das Schuljahr (`GET /calendar/school-year`),
 * der Status des Abgleichs (`GET /calendar/sync/status` → `letzter_lauf`), die Termine des
 * Planers. Zeiten als ISO-Datum (`2027-01-31`); verglichen wird als Zeichenkette.
 */
import { datumKurz } from '$lib/planung_archiv.js'

/** Der letzte Tag des 1. Halbjahres — das Ende „zum Halbjahr“. */
export function endeZumHalbjahr(halbjahreswechsel) {
  if (!halbjahreswechsel) return null
  const d = new Date(`${halbjahreswechsel}T12:00:00Z`)
  d.setUTCDate(d.getUTCDate() - 1)
  return d.toISOString().slice(0, 10)
}

/** Heute als ISO-Datum in der Zeitzone des Browsers. */
export function heuteIso(jetzt = new Date()) {
  const j = jetzt.getFullYear()
  const m = String(jetzt.getMonth() + 1).padStart(2, '0')
  const t = String(jetzt.getDate()).padStart(2, '0')
  return `${j}-${m}-${t}`
}

/**
 * Was zur Gruppe über ihr Ende zu sagen ist — `null`, wenn sie läuft.
 * Am Tag selbst läuft sie noch (wie `beendet()` im Backend).
 */
export function endeText(endetAm, heute) {
  if (!endetAm) return null
  return heute > endetAm ? `Beendet am ${datumKurz(endetAm)}` : `Endet am ${datumKurz(endetAm)}`
}

/** Ob „Zum Halbjahr beenden“ angeboten wird: Unterrichtsgruppe, noch ohne Ende, Schuljahr bekannt. */
export function beendenMoeglich(gruppe, schuljahr) {
  if (!gruppe || gruppe.endet_am || !schuljahr?.halbjahreswechsel) return false
  return (gruppe.type ?? 'teaching_group') === 'teaching_group'
}

/**
 * Die Hinweise des Abgleichs für **eine** Gruppe im Planer.
 *
 * - `neuErzeugen`: der Eintrag aus `neu_erzeugen` — nur, solange die Gruppe in diesem Halbjahr
 *   noch vorläufige Termine hat (sonst ist er durch Neuerzeugen erledigt, auch wenn der Status
 *   das noch nicht weiß).
 * - `beenden`: der Stundenplan nennt die Gruppe nicht mehr, und sie hat noch kein Ende.
 */
export function planerHinweise({ status, groupId, slots, endetAm }) {
  const eintrag = (status?.neu_erzeugen ?? []).find((e) => e.group_id === groupId) ?? null
  const nochVorlaeufig = eintrag
    && (slots ?? []).some((s) => s.vorlaeufig && (eintrag.halbjahr == null || s.halbjahr === eintrag.halbjahr))
  return {
    neuErzeugen: nochVorlaeufig ? eintrag : null,
    beenden: !endetAm && (status?.beenden_vorschlag ?? []).includes(groupId),
  }
}

/**
 * Die Hinweise für die Startseite (F2: Lehrkräfte ab Stufe 3) — je Gruppe ein Eintrag.
 * Nur aktuelle Gruppen; beendete fallen beim Vorschlag heraus. `stufe === null` heißt „kein
 * Zuschnitt“ (`wirksameStufe`) — dann wie überall: alles zeigen.
 */
export function startseitenHinweise({ status, gruppen, stufe }) {
  if (!status || (stufe != null && stufe < 3)) return []
  const aktuell = new Map((gruppen ?? []).filter((g) => g.aktuell !== false).map((g) => [g.id, g]))
  const hinweise = []
  for (const e of status.neu_erzeugen ?? []) {
    const g = aktuell.get(e.group_id)
    if (g) hinweise.push({ art: 'neu_erzeugen', gruppe: g, ab: e.ab, stunden: e.stunden })
  }
  for (const id of status.beenden_vorschlag ?? []) {
    const g = aktuell.get(id)
    if (g && !g.endet_am) hinweise.push({ art: 'beenden', gruppe: g })
  }
  return hinweise
}

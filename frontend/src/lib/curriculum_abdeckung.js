/**
 * Abdeckung eines Curriculums (0.45, Päckchen AP Teil A) — Texte und Filter für
 * `CurriculumAbdeckung.svelte`. Die Zahlen rechnet das Backend (`/coverage`).
 */

/** Kopfzeile der aufklappbaren Übersicht. */
export function abdeckungUeberschrift(a) {
  if (!a) return 'Abdeckung'
  const ik = a.ik
  if (!ik.gesamt) return 'Abdeckung: keine Kompetenzen des Bands gefunden'
  const teile = [`Abdeckung: ${ik.verknuepft} von ${ik.gesamt} IK verknüpft`]
  if (ik.partiell) teile.push(`${ik.partiell} partiell`)
  if (ik.ueber_bereich) teile.push(`${ik.ueber_bereich} über den Bereich`)
  if (ik.fehlt) {
    teile.push(
      ik.fehlt_anderswo
        ? `${ik.fehlt} fehlen (${ik.fehlt_anderswo} davon in anderen Curricula des Bands)`
        : `${ik.fehlt} fehlen`,
    )
  }
  teile.push(`PK ${a.pk.genutzt} von ${a.pk.gesamt} gefördert`
    + (a.pk.ueber_bereich ? ` (${a.pk.ueber_bereich} weitere über den Bereich)` : ''))
  if (a.fremdes_fach?.length) teile.push(`⚠ ${a.fremdes_fach.length} aus einem anderen Fach`)
  return teile.join(' · ')
}

/** Gruppen mit den Kompetenzen, die der Filter zeigt; leere Gruppen fallen weg. */
/** „IK“, „PK“ oder „Bereich“ für die Zeilen unter „außerhalb“ und „fremdes Fach“. */
export function typText(typ) {
  return typ === 'bereich' ? 'Bereich' : String(typ ?? '').toUpperCase()
}

/** Wie oft eine PK gefördert wird, mit den Lernsequenzen über ihre Gruppe (0.74, BR). */
export function pkAnzahlText(k) {
  return `${k.anzahl}×` + (k.ueber_bereich ? ` (+ ${k.ueber_bereich}× über den Bereich)` : '')
}

export function gefilterteGruppen(gruppen, nurLuecken, gut = 'verknuepft') {
  return (gruppen || [])
    .map((g) => ({
      ...g,
      kompetenzen: nurLuecken ? g.kompetenzen.filter((k) => k.zustand !== gut) : g.kompetenzen,
    }))
    .filter((g) => g.kompetenzen.length)
}

/**
 * Zustände einer Kompetenz in der Abdeckung: Text (Tooltip, Bildschirmleser, Legende) und
 * Symbol für `AbdeckungSymbol.svelte` (seit 0.84, Päckchen BU: Symbole wie im Verlaufsplan;
 * partiell Orange, „über den Bereich“ `circle-dot` Blau).
 */
export const ZUSTAND = {
  verknuepft: { text: 'verknüpft', symbol: 'voll' },
  partiell: { text: 'partiell', symbol: 'teil' },
  // Nur über einen ganzen Bereich genannt (0.74, BR) — zählt nicht als verknüpft
  ueber_bereich: { text: 'über den Bereich', symbol: 'bereich' },
  fehlt: { text: 'fehlt', symbol: 'fehlt' },
  // PK über die Fassung (0.46, Schritt 9)
  gefoerdert: { text: 'gefördert', symbol: 'voll' },
}

/** Zustände für die Legende über der Liste — `gut` ist `verknuepft` (IK) oder `gefoerdert` (PK). */
export function legendenZustaende(gut = 'verknuepft') {
  return gut === 'gefoerdert' ? ['gefoerdert', 'fehlt'] : ['verknuepft', 'partiell', 'ueber_bereich', 'fehlt']
}

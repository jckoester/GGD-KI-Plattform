export function lernsequenzStd(ls) {
    const v = Number(ls?.metadata?.std)
    return Number.isFinite(v) ? v : 0
}

export function kapitelStd(kap) {
    return (kap?.lernsequenzen || []).reduce((s, ls) => s + lernsequenzStd(ls), 0)
}

export function curriculumStd(curr) {
    return (curr?.kapitel || []).reduce((s, k) => s + kapitelStd(k), 0)
}

/**
 * Hinweis im Kopf von Ansicht und Editor eines Entwurfs (0.45, Päckchen AP). Seit 0.52 (AZ)
 * lesen alle Lehrkräfte Entwürfe; der Satz sagt das der Fachschaft, die ihn bearbeitet (F2).
 */
export const ENTWURF_HINWEIS =
  'Entwurf: Alle Lehrkräfte können ihn lesen, bearbeiten kann ihn die Fachschaft. In Suche, Chat und Jahresplanung erscheint er erst nach dem Veröffentlichen.'

/** Dasselbe für Lehrkräfte, die den Entwurf nur lesen (0.52, AZ). */
export const ENTWURF_NUR_LESEN =
  'Entwurf — nur lesen. Bearbeiten und veröffentlichen kann die Fachschaft des Fachs. Noch nicht gültig: In Suche, Chat und Jahresplanung erscheint er erst nach dem Veröffentlichen.'

/** Welcher der beiden Hinweise zu einem Curriculum gehört; leer, wenn es kein Entwurf ist. */
export function entwurfHinweis(curriculum) {
  if (curriculum?.status !== 'draft') return ''
  return curriculum.can_edit ? ENTWURF_HINWEIS : ENTWURF_NUR_LESEN
}

/**
 * Ob jemand in einem Fach Curricula anlegen darf (Oberfläche; das Backend prüft selbst): Admins in
 * jedem Fach (bewusste Ausnahme, CLAUDE.md „Rollenmodell“), Lehrkräfte in der **Fachschaft** des
 * Fachs — dieselbe Regel wie beim Import und wie `curriculum_anlegen` im Backend.
 *
 * Bis Hilfe-Durchsicht D, Schritt 5.5 genügte hier auch eine Unterrichtsgruppe im Fach; den Knopf
 * sahen dann Lehrkräfte, die das Backend mit 403 abwies. Den Sonderfall des Backends — ein Fach
 * ganz ohne Fachschaftsgruppe, dann darf jede Lehrkraft — kennt die Oberfläche nicht; dort legen
 * Admins an.
 */
export function darfCurriculaAnlegen(nutzer, subjectId, { gruppen = [] } = {}) {
  return darfCurriculaImportieren(nutzer, subjectId, { gruppen })
}

/**
 * Ob jemand in einem Fach aus YAML importieren darf, wie im Backend (`darf_entwurf_bearbeiten`):
 * Admins, oder Lehrkräfte in der **Fachschaft** des Fachs. Eine Unterrichtsgruppe genügt nicht.
 */
export function darfCurriculaImportieren(nutzer, subjectId, { gruppen = [] } = {}) {
  if (!subjectId || !nutzer) return false
  if (nutzer.roles?.includes('admin')) return true
  if (!nutzer.roles?.includes('teacher')) return false
  return gruppen.some((g) => g.type === 'subject_department' && g.subject_id === subjectId)
}

/**
 * Hinweis an einem Entwurf, der als Vorlage eingespielt wurde (0.62, BH, F4): Die Fachschaft prüft
 * ihn, bevor er gilt. Leer bei veröffentlichten Curricula und Entwürfen ohne `metadata.vorlage`.
 */
export function vorlageHinweis(curriculum) {
  const v = curriculum?.metadata?.vorlage
  if (curriculum?.status !== 'draft' || !v) return ''
  const am = /^\d{4}-\d{2}-\d{2}$/.test(v.importiert_am ?? '')
    ? ` am ${v.importiert_am.slice(8, 10)}.${v.importiert_am.slice(5, 7)}.${v.importiert_am.slice(0, 4)}`
    : ''
  return `Aus einer Vorlage importiert${am}${v.datei ? ` (${v.datei})` : ''} — die Fachschaft prüft und passt an, bevor sie veröffentlicht.`
}

/** Woraus das Curriculum entstand (0.62, BH, F7), etwa ein Beispielcurriculum; sonst leer. */
export function quelleText(curriculum) {
  return (curriculum?.metadata?.quelle ?? '').trim()
}

/**
 * Banner in der Planung (0.45, E15): Einheiten, deren Curriculum-Kapitel zu einem ersetzten
 * (archivierten) Curriculum gehört. `titel`: die Titel der eigenen Einheiten.
 */
export function ersetztHinweis(titel) {
  if (!titel?.length) return ''
  const welche = titel.length === 1 ? `Die Einheit „${titel[0]}“ hängt` : `${titel.length} Einheiten (${titel.map((t) => `„${t}“`).join(', ')}) hängen`
  return `${welche} an einem Kapitel eines Curriculums, das inzwischen ersetzt wurde. Wähle unter „Einheit bearbeiten“ ein Kapitel des neuen Curriculums.`
}

/**
 * Beschriftungen toter Verweise (0.45): zu jeder Kennung die Beschriftung aus Hinweisen und
 * Material (`#[PH 3.4.3](ik:…)`, `@[…](lp:…)`), sonst die Kennung — je Verweis einmal.
 */
export function toteVerweiseBeschriftungen(curr, ids) {
  if (!ids?.length) return []
  const texte = []
  for (const k of curr?.kapitel || []) {
    for (const ls of k.lernsequenzen || []) {
      for (const e of ls.metadata?.eintraege || []) texte.push(e.hinweise || '', e.material || '')
    }
  }
  const spalten = new Map()
  for (const k of curr?.kapitel || []) {
    for (const ls of k.lernsequenzen || []) {
      for (const e of ls.metadata?.eintraege || []) {
        // ganze Bereiche (0.74, BR) mit ihrer Nummer
        for (const r of [...(e.ik || []), ...(e.pk || []), ...(e.bereiche || [])]) {
          if (r?.node_id) spalten.set(r.node_id, r.nr || r.pk_id || r.node_id)
        }
      }
    }
  }
  const alles = texte.join('\n')
  return ids.map((id) => {
    const m = alles.match(new RegExp(`\\[([^\\]]*)\\]\\([a-z]+:${id}\\)`))
    return m ? m[1] : spalten.get(id) || id
  })
}

/**
 * Was beim Verlassen des Curriculum-Editors geschieht (Hilfe-Durchsicht D, Schritt 5.3).
 *
 * - `null`: einfach gehen — nichts ungespeichert, schon bestätigt, oder nur ein Sprung auf derselben Seite.
 * - `'browser'`: Tab schließen, neu laden, fremde Adresse (`leave`) — nur die Rückfrage des Browsers ist
 *   möglich; eigener Text wird dort nicht angezeigt.
 * - `'dialog'`: Weg innerhalb der Plattform (Link, Zurück-Taste, „Abbrechen“) — eigene Rückfrage.
 */
export function verlassenArt(nav, { dirty = false, bestaetigt = false } = {}) {
  if (!dirty || bestaetigt || !nav) return null
  if (nav.type === 'leave') return 'browser'
  if (!nav.to) return null
  if (nav.from && nav.to.url.pathname === nav.from.url.pathname) return null
  return 'dialog'
}

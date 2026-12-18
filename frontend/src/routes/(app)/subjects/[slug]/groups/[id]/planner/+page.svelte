<script>
  import { gleicheSeite } from '$lib/navigation.js'
  // `eintragFrage` und `ruecknahmeWarnung` stehen jetzt im Dialog — hier bleibt nur
  // der Satz, mit dem der Assistent den Fall übernimmt.
  import { assistentFrage } from '$lib/ausfall.js'
  import HilfeLink from '$lib/components/HilfeLink.svelte'
  import { neuerChatPfad } from '$lib/chatziel.js'
  import { page } from '$app/stores'
  import { goto, afterNavigate } from '$app/navigation'
  import { subjectMap } from '$lib/stores/subjects.js'
  import { myTeachingGroups } from '$lib/stores/myGroups.js'
  import {
    getPlanningOverview,
    getPlanningOverhang,
    updateSlot,
    swapSlots,
    teileSlot,
    legeSlotZusammen,
    listSnapshots,
    restoreSnapshot,
    createLesson,
    createLessonForSlot,
    setzeAusfall,
    nimmAusfallZurueck,
    setzeVerlegung,
    legeZusatztermin,
    verlegtenInhaltVerschieben,
  } from '$lib/api.js'
  import SubjectIcon from '$lib/components/SubjectIcon.svelte'
  import ErrorBanner from '$lib/components/ErrorBanner.svelte'
  import WarningBanner from '$lib/components/WarningBanner.svelte'
  import { ersetztHinweis } from '$lib/curriculum.js'
  import StufenHinweis from '$lib/components/StufenHinweis.svelte'
  import TimetableSyncButton from '$lib/components/TimetableSyncButton.svelte'
  import LoadingBanner from '$lib/components/LoadingBanner.svelte'
  import PlannerTable from '$lib/components/planner/PlannerTable.svelte'
  import UnitLegend from '$lib/components/planner/UnitLegend.svelte'
  import Dialog from '$lib/components/Dialog.svelte'
  import UnitDialog from '$lib/components/planner/UnitDialog.svelte'
  import KopierenDialog from '$lib/components/planner/KopierenDialog.svelte'
  import AusfallDialog from '$lib/components/planner/AusfallDialog.svelte'
  import VerlegungDialog from '$lib/components/planner/VerlegungDialog.svelte'
  import ZusatzterminDialog from '$lib/components/planner/ZusatzterminDialog.svelte'
  import VerlegungHinweisDialog from '$lib/components/planner/VerlegungHinweisDialog.svelte'
  import PatternEditor from '$lib/components/planner/PatternEditor.svelte'
  import ReflowAssistbar from '$lib/components/planner/ReflowAssistbar.svelte'
  import StundenplanHinweise from '$lib/components/planner/StundenplanHinweise.svelte'
  import { getStundenplanHinweise } from '$lib/api.js'
  import Parkplatz from '$lib/components/planner/Parkplatz.svelte'
  import { getParkplatz, unparkEintrag } from '$lib/api.js'
  import { getSyncStatus } from '$lib/api.js'
  import GruppeBeendenDialog from '$lib/components/GruppeBeendenDialog.svelte'
  import { planerHinweise } from '$lib/gruppe_ende.js'
  import { datumKurz } from '$lib/planung_archiv.js'
  import { umhaengeErgebnis } from '$lib/jahresraster.js'
  // Einheitenansicht (0.42.3): Einheiten mit Stunden, auch ohne Termin — etwa Kopien.
  import { getGruppenAbsprachen, getGruppenInhalt, getPreferences, patchPreferences } from '$lib/api.js'
  import {
    EINHEITEN, JAHR, PLANUNGS_ANSICHT_SCHLUESSEL, planerAnsichtPfad, planungsAnsichtAusAdresse,
    planungsAnsichtAusEinstellungen, stundenOhneTermin,
  } from '$lib/planung_archiv.js'
  import { Network } from '@lucide/svelte'
  import { vernetzungPfad } from '$lib/zeitachse.js'
  import ArchivAnsicht from '$lib/components/planner/ArchivAnsicht.svelte'
  import EinheitenAnsicht from '$lib/components/planner/EinheitenAnsicht.svelte'
  import EinplanenDialog from '$lib/components/planner/EinplanenDialog.svelte'
  import { deleteLesson } from '$lib/api.js'
  import LoeschenDialog from '$lib/components/planner/LoeschenDialog.svelte'
  // Jahresverlaufsplan der Fachschaft als Spur (BD Teil B, Schritt 2)
  import VerlaufsplanSpur from '$lib/components/planner/VerlaufsplanSpur.svelte'
  import VerlaufsplanEinheitenDialog from '$lib/components/planner/VerlaufsplanEinheitenDialog.svelte'
  import { getVerlaufsplanDerGruppe, nimmVerlaufsplanLaufZurueck } from '$lib/api.js'
  import { SPUR_SCHLUESSEL, laufMeldung, wochenThemen } from '$lib/verlaufsplan.js'

  const groupId = $derived(Number($page.params.id))
  const slug = $derived($page.params.slug)
  const group = $derived($myTeachingGroups.find(g => g.id === groupId) ?? null)
  const subject = $derived(group ? ($subjectMap[group.subject_id] ?? null) : null)

  // ── Ansicht: Jahresübersicht oder Einheiten (0.42.3) ───────────────────────────
  // Die Adresse gewinnt; ohne `?ansicht=` gilt die gemerkte (Plan F2/F3) — so öffnen die
  // Kachel auf `/planning`, das Menü und der Rückweg aus dem Stundenentwurf sie von selbst.
  let gemerkt = $state(null)
  // Spur des Jahresverlaufsplans: eingeklappt oder nicht, gemerkt wie die Ansicht
  let spurZu = $state(false)
  getPreferences()
    .then((p) => {
      gemerkt = planungsAnsichtAusEinstellungen(p)
      spurZu = p?.[SPUR_SCHLUESSEL] === true
    })
    .catch(() => (gemerkt = JAHR))
  const ansicht = $derived(planungsAnsichtAusAdresse($page.url.searchParams) ?? gemerkt)
  const einheitSchluessel = $derived($page.url.searchParams.get('einheit'))
  const gruppeFuerPfad = $derived({ id: groupId, fach: { slug } })
  let darstellung = $state('kacheln')   // Liste oder Kacheln — gemerkt wie im Archiv
  let inhalt = $state(null)
  // Absprachen mit anderen Fächern je Einheit (0.64, AY Teil 2) — Fehler beim Laden verschweigt der
  // Planer: Die Absprachen sind ein Hinweis, die Einheiten gehen vor.
  let absprachen = $state(null)
  let inhaltFehler = $state(null)
  // Auch in der Jahresübersicht geladen: für die Zeile „N Stunden ohne Termin“ (Schritt 4).
  const ohneTerminZahl = $derived(stundenOhneTermin(inhalt))
  // Stunde ohne Termin einplanen (Schritt 3): {stunde, einheitId} oder null.
  let einplanStunde = $state(null)

  function eingeplant() {
    loadOverview()   // lädt die Einheiten mit
  }

  // Löschen (0.42.4): endgültig, deshalb mit Rückfrage; der Server prüft Eigentum und Nachbereitung.
  let loeschStunde = $state(null)

  function loescheStunde(s) {
    loeschStunde = s
  }

  async function loeschenBestaetigt() {
    await deleteLesson(loeschStunde.id)
    loadOverview()   // lädt die Einheiten mit
  }

  function wechsleAnsicht(neu) {
    if (neu === ansicht) return
    gemerkt = neu
    patchPreferences({ [PLANUNGS_ANSICHT_SCHLUESSEL]: neu }).catch(() => {})
    goto(planerAnsichtPfad(gruppeFuerPfad, neu), { noScroll: true, keepFocus: true })
  }

  async function ladeInhalt() {
    inhaltFehler = null
    try {
      inhalt = await getGruppenInhalt(groupId)
      getGruppenAbsprachen(groupId).then((a) => (absprachen = a)).catch(() => (absprachen = null))
    } catch (e) {
      inhaltFehler = e.message
    }
  }

  $effect(() => {
    if (ansicht === EINHEITEN && groupId) ladeInhalt()
  })

  // ── Planungs-Daten ───────────────────────────────────────────────────────────
  let overview = $state(null)
  // Banner (0.45, E15): Einheiten am Kapitel eines ersetzten Curriculums.
  const ersetztJahr = $derived(ersetztHinweis((overview?.units ?? []).filter((u) => u.kapitel_archiviert).map((u) => u.title)))
  const ersetztEinheiten = $derived(ersetztHinweis((inhalt?.einheiten ?? []).filter((e) => e.kapitel_ersetzt).map((e) => e.titel)))
  let slots = $state([])        // eigene Liste für optimistische Updates
  let loading = $state(true)
  let error = $state(null)
  let patchError = $state(null)
  let swapToast = $state(false)
  let swapToastTimer = null

  // ── Modals ───────────────────────────────────────────────────────────────────
  let showUnitDialog = $state(false)
  let editUnit = $state(null)   // UE im Bearbeiten-Modus (null = Anlegen)
  let plannerTable = $state(null)   // Komponenten-Instanz für scrollToUnit
  let showPatternEditor = $state(false)
  // Mit welchem Halbjahr der Dialog öffnet: aus dem Hinweis „Neuer Stundenplan“ dessen
  // Halbjahr, sonst `null` (wie bisher).
  let musterHalbjahr = $state(null)
  let showUndoPanel = $state(false)
  let snapshots = $state([])
  let snapshotsLoading = $state(false)
  let restoringId = $state(null)
  let overhang = $state([])   // UP-6 Schritt 8: Überhang-Befunde für die Assistbar
  let reflowBanner = $state(null)  // UP-6 Schritt 6: Ausfall-mit-Inhalt → Verschiebe-Angebot
  // Offene Folgen aus dem Stundenplan-Abgleich (Päckchen F, Schritt 5). Kein Speicher:
  // die Liste ergibt sich aus den Terminen und wird beim Laden neu gelesen.
  let stundenplanHinweise = $state([])
  // Was der letzte Neuaufbau ergeben hat — Sätze aus dem Umhängen (AP3/AP5).
  let umhaengen = $state(null)
  let parkplatz = $state({ items: [], ueberhang: [] })
  let dragReflow = $state(null)    // UP-6 Schritt 6: Drag&Drop mit geplanter Stunde

  function dragDeepLink(dr) {
    const fmt = (iso) => { const [, m, d] = iso.split('-'); return `${+d}.${+m}.` }
    const p = `Ich möchte Inhalte zwischen der Stunde am ${fmt(dr.a.date)} und der Stunde `
      + `am ${fmt(dr.b.date)} umverteilen — eine davon ist bereits ausgeplant. `
      + `Bitte hilf mir, das sauber umzuplanen.`
    return neuerChatPfad({ groupId, faehigkeit: 'planning', frage: p })
  }
  function parkplatzDeepLink() {
    const p = `Beim Umhängen der Jahresplanung sind ${parkplatz.items.length} Stunden `
      + `ohne Termin übrig geblieben. Bitte hilf mir, sie durch Kürzen oder Umplanen `
      + `wieder einzugliedern.`
    return neuerChatPfad({ groupId, faehigkeit: 'planning', frage: p })
  }

  // ── Stundenplan-Hinweise (Schritt 5) ───────────────────────────────────────
  function ladeStundenplanHinweise() {
    const id = groupId
    getStundenplanHinweise(id)
      .then((h) => { if (id === groupId) stundenplanHinweise = h })
      .catch(() => { if (id === groupId) stundenplanHinweise = [] })
  }

  // Der Knopf je Hinweis: Inhalte klären bzw. Verlegung übernehmen — beide im Assistenten,
  // mit Ursprung und Ziel schon im Satz. Den Verschiebe-Dialog bietet der Assistent an.
  function hinweisLink(h) {
    const fmt = (iso) => { const [, m, d] = iso.split('-'); return `${+d}.${+m}.` }
    if (h.art === 'ausfall_offen') return reflowDeepLink({ date: h.datum })
    if (h.art === 'verlegung_offen') {
      const p = `Die Stunde am ${fmt(h.datum)}, ${h.start_period}. Stunde, ist auf den `
        + `${fmt(h.ziel_datum)}, ${h.ziel_start_period}. Stunde, verlegt. Bitte hilf mir, `
        + `die geplanten Inhalte vom ${fmt(h.datum)} auf den ${fmt(h.ziel_datum)} zu verschieben — `
        + `mit Unterrichtseinheit und Stundenentwurf, nicht nur dem Thema.`
      return neuerChatPfad({ groupId, faehigkeit: 'planning', frage: p })
    }
    return null
  }

  // „Geprüft": Der Stundenplan hat eine Rücknahme gemeldet, die Lehrkraft hat den Termin
  // angesehen. Das Feld räumt den Hinweis ab.
  async function hinweisErledigt(h) {
    try {
      await updateSlot(h.slot_id, { anpassung_noetig: false })
    } catch (e) {
      patchError = e.message
      return
    }
    ladeStundenplanHinweise()
  }

  function reflowDeepLink(b) {
    const [y, m, d] = b.date.split('-')
    const datum = `${+d}.${+m}.${y}`
    const p = `Am ${datum} ist eine geplante Stunde ausgefallen. Bitte hilf mir, die Inhalte `
      + `auf die folgenden Stunden zu verschieben.`
    return neuerChatPfad({ groupId, faehigkeit: 'planning', frage: p })
  }

  // Ohne Plan oder bei einem Fehler bleibt die Spur weg — der Planer selbst hängt nicht daran.
  let verlaufsplan = $state(null)
  const themen = $derived(wochenThemen(verlaufsplan))
  // Nur die Antwort der aktuellen Gruppe übernehmen — beim Wechsel der Gruppe bleibt die Seite stehen.
  function ladeVerlaufsplan() {
    const id = groupId
    getVerlaufsplanDerGruppe(id)
      .then((v) => { if (id === groupId) verlaufsplan = v })
      .catch(() => { if (id === groupId) verlaufsplan = null })
  }
  function spurUmschalten(zu) {
    patchPreferences({ [SPUR_SCHLUESSEL]: zu }).catch(() => {})
  }

  // Einheiten aus dem Plan anlegen (Schritt 5): Dialog, danach eine Leiste mit „Rückgängig“.
  let einheitenDialog = $state(false)
  let lauf = $state(null)          // {lauf_id, einheiten, stunden, groupId}
  let laufFehler = $state(null)
  let laufZurueck = $state(false)
  // `id`: die Gruppe der Anfrage — kommt die Antwort nach einem Wechsel der Gruppe, gilt sie nicht hier.
  function angelegt(l, id) {
    if (id !== groupId) return
    laufFehler = null
    lauf = l?.lauf_id ? { ...l, groupId: id } : null
    loadOverview()
  }
  async function laufRueckgaengig() {
    if (!lauf || laufZurueck) return
    laufZurueck = true
    laufFehler = null
    const id = lauf.groupId
    try {
      await nimmVerlaufsplanLaufZurueck(id, lauf.lauf_id)
      if (id === groupId) { lauf = null; loadOverview() }
    } catch (e) {
      if (id !== groupId) return
      laufFehler = e.message
      // 404: die Einheiten gibt es nicht mehr; 409: sie haben schon Stunden — beides wird nicht anders,
      // also kein Knopf mehr, nur die Meldung (mit ✕), und den Stand neu laden.
      if (e.status === 404 || e.status === 409) {
        lauf = { ...lauf, endgueltig: true }
        loadOverview()
      }
    } finally {
      laufZurueck = false
    }
  }

  // ── Halbjahreswechsel (BT): Hinweise aus dem letzten Abgleich ─────────────
  //
  // Der Abgleich legt in einem vorläufigen Halbjahr keine Termine an, sondern meldet es; er
  // schlägt auch vor, eine Gruppe zu beenden, die der neue Stundenplan nicht mehr nennt. Beides
  // steht in `calendar_sync_status`. Ob das Neuerzeugen noch aussteht, entscheiden die Termine
  // hier (`planerHinweise`) — der Status kennt den Stand erst nach dem nächsten Lauf.
  let syncStatus = $state(null)
  let beendenOffen = $state(false)
  const halbjahrHinweise = $derived(planerHinweise({
    status: syncStatus, groupId, slots, endetAm: group?.endet_am ?? null,
  }))

  function ladeSyncStatus() {
    getSyncStatus().then((d) => { syncStatus = d?.letzter_lauf ?? null }).catch(() => { syncStatus = null })
  }

  async function loadOverview() {
    loading = true
    error = null
    ladeSyncStatus()
    try {
      const data = await getPlanningOverview(groupId)
      overview = data
      slots = [...data.slots]
      getPlanningOverhang(groupId).then((f) => { overhang = f }).catch(() => { overhang = [] })
      ladeStundenplanHinweise()
      // Geparktes überlebt die Sitzung — es muss beim Öffnen sichtbar sein, nicht
      // erst nach dem nächsten Neuaufbau.
      ladeParkplatz()
      ladeVerlaufsplan()
      // Ebenso Stunden ohne Termin (0.42.3) — sie stehen sonst nirgends in der Jahresübersicht.
      ladeInhalt()
    } catch (e) {
      error = e.message
    } finally {
      loading = false
    }
  }

  // Lädt beim ersten Mount UND bei jeder (Rück-)Navigation auf diese Seite — z.B.
  // „Übersicht" aus dem Stundenentwurf. afterNavigate feuert auch initial, deshalb
  // kein zusätzlicher Mount-Effect (sonst Doppel-Load). Sonst zeigte der Plan
  // veraltete Slot↔Stunde-Verknüpfungen.
  afterNavigate((nav) => {
    // Nur die Adresse innerhalb des Planers geändert (Ansicht, Einheit) — nichts neu zu laden.
    // `gleicheSeite`: beim ersten Aufruf hat `from` keine Adresse (Fund 08.12.2026).
    if (gleicheSeite(nav)) return
    verlaufsplan = null   // Spur und Wochenthemen der vorigen Gruppe nicht stehen lassen
    lauf = null           // Rückgängig gilt nur für die Gruppe, in der angelegt wurde
    laufFehler = null
    einheitenDialog = false
    if (groupId) loadOverview()
  })

  // ── Slot optimistisch patchen ────────────────────────────────────────────────
  async function patchSlot(slotId, updates) {
    patchError = null
    const idx = slots.findIndex(s => s.id === slotId)
    if (idx === -1) return
    const prev = slots[idx]
    slots[idx] = { ...prev, ...updates }

    try {
      const updated = await updateSlot(slotId, updates)
      slots[idx] = updated
      if ('kategorie' in updates) ladeStundenplanHinweise()
      // Ausfall einer Stunde mit Inhalt → Verschiebe-Dialog anbieten (UP-6 Schritt 6).
      if (updates.kategorie === 'ausfall'
          && (prev.ue_node_id || prev.stunde_node_id || prev.thema)) {
        reflowBanner = { slotId, date: prev.date }
      }
      // Balance + Units im Overview aktualisieren wenn UE-Zuweisung geändert
      if ('ue_node_id' in updates || 'stunde_node_id' in updates) {
        ladeInhalt()   // Zahl der Stunden ohne Termin
        const refreshed = await getPlanningOverview(groupId)
        overview = refreshed
        // Slots beibehalten die wir bereits optimistisch aktualisiert haben
        slots = refreshed.slots.map(s => {
          const local = slots.find(l => l.id === s.id)
          return local ?? s
        })
      }
    } catch (e) {
      slots[idx] = prev
      patchError = e.message
    }
  }

  // ── Doppelstunde teilen / zusammenlegen (0.19) ───────────────────────────────
  // Nicht optimistisch: Beim Teilen entsteht eine neue Zeile, beim Zusammenlegen fällt
  // eine weg — die Übersicht kommt danach frisch vom Server (samt Bilanz der Einheiten).
  async function teilen(slot) {
    patchError = null
    try {
      await teileSlot(slot.id, slot.updated_at)
      await loadOverview()
    } catch (e) {
      patchError = e.message
    }
  }

  async function zusammenlegen(slot) {
    patchError = null
    try {
      await legeSlotZusammen(slot.id, slot.updated_at)
      await loadOverview()
    } catch (e) {
      patchError = e.message
    }
  }

  // ── Slots tauschen ───────────────────────────────────────────────────────────
  async function handleSwapSlots(slotAId, slotBId) {
    patchError = null
    const a = slots.find(s => s.id === slotAId)
    const b = slots.find(s => s.id === slotBId)
    // Ist eine geplante Stunde beteiligt, ist der Drop ein Auftrag, kein Commit:
    // Verschiebe-Dialog öffnen statt einfach zu tauschen (UP-6 Schritt 6).
    if (a?.stunde_node_id || b?.stunde_node_id) {
      dragReflow = { a, b }
      return
    }
    try {
      const [updatedA, updatedB] = await swapSlots(groupId, slotAId, slotBId)
      slots = slots.map(s => {
        if (s.id === updatedA.id) return updatedA
        if (s.id === updatedB.id) return updatedB
        return s
      })
      swapToast = true
      clearTimeout(swapToastTimer)
      swapToastTimer = setTimeout(() => { swapToast = false }, 3000)
    } catch (e) {
      patchError = e.message
    }
  }

  // ── Stundenentwurf öffnen / anlegen ─────────────────────────────────────────
  async function handleEditLesson(slotId, existingLessonNodeId) {
    if (existingLessonNodeId) {
      goto(`/subjects/${slug}/groups/${groupId}/planner/lessons/${existingLessonNodeId}`)
      return
    }
    // ⚠️ **Auch ohne Unterrichtseinheit.** Hier stand `if (!slot?.ue_node_id) return` —
    // ein stiller Abbruch, aus der Zeit vor `POST /planning/slots/{id}/lesson`. Die
    // Startseite legt seitdem Entwürfe ohne Einheit an; der Jahresplan tat es nicht, und
    // am Ziel einer verschobenen Stunde (dort steht oft nur das Thema) ließ sich nichts
    // bearbeiten (Jan, 24.09.2026). Der Weg über die Einheit bleibt, wo es eine gibt —
    // er hängt die Stunde gleich richtig ein.
    const slot = slots.find(s => s.id === slotId)
    if (!slot) return
    try {
      const result = slot.ue_node_id
        ? await createLesson(slot.ue_node_id, {
            titel: slot.thema || 'Neue Stunde',
            slot_id: slotId,
          })
        : await createLessonForSlot(slotId)
      // Slot optimistisch aktualisieren
      const idx = slots.findIndex(s => s.id === slotId)
      if (idx !== -1) slots[idx] = { ...slots[idx], stunde_node_id: result.id }
      goto(`/subjects/${slug}/groups/${groupId}/planner/lessons/${result.id}`)
    } catch (e) {
      patchError = e.message
    }
  }

  // ── Nachbereitung starten ────────────────────────────────────────────────────
  function handleReview(slotId, lessonNodeId) {
    if (lessonNodeId) {
      goto(`/subjects/${slug}/groups/${groupId}/planner/lessons/${lessonNodeId}?review=1`)
    }
  }

  // ── UE erstellt / bearbeitet ─────────────────────────────────────────────────
  // ── Persönlicher Ausfall (AP4) ──────────────────────────────────────────────
  //
  // ⚠️ **Beide Wege fragen vorher.** Der Tageseintrag trifft Gruppen, die gerade nicht
  // auf dem Bildschirm sind; die Rücknahme nimmt auch einzeln gesetzte Ausfälle mit
  // (F4). Beides ist hinnehmbar, solange es angekündigt ist — eine stille Wirkung über
  // mehrere Gruppen hinweg wäre es nicht.
  // `null` heißt geschlossen; sonst `{ modus, datum }`.
  let ausfallDialog = $state(null)

  // Der Menüpunkt, der den Ausfall-Dialog öffnet, verschwindet mit dem Menü — der Fokus geht
  // danach auf den Menü-Knopf derselben Zeile zurück. Die Kennung überdauert `ausfallDialog = null`.
  let ausfallZiel = $state(null)
  $effect(() => { if (ausfallDialog?.slotId) ausfallZiel = ausfallDialog.slotId })

  function ausfallEintragen(slot) {
    ausfallDialog = { modus: 'eintragen', datum: slot.date, slotId: slot.id }
  }

  async function ausfallBestaetigt({ reichweite, notiz }) {
    const datum = ausfallDialog?.datum
    const zuruecknehmen = ausfallDialog?.modus === 'zuruecknehmen'
    // Nur bei `gruppe` ist die Gruppe gemeint; bei `tag` bestimmt der Server die
    // betroffenen Gruppen aus den Mitgliedschaften.
    const gid = reichweite === 'gruppe' ? groupId : null
    ausfallDialog = null
    try {
      if (zuruecknehmen) {
        await nimmAusfallZurueck({ datum, reichweite, groupId: gid })
      } else {
        await setzeAusfall({ datum, reichweite, groupId: gid, notiz })
      }
      await refreshVomServer()
    } catch (e) {
      error = e.message
    }
  }

  /**
   * Einer der drei Wege wurde gewählt.
   *
   * ⚠️ **„Inhalte entfallen" ist eine Entscheidung, kein Schließen.** Es räumt den
   * Anpassungsbedarf ab, den das Eintragen gesetzt hat — die Stunde bleibt ausgefallen,
   * aber niemand wartet mehr auf etwas. Das ✕ daneben tut das **nicht**: Es vertagt.
   */
  async function ausfallWeg(weg, slotIds, datum) {
    if (weg === 'entfallen') {
      try {
        await Promise.all(slotIds.map((id) => updateSlot(id, { anpassung_noetig: false })))
        await refreshVomServer()
      } catch (e) {
        error = e.message
      }
      return
    }
    goto(neuerChatPfad({ groupId, faehigkeit: 'planning', frage: assistentFrage(weg, datum) }))
  }

  /** Aus der Zeile heraus — betrifft genau diese eine Stunde. */
  function ausfallWegZeile(weg, slot) {
    return ausfallWeg(weg, [slot.id], slot.date)
  }

  function ausfallZurueck(slot) {
    ausfallDialog = { modus: 'zuruecknehmen', datum: slot.date, slotId: slot.id }
  }

  // Verlegung von Hand und zusätzliche Stunde (0.93.0). Der Hinweis „Verlegung mit Inhalt“
  // öffnet einen Dialog; der Assistent hat dort einen eigenen Knopf.
  let verlegung = $state(null)          // { ursprung } — Dialog „Verlegen“
  let verlegungZiel = $state(null)      // Zeile, für den Fokus nach dem Schließen
  let verlegungFehler = $state(null)
  let verlegungHinweis = $state(null)   // Hinweis „Verlegung mit Inhalt“
  let zusatzDialog = $state(false)
  let zusatzFehler = $state(null)

  function verlegenEintragen(slot) {
    verlegung = { ursprung: slot }
    verlegungZiel = slot.id
    verlegungFehler = null
  }

  async function verlegungBestaetigt({ ziel_datum, ziel_start_period, notiz }) {
    try {
      await setzeVerlegung({ ursprung_id: verlegung.ursprung.id, ziel_datum, ziel_start_period, notiz })
      verlegung = null
      await refreshVomServer()
    } catch (e) {
      verlegungFehler = e.message
    }
  }

  async function zusatzBestaetigt({ datum, start_period, notiz }) {
    try {
      await legeZusatztermin({ groupId, datum, start_period, notiz })
      zusatzDialog = false
      await refreshVomServer()
    } catch (e) {
      zusatzFehler = e.message
    }
  }

  /** Inhalt der verlegten Stunde auf den neuen Termin — ohne Assistent. Der Server räumt den Hinweis ab. */
  async function verlegungHinweisVerschieben(h) {
    verlegungHinweis = null
    try {
      await verlegtenInhaltVerschieben(h.slot_id, h.ziel_id)
      await refreshVomServer()
    } catch (e) {
      error = e.message
    }
  }

  /** „Geprüft, passt so“: die Lehrkraft bestätigt, dass am alten Termin nichts mehr zu tun ist. */
  async function verlegungHinweisGeprueft(h) {
    verlegungHinweis = null
    try {
      await updateSlot(h.slot_id, { verlegung_geprueft: true })
      await refreshVomServer()
    } catch (e) {
      error = e.message
    }
  }

  /**
   * Nach einer **Server**-Aktion: Übersicht und Slots frisch übernehmen.
   *
   * ⚠️ **Hier stand `refreshed.slots.map(s => slots.find(l => l.id === s.id) ?? s)`** —
   * für bestehende Slots also die *lokale* Kopie. Das ist richtig auf dem PATCH-Pfad
   * (dort hat der Client den Wert gerade selbst gesetzt und der Server ihn bestätigt)
   * und **falsch** nach allem, was der Server von sich aus ändert: Die Ansicht behielte
   * den alten Stand bis zum Neuladen.
   *
   * Gemeldet von Jan am 24.09.2026 für den ganztägigen Ausfall — die Stunden blieben
   * „Unterricht", bis man die Seite neu lud. **Derselbe Fehler bestand schon vorher**
   * beim Löschen einer Unterrichtseinheit: `delete_unit_node` lässt
   * `lesson_slots.ue_node_id` per `ON DELETE SET NULL` wegfallen, die Zeile zeigte die
   * gelöschte Einheit trotzdem weiter.
   *
   * Nach einer Server-Aktion gibt es keine offene optimistische Änderung zu schützen —
   * der Server ist die Quelle.
   */
  async function refreshVomServer() {
    const refreshed = await getPlanningOverview(groupId)
    overview = refreshed
    slots = refreshed.slots
    ladeStundenplanHinweise()
  }

  async function onUnitCreated() {
    showUnitDialog = false
    await refreshVomServer()
  }

  // Einheit als Vorlage kopieren (0.42). In dieselbe Gruppe kopiert → Übersicht neu laden.
  // Kopieren als Vorlage (0.42): {art, quelle} oder null.
  let kopieren = $state(null)

  function einheitKopiert(_ergebnis, ziel) {
    if (ziel?.id !== groupId) return
    loadOverview()   // lädt die Einheiten mit
  }

  function openEditUnit(unit) {
    editUnit = unit
    showUnitDialog = true
  }

  async function onUnitUpdated() {
    showUnitDialog = false
    editUnit = null
    await refreshVomServer()
  }

  async function onUnitDeleted() {
    showUnitDialog = false
    editUnit = null
    await refreshVomServer()
  }

  function closeUnitDialog() {
    showUnitDialog = false
    editUnit = null
  }

  // ── Muster gespeichert / Slots generiert ────────────────────────────────────
  async function onPatternSaved(hj, updatedPatterns) {
    if (!overview) return
    const otherPatterns = overview.patterns.filter(p => p.halbjahr !== hj)
    overview = { ...overview, patterns: [...otherPatterns, ...updatedPatterns] }
  }

  async function onSlotsGenerated(stats) {
    // Slots neu laden
    const refreshed = await getPlanningOverview(groupId)
    overview = refreshed
    slots = refreshed.slots
    // Seit dem 22.09.2026 wirft ein Neuaufbau die Planung nicht mehr weg, sondern hängt
    // sie um. Der Hinweis berichtet deshalb, **was geschah**, statt zur Handarbeit
    // aufzufordern — dazu gab es bis dahin allen Grund, jetzt nicht mehr.
    umhaengen = umhaengeErgebnis(stats)
    await ladeParkplatz()
  }

  async function ladeParkplatz() {
    try {
      parkplatz = await getParkplatz(groupId)
    } catch {
      // Der Parkplatz ist eine Zusatzauskunft — sein Ausfall darf den Plan nicht stören.
      parkplatz = { items: [], ueberhang: [] }
    }
  }

  async function einplanen(parkplatzId, slotId) {
    patchError = null
    try {
      await unparkEintrag(parkplatzId, slotId)
      const refreshed = await getPlanningOverview(groupId)
      overview = refreshed
      slots = refreshed.slots
      await ladeParkplatz()
    } catch (e) {
      patchError = e.message
    }
  }

  // ── Undo-Panel ───────────────────────────────────────────────────────────────
  async function openUndoPanel() {
    showUndoPanel = true
    snapshotsLoading = true
    try {
      snapshots = await listSnapshots(groupId)
    } catch (e) {
      snapshots = []
    } finally {
      snapshotsLoading = false
    }
  }

  // Rückfrage vor dem Wiederherstellen (Hilfe-Durchsicht D, Schritt 6): Es nimmt nicht nur eine
  // Änderung zurück, sondern setzt die ganze Planung auf diesen Stand — auch alles, was danach kam.
  // Als Dialog, nicht `confirm()` (Wächter in `ausfall.test.js`).
  let wiederherstellenFrage = $state(null)  // Snapshot, der wiederhergestellt werden soll
  function snapshotZeit(snap) {
    return new Date(snap.created_at).toLocaleString('de-DE', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })
  }

  async function restoreFrom(snapshotId) {
    restoringId = snapshotId
    try {
      await restoreSnapshot(snapshotId)
      showUndoPanel = false
      await loadOverview()
    } catch (e) {
      patchError = e.message
    } finally {
      restoringId = null
    }
  }

  const SNAPSHOT_REASON_LABELS = {
    edit: 'Bearbeitung',
    swap: 'Tausch',
    regeneration: 'Neu-Generierung',
    restore: 'Wiederherstellung',
    manual: 'Manuell',
    assistant: 'Assistent',
    reflow: 'Umstrukturierung',
    mcp: 'Über KI-Programm',   // 0.75 (BC): Änderung über die MCP-Schnittstelle, Label = Programm
    gruppe_beendet: 'Gruppe beendet',   // BT: Sicherung der Termine nach dem Ende
  }
</script>

<svelte:head>
  <title>Jahresplanung{group ? ` – ${group.name}` : ''}</title>
</svelte:head>

<!-- Seitenkopf -->
<!-- Zwei Zeilen (BU-Durchgang 05.12.2026): In einer Zeile waren Knöpfe zweizeilig und das „?“
     ging unter. Oben Ort, Ansicht und Hilfe, darunter die Werkzeuge der Planung. -->
<div class="border-b border-light-ui-2 dark:border-dark-ui-2 px-6 py-4 flex-shrink-0 space-y-3">
  <div class="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
    <div>
      <div class="flex flex-wrap items-center gap-2 text-sm text-light-tx-2 dark:text-dark-tx-2">
        {#if subject}
          <a
            href={`/subjects/${subject.slug}`}
            class="hover:text-light-tx dark:hover:text-dark-tx transition-colors flex items-center gap-1.5"
          >
            <SubjectIcon name={subject.icon} size={14} color={subject.color} />
            {subject.name}
          </a>
          <span>/</span>
          <a
            href={`/subjects/${subject.slug}/groups/${groupId}`}
            class="hover:text-light-tx dark:hover:text-dark-tx transition-colors"
          >
            {group?.name ?? '…'}
          </a>
          <span>/</span>
        {/if}
        <span class="text-light-tx dark:text-dark-tx font-medium">
          Planung {overview?.schuljahr ?? ''}
        </span>
      </div>
    </div>

    <div class="flex items-center gap-2">
      <!-- Ansicht (0.42.3): wann (Jahresübersicht) oder was (Einheiten mit ihren Stunden). -->
      <div class="flex rounded-lg border border-light-ui-3 dark:border-dark-ui-3 overflow-hidden text-sm"
           role="group" aria-label="Ansicht der Planung">
        {#each [[JAHR, 'Jahresübersicht'], [EINHEITEN, 'Einheiten']] as [wert, name] (wert)}
          <button
            type="button"
            onclick={() => wechsleAnsicht(wert)}
            aria-pressed={ansicht === wert}
            class="px-3 py-1.5 transition-colors {ansicht === wert
              ? 'bg-light-ui-2 dark:bg-dark-ui-2 text-light-tx dark:text-dark-tx font-medium'
              : 'text-light-tx-2 dark:text-dark-tx-2 hover:bg-light-bg-2 dark:hover:bg-dark-bg-2'}"
          >{name}</button>
        {/each}
      </div>
      {#if ansicht === EINHEITEN}
        <HilfeLink ziel="unterrichtsplanung#einheiten-und-stunden" titel="Hilfe zu Einheiten und Stunden" />
      {:else}
        <HilfeLink ziel="unterrichtsplanung#jahresübersicht" titel="Hilfe zur Jahresübersicht" />
      {/if}
    </div>
  </div>

  <div class="flex flex-wrap items-center gap-2 [&>*]:whitespace-nowrap" role="toolbar" aria-label="Werkzeuge der Planung">
      <!-- Einstieg in die Vernetzung der Fächer (BE, Schritt 6): Fach und Stufe der Gruppe -->
      {#if group?.subject_id}
        <a href={vernetzungPfad({ fach: group.subject_id, stufe: group.jahrgang_wirksam ?? null })}
           class="knopf-zweit flex items-center gap-1.5 px-3 py-1.5 text-sm rounded-lg hover:bg-light-ui-2 dark:hover:bg-dark-ui-2 transition-colors"
           title="Was in anderen Fächern parallel läuft">
          <Network class="w-4 h-4" /> Vernetzung
        </a>
      {/if}

      <!-- Assistent-Link -->
      <a
        href={neuerChatPfad({ groupId, faehigkeit: 'planning' })}
        class="flex items-center gap-1.5 px-3 py-1.5 text-sm rounded-lg
               bg-primary dark:bg-primary-dark text-on-fill font-medium
               hover:opacity-90 transition-opacity"
      >
        <svg xmlns="http://www.w3.org/2000/svg" width="14" height="14" viewBox="0 0 24 24"
             fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round">
          <circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="16"/>
          <line x1="8" y1="12" x2="16" y2="12"/>
        </svg>
        Assistent
      </a>

      <!-- Zur Woche von heute (0.21): Die Liste ist ein ganzes Schuljahr lang. -->
      <button
        onclick={() => plannerTable?.scrollToCurrentWeek()}
        disabled={!overview || ansicht !== JAHR}
        class="knopf-zweit flex items-center gap-1.5 px-3 py-1.5 text-sm rounded-lg hover:bg-light-bg-2 dark:hover:bg-dark-bg-2 transition-colors disabled:opacity-50"
      >
        <svg xmlns="http://www.w3.org/2000/svg" width="14" height="14" viewBox="0 0 24 24"
             fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <rect x="3" y="4" width="18" height="18" rx="2"/><line x1="3" y1="10" x2="21" y2="10"/>
          <circle cx="12" cy="16" r="2"/>
        </svg>
        Aktuelle Woche
      </button>

      <!-- Undo-Button -->
      <button
        onclick={openUndoPanel}
        class="knopf-zweit flex items-center gap-1.5 px-3 py-1.5 text-sm rounded-lg hover:bg-light-bg-2 dark:hover:bg-dark-bg-2 transition-colors"
      >
        <svg xmlns="http://www.w3.org/2000/svg" width="14" height="14" viewBox="0 0 24 24"
             fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <path d="M3 7v6h6"/><path d="M21 17a9 9 0 0 0-9-9 9 9 0 0 0-6 2.3L3 13"/>
        </svg>
        Verlauf
      </button>

      <!-- Muster-Editor -->
      <button
        onclick={() => { musterHalbjahr = null; showPatternEditor = true }}
        class="knopf-zweit flex items-center gap-1.5 px-3 py-1.5 text-sm rounded-lg hover:bg-light-bg-2 dark:hover:bg-dark-bg-2 transition-colors"
      >
        <svg xmlns="http://www.w3.org/2000/svg" width="14" height="14" viewBox="0 0 24 24"
             fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <rect x="3" y="4" width="18" height="18" rx="2"/><line x1="16" y1="2" x2="16" y2="6"/>
          <line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/>
        </svg>
        Wochenmuster
      </button>

      <!-- Handabgleich mit dem Stundenplan (UP-8, Schritt 10b). Hier, weil hier
           auffällt, dass etwas nicht stimmt: Der nächtliche Cron sieht die morgens
           eingetragenen Änderungen erst am Folgetag. -->
      <TimetableSyncButton kompakt onFertig={loadOverview} {groupId} />
  </div>
</div>

<div class="px-6 pt-4">
  <StufenHinweis eintrag="planner" />
</div>

<!-- Halbjahreswechsel (BT): neu erzeugen bzw. beenden — aus dem letzten Abgleich -->
{#if halbjahrHinweise.neuErzeugen}
  <div class="px-4 pt-2">
    <div class="flex flex-wrap items-center gap-3 rounded-lg border border-light-ui-3 dark:border-dark-ui-3
                bg-light-bg-2 dark:bg-dark-bg-2 px-3 py-2 text-sm">
      <span class="flex-1 min-w-0 text-light-tx dark:text-dark-tx">
        Neuer Stundenplan ab {datumKurz(halbjahrHinweise.neuErzeugen.ab)}: Deine Termine im
        {halbjahrHinweise.neuErzeugen.halbjahr ? `${halbjahrHinweise.neuErzeugen.halbjahr}. Halbjahr` : 'Halbjahr'}
        sind noch vorläufig. Erzeuge das Halbjahr im Wochenmuster neu, dann wird deine Planung auf die
        neuen Termine umgehängt.
      </span>
      <button
        onclick={() => { musterHalbjahr = halbjahrHinweise.neuErzeugen.halbjahr ?? null; showPatternEditor = true }}
        class="px-3 py-1.5 text-sm rounded-lg bg-primary dark:bg-primary-dark text-on-fill font-medium hover:opacity-90"
      >Wochenmuster öffnen</button>
    </div>
  </div>
{/if}
{#if halbjahrHinweise.beenden}
  <div class="px-4 pt-2">
    <div class="flex flex-wrap items-center gap-3 rounded-lg border border-light-ui-3 dark:border-dark-ui-3
                bg-light-bg-2 dark:bg-dark-bg-2 px-3 py-2 text-sm">
      <span class="flex-1 min-w-0 text-light-tx dark:text-dark-tx">
        Der Stundenplan nennt diese Gruppe ab dem 2. Halbjahr nicht mehr. Läuft sie aus, beende sie
        zum Halbjahr.
      </span>
      <button
        onclick={() => { beendenOffen = true }}
        class="knopf-zweit px-3 py-1.5 text-sm rounded-lg hover:bg-light-bg dark:hover:bg-dark-bg"
      >Zum Halbjahr beenden</button>
    </div>
  </div>
{/if}
<GruppeBeendenDialog
  open={beendenOffen}
  gruppe={group}
  onClose={() => { beendenOffen = false }}
  onFertig={() => { ladeSyncStatus(); loadOverview() }}
/>

{#if dragReflow}
  <div class="px-4 pt-2">
    <div class="flex items-center gap-3 rounded-lg border border-light-ui-3 dark:border-dark-ui-3
                bg-light-bg-2 dark:bg-dark-bg-2 px-3 py-2 text-sm">
      <span class="text-light-or dark:text-dark-or flex-shrink-0" aria-hidden="true">↹</span>
      <span class="flex-1 min-w-0 text-light-tx dark:text-dark-tx">
        Eine der Stunden ist bereits ausgeplant — soll der Assistent die Umverteilung übernehmen?
      </span>
      <a
        href={dragDeepLink(dragReflow)}
        class="flex-shrink-0 px-2.5 py-1 text-xs rounded-md bg-primary dark:bg-primary-dark
               text-on-fill font-medium hover:opacity-90 transition-opacity"
      >Umplanen (Assistent)</a>
      <button
        onclick={() => { dragReflow = null }}
        aria-label="Schließen"
        class="flex-shrink-0 text-light-tx-2 dark:text-dark-tx-2 hover:text-light-tx dark:hover:text-dark-tx"
      >✕</button>
    </div>
  </div>
{/if}

{#if umhaengen}
  <div class="px-4 pt-2">
    <div class="flex items-start gap-3 rounded-lg border border-light-ui-3 dark:border-dark-ui-3
                bg-light-bg-2 dark:bg-dark-bg-2 px-3 py-2 text-sm">
      <span class="text-light-or dark:text-dark-or flex-shrink-0" aria-hidden="true">⟳</span>
      <span class="flex-1 min-w-0 text-light-tx dark:text-dark-tx">
        {#each umhaengen.sätze as satz (satz)}
          <span class="block">{satz}</span>
        {/each}
      </span>
      {#if umhaengen.hatParkplatz}
        <a
          href={parkplatzDeepLink()}
          class="flex-shrink-0 px-2.5 py-1 text-xs rounded-md bg-primary dark:bg-primary-dark
                 text-on-fill font-medium hover:opacity-90 transition-opacity"
        >Beim Eingliedern helfen</a>
      {/if}
      <button
        onclick={() => { umhaengen = null }}
        aria-label="Schließen"
        class="flex-shrink-0 text-light-tx-2 dark:text-dark-tx-2 hover:text-light-tx dark:hover:text-dark-tx"
      >✕</button>
    </div>
  </div>
{/if}

<!-- Stunden ohne Termin (0.42.3): fest, nicht wegklickbar — wie der Parkplatz. Ohne diese
     Zeile wären Kopien in der Jahresübersicht unsichtbar. -->
{#if ansicht === JAHR && ohneTerminZahl}
  <div class="px-4 pt-2">
    <div class="flex items-center gap-3 rounded-lg border border-dashed border-light-ui-3 dark:border-dark-ui-3
                bg-light-bg-2 dark:bg-dark-bg-2 px-3 py-2 text-sm">
      <span class="flex-1 min-w-0 text-light-tx dark:text-dark-tx">
        {ohneTerminZahl === 1 ? '1 Stunde hat' : `${ohneTerminZahl} Stunden haben`} noch keinen Termin.
      </span>
      <a href={planerAnsichtPfad(gruppeFuerPfad, EINHEITEN)}
         class="knopf-zweit flex-shrink-0 px-2.5 py-1 text-xs rounded-md hover:bg-light-bg dark:hover:bg-dark-bg transition-colors"
      >In den Einheiten einplanen</a>
    </div>
  </div>
{/if}

{#if ansicht === JAHR}
<Parkplatz
  eintraege={parkplatz.items}
  ueberhang={parkplatz.ueberhang}
  onGeaendert={ladeParkplatz}
/>
{/if}

{#if reflowBanner}
  <div class="px-4 pt-2">
    <div class="flex items-center gap-3 rounded-lg border border-light-ui-3 dark:border-dark-ui-3
                bg-light-bg-2 dark:bg-dark-bg-2 px-3 py-2 text-sm">
      <span class="text-light-or dark:text-dark-or flex-shrink-0" aria-hidden="true">↪</span>
      <span class="flex-1 min-w-0 text-light-tx dark:text-dark-tx">
        Diese Stunde hatte geplante Inhalte. Sollen sie auf andere Stunden verschoben werden?
      </span>
      <a
        href={reflowDeepLink(reflowBanner)}
        class="flex-shrink-0 px-2.5 py-1 text-xs rounded-md bg-primary dark:bg-primary-dark
               text-on-fill font-medium hover:opacity-90 transition-opacity"
      >Inhalte verschieben (Assistent)</a>
      <button
        onclick={() => { reflowBanner = null }}
        aria-label="Schließen"
        class="flex-shrink-0 text-light-tx-2 dark:text-dark-tx-2 hover:text-light-tx dark:hover:text-dark-tx"
      >✕</button>
    </div>
  </div>
{/if}

<StundenplanHinweise
  hinweise={stundenplanHinweise}
  hrefFuer={hinweisLink}
  onErledigt={hinweisErledigt}
  onVerlegungDialog={(h) => { verlegungHinweis = h }}
/>

<!-- Ansage für Screenreader: eine Region, die immer da ist — erst mit dem Text eingefügt, ginge sie
     oft verloren, zumal der Fokus gerade aus dem Dialog zurückspringt. -->
<div class="sr-only" role="status">{lauf && lauf.groupId === groupId ? laufMeldung(lauf) : ''}</div>
{#if lauf && lauf.groupId === groupId}
  <div class="px-4 pt-2">
    <div class="flex items-center gap-3 rounded-lg border border-light-ui-3 dark:border-dark-ui-3
                bg-light-bg-2 dark:bg-dark-bg-2 px-3 py-2 text-sm">
      <span class="flex-1 min-w-0 text-light-tx dark:text-dark-tx">{laufMeldung(lauf)}</span>
      {#if !lauf.endgueltig}
      <button type="button" onclick={laufRueckgaengig} disabled={laufZurueck}
        class="knopf-zweit flex-shrink-0 px-2.5 py-1 text-xs rounded-md hover:bg-light-bg dark:hover:bg-dark-bg transition-colors disabled:opacity-50"
      >{laufZurueck ? 'Wird zurückgenommen …' : 'Rückgängig'}</button>
      {/if}
      <button onclick={() => { lauf = null; laufFehler = null }} aria-label="Schließen"
        class="flex-shrink-0 text-light-tx-2 dark:text-dark-tx-2 hover:text-light-tx dark:hover:text-dark-tx">✕</button>
    </div>
    {#if laufFehler}<div class="mt-2"><ErrorBanner message={laufFehler} /></div>{/if}
  </div>
{/if}

{#if patchError}
  <div class="px-4 pt-2">
    <ErrorBanner message={patchError} />
  </div>
{/if}

{#if swapToast}
  <div class="fixed bottom-6 left-1/2 -translate-x-1/2 z-50
              px-4 py-2 rounded-lg shadow-xl text-sm font-medium
              bg-light-tx dark:bg-dark-tx text-light-bg dark:text-dark-bg">
    Getauscht — Undo im Verlauf verfügbar
  </div>
{/if}

{#if ansicht === EINHEITEN}
  <!-- Einheitenansicht (0.42.3) -->
  <div class="flex-1 overflow-y-auto">
    <div class="max-w-7xl mx-auto px-6 py-6 space-y-4">
      <div class="flex items-center justify-between gap-3 flex-wrap">
        <nav class="text-sm text-light-tx-2 dark:text-dark-tx-2 flex items-center gap-1.5 flex-wrap">
          {#if einheitSchluessel}
            <a href={planerAnsichtPfad(gruppeFuerPfad, EINHEITEN)}
               class="hover:text-light-bl dark:hover:text-dark-bl">Alle Einheiten</a>
            <span>›</span>
            <span class="text-light-tx dark:text-dark-tx font-medium">
              {inhalt?.einheiten.find((e) => e.id === einheitSchluessel)?.titel
                ?? (einheitSchluessel === 'ohne' ? 'Stunden ohne Einheit' : '…')}
            </span>
          {:else}
            <span class="text-light-tx dark:text-dark-tx font-medium">Einheiten und Stunden</span>
          {/if}
        </nav>
        <ArchivAnsicht bind:ansicht={darstellung} />
      </div>
      {#if inhaltFehler}
        <ErrorBanner message={inhaltFehler} />
      {:else if !inhalt}
        <LoadingBanner message="Einheiten werden geladen …" />
      {:else}
        {#if ersetztEinheiten}
          <div class="mb-3"><WarningBanner message={ersetztEinheiten} /></div>
        {/if}
        <EinheitenAnsicht
          {inhalt}
          {absprachen}
          ansicht={darstellung}
          schluessel={einheitSchluessel}
          einheitPfad={(k) => planerAnsichtPfad(gruppeFuerPfad, EINHEITEN, k)}
          onKopiereEinheit={(e) => (kopieren = { art: 'einheit', quelle: { id: e.id, titel: e.titel } })}
          onKopiereStunde={(st, e) => (kopieren = {
            art: 'stunde', quelle: { id: st.id, titel: st.titel, einheitTitel: e?.id ? e.titel : '' },
          })}
          termine
          onLoeschen={loescheStunde}
          onEinplanen={(st, e) => (einplanStunde = { stunde: { id: st.id, titel: st.titel }, einheitId: e?.id ?? null })}
          leerText="Diese Gruppe hat noch keine Einheiten. Du legst sie in der Jahresübersicht an."
        />
      {/if}
    </div>
  </div>
{:else if ansicht === null}
  <div class="flex-1 flex items-center justify-center">
    <LoadingBanner message="Planung wird geladen …" />
  </div>
{:else if loading}
  <div class="flex-1 flex items-center justify-center">
    <LoadingBanner message="Jahresplanung wird geladen …" />
  </div>
{:else if error}
  <div class="p-6">
    <ErrorBanner message={error} />
  </div>
{:else if overview}
  {#if ersetztJahr}
    <div class="px-4 pt-3"><WarningBanner message={ersetztJahr} /></div>
  {/if}
  <VerlaufsplanSpur antwort={verlaufsplan} fachName={subject?.name ?? ''} bind:zu={spurZu} onUmschalten={spurUmschalten}
    onEinheiten={() => (einheitenDialog = true)} groupId={groupId} onWahl={(a) => (verlaufsplan = a)} />
  <!-- UE-Legende -->
  <UnitLegend
    units={overview.units}
    balance={overview.balance}
    onCreateUnit={() => { editUnit = null; showUnitDialog = true }}
    onCreateStunde={() => { zusatzFehler = null; zusatzDialog = true }}
    onEditUnit={openEditUnit}
    onCopyUnit={(unit) => (kopieren = { art: 'einheit', quelle: { id: unit.id, titel: unit.title } })}
    onSelectUnit={(unit) => plannerTable?.scrollToUnit(unit.id)}
  />

  <!-- Tabelle (scrollbar) -->
  <div class="flex-1 overflow-y-auto">
    <PlannerTable
      bind:this={plannerTable}
      {slots}
      units={overview.units}
      patterns={overview.patterns}
      ferien={overview.ferien}
      feiertage={overview.feiertage}
      unterrichtsfreie={overview.unterrichtsfreie_tage}
      halbjahreswechsel={overview.halbjahreswechsel}
      beginn={overview.beginn}
      ende={overview.ende}
      wochenThemen={themen}
      onPatchSlot={patchSlot}
      onSwapSlots={handleSwapSlots}
      onUnpark={einplanen}
      onEditLesson={handleEditLesson}
      onAusfallTag={ausfallEintragen}
      onAusfallZurueck={ausfallZurueck}
      onAusfallWeg={ausfallWegZeile}
      onVerlegen={verlegenEintragen}
      onReview={handleReview}
      onTeilen={teilen}
      onZusammenlegen={zusammenlegen}
    />
  </div>

  <!-- UP-6 Schritt 8: Überhang-Hinweisleiste (Deep-Link in den Verschiebe-Dialog) -->
  <ReflowAssistbar findings={overhang} {groupId} />
{/if}

<!-- Modals -->
<VerlaufsplanEinheitenDialog open={einheitenDialog} {groupId} onClose={() => (einheitenDialog = false)} onAngelegt={angelegt} />

<AusfallDialog
  open={!!ausfallDialog}
  modus={ausfallDialog?.modus ?? 'eintragen'}
  datum={ausfallDialog?.datum ?? null}
  gruppenname={group?.name ?? ''}
  onConfirm={ausfallBestaetigt}
  onClose={() => { ausfallDialog = null }}
  fokusZurueck={() => document.querySelector(`[data-slot="${ausfallZiel}"] [aria-label="Weitere Aktionen"]`)}
/>

<VerlegungDialog
  open={!!verlegung}
  ursprung={verlegung?.ursprung ?? null}
  fehler={verlegungFehler}
  onConfirm={verlegungBestaetigt}
  onClose={() => { verlegung = null }}
  fokusZurueck={() => document.querySelector(`[data-slot="${verlegungZiel}"] [aria-label="Weitere Aktionen"]`)}
/>

<ZusatzterminDialog
  open={zusatzDialog}
  gruppenname={group?.name ?? ''}
  fehler={zusatzFehler}
  onConfirm={zusatzBestaetigt}
  onClose={() => { zusatzDialog = false }}
/>

<VerlegungHinweisDialog
  open={!!verlegungHinweis}
  hinweis={verlegungHinweis}
  assistentHref={verlegungHinweis ? hinweisLink(verlegungHinweis) : null}
  onVerschieben={verlegungHinweisVerschieben}
  onGeprueft={verlegungHinweisGeprueft}
  onClose={() => { verlegungHinweis = null }}
/>

<KopierenDialog
  open={kopieren != null}
  art={kopieren?.art ?? 'einheit'}
  quelle={kopieren?.quelle ?? null}
  fachId={group?.subject_id ?? null}
  onClose={() => (kopieren = null)}
  onKopiert={einheitKopiert}
/>

<LoeschenDialog
  open={loeschStunde != null}
  stunde={loeschStunde}
  onLoeschen={loeschenBestaetigt}
  onClose={() => (loeschStunde = null)}
/>

<EinplanenDialog
  open={einplanStunde != null}
  {groupId}
  stunde={einplanStunde?.stunde ?? null}
  einheitId={einplanStunde?.einheitId ?? null}
  onClose={() => (einplanStunde = null)}
  onEingeplant={eingeplant}
/>

<UnitDialog
  open={showUnitDialog}
  {groupId}
  unit={editUnit}
  onCreated={onUnitCreated}
  onUpdated={onUnitUpdated}
  onDeleted={onUnitDeleted}
  onClose={closeUnitDialog}
/>

<PatternEditor
  open={showPatternEditor}
  startHalbjahr={musterHalbjahr}
  {groupId}
  patterns={overview?.patterns ?? []}
  schuljahr={overview?.schuljahr ?? ''}
  onSaved={onPatternSaved}
  onGenerated={onSlotsGenerated}
  onClose={() => { showPatternEditor = false }}
/>

<!-- Undo-Panel (Seitenpanel) -->
{#if showUndoPanel}
  <button
    aria-label="Panel schließen"
    class="fixed inset-0 z-40 bg-black/30 w-full h-full cursor-default"
    onclick={() => { showUndoPanel = false }}
  ></button>
  <aside class="fixed right-0 top-0 bottom-0 z-50 w-80 bg-light-bg dark:bg-dark-bg border-l border-light-ui-3 dark:border-dark-ui-3 shadow-2xl flex flex-col">
    <div class="flex items-center justify-between px-5 py-4 border-b border-light-ui-3 dark:border-dark-ui-3">
      <h2 class="text-sm font-semibold text-light-tx dark:text-dark-tx">Planungsverlauf</h2>
      <button
        onclick={() => { showUndoPanel = false }}
        aria-label="Panel schließen"
        class="p-1 rounded hover:bg-light-bg-2 dark:hover:bg-dark-bg-2 text-light-tx-2 dark:text-dark-tx-2 transition-colors"
      >
        <svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 24 24"
             fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
          <line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/>
        </svg>
      </button>
    </div>

    <div class="flex-1 overflow-y-auto py-2">
      {#if snapshotsLoading}
        <div class="px-5 py-4 text-sm text-light-tx-2 dark:text-dark-tx-2">Wird geladen …</div>
      {:else if !snapshots.length}
        <div class="px-5 py-4 text-sm text-light-tx-2 dark:text-dark-tx-2 italic">Noch kein Verlauf vorhanden.</div>
      {:else}
        {#each snapshots as snap (snap.id)}
          <div class="px-4 py-3 border-b border-light-ui-3 dark:border-dark-ui-3 last:border-0">
            <div class="flex items-start justify-between gap-2">
              <div class="min-w-0">
                <div class="text-xs font-medium text-light-tx dark:text-dark-tx">
                  {SNAPSHOT_REASON_LABELS[snap.reason] ?? snap.reason}
                  {#if snap.label}
                    <span class="font-normal text-light-tx-2 dark:text-dark-tx-2"> – {snap.label}</span>
                  {/if}
                </div>
                <div class="text-xs text-light-tx-2 dark:text-dark-tx-2 mt-0.5">
                  {new Date(snap.created_at).toLocaleString('de-DE', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' })}
                </div>
              </div>
              <button
                onclick={() => { wiederherstellenFrage = snap }}
                disabled={restoringId === snap.id}
                class="knopf-zweit flex-shrink-0 px-2.5 py-1 text-xs rounded-md font-medium bg-light-bg-2 dark:bg-dark-bg-2 hover:bg-light-ui-2 dark:hover:bg-dark-ui-2 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
              >
                {restoringId === snap.id ? '…' : 'Wiederherstellen'}
              </button>
            </div>
          </div>
        {/each}
      {/if}
    </div>
  </aside>
{/if}

<Dialog
  open={!!wiederherstellenFrage}
  onClose={() => { wiederherstellenFrage = null }}
  titelId="wiederherstellen-titel"
  breite="max-w-md"
>
  {#if wiederherstellenFrage}
    <h2 id="wiederherstellen-titel" class="text-base font-semibold text-light-tx dark:text-dark-tx mb-2">
      Planung wiederherstellen?
    </h2>
    <p class="text-sm text-light-tx dark:text-dark-tx mb-2">
      Die ganze Planung wird auf den Stand vom {snapshotZeit(wiederherstellenFrage)} gesetzt —
      auch alle späteren Änderungen werden zurückgenommen.
    </p>
    <p class="text-sm text-light-tx-2 dark:text-dark-tx-2 mb-4">
      Den jetzigen Stand sichert der Verlauf als „Wiederherstellung“; damit kommst du zurück.
    </p>
    <div class="flex justify-end gap-3">
      <button
        onclick={() => { wiederherstellenFrage = null }}
        class="px-4 py-2 text-sm rounded-lg text-light-tx-2 dark:text-dark-tx-2
               hover:bg-light-bg-2 dark:hover:bg-dark-bg-2 transition-colors"
      >Abbrechen</button>
      <button
        onclick={() => { const id = wiederherstellenFrage.id; wiederherstellenFrage = null; restoreFrom(id) }}
        class="px-4 py-2 text-sm rounded-lg font-medium bg-primary dark:bg-primary-dark text-on-fill
               hover:bg-primary/90 dark:hover:bg-primary-dark/90 transition-colors"
      >Wiederherstellen</button>
    </div>
  {/if}
</Dialog>

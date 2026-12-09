<script>
  import { dauerZusatz } from '$lib/phasendauer.js'
  import { neuerChatPfad } from '$lib/chatziel.js'
  import { archivPfad, datumKurz } from '$lib/planung_archiv.js'
  import { einheitKnopfZeigen, terminKurz, terminTitel } from '$lib/termin_nav.js'
  import { passendeAssistenten } from '$lib/assistentenwahl.js'
  import { mitVerworfen } from '$lib/begriffe_der_stunde.js'
  import { user } from '$lib/stores/user.js'
  import { myTeachingGroups } from '$lib/stores/myGroups.js'
  import { goto } from '$app/navigation'
  import { page } from '$app/stores'
  import {
    getLesson,
    patchLesson,
    deleteLesson,
    begriffeVorschlagen,
    exportLesson,
    createReview,
    deleteReview,
    getAssistants,
    legeEigenenStundenassistentenAn,
    createLessonForSlot,
  } from '$lib/api.js'
  import {
    dateLabel,
    weekdayLabel,
    ueColorIndex,
    mitPhasenKennungen,
    nachbereitungsVorbelegung,
  } from '$lib/planner.js'
  import ErrorBanner from '$lib/components/ErrorBanner.svelte'
  import InfoBanner from '$lib/components/InfoBanner.svelte'
  import { geaendertText } from '$lib/geaendert_ueber.js'
  import WarningBanner from '$lib/components/WarningBanner.svelte'
  import { ersetztHinweis } from '$lib/curriculum.js'
  import LoadingBanner from '$lib/components/LoadingBanner.svelte'
  import CompetenceBar from '$lib/components/planner/CompetenceBar.svelte'
  import NodeTypeIcon from '$lib/components/NodeTypeIcon.svelte'
  import PhaseTable from '$lib/components/planner/PhaseTable.svelte'
  import AssistentenKnopf from '$lib/components/AssistentenKnopf.svelte'
  import KopierenDialog from '$lib/components/planner/KopierenDialog.svelte'
  import EinplanenDialog from '$lib/components/planner/EinplanenDialog.svelte'
  import LoeschenDialog from '$lib/components/planner/LoeschenDialog.svelte'
  import { Trash2 } from '@lucide/svelte'

  const { data } = $props()
  const nodeId = $derived(data.nodeId)
  const slug = $derived(data.slug)
  const groupId = $derived(data.groupId)
  // Bei eingeklappter Sidebar sagte nichts auf der Seite, zu welcher Gruppe der Entwurf
  // gehört (Jan, 16.10.2026). Dieselbe Quelle wie die Jahresübersicht; im Archiv-Fall
  // (keine Mitgliedschaft mehr) fehlt die Gruppe dort — dann bleibt die Zeile, wie sie war.
  const gruppe = $derived($myTeachingGroups.find(g => g.id === groupId) ?? null)


  let lesson = $state(null)
  let loading = $state(true)
  let error = $state(null)
  let saveError = $state(null)
  // Gelesen über das Eigentum statt über die Mitgliedschaft — der Archiv-Fall.
  // Das Backend sagt es (`darf_bearbeiten`); die Oberfläche rät es nicht.
  const nurLesen = $derived(lesson ? lesson.darf_bearbeiten === false : false)
  let saving = $state(false)

  // Lokale Arbeitskopie der Phasen + refs
  let phasen = $state([])
  let refs = $state([])
  let stundenziel = $state('')
  let titel = $state('')

  // Begriffe aus den Phasentexten (0.18): der abgelegte Vorschlag, die verworfenen Begriffe
  // und der Entwurf, zu dem der Vorschlag gehört. Ändert sich der Entwurf danach, ist der
  // Vorschlag veraltet — die Seite sieht das selbst, ohne neu zu laden.
  let vorschlag = $state(null)
  let verworfen = $state([])
  let vorschlagStand = $state('')
  let vorschlagLaedt = $state(false)
  let vorschlagFehler = $state(null)
  const entwurfStand = () => JSON.stringify([titel, stundenziel, phasen])
  const vorschlagVeraltet = $derived(
    !!vorschlag && (vorschlag.aktuell === false || entwurfStand() !== vorschlagStand),
  )

  // Nachbereiten-Modus
  let reviewMode = $state(false)
  let reviewStatus = $state({})   // phase_id → 'erledigt'|'offen'|'gestrichen'
  let reviewReflexion = $state('')
  let reviewRefsOffen = $state([]) // node_id UUIDs der betroffenen Refs
  let reviewStep = $state('phases') // 'phases' | 'refs' | 'done'
  let reviewResult = $state(null)
  let reviewError = $state(null)
  let reviewLoading = $state(false)

  // Debounce-Timer für Auto-Save
  let saveTimer = null

  async function load_() {
    loading = true
    error = null
    try {
      lesson = await getLesson(nodeId)
      phasen = mitPhasenKennungen(lesson.phasen)
      refs = lesson.refs ?? []
      stundenziel = lesson.stundenziel ?? ''
      titel = lesson.titel
      vorschlag = lesson.begriffe_vorschlag ?? null
      verworfen = lesson.refs_dismissed ?? []
      vorschlagStand = entwurfStand()
    } catch (e) {
      error = e.message
    } finally {
      loading = false
    }
  }

  // Die Assistenten, die diese Person benutzen darf — gewählt wird daraus (Plan F7).
  let assistenten = $state([])
  $effect(() => {
    getAssistants().then((d) => { assistenten = d.items ?? [] }).catch(() => {})
  })
  const stundenAssistenten = $derived(
    passendeAssistenten(assistenten, 'lesson_planning', {
      pseudonym: $user?.pseudonym ?? null,
      fachId: lesson?.subject_id ?? null,
    }),
  )

  $effect(() => {
    if (nodeId) {
      load_().then(() => {
        if ($page.url.searchParams.get('review') === '1') {
          startReview()
        }
      })
    }
  })

  function scheduleSave() {
    clearTimeout(saveTimer)
    saveTimer = setTimeout(doSave, 1200)
  }

  async function doSave() {
    if (!lesson) return
    // Doppelt gesichert: Der Lesezustand bietet keine Eingaben an, aber ein
    // Zeitgeber aus der Zeit davor liefe sonst noch einmal ins 403.
    if (nurLesen) return
    saving = true
    saveError = null
    try {
      await patchLesson(nodeId, {
        titel,
        stundenziel: stundenziel || null,
        phasen: phasen.map(p => ({
          id: p.id,
          name: p.name,
          dauer_min: p.dauer_min,
          beschreibung: p.beschreibung,
          prio: p.prio ?? 'kern',
          sozialform: p.sozialform ?? null,
          methode: p.methode ?? null,
          material: p.material ?? [],
        })),
        refs,
        refs_dismissed: verworfen,
      })
      // Gespeichert: Die Marke „über KI-Programm geändert“ entfernt das Backend (0.75, BC).
      if (lesson.geaendert_ueber) lesson = { ...lesson, geaendert_ueber: null }
    } catch (e) {
      saveError = e.message
    } finally {
      saving = false
    }
  }

  function onPhasenChange(newPhasen) {
    phasen = newPhasen
    scheduleSave()
  }

  function onRefsChange(newRefs) {
    refs = newRefs
    scheduleSave()
  }

  function onVerwerfen(nodeId) {
    verworfen = mitVerworfen(verworfen, nodeId)
    scheduleSave()
  }

  async function onVorschlagen(erzwingen) {
    // Erst speichern: Der Server schlägt aus dem gespeicherten Entwurf vor.
    clearTimeout(saveTimer)
    await doSave()
    vorschlagLaedt = true
    vorschlagFehler = null
    try {
      const antwort = await begriffeVorschlagen(nodeId, erzwingen)
      if (antwort.vorschlag) {
        vorschlag = antwort.vorschlag
        vorschlagStand = entwurfStand()
      }
      vorschlagFehler = antwort.fehler ?? null
    } catch (e) {
      vorschlagFehler = e.message
    } finally {
      vorschlagLaedt = false
    }
  }


  // ── Export ───────────────────────────────────────────────────────────────────
  async function download(format) {
    try {
      const blob = await exportLesson(nodeId, format)
      const ext = format
      const a = document.createElement('a')
      a.href = URL.createObjectURL(blob)
      a.download = `stundenentwurf.${ext}`
      a.click()
      URL.revokeObjectURL(a.href)
    } catch (e) {
      saveError = e.message
    }
  }

  async function copyMd() {
    try {
      const blob = await exportLesson(nodeId, 'md')
      const text = await blob.text()
      await navigator.clipboard.writeText(text)
    } catch (e) {
      saveError = e.message
    }
  }

  // ── Assistent öffnen ─────────────────────────────────────────────────────────
  // Mit Stundenbezug (0.15): Der Assistent weiß, um welche Stunde es geht. Ohne
  // passenden Assistenten (`null`) öffnet der Chat trotzdem — und sagt, dass keiner da ist.
  function openAssistant(assistent) {
    goto(neuerChatPfad({
      subjectId: lesson?.subject_id, groupId, stundeId: nodeId, assistantId: assistent?.id,
    }))
  }

  // Eigener Stundenassistent (Plan Schritt 7): eine Kopie des schulweiten mit dem Fach dieser
  // Stunde, danach der Editor.
  let legtAn = $state(false)
  let anlegenFehler = $state(null)
  async function eigenenAnlegen() {
    legtAn = true
    anlegenFehler = null
    try {
      const assistent = await legeEigenenStundenassistentenAn({ subjectId: lesson?.subject_id ?? null })
      goto(`/assistants/my/${assistent.id}`)
    } catch (e) {
      anlegenFehler = e.message
    } finally {
      legtAn = false
    }
  }

  // ── Verschiebe-Dialog bei offenen Phasen (UP-6 Schritt 5) ────────────────────
  function openReflowDialog() {
    const offen = (reviewResult?.open_phases ?? []).join(', ')
    const p = `In der Stunde „${titel}" sind Phasen offen geblieben (${offen}). `
      + `Bitte hilf mir, die offenen Inhalte auf die Folgestunde zu übertragen.`
    goto(neuerChatPfad({ groupId, faehigkeit: 'planning', frage: p }))
  }

  // ── Material-Erzeugung (✦ Szenario 6) ───────────────────────────────────────
  // Derselbe Stundenassistent wie der Knopf oben, mit Bezug (Plan F7) — bis 0.14 die
  // Jahresplanung, die von der Stunde nichts wusste.
  function openMaterialCreate(phase) {
    goto(neuerChatPfad({
      subjectId: lesson?.subject_id,
      groupId,
      stundeId: nodeId,
      assistantId: stundenAssistenten[0]?.id,
      frage: `Erstelle Material für Phase "${phase.name}"${dauerZusatz(phase.dauer_min)} im Stundenentwurf "${titel}".`,
    }))
  }

  // ── Slot-Label ───────────────────────────────────────────────────────────────
  const slotLabel = $derived(() => {
    if (!lesson?.slot) return ''
    const s = lesson.slot
    const wd = weekdayLabel(s.date)
    const dl = dateLabel(s.date)
    const pl = s.start_period
      ? (s.periods >= 2 ? `${s.start_period}.–${s.start_period + 1}. Std (${s.verfuegbare_min}′)` : `${s.start_period}. Std (45′)`)
      : `${s.periods} Std (${s.verfuegbare_min}′)`
    return `${wd} ${dl} · ${pl}`
  })

  const plannerBase = $derived(`/subjects/${slug}/groups/${groupId}/planner`)
  // Im Lesezustand liegt die Stunde im Archiv (0.42): Zurück führt dorthin, nicht in einen
  // Planer, den man nicht (mehr) ändern darf — oder gar nicht öffnen kann.
  const uebersicht = $derived(nurLesen ? archivPfad(groupId) : plannerBase)

  // ── Kopieren und Notiz aus der Vorlage (0.42) ──────────────────────────────────

  let kopierenOffen = $state(false)
  // Einplanen (0.42.3): eine Stunde ohne Termin, etwa eine Kopie, auf einen freien Termin legen.
  let einplanenOffen = $state(false)
  let loeschenOffen = $state(false)

  // Löschen (0.42.4): endgültig, mit Rückfrage. Danach in die Einheitenansicht, zur Einheit der Stunde.
  async function loeschen() {
    clearTimeout(saveTimer)   // kein Autospeichern auf einen gelöschten Entwurf
    await deleteLesson(nodeId)
    const params = new URLSearchParams({ ansicht: 'einheiten' })
    if (lesson.ue?.id) params.set('einheit', lesson.ue.id)
    goto(`${plannerBase}?${params}`)
  }

  // Nur Termin und Navigation auffrischen — der Editor bleibt, wie er ist (ungespeicherte Eingaben).
  async function eingeplant() {
    try {
      const frisch = await getLesson(nodeId)
      lesson = { ...lesson, slot: frisch.slot, nav: frisch.nav, termine: frisch.termine }
    } catch {
      // Eingeplant ist es trotzdem; die Anzeige holt es beim nächsten Laden nach.
    }
  }
  let notizFehler = $state(null)

  // Termin ohne Entwurf (F4 b): anlegen und hineinspringen. Mittelklick und neuer Tab gehen den
  // `href`-Weg in die Jahresübersicht.
  let terminFehler = $state(null)
  let terminLegtAn = $state(false)
  async function zumTermin(e, t) {
    if (t.stunde_node_id || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey) return
    e.preventDefault()
    if (terminLegtAn) return
    terminLegtAn = true
    terminFehler = null
    try {
      const neu = await createLessonForSlot(t.slot_id)
      await goto(`${plannerBase}/lessons/${neu.id}`)
    } catch (err) {
      terminFehler = err.message ?? 'Der Entwurf konnte nicht angelegt werden.'
    } finally {
      terminLegtAn = false
    }
  }

  // Die Nachbereitungsnotiz der Vorlage (S1): nur ein Hinweis, keine Nachbereitung dieser Stunde.
  async function notizEntfernen() {
    notizFehler = null
    try {
      await patchLesson(nodeId, { notiz_aus_vorlage_entfernen: true })
      lesson = { ...lesson, notiz_aus_vorlage: null }
    } catch (e) {
      notizFehler = e.message
    }
  }

  // Einheitliche Button-Höhe für die Kopf-Aktionen; Export-Buttons sind kleiner (eigene Zeile).
  const navBtn =
    'knopf-zweit h-8 inline-flex items-center gap-1 px-3 text-sm rounded-md ' +
    'hover:bg-light-bg-2 dark:hover:bg-dark-bg-2 ' +
    'hover:text-light-bl dark:hover:text-dark-bl transition-colors'
  const exportBtn =
    'h-7 inline-flex items-center gap-1 px-2 text-xs rounded border border-light-ui-3 dark:border-dark-ui-3 ' +
    'text-light-tx-2 dark:text-dark-tx-2 hover:bg-light-bg-2 dark:hover:bg-dark-bg-2 transition-colors'

  // ── Nachbereiten ─────────────────────────────────────────────────────────────

  function startReview() {
    // Gespeicherte Stati bleiben stehen, sonst 'erledigt'
    reviewStatus = nachbereitungsVorbelegung(phasen)
    reviewReflexion = ''
    reviewRefsOffen = []
    reviewStep = 'phases'
    reviewResult = null
    reviewError = null
    reviewMode = true
  }

  function cancelReview() {
    reviewMode = false
    reviewStep = 'phases'
  }

  function proceedToRefs() {
    const hasOpenPhases = Object.values(reviewStatus).some(s => s !== 'erledigt')
    if (hasOpenPhases) {
      reviewStep = 'refs'
    } else {
      submitReview()
    }
  }

  async function submitReview() {
    if (!lesson?.slot) return
    reviewLoading = true
    reviewError = null
    try {
      const result = await createReview(lesson.slot.id, {
        phasen_status: reviewStatus,
        reflexion: reviewReflexion || null,
        refs_offen: reviewRefsOffen,
      })
      reviewResult = result
      reviewStep = 'done'
      // Stunde neu laden um aktualisierten Status zu haben
      await load_()
    } catch (e) {
      reviewError = e.message
    } finally {
      reviewLoading = false
    }
  }

  async function undoReview() {
    if (!lesson?.slot) return
    reviewLoading = true
    reviewError = null
    try {
      await deleteReview(lesson.slot.id)
      reviewMode = false
      reviewStep = 'phases'
      reviewResult = null
      await load_()
    } catch (e) {
      reviewError = e.message
    } finally {
      reviewLoading = false
    }
  }

  const isReviewed = $derived(!!lesson?.slot?.nachbereitet_at)
  const isAutoReviewed = $derived(!!lesson?.slot?.nachbereitet_auto)
</script>

{#if loading}
  <div class="p-6"><LoadingBanner message="Stundenentwurf wird geladen …" /></div>
{:else if error}
  <div class="p-6"><ErrorBanner message={error} /></div>
{:else if lesson}
  <div class="flex flex-col h-full">

    <!-- Kopf -->
    <div class="flex-shrink-0 border-b border-light-ui-3 dark:border-dark-ui-3 px-4 py-3 bg-light-bg dark:bg-dark-bg">
      <!-- Breadcrumb -->
      <nav class="text-xs text-light-tx-2 dark:text-dark-tx-2 mb-2 flex items-center gap-1.5 flex-wrap">
        {#if nurLesen}
          <a href={archivPfad()} class="hover:text-light-bl dark:hover:text-dark-bl">Archiv</a>
          <span>›</span>
          <a href={uebersicht} class="font-medium text-light-tx dark:text-dark-tx hover:text-light-bl dark:hover:text-dark-bl">{gruppe?.name ?? 'Gruppe'}</a>
        {:else}
          {#if gruppe}
            <a href="/subjects/{slug}/groups/{groupId}" class="font-medium text-light-tx dark:text-dark-tx hover:text-light-bl dark:hover:text-dark-bl">{gruppe.name}</a>
            <span>›</span>
          {/if}
          <a href={plannerBase} class="hover:text-light-bl dark:hover:text-dark-bl">Jahresübersicht</a>
        {/if}
        {#if lesson.ue}
          <span>›</span>
          <span>{lesson.ue.titel}</span>
        {/if}
        <span>›</span>
        <span>Stunde {lesson.nav.position} von {lesson.nav.total}</span>
      </nav>
      {#if lesson.ue?.kapitel_ersetzt && !nurLesen}
        <div class="mb-2"><WarningBanner message={ersetztHinweis([lesson.ue.titel])} /></div>
      {/if}

      <!-- Titel + Slot-Info. Der Titel hat eine Mindestbreite: Reicht der Platz neben der
           Knopfleiste nicht, rutscht sie in die nächste Zeile — sonst drückte sie den Titel auf
           null zusammen (Fund der Bildschirmfotos, 09.12.2026: „Metalle re…“). -->
      <div class="flex items-start gap-3 flex-wrap">
        <div class="flex-1 min-w-[20rem]">
          <!-- UE-Flag -->
          {#if lesson.ue}
            <div class="flex items-center gap-1.5 mb-1">
              <span class="w-3 h-3 rounded-full flex-shrink-0"
                    style="background-color: {ueColorIndex(lesson.ue.farbe)}"></span>
              <span class="text-xs text-light-tx-2 dark:text-dark-tx-2">{lesson.ue.titel}</span>
            </div>
          {/if}

          <!-- Titel (editable, außer im Lesezustand) -->
          <input
            type="text"
            bind:value={titel}
            onchange={scheduleSave}
            readonly={nurLesen}
            class="text-xl font-bold text-light-tx dark:text-dark-tx bg-transparent
                   border-b border-transparent focus:border-primary dark:focus:border-primary-dark
                   outline-none w-full"
          />

          {#if lesson.slot}
            <span class="text-sm text-light-tx-2 dark:text-dark-tx-2 mt-0.5">
              · {slotLabel()}
            </span>
          {/if}
        </div>

        <!-- Aktionen: Hauptzeile (Navigation · Assistent · Nachbereiten), Export darunter -->
        <div class="flex flex-col items-end gap-2 flex-shrink-0">
          <!-- Hauptaktionen -->
          <div class="flex items-center gap-1.5 flex-wrap justify-end">
            <!-- Navigationsblock: Termine der Gruppe · Stunden der Einheit · Übersicht (0.48, F4–F6).
                 Ein Termin ohne Entwurf ist ein Link in die Jahresübersicht; der Klick legt den
                 Entwurf an und springt hinein (wie `TagesKachel`). -->
            <div class="flex items-center gap-1">
              {#if lesson.termine?.vorher}
                {@const t = lesson.termine.vorher}
                <a href={t.stunde_node_id ? `${plannerBase}/lessons/${t.stunde_node_id}` : plannerBase}
                   onclick={(e) => zumTermin(e, t)} class={navBtn} title={terminTitel(t, 'vorher')}>
                  ← {t.stunde_node_id ? '' : '＋ '}{terminKurz(t)}
                </a>
              {/if}
              {#if lesson.termine?.nachher}
                {@const t = lesson.termine.nachher}
                <a href={t.stunde_node_id ? `${plannerBase}/lessons/${t.stunde_node_id}` : plannerBase}
                   onclick={(e) => zumTermin(e, t)} class={navBtn} title={terminTitel(t, 'nachher')}>
                  {t.stunde_node_id ? '' : '＋ '}{terminKurz(t)} →
                </a>
              {/if}
              {#if einheitKnopfZeigen(lesson.nav.prev_node_id, lesson.termine?.vorher)}
                <a href="{plannerBase}/lessons/{lesson.nav.prev_node_id}" class={navBtn}
                   title="Vorige Stunde dieser Einheit">
                  ← Stunde {lesson.nav.position - 1}
                </a>
              {/if}
              {#if einheitKnopfZeigen(lesson.nav.next_node_id, lesson.termine?.nachher)}
                <a href="{plannerBase}/lessons/{lesson.nav.next_node_id}" class={navBtn}
                   title="Nächste Stunde dieser Einheit">
                  Stunde {lesson.nav.position + 1} →
                </a>
              {/if}
              {#if terminFehler}
                <span class="text-xs text-light-re dark:text-dark-re">{terminFehler}</span>
              {/if}
              <a href={uebersicht} class={navBtn} title={nurLesen ? 'Zurück ins Archiv' : 'Zur Jahresübersicht'}>
                ↩︎ {nurLesen ? 'Archiv' : 'Übersicht'}
              </a>
            </div>

            {#if !lesson.slot && !nurLesen}
              <button type="button" onclick={() => (einplanenOffen = true)} class={navBtn}
                      title="Diese Stunde hat noch keinen Termin — auf einen freien legen">
                📅 Einplanen
              </button>
            {/if}

            {#if lesson.darf_loeschen}
              <button type="button" onclick={() => (loeschenOffen = true)} class="{navBtn} hover:text-light-re dark:hover:text-dark-re"
                      title="Diesen Stundenentwurf endgültig löschen">
                <Trash2 class="w-3.5 h-3.5" /> Löschen
              </button>
            {/if}

            <!-- Kopieren — auch im Lesezustand: Aus dem Archiv kopieren ist der Hauptfall (F11). -->
            <button type="button" onclick={() => (kopierenOffen = true)} class={navBtn}
                    title="Als Vorlage in eine Gruppe desselben Fachs kopieren">
              ⧉ Kopieren
            </button>

            <!-- Assistent — im Lesemodus nicht: Einen Bezug setzt nur, wer die Stunde
                 bearbeiten darf (sonst 403 beim ersten Senden). -->
            {#if !nurLesen}
              <!-- Ohne Kandidaten gibt es auch keine Vorlage zum Kopieren. -->
              <AssistentenKnopf
                kandidaten={stundenAssistenten}
                onwaehle={openAssistant}
                onanlegen={stundenAssistenten.length ? eigenenAnlegen : null}
                beschaeftigt={legtAn}
              />
            {/if}

            <!-- Nachbereiten -->
            {#if isReviewed}
              <span class="h-8 inline-flex items-center px-2 text-xs rounded-md border
                           {isAutoReviewed
                             ? 'border-light-ui-3 dark:border-dark-ui-3 text-light-tx-2 dark:text-dark-tx-2'
                             : 'border-light-gr-2 dark:border-dark-gr text-light-gr dark:text-dark-gr'}">
                {isAutoReviewed ? '✓ auto' : '✓ nachbereitet'}
              </span>
              <button
                onclick={undoReview}
                disabled={reviewLoading}
                class={navBtn}
                title="Nachbereitung rückgängig machen"
              >↩︎ Rückgängig</button>
            {:else if !reviewMode}
              <button
                onclick={startReview}
                class="h-8 inline-flex items-center gap-1 px-3 text-sm rounded-md border
                       border-light-gr-2 dark:border-dark-gr text-light-gr dark:text-dark-gr
                       hover:bg-light-gr-bg dark:hover:bg-dark-gr-bg/20 transition-colors font-medium"
              >
                ☑︎ Nachbereiten
              </button>
            {/if}
          </div>

          <!-- Export-Zeile -->
          <div class="flex items-center gap-1">
            <button onclick={() => download('md')} class={exportBtn}>MD</button>
            <button onclick={copyMd} class={exportBtn}
                    title="Als Markdown in Zwischenablage kopieren (Obsidian)"
                    aria-label="Markdown in Zwischenablage kopieren">
              <svg xmlns="http://www.w3.org/2000/svg" width="13" height="13" viewBox="0 0 24 24"
                   fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"
                   stroke-linejoin="round" aria-hidden="true">
                <rect x="9" y="9" width="13" height="13" rx="2" ry="2"/>
                <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>
              </svg>
            </button>
            <button onclick={() => download('pdf')} class={exportBtn}>PDF</button>
            <button onclick={() => download('docx')} class={exportBtn}>DOCX</button>
            <button onclick={() => download('odt')} class={exportBtn}>ODT</button>
          </div>
        </div>
      </div>

      <!-- Stundenziel -->
      <div class="mt-2">
        <input
          type="text"
          bind:value={stundenziel}
          onchange={scheduleSave}
          readonly={nurLesen}
          placeholder="Stundenziel eingeben …"
          class="w-full text-sm text-light-tx dark:text-dark-tx bg-transparent
                 border-b border-transparent focus:border-primary dark:focus:border-primary-dark
                 outline-none placeholder:text-light-tx-2 dark:placeholder:text-dark-tx-2 placeholder:italic"
        />
      </div>

      {#if nurLesen}
        <p class="text-xs text-light-tx-2 dark:text-dark-tx-2 mt-2">
          Diese Stunde liegt im Archiv. Sie lässt sich lesen, aber nicht mehr ändern.
        </p>
      {/if}
      {#if saveError}
        <p class="text-xs text-light-re dark:text-dark-re mt-1">{saveError}</p>
      {/if}
      {#if anlegenFehler}
        <p class="text-xs text-light-re dark:text-dark-re mt-1">{anlegenFehler}</p>
      {/if}
      {#if saving}
        <p class="text-xs text-light-tx-2 dark:text-dark-tx-2 mt-1">Speichern …</p>
      {/if}
    </div>

    <!-- Inhalt (scrollbar) -->
    <div class="flex-1 overflow-y-auto px-4 py-4 space-y-6">

      <!-- Kompetenz-Leiste -->
      <section>
        <h2 class="text-sm font-semibold text-light-tx dark:text-dark-tx mb-2">Kompetenzen und Fachbegriffe</h2>
        <CompetenceBar
          {refs}
          subjectId={lesson.subject_id}
          grade={lesson.grade}
          readonly={nurLesen}
          onChange={onRefsChange}
          {vorschlag}
          {verworfen}
          veraltet={vorschlagVeraltet}
          vorschlagMoeglich={lesson.begriffe_vorschlagen}
          {vorschlagLaedt}
          {vorschlagFehler}
          {onVerwerfen}
          {onVorschlagen}
        />
      </section>

      <!-- Über ein KI-Programm geändert (0.75, BC F3) -->
      {#if lesson.geaendert_ueber}
        <section data-abschnitt="geaendert-ueber">
          <InfoBanner message={geaendertText(lesson.geaendert_ueber)} />
        </section>
      {/if}

      <!-- Notiz aus der Vorlage (0.42, S1) -->
      {#if lesson.notiz_aus_vorlage?.text}
        <section class="rounded-lg border border-light-ui-3 dark:border-dark-ui-3 bg-light-bg-2 dark:bg-dark-bg-2 px-4 py-3">
          <div class="flex items-start justify-between gap-3">
            <div class="min-w-0">
              <h2 class="text-sm font-semibold text-light-tx dark:text-dark-tx">
                Notiz aus der Vorlage{#if lesson.notiz_aus_vorlage.datum}
                  <span class="font-normal text-light-tx-2 dark:text-dark-tx-2">
                    · Stunde vom {datumKurz(lesson.notiz_aus_vorlage.datum)}</span>{/if}
              </h2>
              <p class="mt-1 text-sm text-light-tx-2 dark:text-dark-tx-2 whitespace-pre-wrap">{lesson.notiz_aus_vorlage.text}</p>
            </div>
            {#if !nurLesen}
              <button type="button" onclick={notizEntfernen}
                      class="flex-shrink-0 text-xs text-light-tx-2 dark:text-dark-tx-2 hover:text-light-re dark:hover:text-dark-re">
                Entfernen
              </button>
            {/if}
          </div>
          {#if notizFehler}
            <p class="mt-1 text-xs text-light-re dark:text-dark-re">{notizFehler}</p>
          {/if}
        </section>
      {/if}

      <!-- Phasen-Tabelle -->
      <section>
        <div class="flex items-center justify-between mb-2">
          <h2 class="text-sm font-semibold text-light-tx dark:text-dark-tx">Verlaufsplan</h2>
          {#if reviewMode && reviewStep === 'phases'}
            <span class="text-xs text-light-gr dark:text-dark-gr font-medium">
              Nachbereiten: Status pro Phase setzen
            </span>
          {/if}
        </div>
        {#if nurLesen}
          <!-- Statisch statt halb deaktiviert: Ein Editor, dessen Eingaben
               verworfen werden, ist schlimmer als gar keiner. -->
          <div class="rounded-lg border border-light-ui-3 dark:border-dark-ui-3">
            {#each phasen as phase (phase.id)}
              <div class="flex gap-3 px-4 py-3 border-b last:border-b-0
                          border-light-ui-2 dark:border-dark-ui-2">
                <span class="w-16 shrink-0 text-xs text-light-tx-2 dark:text-dark-tx-2">
                  {phase.dauer_min ? `${phase.dauer_min} min` : ''}
                </span>
                <div class="flex-1 min-w-0">
                  <p class="text-sm font-medium text-light-tx dark:text-dark-tx">
                    {phase.name || 'Ohne Titel'}
                  </p>
                  {#if phase.beschreibung}
                    <p class="text-sm text-light-tx-2 dark:text-dark-tx-2 whitespace-pre-wrap">
                      {phase.beschreibung}
                    </p>
                  {/if}
                  {#if phase.sozialform || phase.methode}
                    <p class="text-xs text-light-tx-2 dark:text-dark-tx-2 mt-1">
                      {[phase.sozialform?.titel ?? phase.sozialform,
                        phase.methode?.titel ?? phase.methode]
                        .filter(Boolean).join(' · ')}
                    </p>
                  {/if}
                </div>
              </div>
            {:else}
              <p class="px-4 py-3 text-sm text-light-tx-2 dark:text-dark-tx-2">
                Kein Verlaufsplan hinterlegt.
              </p>
            {/each}
          </div>
        {:else}
          <PhaseTable
            {phasen}
            verfuegbareMin={lesson.slot?.verfuegbare_min ?? 45}
            subjectId={lesson.subject_id}
            onChange={reviewMode ? () => {} : onPhasenChange}
            onMaterialCreate={openMaterialCreate}
            {reviewMode}
            {reviewStatus}
            onReviewStatusChange={(s) => { reviewStatus = s }}
          />
        {/if}
      </section>

      <!-- Review-Footer: Phasen-Schritt -->
      {#if reviewMode && reviewStep === 'phases'}
        <section class="border border-light-gr/30 dark:border-dark-gr/30 rounded-lg p-4 space-y-3 bg-light-gr-bg/40 dark:bg-dark-gr-bg/10">
          <h3 class="text-sm font-semibold text-light-tx dark:text-dark-tx">Kurzreflexion (optional)</h3>
          <textarea
            bind:value={reviewReflexion}
            rows="2"
            placeholder="Notizen zur Stunde …"
            class="w-full text-sm bg-light-bg dark:bg-dark-bg border border-light-ui-3 dark:border-dark-ui-3
                   rounded-md px-2.5 py-1.5 resize-none text-light-tx dark:text-dark-tx
                   outline-none focus:border-primary dark:focus:border-primary-dark"
          ></textarea>
          {#if reviewError}
            <p class="text-xs text-light-re dark:text-dark-re">{reviewError}</p>
          {/if}
          <div class="flex gap-2">
            <button
              onclick={proceedToRefs}
              disabled={reviewLoading}
              class="px-4 py-1.5 text-sm font-medium rounded-lg bg-primary dark:bg-primary-dark
                     text-on-fill hover:opacity-90 disabled:opacity-50"
            >Abschließen</button>
            <button
              onclick={cancelReview}
              class="px-3 py-1.5 text-sm text-light-tx-2 dark:text-dark-tx-2 hover:text-light-tx dark:hover:text-dark-tx"
            >Abbrechen</button>
          </div>
        </section>
      {/if}

      <!-- Review-Footer: Refs-Schritt (bei offenen Phasen) -->
      {#if reviewMode && reviewStep === 'refs'}
        <section class="border border-light-or/30 dark:border-dark-or/30 rounded-lg p-4 space-y-3 bg-light-or-bg/40 dark:bg-dark-or-bg/10">
          <h3 class="text-sm font-semibold text-light-tx dark:text-dark-tx">
            Welche Kompetenzen und Begriffe wurden durch die offenen Phasen nicht behandelt?
          </h3>
          <p class="text-xs text-light-tx-2 dark:text-dark-tx-2">
            Markierte Einträge werden nicht als „eingeführt" gespeichert.
          </p>
          {#if refs.length === 0}
            <p class="text-xs text-light-tx-2 dark:text-dark-tx-2 italic">Keine Kompetenzen oder Begriffe zugeordnet.</p>
          {:else}
            <div class="space-y-1.5">
              {#each refs as ref (`${ref.typ}:${ref.node_id}`)}
                <label class="flex items-center gap-2 text-sm cursor-pointer">
                  <input
                    type="checkbox"
                    value={ref.node_id}
                    checked={reviewRefsOffen.includes(ref.node_id)}
                    onchange={(e) => {
                      if (e.currentTarget.checked) {
                        reviewRefsOffen = [...reviewRefsOffen, ref.node_id]
                      } else {
                        reviewRefsOffen = reviewRefsOffen.filter(id => id !== ref.node_id)
                      }
                    }}
                    class="rounded"
                  />
                  <span class="text-light-tx dark:text-dark-tx inline-flex items-center gap-1">
                    {#if ref.typ === 'concept'}
                      <NodeTypeIcon category="concept" contentType={ref.content_type ?? 'begriff'} size={12} />
                    {/if}
                    {ref.code ?? ''} {ref.titel ?? ref.node_id}
                    {#if ref.partiell}<span class="text-xs text-light-tx-2 dark:text-dark-tx-2">[partiell]</span>{/if}
                  </span>
                </label>
              {/each}
            </div>
          {/if}
          {#if reviewError}
            <p class="text-xs text-light-re dark:text-dark-re">{reviewError}</p>
          {/if}
          <div class="flex gap-2">
            <button
              onclick={submitReview}
              disabled={reviewLoading}
              class="px-4 py-1.5 text-sm font-medium rounded-lg bg-primary dark:bg-primary-dark
                     text-on-fill hover:opacity-90 disabled:opacity-50"
            >{reviewLoading ? 'Speichern …' : 'Abschließen'}</button>
            <button
              onclick={() => { reviewStep = 'phases' }}
              class="px-3 py-1.5 text-sm text-light-tx-2 dark:text-dark-tx-2 hover:text-light-tx dark:hover:text-dark-tx"
            >Zurück</button>
          </div>
        </section>
      {/if}

      <!-- Review-Ergebnis -->
      {#if reviewMode && reviewStep === 'done' && reviewResult}
        <section class="border border-light-gr/30 dark:border-dark-gr/30 rounded-lg p-4 space-y-2 bg-light-gr-bg/40 dark:bg-dark-gr-bg/10">
          <p class="text-sm font-medium text-light-gr dark:text-dark-gr">
            ✓ Stunde nachbereitet.
          </p>
          {#if reviewResult.open_phases.length > 0}
            <p class="text-xs text-light-tx-2 dark:text-dark-tx-2">
              Offene Phasen: {reviewResult.open_phases.join(', ')}
            </p>
            <button
              onclick={openReflowDialog}
              class="flex items-center gap-1.5 px-3 py-1.5 text-sm rounded-lg
                     bg-primary dark:bg-primary-dark text-on-fill font-medium
                     hover:opacity-90 transition-opacity"
            >↪ Verschiebe-Dialog starten</button>
          {/if}
          <button
            onclick={undoReview}
            disabled={reviewLoading}
            class="text-xs text-light-tx-2 dark:text-dark-tx-2 hover:text-light-re dark:hover:text-dark-re"
          >↩︎ Rückgängig</button>
        </section>
      {/if}

    </div>
  </div>
{/if}

{#if lesson}
  <KopierenDialog
    open={kopierenOffen}
    art="stunde"
    quelle={{ id: nodeId, titel: lesson.titel, einheitTitel: lesson.ue?.titel ?? '' }}
    fachId={lesson.subject_id}
    onClose={() => (kopierenOffen = false)}
  />
  <LoeschenDialog
    open={loeschenOffen}
    stunde={{ titel: lesson.titel, datum: lesson.slot?.date ?? null }}
    onLoeschen={loeschen}
    onClose={() => (loeschenOffen = false)}
  />
  <EinplanenDialog
    open={einplanenOffen}
    {groupId}
    stunde={{ id: nodeId, titel: lesson.titel }}
    einheitId={lesson.ue?.id ?? null}
    onClose={() => (einplanenOffen = false)}
    onEingeplant={eingeplant}
  />
{/if}

<script>
  import { darfZurueckgenommenWerden, herkunftText, zeileBrauchtEntscheidung } from '$lib/ausfall.js'
  import { ueColor, weekdayLabel, dateLabel, periodLabel, KATEGORIE_LABELS, entwurfsStand } from '$lib/planner.js'

  const { slot, unit, units = [], vorlaeufig = false, onPatch, onSwap,
          onUnpark = () => {}, onEditLesson, onReview = null,
          // Persönlicher Ausfall (AP4). Beide sind optional: Die Zeile wird auch
          // dort verwendet, wo es keinen Tageskontext gibt.
          onAusfallTag = null, onAusfallZurueck = null,
          // AP5: die drei Wege, wenn an dieser Zeile noch etwas offen ist.
          onAusfallWeg = null,
          // Verlegung von Hand (0.93.0) — optional wie oben.
          onVerlegen = null,
          // Doppelstunde teilen / wieder zusammenlegen (0.19) — optional wie oben.
          onTeilen = null, onZusammenlegen = null } = $props()

  // Inline-Thema-Bearbeitung
  let editingThema = $state(false)
  // ⚠️ **Das Feld holt sich den Fokus selbst** (0.21, Päckchen H). Bis dahin ersetzte der Klick
  // den Knopf durch ein Eingabefeld **ohne** Cursor: Man musste die schmale Textzeile ein
  // zweites Mal genau treffen („greift nur, wenn der Klick die Mitte trifft", Jan 03.10.2026),
  // und weil das Feld nie fokussiert war, blieb es offen, bis man es traf. Dasselbe galt für
  // die Notiz zum Termin.
  let themaInputEl = $state(null)
  let noteInputEl = $state(null)
  $effect(() => {
    if (!themaInputEl) return
    themaInputEl.focus()
    const ende = themaInputEl.value.length
    themaInputEl.setSelectionRange(ende, ende)
  })
  $effect(() => {
    noteInputEl?.focus()
  })
  let themaInput   = $state('')

  // Popovers
  let uePicker    = $state(false)
  let commentOpen = $state(false)
  let menuOpen    = $state(false)
  let noteInput   = $state('')

  function openUePicker(e) {
    e.stopPropagation()
    uePicker    = !uePicker
    menuOpen    = false
    commentOpen = false
  }

  function startEditThema() {
    themaInput   = slot.thema ?? ''
    editingThema = true
  }

  function commitThema() {
    editingThema = false
    const newVal = themaInput.trim() || null
    if (newVal !== (slot.thema ?? null)) onPatch({ thema: newVal })
  }

  // Bei verknüpfter Stunde ist der Titel ein Link zum Stundenentwurf, sonst Inline-Edit.
  const themaIsLink = $derived(!!slot.stunde_node_id && !!onEditLesson)

  function onThemaClick() {
    if (themaIsLink) onEditLesson(slot.id, slot.stunde_node_id)
    else startEditThema()
  }

  function openComment() {
    noteInput   = slot.note ?? ''
    commentOpen = true
    menuOpen    = false
    uePicker    = false
  }

  function commitComment() {
    commentOpen = false
    const newVal = noteInput.trim() || null
    if (newVal !== (slot.note ?? null)) onPatch({ note: newVal })
  }

  // Drag & Drop
  function onDragStart(e) {
    if (slot.pinned || nichtVerschiebbar) { e.preventDefault(); return }
    e.dataTransfer.effectAllowed = 'move'
    e.dataTransfer.setData('text/plain', slot.id)
  }

  function onDragOver(e) {
    if (!slot.pinned) { e.preventDefault(); e.dataTransfer.dropEffect = 'move' }
  }

  function onDrop(e) {
    e.preventDefault()
    // Zwei Sorten Ladung: eine andere Stunde (tauschen) oder ein Parkplatz-Eintrag
    // (einplanen). Der eigene MIME-Typ hält sie auseinander, ohne dass die Zeile raten
    // muss, was sie gerade bekommt.
    const parkplatzId = e.dataTransfer.getData('application/x-parkplatz')
    if (parkplatzId) {
      if (!slot.pinned) onUnpark(parkplatzId)
      return
    }
    const sourceId = e.dataTransfer.getData('text/plain')
    if (sourceId && sourceId !== slot.id && !slot.pinned) onSwap(sourceId)
  }

  const KATEGORIEN = ['unterricht', 'pruefung', 'puffer', 'ausfall', 'vertretung']

  const rowBase = 'grid items-start border-b border-light-ui-3 dark:border-dark-ui-3 hover:bg-light-bg-2 dark:hover:bg-dark-bg-2 transition-colors relative group'
  const rowCols = 'grid-cols-[118px_6px_1fr_230px_120px]'

  // Ein offenes Popover macht die Zeile zum obersten Layer. Wichtig: solange ein
  // Popover offen ist, NICHT dimmen — `opacity < 1` erzeugt einen Stacking-Context,
  // der das Menü hinter die folgenden KW-Zeilen schiebt (z-index greift dann nicht).
  const popoverOpen = $derived(uePicker || commentOpen || menuOpen)
  const dim = (cls) => (popoverOpen ? '' : cls)

  /**
   * Gemeinsame Form aller Abzeichen dieser Zeile — die Farbe kommt je Abzeichen dazu.
   *
   * **Die Schrift ist immer die gewohnte Textfarbe.** Sie war es bis 11.09.2026
   * nirgends: Die farbigen Abzeichen trugen den Akzent als Schrift (`text-yellow-700`
   * auf `bg-yellow-50` = 4,26:1 beim Fixpunkt), die grauen die abgeschwächte
   * (`text-light-tx-2` auf `bg-light-ui-2` = **3,58:1** hell, **3,42:1** dunkel) —
   * bei einer Untergrenze von 4,5:1 und `text-xs`. Ausgerechnet die unscheinbaren
   * grauen waren die schlechtesten.
   *
   * Jetzt tragen Fläche und Rand die Farbe, die Schrift steht bei 8–16:1. Dasselbe
   * Muster wie die Schweregrad-Chips in `/flags` und `/review`; die Begründung und
   * die Messwerte stehen bei den `-bg`-Token in `routes/layout.css`.
   *
   * ⚠️ **Jedes Abzeichen trägt ein Wort.** Die hellen Tönungen unterscheiden sich
   * untereinander nur um 1,01–1,07 in der Helligkeit — sie trennen sich über den
   * Farbton. Wer den nicht sieht, liest die Beschriftung.
   */
  const ABZEICHEN =
    'inline-flex items-center px-1.5 py-0.5 rounded border text-xs font-medium ' +
    'text-light-tx dark:text-dark-tx'
  const ABZEICHEN_NEUTRAL =
    'bg-light-ui-2 dark:bg-dark-ui-2 border-light-ui-3 dark:border-dark-ui-3'

  // Woher der Ausfall stammt — damit erkennbar bleibt, ob er aus dem Stundenplan kommt
  // oder selbst gesetzt wurde. Ohne das sähen beide gleich aus, und die Lehrkraft wüsste
  // nicht, ob sie ihn zurücknehmen kann.
  // ⚠️ **Nicht mehr an der Unterrichtseinheit.** Das Bearbeiten-Symbol hing an
  // `slot.ue_node_id` — aus der Zeit, als ein Entwurf nur unter einer Einheit entstehen
  // konnte. Seit `POST /planning/slots/{id}/lesson` stimmt das nicht mehr, und am Ziel
  // einer verschobenen Stunde (dort steht oft nur das Thema) fehlte das Symbol.
  //
  // An einem **leeren** Slot bleibt es aus: Dort führt der Weg über das Themenfeld, und
  // ein Stift in jeder freien Zeile wäre Rauschen.
  const hatInhalt = $derived(
    !!(slot.ue_node_id || slot.stunde_node_id || (slot.thema || '').trim()),
  )

  const braucht = $derived(zeileBrauchtEntscheidung(slot))

  const herkunft = $derived(herkunftText(slot))
  const eigenerAusfall = $derived(darfZurueckgenommenWerden(slot))

  // Ausfall und Verlegung: Die Stunde findet hier nicht statt. Inhalt zieht die Lehrkraft
  // über den Assistenten um, nicht per Drag & Drop.
  const nichtVerschiebbar = $derived(slot.kategorie === 'ausfall' || slot.kategorie === 'verlegt')

  const rowExtra = $derived(
    slot.kategorie === 'ausfall'
      ? `${dim('opacity-60')} planner-ausfall-band`
      : slot.kategorie === 'verlegt'
        ? dim('opacity-60')
      : slot.kategorie === 'pruefung'
        ? 'planner-pruefung-band'
        : slot.kategorie === 'puffer'
          ? dim('opacity-60')
          : vorlaeufig
            ? dim('opacity-55')
            : ''
  )
</script>

<div
  role="none"
  data-slot={slot.id}
  class="{rowBase} {rowCols} {rowExtra} {popoverOpen ? 'z-30' : ''}"
  draggable={!slot.pinned && !nichtVerschiebbar}
  ondragstart={onDragStart}
  ondragover={onDragOver}
  ondrop={onDrop}
>
  <!-- Termin -->
  <div class="px-3 py-2.5 text-xs leading-snug">
    <div class="font-medium text-light-tx dark:text-dark-tx">
      {weekdayLabel(slot.date)} {dateLabel(slot.date)}
    </div>
    <div class="text-light-tx-2 dark:text-dark-tx-2">{periodLabel(slot)}</div>
  </div>

  <!-- UE-Farbstreifen (immer sichtbar; grau wenn keine UE) -->
  <button
    type="button"
    style="background-color: {unit ? ueColor(unit) : ''}"
    class="self-stretch my-1 mx-0.5 rounded-sm cursor-pointer transition-opacity border-0 p-0
           {unit
             ? 'hover:opacity-80'
             : 'bg-light-ui-3 dark:bg-dark-ui-3 hover:bg-light-ui-2 dark:hover:bg-dark-ui-2'}"
    onclick={openUePicker}
    aria-label={unit ? `UE wechseln: ${unit.title}` : 'UE zuweisen'}
    title={unit ? `UE: ${unit.title}` : 'UE zuweisen'}
  ></button>

  <!-- UE-Zuweisung + Thema / Inhalt -->
  <div class="px-3 py-2 min-w-0 relative">

    {#if !slot.ue_node_id && units.length > 0}
      <!-- Primäre Aktion: UE zuweisen -->
      <button
        onclick={openUePicker}
        class="flex items-center gap-1 text-sm text-light-bl dark:text-dark-bl
               hover:opacity-80 transition-opacity mb-1.5 leading-none"
      >
        <svg xmlns="http://www.w3.org/2000/svg" width="12" height="12" viewBox="0 0 24 24"
             fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round">
          <line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/>
        </svg>
        UE zuweisen
      </button>
    {:else if unit}
      <!-- UE-Titel (klickbar um UE zu wechseln) -->
      <button
        onclick={openUePicker}
        class="flex items-center gap-1.5 mb-1 max-w-full text-left group/ue"
      >
        <span class="w-2 h-2 rounded-full flex-shrink-0" style="background-color: {ueColor(unit)}"></span>
        <span class="text-xs text-light-tx-2 dark:text-dark-tx-2 truncate
                     group-hover/ue:text-light-tx dark:group-hover/ue:text-dark-tx transition-colors">
          {unit.title}
        </span>
      </button>
    {/if}

    <!-- Thema (inline-editable) -->
    {#if editingThema}
      <input
        type="text"
        bind:this={themaInputEl}
        bind:value={themaInput}
        onblur={commitThema}
        onkeydown={(e) => { if (e.key === 'Enter') e.currentTarget.blur(); if (e.key === 'Escape') { themaInput = slot.thema ?? ''; editingThema = false } }}
        class="w-full bg-transparent border-b border-primary dark:border-primary-dark
               outline-none text-sm text-light-tx dark:text-dark-tx"
      />
    {:else if slot.thema || slot.ue_node_id || !units.length}
      <!-- Thema-Zeile: Link zum Stundenentwurf (fett) bzw. Inline-Edit (kursiv) -->
      <button
        type="button"
        onclick={onThemaClick}
        class="text-sm truncate leading-snug w-full text-left
               {slot.kategorie === 'ausfall' ? 'line-through' : ''}
               {themaIsLink
                 ? 'cursor-pointer font-semibold text-light-tx dark:text-dark-tx hover:text-light-bl dark:hover:text-dark-bl hover:underline transition-colors'
                 : slot.stunde_node_id
                   ? 'cursor-text font-semibold text-light-tx dark:text-dark-tx'
                   : slot.thema
                     ? 'cursor-text italic text-light-tx dark:text-dark-tx'
                     : 'cursor-text italic text-light-tx-2 dark:text-dark-tx-2'}"
        title={themaIsLink ? 'Stundenentwurf öffnen' : (slot.thema ?? '')}
        aria-label={themaIsLink ? 'Stundenentwurf öffnen' : 'Thema bearbeiten'}
      >
        {slot.thema || 'Thema eingeben …'}
      </button>
    {/if}

    {#if herkunft}
      <div class="text-xs text-light-tx-2 dark:text-dark-tx-2 truncate mt-0.5">
        Ausfall {herkunft}
      </div>
    {/if}

    {#if slot.kategorie === 'verlegt'}
      <div class="text-xs text-light-tx-2 dark:text-dark-tx-2 truncate mt-0.5">
        Findet an einem anderen Termin statt
      </div>
    {/if}

    {#if braucht && onAusfallWeg}
      <div class="mt-1 flex flex-wrap items-center gap-1.5 text-xs">
        <span class="text-light-tx-2 dark:text-dark-tx-2">Geplante Inhalte:</span>
        {#each [['entfallen', 'entfallen lassen'], ['verschieben', 'verschieben'], ['umplanen', 'umplanen']] as [id, wort] (id)}
          <button
            onclick={(e) => { e.stopPropagation(); onAusfallWeg(id, slot) }}
            class="underline text-light-bl dark:text-dark-bl hover:no-underline"
          >{wort}</button>
        {/each}
      </div>
    {/if}

    {#if slot.note}
      <div class="text-xs text-light-tx-2 dark:text-dark-tx-2 truncate mt-0.5">
        <span class="text-light-bl dark:text-dark-bl">&#9679;</span> {slot.note}
      </div>
    {/if}

    <!-- UE-Picker (relativ zum Inhaltsfeld) -->
    {#if uePicker}
      <div
        role="none"
        class="absolute left-0 top-full mt-1 z-50 w-56
               bg-light-bg dark:bg-dark-bg border border-light-ui-3 dark:border-dark-ui-3
               rounded-lg shadow-xl py-1"
        onclick={(e) => e.stopPropagation()}
      >
        <div class="px-3 py-1 text-xs font-semibold text-light-tx-2 dark:text-dark-tx-2 uppercase tracking-wide">
          UE zuweisen
        </div>
        {#if slot.ue_node_id}
          <button
            onclick={() => { onPatch({ ue_node_id: null }); uePicker = false }}
            class="w-full text-left px-3 py-1.5 text-sm hover:bg-light-bg-2 dark:hover:bg-dark-bg-2
                   text-light-tx-2 dark:text-dark-tx-2"
          >
            — keine UE
          </button>
          <div class="border-t border-light-ui-3 dark:border-dark-ui-3 my-1"></div>
        {/if}
        {#each units as u (u.id)}
          <button
            onclick={() => { onPatch({ ue_node_id: u.id }); uePicker = false }}
            class="w-full text-left px-3 py-1.5 text-sm hover:bg-light-bg-2 dark:hover:bg-dark-bg-2
                   flex items-center gap-2
                   {slot.ue_node_id === u.id ? 'font-medium' : ''}"
          >
            <span class="w-2.5 h-2.5 rounded-full flex-shrink-0" style="background-color: {ueColor(u)}"></span>
            <span class="text-light-tx dark:text-dark-tx truncate">{u.title}</span>
            {#if slot.ue_node_id === u.id}
              <span class="ml-auto text-light-tx-2 dark:text-dark-tx-2 text-xs">✓</span>
            {/if}
          </button>
        {/each}
      </div>
    {/if}
  </div>

  <!-- Status-Badges -->
  <div class="px-2 py-2.5 flex flex-wrap gap-1 items-start">
    {#if slot.pinned}
      <span class="{ABZEICHEN} bg-light-ye-bg dark:bg-dark-ye-bg
                   border-light-ye dark:border-dark-ye">
        Fixpunkt
      </span>
    {/if}
    <!-- „Idee": Entwurf angelegt, aber noch ohne Phasen. Ohne diesen Hinweis sieht die
         Zeile aus wie eine fertig geplante Stunde — Thema fett und verlinkt.
         Nach der Nachbereitung entfällt er: Dann ist die Stunde gehalten, und der
         Ausarbeitungsstand ist keine offene Aufgabe mehr. -->
    {#if entwurfsStand(slot) === 'idee' && !slot.nachbereitet_at}
      <span class="{ABZEICHEN} {ABZEICHEN_NEUTRAL}"
            title="Stundenentwurf ist angelegt, enthält aber noch keine Phasen">
        Idee
      </span>
    {/if}
    {#if slot.nachbereitet_at}
      {#if slot.nachbereitet_auto}
        <!-- Neutral statt grün: „automatisch bestätigt" ist eine schwächere Aussage
             als „nachbereitet". Die Abstufung trägt die Fläche, nicht die Schrift —
             eine abgeschwächte Schrift kostete die Lesbarkeit (vorher 3,58:1). -->
        <span class="{ABZEICHEN} {ABZEICHEN_NEUTRAL}"
              title="Automatisch bestätigt — Klick zum Undo">
          ✓ auto
        </span>
      {:else}
        <span class="{ABZEICHEN} bg-light-gr-bg dark:bg-dark-gr-bg
                     border-light-gr dark:border-dark-gr">
          ✓ nachbereitet
        </span>
      {/if}
    {/if}
    {#if slot.anpassung_noetig}
      <span class="{ABZEICHEN} bg-light-or-bg dark:bg-dark-or-bg
                   border-light-or dark:border-dark-or">
        Anpassung
      </span>
    {/if}
    {#if vorlaeufig}
      <span class="{ABZEICHEN} {ABZEICHEN_NEUTRAL}">
        vorläufig
      </span>
    {/if}
    {#if slot.kategorie !== 'unterricht'}
      <span class="{ABZEICHEN} {ABZEICHEN_NEUTRAL}">
        {KATEGORIE_LABELS[slot.kategorie] ?? slot.kategorie}
      </span>
    {/if}
  </div>

  <!-- Aktionen -->
  <div class="px-2 py-2 flex items-center gap-0.5 justify-end">
    <!-- Pin -->
    <button
      onclick={(e) => { e.stopPropagation(); onPatch({ pinned: !slot.pinned }) }}
      title={slot.pinned ? 'Fixpunkt aufheben' : 'Als Fixpunkt markieren'}
      class="p-1.5 rounded hover:bg-light-ui-2 dark:hover:bg-dark-ui-2 transition-colors
             {slot.pinned
               ? 'text-light-ye dark:text-dark-ye'
               : 'text-light-tx-2 dark:text-dark-tx-2 opacity-0 group-hover:opacity-100 pointer-coarse:opacity-100'}"
    >
      <svg xmlns="http://www.w3.org/2000/svg" width="14" height="14" viewBox="0 0 24 24"
           fill={slot.pinned ? 'currentColor' : 'none'} stroke="currentColor" stroke-width="2"
           stroke-linecap="round" stroke-linejoin="round">
        <path d="M12 2L8 6H4v4l2.5 2.5L3 16h4l1-3 4 4 4-4 1 3h4l-3.5-3.5L20 10V6h-4L12 2z"/>
      </svg>
    </button>

    <!-- Stundenentwurf öffnen -->
    {#if onEditLesson && hatInhalt}
      <button
        onclick={(e) => { e.stopPropagation(); onEditLesson(slot.id, slot.stunde_node_id ?? null) }}
        title={slot.stunde_node_id ? 'Stundenentwurf öffnen' : 'Stundenentwurf anlegen'}
        aria-label={slot.stunde_node_id ? 'Stundenentwurf öffnen' : 'Stundenentwurf anlegen'}
        class="p-1.5 rounded hover:bg-light-ui-2 dark:hover:bg-dark-ui-2 transition-colors
               {slot.stunde_node_id
                 ? 'text-primary dark:text-dark-bl'
                 : 'text-light-tx-2 dark:text-dark-tx-2 opacity-0 group-hover:opacity-100 pointer-coarse:opacity-100'}"
      >
        <svg xmlns="http://www.w3.org/2000/svg" width="14" height="14" viewBox="0 0 24 24"
             fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"
             aria-hidden="true">
          <path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/>
          <path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/>
        </svg>
      </button>
    {/if}

    <!-- Nachbereiten -->
    {#if onReview && slot.stunde_node_id && !slot.nachbereitet_at}
      {@const isPast = new Date(slot.date) < new Date(new Date().toDateString())}
      {#if isPast}
        <button
          onclick={(e) => { e.stopPropagation(); onReview(slot.id, slot.stunde_node_id) }}
          title="Stunde nachbereiten"
          aria-label="Stunde nachbereiten"
          class="p-1.5 rounded hover:bg-light-ui-2 dark:hover:bg-dark-ui-2 transition-colors
                 text-light-tx-2 dark:text-dark-tx-2 opacity-0 group-hover:opacity-100 pointer-coarse:opacity-100"
        >☑︎</button>
      {/if}
    {/if}

    <!-- Kommentar -->
    <button
      onclick={(e) => { e.stopPropagation(); openComment() }}
      title="Notiz"
      class="p-1.5 rounded hover:bg-light-ui-2 dark:hover:bg-dark-ui-2 transition-colors
             {slot.note
               ? 'text-light-bl dark:text-dark-bl'
               : 'text-light-tx-2 dark:text-dark-tx-2 opacity-0 group-hover:opacity-100 pointer-coarse:opacity-100'}"
    >
      <svg xmlns="http://www.w3.org/2000/svg" width="14" height="14" viewBox="0 0 24 24"
           fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>
      </svg>
    </button>

    <!-- Menü -->
    <div class="relative">
      <button
        aria-label="Weitere Aktionen"
        onclick={(e) => { e.stopPropagation(); menuOpen = !menuOpen; uePicker = false; commentOpen = false }}
        class="p-1.5 rounded hover:bg-light-ui-2 dark:hover:bg-dark-ui-2 transition-colors
               text-light-tx-2 dark:text-dark-tx-2 opacity-0 group-hover:opacity-100 pointer-coarse:opacity-100
               {menuOpen ? '!opacity-100' : ''}"
      >
        <svg xmlns="http://www.w3.org/2000/svg" width="14" height="14" viewBox="0 0 24 24"
             fill="currentColor" aria-hidden="true">
          <circle cx="5" cy="12" r="2"/><circle cx="12" cy="12" r="2"/><circle cx="19" cy="12" r="2"/>
        </svg>
      </button>

      {#if menuOpen}
        <div
          role="none"
          class="absolute right-0 top-full mt-1 z-50 w-52
                 bg-light-bg dark:bg-dark-bg border border-light-ui-3 dark:border-dark-ui-3
                 rounded-lg shadow-xl py-1"
          onclick={(e) => e.stopPropagation()}
        >
          <div class="px-3 py-1 text-xs font-semibold text-light-tx-2 dark:text-dark-tx-2 uppercase tracking-wide">
            Kategorie
          </div>
          {#each KATEGORIEN as kat}
            <button
              onclick={() => { onPatch({ kategorie: kat }); menuOpen = false }}
              class="w-full text-left px-3 py-1.5 text-sm hover:bg-light-bg-2 dark:hover:bg-dark-bg-2 transition-colors
                     {slot.kategorie === kat ? 'text-light-bl dark:text-dark-bl font-medium' : 'text-light-tx dark:text-dark-tx'}"
            >
              {KATEGORIE_LABELS[kat] ?? kat}
            </button>
          {/each}
          <div class="border-t border-light-ui-3 dark:border-dark-ui-3 my-1"></div>
          {#if eigenerAusfall}
            <button
              onclick={() => { onAusfallZurueck?.(slot); menuOpen = false }}
              class="w-full text-left px-3 py-1.5 text-sm hover:bg-light-bg-2 dark:hover:bg-dark-bg-2 transition-colors text-light-tx dark:text-dark-tx"
            >
              Ausfall zurücknehmen …
            </button>
          {:else}
            <button
              onclick={() => { onAusfallTag?.(slot); menuOpen = false }}
              class="w-full text-left px-3 py-1.5 text-sm hover:bg-light-bg-2 dark:hover:bg-dark-bg-2 transition-colors text-light-tx dark:text-dark-tx"
            >
              Ich falle aus …
            </button>
          {/if}
          {#if onVerlegen && slot.kategorie !== 'verlegt' && slot.kategorie !== 'ausfall'}
            <button
              onclick={() => { onVerlegen(slot); menuOpen = false }}
              class="w-full text-left px-3 py-1.5 text-sm hover:bg-light-bg-2 dark:hover:bg-dark-bg-2 transition-colors text-light-tx dark:text-dark-tx"
            >
              Verlegen …
            </button>
          {/if}
          <div class="border-t border-light-ui-3 dark:border-dark-ui-3 my-1"></div>
          {#if slot.stunde_node_id}
            <button
              onclick={() => { onPatch({ stunde_node_id: null }); menuOpen = false }}
              class="w-full text-left px-3 py-1.5 text-sm hover:bg-light-bg-2 dark:hover:bg-dark-bg-2 transition-colors text-light-tx dark:text-dark-tx"
            >
              Stunden-Verknüpfung lösen
            </button>
          {/if}
          {#if onTeilen && slot.periods === 2 && slot.start_period}
            <button
              onclick={() => { onTeilen(slot); menuOpen = false }}
              title="Etwa für eine Klassenarbeit in einer Hälfte oder den Wechsel der Einheit. Entwurf und Thema bleiben an der ersten Stunde."
              class="w-full text-left px-3 py-1.5 text-sm hover:bg-light-bg-2 dark:hover:bg-dark-bg-2 transition-colors text-light-tx dark:text-dark-tx"
            >
              In zwei Einzelstunden teilen
            </button>
          {/if}
          {#if onZusammenlegen && slot.geteilt}
            <button
              onclick={() => { onZusammenlegen(slot); menuOpen = false }}
              class="w-full text-left px-3 py-1.5 text-sm hover:bg-light-bg-2 dark:hover:bg-dark-bg-2 transition-colors text-light-tx dark:text-dark-tx"
            >
              Wieder zur Doppelstunde zusammenlegen
            </button>
          {/if}
          <button
            onclick={() => { onPatch({ anpassung_noetig: !slot.anpassung_noetig }); menuOpen = false }}
            class="w-full text-left px-3 py-1.5 text-sm hover:bg-light-bg-2 dark:hover:bg-dark-bg-2 transition-colors text-light-tx dark:text-dark-tx"
          >
            {slot.anpassung_noetig ? 'Anpassung als erledigt markieren' : 'Anpassung nötig'}
          </button>
        </div>
      {/if}
    </div>
  </div>
</div>

{#if commentOpen}
  <div
    role="none"
    class="grid grid-cols-[118px_6px_1fr_230px_120px] border-b border-light-ui-3 dark:border-dark-ui-3
           bg-light-bg-2/50 dark:bg-dark-bg-2/50"
    onclick={(e) => e.stopPropagation()}
  >
    <div class="col-span-5 px-4 py-2.5">
      <textarea
        bind:this={noteInputEl}
        bind:value={noteInput}
        rows="2"
        placeholder="Notiz zu diesem Termin …"
        class="w-full text-sm bg-light-bg dark:bg-dark-bg border border-light-ui-3 dark:border-dark-ui-3
               rounded-md px-2.5 py-1.5 resize-none text-light-tx dark:text-dark-tx
               outline-none focus:border-primary dark:focus:border-primary-dark transition-colors"
      ></textarea>
      <div class="flex gap-3 mt-1.5 justify-end">
        <button
          onclick={() => { commentOpen = false }}
          class="text-xs text-light-tx-2 dark:text-dark-tx-2 hover:text-light-tx dark:hover:text-dark-tx"
        >Abbrechen</button>
        <button
          onclick={commitComment}
          class="text-xs font-medium text-light-bl dark:text-dark-bl hover:opacity-80"
        >Speichern</button>
      </div>
    </div>
  </div>
{/if}

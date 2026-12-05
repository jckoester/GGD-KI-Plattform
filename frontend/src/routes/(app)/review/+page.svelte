<script>
  // Krisenteam (seit 0.85, Päckchen BV): Meldungen sehen, einen Fall öffnen, lesen,
  // Identifizierung beauftragen, abschließen. Bis 0.84 „Krisen-Freigaben“ (Zweitfreigabe).
  import { mitRueckweg } from "$lib/rueckweg.js";
  import { page } from "$app/stores";
  import PageBody from "$lib/components/PageBody.svelte";
  import Dialog from "$lib/components/Dialog.svelte";
  import { onMount } from "svelte";
  import { goto } from "$app/navigation";
  import { ShieldCheck } from "@lucide/svelte";
  import { getCrisisFlags, openCrisisCase } from "$lib/api.js";
  import { refreshCrisisAlerts } from "$lib/stores/crisisAlerts.js";
  import { severityLabel, severityClass, categoryLabel } from "$lib/crisis_labels.js";
  import ErrorBanner from "$lib/components/ErrorBanner.svelte";
  import StepUpDialog from "$lib/components/StepUpDialog.svelte";

  let items = $state([]);
  let total = $state(0);
  let loading = $state(true);
  let error = $state(null);

  let status = $state("");
  let severity = $state("");
  let category = $state("");
  // Wonach sich filtern lässt — kommt vom Server (Bestand, nicht Konfiguration).
  let kategorien = $state([]);
  let offset = $state(0);
  const limit = 25;

  // Fall öffnen: erst Zeitfenster wählen, dann erneute Anmeldung (an die Meldung gebunden).
  let oeffnen = $state(null); // die Meldung
  let fenster = $state(48);
  let oeffnet = $state(false);
  let oeffnenFehler = $state(null);
  let showStepUp = $state(false);

  const ABGESCHLOSSEN = new Set(["resolved", "dismissed"]);
  const STATUS = {
    open: "Neu",
    under_review: "In Bearbeitung",
    resolved: "Erledigt",
    dismissed: "Verworfen",
  };
  const IDENT = {
    offen: "beauftragt",
    treffer: "Person ermittelt",
    kein_treffer: "kein Treffer",
  };

  let rangeFrom = $derived(total === 0 ? 0 : offset + 1);
  let rangeTo = $derived(Math.min(offset + limit, total));

  async function load() {
    loading = true;
    error = null;
    try {
      const data = await getCrisisFlags({
        status: status || null,
        severity: severity || null,
        category: category || null,
        limit,
        offset,
      });
      items = data.items;
      total = data.total;
      kategorien = data.kategorien ?? [];
    } catch (e) {
      error = e.message ?? "Meldungen konnten nicht geladen werden.";
      items = [];
      total = 0;
    } finally {
      loading = false;
    }
  }

  function applyFilters() {
    offset = 0;
    load();
  }

  function prevPage() {
    if (offset === 0) return;
    offset = Math.max(0, offset - limit);
    load();
  }

  function nextPage() {
    if (offset + limit >= total) return;
    offset += limit;
    load();
  }

  function fmtDate(s) {
    return new Date(s).toLocaleString("de-DE");
  }

  function zurEinsicht(id) {
    goto(mitRueckweg(`/access-requests/${id}`, $page.url));
  }

  function fragOeffnen(f) {
    oeffnen = f;
    fenster = 48;
    oeffnenFehler = null;
  }

  async function doOeffnen() {
    if (!oeffnen || oeffnet) return;
    oeffnet = true;
    oeffnenFehler = null;
    try {
      const einsicht = await openCrisisCase(oeffnen.id, fenster);
      refreshCrisisAlerts();
      oeffnen = null;
      zurEinsicht(einsicht.id);
    } catch (e) {
      if (e.stepUpRequired) {
        showStepUp = true;
      } else {
        oeffnenFehler = e.message ?? "Der Fall ließ sich nicht öffnen.";
      }
    } finally {
      oeffnet = false;
    }
  }

  function onStepUpSuccess() {
    showStepUp = false;
    doOeffnen();
  }

  function onStepUpCancel() {
    showStepUp = false;
  }

  onMount(load);
</script>

<PageBody breit>
  <div class="flex items-center gap-2 mb-2 text-light-tx dark:text-dark-tx">
    <ShieldCheck class="w-6 h-6" />
    <h1 class="text-2xl font-semibold">Krisenteam</h1>
  </div>
  <p class="text-sm text-light-tx-2 dark:text-dark-tx-2 mb-6 max-w-prose">
    Hinweise der Krisenerkennung — <strong>pseudonymisiert</strong> und <strong>ohne Inhalt</strong>.
    Öffnest du einen Fall, meldest du dich neu an; danach kannst du die Konversation im
    gewählten Zeitfenster lesen. Jeder Zugriff wird protokolliert. Brauchst du die Person
    hinter dem Pseudonym, beauftragst du in der Einsicht den Admin mit der Identifizierung.
  </p>

  <!-- Filter -->
  <div class="flex flex-wrap gap-3 mb-4">
    <label class="text-sm text-light-tx-2 dark:text-dark-tx-2">
      Status
      <select bind:value={status} onchange={applyFilters}
              class="auswahl ml-1 px-2 py-1 bg-light-ui dark:bg-dark-ui text-sm">
        <option value="">Alle</option>
        <option value="open">Neu</option>
        <option value="under_review">In Bearbeitung</option>
        <option value="resolved">Erledigt</option>
        <option value="dismissed">Verworfen</option>
      </select>
    </label>
    <label class="text-sm text-light-tx-2 dark:text-dark-tx-2">
      Schweregrad
      <select bind:value={severity} onchange={applyFilters}
              class="auswahl ml-1 px-2 py-1 bg-light-ui dark:bg-dark-ui text-sm">
        <option value="">Alle</option>
        <option value="alert">Alarm</option>
        <option value="warning">Warnung</option>
        <option value="info">Hinweis</option>
      </select>
    </label>
    <!-- Erst ab zwei Kategorien: Bei einer gibt es nichts zu trennen. -->
    {#if kategorien.length > 1}
      <label class="text-sm text-light-tx-2 dark:text-dark-tx-2">
        Kategorie
        <select bind:value={category} onchange={applyFilters}
                class="auswahl ml-1 px-2 py-1 bg-light-ui dark:bg-dark-ui text-sm">
          <option value="">Alle</option>
          {#each kategorien as k (k)}
            <option value={k}>{categoryLabel(k)}</option>
          {/each}
        </select>
      </label>
    {/if}
  </div>

  {#if error}
    <ErrorBanner message={error} />
  {/if}

  {#if loading}
    <div class="text-center py-8 text-light-tx-2 dark:text-dark-tx-2">Laden...</div>
  {:else if items.length === 0}
    <div class="text-center py-12 text-light-tx-2 dark:text-dark-tx-2 text-sm">
      Keine Meldungen für die aktuelle Auswahl.
    </div>
  {:else}
    <div class="overflow-x-auto">
      <table class="w-full text-sm border-collapse">
        <thead>
          <tr class="border-b border-light-ui-3 dark:border-dark-ui-3 text-left text-light-tx-2 dark:text-dark-tx-2">
            <th class="pb-2 pr-4 font-medium">Schweregrad</th>
            <th class="pb-2 pr-4 font-medium">Kategorie</th>
            <th class="pb-2 pr-4 font-medium">Pseudonym</th>
            <th class="pb-2 pr-4 font-medium">Zeitpunkt</th>
            <th class="pb-2 pr-4 font-medium">Status</th>
            <th class="pb-2 pr-4 font-medium">Identifizierung</th>
            <th class="pb-2 font-medium"></th>
          </tr>
        </thead>
        <tbody>
          {#each items as f (f.id)}
            <tr class="border-b border-light-ui-3 dark:border-dark-ui-3 text-light-tx dark:text-dark-tx">
              <td class="py-2 pr-4">
                <span class="inline-block px-2 py-0.5 rounded-full text-xs font-medium text-light-tx dark:text-dark-tx {severityClass(f.severity)}">
                  {severityLabel(f.severity)}
                </span>
              </td>
              <td class="py-2 pr-4">{categoryLabel(f.flag_category)}</td>
              <td class="py-2 pr-4 font-mono text-xs text-light-tx-2 dark:text-dark-tx-2">{f.pseudonym.slice(0, 10)}…</td>
              <td class="py-2 pr-4 text-xs text-light-tx-2 dark:text-dark-tx-2">{fmtDate(f.flagged_at)}</td>
              <td class="py-2 pr-4 text-xs">
                {STATUS[f.status] ?? f.status}
                {#if f.status === "under_review" && f.einsicht_id && !f.einsicht_von_mir}
                  <span class="block text-light-tx-2 dark:text-dark-tx-2">zuletzt von anderer Person geöffnet</span>
                {/if}
              </td>
              <td class="py-2 pr-4 text-xs">
                {#if f.identifizierung}
                  <span class={f.identifizierung === "offen" ? "text-light-bl dark:text-dark-bl" : ""}>
                    {IDENT[f.identifizierung] ?? f.identifizierung}
                  </span>
                {:else}
                  <span class="text-light-tx-2 dark:text-dark-tx-2">—</span>
                {/if}
              </td>
              <td class="py-2 text-xs whitespace-nowrap">
                {#if ABGESCHLOSSEN.has(f.status)}
                  <span class="text-light-tx-2 dark:text-dark-tx-2">—</span>
                {:else if f.meine_einsicht_id}
                  <button onclick={() => zurEinsicht(f.meine_einsicht_id)}
                          class="text-light-bl dark:text-dark-bl hover:underline">
                    Lesen
                  </button>
                {:else}
                  <button onclick={() => fragOeffnen(f)}
                          class="text-light-bl dark:text-dark-bl hover:underline">
                    Fall öffnen
                  </button>
                {/if}
              </td>
            </tr>
          {/each}
        </tbody>
      </table>
    </div>

    <div class="flex items-center justify-between mt-4 text-sm text-light-tx-2 dark:text-dark-tx-2">
      <span>{rangeFrom}–{rangeTo} von {total}</span>
      <div class="flex gap-2">
        <button onclick={prevPage} disabled={offset === 0}
                class="knopf-zweit px-3 py-1 rounded-md hover:bg-light-ui dark:hover:bg-dark-ui transition-colors disabled:opacity-40 disabled:cursor-not-allowed">
          Zurück
        </button>
        <button onclick={nextPage} disabled={offset + limit >= total}
                class="knopf-zweit px-3 py-1 rounded-md hover:bg-light-ui dark:hover:bg-dark-ui transition-colors disabled:opacity-40 disabled:cursor-not-allowed">
          Weiter
        </button>
      </div>
    </div>
  {/if}
</PageBody>

<Dialog open={!!oeffnen && !showStepUp} onClose={() => { if (!oeffnet) oeffnen = null; }}
        titelId="fall-oeffnen-titel" breite="max-w-lg mx-4">
  {#if oeffnen}
    <h2 id="fall-oeffnen-titel" class="text-lg font-semibold text-light-tx dark:text-dark-tx mb-1">
      Fall öffnen
    </h2>
    <p class="text-sm text-light-tx-2 dark:text-dark-tx-2 mb-4">
      Meldung <strong>{categoryLabel(oeffnen.flag_category)}</strong>
      ({severityLabel(oeffnen.severity)}) vom {fmtDate(oeffnen.flagged_at)}. Du meldest dich
      dafür neu an. Danach kannst du die Konversation im gewählten Zeitfenster lesen; jeder
      Zugriff wird protokolliert.
    </p>
    <label for="fall-fenster" class="block text-sm font-medium text-light-tx dark:text-dark-tx mb-1">
      Zeitfenster
    </label>
    <select id="fall-fenster" bind:value={fenster}
            class="auswahl mb-5 px-2 py-1 bg-light-ui dark:bg-dark-ui text-sm">
      <option value={24}>24 Stunden</option>
      <option value={48}>48 Stunden</option>
      <option value={72}>72 Stunden</option>
      <option value={168}>1 Woche</option>
    </select>
    {#if oeffnenFehler}
      <p class="text-sm text-light-re dark:text-dark-re mb-3">{oeffnenFehler}</p>
    {/if}
    <div class="flex justify-end gap-3">
      <button onclick={() => (oeffnen = null)} disabled={oeffnet}
              class="knopf-zweit px-4 py-2 rounded-lg hover:bg-light-ui dark:hover:bg-dark-ui transition-colors disabled:opacity-50">
        Abbrechen
      </button>
      <button onclick={doOeffnen} disabled={oeffnet}
              class="px-4 py-2 bg-primary dark:bg-primary-dark text-on-fill rounded-lg hover:bg-primary/90 dark:hover:bg-primary-dark/90 transition-colors disabled:opacity-50 disabled:cursor-not-allowed">
        {oeffnet ? "Öffnet…" : "Fall öffnen"}
      </button>
    </div>
  {/if}
</Dialog>

{#if showStepUp && oeffnen}
  <StepUpDialog action="open" resourceId={oeffnen.id} onSuccess={onStepUpSuccess} onCancel={onStepUpCancel} />
{/if}

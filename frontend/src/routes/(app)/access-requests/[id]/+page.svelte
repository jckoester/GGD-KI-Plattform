<script>
  // Einsicht des Krisenteams (seit 0.85, Päckchen BV): lesen, exportieren, Identifizierung
  // beauftragen, Fall abschließen. Lesen darf nur, wer die Einsicht geöffnet hat.
  import ZurueckLink from "$lib/components/ZurueckLink.svelte";
  import { rueckwegAus } from "$lib/rueckweg.js";
  import PageBody from '$lib/components/PageBody.svelte'
  import { onMount } from "svelte";
  import { page } from "$app/stores";
  import { goto } from "$app/navigation";
  import { Download, CheckCircle, UserSearch } from "@lucide/svelte";
  import {
    getReaderConversation,
    exportReaderConversation,
    resolveAccessRequest,
    requestIdentification,
  } from "$lib/api.js";
  import { refreshCrisisAlerts } from "$lib/stores/crisisAlerts.js";
  import Dialog from "$lib/components/Dialog.svelte";
  import { severityLabel, categoryLabel } from "$lib/crisis_labels.js";
  import MessageBubble from "$lib/components/MessageBubble.svelte";
  import StepUpDialog from "$lib/components/StepUpDialog.svelte";
  import ErrorBanner from "$lib/components/ErrorBanner.svelte";
  import WarningBanner from "$lib/components/WarningBanner.svelte";

  const id = $page.params.id;

  let data = $state(null);
  let loading = $state(true);
  let error = $state(null);
  let exporting = $state(false);
  let showStepUp = $state(false);
  let pendingIntent = $state(null); // "view" | "export"
  // Backend-Step-up-Aktion für die anstehende Absicht (Audit #3-Bindung).
  let stepUpAction = $derived(pendingIntent === "export" ? "export" : "read");

  // Zurück dorthin, woher man kam (0.48); ohne Angabe in die Übersicht des Krisenteams.
  const zurueck = $derived(rueckwegAus($page.url.searchParams) ?? "/review");

  const IDENT = {
    offen: "Identifizierung beauftragt — der Fall lässt sich abschließen, sobald der Admin sie erledigt hat.",
    treffer: "Identifizierung erledigt: Person ermittelt. Den Namen gibt der Admin auf dem vereinbarten Weg weiter.",
    kein_treffer: "Identifizierung erledigt: kein Treffer unter den geprüften Konten.",
  };
  let offen = $derived(data && ["open", "under_review"].includes(data.flag_status));
  let auftragOffen = $derived(data?.identifizierung === "offen");

  // Auftrag zur Identifizierung
  let showAuftrag = $state(false);
  let beauftragt = $state(false);
  let auftragFehler = $state(null);

  async function doAuftrag() {
    if (beauftragt) return;
    beauftragt = true;
    auftragFehler = null;
    try {
      const r = await requestIdentification(id);
      data = { ...data, identifizierung: r.identifizierung };
      showAuftrag = false;
      refreshCrisisAlerts();
    } catch (e) {
      auftragFehler = e.message ?? "Der Auftrag ließ sich nicht erteilen.";
    } finally {
      beauftragt = false;
    }
  }

  // Fall-Abschluss (Krisenteam). Vermerk Pflicht bei „erledigt“, freiwillig bei einem
  // Fehlalarm (Durchgang 05.12.2026).
  let showResolve = $state(false);
  let resolveOutcome = $state("resolved");
  let resolveNote = $state("");
  let resolving = $state(false);
  let resolveError = $state(null);
  let vermerkReicht = $derived(resolveOutcome === "dismissed" || resolveNote.trim().length > 0);

  function openResolve() {
    resolveOutcome = "resolved";
    resolveNote = "";
    resolveError = null;
    showResolve = true;
  }

  async function doResolve() {
    if (resolving || !vermerkReicht) return;
    resolving = true;
    resolveError = null;
    try {
      await resolveAccessRequest(id, {
        outcome: resolveOutcome,
        note: resolveNote.trim() || null,
      });
      refreshCrisisAlerts();
      goto("/review");
    } catch (e) {
      resolveError = e.message ?? "Abschluss fehlgeschlagen.";
    } finally {
      resolving = false;
    }
  }

  async function loadView() {
    loading = true;
    error = null;
    try {
      data = await getReaderConversation(id);
    } catch (e) {
      if (e.stepUpRequired) {
        pendingIntent = "view";
        showStepUp = true;
      } else {
        error = e.message ?? "Konversation konnte nicht geladen werden.";
      }
    } finally {
      loading = false;
    }
  }

  async function doExport() {
    exporting = true;
    error = null;
    try {
      const payload = await exportReaderConversation(id);
      downloadMarkdown(payload);
    } catch (e) {
      if (e.stepUpRequired) {
        pendingIntent = "export";
        showStepUp = true;
      } else {
        error = e.message ?? "Export fehlgeschlagen.";
      }
    } finally {
      exporting = false;
    }
  }

  function downloadMarkdown(payload) {
    const lines = [
      `# Einsicht — ${categoryLabel(payload.flag_category)}`,
      "",
      `Konversation: ${payload.subject_pseudonym}`,
      `Schweregrad: ${severityLabel(payload.severity)}`,
      "",
      "---",
      "",
    ];
    for (const m of payload.messages) {
      const who = m.role === "user" ? "Schüler:in" : "Assistent";
      const zusatz = m.ersetzt ? " (später ersetzt)" : m.abgebrochen ? " (abgebrochen)" : "";
      lines.push(`## ${who} — ${new Date(m.created_at).toLocaleString("de-DE")}${zusatz}`);
      lines.push("");
      lines.push(m.content);
      lines.push("");
    }
    const blob = new Blob([lines.join("\n")], { type: "text/markdown" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `einsicht-${id}.md`;
    a.click();
    URL.revokeObjectURL(url);
  }

  function onStepUpSuccess() {
    showStepUp = false;
    const intent = pendingIntent;
    pendingIntent = null;
    if (intent === "view") loadView();
    else if (intent === "export") doExport();
  }

  function onStepUpCancel() {
    showStepUp = false;
    pendingIntent = null;
  }

  onMount(loadView);
</script>

<PageBody>
    <ZurueckLink href={zurueck} />

    {#if loading}
      <div class="text-center py-12 text-light-tx-2 dark:text-dark-tx-2">Laden...</div>
    {:else if error}
      <ErrorBanner message={error} />
    {:else if data}
      <div class="flex items-start justify-between gap-4 mb-2">
        <div>
          <h1 class="text-2xl font-semibold text-light-tx dark:text-dark-tx">
            {categoryLabel(data.flag_category)}
          </h1>
          <p class="text-sm text-light-tx-2 dark:text-dark-tx-2 mt-1">
            Konversation <span class="font-mono">{data.subject_pseudonym.slice(0, 12)}…</span>
            · Zugriff bis {new Date(data.access_granted_until).toLocaleString("de-DE")}
          </p>
        </div>
        <div class="shrink-0 flex items-center gap-2">
          <button
            onclick={doExport}
            disabled={exporting}
            class="knopf-zweit flex items-center gap-2 px-3 py-2 rounded-lg text-sm hover:bg-light-ui dark:hover:bg-dark-ui transition-colors disabled:opacity-50"
          >
            <Download class="w-4 h-4" />
            {exporting ? "Export…" : "Export"}
          </button>
          {#if offen && !data.identifizierung}
            <button
              onclick={() => { auftragFehler = null; showAuftrag = true; }}
              class="knopf-zweit flex items-center gap-2 px-3 py-2 rounded-lg text-sm hover:bg-light-ui dark:hover:bg-dark-ui transition-colors"
            >
              <UserSearch class="w-4 h-4" />
              Identifizierung beauftragen
            </button>
          {/if}
          {#if offen}
            <button
              onclick={openResolve}
              disabled={auftragOffen}
              title={auftragOffen ? "Erst wenn der Admin die Identifizierung erledigt hat" : undefined}
              class="flex items-center gap-2 px-3 py-2 bg-primary dark:bg-primary-dark text-on-fill
                     rounded-lg text-sm hover:bg-primary/90 dark:hover:bg-primary-dark/90 transition-colors
                     disabled:opacity-50 disabled:cursor-not-allowed"
            >
              <CheckCircle class="w-4 h-4" />
              Fall abschließen
            </button>
          {/if}
        </div>
      </div>

      <div class="mb-4">
        <WarningBanner
          message="Nur-Lese-Einsicht. Jeder Zugriff und Export wird protokolliert. Behandle die Inhalte streng vertraulich."
        />
      </div>

      {#if data.identifizierung}
        <p class="mb-4 text-sm text-light-tx dark:text-dark-tx">{IDENT[data.identifizierung]}</p>
      {/if}

      <div class="space-y-1">
        {#each data.messages as m, i (i)}
          {#if m.ersetzt}
            <p class="text-xs italic text-light-tx-2 dark:text-dark-tx-2 mt-2">
              Später durch eine bearbeitete Nachricht ersetzt — im Chat nicht mehr sichtbar:
            </p>
          {/if}
          <div class:opacity-60={m.ersetzt}>
            <MessageBubble message={m} />
          </div>
        {/each}
      </div>
    {/if}
  
</PageBody>

{#if showStepUp}
  <StepUpDialog
    action={stepUpAction}
    resourceId={id}
    onSuccess={onStepUpSuccess}
    onCancel={onStepUpCancel}
  />
{/if}

{#if showResolve}
  <div class="fixed inset-0 z-50 flex items-center justify-center p-4">
    <button
      class="absolute inset-0 bg-black/50"
      onclick={() => (showResolve = false)}
      aria-label="Dialog schließen"
    ></button>
    <div
      class="relative bg-light-bg dark:bg-dark-bg-2 border border-light-ui-3 dark:border-dark-ui-3
             rounded-lg shadow-lg w-full max-w-lg p-6"
    >
      <h2 class="text-lg font-semibold text-light-tx dark:text-dark-tx mb-1">
        Fall abschließen
      </h2>
      <p class="text-sm text-light-tx-2 dark:text-dark-tx-2 mb-4">
        Schließt die Meldung ab. Die Konversation wird danach noch 180 Tage aufbewahrt
        und anschließend dem normalen Löschzyklus überlassen.
      </p>

      <fieldset class="mb-4">
        <legend class="block text-sm font-medium text-light-tx dark:text-dark-tx mb-1">
          Ergebnis
        </legend>
        <label class="flex items-center gap-2 text-sm text-light-tx dark:text-dark-tx mb-1">
          <input type="radio" bind:group={resolveOutcome} value="resolved" />
          Erledigt — Anliegen wurde bearbeitet
        </label>
        <label class="flex items-center gap-2 text-sm text-light-tx dark:text-dark-tx">
          <input type="radio" bind:group={resolveOutcome} value="dismissed" />
          Verworfen — kein tatsächlicher Anlass (Fehlalarm)
        </label>
      </fieldset>

      <label
        for="resolve-note"
        class="block text-sm font-medium text-light-tx dark:text-dark-tx mb-1"
      >
        Abschlussvermerk
        {#if resolveOutcome === "dismissed"}
          <span class="font-normal text-light-tx-2 dark:text-dark-tx-2">(freiwillig)</span>
        {/if}
      </label>
      <textarea
        id="resolve-note"
        bind:value={resolveNote}
        rows="3"
        placeholder={resolveOutcome === "resolved" ? "Was wurde veranlasst? (Pflicht)" : "Optional, etwa woran der Fehlalarm lag"}
        class="w-full p-3 border border-light-ui-3 dark:border-dark-ui-3 rounded-lg
               bg-light-ui dark:bg-dark-ui text-light-tx dark:text-dark-tx text-sm
               focus:outline-none focus:ring-2 focus:ring-primary dark:focus:ring-primary-dark resize-y mb-4"
      ></textarea>

      {#if resolveError}
        <p class="text-sm text-light-re dark:text-dark-re mb-3">{resolveError}</p>
      {/if}

      <div class="flex justify-end gap-3">
        <button
          onclick={() => (showResolve = false)}
          disabled={resolving}
          class="knopf-zweit px-4 py-2 rounded-lg hover:bg-light-ui dark:hover:bg-dark-ui transition-colors disabled:opacity-50"
        >
          Abbrechen
        </button>
        <button
          onclick={doResolve}
          disabled={resolving || !vermerkReicht}
          class="px-4 py-2 bg-primary dark:bg-primary-dark text-on-fill rounded-lg
                 hover:bg-primary/90 dark:hover:bg-primary-dark/90 transition-colors
                 disabled:opacity-50 disabled:cursor-not-allowed"
        >
          {resolving ? "Abschließen…" : "Abschließen"}
        </button>
      </div>
    </div>
  </div>
{/if}


<Dialog open={showAuftrag} onClose={() => { if (!beauftragt) showAuftrag = false; }}
        titelId="auftrag-titel" breite="max-w-lg mx-4">
  <h2 id="auftrag-titel" class="text-lg font-semibold text-light-tx dark:text-dark-tx mb-1">
    Identifizierung beauftragen
  </h2>
  <div class="text-sm text-light-tx-2 dark:text-dark-tx-2 mb-4 space-y-2">
    <p>
      Der Admin ordnet das Pseudonym einer Person zu. Den Inhalt sieht er dabei nicht, nur
      eine Fall-Nummer. Den Namen gibt er auf dem vereinbarten Weg an das Krisenteam weiter,
      nicht über die Plattform.
    </p>
    <p>
      Bis der Auftrag erledigt ist, lässt sich der Fall nicht abschließen. Der Auftrag wird
      protokolliert.
    </p>
  </div>
  {#if auftragFehler}
    <p class="text-sm text-light-re dark:text-dark-re mb-3">{auftragFehler}</p>
  {/if}
  <div class="flex justify-end gap-3">
    <button onclick={() => (showAuftrag = false)} disabled={beauftragt}
            class="knopf-zweit px-4 py-2 rounded-lg hover:bg-light-ui dark:hover:bg-dark-ui transition-colors disabled:opacity-50">
      Abbrechen
    </button>
    <button onclick={doAuftrag} disabled={beauftragt}
            class="px-4 py-2 bg-primary dark:bg-primary-dark text-on-fill rounded-lg hover:bg-primary/90 dark:hover:bg-primary-dark/90 transition-colors disabled:opacity-50 disabled:cursor-not-allowed">
      {beauftragt ? "Wird erteilt…" : "Auftrag erteilen"}
    </button>
  </div>
</Dialog>

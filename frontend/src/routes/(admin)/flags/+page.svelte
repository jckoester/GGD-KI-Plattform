<script>
  // Identifizierung (seit 0.85, Päckchen BV): Aufträge des Krisenteams an die Admins.
  // Bis 0.84 lagen hier die Krisen-Meldungen; die gehören jetzt dem Krisenteam (`/review`).
  // Der Admin sieht keinen Inhalt, keine Kategorie, kein Pseudonym (F3) — nur die
  // Fall-Nummer für das Skript `krisenfall_zuordnen.py` und das Datum.
  import PageBody from "$lib/components/PageBody.svelte";
  import Dialog from "$lib/components/Dialog.svelte";
  import { onMount } from "svelte";
  import { UserSearch } from "@lucide/svelte";
  import { getIdentificationOrders, markIdentificationDone } from "$lib/api.js";
  import { refreshCrisisAlerts } from "$lib/stores/crisisAlerts.js";
  import { user } from "$lib/stores/user.js";
  import { kennung } from "$lib/zuschlag.js";
  import ErrorBanner from "$lib/components/ErrorBanner.svelte";

  let items = $state([]);
  let loading = $state(true);
  let error = $state(null);

  let erledigen = $state(null); // der Auftrag
  let ergebnis = $state("treffer");
  let sendet = $state(false);
  let erledigenFehler = $state(null);

  let meineKennung = $derived(kennung($user?.pseudonym) ?? "<deine Kennung>");

  function befehl(nummer) {
    return (
      "cat kontonamen.txt | docker compose exec -T backend \\\n" +
      `    python scripts/krisenfall_zuordnen.py --fall ${nummer} --admin "${meineKennung}"`
    );
  }

  async function load() {
    loading = true;
    error = null;
    try {
      items = (await getIdentificationOrders()).items;
    } catch (e) {
      error = e.message ?? "Aufträge konnten nicht geladen werden.";
      items = [];
    } finally {
      loading = false;
    }
  }

  function fragErledigt(a) {
    erledigen = a;
    ergebnis = "treffer";
    erledigenFehler = null;
  }

  async function doErledigt() {
    if (!erledigen || sendet) return;
    sendet = true;
    erledigenFehler = null;
    try {
      await markIdentificationDone(erledigen.id, ergebnis);
      erledigen = null;
      refreshCrisisAlerts();
      await load();
    } catch (e) {
      erledigenFehler = e.message ?? "Das ließ sich nicht speichern.";
    } finally {
      sendet = false;
    }
  }

  function fmtDate(s) {
    return new Date(s).toLocaleString("de-DE");
  }

  onMount(load);
</script>

<PageBody>
  <div class="flex items-center gap-2 mb-2 text-light-tx dark:text-dark-tx">
    <UserSearch class="w-6 h-6" />
    <h1 class="text-2xl font-semibold">Identifizierung</h1>
  </div>
  <p class="text-sm text-light-tx-2 dark:text-dark-tx-2 mb-6 max-w-prose">
    Aufträge des Krisenteams: Es braucht die Person hinter dem Pseudonym eines Krisenfalls.
    Du siehst nur die Fall-Nummer, keinen Inhalt. Zugeordnet wird auf dem Server mit dem
    Skript unten; danach gibst du den Namen auf dem vereinbarten Weg an das Krisenteam und
    meldest den Auftrag hier als erledigt. Den Ablauf beschreibt die Admin-Doku
    (Inhaltsmoderation, Abschnitt E).
  </p>

  {#if error}
    <ErrorBanner message={error} />
  {/if}

  {#if loading}
    <div class="text-center py-8 text-light-tx-2 dark:text-dark-tx-2">Laden...</div>
  {:else if items.length === 0}
    <div class="text-center py-12 text-light-tx-2 dark:text-dark-tx-2 text-sm">
      Derzeit keine offenen Aufträge.
    </div>
  {:else}
    <div class="space-y-3">
      {#each items as a (a.id)}
        <div class="border border-light-ui-3 dark:border-dark-ui-3 rounded-lg p-4 bg-light-ui dark:bg-dark-ui">
          <div class="flex flex-wrap items-center justify-between gap-3 mb-3">
            <div class="text-sm text-light-tx dark:text-dark-tx">
              Fall <span class="font-mono font-semibold">{a.fall_nummer}</span>
              <span class="text-light-tx-2 dark:text-dark-tx-2">· beauftragt am {fmtDate(a.erteilt_am)}</span>
            </div>
            <button onclick={() => fragErledigt(a)}
                    class="px-3 py-1.5 bg-primary dark:bg-primary-dark text-on-fill rounded-lg text-sm hover:bg-primary/90 dark:hover:bg-primary-dark/90 transition-colors">
              Erledigt melden
            </button>
          </div>
          <pre class="text-xs font-mono whitespace-pre-wrap break-all p-3 rounded bg-light-bg dark:bg-dark-bg text-light-tx dark:text-dark-tx border border-light-ui-3 dark:border-dark-ui-3">{befehl(a.fall_nummer)}</pre>
        </div>
      {/each}
    </div>
  {/if}
</PageBody>

<Dialog open={!!erledigen} onClose={() => { if (!sendet) erledigen = null; }}
        titelId="erledigt-titel" breite="max-w-lg mx-4">
  {#if erledigen}
    <h2 id="erledigt-titel" class="text-lg font-semibold text-light-tx dark:text-dark-tx mb-1">
      Fall {erledigen.fall_nummer}: erledigt melden
    </h2>
    <p class="text-sm text-light-tx-2 dark:text-dark-tx-2 mb-4">
      Gespeichert wird nur, ob es einen Treffer gab — kein Name. Melde erst, wenn das
      Krisenteam das Ergebnis hat.
    </p>
    <fieldset class="mb-5">
      <legend class="sr-only">Ergebnis</legend>
      <label class="flex items-center gap-2 text-sm text-light-tx dark:text-dark-tx mb-1">
        <input type="radio" bind:group={ergebnis} value="treffer" />
        Treffer — Person ermittelt und weitergegeben
      </label>
      <label class="flex items-center gap-2 text-sm text-light-tx dark:text-dark-tx">
        <input type="radio" bind:group={ergebnis} value="kein_treffer" />
        Kein Treffer unter den geprüften Konten
      </label>
    </fieldset>
    {#if erledigenFehler}
      <p class="text-sm text-light-re dark:text-dark-re mb-3">{erledigenFehler}</p>
    {/if}
    <div class="flex justify-end gap-3">
      <button onclick={() => (erledigen = null)} disabled={sendet}
              class="knopf-zweit px-4 py-2 rounded-lg hover:bg-light-ui dark:hover:bg-dark-ui transition-colors disabled:opacity-50">
        Abbrechen
      </button>
      <button onclick={doErledigt} disabled={sendet}
              class="px-4 py-2 bg-primary dark:bg-primary-dark text-on-fill rounded-lg hover:bg-primary/90 dark:hover:bg-primary-dark/90 transition-colors disabled:opacity-50 disabled:cursor-not-allowed">
        {sendet ? "Speichert…" : "Erledigt melden"}
      </button>
    </div>
  {/if}
</Dialog>

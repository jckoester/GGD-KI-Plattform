<script>
  /**
   * Handabgleich mit dem Stundenplan (UP-8, Schritt 10b).
   *
   * Warum es diesen Knopf gibt: Vertretungen werden an der Schule erst wenige Minuten vor
   * Unterrichtsbeginn eingetragen, weitere im Lauf des Vormittags. Der nächtliche Cron
   * sieht sie erst am Folgetag — bei Ausfall verkraftbar, bei Verlegungen nicht.
   *
   * Eine Komponente für beide Orte (Jahresplan und Profil), damit Aussehen und Verhalten
   * nicht auseinanderlaufen. `kompakt` schaltet auf die schmale Fassung für die
   * Werkzeugleiste des Jahresplans.
   *
   * **Seit 0.93 (F, Schritt 8) ohne Vorschau:** Der Knopf gleicht sofort ab und zeigt danach
   * „Was sich geändert hat“. Die Vorschau von 0.80 bot keine echte Wahl — der nächtliche Lauf
   * schrieb dieselben Änderungen. Gibt es nichts zu zeigen, genügt die Meldung am Knopf.
   * `groupId` (im Planer) stellt die Zeilen dieser Gruppe nach oben; gezeigt werden alle,
   * weil auch alle übernommen werden.
   */
  import { RefreshCw, X } from "@lucide/svelte";
  import { getSyncStatus, runTimetableSync, updateSlot } from "$lib/api.js";
  import {
    abgleichUebersicht,
    abgleichZusammenfassung,
    fehlendesRaster,
    uebersichtHatInhalt,
  } from "$lib/stundenplan_abgleich.js";
  import AbgleichErgebnisDialog from "./AbgleichErgebnisDialog.svelte";
  import { onMount } from "svelte";
  import ErrorBanner from "./ErrorBanner.svelte";
  import SuccessBanner from "./SuccessBanner.svelte";
  import WarningBanner from "./WarningBanner.svelte";

  let { kompakt = false, onFertig = null, groupId = null } = $props();

  let status = $state({ configured: false, kuerzel: null, letzter_lauf: null });
  let laeuft = $state(false);
  let fehler = $state("");
  let ergebnis = $state(null);

  onMount(async () => {
    status = await getSyncStatus();
  });

  // Übersicht „Was sich geändert hat“ nach dem Abgleich.
  let dialogOffen = $state(false);

  // Nur kompakt: die schwebende Meldung. Ein Erfolg verschwindet von selbst, ein Fehler
  // bleibt, bis man ihn schließt — er verlangt, dass man etwas tut.
  let meldungOffen = $state(false);
  let ausblenden = null;
  $effect(() => {
    if (!kompakt) return;
    clearTimeout(ausblenden);
    if (ergebnis && !fehler && !fehlendesRaster(ergebnis) && meldungOffen && !dialogOffen) {
      ausblenden = setTimeout(() => (meldungOffen = false), 8000);
    }
    return () => clearTimeout(ausblenden);
  });

  async function abgleichen() {
    laeuft = true;
    fehler = "";
    ergebnis = null;
    meldungOffen = true;
    try {
      ergebnis = await runTimetableSync(1);
      status = await getSyncStatus();
      // Der Jahresplan muss sich neu laden — die Slot-Kategorien können sich geändert
      // haben, und eine Anzeige, die den alten Stand zeigt, ist schlimmer als keine.
      onFertig?.(ergebnis);
      dialogOffen = !fehlendesRaster(ergebnis) && uebersichtHatInhalt(abgleichUebersicht(ergebnis));
    } catch (err) {
      fehler = err.message;
    } finally {
      laeuft = false;
    }
  }

  // Eine festgehaltene Stunde freigeben und gleich neu abgleichen, damit der Stundenplan sie
  // übernimmt. Ohne den zweiten Lauf bliebe die Änderung bis zur Nacht aus.
  async function entsperren(slotId) {
    laeuft = true;
    fehler = "";
    try {
      await updateSlot(slotId, { pinned: false });
      ergebnis = await runTimetableSync(1);
      status = await getSyncStatus();
      onFertig?.(ergebnis);
    } catch (err) {
      fehler = err.message;
    } finally {
      laeuft = false;
    }
  }

  function schliessen() {
    dialogOffen = false;
  }

  function zeitpunkt(iso) {
    if (!iso) return null;
    const d = new Date(iso);
    const minuten = Math.round((Date.now() - d.getTime()) / 60000);
    if (minuten < 1) return "gerade eben";
    if (minuten < 60) return `vor ${minuten} min`;
    if (minuten < 24 * 60) return `vor ${Math.round(minuten / 60)} h`;
    return d.toLocaleDateString("de-DE", {
      day: "2-digit",
      month: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
    });
  }

  const letzter = $derived(status?.letzter_lauf ?? null);
  const zuletzt = $derived(zeitpunkt(letzter?.last_sync_at));

  // Fehlerzustände des letzten Laufs — der Cron scheitert unbemerkt, wenn ihn niemand
  // anzeigt. `ok` und `kein_kuerzel` sind keine Störung.
  const STATUSTEXT = {
    nicht_erreichbar: "Der Stundenplan war beim letzten Lauf nicht erreichbar.",
    anmeldung_fehlgeschlagen: "Die Anmeldung am Stundenplan ist fehlgeschlagen.",
    fehler: "Der letzte Abgleich ist fehlgeschlagen.",
  };
  const stoerung = $derived(STATUSTEXT[letzter?.status] ?? null);

  // Die Sätze stehen im Modul: `geaendert` zählt seit dem 22.09.2026 geänderte **und**
  // angelegte Stunden, und eine neue Stunde in der Jahresplanung ist etwas anderes als
  // eine umgestellte.
  const zusammenfassung = abgleichZusammenfassung;

</script>

{#if status.configured && status.kuerzel}
  {#if kompakt}
    <button
      onclick={abgleichen}
      disabled={laeuft}
      title={zuletzt ? `Zuletzt abgeglichen: ${zuletzt}` : "Noch nicht abgeglichen"}
      class="knopf-zweit flex items-center gap-1.5 px-3 py-1.5 text-sm rounded-lg hover:bg-light-bg-2 dark:hover:bg-dark-bg-2 transition-colors disabled:opacity-50"
    >
      <RefreshCw class="w-3.5 h-3.5 {laeuft ? 'animate-spin' : ''}" />
      Stundenplan
    </button>
  {:else}
    <div class="flex flex-wrap items-center gap-3">
      <button
        onclick={abgleichen}
        disabled={laeuft}
        class="inline-flex items-center gap-2 px-4 py-2 rounded-lg
               bg-primary dark:bg-primary-dark text-on-fill disabled:opacity-50"
      >
        <RefreshCw class="w-4 h-4 {laeuft ? 'animate-spin' : ''}" />
        Jetzt abgleichen
      </button>
      <span class="text-sm text-light-tx-2 dark:text-dark-tx-2">
        {#if zuletzt}
          Zuletzt abgeglichen {zuletzt}{#if letzter?.changed}, {letzter.changed} Stunden
            geändert{/if}.
        {:else}
          Noch nicht abgeglichen.
        {/if}
      </span>
    </div>
  {/if}

  {#snippet meldung()}
    {#if fehler}
      <ErrorBanner message={fehler} />
    {:else if stoerung && !ergebnis && !kompakt}
      <WarningBanner message={stoerung} />
    {:else if ergebnis && fehlendesRaster(ergebnis)}
      <WarningBanner message={fehlendesRaster(ergebnis)} />
    {:else if ergebnis}
      <SuccessBanner message={zusammenfassung(ergebnis)} />
    {/if}
  {/snippet}

  {#if kompakt}
    <!-- In der Werkzeugleiste des Planers stünde die Meldung rechts neben dem Knopf und damit
         meist außerhalb des Bildschirms (Jan, 02.12.2026) — deshalb schwebend unten rechts.
         Die Störung des letzten Laufs steht dort nicht: Sie ist kein Ergebnis dieses Klicks. -->
    {#if meldungOffen && (fehler || ergebnis)}
      <div class="fixed bottom-4 right-4 z-40 w-[min(24rem,calc(100vw-2rem))] shadow-lg rounded-lg"
           role="status" aria-live="polite">
        <!-- Die Banner bringen ihren Abstand nach unten mit; hier stört er, und rechts braucht
             das Schließen Platz. -->
        <div class="relative [&>div]:mb-0 [&>div]:pr-10">
          {@render meldung()}
          <button
            onclick={() => (meldungOffen = false)}
            class="absolute top-2 right-2 p-1 rounded text-light-tx-2 dark:text-dark-tx-2
                   hover:bg-light-bg-2 dark:hover:bg-dark-bg-2"
            aria-label="Meldung schließen"
          ><X size={14} /></button>
        </div>
      </div>
    {/if}
  {:else if fehler || (stoerung && !ergebnis) || ergebnis}
    <div class="mt-3">{@render meldung()}</div>
  {/if}

  <AbgleichErgebnisDialog
    open={dialogOffen}
    {ergebnis}
    {laeuft}
    eigeneGruppe={groupId}
    onEntsperren={entsperren}
    onClose={schliessen}
  />
{/if}

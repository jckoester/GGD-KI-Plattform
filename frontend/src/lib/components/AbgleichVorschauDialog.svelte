<script>
  /**
   * Vorschau des Stundenplan-Abgleichs (F, 0.80): was übernommen würde — und nach dem
   * Übernehmen, was tatsächlich geschah. Der Server rechnet beim Übernehmen neu; der
   * Vertretungsplan kann sich zwischen Vorschau und Klick geändert haben.
   */
  import Dialog from "./Dialog.svelte";
  import { vorschauZeilen } from "$lib/stundenplan_abgleich.js";
  import { myTeachingGroups } from "$lib/stores/myGroups.js";

  let {
    open = false,
    ergebnis = null,
    uebernommen = false,
    laeuft = false,
    eigeneGruppe = null,
    onUebernehmen,
    onClose,
  } = $props();

  const namen = $derived(new Map($myTeachingGroups.map((g) => [g.id, g.name])));
  const zeilen = $derived(
    vorschauZeilen(ergebnis, {
      name: (id) => namen.get(id) ?? `Gruppe ${id}`,
      eigeneGruppe,
    }),
  );
</script>

{#snippet liste(titel, eintraege)}
  {#if eintraege.length}
    <h3 class="mt-4 text-sm font-semibold text-light-tx dark:text-dark-tx">{titel}</h3>
    <ul class="mt-1 space-y-1 text-sm text-light-tx-2 dark:text-dark-tx-2">
      {#each eintraege as z, i (i)}
        <li class={z.eigene ? "text-light-tx dark:text-dark-tx" : ""}>
          {#if z.tag}<span class="tabular-nums">{z.tag}</span>{/if}{#if z.stunde}, {z.stunde}. Std.{/if}
          {#if z.gruppe}{z.tag ? " · " : ""}<span class="font-medium">{z.gruppe}</span>{/if}: {z.text}
        </li>
      {/each}
    </ul>
  {/if}
{/snippet}

<Dialog {open} {onClose} titelId="abgleich-vorschau-titel" breite="max-w-2xl">
  <h2 id="abgleich-vorschau-titel" class="text-lg font-semibold text-light-tx dark:text-dark-tx">
    {uebernommen ? "Aus dem Stundenplan übernommen" : "Abgleich mit dem Stundenplan"}
  </h2>
  {#if !uebernommen}
    <p class="mt-2 text-sm text-light-tx-2 dark:text-dark-tx-2">
      Das würde in deine Planung übernommen. Noch ist nichts geändert.
    </p>
  {/if}
  <div class="max-h-[60vh] overflow-y-auto">
    {@render liste(uebernommen ? "Geändert" : "Wird übernommen", zeilen.aenderungen)}
    {@render liste("Verlegungen", zeilen.verlegungen)}
    {@render liste("Nicht angefasst", zeilen.nichtAngefasst)}
    {@render liste("Zum Halbjahr", zeilen.halbjahr)}
    {#if uebernommen && !zeilen.aenderungen.length}
      <p class="mt-4 text-sm text-light-tx-2 dark:text-dark-tx-2">
        Inzwischen war nichts mehr zu ändern.
      </p>
    {/if}
  </div>
  <div class="mt-5 flex justify-end gap-2">
    {#if uebernommen}
      <button
        onclick={onClose}
        data-autofocus
        class="px-3 py-1.5 text-sm rounded-lg bg-primary dark:bg-primary-dark text-on-fill font-medium hover:opacity-90"
      >Schließen</button>
    {:else}
      <button
        onclick={onClose}
        class="px-3 py-1.5 text-sm rounded-lg border border-light-ui-3 dark:border-dark-ui-3
               text-light-tx-2 dark:text-dark-tx-2 hover:bg-light-bg-2 dark:hover:bg-dark-bg-2"
      >Abbrechen</button>
      <button
        onclick={onUebernehmen}
        disabled={laeuft}
        data-autofocus
        class="px-3 py-1.5 text-sm rounded-lg bg-primary dark:bg-primary-dark text-on-fill font-medium
               hover:opacity-90 disabled:opacity-50"
      >{laeuft ? "Wird übernommen …" : "Übernehmen"}</button>
    {/if}
  </div>
</Dialog>

<script>
  /**
   * „Was sich geändert hat“ — die Übersicht nach dem Abgleich mit dem Stundenplan (F, Schritt 8).
   *
   * Bis 0.93 fragte ein Dialog vor dem Übernehmen. Eine echte Wahl war das nicht, denn der
   * nächtliche Lauf schrieb dieselben Änderungen ohnehin. Jetzt zeigt die Übersicht nur, was
   * geschah. Handeln kann die Lehrkraft dort, wo der Abgleich nichts geändert hat, weil sie die
   * Stunde festgehalten hat: „Termin entsperren“ hebt das auf und gleicht neu ab.
   */
  import Dialog from "./Dialog.svelte";
  import { abgleichUebersicht } from "$lib/stundenplan_abgleich.js";
  import { myTeachingGroups } from "$lib/stores/myGroups.js";

  let {
    open = false,
    ergebnis = null,
    eigeneGruppe = null,
    laeuft = false,
    onEntsperren,
    onClose,
  } = $props();

  const namen = $derived(new Map($myTeachingGroups.map((g) => [g.id, g.name])));
  const gruppen = $derived(
    abgleichUebersicht(ergebnis, {
      name: (id) => namen.get(id) ?? `Gruppe ${id}`,
      eigeneGruppe,
    }),
  );
</script>

<Dialog {open} {onClose} titelId="abgleich-ergebnis-titel" breite="max-w-2xl">
  <h2 id="abgleich-ergebnis-titel" class="text-lg font-semibold text-light-tx dark:text-dark-tx">
    Was sich geändert hat
  </h2>
  <p class="mt-1 text-sm text-light-tx-2 dark:text-dark-tx-2">
    Der Stundenplan ist in deine Planung übernommen.
  </p>

  <div class="mt-2 max-h-[60vh] overflow-y-auto overflow-x-hidden">
    {#each gruppen as g (g.titel)}
      <h3 class="mt-4 text-sm font-semibold text-light-tx dark:text-dark-tx">{g.titel}</h3>
      <ul class="mt-1 space-y-2 text-sm">
        {#each g.zeilen as z, i (i)}
          <li class="min-w-0 break-words">
            <div class="text-light-tx dark:text-dark-tx">
              {#if z.tag}<span class="font-medium tabular-nums">{z.tag}</span>{/if}{#if z.stunde}<span class="font-medium">, {z.stunde}. Stunde</span>{/if}{#if z.gruppe}<span class="text-light-tx-2 dark:text-dark-tx-2">{z.tag ? " · " : ""}{z.gruppe}</span>{/if}
            </div>
            <div class="text-light-tx-2 dark:text-dark-tx-2">{z.text}</div>
            {#if z.aktion === "entsperren" && z.slot_id}
              <button
                type="button"
                onclick={() => onEntsperren?.(z.slot_id)}
                disabled={laeuft}
                class="knopf-zweit mt-1 px-2.5 py-1 text-xs rounded-md disabled:opacity-50"
              >Termin entsperren</button>
            {/if}
          </li>
        {/each}
      </ul>
    {/each}
  </div>

  <div class="mt-5 flex justify-end">
    <button
      onclick={onClose}
      data-autofocus
      class="px-3 py-1.5 text-sm rounded-lg bg-primary dark:bg-primary-dark text-on-fill font-medium hover:opacity-90"
    >Schließen</button>
  </div>
</Dialog>

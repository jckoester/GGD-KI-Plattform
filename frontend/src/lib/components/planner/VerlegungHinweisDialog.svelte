<script>
  /**
   * Der Hinweis „Verlegung mit Inhalt“ (0.93.0) öffnet diesen Dialog. Der Assistent hat hier
   * einen eigenen Knopf; daneben steht die Entscheidung, die Inhalte entfallen zu lassen.
   */
  import { datumKurz } from '$lib/verlegung.js'
  import Dialog from '$lib/components/Dialog.svelte'

  const {
    open = false,
    hinweis = null,
    assistentHref = null,
    onVerschieben,
    onEntfallen,
    onClose,
    fokusZurueck = null,
  } = $props()
</script>

{#if open && hinweis}
  <Dialog open {onClose} {fokusZurueck} titelId="verlegung-hinweis-titel" breite="max-w-md">
    <h2 id="verlegung-hinweis-titel" class="text-base font-semibold text-light-tx dark:text-dark-tx mb-1">
      Verlegung
    </h2>
    <p class="text-sm text-light-tx-2 dark:text-dark-tx-2 mb-4">
      Die Stunde am {datumKurz(hinweis.datum)}, {hinweis.start_period}. Stunde, ist auf den
      {datumKurz(hinweis.ziel_datum)}, {hinweis.ziel_start_period}. Stunde, verlegt. Die Inhalte stehen noch an der alten Stunde.
    </p>

    <div class="flex flex-col gap-2 mb-4">
      <button
        onclick={() => onVerschieben(hinweis)}
        class="px-4 py-2 text-sm rounded-lg font-medium bg-primary dark:bg-primary-dark text-on-fill hover:opacity-90 transition-opacity"
      >Inhalte verschieben</button>
      {#if assistentHref}
        <a
          href={assistentHref}
          class="px-4 py-2 text-sm rounded-lg font-medium text-center bg-primary dark:bg-primary-dark text-on-fill hover:opacity-90 transition-opacity"
        >Inhalte verschieben (Assistent)</a>
      {/if}
      <button
        onclick={() => onEntfallen(hinweis)}
        class="knopf-zweit px-4 py-2 text-sm rounded-lg"
      >Inhalte entfallen lassen</button>
    </div>

    <div class="flex justify-end">
      <button
        onclick={onClose}
        class="px-4 py-2 text-sm rounded-lg text-light-tx-2 dark:text-dark-tx-2 hover:bg-light-bg-2 dark:hover:bg-dark-bg-2 transition-colors"
      >Schließen</button>
    </div>
  </Dialog>
{/if}

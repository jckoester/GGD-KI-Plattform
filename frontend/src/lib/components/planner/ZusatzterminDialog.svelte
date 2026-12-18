<script>
  /**
   * Eine zusätzliche Stunde anlegen (0.93.0): eine Stunde, die der Stundenplan nicht kennt.
   * Sie entsteht leer; den Inhalt bringt die Lehrkraft selbst hinein.
   */
  import { zielEingabeFehler, datumKurz } from '$lib/verlegung.js'
  import Dialog from '$lib/components/Dialog.svelte'
  import ErrorBanner from '$lib/components/ErrorBanner.svelte'

  const { open = false, gruppenname = '', fehler = null, onConfirm, onClose } = $props()

  let datum = $state('')
  let stunde = $state('')
  let notiz = $state('')
  let arbeitet = $state(false)
  let formFehler = $state(null)

  $effect(() => {
    if (open) {
      datum = ''
      stunde = ''
      notiz = ''
      formFehler = null
      arbeitet = false
    }
  })

  async function bestaetigen() {
    formFehler = zielEingabeFehler({ datum, stunde })
    if (formFehler) return
    arbeitet = true
    try {
      await onConfirm({ datum, start_period: Number(stunde), notiz: notiz.trim() || null })
    } finally {
      arbeitet = false
    }
  }

  const eingabeKlasse = `w-full px-3 py-2 text-sm bg-light-bg-2 dark:bg-dark-bg-2 border border-light-ui-3 dark:border-dark-ui-3
    rounded-lg text-light-tx dark:text-dark-tx outline-none focus:border-primary dark:focus:border-primary-dark transition-colors`
</script>

{#if open}
  <Dialog open {onClose} titelId="zusatz-dialog-titel" breite="max-w-md">
    <h2 id="zusatz-dialog-titel" class="text-base font-semibold text-light-tx dark:text-dark-tx mb-1">
      Zusätzliche Stunde
    </h2>
    <p class="text-sm text-light-tx-2 dark:text-dark-tx-2 mb-4">
      Eine Stunde {gruppenname ? `für ${gruppenname}` : ''}, die im Stundenplan nicht steht. Sie wird leer angelegt.
      {datum ? `Am ${datumKurz(datum)}.` : ''}
    </p>

    <div class="grid grid-cols-2 gap-3 mb-4">
      <div>
        <label for="zusatz-datum" class="block text-xs font-medium text-light-tx-2 dark:text-dark-tx-2 mb-1">Termin</label>
        <input id="zusatz-datum" type="date" bind:value={datum} class={eingabeKlasse} />
      </div>
      <div>
        <label for="zusatz-stunde" class="block text-xs font-medium text-light-tx-2 dark:text-dark-tx-2 mb-1">Stunde</label>
        <input id="zusatz-stunde" type="number" min="1" bind:value={stunde} class={eingabeKlasse} />
      </div>
    </div>

    <div class="mb-4">
      <label for="zusatz-notiz" class="block text-xs font-medium text-light-tx-2 dark:text-dark-tx-2 mb-1">
        Grund <span class="font-normal">(optional)</span>
      </label>
      <textarea id="zusatz-notiz" bind:value={notiz} rows="2" placeholder="z.B. Zusatztermin Förderung"
        class="{eingabeKlasse} resize-y"></textarea>
    </div>

    {#if formFehler}
      <p class="text-sm text-light-re dark:text-dark-re mb-3">{formFehler}</p>
    {/if}
    {#if fehler}
      <ErrorBanner message={fehler} />
    {/if}

    <div class="flex justify-end gap-3">
      <button
        onclick={onClose}
        disabled={arbeitet}
        class="px-4 py-2 text-sm rounded-lg text-light-tx-2 dark:text-dark-tx-2 hover:bg-light-bg-2 dark:hover:bg-dark-bg-2 transition-colors disabled:opacity-50"
      >
        Abbrechen
      </button>
      <button
        onclick={bestaetigen}
        disabled={arbeitet}
        class="px-4 py-2 text-sm rounded-lg font-medium bg-primary dark:bg-primary-dark text-on-fill hover:opacity-90 transition-opacity disabled:opacity-50 disabled:cursor-not-allowed"
      >
        {arbeitet ? 'Einen Moment…' : 'Anlegen'}
      </button>
    </div>
  </Dialog>
{/if}

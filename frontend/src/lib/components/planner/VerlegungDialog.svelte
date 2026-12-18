<script>
  /**
   * Eine Verlegung von Hand eintragen (0.93.0): Die Stunde entfällt, ihr Termin wird der neue.
   *
   * Der Server prüft, ob der Zieltermin frei ist (leer oder fehlend); seine Meldung steht im
   * Dialog. Die Inhalte bewegt dieser Dialog nicht — das macht der Assistent.
   */
  import { zielEingabeFehler, datumKurz } from '$lib/verlegung.js'
  import Dialog from '$lib/components/Dialog.svelte'
  import ErrorBanner from '$lib/components/ErrorBanner.svelte'

  const { open = false, ursprung = null, fehler = null, onConfirm, onClose, fokusZurueck = null } = $props()

  let datum = $state('')
  let stunde = $state('')
  let notiz = $state('')
  let arbeitet = $state(false)
  let formFehler = $state(null)

  // Jedes Öffnen beginnt leer: Ein Zieltermin soll bewusst gewählt werden.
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
      await onConfirm({ ziel_datum: datum, ziel_start_period: Number(stunde), notiz: notiz.trim() || null })
    } finally {
      arbeitet = false
    }
  }

  const eingabeKlasse = `w-full px-3 py-2 text-sm bg-light-bg-2 dark:bg-dark-bg-2 border border-light-ui-3 dark:border-dark-ui-3
    rounded-lg text-light-tx dark:text-dark-tx outline-none focus:border-primary dark:focus:border-primary-dark transition-colors`
</script>

{#if open && ursprung}
  <Dialog open {onClose} {fokusZurueck} titelId="verlegung-dialog-titel" breite="max-w-md">
    <h2 id="verlegung-dialog-titel" class="text-base font-semibold text-light-tx dark:text-dark-tx mb-1">
      Verlegen
    </h2>
    <p class="text-sm text-light-tx-2 dark:text-dark-tx-2 mb-4">
      Die Stunde am {datumKurz(ursprung.date)}, {ursprung.start_period}. Stunde, findet an einem anderen Termin statt.
      Ist der Zieltermin in deiner Planung leer oder fehlt er, wird er angelegt.
    </p>

    <div class="grid grid-cols-2 gap-3 mb-4">
      <div>
        <label for="verlegung-datum" class="block text-xs font-medium text-light-tx-2 dark:text-dark-tx-2 mb-1">Neuer Termin</label>
        <input id="verlegung-datum" type="date" bind:value={datum} class={eingabeKlasse} />
      </div>
      <div>
        <label for="verlegung-stunde" class="block text-xs font-medium text-light-tx-2 dark:text-dark-tx-2 mb-1">Stunde</label>
        <input id="verlegung-stunde" type="number" min="1" bind:value={stunde} class={eingabeKlasse} />
      </div>
    </div>

    <div class="mb-4">
      <label for="verlegung-notiz" class="block text-xs font-medium text-light-tx-2 dark:text-dark-tx-2 mb-1">
        Grund <span class="font-normal">(optional)</span>
      </label>
      <textarea id="verlegung-notiz" bind:value={notiz} rows="2" placeholder="z.B. Klassenarbeit verschoben"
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
        {arbeitet ? 'Einen Moment…' : 'Verlegen'}
      </button>
    </div>
  </Dialog>
{/if}

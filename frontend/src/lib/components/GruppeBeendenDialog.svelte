<script>
  /**
   * „Zum Halbjahr beenden“ (Päckchen BT, F6/F8) — bestätigen, setzen, Ergebnis melden.
   *
   * Das Ende ist der Tag vor dem Halbjahreswechsel. Bis dahin läuft die Gruppe weiter; danach
   * steht sie unter den früheren Gruppen. Ihre Termine nach dem Ende sichert und entfernt der
   * Server (`PATCH /groups/teaching/{id}/ende`), das Zurücknehmen holt sie wieder.
   */
  import Dialog from '$lib/components/Dialog.svelte'
  import ErrorBanner from '$lib/components/ErrorBanner.svelte'
  import { setGruppenEnde } from '$lib/api.js'
  import { refreshMyGroups } from '$lib/stores/myGroups.js'
  import { ladeSchuljahr, schoolYear } from '$lib/stores/schoolYear.js'
  import { endeZumHalbjahr } from '$lib/gruppe_ende.js'
  import { datumKurz } from '$lib/planung_archiv.js'

  const { open = false, gruppe = null, onClose, onFertig = null } = $props()

  let laeuft = $state(false)
  let fehler = $state(null)

  $effect(() => {
    if (open) {
      fehler = null
      ladeSchuljahr()
    }
  })

  const ende = $derived(endeZumHalbjahr($schoolYear?.halbjahreswechsel))

  async function beenden() {
    if (!gruppe || !ende) return
    laeuft = true
    fehler = null
    try {
      const antwort = await setGruppenEnde(gruppe.id, ende)
      await refreshMyGroups()
      onFertig?.(antwort)
      onClose?.()
    } catch (err) {
      fehler = err.message || 'Das Ende konnte nicht gespeichert werden'
    } finally {
      laeuft = false
    }
  }
</script>

<Dialog {open} {onClose} titelId="gruppe-beenden-titel">
  <h2 id="gruppe-beenden-titel" class="text-lg font-semibold text-light-tx dark:text-dark-tx">
    „{gruppe?.name}“ zum Halbjahr beenden?
  </h2>
  {#if ende}
    <div class="mt-3 space-y-2 text-sm text-light-tx-2 dark:text-dark-tx-2">
      <p>
        Die Gruppe läuft bis zum <strong class="text-light-tx dark:text-dark-tx">{datumKurz(ende)}</strong>.
        Danach steht sie unter den früheren Gruppen: Sie verschwindet aus „Planung“ und bei deinen
        Schüler:innen aus Fachliste und Chat. Ihre Chats bleiben lesbar.
      </p>
      <p>
        Die Termine des 2. Halbjahres werden gesichert und entfernt. Einheiten und Stundenentwürfe
        bleiben, du findest sie im Archiv.
      </p>
      <p>Du kannst das jederzeit zurücknehmen, dann kommen auch die Termine zurück.</p>
    </div>
  {:else}
    <p class="mt-3 text-sm text-light-tx-2 dark:text-dark-tx-2">Das Schuljahr wird geladen …</p>
  {/if}
  {#if fehler}
    <div class="mt-3"><ErrorBanner message={fehler} /></div>
  {/if}
  <div class="mt-5 flex justify-end gap-2">
    <button
      onclick={onClose}
      class="px-3 py-1.5 text-sm rounded-lg border border-light-ui-3 dark:border-dark-ui-3
             text-light-tx-2 dark:text-dark-tx-2 hover:bg-light-bg-2 dark:hover:bg-dark-bg-2"
    >Abbrechen</button>
    <button
      onclick={beenden}
      disabled={!ende || laeuft}
      data-autofocus
      class="px-3 py-1.5 text-sm rounded-lg bg-primary dark:bg-primary-dark text-on-fill font-medium
             hover:opacity-90 disabled:opacity-50"
    >{laeuft ? 'Wird gespeichert …' : 'Zum Halbjahr beenden'}</button>
  </div>
</Dialog>

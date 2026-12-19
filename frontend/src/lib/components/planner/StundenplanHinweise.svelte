<script>
  /**
   * „Was der Stundenplan geändert hat" — offene Folgen aus dem Abgleich, am Termin.
   *
   * Keine Benachrichtigung (Plan, Grundsatz 3): Die Liste steht nur im Planer der Gruppe.
   * Sie verschwindet, sobald die Lehrkraft erledigt hat, was offen war; gespeichert wird
   * dafür nichts. Die Knöpfe führen in den Assistenten oder bestätigen den Termin.
   */
  let {
    hinweise = [],
    hrefFuer = () => null,
    onErledigt = () => {},
    onVerschieben = () => {},
    onVerlegungGeprueft = () => {},
    onZurueckschieben = () => {},
    onRuecknahmeGeprueft = () => {},
  } = $props()

  const BESCHRIFTUNG = {
    ausfall_offen: 'Inhalte klären (Assistent)',
    verlegung_offen: 'Inhalte anpassen (Assistent)',
    verlegung_zurueckgenommen: 'Inhalte anpassen (Assistent)',
  }

  function tagKurz(iso) {
    const [, m, d] = (iso || '').split('-')
    return d ? `${+d}.${+m}.` : ''
  }
</script>

{#if hinweise.length}
  <section aria-labelledby="stundenplan-hinweise-titel" class="px-4 pt-2">
    <div class="rounded-lg border border-light-ui-3 dark:border-dark-ui-3 bg-light-bg-2 dark:bg-dark-bg-2 px-3 py-2 text-sm">
      <h2 id="stundenplan-hinweise-titel" class="font-semibold text-light-tx dark:text-dark-tx">
        Was der Stundenplan geändert hat
      </h2>
      <p class="text-xs text-light-tx-2 dark:text-dark-tx-2">
        Die Plattform benachrichtigt niemanden. Hier steht nur, was in der Planung noch offen ist.
      </p>
      <ul class="mt-2 space-y-2">
        {#each hinweise as h (h.slot_id + h.art)}
          <li class="flex flex-wrap items-center gap-x-3 gap-y-1">
            <span class="flex-1 min-w-0 text-light-tx dark:text-dark-tx">
              <span class="font-medium">{tagKurz(h.datum)}, {h.start_period}. Stunde:</span>
              {h.text}
            </span>
            {#if h.art === 'verlegung_offen'}
              <button
                type="button"
                onclick={() => onVerschieben(h)}
                class="flex-shrink-0 px-2.5 py-1 text-xs rounded-md bg-primary dark:bg-primary-dark text-on-fill font-medium hover:opacity-90 transition-opacity"
              >Inhalte verschieben</button>
            {/if}
            {#if h.art === 'verlegung_zurueckgenommen' && h.zurueck_moeglich}
              <button
                type="button"
                onclick={() => onZurueckschieben(h)}
                class="flex-shrink-0 px-2.5 py-1 text-xs rounded-md bg-primary dark:bg-primary-dark text-on-fill font-medium hover:opacity-90 transition-opacity"
              >Inhalte zurückschieben</button>
            {/if}
            {#if hrefFuer(h)}
              <a
                href={hrefFuer(h)}
                class="flex-shrink-0 px-2.5 py-1 text-xs rounded-md bg-primary dark:bg-primary-dark text-on-fill font-medium hover:opacity-90 transition-opacity"
              >{BESCHRIFTUNG[h.art] ?? 'Im Assistenten öffnen'}</a>
            {/if}
            {#if h.art === 'zurueckgenommen'}
              <button
                type="button"
                class="knopf-zweit flex-shrink-0 px-2.5 py-1 text-xs"
                onclick={() => onErledigt(h)}
              >Geprüft</button>
            {/if}
            {#if h.art === 'verlegung_offen'}
              <button
                type="button"
                class="knopf-zweit flex-shrink-0 px-2.5 py-1 text-xs"
                onclick={() => onVerlegungGeprueft(h)}
              >Geprüft, passt so</button>
            {/if}
            {#if h.art === 'verlegung_zurueckgenommen' && h.bleiben_moeglich}
              <button
                type="button"
                class="knopf-zweit flex-shrink-0 px-2.5 py-1 text-xs"
                onclick={() => onRuecknahmeGeprueft(h)}
              >Geprüft, bleibt hier</button>
            {/if}
          </li>
        {/each}
      </ul>
    </div>
  </section>
{/if}

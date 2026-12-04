<script>
    // Budgetbalken in Wochen-Segmenten (Päckchen AI, E29): ein Segment = ein Wochenbetrag;
    // nur Segmente mit Guthaben, gestreckt auf die ganze Breite.
    // Rechnung in `budgetSegmente` (budget_text.js).
    import { budgetSegmente } from "$lib/budget_text.js";

    /** @type {{ b: any, hoch?: boolean }} */
    let { b, hoch = false } = $props();

    let s = $derived(budgetSegmente(b));
    let titel = $derived(
        s
            ? "Ein Abschnitt ist ein Wochenbetrag; ein voller Balken ist eine volle Woche" +
                  (s.ueber ? " — dazu kommt ein Zuschlag oder Nachschlag" : "")
            : "",
    );
</script>

{#if s}
    <div class="flex items-center gap-0.5 w-full" title={titel} role="img" aria-label={titel}>
        {#each s.segmente as fuellung, i (i)}
            <div class="flex-1 {hoch ? 'h-2' : 'h-1'} rounded-sm bg-light-ui-3 dark:bg-dark-ui-3 overflow-hidden">
                <div
                    class="h-full transition-all {s.knapp
                        ? 'bg-light-re dark:bg-dark-re-fill'
                        : 'bg-primary dark:bg-primary-dark'}"
                    style="width: {fuellung * 100}%"
                ></div>
            </div>
        {/each}
        {#if s.ueber}
            <span class="text-xs leading-none text-light-tx-2 dark:text-dark-tx-2 ml-0.5" aria-hidden="true">+</span>
        {/if}
    </div>
{/if}

<script>
    /**
     * Legende der Abdeckungssymbole über einer Kompetenzliste (seit 0.84, Päckchen BU).
     * Props: `zustaende` (Schlüssel aus `ZUSTAND`, etwa `legendenZustaende()`).
     */
    import AbdeckungSymbol from '$lib/components/AbdeckungSymbol.svelte'
    import { ZUSTAND } from '$lib/curriculum_abdeckung.js'

    let { zustaende = [] } = $props()
</script>

<span class="inline-flex flex-wrap items-center gap-x-3 gap-y-1" data-legende="abdeckung">
    {#each zustaende as z (z)}
        <span class="inline-flex items-center gap-1">
            <AbdeckungSymbol zustand={ZUSTAND[z].symbol} />{ZUSTAND[z].text}
        </span>
    {/each}
</span>

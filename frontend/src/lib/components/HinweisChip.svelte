<script>
    /**
     * Hinweis-Badge für Curriculum-Tabellen
     * 
     * Props:
     * - typ: 'gs_bezug' | 'mint' | 'fach_bezug' | 'leitperspektive' | 'leitperspektive_aspekt'
     *        | 'leitlinie' | 'leitlinie_aspekt' | 'didaktik' | 'material'
     * - text: Anzeigetext
     * - fach: Fachcode (nur für fach_bezug)
     * - lp_code: Name der Leitperspektive oder Leitlinie bzw. ihres Aspekts
     *
     * Beschriftung: `chipText` in `$lib/hinweis_chip.js`.
     */
    import { chipText } from '$lib/hinweis_chip.js'

    let { typ = 'didaktik', text = '', fach = null, lp_code = null, href = null } = $props()

    // Farbzuordnung nach Typ (Präfixe: `CHIP_PRAEFIX` in `$lib/hinweis_chip.js`)
    const typeConfig = {
        gs_bezug: {
            bg: 'bg-light-gr/20 dark:bg-dark-gr/20',
            text: 'text-light-gr dark:text-dark-gr',
            border: 'border-light-gr/30 dark:border-dark-gr/30'
        },
        mint: {
            bg: 'bg-light-bl/20 dark:bg-dark-bl/20',
            text: 'text-light-bl dark:text-dark-bl',
            border: 'border-light-bl/30 dark:border-dark-bl/30'
        },
        fach_bezug: {
            bg: 'bg-light-ui-3/50 dark:bg-dark-ui-3/50',
            text: 'text-light-tx dark:text-dark-tx',
            border: 'border-light-ui-3/30 dark:border-dark-ui-3/30'
        },
        leitperspektive: {
            bg: 'bg-light-pu/20 dark:bg-dark-pu/20',
            text: 'text-light-pu dark:text-dark-pu',
            border: 'border-light-pu/30 dark:border-dark-pu/30'
        },
        leitperspektive_aspekt: {
            bg: 'bg-light-pu/20 dark:bg-dark-pu/20',
            text: 'text-light-pu dark:text-dark-pu',
            border: 'border-light-pu/30 dark:border-dark-pu/30'
        },
        // Leitlinien der Schule (0.50): eigene Farbe neben den Leitperspektiven des Bildungsplans
        leitlinie: {
            bg: 'bg-light-or/20 dark:bg-dark-or/20',
            text: 'text-light-or dark:text-dark-or',
            border: 'border-light-or/30 dark:border-dark-or/30'
        },
        leitlinie_aspekt: {
            bg: 'bg-light-or/20 dark:bg-dark-or/20',
            text: 'text-light-or dark:text-dark-or',
            border: 'border-light-or/30 dark:border-dark-or/30'
        },
        didaktik: {
            bg: 'bg-light-ui-3/50 dark:bg-dark-ui-3/50',
            text: 'text-light-tx dark:text-dark-tx',
            border: 'border-light-ui-3/30 dark:border-dark-ui-3/30'
        },
        material: {
            bg: 'bg-light-ui-3/50 dark:bg-dark-ui-3/50',
            text: 'text-light-tx dark:text-dark-tx',
            border: 'border-light-ui-3/30 dark:border-dark-ui-3/30'
        }
    }
    
    const config = $derived(typeConfig[typ] || typeConfig.didaktik)

    const displayText = $derived(chipText({ typ, text, fach, lp_code }))
</script>

{#if href}
    <a
        {href}
        class="inline-flex items-center px-2 py-0.5 rounded-full text-xs font-medium
               hover:opacity-80 transition-opacity
               {config.bg} {config.text} {config.border}"
    >
        {displayText}
    </a>
{:else}
    <span
        class="inline-flex items-center px-2 py-0.5 rounded-full text-xs font-medium
               {config.bg} {config.text} {config.border}"
    >
        {displayText}
    </span>
{/if}

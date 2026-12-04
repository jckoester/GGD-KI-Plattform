<script>
    /**
     * Abdeckung einer Zeile in der Bilanz des Jahresverlaufsplans (BD, zweiter Durchgang; Jan
     * 25.11.2026): eingetragen (circle-check), teilweise (circle-fading-check), fehlt
     * (circle-dashed-check). Seit 0.84 (BU) auch in der Abdeckung der Curricula, dazu „über den
     * Bereich“ (circle-dot, Blau); Zuordnung in `ZUSTAND` (`lib/curriculum_abdeckung.js`).
     *
     * Props: `zustand` (`voll` | `teil` | `bereich` | `fehlt`), `text` (Tooltip und Bildschirmleser), `size`.
     */
    import { CircleCheck, CircleDashedCheck, CircleDot, CircleFadingCheck } from '@lucide/svelte'

    let { zustand = 'voll', text = '', size = 14 } = $props()

    const SYMBOL = { voll: CircleCheck, teil: CircleFadingCheck, bereich: CircleDot, fehlt: CircleDashedCheck }
    const FARBE = {
        voll: 'text-light-gr dark:text-dark-gr',
        teil: 'text-light-or-2 dark:text-dark-or',   // hell Orange-400: Orange-600 war von Rot kaum zu unterscheiden, Ocker zu braun (Jan, 04.12.)
        bereich: 'text-light-bl dark:text-dark-bl',
        fehlt: 'text-light-re dark:text-dark-re',
    }
    const Symbol = $derived(SYMBOL[zustand] ?? CircleCheck)
</script>

<span class="inline-flex shrink-0 align-middle {FARBE[zustand]}" title={text || undefined} aria-label={text || undefined}
    role={text ? 'img' : undefined} aria-hidden={text ? undefined : 'true'}>
    <Symbol {size} />
</span>

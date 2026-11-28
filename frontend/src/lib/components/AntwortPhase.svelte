<script>
    /**
     * Anzeige bis zum ersten Wort (Päckchen BG, Schritt 5, F5): drei ruhige Punkte und was
     * gerade passiert („Denkt nach …“, „Liest das Curriculum …“), nach langer Wartezeit ein
     * zweiter Satz. Den Zustand führt die Seite (`$lib/chat_phase.js`); die Uhr läuft hier,
     * nur solange die Komponente steht. Ohne Anzeige (die ersten 0,5 s, oder ein Wort kam
     * gerade) steht der bisherige Strich.
     */
    import { anzeige } from '$lib/chat_phase.js'

    let { zustand } = $props()
    let jetzt = $state(Date.now())

    $effect(() => {
        const t = setInterval(() => (jetzt = Date.now()), 250)
        return () => clearInterval(t)
    })

    const a = $derived(anzeige(zustand, jetzt))
</script>

{#if a}
    <!-- Vorgelesen wird der Wechsel des Satzes, nicht jede Sekunde (F5) -->
    <div class="mt-1 flex flex-col gap-1 text-sm text-light-tx-2 dark:text-dark-tx-2" role="status" aria-live="polite">
        <span class="inline-flex items-center gap-2">
            <span class="punkte" aria-hidden="true"><i></i><i></i><i></i></span>
            {a.text} …
        </span>
        {#if a.hinweis}<span class="text-xs">{a.hinweis}</span>{/if}
    </div>
{:else}
    <span class="animate-pulse cursor-default text-light-tx-2 dark:text-dark-tx-2 text-sm ml-0.5">|</span>
{/if}

<style>
    .punkte {
        display: inline-flex;
        gap: 3px;
    }
    .punkte i {
        width: 5px;
        height: 5px;
        border-radius: 9999px;
        background: currentColor;
        opacity: 0.3;
        animation: puls 1.2s ease-in-out infinite;
    }
    .punkte i:nth-child(2) { animation-delay: 0.2s; }
    .punkte i:nth-child(3) { animation-delay: 0.4s; }
    /* Sichtprobe Jan 28.11.2026: nur Deckkraft war kaum zu sehen — dazu ein leichtes Heben */
    @keyframes puls {
        0%, 80%, 100% { opacity: 0.3; transform: translateY(0); }
        40% { opacity: 1; transform: translateY(-3px); }
    }
    /* Reduzierte Bewegung: stehende Punkte (F5) */
    @media (prefers-reduced-motion: reduce) {
        .punkte i { animation: none; opacity: 0.7; }
    }
</style>

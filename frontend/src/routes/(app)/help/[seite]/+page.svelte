<script>
    import { renderMarkdown } from '$lib/markdown.js';
    import { renderDiagrams } from '$lib/diagrams.js';
    import ErrorBanner from '$lib/components/ErrorBanner.svelte';
    import { hilfeText, HILFE_TEXT } from '$lib/help-abschnitte.js';

    let { data } = $props();

    const inhalt = $derived(hilfeText(data.eintrag.file));
</script>

<!-- Rahmen schmal wie alle Leseseiten (0.48), die Textspalte bleibt auf Lesebreite (G8 a). -->
<div class="max-w-4xl mx-auto px-6 py-6">
    {#if inhalt}
        <!-- Mermaid-Blöcke zu Diagrammen wie im Chat; der Beobachter der Action greift auch beim
             Wechsel zwischen Hilfeseiten (`hilfe_diagramme.test.js`). -->
        <div class={HILFE_TEXT} use:renderDiagrams>
            {@html renderMarkdown(inhalt, { dokuLinks: true })}
        </div>
    {:else}
        <!-- Sichtbar scheitern statt leer bleiben: Eine Hilfeseite ohne Text sieht aus
             wie ein Ladefehler und wird nicht gemeldet. Verhindern soll das der Wächter
             `help_nav.test.js` — falls doch etwas durchrutscht, steht es hier. -->
        <ErrorBanner
            message="Zu „{data.eintrag.label}“ fehlt die Datei docs/user/{data.eintrag.file}.md."
        />
    {/if}
</div>

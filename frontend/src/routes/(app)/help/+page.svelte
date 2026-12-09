<script>
    import { renderMarkdown } from '$lib/markdown.js';
    import { renderDiagrams } from '$lib/diagrams.js';
    import { getSiteText } from '$lib/api.js';
    import { hilfeText, HILFE_TEXT } from '$lib/help-abschnitte.js';
    import { sichtbareHilfe, inGruppen, uebersichtTeile, einstiegFuer } from '$lib/help-nav.js';
    import { user } from '$lib/stores/user.js';
    import { onMount } from 'svelte';

    // Text der Schule (Site-Text `hilfe`, BN E1). Leer oder nicht angelegt: kein Kasten.
    let schulText = $state('');

    onMount(async () => {
        try {
            schulText = ((await getSiteText('hilfe')).content ?? '').trim();
        } catch {
            schulText = '';
        }
    });

    // BN Schritt 9: Hinweis je Rolle und Inhaltsverzeichnis setzt die Seite an die Marken in
    // README.md. Das Verzeichnis kommt aus hilfe.yaml, nach Rolle gefiltert — eine Quelle für
    // Leiste und Übersicht.
    const teile = uebersichtTeile(hilfeText('README'));
    const gruppen = $derived(inGruppen(sichtbareHilfe($user?.roles).filter((e) => e.slug)));
    const einstieg = $derived(einstiegFuer($user?.roles));
</script>

<!-- Rahmen schmal wie alle Leseseiten (0.48), die Textspalte bleibt auf Lesebreite (G8 a). -->
<div class="max-w-4xl mx-auto px-6 py-6">
    {#if schulText}
        <section
            class="max-w-prose mb-6 rounded-lg border border-light-ui-3 dark:border-dark-ui-3 bg-light-bg-2 dark:bg-dark-bg-2 px-4 py-3"
            aria-label="Von deiner Schule"
        >
            <p class="font-medium mb-1 text-light-tx dark:text-dark-tx">Von deiner Schule</p>
            <div class="prose prose-sm dark:prose-invert max-w-none">
                {@html renderMarkdown(schulText)}
            </div>
        </section>
    {/if}
    <div class={HILFE_TEXT} use:renderDiagrams>
        {#each teile as teil, i (i)}
            {#if teil.art === 'text'}
                {@html renderMarkdown(teil.text, { dokuLinks: true })}
            {:else if teil.art === 'einstieg'}
                {@html renderMarkdown(einstieg, { dokuLinks: true })}
            {:else if teil.art === 'verzeichnis'}
                {#each gruppen as g (g.gruppe)}
                    <h3>{g.gruppe}</h3>
                    <ul>
                        {#each g.eintraege as e (e.path)}
                            <li><a href={e.path}>{e.label}</a>{#if e.kurz}{" — "}{e.kurz}{/if}</li>
                        {/each}
                    </ul>
                {/each}
            {/if}
        {/each}
    </div>
</div>

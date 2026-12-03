<script>
    import content from '$docs/README.md?raw';
    import { renderMarkdown } from '$lib/markdown.js';
    import { getSiteText } from '$lib/api.js';
    import { mitPlattformname } from '$lib/help-nav.js';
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
    <div class="prose dark:prose-invert max-w-prose">
        {@html renderMarkdown(mitPlattformname(content), { dokuLinks: true })}
    </div>
</div>

<script>
    // Seite nach einem Widerspruch (0.72, Päckchen BP, F5): Die Anmeldung wurde abgewiesen,
    // der Bestand gelöscht. Öffentlich, ohne Sitzung — die gibt es danach nicht mehr.
    // Kein Grund über das hinaus, keine Gruppennamen. Wie man wieder Zugang bekommt, schreibt
    // die Schule im Site-Text `zugang_abgeschaltet`; leer steht ein Standardsatz da.
    import { onMount } from "svelte";
    import { getSiteText } from "$lib/api.js";
    import { renderMarkdown } from "$lib/markdown.js";
    import { ShieldOff } from "@lucide/svelte";

    let schultext = $state("");

    onMount(async () => {
        try {
            const data = await getSiteText("zugang_abgeschaltet");
            schultext = (data.content || "").trim() ? renderMarkdown(data.content) : "";
        } catch {
            schultext = "";
        }
    });
</script>

<svelte:head>
    <title>Zugang abgeschaltet</title>
</svelte:head>

<main class="min-h-dvh bg-light-bg-2 dark:bg-dark-bg flex items-center justify-center p-4">
    <div class="bg-light-bg dark:bg-dark-bg-2 rounded-2xl shadow-lg w-full max-w-md p-8 space-y-4">
        <div class="w-12 h-12 rounded-full bg-light-ui-2 dark:bg-dark-ui-2 flex items-center justify-center">
            <ShieldOff class="w-6 h-6 text-light-tx-2 dark:text-dark-tx-2" aria-hidden="true" />
        </div>
        <h1 class="text-2xl font-semibold text-light-tx dark:text-dark-tx">
            Für dich ist die KI-Plattform abgeschaltet
        </h1>
        <p class="text-light-tx dark:text-dark-tx">
            Deine gespeicherten Daten wurden gelöscht, soweit die Schule sie nicht aufbewahren muss.
        </p>
        <h2 class="text-base font-semibold text-light-tx dark:text-dark-tx pt-2">
            Wieder Zugang bekommen
        </h2>
        {#if schultext}
            <div class="prose dark:prose-invert max-w-prose text-light-tx dark:text-dark-tx">
                {@html schultext}
            </div>
        {:else}
            <p class="text-light-tx-2 dark:text-dark-tx-2">Wende dich an deine Schule.</p>
        {/if}
        <p class="text-sm text-light-tx-2 dark:text-dark-tx-2 pt-2">
            <a href="/info/datenschutz" class="text-light-bl dark:text-dark-bl underline">Datenschutzerklärung</a>
        </p>
    </div>
</main>

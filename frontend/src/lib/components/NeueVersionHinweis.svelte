<script>
    /**
     * Hinweis „Neue Version“ (Päckchen BU, Schritt 3): steht unter dem Kopf, sobald SvelteKit
     * eine neue Fassung meldet, und lädt beim nächsten Wechsel auf eine andere Seite still neu.
     * Einmal je Layout einbinden — `(app)` und `(admin)`; Wächter `neue_version.test.js`.
     */
    import { RefreshCw } from "@lucide/svelte";
    import { beforeNavigate } from "$app/navigation";
    import { updated } from "$app/state";
    import { sollNeuLaden } from "$lib/neue_version.js";

    beforeNavigate((nav) => {
        if (sollNeuLaden(nav, updated.current)) location.href = nav.to.url.href;
    });
</script>

{#if updated.current}
    <div
        role="status"
        class="flex items-center gap-3 px-4 py-2 text-sm border-b
            bg-light-bl-bg dark:bg-dark-bl-bg border-light-bl dark:border-dark-bl
            text-light-tx dark:text-dark-tx"
    >
        <RefreshCw class="w-4 h-4 shrink-0 text-light-bl dark:text-dark-bl" />
        <span class="flex-1">Es gibt eine neue Version. Beim nächsten Seitenwechsel lädt sie von selbst.</span>
        <button
            type="button"
            onclick={() => location.reload()}
            class="knopf-zweit px-3 py-1 rounded hover:bg-light-bg dark:hover:bg-dark-bg"
        >Neu laden</button>
    </div>
{/if}

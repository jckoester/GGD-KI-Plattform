<script>
    /**
     * Bereich „Betrieb“ (0.76): Lesesichten auf den laufenden Betrieb — einzustellen gibt es
     * hier nichts, deshalb nicht unter „Einstellungen“. Ist etwas nicht in Ordnung, steht das
     * oben; die Zahl dazu tragen auch Seitenleiste und Nutzermenü.
     */
    import PageBody from "$lib/components/PageBody.svelte";
    import WarningBanner from "$lib/components/WarningBanner.svelte";
    import { Activity, ScrollText, ServerCog } from "@lucide/svelte";
    import { onMount } from "svelte";
    import { getBetrieb } from "$lib/api.js";
    import { hinweis } from "$lib/betrieb.js";
    import { betriebProbleme } from "$lib/stores/betriebAlerts.js";

    let betrieb = $state(null);
    onMount(async () => {
        try {
            betrieb = await getBetrieb();
            betriebProbleme.set(betrieb.probleme ?? 0);
        } catch {
            betrieb = null;
        }
    });
    const betriebHinweis = $derived(hinweis(betrieb));
</script>

<PageBody>
    <div class="flex items-center gap-2 mb-6 text-light-tx dark:text-dark-tx">
        <ServerCog class="w-6 h-6" />
        <h1 class="text-2xl font-semibold">Betrieb</h1>
    </div>
    {#if betriebHinweis}
        <WarningBanner message={betriebHinweis} />
    {/if}
    <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <a
            href="/operations/status"
            class="bg-light-ui dark:bg-dark-ui border border-light-ui-3 dark:border-dark-ui-3
                    rounded-lg p-5 hover:bg-light-ui-2 dark:hover:bg-dark-ui-2 transition-colors
                    block no-underline"
        >
            <Activity class="w-6 h-6 mb-2 text-light-tx-2 dark:text-dark-tx-2" />
            <div class="font-medium text-light-tx dark:text-dark-tx">System-Status</div>
            <div class="text-sm text-light-tx-2 dark:text-dark-tx-2 mt-1">
                Automatische Läufe, Datensicherung und Speicherplatz
            </div>
        </a>
        <a
            href="/operations/audit"
            class="bg-light-ui dark:bg-dark-ui border border-light-ui-3 dark:border-dark-ui-3
                    rounded-lg p-5 hover:bg-light-ui-2 dark:hover:bg-dark-ui-2 transition-colors
                    block no-underline"
        >
            <ScrollText class="w-6 h-6 mb-2 text-light-tx-2 dark:text-dark-tx-2" />
            <div class="font-medium text-light-tx dark:text-dark-tx">Audit-Log</div>
            <div class="text-sm text-light-tx-2 dark:text-dark-tx-2 mt-1">
                Wer wann was geändert hat — Anmeldung, Verwaltung, Moderation, Löschläufe
            </div>
        </a>
    </div>
</PageBody>

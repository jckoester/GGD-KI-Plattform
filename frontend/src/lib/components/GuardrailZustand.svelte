<script>
    /**
     * Zustand des Jugendschutz-Filters (0.76, Betrieb → System-Status). Bis 0.75 unten auf
     * „Einstellungen → Guardrails“. Daten: `guardrail` aus `GET /admin/betrieb`
     * (`app/betrieb/guardrail.py`).
     */
    import { GUARDRAIL, zeitpunkt } from "$lib/betrieb.js";

    let { g } = $props();
    const quote = $derived(((g?.failure_rate ?? 0) * 100).toFixed(1).replace(".", ","));
</script>

<div class="flex items-center gap-2 mb-1 text-sm text-light-tx dark:text-dark-tx">
    Zustand:
    <span class="inline-block px-2 py-0.5 text-xs rounded border {GUARDRAIL[g.zustand]?.klasse ?? ''}">
        {GUARDRAIL[g.zustand]?.label ?? g.zustand}
    </span>
</div>

{#if g.zustand === "kein_bericht"}
    <p class="text-sm text-light-tx-2 dark:text-dark-tx-2">
        {g.hinweis ?? "Kein Zustandsbericht."} Das heißt nicht, dass alles in Ordnung ist — ohne
        <code>health_file</code> in der LiteLLM-Konfiguration gibt es keinen Bericht.
    </p>
{:else}
    <p class="text-sm text-light-tx dark:text-dark-tx">
        {#if g.zustand === "veraltet"}
            {g.hinweis ?? "Der Zustandsbericht ist veraltet — der Proxy schreibt offenbar nicht mehr."}
        {:else if g.zustand === "ok"}
            Keine Ausfälle seit dem Start des Proxys.
        {:else}
            Der Klassifikator war zeitweise ohne Urteil ({quote} % der geprüften Antworten).
        {/if}
    </p>

    <dl class="mt-4 grid grid-cols-2 sm:grid-cols-3 gap-x-6 gap-y-3 text-sm">
        {#each [
            ["Geprüfte Antworten", g.total],
            ["Erster Versuch", g.counters.primary_ok ?? 0],
            ["Erst nach Wiederholung", g.counters.retry_ok ?? 0],
            ["Über Rückfall-Modell", g.counters.fallback_ok ?? 0],
            ["Durchgelassen (Lehrkräfte)", g.counters.failed_open ?? 0],
            ["Zurückgehalten (Ausfall)", g.counters.failed_closed ?? 0],
            ["Blockiert (Verstoß)", g.counters.blocked ?? 0],
        ] as [label, wert] (label)}
            <div>
                <dt class="text-light-tx-2 dark:text-dark-tx-2">{label}</dt>
                <dd class="font-mono text-light-tx dark:text-dark-tx">{wert}</dd>
            </div>
        {/each}
    </dl>

    <p class="mt-4 text-xs text-light-tx-2 dark:text-dark-tx-2">
        Modell: <span class="font-mono">{g.classifier_model ?? "—"}</span>
        {#if g.fallback_model}
            · Rückfall: <span class="font-mono">{g.fallback_model}</span>
        {/if}
        {#if g.checked_at}
            · Stand: {zeitpunkt(g.checked_at)}
        {/if}
    </p>

    {#if (g.counters.retry_ok ?? 0) > (g.counters.primary_ok ?? 0) / 10}
        <p class="mt-3 text-xs text-light-tx-2 dark:text-dark-tx-2">
            Auffällig viele Wiederholungen. Das deutet eher auf Latenz oder Überlast hin als auf
            einen Ausfall — ein höheres <span class="font-mono">timeout</span> in der
            LiteLLM-Konfiguration kann helfen.
        </p>
    {/if}
{/if}

<p class="mt-3 text-xs text-light-tx-2 dark:text-dark-tx-2">
    Ist der Bericht veraltet oder der Filter gestört, zählt das als Problem im Betrieb und geht in
    die tägliche Mail an OPS_NOTIFY_TO. Für eine Überwachung von außen bleibt der Endpunkt
    <span class="font-mono">/api/admin/guardrail/health</span>.
</p>

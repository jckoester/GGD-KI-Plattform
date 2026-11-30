<script>
    /**
     * Ganze Kompetenzbereiche eines Curriculum-Eintrags (0.74, Päckchen BR): Nummer mit der
     * Marke „Bereich“, Volltitel als Tooltip. Im Editor mit ×, aber ohne Hinzufügen.
     *
     * Props: bereiche ([{node_id, nr, title}] aus `bereicheVon`), href (node_id → Link),
     * onremove (node_id) — nur im Editor; qv (node_id → Querverweise) und onabsprache wie an der IK.
     */
    import { X } from "@lucide/svelte";
    import Querverweise from "./Querverweise.svelte";

    let { bereiche = [], href = null, onremove = null, qv = null, onabsprache = null } = $props();
</script>

{#each bereiche as b (b.node_id ?? b.nr)}
    <span class="inline-flex items-center gap-1 mr-1 mb-1 px-1.5 py-0.5 rounded border text-sm
                 border-light-ui-3 dark:border-dark-ui-3 bg-light-bg-2 dark:bg-dark-bg-2"
          title={b.title}>
        {#if href && b.node_id}
            <a href={href(b.node_id)}
               class="underline hover:text-primary dark:hover:text-primary-dark
                      {b.veraltet ? 'line-through text-light-re dark:text-dark-re' : 'text-light-bl dark:text-dark-bl'}"
               >{b.nr}{#if b.veraltet}&nbsp;⚠{/if}</a>
        {:else}
            <span class={b.veraltet ? "line-through text-light-re dark:text-dark-re" : "text-light-tx dark:text-dark-tx"}
                  >{b.nr}{#if b.veraltet}&nbsp;⚠{/if}</span>
        {/if}
        <span class="text-xs text-light-tx-2 dark:text-dark-tx-2">Bereich</span>
        {#if onremove}
            <button type="button" class="text-light-tx-2 dark:text-dark-tx-2 hover:text-light-re dark:hover:text-dark-re"
                    aria-label="Bereich {b.nr} entfernen" title="Bereich entfernen"
                    onclick={() => onremove(b.node_id)}>
                <X size={12} />
            </button>
        {/if}
    </span>
    {#if qv && b.node_id && qv(b.node_id).length}
        <Querverweise liste={qv(b.node_id)} {onabsprache} />
    {/if}
{/each}

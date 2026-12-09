<script>
  /**
   * UP-6 Schritt 8: Hinweisleiste für Überhang-Befunde.
   * Sticky unten in der Planner-Seite; je Befund Deep-Link in den Verschiebe-Dialog
   * (Chat mit Gruppenbezug + vorbefülltem Prompt). Dismiss pro Befund (Session).
   */
  import { goto } from '$app/navigation'
  import { neuerChatPfad } from '$lib/chatziel.js'
  import { befundText } from '$lib/ueberhang_hinweis.js'

  let { findings = [], groupId } = $props()

  let dismissed = $state(new Set())
  const visible = $derived(findings.filter((f) => !dismissed.has(f.ue_node_id)))


  function open(f, apply) {
    let p = `${befundText(f)} Bitte schlage vor, wie ich kürzen oder umverteilen kann.`
    if (apply) p += ' Wende deinen Vorschlag direkt an.'
    goto(neuerChatPfad({ groupId, faehigkeit: 'planning', frage: p }))
  }

  function dismiss(id) {
    dismissed = new Set([...dismissed, id])
  }
</script>

{#if visible.length > 0}
  <div class="flex-shrink-0 border-t border-light-ui-3 dark:border-dark-ui-3 bg-light-bg-2 dark:bg-dark-bg-2">
    {#each visible as f (f.ue_node_id)}
      <div class="flex items-center gap-3 px-4 py-2 text-sm">
        <span class="text-light-or dark:text-dark-or flex-shrink-0" aria-hidden="true">⚠</span>
        <span class="flex-1 min-w-0 text-light-tx dark:text-dark-tx truncate">
          {befundText(f)}
        </span>
        <button
          onclick={() => open(f, false)}
          class="knopf-zweit flex-shrink-0 px-2.5 py-1 text-xs rounded-md hover:bg-light-bg dark:hover:bg-dark-bg transition-colors"
        >Vorschlag zeigen</button>
        <button
          onclick={() => open(f, true)}
          class="flex-shrink-0 px-2.5 py-1 text-xs rounded-md bg-primary dark:bg-primary-dark
                 text-on-fill font-medium hover:opacity-90 transition-opacity"
        >Übernehmen</button>
        <button
          onclick={() => dismiss(f.ue_node_id)}
          aria-label="Hinweis ausblenden"
          class="flex-shrink-0 text-light-tx-2 dark:text-dark-tx-2 hover:text-light-tx dark:hover:text-dark-tx"
        >✕</button>
      </div>
    {/each}
  </div>
{/if}

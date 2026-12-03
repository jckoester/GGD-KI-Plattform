<script>
    // Nachschlag aus dem Schultopf holen (Päckchen AI). Erscheint nur, wenn der Server sagt,
    // dass es gerade einen gibt (`nachschlag.moeglich`) — die Regeln stehen im Backend.
    import { budget } from "$lib/stores/budget.js";
    import { holeNachschlag } from "$lib/api.js";
    import { nachschlagAngaben } from "$lib/budget_text.js";
    import { PlusCircle } from "@lucide/svelte";

    /** @type {{ klein?: boolean }} */
    let { klein = false } = $props();

    let angaben = $derived(nachschlagAngaben($budget));
    let laeuft = $state(false);
    let fehler = $state("");
    let erfolg = $state("");

    async function holen() {
        laeuft = true;
        fehler = "";
        erfolg = "";
        try {
            budget.set(await holeNachschlag());
            erfolg = "Nachschlag gebucht.";
        } catch (e) {
            fehler = e?.message || "Der Nachschlag hat nicht geklappt.";
        } finally {
            laeuft = false;
        }
    }
</script>

{#if angaben?.knopf}
    <button
        type="button"
        onclick={holen}
        disabled={laeuft}
        class="inline-flex items-center gap-1 rounded {klein
            ? 'text-xs px-2 py-0.5'
            : 'text-sm px-3 py-1.5'} bg-primary dark:bg-primary-dark text-on-fill hover:opacity-90 disabled:opacity-50"
    >
        <PlusCircle class={klein ? "w-3 h-3" : "w-4 h-4"} />
        {laeuft ? "Wird gebucht …" : angaben.knopf}
    </button>
{/if}
{#if erfolg}
    <p class="{klein ? 'text-xs' : 'text-sm'} text-light-gr dark:text-dark-gr" role="status">{erfolg}</p>
{/if}
{#if fehler}
    <p class="{klein ? 'text-xs' : 'text-sm'} text-light-re dark:text-dark-re" role="alert">{fehler}</p>
{/if}

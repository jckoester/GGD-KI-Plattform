<script>
    /**
     * „Archivieren“ für ein veröffentlichtes Curriculum (Hilfe-Durchsicht Teil D, Schritt 5).
     *
     * Bisher gab es den Weg nicht, obwohl das Veröffentlichen in einem Fall „archiviere es zuerst“
     * verlangt. Die Rückfrage nennt, was daran hängt: Einheiten dieses Schuljahrs und
     * Jahresverlaufspläne. Sie bleiben und zeigen danach, dass ihr Kapitel nicht mehr gilt.
     *
     * Props: `curriculum` (Baum mit `status`, `can_edit`), `onarchiviert` (danach — die Ansicht
     * kann ein archiviertes Curriculum nicht mehr laden, `LESBARE_STATUS`).
     */
    import { Archive, X } from "@lucide/svelte";
    import Dialog from "./Dialog.svelte";
    import ErrorBanner from "./ErrorBanner.svelte";
    import LoadingBanner from "./LoadingBanner.svelte";
    import { archiviereCurriculum, getArchivierenUebersicht } from "$lib/api.js";

    let { curriculum, onarchiviert = null } = $props();

    let offen = $state(false);
    let uebersicht = $state(null);
    let fehler = $state(null);
    let laeuft = $state(false);

    async function oeffnen() {
        offen = true;
        uebersicht = null;
        fehler = null;
        try {
            uebersicht = await getArchivierenUebersicht(curriculum.id);
        } catch (e) {
            fehler = e.message;
        }
    }

    async function archivieren() {
        laeuft = true;
        fehler = null;
        try {
            await archiviereCurriculum(curriculum.id);
            offen = false;
            await onarchiviert?.();
        } catch (e) {
            fehler = e.message;
        } finally {
            laeuft = false;
        }
    }
</script>

{#if curriculum?.status === "active" && curriculum.can_edit}
    <button
        type="button"
        onclick={oeffnen}
        title="Das Curriculum gilt danach nicht mehr — Einheiten und Jahresverlaufspläne bleiben"
        class="knopf-zweit inline-flex items-center gap-1.5 px-4 py-2 text-sm rounded-md font-medium hover:bg-light-ui-2 dark:hover:bg-dark-ui-2 transition-colors"
    >
        <Archive class="w-4 h-4" /> Archivieren
    </button>
{/if}

<Dialog open={offen} onClose={() => (offen = false)} titelId="archivieren-titel" breite="max-w-lg max-h-[85vh] overflow-y-auto mx-4">
    <div class="space-y-3 text-sm">
        <h2 id="archivieren-titel" class="text-base font-semibold text-light-tx dark:text-dark-tx">
            „{curriculum?.title}“ archivieren?
        </h2>
        <p class="text-light-tx dark:text-dark-tx">
            Das Curriculum gilt danach nicht mehr: Es verschwindet aus der Liste der Curricula, aus
            Suche, Chat und Jahresplanung, und neue Einheiten lassen sich ihm nicht mehr zuordnen.
            Brauchst du es noch als Datei, exportiere es vorher.
        </p>
        {#if fehler}
            <ErrorBanner message={fehler} />
        {:else if !uebersicht}
            <LoadingBanner message="Übersicht wird geladen…" />
        {:else}
            {#if uebersicht.einheiten.length}
                <div>
                    <p class="font-medium text-light-tx dark:text-dark-tx">
                        {uebersicht.einheiten.length === 1 ? "Eine Einheit" : `${uebersicht.einheiten.length} Einheiten`}
                        dieses Schuljahrs hängen an seinen Kapiteln:
                    </p>
                    <ul class="mt-1 list-disc pl-5 text-light-tx-2 dark:text-dark-tx-2">
                        {#each uebersicht.einheiten as e, i (i)}
                            <li>{e.gruppe || "Gruppe"} — {e.kapitel}</li>
                        {/each}
                    </ul>
                    <p class="mt-1 text-light-tx-2 dark:text-dark-tx-2">
                        Sie behalten ihr Kapitel und zeigen „Bisheriges Kapitel (Curriculum ersetzt)“, bis die
                        Lehrkraft ein neues wählt.
                    </p>
                </div>
            {/if}
            {#if uebersicht.verlaufsplaene.length}
                <div>
                    <p class="font-medium text-light-tx dark:text-dark-tx">Jahresverlaufspläne, die es nennen:</p>
                    <ul class="mt-1 list-disc pl-5 text-light-tx-2 dark:text-dark-tx-2">
                        {#each uebersicht.verlaufsplaene as p (p.id)}
                            <li>{p.titel}{p.schuljahr ? ` (${p.schuljahr})` : ""}</li>
                        {/each}
                    </ul>
                    <p class="mt-1 text-light-tx-2 dark:text-dark-tx-2">
                        Ihre Abschnitte bleiben und tragen „nicht mehr im Curriculum“.
                    </p>
                </div>
            {/if}
            {#if !uebersicht.einheiten.length && !uebersicht.verlaufsplaene.length}
                <p class="text-light-tx-2 dark:text-dark-tx-2">An diesem Curriculum hängen keine Einheiten dieses Schuljahrs und keine Jahresverlaufspläne.</p>
            {/if}
            {#if !uebersicht.darf_archivieren}
                <p class="text-light-tx-2 dark:text-dark-tx-2">Archivieren dürfen: {uebersicht.wer_veroeffentlicht}.</p>
            {/if}
        {/if}
        <div class="flex justify-end gap-3 pt-1">
            <button
                type="button"
                onclick={() => (offen = false)}
                disabled={laeuft}
                class="knopf-zweit inline-flex items-center gap-1.5 px-4 py-2 text-sm rounded-md hover:bg-light-ui-2 dark:hover:bg-dark-ui-2 disabled:opacity-50"
            >
                <X class="w-4 h-4" /> Abbrechen
            </button>
            <button
                type="button"
                onclick={archivieren}
                disabled={laeuft || !uebersicht?.darf_archivieren}
                class="inline-flex items-center gap-1.5 px-4 py-2 text-sm rounded-md font-medium bg-primary dark:bg-primary-dark text-on-fill
                       hover:bg-primary/90 dark:hover:bg-primary-dark/90 disabled:opacity-50 disabled:cursor-not-allowed"
            >
                <Archive class="w-4 h-4" /> {laeuft ? "Wird archiviert…" : "Archivieren"}
            </button>
        </div>
    </div>
</Dialog>

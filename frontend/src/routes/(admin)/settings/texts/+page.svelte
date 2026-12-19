<script>
    import PageBody from "$lib/components/PageBody.svelte";
    import ZurueckLink from "$lib/components/ZurueckLink.svelte";
    import { page } from "$app/stores";
    import { goto } from "$app/navigation";
    import { getSiteText, saveSiteText } from "$lib/api.js";
    import { renderMarkdown } from "$lib/markdown.js";
    import ErrorBanner from "$lib/components/ErrorBanner.svelte";
    import { SEITENTEXTE, textAusTab, gruppeVon } from "$lib/seitentexte.js";

    // Wo ein Text erscheint, wenn es nicht aus dem Namen hervorgeht.
    const ERKLAERUNG = {
        hilfe:
            "Ein Kasten „Von deiner Schule“ oben auf der Übersicht der Hilfe, für alle Rollen — etwa wer bei Fragen hilft und wie man den IT-Support erreicht. Leer: kein Kasten.",
        einrichtung_hinweis:
            "Ein Absatz „Von deiner Schule“ auf der Seite „Gut zu wissen“ der Einrichtung, die neue Lehrkräfte bei der ersten Anmeldung durchgehen. Leer: kein Absatz.",
        einrichtung_hinweis_schueler:
            "Derselbe Absatz in der Einrichtung neuer Schüler:innen — an sie schreibt die Schule eigens. Leer: kein Absatz.",
        zugang_abgeschaltet:
            "Erscheint auf der Seite für Personen, die der Verarbeitung widersprochen haben (Gruppe in der auth.yaml unter sso.objection_groups): wie sie wieder Zugang bekommen, etwa an wen sie sich wenden. Leer: „Wende dich an deine Schule.“",
        nutzungsvereinbarung_mcp:
            "Erscheint, wenn eine Lehrkraft einem KI-Programm ihre Unterrichtsplanung freigibt; sie bestätigt den Text, gespeichert werden Datum und Stand. Jede Änderung des Textes ist eine neue Fassung — neue Freigaben bestätigen dann diese. Leer: Die Unterrichtsplanung lässt sich keinem KI-Programm freigeben.",
    };

    // Der Text steht in der Adresse: Die Seitenleiste verlinkt dieselbe Route mit anderem `?tab=`.
    const activeKey = $derived(textAusTab($page.url.searchParams.get("tab")));
    const gruppe = $derived(gruppeVon(activeKey));

    let texts = $state({}); // key -> string (geladener DB-Stand)
    let edited = $state({}); // key -> string (Textarea-Wert)
    let loading = $state(false);
    let saving = $state(false);
    let error = $state(null);

    let saveSuccess = $state(null); // key des zuletzt gespeicherten Tabs
    let saveError = $state(null);

    $effect(() => {
        loadTab(activeKey);
    });

    async function loadTab(key) {
        if (key in texts) return; // Cache-Hit: kein erneuter Fetch
        loading = true;
        error = null;
        try {
            const data = await getSiteText(key);
            texts[key] = data.content;
            edited[key] = data.content;
        } catch (e) {
            error = e.message;
        } finally {
            loading = false;
        }
    }

    function switchTab(key) {
        goto(`/settings/texts?tab=${key}`, {
            replaceState: true,
            noScroll: true,
            keepFocus: true,
        });
    }

    let isChanged = $derived(edited[activeKey] !== texts[activeKey]);

    async function handleSave() {
        if (!activeKey || saving || !isChanged) return;

        saving = true;
        saveError = null;
        saveSuccess = null;

        try {
            await saveSiteText(activeKey, edited[activeKey]);
            // Update cached text after successful save
            texts[activeKey] = edited[activeKey];
            saveSuccess = activeKey;
            setTimeout(() => {
                saveSuccess = null;
            }, 3000);
        } catch (e) {
            saveError = e.message || "Fehler beim Speichern";
        } finally {
            saving = false;
        }
    }

    function hasUnsavedChanges(key) {
        return edited[key] !== undefined && edited[key] !== texts[key];
    }
</script>
<PageBody>
<ZurueckLink href="/settings" label="Einstellungen" />

<div>
    <div class="flex items-center gap-2 mb-6 text-light-tx dark:text-dark-tx">
        <h1 class="text-2xl font-semibold">Seitentexte: {gruppe.titel}</h1>
    </div>

    {#if error}<ErrorBanner message={error} />{/if}

    <!-- Reiter nur in Gruppen mit mehreren Texten (Hinweise) -->
    {#if gruppe.schluessel.length > 1}
        <div class="flex flex-wrap gap-1 mb-6 border-b border-light-ui-3 dark:border-dark-ui-3" role="tablist" aria-label={gruppe.titel}>
            {#each gruppe.schluessel as key (key)}
                <button
                    type="button"
                    role="tab"
                    aria-selected={activeKey === key}
                    onclick={() => switchTab(key)}
                    class="px-4 py-2 text-sm font-medium rounded-t transition-colors
                           {activeKey === key
                        ? 'bg-light-ui dark:bg-dark-ui text-light-tx dark:text-dark-tx border border-b-0 border-light-ui-3 dark:border-dark-ui-3'
                        : 'text-light-tx dark:text-dark-tx hover:bg-light-ui-2 dark:hover:bg-dark-ui-2'}"
                >
                    {SEITENTEXTE[key]}
                    {#if hasUnsavedChanges(key)}
                        <span class="ml-1 text-primary dark:text-dark-bl" title="Nicht gespeichert">●</span>
                    {/if}
                </button>
            {/each}
        </div>
    {/if}

    {#if ERKLAERUNG[activeKey]}
        <p class="mb-4 text-sm text-light-tx-2 dark:text-dark-tx-2 max-w-prose">{ERKLAERUNG[activeKey]}</p>
    {/if}

    {#if loading && !texts[activeKey]}
        <div class="text-center py-8 text-light-tx-2 dark:text-dark-tx-2">
            Laden...
        </div>
    {:else}
        <div class="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <!-- Editor -->
            <div>
                <label
                    for="editor"
                    class="block text-sm font-medium text-light-tx dark:text-dark-tx mb-2"
                >
                    Markdown-Inhalt
                </label>
                <textarea
                    id="editor"
                    bind:value={edited[activeKey]}
                    rows="20"
                    class="w-full p-3 border border-light-ui-3 dark:border-dark-ui-3 rounded-lg
                           bg-light-ui dark:bg-dark-ui text-light-tx dark:text-dark-tx
                           font-mono text-sm focus:outline-none focus:ring-2 focus:ring-primary dark:focus:ring-primary-dark"
                    placeholder="Gib den Inhalt im Markdown-Format ein..."
></textarea>
            </div>

            <!-- Preview -->
            <div>
                <span
                    class="block text-sm font-medium text-light-tx dark:text-dark-tx mb-2"
                >
                    Vorschau
                </span>
                <div
                    class="p-3 border border-light-ui-3 dark:border-dark-ui-3 rounded-lg
                            bg-light-ui dark:bg-dark-ui min-h-[400px]"
                >
                    {#if edited[activeKey]}
                        <div class="prose dark:prose-invert max-w-none">
                            {@html renderMarkdown(edited[activeKey])}
                        </div>
                    {:else}
                        <p class="text-light-tx-2 dark:text-dark-tx-2 text-sm">
                            Kein Inhalt — die Vorschau ist leer.
                        </p>
                    {/if}
                </div>
            </div>
        </div>

        <!-- Save Button -->
        <div class="mt-6 flex gap-3">
            <button
                onclick={handleSave}
                disabled={saving || !isChanged}
                class="px-4 py-2 bg-primary dark:bg-primary-dark text-on-fill rounded-lg
                       hover:bg-primary/90 dark:hover:bg-primary-dark/90 transition-colors
                       disabled:opacity-50 disabled:cursor-not-allowed
                       {saving ? 'cursor-wait' : ''}"
            >
                {saving ? "Speichern..." : "Speichern"}
            </button>

            {#if saveSuccess === activeKey}
                <span
                    class="px-3 py-2 text-sm text-light-gr dark:text-dark-gr"
                >
                    Gespeichert
                </span>
            {/if}

            {#if saveError}
                <span class="px-3 py-2 text-sm text-light-re dark:text-dark-re">
                    {saveError}
                </span>
            {/if}
        </div>
    {/if}
</div>
</PageBody>

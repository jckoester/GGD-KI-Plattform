<script>
    import PageBody from "$lib/components/PageBody.svelte";
    import ZurueckLink from "$lib/components/ZurueckLink.svelte";
    import { onMount } from "svelte";
    import { page } from "$app/stores";
    import { goto } from "$app/navigation";
    import { getSiteText, saveSiteText } from "$lib/api.js";
    import { renderMarkdown } from "$lib/markdown.js";
    import ErrorBanner from "$lib/components/ErrorBanner.svelte";

    const VALID_KEYS = ["impressum", "datenschutz", "regeln", "hilfe", "einrichtung_hinweis", "einrichtung_hinweis_schueler", "zugang_abgeschaltet", "nutzungsvereinbarung_mcp"];
    const LABELS = {
        impressum: "Impressum",
        datenschutz: "Datenschutzerklärung",
        hilfe: "Hilfe",
        regeln: "Nutzungsregeln",
        einrichtung_hinweis: "Hinweis in der Einrichtung",
        einrichtung_hinweis_schueler: "Hinweis in der Einrichtung (Schüler:innen)",
        zugang_abgeschaltet: "Zugang nach Widerspruch",
        nutzungsvereinbarung_mcp: "Nutzungsvereinbarung KI-Programme",
    };
    // Wo ein Text erscheint, wenn es nicht aus dem Namen hervorgeht.
    const ERKLAERUNG = {
        hilfe:
            "Ein Kasten „Von deiner Schule“ oben auf der Übersicht der Hilfe, für alle Rollen — etwa wer bei Fragen hilft und wie man den IT-Support erreicht. Leer: kein Kasten.",
        einrichtung_hinweis:
            "Ein Absatz „Von deiner Schule“ auf der Seite „Gut zu wissen“ der Einrichtung, die neue Lehrkräfte beim ersten Login durchgehen. Leer: kein Absatz.",
        einrichtung_hinweis_schueler:
            "Derselbe Absatz in der Einrichtung neuer Schüler:innen — an sie schreibt die Schule eigens. Leer: kein Absatz.",
        zugang_abgeschaltet:
            "Erscheint auf der Seite für Personen, die der Verarbeitung widersprochen haben (Gruppe in der auth.yaml unter sso.objection_groups): wie sie wieder Zugang bekommen, etwa an wen sie sich wenden. Leer: „Wende dich an deine Schule.“",
        nutzungsvereinbarung_mcp:
            "Erscheint, wenn eine Lehrkraft einem KI-Programm ihre Unterrichtsplanung freigibt; sie bestätigt den Text, gespeichert werden Datum und Stand. Jede Änderung des Textes ist eine neue Fassung — neue Freigaben bestätigen dann diese. Leer: Die Unterrichtsplanung lässt sich keinem KI-Programm freigeben.",
    };

    // Initialer Tab aus URL-Parameter, Fallback auf 'impressum'
    let activeKey = $state(
        VALID_KEYS.includes($page.url.searchParams.get("tab"))
            ? $page.url.searchParams.get("tab")
            : "impressum",
    );

    let texts = $state({}); // key -> string (geladener DB-Stand)
    let edited = $state({}); // key -> string (Textarea-Wert)
    let loading = $state(false);
    let saving = $state(false);
    let error = $state(null);

    let saveSuccess = $state(null); // key des zuletzt gespeicherten Tabs
    let saveError = $state(null);

    onMount(() => loadTab(activeKey));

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
        activeKey = key;
        goto(`/settings/texts?tab=${key}`, {
            replaceState: true,
            noScroll: true,
            keepFocus: true,
        });
        loadTab(key);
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
        <h1 class="text-2xl font-semibold">Site-Texte bearbeiten</h1>
    </div>

    {#if error}<ErrorBanner message={error} />{/if}

    <!-- Tabs -->
    <div
        class="flex gap-1 mb-6 border-b border-light-ui-3 dark:border-dark-ui-3"
    >
        {#each VALID_KEYS as key}
            <button
                onclick={() => switchTab(key)}
                class="px-4 py-2 text-sm font-medium rounded-t transition-colors
                       {activeKey === key
                    ? 'bg-light-ui dark:bg-dark-ui text-light-tx dark:text-dark-tx border border-b-0 border-light-ui-3 dark:border-dark-ui-3'
                    : 'text-light-tx-2 dark:text-dark-tx-2 hover:text-light-tx dark:hover:text-dark-tx hover:bg-light-ui-2 dark:hover:bg-dark-ui-2'}"
            >
                {LABELS[key]}
                {#if hasUnsavedChanges(key)}
                    <span class="ml-1 text-primary dark:text-dark-bl"
                        >●</span
                    >
                {/if}
            </button>
        {/each}
    </div>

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
                    class="px-3 py-2 text-sm text-green-600 dark:text-green-400"
                >
                    Gespeichert
                </span>
            {/if}

            {#if saveError}
                <span class="px-3 py-2 text-sm text-red-600 dark:text-red-400">
                    {saveError}
                </span>
            {/if}
        </div>
    {/if}
</div>
</PageBody>

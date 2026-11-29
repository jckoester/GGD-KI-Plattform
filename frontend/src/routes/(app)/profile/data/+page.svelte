<script>
    // „Meine Daten“ (0.72, Päckchen BP, F6 a): was die Plattform zu dir speichert, aus derselben
    // Tabelle wie die Kontolöschung (`backend/app/datenschutz/pseudonymspalten.py`). Arten ohne
    // Einträge werden nur gezählt, nicht einzeln gezeigt.
    import { onMount } from "svelte";
    import ZurueckLink from "$lib/components/ZurueckLink.svelte";
    import PageBody from "$lib/components/PageBody.svelte";
    import LoadingBanner from "$lib/components/LoadingBanner.svelte";
    import ErrorBanner from "$lib/components/ErrorBanner.svelte";
    import { getMeineDaten } from "$lib/api.js";

    /** Wo man die Daten sieht oder selbst löscht. */
    const WO = {
        "conversations.pseudonym": { href: "/history", text: "Verlauf" },
        "artifacts.owner_pseudonym": { href: "/workshop", text: "Werkstatt" },
        "user_preferences.pseudonym": { href: "/profile", text: "Profil" },
        "personal_access_tokens.pseudonym": { href: "/profile", text: "Profil" },
        "feedback.pseudonym": { href: "/feedback", text: "Rückmeldungen" },
    };

    let daten = $state(null);
    let fehler = $state("");

    onMount(async () => {
        try {
            daten = await getMeineDaten();
        } catch (e) {
            fehler = e.status === 403
                ? "In der Vorschau zeigt diese Seite nichts — sie gehört zu deinem eigenen Konto."
                : e.message;
        }
    });

    const datum = (iso) => (iso ? new Date(iso).toLocaleDateString("de-DE") : "");
    const zeitraum = (e) => {
        if (!e.von) return "";
        const von = datum(e.von), bis = datum(e.bis);
        return von === bis ? von : `${von} – ${bis}`;
    };
    const mit = (liste) => (liste ?? []).filter((e) => e.anzahl > 0);
    const ohne = (liste) => (liste ?? []).filter((e) => e.anzahl === 0).length;
</script>

{#snippet tabelle(eintraege)}
    <ul class="divide-y divide-light-ui-3 dark:divide-dark-ui-3 rounded-lg border border-light-ui-3 dark:border-dark-ui-3">
        {#each eintraege as e (e.schluessel)}
            <li class="px-4 py-3 text-sm">
                <div class="flex flex-wrap items-baseline gap-x-3">
                    <span class="font-medium text-light-tx dark:text-dark-tx">{e.bezeichnung}</span>
                    <span class="text-light-tx-2 dark:text-dark-tx-2">{e.anzahl}</span>
                    {#if zeitraum(e)}
                        <span class="text-light-tx-2 dark:text-dark-tx-2">{zeitraum(e)}</span>
                    {/if}
                    {#if WO[e.schluessel]}
                        <a href={WO[e.schluessel].href} class="ml-auto text-light-bl dark:text-dark-bl underline">
                            {WO[e.schluessel].text}
                        </a>
                    {/if}
                </div>
                <p class="text-light-tx-2 dark:text-dark-tx-2 mt-0.5">{e.frist}</p>
            </li>
        {/each}
    </ul>
{/snippet}

<PageBody>
    <ZurueckLink href="/profile" label="Profil" />
    <div class="mb-6">
        <h1 class="text-2xl font-bold text-light-tx dark:text-dark-tx">Meine Daten</h1>
        <p class="text-sm text-light-tx-2 dark:text-dark-tx-2 mt-1 max-w-prose">
            Was die Plattform zu dir speichert — unter deinem Pseudonym, nicht unter deinem Namen.
            Die Liste ist vollständig: Sie entsteht aus derselben Aufstellung, nach der dein Konto
            gelöscht wird.
        </p>
    </div>

    {#if fehler}
        <ErrorBanner message={fehler} />
    {:else if !daten}
        <LoadingBanner />
    {:else}
        <section class="mb-8">
            <h2 class="text-lg font-semibold mb-3 text-light-tx dark:text-dark-tx">Deine Daten</h2>
            {@render tabelle(mit(daten.eigene))}
            {#if ohne(daten.eigene)}
                <p class="text-sm text-light-tx-2 dark:text-dark-tx-2 mt-2">
                    {ohne(daten.eigene)} weitere Arten ohne Einträge.
                </p>
            {/if}
        </section>

        {#if mit(daten.spuren).length}
            <section class="mb-8">
                <h2 class="text-lg font-semibold mb-1 text-light-tx dark:text-dark-tx">
                    Vermerke in Daten anderer
                </h2>
                <p class="text-sm text-light-tx-2 dark:text-dark-tx-2 mb-3 max-w-prose">
                    Hier steht nur, dass du etwas getan hast, nicht was. Die Einträge gehören
                    anderen oder der Schule und bleiben; der Bezug zu dir geht mit deinem Konto.
                </p>
                {@render tabelle(mit(daten.spuren))}
            </section>
        {/if}

        <section class="mb-8">
            <h2 class="text-lg font-semibold mb-3 text-light-tx dark:text-dark-tx">
                Außerhalb dieser Übersicht
            </h2>
            <ul class="divide-y divide-light-ui-3 dark:divide-dark-ui-3 rounded-lg border border-light-ui-3 dark:border-dark-ui-3">
                {#each daten.ausserhalb as a (a.bezeichnung)}
                    <li class="px-4 py-3 text-sm">
                        <div class="font-medium text-light-tx dark:text-dark-tx">{a.bezeichnung}</div>
                        <p class="text-light-tx-2 dark:text-dark-tx-2">{a.inhalt}; {a.frist}.</p>
                    </li>
                {/each}
            </ul>
            <p class="text-sm text-light-tx-2 dark:text-dark-tx-2 mt-2">
                Mehr dazu in der <a href="/help/datenschutz" class="text-light-bl dark:text-dark-bl underline">Hilfe zum Datenschutz</a>
                und in der <a href="/info/datenschutz" class="text-light-bl dark:text-dark-bl underline">Datenschutzerklärung</a>.
            </p>
        </section>
    {/if}
</PageBody>

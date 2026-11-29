<script>
    // „Meine Daten“ (0.72, Päckchen BP, F6 a): was die Plattform zu dir speichert, aus derselben
    // Tabelle wie die Kontolöschung (`backend/app/datenschutz/pseudonymspalten.py`). Arten ohne
    // Einträge werden nur gezählt, nicht einzeln gezeigt.
    import { onMount } from "svelte";
    import ZurueckLink from "$lib/components/ZurueckLink.svelte";
    import PageBody from "$lib/components/PageBody.svelte";
    import LoadingBanner from "$lib/components/LoadingBanner.svelte";
    import ErrorBanner from "$lib/components/ErrorBanner.svelte";
    import SuccessBanner from "$lib/components/SuccessBanner.svelte";
    import Dialog from "$lib/components/Dialog.svelte";
    import { getMeineDaten, loescheMeineInhalte } from "$lib/api.js";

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

    // „Alle meine Inhalte löschen“ (F2 b, F8): Bestätigung mit dem eingetippten Wort.
    const WORT = "löschen";
    let dialogOffen = $state(false);
    let eingabe = $state("");
    let loeschtGerade = $state(false);
    let loeschFehler = $state("");
    const bestaetigt = $derived(eingabe.trim().toLocaleLowerCase("de-DE") === WORT);

    // Die Meldung übersteht das Neuladen über die Adresse (`?geloescht=…`).
    const erfolg = $derived.by(() => {
        if (typeof window === "undefined") return "";
        const p = new URLSearchParams(window.location.search);
        if (!p.has("geloescht")) return "";
        const aufbewahrt = Number(p.get("aufbewahrt") || 0);
        return "Deine Inhalte wurden gelöscht." + (aufbewahrt
            ? ` ${aufbewahrt === 1 ? "Ein Chat bleibt" : `${aufbewahrt} Chats bleiben`}, solange die Schule ihn aufbewahren muss.`
            : "");
    });

    async function loeschen() {
        loeschFehler = "";
        loeschtGerade = true;
        try {
            const z = await loescheMeineInhalte(eingabe);
            // Ganz neu laden: Seitenleiste, Verlauf und Werkstatt halten sonst alte Listen.
            window.location.href = `/profile/data?geloescht=1&aufbewahrt=${z.chats_aufbewahrt}`;
        } catch (e) {
            loeschFehler = e.message;
            loeschtGerade = false;
        }
    }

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

    {#if erfolg}
        <div class="mb-6"><SuccessBanner message={erfolg} /></div>
    {/if}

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

        <section class="mb-8">
            <h2 class="text-lg font-semibold mb-1 text-light-tx dark:text-dark-tx">
                Kopie herunterladen
            </h2>
            <p class="text-sm text-light-tx-2 dark:text-dark-tx-2 mb-3 max-w-prose">
                Alle deine Daten von oben in einer Datei (JSON), mit deinen Chats und Nachrichten.
                Dateien aus der Werkstatt und Bilder stehen nur mit ihren Angaben darin;
                herunterladen kannst du sie in der Werkstatt. Bewahre die Datei sorgfältig auf:
                Sie enthält alles, was du geschrieben hast.
            </p>
            <a
                href="/api/datenschutz/meine-daten/export"
                download
                class="inline-block px-4 py-2 rounded-lg bg-primary dark:bg-primary-dark text-on-fill text-sm font-medium"
            >
                Kopie herunterladen
            </a>
        </section>

        <section class="mb-8">
            <h2 class="text-lg font-semibold mb-1 text-light-tx dark:text-dark-tx">
                Alle meine Inhalte löschen
            </h2>
            <p class="text-sm text-light-tx-2 dark:text-dark-tx-2 mb-3 max-w-prose">
                Löscht deine Chats, deine Werkstatt, deine Einstellungen, private Bausteine und
                Assistenten und deine Zugänge für KI-Programme. Dein Konto und dein Budget bleiben,
                ebenso alles, was du mit anderen teilst. Die Einrichtung beginnt danach von vorn.
                Das lässt sich nicht rückgängig machen.
            </p>
            <button
                type="button"
                onclick={() => { eingabe = ""; loeschFehler = ""; dialogOffen = true; }}
                class="px-4 py-2 rounded-lg bg-light-re dark:bg-dark-re text-on-fill text-sm font-medium"
            >
                Inhalte löschen …
            </button>
        </section>
    {/if}

    <Dialog open={dialogOffen} onClose={() => (dialogOffen = false)} titelId="inhalte-loeschen-titel">
        <div class="p-6 space-y-4">
            <h2 id="inhalte-loeschen-titel" class="text-lg font-semibold text-light-tx dark:text-dark-tx">
                Alle deine Inhalte löschen?
            </h2>
            <p class="text-sm text-light-tx dark:text-dark-tx">
                Chats, Werkstatt, Einstellungen, private Bausteine und Assistenten und Zugänge für
                KI-Programme sind danach weg. Konto und Budget bleiben.
            </p>
            <label class="block text-sm text-light-tx dark:text-dark-tx">
                Zum Bestätigen „{WORT}“ eintippen:
                <input
                    type="text"
                    bind:value={eingabe}
                    autocomplete="off"
                    data-autofocus
                    class="mt-1 w-full px-3 py-2 rounded-lg border border-light-ui-3 dark:border-dark-ui-3
                           bg-light-bg dark:bg-dark-bg text-light-tx dark:text-dark-tx"
                />
            </label>
            {#if loeschFehler}<ErrorBanner message={loeschFehler} />{/if}
            <div class="flex justify-end gap-2">
                <button
                    type="button"
                    onclick={() => (dialogOffen = false)}
                    class="px-4 py-2 rounded-lg text-sm text-light-tx dark:text-dark-tx
                           border border-light-ui-3 dark:border-dark-ui-3"
                >
                    Abbrechen
                </button>
                <button
                    type="button"
                    disabled={!bestaetigt || loeschtGerade}
                    onclick={loeschen}
                    class="px-4 py-2 rounded-lg text-sm font-medium bg-light-re dark:bg-dark-re text-on-fill
                           disabled:opacity-50"
                >
                    {loeschtGerade ? "Wird gelöscht …" : "Endgültig löschen"}
                </button>
            </div>
        </div>
    </Dialog>
</PageBody>

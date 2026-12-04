<script>
    // Persönliche Verbrauchsstatistik (Päckchen AI, E29): nur aus den eigenen Chats,
    // keine Vergleiche. Lädt erst, wenn der Abschnitt aufgeklappt wird.
    import { budget } from "$lib/stores/budget.js";
    import { holeVerbrauchStatistik } from "$lib/api.js";
    import { wochenBalken, tabelle, schuljahrTexte } from "$lib/verbrauch_statistik.js";
    import ErrorBanner from "./ErrorBanner.svelte";
    import LoadingBanner from "./LoadingBanner.svelte";

    let offen = $state(false);
    let daten = $state(null);
    let fehler = $state("");
    let laedt = $state(false);

    let kurs = $derived($budget?.eur_usd_rate);
    let faktor = $derived($budget?.einheiten_je_euro ?? undefined);
    let balken = $derived(daten ? wochenBalken(daten.wochen, kurs, faktor) : []);
    let modelle = $derived(daten ? tabelle(daten.je_modell, "modell", kurs, faktor) : []);
    let assistenten = $derived(daten ? tabelle(daten.je_assistent, "assistent", kurs, faktor) : []);
    let jahr = $derived(daten ? schuljahrTexte(daten.schuljahr, kurs, faktor) : null);
    // Beschriftung nur an jeder vierten Woche — 13 Daten nebeneinander lassen sich nicht lesen.
    let jedeNte = $derived(balken.length > 7 ? 4 : 1);

    async function laden() {
        if (daten || laedt) return;
        laedt = true;
        fehler = "";
        try {
            daten = await holeVerbrauchStatistik();
        } catch (e) {
            fehler = e?.message ?? "Die Statistik ist gerade nicht verfügbar.";
        } finally {
            laedt = false;
        }
    }

    function umschalten(e) {
        offen = e.currentTarget.open;
        if (offen) laden();
    }
</script>

<!-- Gestaltung wie „SSO-Mitgliedschaften“ im Profil: die ganze Box klappt auf. Titel „Mein …“ wie
     alle Namen von Orten (bis 04.12.2026 „Dein Verbrauch“, docs/dev/frontend-konventionen.md). -->
<details
    class="rounded-lg border border-light-ui-3 dark:border-dark-ui-3 bg-light-bg-2 dark:bg-dark-bg-2"
    ontoggle={umschalten}
>
    <summary
        class="cursor-pointer select-none px-4 py-3 text-sm font-medium text-light-tx dark:text-dark-tx"
    >
        Mein Verbrauch
    </summary>

    <div class="px-4 pb-4 pt-1 space-y-4 text-sm text-light-tx-2 dark:text-dark-tx-2">
        {#if laedt}
            <LoadingBanner />
        {:else if fehler}
            <ErrorBanner message={fehler} />
        {:else if daten}
            <div class="space-y-1">
                {#if jahr?.summe}<p>{jahr.summe}</p>{/if}
                {#if jahr?.geloescht}<p>{jahr.geloescht}</p>{/if}
                <p class="text-xs">
                    Gezählt werden deine Chats, die es noch gibt. Niemand sonst sieht diese Zahlen.
                </p>
            </div>

            {#if balken.length}
                <figure>
                    <figcaption class="mb-1 font-medium text-light-tx dark:text-dark-tx">
                        Je Woche
                    </figcaption>
                    <div class="flex items-end gap-0.5 h-24" role="list">
                        {#each balken as w (w.montag)}
                            <div
                                class="flex-1 h-full flex items-end"
                                role="listitem"
                                title="Woche ab {w.beschriftung}: {w.text} · {w.nachrichten} Nachrichten"
                                aria-label="Woche ab {w.beschriftung}: {w.text}, {w.nachrichten} Nachrichten"
                            >
                                <div
                                    class="w-full rounded-t-sm bg-primary dark:bg-primary-dark"
                                    style="height: {w.anteil > 0 ? Math.max(w.anteil * 100, 3) : 0}%"
                                ></div>
                            </div>
                        {/each}
                    </div>
                    <div class="flex gap-0.5 mt-1 border-t border-light-ui-3 dark:border-dark-ui-3 pt-1 text-xs" aria-hidden="true">
                        {#each balken as w, i (w.montag)}
                            <span class="flex-1 whitespace-nowrap overflow-visible">
                                {(balken.length - 1 - i) % jedeNte === 0 ? w.beschriftung : ""}
                            </span>
                        {/each}
                    </div>
                </figure>
            {/if}

            {#if modelle.length || assistenten.length}
                <div class="grid gap-4 sm:grid-cols-2">
                    {#each [{ titel: "Je Modell", zeilen: modelle }, { titel: "Je Assistent", zeilen: assistenten }] as t (t.titel)}
                        <table class="w-full">
                            <caption class="text-left mb-1 font-medium text-light-tx dark:text-dark-tx">
                                {t.titel} <span class="font-normal">(dieses Schuljahr)</span>
                            </caption>
                            <thead class="sr-only">
                                <tr><th>Name</th><th>Verbrauch</th><th>Nachrichten</th></tr>
                            </thead>
                            <tbody>
                                {#each t.zeilen as z (z.name)}
                                    <tr class="border-t border-light-ui-3 dark:border-dark-ui-3">
                                        <td class="py-1 pr-2">{z.name}</td>
                                        <td class="py-1 pr-2 text-right whitespace-nowrap">{z.text}</td>
                                        <td class="py-1 text-right whitespace-nowrap text-xs">
                                            {z.nachrichten} Nachr.
                                        </td>
                                    </tr>
                                {/each}
                            </tbody>
                        </table>
                    {/each}
                </div>
            {:else}
                <p>In deinen Chats steht für dieses Schuljahr noch kein Verbrauch.</p>
            {/if}
        {/if}
    </div>
</details>

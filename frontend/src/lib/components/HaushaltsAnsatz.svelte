<script>
    // Haushaltsansatz je Haushaltsjahr (0.86, Päckchen AI Teil B) — oben auf `/budget`,
    // einklappbar. Die Schulleitung geht vom festen Gesamtbetrag aus und verteilt ihn auf
    // Schüler:innen, Lehrkräfte und System; die Wochenbeträge darunter folgen daraus.
    // Eingetragen werden laufendes und nächstes Haushaltsjahr, ältere stehen als Archiv da.
    // Die Haushaltsjahr-Sicht (Verbrauch gegen Ansatz) steht im selben Block.
    import { saveBudgetAnsatz } from "$lib/api.js";
    import {
        anteilProzent,
        feldwert,
        jahresStatus,
        verteilung,
        zeitraumText,
    } from "$lib/haushaltsansatz.js";
    import { betrag } from "$lib/kostendiagramm.js";
    import ErrorBanner from "$lib/components/ErrorBanner.svelte";
    import SuccessBanner from "$lib/components/SuccessBanner.svelte";
    import HaushaltsjahrSicht from "$lib/components/HaushaltsjahrSicht.svelte";

    /**
     * daten: Antwort von `GET /admin/budgets/ansatz` (lädt die Seite, weil die Tabelle der
     * Wochenbeträge sie auch braucht); ongespeichert: danach neu laden.
     */
    let { daten, ongespeichert = () => {} } = $props();

    let jahr = $state(null); // das Jahr, das gerade bearbeitet wird
    let gesamt = $state("");
    let lehrkraefte = $state("");
    let anteil = $state("");
    let speichert = $state(false);
    let speicherFehler = $state(null);
    let gespeichert = $state(null);
    let stand = $state(0); // lässt die Haushaltsjahr-Sicht neu laden

    let laufend = $derived(daten?.jahre.find((j) => j.haushaltsjahr === daten.laufendes_jahr));
    let posten = $derived(verteilung(gesamt, lehrkraefte, anteil));
    // Ohne Ansatz fürs laufende Jahr offen, sonst eingeklappt mit der Kurzfassung.
    let offen = $derived(!laufend?.eingetragen || jahr !== null);

    function bearbeiten(j) {
        jahr = j.haushaltsjahr;
        gespeichert = null;
        speicherFehler = null;
        gesamt = j.eingetragen ? feldwert(j.summe_eur) : "";
        lehrkraefte = j.eingetragen ? feldwert(j.lehrkraefte_eur) : "";
        anteil = String(anteilProzent(j, daten.system_anteil)).replace(".", ",");
    }

    async function speichern() {
        if (!posten || speichert) return;
        speichert = true;
        speicherFehler = null;
        try {
            await saveBudgetAnsatz(jahr, posten);
            gespeichert = `Haushaltsansatz ${jahr} gespeichert.`;
            jahr = null;
            stand++;
            ongespeichert();
        } catch (e) {
            speicherFehler = e.message ?? "Das ließ sich nicht speichern.";
        } finally {
            speichert = false;
        }
    }

    const feld =
        "w-32 px-2 py-1 rounded border border-light-ui-3 dark:border-dark-ui-3 " +
        "bg-light-bg dark:bg-dark-bg text-light-tx dark:text-dark-tx text-sm text-right block mt-1";
    const zelle = "p-3 text-right text-light-tx dark:text-dark-tx tabular-nums";
    const kopf = "p-3 text-light-tx dark:text-dark-tx font-semibold";
</script>

{#if daten}
    <details open={offen} class="mb-8 rounded-lg border border-light-ui-3 dark:border-dark-ui-3 bg-light-bg-2 dark:bg-dark-bg-2">
        <summary class="cursor-pointer px-4 py-3 text-light-tx dark:text-dark-tx">
            <span class="font-semibold">Haushaltsansatz {laufend?.haushaltsjahr}</span>
            {#if laufend?.eingetragen}
                <span class="text-sm text-light-tx-2 dark:text-dark-tx-2">
                    · {betrag(laufend.summe_eur)} — Schüler:innen {betrag(laufend.schueler_eur)},
                    Lehrkräfte {betrag(laufend.lehrkraefte_eur)}, System {betrag(laufend.system_eur)}
                </span>
            {:else}
                <span class="text-sm text-light-re dark:text-dark-re">· noch nicht eingetragen</span>
            {/if}
        </summary>

        <div class="px-4 pb-4">
            <p class="text-sm text-light-tx-2 dark:text-dark-tx-2 mb-4 max-w-prose">
                Was die Schule je Haushaltsjahr für die Plattform einplant, verteilt auf drei
                Posten. Das Haushaltsjahr beginnt im Dezember: Der Verbrauch von Dezember bis
                November zählt gegen den Ansatz des folgenden Kalenderjahres.
            </p>

            {#if gespeichert}<div class="mb-4"><SuccessBanner message={gespeichert} /></div>{/if}

            <div class="bg-light-ui dark:bg-dark-ui rounded-lg border border-light-ui-3 dark:border-dark-ui-3 overflow-x-auto">
                <table class="w-full text-sm">
                    <thead class="text-left border-b border-light-ui-3 dark:border-dark-ui-3">
                        <tr>
                            <th class={kopf}>Haushaltsjahr</th>
                            <th class="{kopf} text-right">Gesamt</th>
                            <th class="{kopf} text-right">Schüler:innen</th>
                            <th class="{kopf} text-right">Lehrkräfte</th>
                            <th class="{kopf} text-right">System</th>
                            <th class="p-3"><span class="sr-only">Aktion</span></th>
                        </tr>
                    </thead>
                    <tbody>
                        {#each daten.jahre as j (j.haushaltsjahr)}
                            <tr class="border-t border-light-ui-3 dark:border-dark-ui-3 first:border-t-0">
                                <td class="p-3 text-light-tx dark:text-dark-tx">
                                    <span class="font-medium">{j.haushaltsjahr}</span>
                                    <span class="text-light-tx-3 dark:text-dark-tx-3">
                                        · {jahresStatus(j.haushaltsjahr, daten.laufendes_jahr)}
                                    </span>
                                    <div class="text-xs text-light-tx-2 dark:text-dark-tx-2">
                                        {zeitraumText(j.von, j.bis)}
                                    </div>
                                </td>
                                {#if j.eingetragen}
                                    <td class="{zelle} font-semibold">{betrag(j.summe_eur)}</td>
                                    <td class={zelle}>{betrag(j.schueler_eur)}</td>
                                    <td class={zelle}>{betrag(j.lehrkraefte_eur)}</td>
                                    <td class={zelle}>{betrag(j.system_eur)}</td>
                                {:else}
                                    <td colspan="4" class="p-3 text-right text-light-tx-3 dark:text-dark-tx-3">
                                        nicht eingetragen
                                    </td>
                                {/if}
                                <td class="p-3 text-right">
                                    {#if j.bearbeitbar}
                                        <button onclick={() => bearbeiten(j)}
                                                class="knopf-zweit px-3 py-1 rounded text-sm">
                                            {j.eingetragen ? "Ändern" : "Eintragen"}
                                        </button>
                                    {/if}
                                </td>
                            </tr>
                        {/each}
                    </tbody>
                </table>
            </div>

            {#if jahr !== null}
                <div class="mt-4 rounded-lg border border-light-ui-3 dark:border-dark-ui-3 bg-light-ui dark:bg-dark-ui p-4">
                    <h3 class="text-base font-semibold text-light-tx dark:text-dark-tx mb-1">
                        Haushaltsjahr {jahr}
                    </h3>
                    <p class="text-sm text-light-tx-2 dark:text-dark-tx-2 mb-3 max-w-prose">
                        Gesamtbetrag und Lehrkräfte eintragen; die Schüler:innen bekommen den Rest,
                        davon geht der Systemanteil ab.
                    </p>
                    <div class="flex flex-wrap gap-4 mb-3">
                        <label class="text-sm text-light-tx-2 dark:text-dark-tx-2">
                            Gesamtbetrag (€)
                            <input bind:value={gesamt} inputmode="decimal" class={feld} />
                        </label>
                        <label class="text-sm text-light-tx-2 dark:text-dark-tx-2">
                            Lehrkräfte (€)
                            <input bind:value={lehrkraefte} inputmode="decimal" class={feld} />
                        </label>
                        <label class="text-sm text-light-tx-2 dark:text-dark-tx-2">
                            System (% des Schülerpostens)
                            <input bind:value={anteil} inputmode="decimal" class={feld} />
                        </label>
                    </div>
                    {#if posten}
                        <p class="text-sm text-light-tx dark:text-dark-tx mb-4">
                            Schüler:innen <strong>{betrag(posten.schueler_eur)}</strong> ·
                            Lehrkräfte <strong>{betrag(posten.lehrkraefte_eur)}</strong> ·
                            System <strong>{betrag(posten.system_eur)}</strong>
                        </p>
                    {:else}
                        <p class="text-sm text-light-tx-2 dark:text-dark-tx-2 mb-4">
                            Gesamtbetrag und Lehrkräfte als Euro-Beträge eintragen (Lehrkräfte
                            höchstens der Gesamtbetrag), den Systemanteil zwischen 0 und 100 %.
                        </p>
                    {/if}

                    {#if speicherFehler}<ErrorBanner message={speicherFehler} />{/if}

                    <div class="flex gap-3">
                        <button onclick={() => (jahr = null)} disabled={speichert}
                                class="knopf-zweit px-4 py-2 rounded text-sm disabled:opacity-50">
                            Abbrechen
                        </button>
                        <button onclick={speichern} disabled={!posten || speichert}
                                class="px-4 py-2 rounded bg-primary dark:bg-primary-dark text-on-fill text-sm
                                       hover:bg-primary/90 dark:hover:bg-primary-dark/90
                                       disabled:opacity-50 disabled:cursor-not-allowed">
                            {speichert ? "Speichert…" : "Speichern"}
                        </button>
                    </div>
                </div>
            {/if}

            <HaushaltsjahrSicht {stand} />
        </div>
    </details>
{/if}

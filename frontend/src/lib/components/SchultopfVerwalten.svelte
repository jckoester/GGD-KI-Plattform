<script>
    // Schultopf auf `/budget` (0.86, Päckchen AI Teil B, Schritt 4): Stand je Topf und
    // Reserve bzw. Korrektur von Hand buchen — bis 0.85 nur mit `scripts/budget_topf.py`.
    // Die Reserve ist ein fester Euro-Betrag; vorgeschlagen werden `reserve_wochen`
    // Wochenbeträge je Person (E6, E25). Rechnung und Prüfung: `lib/schultopf.js`.
    import { onMount } from "svelte";
    import { getSchultopf, postSchultopf } from "$lib/api.js";
    import { ART_NAME, TOPF_NAME, buchungAus, reserveVorschlag } from "$lib/schultopf.js";
    import { betrag } from "$lib/kostendiagramm.js";
    import Dialog from "$lib/components/Dialog.svelte";
    import ErrorBanner from "$lib/components/ErrorBanner.svelte";
    import SuccessBanner from "$lib/components/SuccessBanner.svelte";

    let daten = $state(null);
    let fehler = $state(null);

    let topf = $state("schueler");
    let art = $state("reserve");
    let eingabe = $state("");
    let grund = $state("");
    let personen = $state("");
    let pruefung = $state(null); // Meldung, wenn die Eingaben nicht reichen
    let bestaetigen = $state(null); // die geprüfte Buchung
    let bucht = $state(false);
    let buchFehler = $state(null);
    let gebucht = $state(null);

    let gewaehlt = $derived(daten?.toepfe.find((t) => t.topf === topf));
    let vorschlag = $derived(
        gewaehlt ? reserveVorschlag(daten.reserve_wochen, gewaehlt.wochenbetrag_schnitt_eur, personen) : null,
    );

    async function laden() {
        try {
            daten = await getSchultopf();
            fehler = null;
        } catch (e) {
            fehler = e.message ?? "Der Schultopf ließ sich nicht laden.";
        }
    }

    onMount(laden);

    // Personenzahl mit den angemeldeten Konten des gewählten Topfs vorbelegen.
    $effect(() => {
        if (gewaehlt) personen = String(gewaehlt.konten);
    });

    function pruefen() {
        gebucht = null;
        const r = buchungAus({ topf, art, betrag: eingabe, grund });
        pruefung = r.fehler ?? null;
        bestaetigen = r.buchung ?? null;
        buchFehler = null;
    }

    async function buchen() {
        if (!bestaetigen || bucht) return;
        bucht = true;
        buchFehler = null;
        try {
            daten = await postSchultopf(bestaetigen);
            gebucht = `${bestaetigen.art === "reserve" ? "Reserve" : "Korrektur"} über ${betrag(bestaetigen.betrag_eur)} in den Topf ${TOPF_NAME[bestaetigen.topf]} gebucht.`;
            bestaetigen = null;
            eingabe = "";
            grund = "";
        } catch (e) {
            buchFehler = e.message ?? "Die Buchung ist gescheitert.";
        } finally {
            bucht = false;
        }
    }

    function datum(s) {
        return new Date(s).toLocaleDateString("de-DE");
    }

    const kopf = "p-3 font-semibold text-light-tx dark:text-dark-tx";
    const zahl = "p-3 text-right text-light-tx dark:text-dark-tx tabular-nums";
    const feld =
        "px-3 py-2 rounded border border-light-ui-3 dark:border-dark-ui-3 " +
        "bg-light-bg-2 dark:bg-dark-bg-2 text-light-tx dark:text-dark-tx text-sm";
</script>

<section class="mt-10 pt-6 border-t border-light-ui-3 dark:border-dark-ui-3">
    <h2 class="text-lg font-semibold text-light-tx dark:text-dark-tx mb-1">Schultopf</h2>
    <p class="text-sm text-light-tx-2 dark:text-dark-tx-2 mb-4 max-w-prose">
        Aus dem Schultopf holen sich Schüler:innen und Lehrkräfte Nachschläge. Er füllt sich mit
        dem, was über den Vorsprung hinaus verfällt; eine <strong>Reserve</strong> gibt ihm zu
        Beginn des Schuljahres Liquidität. Mit einer <strong>Korrektur</strong> lässt sich ein
        Betrag auch abziehen. Der Topf gilt je Schuljahr{#if daten}{" ("}{daten.schuljahr}){/if}.
    </p>

    {#if fehler}
        <ErrorBanner message={fehler} />
    {:else if daten}
        <div class="bg-light-ui dark:bg-dark-ui rounded-lg border border-light-ui-3 dark:border-dark-ui-3 overflow-x-auto mb-4">
            <table class="w-full text-sm">
                <thead class="text-left border-b border-light-ui-3 dark:border-dark-ui-3">
                    <tr>
                        <th class={kopf}>Topf</th>
                        <th class="{kopf} text-right">Stand</th>
                        {#each ["reserve", "verfall", "nachschlag", "korrektur"] as a (a)}
                            <th class="{kopf} text-right">{ART_NAME[a]}</th>
                        {/each}
                    </tr>
                </thead>
                <tbody>
                    {#each daten.toepfe as t (t.topf)}
                        <tr class="border-t border-light-ui-3 dark:border-dark-ui-3 first:border-t-0">
                            <td class="p-3 text-light-tx dark:text-dark-tx">{TOPF_NAME[t.topf]}</td>
                            <td class="{zahl} font-semibold">{betrag(t.stand_eur)}</td>
                            {#each ["reserve", "verfall", "nachschlag", "korrektur"] as a (a)}
                                <td class={zahl}>{betrag(t.summen_eur[a] ?? 0)}</td>
                            {/each}
                        </tr>
                    {/each}
                </tbody>
            </table>
        </div>

        {#if gebucht}<div class="mb-3"><SuccessBanner message={gebucht} /></div>{/if}

        <div class="flex gap-4 mb-3 text-sm" role="radiogroup" aria-label="Art der Buchung">
            <label class="flex items-center gap-2 text-light-tx dark:text-dark-tx">
                <input type="radio" bind:group={art} value="reserve" /> Reserve
            </label>
            <label class="flex items-center gap-2 text-light-tx dark:text-dark-tx">
                <input type="radio" bind:group={art} value="korrektur" /> Korrektur (auch negativ)
            </label>
        </div>
        <div class="grid gap-3 sm:grid-cols-3 mb-3">
            <label class="text-sm text-light-tx-2 dark:text-dark-tx-2">
                Topf
                <select bind:value={topf} class="auswahl w-full {feld}">
                    <option value="schueler">Schüler:innen</option>
                    <option value="lehrkraefte">Lehrkräfte</option>
                </select>
            </label>
            <label class="text-sm text-light-tx-2 dark:text-dark-tx-2">
                Betrag (€)
                <input bind:value={eingabe} inputmode="decimal" placeholder={art === "reserve" ? "120" : "-5,00"}
                       class="w-full {feld}" />
            </label>
            <label class="text-sm text-light-tx-2 dark:text-dark-tx-2">
                Grund (steht bei der Buchung)
                <input bind:value={grund} placeholder={art === "reserve" ? "z. B. Haushalt 2027" : "z. B. Fehlbuchung"}
                       class="w-full {feld}" />
            </label>
        </div>

        {#if art === "reserve" && gewaehlt}
            <p class="text-sm text-light-tx-2 dark:text-dark-tx-2 mb-3">
                Vorschlag: {daten.reserve_wochen} Wochenbeträge × Ø {betrag(gewaehlt.wochenbetrag_schnitt_eur)} ×
                <input bind:value={personen} inputmode="numeric" aria-label="Personenzahl für den Vorschlag"
                       class="w-20 px-2 py-0.5 rounded border border-light-ui-3 dark:border-dark-ui-3 bg-light-bg dark:bg-dark-bg text-light-tx dark:text-dark-tx text-right" />
                Personen
                {#if vorschlag !== null}
                    = <strong class="text-light-tx dark:text-dark-tx">{betrag(vorschlag)}</strong>
                    <button type="button" onclick={() => (eingabe = String(vorschlag))}
                            class="ml-2 text-light-bl dark:text-dark-bl hover:underline">übernehmen</button>
                {/if}
            </p>
        {/if}

        {#if pruefung}<p class="text-sm text-light-re dark:text-dark-re mb-3">{pruefung}</p>{/if}

        <button onclick={pruefen}
                class="px-4 py-2 rounded bg-primary dark:bg-primary-dark text-on-fill text-sm
                       hover:bg-primary/90 dark:hover:bg-primary-dark/90">
            Buchen …
        </button>

        {#if daten.buchungen.length}
            <h3 class="text-sm font-semibold text-light-tx dark:text-dark-tx mt-6 mb-1">
                Letzte Buchungen von Hand
            </h3>
            <ul class="text-sm text-light-tx-2 dark:text-dark-tx-2 space-y-0.5">
                {#each daten.buchungen as b, i (i)}
                    <li>
                        {datum(b.erstellt_am)} · {TOPF_NAME[b.topf]} · {b.art === "reserve" ? "Reserve" : "Korrektur"}
                        {betrag(b.betrag_eur)}{#if b.grund}{" — "}{b.grund}{/if}
                    </li>
                {/each}
            </ul>
        {/if}
    {/if}
</section>

<Dialog open={!!bestaetigen} onClose={() => { if (!bucht) bestaetigen = null; }} titelId="topf-buchen-titel">
    {#if bestaetigen}
        <h2 id="topf-buchen-titel" class="text-lg font-semibold text-light-tx dark:text-dark-tx mb-2">
            {bestaetigen.art === "reserve" ? "Reserve" : "Korrektur"} buchen?
        </h2>
        <p class="text-sm text-light-tx dark:text-dark-tx mb-1">
            <strong>{betrag(bestaetigen.betrag_eur)}</strong> in den Topf
            <strong>{TOPF_NAME[bestaetigen.topf]}</strong> — „{bestaetigen.grund}“.
        </p>
        <p class="text-xs text-light-tx-2 dark:text-dark-tx-2 mb-4">
            Die Buchung steht im Audit-Log und lässt sich nur mit einer Korrektur ausgleichen.
        </p>
        {#if buchFehler}<p class="text-sm text-light-re dark:text-dark-re mb-3">{buchFehler}</p>{/if}
        <div class="flex justify-end gap-3">
            <button onclick={() => (bestaetigen = null)} disabled={bucht}
                    class="knopf-zweit px-4 py-2 rounded text-sm disabled:opacity-50">Abbrechen</button>
            <button onclick={buchen} disabled={bucht}
                    class="px-4 py-2 rounded bg-primary dark:bg-primary-dark text-on-fill text-sm
                           hover:bg-primary/90 dark:hover:bg-primary-dark/90 disabled:opacity-50">
                {bucht ? "Bucht…" : "Buchen"}
            </button>
        </div>
    {/if}
</Dialog>

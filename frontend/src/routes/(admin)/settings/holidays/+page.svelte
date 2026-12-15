<script>
    import PageBody from "$lib/components/PageBody.svelte";
    import ZurueckLink from "$lib/components/ZurueckLink.svelte";
    import { onMount } from "svelte";
    import { CalendarDays, Copy, RefreshCw, Save } from "@lucide/svelte";
    import {
        getHolidayProposal,
        applyHolidayProposal,
        getSchuljahre,
        speichereSchuljahr,
        exportUrl,
        anlegenNaechstesSchuljahr,
        setzeStichtag,
    } from "$lib/api.js";
    import ErrorBanner from "$lib/components/ErrorBanner.svelte";
    import InfoBanner from "$lib/components/InfoBanner.svelte";
    import WarningBanner from "$lib/components/WarningBanner.svelte";
    import SuccessBanner from "$lib/components/SuccessBanner.svelte";
    import LoadingBanner from "$lib/components/LoadingBanner.svelte";

    let vorschlag = $state(null);
    // Ohne Auswahl entscheidet das laufende Schuljahr. Zum Jahreswechsel wäre
    // das ein Zirkelschluss — dann wählt der Admin das neue Jahr hier aus.
    let gewaehltesJahr = $state("");
    // Halbjahreswechsel: eine Schulentscheidung, die die Quelle nicht kennt (Schritt 5).
    let halbjahr = $state("");
    let neuesHalbjahr = $state("");
    let stichtagEingabe = $state("");
    let stichtagMeldung = $state("");
    let legtAn = $state(false);

    // Schuljahre direkt bearbeiten (Nachtrag 5a): ohne Stundenplanquelle.
    let schuljahre = $state(null);
    let schuljahrFehler = $state("");
    let entwurf = $state(null);
    let entwurfNeu = $state(false);
    let schuljahrMeldung = $state("");
    let sichert = $state(false);

    async function ladeSchuljahre() {
        try {
            schuljahre = await getSchuljahre();
            schuljahrFehler = "";
        } catch (err) {
            schuljahrFehler = err.message;
        }
    }

    onMount(ladeSchuljahre);

    function leererEntwurf(name) {
        return {
            schuljahr: name,
            beginn: "",
            ende: "",
            halbjahreswechsel: "",
            ab_zaehlung: "unterrichtswoche",
            ferien: [],
            feiertage: [],
            unterrichtsfreie_tage: [],
        };
    }

    function bearbeite(jahr) {
        // Tiefe Kopie: Bearbeitet wird nur der Entwurf, die Liste bleibt bis zum Speichern unberührt.
        entwurf = JSON.parse(JSON.stringify(jahr));
        entwurfNeu = false;
        schuljahrMeldung = "";
        schuljahrFehler = "";
    }

    function neuAnlegen(name) {
        entwurf = leererEntwurf(name);
        entwurfNeu = true;
        schuljahrMeldung = "";
        schuljahrFehler = "";
    }

    function abbrechen() {
        entwurf = null;
        schuljahrFehler = "";
    }

    async function schuljahrSpeichern() {
        sichert = true;
        schuljahrFehler = "";
        schuljahrMeldung = "";
        try {
            const ergebnis = await speichereSchuljahr(entwurf.schuljahr, entwurf);
            schuljahrMeldung = `Gespeichert: Schuljahr ${ergebnis.schuljahr}.`;
            entwurf = null;
            await ladeSchuljahre();
            vorschlag = null;
        } catch (err) {
            schuljahrFehler = err.message;
        } finally {
            sichert = false;
        }
    }

    function zeileHinzu(liste, leer) {
        entwurf[liste] = [...entwurf[liste], leer];
    }

    function zeileWeg(liste, index) {
        entwurf[liste] = entwurf[liste].filter((_, i) => i !== index);
    }
    let laedt = $state(false);
    let fehler = $state("");
    let kopiert = $state(false);

    async function laden() {
        laedt = true;
        fehler = "";
        kopiert = false;
        try {
            vorschlag = await getHolidayProposal(gewaehltesJahr || null);
            const aktiv = (vorschlag.schuljahre ?? []).find((j) => j.gewaehlt);
            if (aktiv) gewaehltesJahr = aktiv.name;
            halbjahr = vorschlag.halbjahreswechsel;
            stichtagEingabe = vorschlag.stichtag;
        } catch (err) {
            fehler = err.message;
            vorschlag = null;
        } finally {
            laedt = false;
        }
    }

    let uebernehme = $state(false);
    let ergebnis = $state(null);

    async function uebernehmen() {
        uebernehme = true;
        fehler = "";
        ergebnis = null;
        try {
            ergebnis = await applyHolidayProposal(true, gewaehltesJahr || null, halbjahr || null);
            // Frisch nachladen: Danach steht dort, was tatsächlich gespeichert ist.
            vorschlag = await getHolidayProposal(gewaehltesJahr || null);
        } catch (err) {
            fehler = err.message;
        } finally {
            uebernehme = false;
        }
    }

    async function kommendesAnlegen() {
        legtAn = true;
        fehler = "";
        ergebnis = null;
        try {
            const r = await anlegenNaechstesSchuljahr(neuesHalbjahr);
            ergebnis = { gespeichert: true, schuljahr: r.schuljahr };
            vorschlag = await getHolidayProposal(gewaehltesJahr || null);
        } catch (err) {
            fehler = err.message;
        } finally {
            legtAn = false;
        }
    }

    async function stichtagSpeichern() {
        fehler = "";
        stichtagMeldung = "";
        try {
            await setzeStichtag(stichtagEingabe);
            stichtagMeldung = `Gespeichert: Das neue Schuljahr gilt ab ${stichtagEingabe}.`;
            vorschlag = await getHolidayProposal(gewaehltesJahr || null);
        } catch (err) {
            fehler = err.message;
        }
    }

    async function kopieren() {
        await navigator.clipboard.writeText(vorschlag.yaml);
        kopiert = true;
    }

    // `new Date("2025-09-15")` liest ISO-Datumsangaben als UTC — in Zeitzonen hinter UTC
    // zeigt das den Vortag. Deshalb die Bestandteile direkt in ein lokales Datum setzen.
    function alsDatum(iso) {
        const [j, m, t] = iso.split("-").map(Number);
        return new Date(j, m - 1, t);
    }

    function datum(iso) {
        return alsDatum(iso).toLocaleDateString("de-DE", {
            day: "2-digit",
            month: "2-digit",
            year: "numeric",
        });
    }

    function tage(liste) {
        return liste
            .map((t) =>
                alsDatum(t).toLocaleDateString("de-DE", {
                    weekday: "short",
                    day: "2-digit",
                    month: "2-digit",
                    year: "numeric",
                }),
            )
            .join(" · ");
    }
</script>
<PageBody breit>
    <ZurueckLink href="/settings" label="Einstellungen" />

    <h1 class="text-2xl font-semibold text-light-tx dark:text-dark-tx mb-2 flex items-center gap-2">
        <CalendarDays class="w-5 h-5" /> Ferienkalender
    </h1>
    <p class="text-sm text-light-tx-2 dark:text-dark-tx-2 mb-6">
        Liest Ferien und Schuljahresgrenzen aus dem Stundenplan und speichert daraus den
        Kalender des Schuljahres. Den <strong>Halbjahreswechsel</strong> trägt die Schule
        selbst ein — die Stundenplanquelle kennt ihn nicht. Gespeichert wird erst auf
        Knopfdruck.
    </p>

    <section class="mb-8">
        <h2 class="font-semibold text-light-tx dark:text-dark-tx mb-2">Schuljahre</h2>
        <p class="text-sm text-light-tx-2 dark:text-dark-tx-2 mb-3">
            Das laufende und das kommende Schuljahr sind Pflicht. Die Angaben trägst du
            hier selbst ein, unabhängig von der Stundenplanquelle.
        </p>

        {#if schuljahrMeldung}
            <div class="mb-3"><SuccessBanner message={schuljahrMeldung} /></div>
        {/if}
        {#if schuljahrFehler}
            <div class="mb-3"><ErrorBanner message={schuljahrFehler} /></div>
        {/if}

        {#if schuljahre}
            {#if schuljahre.fehlt.length > 0}
                <div class="mb-3">
                    <WarningBanner
                        message={`Noch nicht angelegt: ${schuljahre.fehlt.join(", ")}. Ohne diese Jahre läuft der Kalender nicht.`}
                    />
                </div>
            {/if}

            {#if schuljahre.schuljahre.length === 0}
                <p class="text-sm text-light-tx-2 dark:text-dark-tx-2 mb-3">Kein Schuljahr eingerichtet.</p>
            {:else}
                <ul class="divide-y divide-light-ui-3 dark:divide-dark-ui-3 mb-3">
                    {#each schuljahre.schuljahre as jahr (jahr.schuljahr)}
                        <li class="flex flex-wrap items-center justify-between gap-2 py-2">
                            <span class="text-light-tx dark:text-dark-tx">
                                <strong>{jahr.schuljahr}</strong>
                                <span class="text-sm text-light-tx-2 dark:text-dark-tx-2">
                                    · {datum(jahr.beginn)} – {datum(jahr.ende)} · Halbjahreswechsel {datum(jahr.halbjahreswechsel)}
                                </span>
                                {#if jahr.laufend}
                                    <span class="ml-2 text-xs text-light-bl dark:text-dark-bl">laufend</span>
                                {/if}
                            </span>
                            <span class="flex gap-2">
                                <a
                                    href={exportUrl(`/admin/holidays/schuljahre/export?schuljahr=${encodeURIComponent(jahr.schuljahr)}`)}
                                    download
                                    class="knopf-zweit inline-flex items-center px-3 py-1.5 text-sm rounded-lg"
                                >
                                    YAML
                                </a>
                                <button
                                    onclick={() => bearbeite(jahr)}
                                    class="knopf-zweit inline-flex items-center px-3 py-1.5 text-sm rounded-lg"
                                >
                                    Bearbeiten
                                </button>
                            </span>
                        </li>
                    {/each}
                </ul>
            {/if}

            {#each schuljahre.fehlt as name (name)}
                <button
                    onclick={() => neuAnlegen(name)}
                    class="knopf-zweit inline-flex items-center px-3 py-1.5 text-sm rounded-lg mr-2 mb-2"
                >
                    {name} von Hand anlegen
                </button>
            {/each}
        {/if}

        {#if entwurf}
            <div class="mt-4 p-4 rounded-lg border border-light-ui-3 dark:border-dark-ui-3 space-y-4">
                <h3 class="font-semibold text-light-tx dark:text-dark-tx">
                    {entwurfNeu ? `Schuljahr ${entwurf.schuljahr} anlegen` : `Schuljahr ${entwurf.schuljahr} bearbeiten`}
                </h3>

                <div class="flex flex-wrap gap-3">
                    <label class="text-sm text-light-tx-2 dark:text-dark-tx-2">
                        Beginn
                        <input type="date" bind:value={entwurf.beginn} class="block mt-1 px-3 py-2 rounded-lg bg-light-ui dark:bg-dark-ui border border-light-ui-3 dark:border-dark-ui-3" />
                    </label>
                    <label class="text-sm text-light-tx-2 dark:text-dark-tx-2">
                        Halbjahreswechsel
                        <input type="date" bind:value={entwurf.halbjahreswechsel} class="block mt-1 px-3 py-2 rounded-lg bg-light-ui dark:bg-dark-ui border border-light-ui-3 dark:border-dark-ui-3" />
                    </label>
                    <label class="text-sm text-light-tx-2 dark:text-dark-tx-2">
                        Ende
                        <input type="date" bind:value={entwurf.ende} class="block mt-1 px-3 py-2 rounded-lg bg-light-ui dark:bg-dark-ui border border-light-ui-3 dark:border-dark-ui-3" />
                    </label>
                </div>

                <div>
                    <h4 class="text-sm font-medium text-light-tx-2 dark:text-dark-tx-2 mb-1">Ferien</h4>
                    {#each entwurf.ferien as f, i (i)}
                        <div class="flex flex-wrap gap-2 mb-2 items-center">
                            <input type="text" bind:value={f.name} placeholder="Name" class="px-2 py-1 rounded bg-light-ui dark:bg-dark-ui border border-light-ui-3 dark:border-dark-ui-3" />
                            <input type="date" bind:value={f.von} aria-label="Von" class="px-2 py-1 rounded bg-light-ui dark:bg-dark-ui border border-light-ui-3 dark:border-dark-ui-3" />
                            <input type="date" bind:value={f.bis} aria-label="Bis" class="px-2 py-1 rounded bg-light-ui dark:bg-dark-ui border border-light-ui-3 dark:border-dark-ui-3" />
                            <button onclick={() => zeileWeg("ferien", i)} class="knopf-zweit px-2 py-1 text-sm rounded">Entfernen</button>
                        </div>
                    {/each}
                    <button onclick={() => zeileHinzu("ferien", { name: "", von: "", bis: "" })} class="knopf-zweit px-2 py-1 text-sm rounded">Ferienabschnitt hinzufügen</button>
                </div>

                {#each [["feiertage", "Feiertage"], ["unterrichtsfreie_tage", "Unterrichtsfreie Tage"]] as [liste, titel] (liste)}
                    <div>
                        <h4 class="text-sm font-medium text-light-tx-2 dark:text-dark-tx-2 mb-1">{titel}</h4>
                        {#each entwurf[liste] as t, i (i)}
                            <div class="flex flex-wrap gap-2 mb-2 items-center">
                                <input type="text" bind:value={t.name} placeholder="Name" class="px-2 py-1 rounded bg-light-ui dark:bg-dark-ui border border-light-ui-3 dark:border-dark-ui-3" />
                                <input type="date" bind:value={t.datum} aria-label="Datum" class="px-2 py-1 rounded bg-light-ui dark:bg-dark-ui border border-light-ui-3 dark:border-dark-ui-3" />
                                <button onclick={() => zeileWeg(liste, i)} class="knopf-zweit px-2 py-1 text-sm rounded">Entfernen</button>
                            </div>
                        {/each}
                        <button onclick={() => zeileHinzu(liste, { name: "", datum: "" })} class="knopf-zweit px-2 py-1 text-sm rounded">Tag hinzufügen</button>
                    </div>
                {/each}

                <div class="flex gap-3">
                    <button
                        onclick={schuljahrSpeichern}
                        disabled={sichert}
                        class="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-primary dark:bg-primary-dark text-on-fill disabled:opacity-50"
                    >
                        <Save class="w-4 h-4" /> Speichern
                    </button>
                    <button onclick={abbrechen} class="knopf-zweit px-4 py-2 rounded-lg">Abbrechen</button>
                </div>
            </div>
        {/if}
    </section>

    <button
        onclick={laden}
        disabled={laedt}
        class="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-primary dark:bg-primary-dark
               text-on-fill disabled:opacity-50"
    >
        <RefreshCw class="w-4 h-4" />
        {vorschlag ? "Erneut abrufen" : "Kalender abrufen"}
    </button>

    {#if laedt}
        <div class="mt-4"><LoadingBanner message="Ferienkalender wird abgerufen …" /></div>
    {/if}
    {#if fehler}
        <div class="mt-4"><ErrorBanner message={fehler} /></div>
    {/if}

    {#if vorschlag && vorschlag.configured === false}
        <div class="mt-4"><InfoBanner message={vorschlag.detail} /></div>
    {:else if vorschlag}
        <div class="mt-6 space-y-4">
            <InfoBanner
                message={`Schuljahr ${vorschlag.schuljahr}: ${vorschlag.abschnitte} Abschnitte, ` +
                    `zusammen ${vorschlag.freie_wochentage} unterrichtsfreie Wochentage.`}
            />

            {#if (vorschlag.schuljahre ?? []).length > 0}
                <section>
                    <label
                        for="schuljahr-wahl"
                        class="block text-sm font-medium text-light-tx-2 dark:text-dark-tx-2 mb-2"
                    >
                        Schuljahr
                    </label>
                    <select
                        id="schuljahr-wahl"
                        bind:value={gewaehltesJahr}
                        onchange={laden}
                        class="auswahl px-3 py-2 bg-light-ui dark:bg-dark-ui"
                    >
                        {#each vorschlag.schuljahre as j (j.name)}
                            <option value={j.name}>
                                {j.name} ({datum(j.beginn)} – {datum(j.ende)})
                            </option>
                        {/each}
                    </select>
                    <p class="text-sm text-light-tx-2 dark:text-dark-tx-2 mt-2">
                        Vorausgewählt ist das laufende Schuljahr. Für den Jahreswechsel hier
                        das neue wählen — dann muss auch der Halbjahreswechsel passen.
                    </p>
                </section>
            {/if}

            {#each vorschlag.warnungen as w, i (i)}
                <WarningBanner message={w} />
            {/each}

            {#if vorschlag.neu.length > 0}
                <section>
                    <h2 class="font-semibold text-light-tx dark:text-dark-tx mb-1">
                        Neu gegenüber der Konfiguration ({vorschlag.neu.length} Tage)
                    </h2>
                    <p class="text-sm text-light-tx-2 dark:text-dark-tx-2 mb-2">
                        Diese Tage gelten bislang als Unterrichtstage, sind es aber nicht.
                    </p>
                    <p class="text-sm text-light-tx dark:text-dark-tx">{tage(vorschlag.neu)}</p>
                </section>
            {:else}
                <SuccessBanner message="Die Konfiguration ist bereits vollständig." />
            {/if}

            {#if vorschlag.nur_in_config.length > 0}
                <section>
                    <h2 class="font-semibold text-light-tx dark:text-dark-tx mb-1">
                        Nur in der Konfiguration ({vorschlag.nur_in_config.length} Tage)
                    </h2>
                    <p class="text-sm text-light-tx-2 dark:text-dark-tx-2 mb-2">
                        Diese Tage kennt der Ferienkalender nicht — vermutlich schulintern
                        gelegt (Wandertag, Projektwoche, letzter Schultag). Sie bleiben im
                        Vorschlag erhalten und sollten <strong>nicht</strong> gelöscht werden.
                    </p>
                    <p class="text-sm text-light-tx dark:text-dark-tx">
                        {tage(vorschlag.nur_in_config)}
                    </p>
                </section>
            {/if}

            <section>
                <div class="flex flex-wrap items-end gap-3 mb-3">
                    <div>
                        <label
                            for="halbjahr"
                            class="block text-sm font-medium text-light-tx-2 dark:text-dark-tx-2 mb-2"
                        >
                            Halbjahreswechsel
                        </label>
                        <input
                            id="halbjahr"
                            type="date"
                            bind:value={halbjahr}
                            class="px-3 py-2 rounded-lg bg-light-ui dark:bg-dark-ui border border-light-ui-3 dark:border-dark-ui-3"
                        />
                    </div>
                    <button
                        onclick={uebernehmen}
                        disabled={uebernehme || !halbjahr}
                        class="inline-flex items-center gap-2 px-4 py-2 rounded-lg
                               bg-primary dark:bg-primary-dark text-on-fill
                               disabled:opacity-50"
                    >
                        <Save class="w-4 h-4" /> Kalender speichern
                    </button>
                </div>
                {#if ergebnis?.gespeichert}
                    <div class="mb-3">
                        <SuccessBanner message={`Gespeichert: Schuljahr ${ergebnis.schuljahr}.`} />
                    </div>
                {/if}

                <div class="flex items-center justify-between mb-2">
                    <h2 class="font-semibold text-light-tx dark:text-dark-tx">
                        Inhalt des Kalenders
                    </h2>
                    <button
                        onclick={kopieren}
                        class="knopf-zweit inline-flex items-center gap-2 px-3 py-1.5 text-sm rounded-lg"
                    >
                        <Copy class="w-4 h-4" /> Kopieren
                    </button>
                </div>
                {#if kopiert}
                    <div class="mb-2"><SuccessBanner message="In die Zwischenablage kopiert." /></div>
                {/if}
                <pre
                    class="p-4 rounded-lg overflow-x-auto text-xs
                           bg-light-bg-2 dark:bg-dark-bg-2 text-light-tx dark:text-dark-tx
                           border border-light-ui-3 dark:border-dark-ui-3">{vorschlag.yaml}</pre>
            </section>

            <section class="border-t border-light-ui-3 dark:border-dark-ui-3 pt-6">
                <h2 class="font-semibold text-light-tx dark:text-dark-tx mb-1">
                    Kommendes Schuljahr ({vorschlag.kommendes.schuljahr})
                </h2>
                {#if vorschlag.kommendes.angelegt}
                    <p class="text-sm text-light-tx-2 dark:text-dark-tx-2">
                        Angelegt. Es lässt sich oben auswählen und prüfen.
                    </p>
                {:else}
                    <p class="text-sm text-light-tx-2 dark:text-dark-tx-2 mb-3">
                        Grenzen und Ferien holt die Stundenplanquelle. Den Halbjahreswechsel
                        trägt die Schule ein; er muss zwischen Schulbeginn und -ende liegen.
                    </p>
                    <div class="flex flex-wrap items-end gap-3">
                        <div>
                            <label
                                for="neues-halbjahr"
                                class="block text-sm font-medium text-light-tx-2 dark:text-dark-tx-2 mb-2"
                            >
                                Halbjahreswechsel
                            </label>
                            <input
                                id="neues-halbjahr"
                                type="date"
                                bind:value={neuesHalbjahr}
                                class="px-3 py-2 rounded-lg bg-light-ui dark:bg-dark-ui border border-light-ui-3 dark:border-dark-ui-3"
                            />
                        </div>
                        <button
                            onclick={kommendesAnlegen}
                            disabled={legtAn || !neuesHalbjahr}
                            class="inline-flex items-center gap-2 px-4 py-2 rounded-lg
                                   bg-primary dark:bg-primary-dark text-on-fill disabled:opacity-50"
                        >
                            {vorschlag.kommendes.schuljahr} anlegen
                        </button>
                    </div>
                {/if}
            </section>

            <section class="border-t border-light-ui-3 dark:border-dark-ui-3 pt-6">
                <h2 class="font-semibold text-light-tx dark:text-dark-tx mb-1">Stichtag</h2>
                <p class="text-sm text-light-tx-2 dark:text-dark-tx-2 mb-3">
                    Ab diesem Tag gilt das nächste Schuljahr (Format MM-TT, Vorgabe 08-01).
                    Er darf für kein Schuljahr nach dessen Schulbeginn liegen.
                </p>
                <div class="flex flex-wrap items-end gap-3">
                    <div>
                        <label
                            for="stichtag"
                            class="block text-sm font-medium text-light-tx-2 dark:text-dark-tx-2 mb-2"
                        >
                            Stichtag
                        </label>
                        <input
                            id="stichtag"
                            type="text"
                            bind:value={stichtagEingabe}
                            placeholder="08-01"
                            class="w-28 px-3 py-2 rounded-lg bg-light-ui dark:bg-dark-ui border border-light-ui-3 dark:border-dark-ui-3"
                        />
                    </div>
                    <button
                        onclick={stichtagSpeichern}
                        class="knopf-zweit inline-flex items-center gap-2 px-4 py-2 rounded-lg"
                    >
                        Stichtag speichern
                    </button>
                </div>
                {#if stichtagMeldung}
                    <div class="mt-3"><SuccessBanner message={stichtagMeldung} /></div>
                {/if}
            </section>
        </div>
    {/if}
</PageBody>

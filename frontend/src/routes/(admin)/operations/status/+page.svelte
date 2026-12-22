<script>
    /**
     * System-Status (0.76, Bereich „Betrieb“): Speicherplatz, Jugendschutz-Filter und automatische
     * Läufe, nur lesend.
     *
     * Jeder Lauf hinterlässt eine Statusdatei (`scripts/cron_lauf.py`, die Datensicherung
     * `backup.sh`); die Bewertung macht das Backend (`app/betrieb/zustand.py`).
     */
    import PageBody from "$lib/components/PageBody.svelte";
    import ZurueckLink from "$lib/components/ZurueckLink.svelte";
    import ErrorBanner from "$lib/components/ErrorBanner.svelte";
    import LoadingBanner from "$lib/components/LoadingBanner.svelte";
    import SuccessBanner from "$lib/components/SuccessBanner.svelte";
    import WarningBanner from "$lib/components/WarningBanner.svelte";
    import { onMount } from "svelte";
    import { Activity, CalendarClock, HardDrive, PiggyBank, ReceiptText, Settings, ShieldCheck } from "@lucide/svelte";
    import GuardrailZustand from "$lib/components/GuardrailZustand.svelte";
    import { getBetrieb } from "$lib/api.js";
    import { buchungenText, dauer, gesamtstatus, groesse, TAKT, WECHSEL, ZUSTAND, zeitpunkt } from "$lib/betrieb.js";
    import { betriebProbleme } from "$lib/stores/betriebAlerts.js";
    import { POSTEN_NAME, waechterText } from "$lib/haushaltsansatz.js";
    import { betrag } from "$lib/kostendiagramm.js";

    let daten = $state(null);
    let laedt = $state(true);
    let fehler = $state(null);

    onMount(async () => {
        try {
            daten = await getBetrieb();
            betriebProbleme.set(daten.probleme ?? 0);
        } catch (e) {
            fehler = e?.message ?? "Der Zustand des Betriebs konnte nicht geladen werden.";
        } finally {
            laedt = false;
        }
    });

    const status = $derived(gesamtstatus(daten));
</script>

<PageBody breit>
<ZurueckLink href="/operations" label="Betrieb" />
<div class="flex items-center gap-2 mb-6 text-light-tx dark:text-dark-tx">
    <Activity class="w-6 h-6" />
    <h1 class="text-2xl font-semibold">System-Status</h1>
</div>

{#if laedt}
    <LoadingBanner />
{:else if fehler}
    <ErrorBanner message={fehler} />
{:else if daten}
    <!-- Ein Banner für die ganze Seite; die Abschnitte tragen nur Marken. -->
    {#if status.art === "warnung"}
        <WarningBanner message={status.text} />
    {:else}
        <SuccessBanner message={status.text} />
    {/if}

    <section class="mb-8">
        <h2 class="flex items-center gap-2 text-lg font-semibold mb-2 text-light-tx dark:text-dark-tx">
            <Settings class="w-5 h-5" /> Konfiguration
        </h2>
        {#if (daten.konfiguration ?? []).length === 0}
            <p class="text-sm text-light-tx dark:text-dark-tx">
                Keine Abweichungen von der Vorlage gefunden.
            </p>
        {:else}
            <ul class="text-sm text-light-tx dark:text-dark-tx space-y-2">
                {#each daten.konfiguration as b (b.datei + b.art + b.name)}
                    <li>
                        <code>{b.datei}</code>: {b.art}{b.name ? ` — ${b.name}` : ""}.
                        {b.folge}
                        {#if b.zaehlt}<strong class="text-light-re dark:text-dark-re"> Zählt als Problem.</strong>{/if}
                    </li>
                {/each}
            </ul>
        {/if}
        <p class="text-xs text-light-tx-2 dark:text-dark-tx-2 mt-2">
            Die Vorlage (<code>*.example.yaml</code>) wird bei jedem Update neu ausgeliefert; die eigene Datei
            nicht. Fehlt darin etwas, steht es hier. Nach jedem Update diese Seite ansehen.
        </p>
    </section>

    {#if (daten.schuljahr ?? []).length || daten.schuljahreswechsel}
        {@const w = daten.schuljahreswechsel}
        <section class="mb-8">
            <h2 class="flex items-center gap-2 text-lg font-semibold mb-2 text-light-tx dark:text-dark-tx">
                <CalendarClock class="w-5 h-5" /> Schuljahr{#if w}{` — Wechsel ${w.schuljahr}`}{/if}
            </h2>
            {#if (daten.schuljahr ?? []).length}
                <ul class="text-sm text-light-tx dark:text-dark-tx space-y-2 mb-3">
                    {#each daten.schuljahr as b (b.datei + b.art + b.name)}
                        <li>
                            <code>{b.datei}</code>: {b.art}{b.name ? ` — ${b.name}` : ""}.
                            {b.folge}
                            {#if b.zaehlt}<strong class="text-light-re dark:text-dark-re"> Zählt als Problem.</strong>{/if}
                        </li>
                    {/each}
                </ul>
            {/if}
            {#if w}
                <ul class="text-sm text-light-tx dark:text-dark-tx divide-y divide-light-ui-2 dark:divide-dark-ui-2">
                    {#each w.punkte as p (p.schluessel)}
                        <li class="py-2 flex items-start gap-3">
                            <span
                                class="inline-block shrink-0 w-20 text-center px-2 py-0.5 text-xs rounded border whitespace-nowrap {WECHSEL[p.zustand]?.klasse ?? ''}"
                            >
                                {WECHSEL[p.zustand]?.label ?? p.zustand}
                            </span>
                            <div>
                                <div class="font-medium">{p.titel}</div>
                                <div>{p.text}</div>
                                <div class="text-xs text-light-tx-2 dark:text-dark-tx-2">
                                    Runbook <code>{w.runbook}</code>, Abschnitt „{p.abschnitt}“
                                </div>
                            </div>
                        </li>
                    {/each}
                </ul>
                <p class="text-xs text-light-tx-2 dark:text-dark-tx-2 mt-2">
                    Die Liste steht von Juni bis Ende Oktober. Was davon als Problem zählt, steht zusätzlich
                    oben als Befund.
                </p>
            {/if}
        </section>
    {/if}

    {#if daten.speicher}
        {@const s = daten.speicher}
        <section class="mb-8">
            <h2 class="flex items-center gap-2 text-lg font-semibold mb-2 text-light-tx dark:text-dark-tx">
                <HardDrive class="w-5 h-5" /> Speicherplatz
            </h2>
            <p class="text-sm text-light-tx dark:text-dark-tx">
                {groesse(s.frei)} von {groesse(s.gesamt)} frei
                ({s.frei_prozent.toFixed(0)} %){#if s.knapp}<strong> — knapp</strong>{/if}.
            </p>
            <div
                class="mt-2 h-2 w-full max-w-md rounded bg-light-ui-2 dark:bg-dark-ui-2 overflow-hidden"
                role="img"
                aria-label="{s.frei_prozent.toFixed(0)} Prozent frei"
            >
                <div
                    class="h-full {s.knapp ? 'bg-light-re dark:bg-dark-re-fill' : 'bg-light-tx-3 dark:bg-dark-tx-3'}"
                    style="width: {Math.min(100, 100 - s.frei_prozent)}%"
                ></div>
            </div>
            <p class="text-xs text-light-tx-2 dark:text-dark-tx-2 mt-2">
                Gemessen unter <code>{s.pfad}</code>. Warnung unter {s.warn_prozent} % oder
                {s.warn_gb} GB frei (DISK_WARN_PERCENT, DISK_WARN_GB). Die Datenbank liegt in
                einem Docker-Volume, meist auf derselben Platte.
            </p>
        </section>
    {/if}

    {#if daten.guardrail}
        <section class="mb-8">
            <h2 class="flex items-center gap-2 text-lg font-semibold mb-1 text-light-tx dark:text-dark-tx">
                <ShieldCheck class="w-5 h-5" /> Jugendschutz-Filter
            </h2>
            <p class="text-sm text-light-tx-2 dark:text-dark-tx-2 mb-3">
                Prüft jede Antwort auf sexuelle Inhalte, Gewaltdarstellung, Anleitungen zu
                Selbstverletzung und zur Drogenherstellung. Fällt er aus, arbeiten Lehrkräfte
                weiter — für Schüler:innen wird die Antwort zurückgehalten.
            </p>
            <GuardrailZustand g={daten.guardrail} />
        </section>
    {/if}

    {#if daten.budget?.eingetragen}
        <section class="mb-8">
            <h2 class="flex items-center gap-2 text-lg font-semibold mb-1 text-light-tx dark:text-dark-tx">
                <PiggyBank class="w-5 h-5" /> Budget
            </h2>
            <p class="text-sm {daten.budget.verletzt ? 'text-light-re dark:text-dark-re' : 'text-light-tx dark:text-dark-tx'}">
                {waechterText(daten.budget)}
            </p>
            {#if daten.budget.verletzt}
                <ul class="text-sm text-light-tx-2 dark:text-dark-tx-2 mt-1">
                    {#each daten.budget.toepfe.filter((t) => t.verletzt) as t (t.topf)}
                        <li>{POSTEN_NAME[t.topf]}: {betrag(t.ueberschuss_eur)} über dem Posten</li>
                    {/each}
                </ul>
            {/if}
            <p class="text-xs text-light-tx-2 dark:text-dark-tx-2 mt-2">
                Der Montagslauf prüft, ob Verbrauch, offene Guthaben, künftige Wochenbeträge und
                Schultopf in den Haushaltsansatz passen. Einzelheiten unter
                <a href="/budget" class="text-light-bl dark:text-dark-bl hover:underline">Budget</a>.
            </p>
        </section>
    {/if}

    {#if daten.buchungen}
        <section class="mb-8">
            <h2 class="flex items-center gap-2 text-lg font-semibold mb-1 text-light-tx dark:text-dark-tx">
                <ReceiptText class="w-5 h-5" /> Systemkosten
            </h2>
            <p class="text-sm text-light-re dark:text-dark-re">
                {buchungenText(daten.buchungen).replace(/^./, (c) => c.toUpperCase())}, zusammen
                {daten.buchungen.betrag_usd.toLocaleString("de-DE", { maximumFractionDigits: 4 })} USD
                ({zeitpunkt(daten.buchungen.erster)} bis {zeitpunkt(daten.buchungen.letzter)}).
            </p>
            <p class="text-xs text-light-tx-2 dark:text-dark-tx-2 mt-2">
                Die Kosten von Einbettungen und Klassifikatoren werden je Tag gebucht. Scheitert eine
                Buchung — meist, weil die Datenbank überlastet war —, fehlt der Betrag in Statistik
                und Budget. Im Log des Backends steht dazu „Systemkosten nicht verbucht“. Der Hinweis
                verschwindet sieben Tage nach dem letzten Verlust.
            </p>
        </section>
    {/if}

    <section>
        <h2 class="flex items-center gap-2 text-lg font-semibold mb-2 text-light-tx dark:text-dark-tx">
            <Activity class="w-5 h-5" /> Automatische Läufe
        </h2>
        {#if daten.verzeichnis_fehlt}
            <p class="text-sm text-light-tx-2 dark:text-dark-tx-2 mb-2">
                Noch keine Statusdateien — entweder war noch kein Lauf dran, oder das Verzeichnis ist
                nicht eingehängt (<code>CRON_STATUS_DIR</code>).
            </p>
        {/if}
        <div class="overflow-x-auto">
            <table class="w-full text-sm text-light-tx dark:text-dark-tx">
                <thead>
                    <tr class="text-left border-b border-light-ui-3 dark:border-dark-ui-3">
                        <th class="py-2 pr-4 font-medium">Lauf</th>
                        <th class="py-2 pr-4 font-medium">Takt</th>
                        <th class="py-2 pr-4 font-medium">Letzter Lauf</th>
                        <th class="py-2 pr-4 font-medium">Dauer</th>
                        <th class="py-2 font-medium">Zustand</th>
                    </tr>
                </thead>
                <tbody>
                    {#each daten.laeufe as lauf (lauf.name)}
                        <tr class="border-b border-light-ui-2 dark:border-dark-ui-2 align-top">
                            <td class="py-2 pr-4">
                                <div><code>{lauf.name}</code></div>
                                <div class="text-xs text-light-tx-2 dark:text-dark-tx-2">{lauf.was}</div>
                                {#if lauf.ausgabe.length && lauf.zustand !== "ok"}
                                    <details class="mt-1">
                                        <summary class="text-xs cursor-pointer text-light-bl dark:text-dark-bl">
                                            Letzte Zeilen der Ausgabe{#if lauf.exit_code != null}{" (Exit-Code "}{lauf.exit_code}){/if}
                                        </summary>
                                        <pre
                                            class="mt-1 p-2 text-xs whitespace-pre-wrap rounded bg-light-bg-2 dark:bg-dark-bg-2 border border-light-ui-3 dark:border-dark-ui-3">{lauf.ausgabe.join("\n")}</pre>
                                    </details>
                                {/if}
                            </td>
                            <td class="py-2 pr-4 whitespace-nowrap">{TAKT[lauf.takt] ?? lauf.takt}</td>
                            <td class="py-2 pr-4 whitespace-nowrap">{zeitpunkt(lauf.beginn)}</td>
                            <td class="py-2 pr-4 whitespace-nowrap">{dauer(lauf.beginn, lauf.ende)}</td>
                            <td class="py-2">
                                <span
                                    class="inline-block px-2 py-0.5 text-xs rounded border whitespace-nowrap {ZUSTAND[lauf.zustand]?.klasse ?? ''}"
                                >
                                    {ZUSTAND[lauf.zustand]?.label ?? lauf.zustand}
                                </span>
                            </td>
                        </tr>
                    {/each}
                </tbody>
            </table>
        </div>
        <p class="text-xs text-light-tx-2 dark:text-dark-tx-2 mt-3">
            Überfällig heißt: Der letzte Lauf ist älter als das Doppelte seines Takts (werktags:
            vier Tage). Ein Lauf ohne Statusdatei wird überfällig, sobald andere Läufe schon so
            lange Statusdateien schreiben.
        </p>
    </section>
{/if}
</PageBody>

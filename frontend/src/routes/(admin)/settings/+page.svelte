<script>
    import PageBody from "$lib/components/PageBody.svelte";
    import {
        Settings,
        CloudCog,
        ShieldCheck,
        Bot,
        Users,
        FileText,
        CalendarDays,
        BookOpen,
        ScrollText,
        Activity,
    } from "@lucide/svelte";
    import { onMount } from "svelte";
    import WarningBanner from "$lib/components/WarningBanner.svelte";
    import { getBetrieb } from "$lib/api.js";
    import { hinweis } from "$lib/betrieb.js";
    import {
        calendarConfigured,
        refreshCalendarStatus,
    } from "$lib/stores/calendarStatus.js";

    // Ohne eingerichtete Stundenplanquelle gibt es nichts zu tun — dann bleibt die Kachel
    // weg statt eine Seite anzubieten, die nur mitteilen kann, dass sie nichts kann.
    onMount(refreshCalendarStatus);

    // Betrieb (0.76): Ist ein Lauf gescheitert oder überfällig oder der Speicher knapp, steht
    // das hier oben. Lädt die Abfrage nicht, bleibt der Hinweis weg — die Kachel führt hin.
    let betrieb = $state(null);
    onMount(async () => {
        try {
            betrieb = await getBetrieb();
        } catch {
            betrieb = null;
        }
    });
    const betriebHinweis = $derived(hinweis(betrieb));
</script>
<PageBody>
    <div class="flex items-center gap-2 mb-6 text-light-tx dark:text-dark-tx">
        <Settings class="w-6 h-6" />
        <h1 class="text-2xl font-semibold">Einstellungen</h1>
    </div>
    {#if betriebHinweis}
        <WarningBanner message={betriebHinweis} />
        <p class="-mt-2 mb-6 text-sm">
            <a href="/settings/operations" class="text-light-bl dark:text-dark-bl underline">Zur Übersicht „Betrieb“</a>
        </p>
    {/if}
    <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <!-- Modell-Freischaltung -->
        <a
            href="/settings/models"
            class="bg-light-ui dark:bg-dark-ui border border-light-ui-3 dark:border-dark-ui-3
                    rounded-lg p-5 hover:bg-light-ui-2 dark:hover:bg-dark-ui-2 transition-colors
                    block no-underline"
        >
            <CloudCog
                class="w-6 h-6 mb-2 text-light-tx-2 dark:text-dark-tx-2"
            />
            <div class="font-medium text-light-tx dark:text-dark-tx">
                Modell-Freischaltung
            </div>
            <div class="text-sm text-light-tx-2 dark:text-dark-tx-2 mt-1">
                Welche Modelle (Chat &amp; Bild) für welche Gruppen verfügbar sind
            </div>
        </a>
        <!-- Site-Texte (7f) -->
        <a
            href="/settings/texts?tab=impressum"
            class="bg-light-ui dark:bg-dark-ui border border-light-ui-3 dark:border-dark-ui-3
                    rounded-lg p-5 hover:bg-light-ui-2 dark:hover:bg-dark-ui-2 transition-colors
                    block no-underline"
        >
            <Settings
                class="w-6 h-6 mb-2 text-light-tx-2 dark:text-dark-tx-2"
            />
            <div class="font-medium text-light-tx dark:text-dark-tx">
                Site-Texte
            </div>
            <div class="text-sm text-light-tx-2 dark:text-dark-tx-2 mt-1">
                Impressum, Datenschutz, Hilfe, Regeln
            </div>
        </a>
        <!-- Assistenten-Freigabe -->
        <a
            href="/settings/assistants"
            class="bg-light-ui dark:bg-dark-ui border border-light-ui-3 dark:border-dark-ui-3
                    rounded-lg p-5 hover:bg-light-ui-2 dark:hover:bg-dark-ui-2 transition-colors
                    block no-underline"
        >
            <Bot class="w-6 h-6 mb-2 text-light-tx-2 dark:text-dark-tx-2" />
            <div class="font-medium text-light-tx dark:text-dark-tx">Assistenten-Freigabe</div>
            <div class="text-sm text-light-tx-2 dark:text-dark-tx-2 mt-1">
                Wer welche Assistenten sehen und nutzen kann
            </div>
        </a>
        <!-- Guardrails -->
        <a
            href="/settings/guardrail"
            class="bg-light-ui dark:bg-dark-ui border border-light-ui-3 dark:border-dark-ui-3
                    rounded-lg p-5 hover:bg-light-ui-2 dark:hover:bg-dark-ui-2 transition-colors
                    block no-underline"
        >
            <ShieldCheck class="w-6 h-6 mb-2 text-light-tx-2 dark:text-dark-tx-2" />
            <div class="font-medium text-light-tx dark:text-dark-tx">Guardrails</div>
            <div class="text-sm text-light-tx-2 dark:text-dark-tx-2 mt-1">
                Schulweiter Prompt-Rahmen und LiteLLM-Schutzfilter
            </div>
        </a>
        <!-- Nutzer & Sitzungen -->
        <a
            href="/settings/users"
            class="bg-light-ui dark:bg-dark-ui border border-light-ui-3 dark:border-dark-ui-3
                    rounded-lg p-5 hover:bg-light-ui-2 dark:hover:bg-dark-ui-2 transition-colors
                    block no-underline"
        >
            <Users class="w-6 h-6 mb-2 text-light-tx-2 dark:text-dark-tx-2" />
            <div class="font-medium text-light-tx dark:text-dark-tx">Nutzer & Sitzungen</div>
            <div class="text-sm text-light-tx-2 dark:text-dark-tx-2 mt-1">
                Rollen einsehen, Sitzungen nach Rollenentzug beenden
            </div>
        </a>
        <!-- Audit-Log (0.28) -->
        <a
            href="/settings/audit"
            class="bg-light-ui dark:bg-dark-ui border border-light-ui-3 dark:border-dark-ui-3
                    rounded-lg p-5 hover:bg-light-ui-2 dark:hover:bg-dark-ui-2 transition-colors
                    block no-underline"
        >
            <ScrollText class="w-6 h-6 mb-2 text-light-tx-2 dark:text-dark-tx-2" />
            <div class="font-medium text-light-tx dark:text-dark-tx">Audit-Log</div>
            <div class="text-sm text-light-tx-2 dark:text-dark-tx-2 mt-1">
                Wer wann was geändert hat — Anmeldung, Verwaltung, Moderation, Löschläufe
            </div>
        </a>
        <!-- Betrieb (0.76) -->
        <a
            href="/settings/operations"
            class="bg-light-ui dark:bg-dark-ui border border-light-ui-3 dark:border-dark-ui-3
                    rounded-lg p-5 hover:bg-light-ui-2 dark:hover:bg-dark-ui-2 transition-colors
                    block no-underline"
        >
            <Activity class="w-6 h-6 mb-2 text-light-tx-2 dark:text-dark-tx-2" />
            <div class="font-medium text-light-tx dark:text-dark-tx">Betrieb</div>
            <div class="text-sm text-light-tx-2 dark:text-dark-tx-2 mt-1">
                Automatische Läufe, Datensicherung und Speicherplatz
            </div>
        </a>
        <!-- Export-Vorlagen (Phase 19) -->
        <a
            href="/settings/export"
            class="bg-light-ui dark:bg-dark-ui border border-light-ui-3 dark:border-dark-ui-3
                    rounded-lg p-5 hover:bg-light-ui-2 dark:hover:bg-dark-ui-2 transition-colors
                    block no-underline"
        >
            <FileText class="w-6 h-6 mb-2 text-light-tx-2 dark:text-dark-tx-2" />
            <div class="font-medium text-light-tx dark:text-dark-tx">Export-Vorlagen</div>
            <div class="text-sm text-light-tx-2 dark:text-dark-tx-2 mt-1">
                Schulweites Layout für PDF/Word/ODT der Werkstatt
            </div>
        </a>
        <!-- Fachbegriffe in jedes Fach (0.15.2) -->
        <a
            href="/settings/fachbegriffe"
            class="bg-light-ui dark:bg-dark-ui border border-light-ui-3 dark:border-dark-ui-3
                    rounded-lg p-5 hover:bg-light-ui-2 dark:hover:bg-dark-ui-2 transition-colors
                    block no-underline"
        >
            <BookOpen class="w-6 h-6 mb-2 text-light-tx-2 dark:text-dark-tx-2" />
            <div class="font-medium text-light-tx dark:text-dark-tx">Fachbegriffe</div>
            <div class="text-sm text-light-tx-2 dark:text-dark-tx-2 mt-1">
                In jedes Fach einspielen — auch ohne Fachschaft
            </div>
        </a>
        <!-- Ferienkalender (UP-8 Schritt 4) -->
        {#if $calendarConfigured}
        <a
            href="/settings/holidays"
            class="bg-light-ui dark:bg-dark-ui border border-light-ui-3 dark:border-dark-ui-3
                    rounded-lg p-5 hover:bg-light-ui-2 dark:hover:bg-dark-ui-2 transition-colors
                    block no-underline"
        >
            <CalendarDays class="w-6 h-6 mb-2 text-light-tx-2 dark:text-dark-tx-2" />
            <div class="font-medium text-light-tx dark:text-dark-tx">Ferienkalender</div>
            <div class="text-sm text-light-tx-2 dark:text-dark-tx-2 mt-1">
                Ferien und unterrichtsfreie Tage aus dem Stundenplan übernehmen
            </div>
        </a>
        {/if}
    </div>
</PageBody>

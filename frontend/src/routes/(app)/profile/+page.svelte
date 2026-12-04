<script>
    import ZurueckLink from "$lib/components/ZurueckLink.svelte";
    import HilfeLink from "$lib/components/HilfeLink.svelte";
    import PageBody from '$lib/components/PageBody.svelte'
    import {
        User, Sun, Moon, Monitor, Check, ChevronRight, Eye, Database, Info,
        Wallet, Layers, SunMoon, Coins, BookOpenText, CornerDownLeft, Paperclip, PanelLeft,
        AtSign, LayoutGrid, Cpu, KeyRound, Palette, MessageSquare, Plug, Shield,
    } from "@lucide/svelte";
    import ProfilAbschnitt from "$lib/components/ProfilAbschnitt.svelte";
    import ProfilGruppe from "$lib/components/ProfilGruppe.svelte";
    import { branding } from "$lib/branding.js";
    import ProfilNavigation from "$lib/components/ProfilNavigation.svelte";
    import { sichtbareGruppen } from "$lib/profil_gruppen.js";
    import { themePref } from "$lib/stores/theme.js";
    import { user } from "$lib/stores/user.js";
    import { budget } from "$lib/stores/budget.js";
    import {
        ausUsd,
        text as einheitenText,
        kurshinweis,
    } from "$lib/einheiten.js";
    import { naechsteAufbuchung, zuwachsRegel, uebertragText, zuschlagText, nachschlagAngaben } from "$lib/budget_text.js";
    import BudgetSegmente from "$lib/components/BudgetSegmente.svelte";
    import NachschlagKnopf from "$lib/components/NachschlagKnopf.svelte";
    import BudgetStatistik from "$lib/components/BudgetStatistik.svelte";
    import { eigeneKennung } from "$lib/zuschlag.js";
    import { myGroups, refreshMyGroups } from "$lib/stores/myGroups.js";
    import { subjectMap } from "$lib/stores/subjects.js";
    import {
        setzeStufe,
        stufenRegistry,
        uiStufe,
    } from "$lib/stores/uiLevel.js";
    import { patchPreferences, getPreferences } from "$lib/api.js";
    import { kontextStufe, kontextStufenOptionen } from "$lib/kontext_anzeige.js";
    import { ENTER_OPTIONEN, ENTER_SCHLUESSEL, enterModus } from "$lib/chat_eingabe.js";
    import { ANHANG_HINWEIS_SCHLUESSEL, anhangHinweisAn } from "$lib/anhang_hinweis.js";
    import { onMount } from "svelte";
    import Zugangstoken from "$lib/components/Zugangstoken.svelte";
    import { KACHELN, schalteKachel, zeigtKachel } from "$lib/stores/startkacheln.js";

    // Aufgelöste Plattform-Mitgliedschaften für die SSO-Diagnose, nach Typ gruppiert.
    const membershipGroups = $derived([
        { type: "subject_department", label: "Fachschaften" },
        { type: "teaching_group", label: "Unterrichtsgruppen" },
        { type: "school_class", label: "Klassen" },
    ].map((g) => ({
        ...g,
        items: ($myGroups ?? []).filter((m) => m.type === g.type),
    })));


    const themeOptions = [
        { value: "light", label: "Hell", Icon: Sun },
        { value: "dark", label: "Dunkel", Icon: Moon },
        { value: "system", label: "System", Icon: Monitor },
    ];

    const sidebarLimitOptions = [5, 10, 15, 20, 25];
    const contextSearchLimitOptions = [5, 8, 10, 15, 20, 30];
    const costGranularityOptions = [
        { value: "none", label: "Gar nicht" },
        { value: "conversation", label: "Pro Konversation" },
        { value: "message", label: "Pro Nachricht" },
        { value: "both", label: "Beides" },
    ];

    // User-Präferenzen laden
    let preferences = $state({});
    let loading = $state(true);

    // Formatierung: 2 Dezimalstellen, Komma als Trennzeichen


    onMount(async () => {
        try {
            preferences = await getPreferences();
        } catch (err) {
            console.error("Fehler beim Laden der Präferenzen:", err);
        } finally {
            loading = false;
        }
        // Aufgelöste Mitgliedschaften für die Diagnose frisch laden
        refreshMyGroups();
    });

    // ── Eine Quittung je Feld ────────────────────────────────────────────────
    //
    // ⚠️ **Die Seite meldete nicht mehr, dass gespeichert wurde.** Mit dem
    // „Speichern"-Knopf verschwand am 21.09.2026 die letzte Rückmeldung — er war zwar
    // eine falsche (er navigierte nur), aber danach quittierte nur noch das
    // WebUntis-Kürzel. Alle Felder hier schreiben bei Änderung; wer nichts sieht, drückt
    // ein zweites Mal oder traut der Seite nicht.
    //
    // Ein **Seiten**banner wäre falsch: Bei sechs Einstellungen untereinander sagt es
    // nicht, welche gemeint ist. Die Quittung steht deshalb am Feld und verschwindet
    // wieder.
    // `quittung` trägt den Schlüssel des zuletzt geschriebenen Feldes, `quittungFehler`
    // den eines gescheiterten Schreibversuchs.
    let quittung = $state(null);
    let quittungFehler = $state(null);
    let quittungTimer = null;

    function quittiere(key, { fehler = false } = {}) {
        quittung = fehler ? null : key;
        quittungFehler = fehler ? key : null;
        clearTimeout(quittungTimer);
        // ⚠️ **Vier Sekunden, nicht zwei.** Wer eine Auswahlliste bedient, schaut beim
        // Loslassen noch auf das Feld und erst danach auf die Überschrift daneben. Bei
        // 2,5 Sekunden war die Meldung oft schon weg, bevor der Blick ankam
        // (Rückmeldung Jan, 26.09.2026). Ein Fehler bleibt stehen, bis das nächste Feld
        // geschrieben wird — er ist keine Beiläufigkeit.
        if (!fehler) quittungTimer = setTimeout(() => (quittung = null), 4000);
    }

    async function updatePreference(key, value) {
        // ⚠️ **Der Fehlerfall gehört dazu.** Vorher lief eine gescheiterte Anfrage als
        // unbehandelte Ablehnung ins Leere: keine Quittung, keine Meldung — die Seite
        // sah genauso aus wie vor dem Klick, und der Wert war nicht gespeichert.
        try {
            await patchPreferences({ [key]: value });
        } catch (err) {
            console.error("Einstellung nicht gespeichert:", key, err);
            quittiere(key, { fehler: true });
            return;
        }
        // User-Store aktualisieren
        user.update((u) => ({
            ...u,
            preferences: {
                ...u?.preferences,
                [key]: value,
            },
        }));
        // Lokale Präferenzen aktualisieren
        preferences = { ...preferences, [key]: value };
        quittiere(key);
    }

    async function updateSidebarLimit(event) {
        const value = parseInt(event.target.value);
        await updatePreference("sidebar_recent_chats_limit", value);
    }

    async function updateContextSearchLimit(event) {
        const value = parseInt(event.target.value);
        await updatePreference("context_search_limit", value);
    }

    // Aus **USD** gerechnet, nicht aus `*_eur`: Die sind auf Cent gerundet, und ein
    // Cent sind 100 Einheiten — die Auflösung, derentwegen es die Einheit gibt, wäre
    // damit weg.
    let restEinheiten = $derived(
        ausUsd($budget?.remaining_usd, $budget?.eur_usd_rate, $budget?.einheiten_je_euro),
    );
    // Nachschlag aus dem Schultopf (Päckchen AI): Kontingent, Topf, Grund.
    let nachschlag = $derived(nachschlagAngaben($budget));

    // „Wann kommt wieder etwas dazu?" — ohne die Antwort wirkt ein leeres Budget
    // endgültig, obwohl am Montag wieder Guthaben da ist.
    let zuwachs = $derived(naechsteAufbuchung($budget));
    let regel = $derived(zuwachsRegel($budget));
    // Wie viel sich höchstens ansammelt — aus `vorsprung_wochen`, nicht geschätzt.
    let uebertrag = $derived(uebertragText($budget));
    let zuschlag = $derived(zuschlagText($budget));
    let kennungAnzeige = $derived(eigeneKennung($user));
    import EinrichtungEintrag from "$lib/components/EinrichtungEintrag.svelte";
    import BevorzugteModelle from "$lib/components/BevorzugteModelle.svelte";
</script>

<PageBody>
        <ZurueckLink href="/welcome" schliessen />
        <div
            class="flex items-center gap-2 mb-6 text-light-tx dark:text-dark-tx"
        >
            <User class="w-6 h-6 " />
            <h1 class="text-2xl font-semibold">Profil</h1>
        </div>

        <ProfilNavigation gruppen={sichtbareGruppen($user?.roles)} />

        <EinrichtungEintrag />

        <!-- Fünf Gruppen (Profilseite aufräumen, Schritt 2, 04.12.2026). Vorher standen zehn
             gleichrangige Blöcke untereinander, Kosten vier Blöcke unter dem Budget. Anker der
             Gruppen: Ziele der Sprunglinks oben (Schritt 4) und von `profil#budget` der Hilfe. -->
        <ProfilGruppe icon={Wallet} titel="Budget und Kosten" id="budget">
            {#snippet zusatz()}<HilfeLink ziel="profil#budget" titel="Hilfe zum Budget" />{/snippet}
            <div class="mb-8">
                {#if $budget && $budget.max_budget_eur != null}
                    <!-- Oben im grauen Kasten, was für alle gilt (Regeln, Schultopf, Kurs);
                         unter dem Balken nur das eigene Budget. -->
                    <div
                        class="mb-4 flex gap-3 rounded-lg border border-light-ui-3 dark:border-dark-ui-3 bg-light-bg-2 dark:bg-dark-bg-2
                            px-4 py-3 text-sm text-light-tx-2 dark:text-dark-tx-2"
                    >
                        <Info class="w-4 h-4 mt-0.5 shrink-0" aria-hidden="true" />
                        <div class="space-y-1">
                        <p>
                            {#if regel}{regel} {/if}In den Ferien kommt nichts dazu.
                        </p>
                        {#if uebertrag}
                            <p>{uebertrag}</p>
                        {/if}
                        {#if nachschlag}
                            <p>
                                {nachschlag.regel}{#if nachschlag.topf} {nachschlag.topf}{/if}
                            </p>
                        {/if}
                        <!-- Der Kurs gehört sichtbar in die Oberfläche: Die Einheit ist
                             keine erfundene Währung, sondern eine Unterteilung des Euro —
                             wer nachrechnen will, soll es können. -->
                        <p class="text-xs">{kurshinweis($budget?.einheiten_je_euro)}</p>
                        </div>
                    </div>

                    <div class="mb-3">
                        <BudgetSegmente b={$budget} hoch />
                    </div>

                    <div class="text-sm mb-4 text-light-tx-2 dark:text-dark-tx-2 space-y-1">
                        <p class="text-light-tx dark:text-dark-tx">
                            Noch {einheitenText(restEinheiten)} verfügbar.
                        </p>
                        {#if zuwachs}
                            <p>{zuwachs}</p>
                        {/if}
                        {#if zuschlag}
                            <p>{zuschlag}</p>
                        {/if}
                    </div>

                    {#if nachschlag}
                        <div class="text-sm mb-4 text-light-tx-2 dark:text-dark-tx-2 space-y-1">
                            <h3 class="font-medium text-light-tx dark:text-dark-tx mb-1">Nachschlag</h3>
                            <p>{nachschlag.genutzt}</p>
                            {#if nachschlag.hinweis}
                                <p>{nachschlag.hinweis}</p>
                            {/if}
                            <div class="pt-1 empty:hidden">
                                <NachschlagKnopf />
                            </div>
                        </div>
                    {/if}

                    {#if kennungAnzeige}
                        <!-- Die Brücke über das Pseudonymisierungsprinzip: Der Server
                             kennt keine Namen. Wer dir etwas aufbuchen soll, braucht
                             diese Kennung von dir — den Namen erfährt nur der Mensch. -->
                        <div class="text-sm text-light-tx-2 dark:text-dark-tx-2">
                            <h3 class="font-medium text-light-tx dark:text-dark-tx mb-1">
                                Budget aufbuchen lassen
                            </h3>
                            <p>
                                Deine Kennung: <span class="font-mono">{kennungAnzeige}</span>
                                — nenne sie, wenn dir jemand Budget aufbuchen soll.
                            </p>
                        </div>
                    {/if}

                    <div class="mt-4">
                        <BudgetStatistik />
                    </div>
                {:else}
                    <div class="text-sm mb-2 text-light-tx-2 dark:text-dark-tx-2">
                        Budgetdaten können derzeit nicht angezeigt werden.
                    </div>
                {/if}
            </div>
            <ProfilAbschnitt icon={Coins} titel="Kostenanzeige" schluessel="cost_granularity" {quittung} {quittungFehler}>
                <div>
                    <label for="profil-kosten-im-chat-anzeigen"
                        class="block text-sm font-medium text-light-tx-2 dark:text-dark-tx-2 mb-2"
                    >
                        Kosten im Chat anzeigen
                    </label>
                    <select id="profil-kosten-im-chat-anzeigen"
                        onchange={(e) =>
                            updatePreference("cost_granularity", e.target.value)}
                        value={preferences?.cost_granularity ?? "none"}
                        class="w-full max-w-56 px-3 py-2 rounded-lg border border-light-ui-3 dark:border-dark-ui-3
                           bg-light-ui dark:bg-dark-ui text-light-tx dark:text-dark-tx
                           focus:outline-none focus:ring-2 focus:ring-primary"
                        disabled={loading}
                    >
                        {#each costGranularityOptions as { value, label }}
                            <option {value}>{label}</option>
                        {/each}
                    </select>
                </div>
            </ProfilAbschnitt>
        </ProfilGruppe>

        <ProfilGruppe icon={Palette} titel="Darstellung" id="darstellung">
            <ProfilAbschnitt icon={SunMoon} titel="Erscheinungsbild" schluessel="theme" {quittung} {quittungFehler}>
                <div class="flex gap-2">
                    {#each themeOptions as { value, label, Icon }}
                        <button
                            class="flex items-center gap-2 px-4 py-2 rounded-md text-sm font-medium transition-colors
                            {$themePref === value
                                ? 'bg-primary dark:bg-primary-dark text-on-fill'
                                : 'bg-light-ui dark:bg-dark-ui text-light-tx dark:text-dark-tx hover:bg-light-ui-2 dark:hover:bg-dark-ui-2'}"
                            onclick={() => { themePref.set(value); quittiere('theme'); }}
                        >
                            <Icon class="w-4 h-4" />
                            {label}
                        </button>
                    {/each}
                </div>
            </ProfilAbschnitt>

            <!-- Umfang der Oberfläche (Darstellungsstufen).
                 Bewusst NICHT „Darstellungsstufen" überschrieben: Direkt darunter steht
                 „Erscheinungsbild" für hell/dunkel (bis 04.12.2026 „Darstellungsmodus") — zwei fast gleiche Wörter für zwei ganz
                 verschiedene Dinge. Die Überschrift sagt hier, was die Einstellung bewirkt.

                 ⚠️ Anzeige-Filter, keine Berechtigung: Zurückschalten nimmt nichts weg, es
                 blendet nur aus. Der Satz darunter sagt das, weil sonst niemand es wagt. -->
            {#if $stufenRegistry?.stufen?.length}
                <ProfilAbschnitt icon={Layers} titel="Umfang der Oberfläche" schluessel="ui_stufe" {quittung} {quittungFehler}>
                    <p class="text-sm text-light-tx-2 dark:text-dark-tx-2 mb-3">
                        Wähle, wie viel du sehen möchtest. Jede Stufe enthält die vorherigen.
                        Zurückschalten blendet nur aus — deine Chats, Bausteine und Planungen
                        bleiben erhalten und sind wieder da, sobald du erhöhst.
                    </p>
                    <div class="space-y-2">
                        {#each $stufenRegistry.stufen as s (s.stufe)}
                            {@const aktiv = $uiStufe === s.stufe}
                            <button
                                onclick={() => { setzeStufe(s.stufe); quittiere('ui_stufe'); }}
                                aria-pressed={aktiv}
                                class="w-full text-left p-3 rounded-lg border transition-colors
                                       {aktiv
                                    ? 'border-primary dark:border-primary-dark bg-light-bl-bg dark:bg-dark-bl-bg'
                                    : 'border-light-ui-3 dark:border-dark-ui-3 hover:bg-light-ui-2 dark:hover:bg-dark-ui-2'}"
                            >
                                <span
                                    class="flex items-center gap-2 text-sm font-medium text-light-tx dark:text-dark-tx"
                                >
                                    {#if aktiv}
                                        <Check
                                            size={15}
                                            class="shrink-0 text-light-bl dark:text-dark-bl"
                                        />
                                    {/if}
                                    Stufe {s.stufe}: {s.name}
                                </span>
                                <span
                                    class="block mt-1 text-xs text-light-tx-2 dark:text-dark-tx-2"
                                >
                                    {s.beschreibung}
                                </span>
                                {#if s.aufwand}
                                    <span
                                        class="block mt-1 text-xs italic text-light-tx-2 dark:text-dark-tx-2"
                                    >
                                        {s.aufwand}
                                    </span>
                                {/if}
                            </button>
                        {/each}
                    </div>
                </ProfilAbschnitt>
            {/if}

            <!-- Startseiten-Kacheln.
                 ⚠️ **Umgezogen am 25.09.2026** (Jan, Paket 7 AP6). Die Wahl stand auf der
                 Startseite selbst, mit der Begründung: „Wer eine Kachel weghaben will, denkt
                 das beim Ansehen — nicht zwei Seiten später." Dagegen stand, dass die
                 Startseite dadurch ihre eigene Einstellungsseite wurde. Jetzt steht sie bei
                 den übrigen Anzeige-Einstellungen; die Startseite verweist darauf. -->
            {#if $user?.roles?.includes('teacher')}
            <ProfilAbschnitt icon={LayoutGrid} titel="Kacheln der Startseite" schluessel="startkacheln" {quittung} {quittungFehler}>
                <p class="text-sm text-light-tx-2 dark:text-dark-tx-2 mb-3 max-w-prose">
                    Was auf der Startseite steht. Eine abgewählte Kachel verschwindet nur aus
                    der Ansicht — die Daten dahinter bleiben, und neue Kacheln erscheinen von
                    selbst.
                </p>
                <div class="flex flex-col gap-2">
                    {#each KACHELN as k (k.id)}
                        <label class="flex items-center gap-2 text-sm text-light-tx dark:text-dark-tx">
                            <input
                                type="checkbox"
                                checked={$zeigtKachel(k.id)}
                                onchange={(e) => { schalteKachel(k.id, e.currentTarget.checked); quittiere('startkacheln'); }}
                                class="accent-primary"
                            />
                            {k.name}
                        </label>
                    {/each}
                </div>
            </ProfilAbschnitt>
            {/if}

            <!-- ⚠️ **Ein Verweis, kein Ausklappbereich** (Jan, 25.09.2026). Hier standen zwei
                 Zeilen mit Chevron über der ganzen Seite — sie sahen nach aufklappbaren
                 Abschnitten aus und waren doch nur Links. „Unterricht" ist jetzt im
                 Nutzermenü; die Fächerauswahl gehört hierher, weil sie eine
                 Anzeige-Einstellung ist. -->
            {#if $user?.roles?.includes('teacher')}
                <ProfilAbschnitt icon={Eye} titel="Fächer in der Seitenleiste">
                    <p class="text-sm text-light-tx-2 dark:text-dark-tx-2 mb-3 max-w-prose">
                        Welche deiner Fächer unter „Meine Fächer“ erscheinen. Ausgeblendete Fächer
                        kannst du jederzeit wieder einblenden.
                    </p>
                    <a
                        href="/profile/subjects"
                        class="inline-flex items-center gap-1 px-3 py-2 rounded-lg text-sm border border-light-ui-3 dark:border-dark-ui-3
                           text-light-tx dark:text-dark-tx hover:bg-light-ui-2 dark:hover:bg-dark-ui-2 transition-colors"
                    >
                        Fächer auswählen
                        <ChevronRight class="w-4 h-4" aria-hidden="true" />
                    </a>
                </ProfilAbschnitt>
            {/if}

            <ProfilAbschnitt icon={PanelLeft} titel="Chats in der Seitenleiste" schluessel="sidebar_recent_chats_limit" {quittung} {quittungFehler}>
                <div class="space-y-4">
                    <div>
                        <label for="profil-anzahl-zuletzt-angezeigter-cha"
                            class="block text-sm font-medium text-light-tx-2 dark:text-dark-tx-2 mb-2"
                        >
                            Anzahl zuletzt angezeigter Chats
                        </label>
                        <select id="profil-anzahl-zuletzt-angezeigter-cha"
                            value={preferences?.sidebar_recent_chats_limit ?? 10}
                            onchange={updateSidebarLimit}
                            class="w-full max-w-40 px-3 py-2 rounded-lg border border-light-ui-3 dark:border-dark-ui-3
                               bg-light-ui dark:bg-dark-ui text-light-tx dark:text-dark-tx
                               focus:outline-none focus:ring-2 focus:ring-primary"
                            disabled={loading}
                        >
                            {#each sidebarLimitOptions as opt}
                                <option value={opt}>{opt}</option>
                            {/each}
                        </select>
                    </div>
                </div>
            </ProfilAbschnitt>
        </ProfilGruppe>

        <ProfilGruppe icon={MessageSquare} titel="Chat" id="chat">
            <!-- Enter-Taste im Chat (0.15.1, Beta-Rückmeldung): Auf der Bildschirmtastatur
                 schickte Enter ab, wo eine neue Zeile gemeint war. „Automatisch" entscheidet
                 nach dem Zeigegerät; eine Hardware-Tastatur am Tablet erkennt der Browser
                 nicht — dafür die beiden festen Varianten. -->
            <ProfilAbschnitt icon={CornerDownLeft} titel="Enter-Taste im Chat" schluessel={ENTER_SCHLUESSEL} {quittung} {quittungFehler}>
                <div>
                    <label
                        for="chat-enter"
                        class="block text-sm font-medium text-light-tx-2 dark:text-dark-tx-2 mb-2"
                    >
                        Was die Enter-Taste beim Schreiben tut
                    </label>
                    <select
                        id="chat-enter"
                        onchange={(e) => updatePreference(ENTER_SCHLUESSEL, e.target.value)}
                        value={enterModus(preferences)}
                        class="w-full max-w-sm px-3 py-2 rounded-lg border border-light-ui-3 dark:border-dark-ui-3
                           bg-light-ui dark:bg-dark-ui text-light-tx dark:text-dark-tx
                           focus:outline-none focus:ring-2 focus:ring-primary"
                        disabled={loading}
                    >
                        {#each ENTER_OPTIONEN as { value, label } (value)}
                            <option {value}>{label}</option>
                        {/each}
                    </select>
                    <p class="text-xs text-light-tx-2 dark:text-dark-tx-2 mt-2 max-w-prose">
                        {ENTER_OPTIONEN.find((o) => o.value === enterModus(preferences))?.hinweis}
                        Strg+Enter bzw. ⌘+Enter sendet immer.
                    </p>
                </div>
            </ProfilAbschnitt>

            <ProfilAbschnitt icon={BookOpenText} titel="Kontext zur Antwort" schluessel="kontext_anzeige" {quittung} {quittungFehler}>
                <div>
                    <label
                        for="kontext-anzeige"
                        class="block text-sm font-medium text-light-tx-2 dark:text-dark-tx-2 mb-2"
                    >
                        Unter einer Antwort zeigen, welche Bausteine dabei vorlagen
                    </label>
                    <select
                        id="kontext-anzeige"
                        onchange={(e) =>
                            updatePreference("kontext_anzeige", e.target.value)}
                        value={kontextStufe(preferences)}
                        class="w-full max-w-sm px-3 py-2 rounded-lg border border-light-ui-3 dark:border-dark-ui-3
                           bg-light-ui dark:bg-dark-ui text-light-tx dark:text-dark-tx
                           focus:outline-none focus:ring-2 focus:ring-primary"
                        disabled={loading}
                    >
                        {#each kontextStufenOptionen as { value, label }}
                            <option {value}>{label}</option>
                        {/each}
                    </select>
                </div>
            </ProfilAbschnitt>

            <ProfilAbschnitt icon={AtSign} titel="Kontext-Suche" schluessel="context_search_limit" {quittung} {quittungFehler}>
                <div>
                    <label for="profil-angezeigte-treffer-im-vorschla"
                        class="block text-sm font-medium text-light-tx-2 dark:text-dark-tx-2 mb-2"
                    >
                        Angezeigte Treffer im Vorschlagsfenster
                    </label>
                    <select id="profil-angezeigte-treffer-im-vorschla"
                        value={preferences?.context_search_limit ?? 8}
                        onchange={updateContextSearchLimit}
                        class="w-full max-w-40 px-3 py-2 rounded-lg border border-light-ui-3 dark:border-dark-ui-3
                               bg-light-ui dark:bg-dark-ui text-light-tx dark:text-dark-tx
                               focus:outline-none focus:ring-2 focus:ring-primary"
                        disabled={loading}
                    >
                        {#each contextSearchLimitOptions as opt}
                            <option value={opt}>{opt}</option>
                        {/each}
                    </select>
                </div>
            </ProfilAbschnitt>

            <!-- Hinweis bei Dateien im Chat (0.72.1): hier wieder einschalten, nachdem er im Chat
                 mit „Nicht mehr anzeigen“ abgeschaltet wurde. -->
            <ProfilAbschnitt icon={Paperclip} titel="Hinweis bei Dateien im Chat" schluessel={ANHANG_HINWEIS_SCHLUESSEL} {quittung} {quittungFehler}>
                <label class="flex items-center gap-2 text-sm text-light-tx dark:text-dark-tx">
                    <input
                        type="checkbox"
                        checked={anhangHinweisAn(preferences)}
                        onchange={(e) => updatePreference(ANHANG_HINWEIS_SCHLUESSEL, e.currentTarget.checked)}
                        disabled={loading}
                        class="accent-primary"
                    />
                    Erinnern, dass Dateien nicht auf persönliche Daten geprüft werden
                </label>
            </ProfilAbschnitt>

            <!-- Bevorzugte Modelle (0.51, AV Schritt 7): nur Lehrkräfte (F8). -->
            {#if $user?.roles?.includes('teacher')}
                <ProfilAbschnitt icon={Cpu} titel="Bevorzugte Modelle">
                    <BevorzugteModelle
                        {preferences}
                        {loading}
                        speichern={updatePreference}
                        {quittung}
                        {quittungFehler}
                    />
                </ProfilAbschnitt>
            {/if}
        </ProfilGruppe>

        {#if $user?.roles?.includes('teacher')}
            <ProfilGruppe icon={Plug} titel="Verbindungen" id="verbindungen">
                <ProfilAbschnitt icon={KeyRound} titel="Zugangstoken">
                    <Zugangstoken />
                </ProfilAbschnitt>
            </ProfilGruppe>
        {/if}

        <ProfilGruppe icon={Shield} titel="Daten und Konto" id="daten">
            <!-- „Meine Daten“ (0.72, Päckchen BP): Auskunft nach Art. 15 DSGVO, für alle Rollen.
                 Seit 04.12.2026 mit Überschrift und Infotext statt einer nackten Link-Zeile. -->
            <ProfilAbschnitt icon={Database} titel="Meine Daten">
                <p class="text-sm text-light-tx-2 dark:text-dark-tx-2 mb-3 max-w-prose">
                    Alles, was {branding.name} zu dir speichert — unter deinem Pseudonym, nicht unter
                    deinem Namen. Dort lädst du eine Kopie als Datei herunter oder löschst deine
                    eigenen Inhalte.
                </p>
                <a
                    href="/profile/data"
                    class="inline-flex items-center gap-1 px-3 py-2 rounded-lg text-sm border border-light-ui-3 dark:border-dark-ui-3
                           text-light-tx dark:text-dark-tx hover:bg-light-ui-2 dark:hover:bg-dark-ui-2 transition-colors"
                >
                    Meine Daten ansehen
                    <ChevronRight class="w-4 h-4" aria-hidden="true" />
                </a>
            </ProfilAbschnitt>

            <!-- SSO-Diagnose: rohe Gruppen/Rollen vom Anmeldedienst, für alle sichtbar -->
            <section class="mb-8">
                <details
                    class="rounded-lg border border-light-ui-3 dark:border-dark-ui-3 bg-light-bg-2 dark:bg-dark-bg-2"
                >
                    <summary
                        class="cursor-pointer select-none px-4 py-3 text-sm font-medium text-light-tx dark:text-dark-tx"
                    >
                        SSO-Mitgliedschaften (Diagnose)
                    </summary>
                    <div class="px-4 pb-4 pt-1 space-y-4 text-sm">
                        <p class="text-light-tx-2 dark:text-dark-tx-2">
                            Diese Angaben kommen unverändert vom Anmeldedienst (SSO) und
                            dienen der Fehlersuche bei der Rollen- und Fächer-Zuordnung.
                            Stimmt deine Rolle nicht, gib diese Liste an die Administration
                            weiter.
                        </p>

                        <div>
                            <h3
                                class="font-medium text-light-tx dark:text-dark-tx mb-1"
                            >
                                Plattform-Rollen
                            </h3>
                            <div class="flex flex-wrap gap-1.5">
                                {#each $user?.roles ?? [] as r}
                                    <span
                                        class="px-2 py-0.5 rounded-full bg-primary/10 dark:bg-primary-dark/10 text-primary dark:text-dark-bl text-xs"
                                        >{r}</span
                                    >
                                {/each}
                            </div>
                        </div>

                        <div>
                            <h3
                                class="font-medium text-light-tx dark:text-dark-tx mb-1"
                            >
                                SSO-Rollen
                            </h3>
                            {#if ($user?.sso_roles ?? []).length > 0}
                                <div class="flex flex-wrap gap-1.5">
                                    {#each $user.sso_roles as g}
                                        <span
                                            class="px-2 py-0.5 rounded-full bg-light-ui-3 dark:bg-dark-ui-3 text-light-tx-2 dark:text-dark-tx-2 text-xs font-mono"
                                            >{g}</span
                                        >
                                    {/each}
                                </div>
                            {:else}
                                <p class="text-light-tx-2 dark:text-dark-tx-2">— keine —</p>
                            {/if}
                        </div>

                        <div>
                            <h3
                                class="font-medium text-light-tx dark:text-dark-tx mb-1"
                            >
                                SSO-Gruppen
                            </h3>
                            {#if ($user?.sso_groups ?? []).length > 0}
                                <div class="flex flex-wrap gap-1.5">
                                    {#each $user.sso_groups as g}
                                        <span
                                            class="px-2 py-0.5 rounded-full bg-light-ui-3 dark:bg-dark-ui-3 text-light-tx-2 dark:text-dark-tx-2 text-xs font-mono"
                                            >{g}</span
                                        >
                                    {/each}
                                </div>
                            {:else}
                                <p class="text-light-tx-2 dark:text-dark-tx-2">— keine —</p>
                            {/if}
                        </div>

                        {#if ($user?.sso_groups ?? []).length === 0 && ($user?.sso_roles ?? []).length === 0}
                            <p class="text-light-tx-2 dark:text-dark-tx-2">
                                Keine SSO-Daten vorhanden. Melde dich neu an, damit aktuelle
                                Gruppen- und Rollen-Informationen geladen werden.
                            </p>
                        {/if}

                        <!-- Aufgelöste Plattform-Mitgliedschaften: was das System aus den
                             SSO-Gruppen tatsächlich abgeleitet hat (Soll/Ist-Abgleich). -->
                        <div class="border-t border-light-ui-3 dark:border-dark-ui-3 pt-4">
                            <h3 class="font-medium text-light-tx dark:text-dark-tx mb-1">
                                Aufgelöste Mitgliedschaften
                            </h3>
                            <p class="text-light-tx-2 dark:text-dark-tx-2 mb-3">
                                So hat die Plattform deine SSO-Gruppen umgesetzt. Fehlt hier
                                eine Fachschaft, obwohl die passende <code class="font-mono">fs.*</code>-Gruppe
                                oben steht, ist die Zuordnung fehlerhaft — diese Liste an die
                                Administration weitergeben.
                            </p>
                            {#if ($myGroups ?? []).length > 0}
                                <div class="space-y-3">
                                    {#each membershipGroups as grp}
                                        {#if grp.items.length > 0}
                                            <div>
                                                <p class="text-xs uppercase tracking-wide text-light-tx-2 dark:text-dark-tx-2 mb-1">
                                                    {grp.label}
                                                </p>
                                                <div class="flex flex-wrap gap-1.5">
                                                    {#each grp.items as m (m.id)}
                                                        <span
                                                            class="px-2 py-0.5 rounded-full bg-light-ui-3 dark:bg-dark-ui-3 text-light-tx-2 dark:text-dark-tx-2 text-xs"
                                                        >
                                                            {m.name}{#if m.subject_id != null && $subjectMap[m.subject_id]}
                                                                <span class="opacity-70"> · {$subjectMap[m.subject_id].name}</span>
                                                            {/if}
                                                        </span>
                                                    {/each}
                                                </div>
                                            </div>
                                        {/if}
                                    {/each}
                                </div>
                            {:else}
                                <p class="text-light-tx-2 dark:text-dark-tx-2">
                                    — keine Mitgliedschaften aufgelöst —
                                </p>
                            {/if}
                        </div>
                    </div>
                </details>
            </section>
        </ProfilGruppe>
</PageBody>

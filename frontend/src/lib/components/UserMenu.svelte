<script>
    import { user } from "$lib/stores/user.js";
    import { goto } from "$app/navigation";
    import {
        Settings,
        User,
        LogOut,
        Eye,
        PiggyBank,
        ChartNoAxesCombined,
        Info,
        TriangleAlert,
        UserSearch,
        Megaphone,
        MessageSquareText,
        Inbox,
        BookOpen,
        ServerCog,
        HelpCircle,
    } from "@lucide/svelte";
    import { logout } from "$lib/api.js";
    import { oeffneFeedback } from "$lib/stores/feedbackDialog.js";
    import { oeffneVorschau } from "$lib/stores/vorschauDialog.js";
    import { kannVorschauBetreten } from "$lib/vorschau.js";
    import { offeneFeedbackCount } from "$lib/stores/feedbackAlerts.js";
    import { betriebProbleme } from "$lib/stores/betriebAlerts.js";
    import {
        openFlagCount,
        inReviewFlagCount,
        identificationCount,
    } from "$lib/stores/crisisAlerts.js";
    import { onMount } from "svelte";

    export let onClose = () => {};

    let menuRef;

    async function doLogout() {
        await logout();
        sessionStorage.removeItem("display_name");
        localStorage.removeItem("theme");
        goto("/");
        onClose();
    }

    function handleClickOutside(event) {
        if (menuRef && !menuRef.contains(event.target)) {
            onClose();
        }
    }

    onMount(() => {
        const id = setTimeout(() => {
            window.addEventListener("click", handleClickOutside);
        }, 0);
        return () => {
            clearTimeout(id);
            window.removeEventListener("click", handleClickOutside);
        };
    });
</script>

<div
    bind:this={menuRef}
    class="absolute bottom-16 left-0 right-0 mx-3 bg-light-bg dark:bg-dark-ui rounded-md shadow-lg border border-light-ui-3 dark:border-dark-ui-3 py-0 z-50"
>
    <!-- Admin (nur bei admin-Rolle) -->
    {#if $user?.roles.includes("admin")}
        <a
            href="/settings"
            class="flex items-center px-4 py-2 text-sm text-light-tx dark:text-dark-tx hover:bg-light-ui-2 dark:hover:bg-dark-ui-2"
        >
            <Settings class="w-4 h-4 mr-3 text-light-re dark:text-dark-re" />
            Einstellungen
        </a>
    {/if}

    <!-- Betrieb (0.76, nur bei admin-Rolle): Läufe, Speicherplatz, Audit-Log -->
    {#if $user?.roles.includes("admin")}
        <a
            href="/operations"
            onclick={onClose}
            class="flex items-center px-4 py-2 text-sm text-light-tx dark:text-dark-tx hover:bg-light-ui-2 dark:hover:bg-dark-ui-2"
        >
            <ServerCog class="w-4 h-4 mr-3 text-light-re dark:text-dark-re" />
            Betrieb
            {#if $betriebProbleme > 0}
                <span title="Probleme im Betrieb"
                      class="ml-auto text-xs font-semibold px-1.5 py-0.5 rounded-full
                             bg-light-ye/30 dark:bg-dark-ye/30 text-light-ye dark:text-dark-ye">
                    {$betriebProbleme}
                </span>
            {/if}
        </a>
    {/if}

    <!-- Identifizierung: Aufträge des Krisenteams (nur admin, seit 0.85) -->
    {#if $user?.roles.includes("admin")}
        <a
            href="/flags"
            onclick={onClose}
            class="flex items-center px-4 py-2 text-sm text-light-tx dark:text-dark-tx hover:bg-light-ui-2 dark:hover:bg-dark-ui-2"
        >
            <UserSearch class="w-4 h-4 mr-3 text-light-re dark:text-dark-re" />
            Identifizierung
            {#if $identificationCount > 0}
                <span title="offene Aufträge"
                      class="ml-auto text-xs font-semibold px-1.5 py-0.5 rounded-full
                             bg-light-re/20 dark:bg-dark-re/20 text-light-re dark:text-dark-re">
                    {$identificationCount}
                </span>
            {/if}
        </a>
    {/if}

    <!-- Rückmeldungen sichten (nur bei admin-Rolle) -->
    {#if $user?.roles.includes("admin")}
        <a
            href="/feedback/manage"
            onclick={onClose}
            class="flex items-center px-4 py-2 text-sm text-light-tx dark:text-dark-tx hover:bg-light-ui-2 dark:hover:bg-dark-ui-2"
        >
            <Inbox class="w-4 h-4 mr-3 text-light-bl dark:text-dark-bl" />
            Rückmeldungen
            {#if $offeneFeedbackCount > 0}
                <span class="ml-auto text-xs font-semibold px-1.5 py-0.5 rounded-full
                             bg-light-bl/20 dark:bg-dark-bl/20 text-light-bl dark:text-dark-bl">
                    {$offeneFeedbackCount}
                </span>
            {/if}
        </a>
    {/if}

    <!-- Krisenteam (nur bei review-Rolle): Meldungen, offen und in Bearbeitung -->
    {#if $user?.roles.includes("review")}
        <a
            href="/review"
            onclick={onClose}
            class="flex items-center px-4 py-2 text-sm text-light-tx dark:text-dark-tx hover:bg-light-ui-2 dark:hover:bg-dark-ui-2"
        >
            <TriangleAlert class="w-4 h-4 mr-3 text-light-re dark:text-dark-re" />
            Krisenteam
            <span class="ml-auto flex items-center gap-1">
                {#if $openFlagCount > 0}
                    <span title="neu"
                          class="text-xs font-semibold px-1.5 py-0.5 rounded-full
                                 bg-light-re/20 dark:bg-dark-re/20 text-light-re dark:text-dark-re">
                        {$openFlagCount}
                    </span>
                {/if}
                {#if $inReviewFlagCount > 0}
                    <span title="in Bearbeitung"
                          class="text-xs font-semibold px-1.5 py-0.5 rounded-full
                                 bg-light-bl/20 dark:bg-dark-bl/20 text-light-bl dark:text-dark-bl">
                        {$inReviewFlagCount}
                    </span>
                {/if}
            </span>
        </a>
    {/if}

    <!-- Budget (nur bei budget-Rolle) - vorbereitet für später -->
    {#if $user?.roles.some((r) => ["budget", "admin"].includes(r))}
        <a
            href="/budget"
            class="flex items-center px-4 py-2 text-sm text-light-tx dark:text-dark-tx hover:bg-light-ui-2 dark:hover:bg-dark-ui-2"
        >
            <PiggyBank class="w-4 h-4 mr-3 text-light-ma dark:text-dark-ma" />
            Budget
        </a>
    {/if}

    <!-- Statistics (nur bei statistics-Rolle) - vorbereitet für später -->
    {#if $user?.roles.some((r) => ["statistics", "admin"].includes(r))}
        <a
            href="/statistics"
            class="flex items-center px-4 py-2 text-sm text-light-tx dark:text-dark-tx hover:bg-light-ui-2 dark:hover:bg-dark-ui-2"
        >
            <ChartNoAxesCombined
                class="w-4 h-4 mr-3 text-light-gr dark:text-dark-gr"
            />
            Statistiken
        </a>
    {/if}

    <!-- Trenner wenn Rollen-Menüs vorhanden -->
    {#if $user?.roles.some( (r) => ["admin", "review", "budget", "statistics"].includes(r), )}
        <div
            class="border-t border-light-ui-3 dark:border-dark-ui-3 my-0"
        ></div>
    {/if}

    <!-- Feedback (immer sichtbar, auf jeder Darstellungsstufe: Das Nutzermenü
         wird von `ui_levels.yaml` nicht gefiltert — nur die Sidebar-Navigation) -->
    <button
        onclick={() => {
            oeffneFeedback();
            onClose();
        }}
        class="w-full flex items-center px-4 py-2 text-sm text-light-tx dark:text-dark-tx hover:bg-light-ui-2 dark:hover:bg-dark-ui-2"
    >
        <Megaphone class="w-4 h-4 mr-3" />
        Feedback geben
    </button>

    <a
        href="/feedback"
        onclick={onClose}
        class="flex items-center px-4 py-2 text-sm text-light-tx dark:text-dark-tx hover:bg-light-ui-2 dark:hover:bg-dark-ui-2"
    >
        <MessageSquareText class="w-4 h-4 mr-3" />
        <!-- Seit 0.31 mehr als die eigenen Meldungen: bekannte Probleme, Neuigkeiten. -->
        Feedback & Neuigkeiten
    </a>

    <!-- Trenner -->
    <div class="border-t border-light-ui-3 dark:border-dark-ui-3 my-0"></div>

    <!-- Hilfe (immer sichtbar, BN 0.82): der zweite Weg neben „Hilfe“ unten in der Seitenleiste -->
    <a
        href="/help"
        onclick={onClose}
        class="flex items-center px-4 py-2 text-sm text-light-tx dark:text-dark-tx hover:bg-light-ui-2 dark:hover:bg-dark-ui-2"
    >
        <HelpCircle class="w-4 h-4 mr-3" />
        Hilfe
    </a>

    <!-- Über diese Software (immer sichtbar) -->
    <a
        href="/about"
        onclick={onClose}
        class="flex items-center px-4 py-2 text-sm text-light-tx dark:text-dark-tx hover:bg-light-ui-2 dark:hover:bg-dark-ui-2"
    >
        <Info class="w-4 h-4 mr-3" />
        Über diese Software
    </a>

    <!-- Trenner -->
    <div class="border-t border-light-ui-3 dark:border-dark-ui-3 my-0"></div>

    <!-- Unterricht (nur Lehrkräfte) — Gruppen, Stundenplan-Kürzel, Abgleich.
         ⚠️ Seit dem 25.09.2026 eine eigene Seite (Paket 7, AP6). Sie war bis dahin ein
         Unterpunkt des Profils und nur von dort erreichbar; wer sie suchte, suchte sie im
         Menü. Steht direkt unter „Profil", weil beides Einstellungen sind — das eine zum
         Unterricht, das andere zur Person. -->

    <!-- Profile (immer sichtbar) -->
    <a
        href="/profile"
        onclick={onClose}
        class="flex items-center px-4 py-2 text-sm text-light-tx dark:text-dark-tx hover:bg-light-ui-2 dark:hover:bg-dark-ui-2"
    >
        <User class="w-4 h-4 mr-3" />
        Profil
    </a>

    {#if kannVorschauBetreten($user)}
        <!-- Vorschaumodus (0.29): die App als Schüler:in sehen und ausprobieren. -->
        <button
            onclick={() => {
                oeffneVorschau();
                onClose();
            }}
            class="w-full flex items-center px-4 py-2 text-sm text-light-tx dark:text-dark-tx hover:bg-light-ui-2 dark:hover:bg-dark-ui-2"
        >
            <Eye class="w-4 h-4 mr-3" />
            Als Schüler:in ansehen…
        </button>
    {/if}

    {#if $user?.roles?.includes("teacher")}
        <a
            href="/teaching"
            onclick={onClose}
            class="flex items-center px-4 py-2 text-sm text-light-tx dark:text-dark-tx hover:bg-light-ui-2 dark:hover:bg-dark-ui-2"
        >
            <BookOpen class="w-4 h-4 mr-3" />
            Unterricht
        </a>
    {/if}
    <!-- Trenner -->
    <div class="border-t border-light-ui-3 dark:border-dark-ui-3 my-0"></div>

    <!-- Abmelden (immer sichtbar) -->
    <button
        onclick={doLogout}
        class="w-full flex items-center px-4 py-2 text-sm text-light-re dark:text-dark-re hover:bg-light-re-bg dark:hover:bg-dark-re-bg"
    >
        <LogOut class="w-4 h-4 mr-3" />
        Abmelden
    </button>
</div>

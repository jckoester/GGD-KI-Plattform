<script>
    import { user } from "$lib/stores/user.js";
    import { budget } from "$lib/stores/budget.js";
    import { zuwachsKurz } from "$lib/budget_text.js";
    import BudgetSegmente from "./BudgetSegmente.svelte";
    import NachschlagKnopf from "./NachschlagKnopf.svelte";
    import { ausUsd, text as einheitenText } from "$lib/einheiten.js";
    import { crisisAlertTotal } from "$lib/stores/crisisAlerts.js";
    import { Coins, HelpCircle, Info, AlertTriangle } from "@lucide/svelte";
    import UserMenu from "./UserMenu.svelte";

    let menuOpen = $state(false);

    function getInitials(name) {
        if (!name) return "??";
        const parts = name.trim().split(/\s+/);
        if (parts.length === 1) {
            return parts[0].slice(0, 2).toUpperCase();
        }
        return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
    }

    function toggleMenu() {
        menuOpen = !menuOpen;
    }

    function closeMenu() {
        menuOpen = false;
    }

    // Kurzform („+400 Einheiten am Mo., 21.09."). Ohne sie liest sich ein niedriger Stand
    // in der Seitenleiste wie ein endgültiger.
    let zuwachs = $derived(zuwachsKurz($budget));

    // Aus USD, nicht aus `*_eur`: Die Server-Felder sind auf Cent gerundet.
    let restEinheiten = $derived(
        ausUsd($budget?.remaining_usd, $budget?.eur_usd_rate, $budget?.einheiten_je_euro),
    );
    // Balken in Wochen-Segmenten (Päckchen AI): ein Abschnitt = ein Wochenbetrag. Die
    // Jahresgrenze steht nicht im Text — sie wächst das ganze Schuljahr und sagt niemandem etwas.
</script>

<div
    class="pb-0 p-3 border-t border-light-ui-3 dark:border-dark-ui-3 flex-shrink-0"
>
    <!-- Budget-Zeile -->
    <div class="flex items-center text-xs mb-2">
        <Coins class="w-3 h-3 mr-2 text-light-tx-2 dark:text-dark-tx-2" />
        <span class="text-light-tx-2 dark:text-dark-tx-2"
            >Noch {einheitenText(restEinheiten)}</span
        >
    </div>
    <div class={zuwachs ? "mb-1" : "mb-3"}>
        <BudgetSegmente b={$budget} />
    </div>
    {#if zuwachs}
        <div class="text-xs mb-2 text-light-tx-3 dark:text-dark-tx-3">{zuwachs}</div>
    {/if}
    <div class="mb-2 empty:hidden">
        <NachschlagKnopf klein />
    </div>

    <!-- Benutzerbereich -->
    <div class="relative">
        <button
            onclick={toggleMenu}
            class="w-full flex items-center p-2 rounded bg-light-ui-3 dark:bg-dark-ui-3 hover:bg-light-ui-2 dark:hover:bg-dark-ui-2
                   text-left border border-light-ui-3 dark:border-dark-ui-3 mb-3"
        >
            <div
                class="relative w-8 h-8 rounded-full bg-primary dark:bg-primary-dark flex items-center justify-center text-on-fill text-xs font-bold mr-3"
            >
                {getInitials($user?.display_name)}
                {#if $crisisAlertTotal > 0}
                    <span
                        class="absolute -top-0.5 -right-0.5 w-2.5 h-2.5 rounded-full
                               bg-light-re dark:bg-dark-re-fill ring-2 ring-light-bg dark:ring-dark-bg-2"
                        title="Offene Krisen-Fälle"
                    ></span>
                {/if}
            </div>
            <div class="flex flex-col">
                <span
                    class="text-sm font-medium text-light-tx dark:text-dark-tx"
                    >{$user?.display_name ?? "–"}</span
                >
            </div>
        </button>

        {#if menuOpen}
            <UserMenu onClose={closeMenu} />
        {/if}
    </div>
    <!-- Quick-Links -->
    <div class="space-y-1 mb-0 flex gap-3 text-xs ml-0">
        <a
            href="/help"
            class="flex items-center text-xs text-light-tx-2 dark:text-dark-tx-2
                   hover:text-primary dark:hover:text-dark-bl
                   hover:bg-light-ui dark:hover:bg-dark-ui rounded px-0 py-1"
        >
            <HelpCircle class="w-4 h-4 mr-1" />
            Hilfe
        </a>
        <a
            href="/info/datenschutz"
            class="flex items-center text-xs text-light-tx-2 dark:text-dark-tx-2
                   hover:text-primary dark:hover:text-dark-bl
                   hover:bg-light-ui dark:hover:bg-dark-ui rounded px-0 py-1"
        >
            <Info class="w-4 h-4 mr-1" />
            Datenschutz
        </a>
        <a
            href="/info/regeln"
            class="flex items-center text-xs text-light-tx-2 dark:text-dark-tx-2
                   hover:text-primary dark:hover:text-dark-bl
                   hover:bg-light-ui dark:hover:bg-dark-ui rounded px-0 py-1 mb-1"
        >
            <AlertTriangle class="w-4 h-4 mr-1" />
            Regeln
        </a>
    </div>
</div>

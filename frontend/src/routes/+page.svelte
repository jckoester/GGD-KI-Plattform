<script>
    import { onMount } from "svelte";
    import { goto } from "$app/navigation";
    import { login, getMe } from "$lib/api.js";
    import { lokalesZiel } from "$lib/stepup_rueckkehr.js";
    import { branding } from "$lib/branding.js";
    import ErrorBanner from "$lib/components/ErrorBanner.svelte";
    import LoadingBanner from "$lib/components/LoadingBanner.svelte";

    let username = "";
    let password = "";
    let error = "";
    let loading = false;
    let challenge = null; // null = lädt; sonst { type, redirect_url } vom Backend
    let loadError = false; // login-challenge nicht erreichbar (Backend/Proxy)

    // Wohin nach dem Login (0.18.3, „Kurz neu anmelden"): nur lokale Pfade.
    const ruecksprung = lokalesZiel(new URLSearchParams(window.location.search).get("return_to"));
    const ziel = ruecksprung ?? "/welcome";

    onMount(async () => {
        try {
            await getMe();
            goto(ziel);
            return;
        } catch {
            /* nicht eingeloggt → Login anzeigen */
        }

        try {
            const anfrage = ruecksprung
                ? `/api/auth/login-challenge?return_to=${encodeURIComponent(ruecksprung)}`
                : "/api/auth/login-challenge";
            const res = await fetch(anfrage);
            if (!res.ok) throw new Error(`HTTP ${res.status}`);
            challenge = await res.json();
            // Neu anmelden aus einer Aktion heraus: nicht erst den Knopf zeigen. Beim
            // Schulkonto besteht die Sitzung noch, die Anmeldung läuft ohne Eingabe durch.
            if (ruecksprung && challenge.type === "redirect") {
                window.location.href = challenge.redirect_url;
            }
        } catch {
            // Anmeldedienst nicht erreichbar → bewusst KEIN Test-Login-Formular zeigen
            // (das würde einen Backend-/Proxy-Ausfall maskieren), sondern Fehler.
            loadError = true;
        }
    });

    async function handleSubmit() {
        error = "";
        loading = true;
        try {
            await login(username, password);
            goto(ziel);
        } catch (e) {
            // Widerspruch (0.72, Päckchen BP): eigene Seite statt Fehlermeldung.
            if (e.message === "zugang_abgeschaltet") {
                goto("/access-disabled");
                return;
            }
            error = e.message;
        } finally {
            loading = false;
        }
    }

    const initials = (name) => name.slice(0, 2).toUpperCase();
</script>

<div
    class="min-h-dvh bg-light-bg-2 dark:bg-dark-bg flex flex-col items-center justify-center p-4"
>
    <div
        class="bg-light-bg dark:bg-dark-ui rounded-2xl shadow-lg w-full max-w-sm p-8 space-y-6"
    >
        <div class="flex flex-col items-center gap-2">
            {#if branding.logo_url_light || branding.logo_url_dark}
                {#if branding.logo_url_light}
                    <img src={branding.logo_url_light} alt="Logo" class="h-16 w-auto dark:hidden" />
                {/if}
                {#if branding.logo_url_dark}
                    <img src={branding.logo_url_dark} alt="Logo" class="h-16 w-auto hidden dark:block" />
                {/if}
            {:else}
                <div
                    class="w-14 h-14 rounded-full bg-primary dark:bg-primary-dark flex items-center justify-center
                    text-on-fill text-xl font-bold select-none"
                >
                    {initials(branding.name)}
                </div>
            {/if}
            <h1 class="text-2xl font-semibold text-light-tx dark:text-dark-tx">
                {branding.name}
            </h1>
        </div>

        {#if loadError}
            <ErrorBanner
                message="Anmeldedienst nicht erreichbar. Bitte später erneut versuchen oder die Administration informieren."
            />
        {:else if challenge === null}
            <LoadingBanner />
        {:else if challenge.type === "redirect"}
            <a
                href={challenge.redirect_url}
                class="block w-full text-center py-2.5 px-4 rounded-lg bg-primary dark:bg-primary-dark
                hover:bg-primary/90 dark:hover:bg-primary-dark/90 text-on-fill font-medium transition-colors"
            >
                {challenge.anbieter ? `Anmelden mit ${challenge.anbieter}` : "Mit Schulkonto anmelden"}
            </a>
        {:else}
            <form
                onsubmit={(e) => {
                    e.preventDefault();
                    handleSubmit();
                }}
                class="space-y-4"
            >
                <div class="space-y-1">
                    <label
                        for="username"
                        class="block text-sm font-medium text-light-tx-2 dark:text-dark-tx-2"
                    >
                        Benutzername
                    </label>
                    <input
                        id="username"
                        type="text"
                        bind:value={username}
                        required
                        class="w-full rounded-lg border-light-ui-3 dark:border-dark-ui-3
                        bg-light-bg dark:bg-dark-bg-2 text-light-tx dark:text-dark-tx
                        focus:border-primary dark:focus:border-primary-dark focus:ring-primary dark:focus:ring-primary-dark"
                    />
                </div>
                <div class="space-y-1">
                    <label
                        for="password"
                        class="block text-sm font-medium text-light-tx-2 dark:text-dark-tx-2"
                    >
                        Passwort
                    </label>
                    <input
                        id="password"
                        type="password"
                        bind:value={password}
                        required
                        class="w-full rounded-lg border-light-ui-3 dark:border-dark-ui-3
                        bg-light-bg dark:bg-dark-bg-2 text-light-tx dark:text-dark-tx
                        focus:border-primary dark:focus:border-primary-dark focus:ring-primary dark:focus:ring-primary-dark"
                    />
                </div>
                {#if error}
                    <p
                        class="text-sm text-light-re dark:text-dark-re bg-light-re-bg dark:bg-dark-re-bg rounded-lg px-3 py-2"
                    >
                        {error}
                    </p>
                {/if}
                <button
                    type="submit"
                    disabled={loading}
                    class="w-full py-2.5 px-4 rounded-lg bg-primary dark:bg-primary-dark hover:bg-primary/90 dark:hover:bg-primary-dark/90
                       text-on-fill font-medium transition-colors disabled:opacity-50
                       disabled:cursor-not-allowed"
                >
                    {loading ? "Bitte warten…" : "Anmelden"}
                </button>
            </form>
        {/if}
    </div>

    <footer
        class="mt-6 flex gap-4 justify-center text-xs text-light-tx-2 dark:text-dark-tx-2"
    >
        <a
            href="/info/impressum"
            class="hover:text-light-tx dark:hover:text-dark-tx transition-colors"
            >Impressum</a
        >
        <a
            href="/info/datenschutz"
            class="hover:text-light-tx dark:hover:text-dark-tx transition-colors"
            >Datenschutz</a
        >
    </footer>
</div>

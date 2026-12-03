<script>
    /**
     * Ein kleines „?“, das in den passenden Abschnitt der Hilfe führt (Päckchen BN, Schritt 7).
     *
     * `ziel` ist Seite und Anker wie in der Adresse: `profil#budget` → `/help/profil#budget`.
     * ⚠️ **Immer als fester Text** (`ziel="…"`), nie als Ausdruck: Der Wächter
     * `hilfe_link_ziele.test.js` liest die Ziele aus dem Quelltext und prüft, dass Seite und
     * Anker existieren — ein umbenannter Abschnitt bräche sonst still.
     *
     * Öffnet in einem neuen Tab, wie Hilfe-Links aus dem Chat: Wer gerade einen Plan oder ein
     * Curriculum bearbeitet, verliert so nichts.
     */
    import { CircleHelp } from "@lucide/svelte";

    let { ziel, titel = "Hilfe dazu" } = $props();
</script>

<a
    href="/help/{ziel}"
    target="_blank"
    rel="noopener"
    title={titel}
    aria-label="{titel} (öffnet in neuem Tab)"
    class="inline-flex items-center justify-center align-middle rounded-full p-0.5
           text-light-tx-2 dark:text-dark-tx-2 hover:text-light-bl dark:hover:text-dark-bl
           focus-visible:outline focus-visible:outline-2 focus-visible:outline-light-bl dark:focus-visible:outline-dark-bl"
>
    <CircleHelp class="w-4 h-4" />
</a>

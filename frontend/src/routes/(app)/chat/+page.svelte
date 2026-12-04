<script>
    import { zurAnzeige } from "$lib/assistentenliste.js";
    import { onDestroy, onMount } from "svelte";
    import {
        Send,
        Square,
        Loader2,
        AlertCircle,
        Paperclip,
        Bot,
        X,
        Info,
        Search,
        Sigma,
        Hammer,
    } from "@lucide/svelte";
    import { kindLabel } from "$lib/library.js";
    import MessageBubble from "$lib/components/MessageBubble.svelte";
    import { hatteAnhaenge, istAbbruch, istBearbeitbar, letzteEigeneIndex, wirkungsHinweis } from "$lib/chat_bearbeiten.js";
    import AssistentVorschlag from "$lib/components/AssistentVorschlag.svelte";
    import { sichtbar as vorschlagSichtbar, wahl as vorschlagWahl } from "$lib/assistent_vorschlag.js";
    import { kontextStufe } from "$lib/kontext_anzeige.js";
    import { mehrdeutigeFassungen } from "$lib/bp_fassung.js";
    import { mentionAnfrage, ohneMentionFragment } from "$lib/mention.js";
    import { uebernehmen } from "$lib/context_handover.js";
    import AssistantPicker from "$lib/components/AssistantPicker.svelte";
    import SubjectPicker from "$lib/components/SubjectPicker.svelte";
    import SubjectIcon from "$lib/components/SubjectIcon.svelte";
    import NachrichtenChips from "$lib/components/NachrichtenChips.svelte";
    import { blasenSchluessel, mitSchluessel } from "$lib/chat_schluessel.js";
    import { gewaehltesModell, modellGewechselt, weitergeleitetAus } from "$lib/chat_trenner.js";
    import { CHIP_ICON, chipKlasse, fachAkzentStil } from "$lib/chip_form.js";
    import ContextSuggestions from "$lib/components/ContextSuggestions.svelte";
    import ContextNodeLabel from "$lib/components/ContextNodeLabel.svelte";
    import PiiWarningDialog from "$lib/components/PiiWarningDialog.svelte";
    import FormelDialog from "$lib/components/FormelDialog.svelte";
    import { formelAmCursor, formelEinsetzen } from "$lib/formel.js";
    import { scanForPii, shouldScanForPii } from "$lib/pii_gate.js";
    import { chatFehlertext } from "$lib/chat_errors.js";
    import { goto } from "$app/navigation";
    import { page } from "$app/stores";
    import { chatVorgaben } from "$lib/chatziel.js";
    import {
        einstiegsFaehigkeit,
        FAEHIGKEIT_NAMEN,
        passendeAssistenten,
    } from "$lib/assistentenwahl.js";
    import WarningBanner from "$lib/components/WarningBanner.svelte";
    import InfoBanner from "$lib/components/InfoBanner.svelte";
    import { tick, untrack } from "svelte";
    import {
        streamChat,
        ApiError,
        getConversationMessages,
        getConversationCosts,
        getModels,
        uploadFile,
        getAssistants,
        patchConversationContext,
        getChatContextNodes,
        addChatContextNode,
        removeChatContextNode,
        searchContextNodes,
        getAnhaengbareProdukte,
        getChatProdukte,
        addChatProdukt,
        removeChatProdukt,
    } from "$lib/api.js";
    import { patchPreferences } from "$lib/api.js";
    import {
        ANHANG_HINWEIS_SCHLUESSEL, ANHANG_HINWEIS_TEXT, ANHANG_HINWEIS_TITEL, zeigeAnhangHinweis,
    } from "$lib/anhang_hinweis.js";
    import { mentionEintraege, mitProdukt, produkteUebernehmen } from "$lib/produkt_im_chat.js";
    import { refreshConversations } from "$lib/stores/conversations.js";
    import { refreshConversationCounts } from "$lib/stores/conversationCounts.js";
    import { user } from "$lib/stores/user.js";
    import { grobZeiger, sichtbareHoehe } from "$lib/stores/geraet.js";
    import {
        enterModus,
        enterSendet,
        istKompakt,
        tastenAktion,
        zeilenMax,
    } from "$lib/chat_eingabe.js";
    import { budget, refreshBudget } from "$lib/stores/budget.js";
    import { subjectMap } from "$lib/stores/subjects.js";
    import { myGroups } from "$lib/stores/myGroups.js";
    import { studentPickerItems } from "$lib/stores/subjectPickerItems.js";
    import { chatKontextText } from "$lib/gruppenmarke.js";
    import { ausUsd, text as einheitenText } from "$lib/einheiten.js";
    import ModellWahl from "$lib/components/ModellWahl.svelte";
    import AssistentInfo from "$lib/components/AssistentInfo.svelte";
    import {
        assistentMitModell,
        modelleFuerAssistent,
        modelleMitAssistentenKosten,
        startModellAssistent,
        startModellFrei,
        voraussichtlichesModell,
        vorgabeText,
        zuSendendesModell,
    } from "$lib/modellwahl_chat.js";
    import {
        pageTitle,
        activeConversationId,
        activeConversationAssistantId,
        activeConversationSubjectId,
        activeConversationGroupId,
        activeConversationStunde,
        activeConversationCurriculum,
    } from "$lib/stores/pageTitle.js";

    // Wie in der Sidebar: `admin` ist eine Erweiterung der Lehrkraft-Rolle.
    const istLehrkraft = $derived(
        $user?.roles.includes("teacher") || $user?.roles.includes("admin"),
    );
    // In der Vorschau bleibt die Werkstatt außen vor (Produkte werden nicht angeboten).
    const inVorschau = $derived(!!$user?.vorschau);
    let messages = $state([]);
    let input = $state("");
    let textarea = $state(null);
    let isStreaming = $state(false);
    // Päckchen BG: was bis zum ersten Wort passiert (`$lib/chat_phase.js`)
    let phase = $state(null);
    // Stopp-Knopf (0.19): der AbortController des laufenden Stroms.
    let abbruch = null;
    // Letzte Nachricht bearbeiten (0.19): Index der Nachricht, die beim Senden ersetzt wird.
    let bearbeitung = $state(null);
    // Assistenten-Vorschlag (C2, 0.24): Die Eingabe wird schon bei `message` frei, der Strom
    // bleibt für einen späten Vorschlag offen. Die Nummer sagt, welcher Strom der jüngste ist —
    // ein älterer darf weder `isStreaming` zurücksetzen noch einen Vorschlag anhängen.
    let streamNummer = 0;
    // Nimmt die nächste Sendung „Assistent beenden“ mit (aus dem Vorschlag).
    let beendenBeimSenden = false;

    async function vorschlagWaehlen(index, option) {
        const w = vorschlagWahl(option, messages, availableAssistants);
        messages[index] = { ...messages[index], vorschlag: null };
        messages = messages;
        if (w.beenden) {
            // Store und `conversationAssistant` folgen beim Start des Stroms (wie beim Wechsel).
            selectedAssistant = null;
            beendenBeimSenden = true;
        } else {
            selectedAssistant = w.assistent;
        }
        if (!w.neuBeantworten) {
            assistantSwitchHint = w.beenden
                ? "Assistent beendet. Deine nächste Nachricht geht an den normalen Chat."
                : `Deine nächste Nachricht geht an den Assistenten für ${w.assistent.name}.`;
            return;
        }
        // Dieselbe Nachricht noch einmal, jetzt an den gewählten Assistenten (C2, F3).
        bearbeitung = w.index;
        input = w.text;
        await performSend();
    }

    function vorschlagBleiben(index) {
        messages[index] = { ...messages[index], vorschlag: null };
        messages = messages;
        textarea?.focus();
    }

    function bearbeiten(index) {
        bearbeitung = index;
        input = messages[index]?.content ?? "";
        adjustTextareaHeight();
        textarea?.focus();
    }

    function bearbeitenAbbrechen() {
        bearbeitung = null;
        input = "";
        adjustTextareaHeight();
    }

    function stoppen() {
        abbruch?.abort();
    }
    let scrollAnchor = $state(null);
    let conversationId = $state(null);
    // Daumen an den Antworten (0.31): vom Server je Chat, für neue Chats außerhalb der Vorschau.
    let bewertbar = $state(false);
    let loadingConversation = $state(false);
    let conversationError = $state(null);
    let currentConversationModel = $state(null);
    let availableModels = $state([]);
    let selectedModelId = $state("");
    let modelsLoading = $state(false);
    let modelsError = $state(null);
    let totalCostUsd = $state(null);

    // Attachment-State
    let attachments = $state([]);
    // Hinweis bei Dateien (0.72.1): neben den Chips, bis die Person ihn abschaltet. `weg` hält
    // ihn auch dann fern, wenn das Speichern scheitert (etwa in der Vorschau).
    let anhangHinweisWeg = $state(false);
    const anhangHinweis = $derived(
        !anhangHinweisWeg && zeigeAnhangHinweis($user?.preferences, attachments),
    );
    async function anhangHinweisAbschalten() {
        anhangHinweisWeg = true;
        try {
            await patchPreferences({ [ANHANG_HINWEIS_SCHLUESSEL]: false });
            user.update((u) => ({
                ...u,
                preferences: { ...u?.preferences, [ANHANG_HINWEIS_SCHLUESSEL]: false },
            }));
        } catch (err) {
            console.error("Hinweis bei Dateien: nicht gespeichert", err);
        }
    }
    let fileInput = $state(null);

    // Assistenten-State
    // Nur für schmale Bildschirme: Ab `sm` steht die Legende ohnehin da, der
    // Zustand bleibt dann folgenlos.
    let legendeOffen = $state(false);
    let availableAssistants = $state([]);
    // Antworten von Schüler-Assistenten zeigen keinen Fettdruck (0.26, B1).
    const schuelerAssistenten = $derived(
        new Set(availableAssistants.filter((a) => a.audience === "student").map((a) => a.id)),
    );
    // Was die Auswahl zeigt — ohne `hidden` (0.22, C1). Direktlink und Einstiege lesen
    // weiter `availableAssistants`: Ein versteckter Assistent bleibt dort erreichbar.
    const angezeigteAssistenten = $derived(zurAnzeige(availableAssistants));
    let selectedAssistant = $state(null);
    // Ein Einstieg suchte einen Assistenten mit dieser Fähigkeit und fand keinen (0.15).
    let fehlendeFaehigkeit = $state(null);
    // Erst nach dem Laden ist „keiner da" eine Auskunft — vorher nur „noch nicht da".
    let assistentenGeladen = $state(false);
    let pickerOpen = $state(false);
    let conversationAssistant = $state(null); // Assistenten-Objekt für laufende Konversation
    // Modellwahl im Assistenten-Chat (0.51, AV Schritt 5): getrennt vom Modell des freien Chats,
    // damit dessen gemerkte Wahl (sessionStorage) einen Assistenten nicht umstellt. Leer heißt
    // „wie der Assistent“ — der Server entscheidet (Modell des Assistenten oder Vorliebe).
    let assistentenModell = $state("");
    // Das bevorzugte Modell griff nicht (Ereignis `modell_hinweis`).
    let modellHinweis = $state(null);
    // Der aktive Assistent mit allen Angaben — die laufende Konversation kennt nur Kennung und Namen.
    const aktiverAssistent = $derived(
        selectedAssistant ??
            availableAssistants.find((a) => a.id === conversationAssistant?.id) ??
            conversationAssistant,
    );
    // Die Einträge zeigen die Kosten **mit diesem Assistenten** (0.51, Schritt 6), der Info-Knopf
    // dieselbe Zahl für das gewählte Modell — vorher standen dort zwei verschiedene Schätzungen.
    const assistentenModelle = $derived.by(() => {
        const m = modelleFuerAssistent({ istLehrkraft, assistent: aktiverAssistent, modelle: availableModels });
        return m && modelleMitAssistentenKosten(m, aktiverAssistent);
    });
    // Startwert im neuen Chat mit Assistent: bei Planungs-Assistenten die Vorliebe (Schritt 7).
    // Läuft auch, wenn der Assistent über die Adresse kommt, nicht über die Auswahl.
    $effect(() => {
        const assistent = aktiverAssistent;
        const modelle = assistentenModelle;
        if (!assistent || untrack(() => conversationId)) return;
        assistentenModell = startModellAssistent({
            assistent,
            vorlieben: untrack(() => $user?.preferences),
            modelle,
        });
    });
    const assistentFuerInfo = $derived(
        assistentenModelle
            ? assistentMitModell(
                  availableAssistants.find((a) => a.id === aktiverAssistent?.id),
                  // Vor der ersten Antwort mit der Vorliebe für Planungs-Assistenten (Schritt 7).
                  availableModels.find((m) => m.id === voraussichtlichesModell({
                      gewaehlt: assistentenModell,
                      assistent: aktiverAssistent,
                      vorlieben: $user?.preferences,
                  })),
              )
            : availableAssistants.find((a) => a.id === aktiverAssistent?.id),
    );
    let assistantSwitchHint = $state(null); // string | null

    // Fach-Kontext-State
    let subjectPickerOpen = $state(false);
    // Pending-Kontext für neue Konversation (gesetzt per #-Shortcut vor erstem Send)
    let pendingSubjectId = $state(null);
    let pendingGroupId = $state(null);
    // Stundenbezug (0.15) — nur aus der Adresse (`?stunde_id=`), nur für die neue Konversation.
    let pendingStundeId = $state(null);
    // Curriculumbezug (0.46) — ebenso nur aus der Adresse (`?curriculum_id=`).
    let pendingCurriculumId = $state(null);

    // @-Mention State für Kontext-Knoten
    let mentionQuery = $state("");
    let mentionResults = $state([]);
    let mentionOpen = $state(false);
    let mentionSelectedIndex = $state(0);
    let mentionDebounceTimer = $state(null);
    // Fassungshinweis nur dort, wo die Liste selbst mehrdeutig ist: Die Mention-Suche
    // kennt keinen Jahrgang, also können zwei Kompetenzen mit gleicher Nummer und
    // verschiedenem Text nebeneinander stehen.
    const mentionFassungen = $derived(mehrdeutigeFassungen(mentionResults));
    // Kontext-Knoten für diese Konversation
    let contextNodes = $state([]); // ChatContextNodeRead[]
    let pendingContextNodes = $state([]); // gepufferte Knoten für neue Konversation
    // Produkte aus der Werkstatt (0.41, Schritt 10). Für eine neue Konversation gepuffert und
    // mit der **ersten** Nachricht geschickt (`produkt_ids`) — so sieht schon die erste
    // Antwort sie. (Gepufferte Bausteine werden erst danach angeheftet.)
    let produkteImChat = $state([]); // AnhangItem[]
    let pendingProdukte = $state([]);
    let mentionProdukte = $state([]);
    const mentionListe = $derived(mentionEintraege(mentionResults, mentionProdukte));

    // Treffer des Suchknopfs, die auf Bestätigung warten. Kommen **nur** von dort:
    // Eine Suche des Assistenten öffnet kein Fenster mehr (ADR-017, Befund 7).
    // Der **ganze Umschlag**, nicht eine Liste: Das Fenster zeigt seine Abschnitte
    // getrennt, und ob ein Treffer den Namen trägt oder ihm nur ähnelt, steht an ihm.
    let pendingSuggestions = $state(null); // null | SearchEnvelope
    let suggestionQuery = $state(""); // wonach gesucht wurde — für den Verweis auf die Suchseite

    // PII-Eingabe-Gate (Phase 14): blockierender Bestätigungsdialog vor dem Senden
    let piiDialogOpen = $state(false);
    let piiSpans = $state([]);
    let piiText = $state("");
    let piiChecking = $state(false);
    // Pro Konversation: „in dieser Konversation nicht erneut warnen"
    let piiWarningSuppressed = $state(false);

    // Kombinierter Nodes-State für die Chips-Anzeige
    const displayContextNodes = $derived(
        conversationId ? contextNodes : pendingContextNodes,
    );
    const displayProdukte = $derived(conversationId ? produkteImChat : pendingProdukte);

    async function handleRemoveProdukt(artifactId) {
        produkteImChat = produkteImChat.filter((p) => p.artifact_id !== artifactId);
        pendingProdukte = pendingProdukte.filter((p) => p.artifact_id !== artifactId);
        if (conversationId) {
            try {
                await removeChatProdukt(conversationId, artifactId);
            } catch (err) {
                console.error("Produkt konnte nicht aus dem Chat genommen werden:", err);
            }
        }
    }


    async function handleRemoveContextNode(nodeId) {
        // Optimistisch entfernen
        contextNodes = contextNodes.filter((n) => n.node_id !== nodeId);
        pendingContextNodes = pendingContextNodes.filter(
            (n) => n.node_id !== nodeId,
        );

        if (conversationId) {
            try {
                await removeChatContextNode(conversationId, nodeId);
            } catch (err) {
                console.error(
                    "Kontext-Knoten konnte nicht entfernt werden:",
                    err,
                );
                // Bei Fehler: Knoten wieder anzeigen (kein Reload nötig — State bleibt
                // inkonsistent bis zur nächsten Konversation; kein kritischer Fehler)
            }
        }
    }

    async function handleSuggestionsConfirm(confirmedNodes) {
        pendingSuggestions = null;
        if (!confirmedNodes.length) return;

        if (conversationId) {
            for (const node of confirmedNodes) {
                try {
                    await addChatContextNode(conversationId, node.node_id);
                    if (!contextNodes.some((n) => n.node_id === node.node_id)) {
                        contextNodes = [...contextNodes, node];
                    }
                } catch (err) {
                    console.error(
                        "Kontext-Knoten konnte nicht hinzugefügt werden:",
                        err,
                    );
                }
            }
        } else {
            for (const node of confirmedNodes) {
                if (
                    !pendingContextNodes.some((n) => n.node_id === node.node_id)
                ) {
                    pendingContextNodes = [...pendingContextNodes, node];
                }
            }
        }
    }

    function handleSuggestionsDismiss() {
        pendingSuggestions = null;
    }

    // Computed: aktiver Kontext (pending für neue Konversation, sonst aus Store)
    const activeSubjectId = $derived(
        pendingSubjectId ?? $activeConversationSubjectId,
    );
    const activeGroupId = $derived(
        pendingGroupId ?? $activeConversationGroupId,
    );

    // Hilfsfunktion: hat User Fächer/Gruppen mit subject_id?
    const hasFachItems = $derived($myGroups.some((g) => g.subject_id != null));

    const MAX_FILES = 3;
    const MAX_BYTES = 10 * 1024 * 1024; // 10 MB
    const ACCEPTED_EXTENSIONS = [
        ".pdf",
        ".txt",
        ".md",
        ".csv",
        ".png",
        ".jpg",
        ".jpeg",
        ".webp",
    ];

    const MODEL_STORAGE_KEY = "chat_model_id";

    // Hilfsfunktionen für Trenner
    function lastAssistantMessage(msgs) {
        for (let i = msgs.length - 1; i >= 0; i--) {
            if (msgs[i].role === "assistant") return msgs[i];
        }
        return null;
    }

    function insertSeparators(rawMessages) {
        const result = [];
        let prevAssistant = null;
        for (const msg of rawMessages) {
            if (msg.role === "assistant" && prevAssistant) {
                const modelChanged = modellGewechselt(prevAssistant, msg);
                const assistantChanged =
                    msg.assistantId != null &&
                    msg.assistantId !== prevAssistant.assistantId;
                if (modelChanged || assistantChanged) {
                    result.push({
                        role: "change",
                        model: gewaehltesModell(msg),
                        assistantId: msg.assistantId,
                        assistantName: msg.assistantName ?? null,
                    });
                }
            }
            result.push(msg);
            if (msg.role === "assistant") prevAssistant = msg;
        }
        return result;
    }

    let textAreaRows = $state(1);

    // ── Kosten nachschlagen ───────────────────────────────────────────────────
    //
    // Der Chat wartet beim Streamende nicht mehr auf die SpendLogs (sie kamen mit
    // bis zu 15 s Verzögerung und hielten die Verbindung offen). Der Betrag wird
    // im Hintergrund nachgetragen; hier wird er zweimal abgeholt.
    //
    // **Zweimal, nicht dauernd.** Der Betrag ist eine Randnotiz unter der Blase,
    // keine Auskunft, auf die jemand wartet. Was nach dem zweiten Versuch noch
    // fehlt, steht beim nächsten Öffnen der Konversation da.
    const NACHSCHLAG_MS = [3000, 10000];
    let nachschlagTimer = [];

    function kostenNachschlagen(convId) {
        if (!convId) return;
        nachschlagTimer.forEach(clearTimeout);
        nachschlagTimer = NACHSCHLAG_MS.map((verzoegerung) =>
            setTimeout(() => holeKosten(convId), verzoegerung),
        );
    }

    async function holeKosten(convId) {
        // Zwischenzeitlicher Konversationswechsel: Die Antwort gehört dann zu
        // einer anderen Seite und darf die aktuelle nicht überschreiben.
        if (convId !== conversationId) return;
        try {
            const daten = await getConversationCosts(convId);
            const nach = new Map(daten.messages.map((m) => [m.id, m]));
            messages = messages.map((m) =>
                m.id && nach.has(m.id)
                    ? {
                          ...m,
                          cost_usd: nach.get(m.id).cost_usd,
                          cost_status: nach.get(m.id).cost_status,
                      }
                    : m,
            );
            totalCostUsd = daten.total_cost_usd ?? totalCostUsd;
        } catch {
            // Stumm: Der Chat ist fertig, und eine fehlende Randnotiz ist kein
            // Grund, ihn nachträglich mit einer Fehlermeldung zu stören.
        }
    }

    onDestroy(() => nachschlagTimer.forEach(clearTimeout));

    // Kosten in **Einheiten** statt in Euro (1 Einheit = 1/10 000 €).
    //
    // ⚠️ Vorher stand hier eine Euro-Formatierung mit `if (eur < 0.01) return "< 0,01"`.
    // Gemessen am 29.09.2026: **97,7 % aller erfassten Nachrichten** fielen in diesen
    // Zweig und zeigten damit denselben Text — die Anzeige unterschied 0,001 € nicht
    // von 0,009 €. Gerechnet wird weiter aus USD; der Faktor kommt vom Server.
    function kostenEinheiten(costUsd, rate) {
        return einheitenText(ausUsd(costUsd, rate, $budget?.einheiten_je_euro));
    }

    let granularity = $derived($user?.preferences?.cost_granularity ?? "none");
    let kontextAnzeige = $derived(kontextStufe($user?.preferences));

    // Wenig sichtbare Höhe — auf dem iPad im Querformat mit offener Tastatur bleibt rund
    // ein Drittel des Bildschirms. Dann verdichtet sich der Eingabebereich, damit die
    // Antwort lesbar bleibt (0.15.1, `$lib/chat_eingabe.js`).
    let kompakt = $derived(istKompakt($sichtbareHoehe));
    let enterModusWert = $derived(enterModus($user?.preferences));

    // Formel-Dialog (0.38): Formel an der Cursorstelle einsetzen oder die dortige ändern.
    let formel = $state(null); // { bereich, start, abgesetzt } solange der Dialog offen ist

    function formelOeffnen() {
        const von = textarea?.selectionStart ?? input.length;
        const bis = textarea?.selectionEnd ?? von;
        const vorhanden = formelAmCursor(input, von);
        if (vorhanden && bis <= vorhanden.ende) {
            formel = { bereich: vorhanden, start: vorhanden.tex, abgesetzt: vorhanden.abgesetzt };
        } else {
            // Eine Auswahl wird zum Startwert (etwa getipptes `x^2`) und dann ersetzt.
            formel = { bereich: { start: von, ende: bis }, start: input.slice(von, bis), abgesetzt: false };
        }
    }

    async function formelUebernehmen(tex) {
        const { text, cursor } = formelEinsetzen(input, formel.bereich, tex, formel.abgesetzt);
        input = text;
        formel = null;
        await tick();
        adjustTextareaHeight();
        textarea?.focus();
        textarea?.setSelectionRange(cursor, cursor);
    }

    function adjustTextareaHeight() {
        if (!textarea) return;
        // Direktes DOM-Reset nötig: reaktiver State-Update ist async,
        // scrollHeight würde sonst noch die alte Höhe liefern.
        textarea.rows = 1;
        const rows = Math.min(Math.ceil(textarea.scrollHeight / 24), zeilenMax(kompakt));
        textarea.rows = rows;
        textAreaRows = rows;
    }

    // Geht die Tastatur auf oder zu, gilt eine andere Höchstzahl an Zeilen.
    $effect(() => {
        void kompakt;
        adjustTextareaHeight();
    });

    import { updateConversationTitle } from "$lib/stores/conversations.js";
    import { beginnen as phaseBeginnen, weiter as phaseWeiter } from "$lib/chat_phase.js";
    async function loadModels() {
        modelsLoading = true;
        modelsError = null;

        try {
            const data = await getModels();
            availableModels = data.models ?? [];

            const savedModel = sessionStorage.getItem(MODEL_STORAGE_KEY);

            // Vorliebe der Lehrkraft vor der Wahl in diesem Tab (0.51, AV F4) — für neue Chats;
            // eine geladene Konversation stellt den Wähler danach auf ihr Modell.
            selectedModelId = startModellFrei({
                vorlieben: $user?.preferences,
                verfuegbar: availableModels,
                gespeichert: savedModel,
                vorgabe: data.default_model,
            });

            if (selectedModelId) {
                sessionStorage.setItem(MODEL_STORAGE_KEY, selectedModelId);
            }
        } catch (err) {
            availableModels = [];
            modelsError =
                err?.message ?? "Modelle konnten nicht geladen werden.";
            selectedModelId = sessionStorage.getItem(MODEL_STORAGE_KEY) ?? "";
        } finally {
            modelsLoading = false;
        }
    }

    function handleModelChange() {
        if (selectedModelId) {
            sessionStorage.setItem(MODEL_STORAGE_KEY, selectedModelId);
        } else {
            sessionStorage.removeItem(MODEL_STORAGE_KEY);
        }
    }

    function handleUploadClick() {
        fileInput?.click();
    }

    async function handleFilesSelected(event) {
        const files = Array.from(event.target.files ?? []);
        event.target.value = ""; // Reset, damit dieselbe Datei erneut wählbar ist

        const remaining = MAX_FILES - attachments.length;
        if (remaining <= 0) return;

        for (const file of files.slice(0, remaining)) {
            // Client-seitige Validierung
            const ext = "." + file.name.split(".").pop().toLowerCase();
            if (!ACCEPTED_EXTENSIONS.includes(ext)) {
                const id = crypto.randomUUID();
                attachments = [
                    ...attachments,
                    {
                        id,
                        filename: file.name,
                        status: "error",
                        result: null,
                        error: `Format '${ext}' wird nicht unterstützt.`,
                    },
                ];
                continue;
            }
            if (file.size > MAX_BYTES) {
                const id = crypto.randomUUID();
                attachments = [
                    ...attachments,
                    {
                        id,
                        filename: file.name,
                        status: "error",
                        result: null,
                        error: `Datei zu groß (max. 10 MB).`,
                    },
                ];
                continue;
            }

            const id = crypto.randomUUID();
            attachments = [
                ...attachments,
                {
                    id,
                    filename: file.name,
                    status: "uploading",
                    result: null,
                    error: null,
                },
            ];

            uploadFile(file)
                .then((result) => {
                    attachments = attachments.map((a) =>
                        a.id === id ? { ...a, status: "ready", result } : a,
                    );
                })
                .catch((err) => {
                    attachments = attachments.map((a) =>
                        a.id === id
                            ? { ...a, status: "error", error: err.message }
                            : a,
                    );
                });
        }
    }

    function removeAttachment(id) {
        attachments = attachments.filter((a) => a.id !== id);
    }

    function buildUserContent(text, uploads) {
        // Nur Anhänge mit tatsächlichem Inhalt einbauen (history-Chips haben keinen)
        const hasContent = uploads.some(
            (u) =>
                (u.result?.type === "text" && u.result.content != null) ||
                (u.result?.type === "image" && u.result.data != null),
        );
        if (!hasContent) return text;

        const parts = [];
        for (const { filename, result } of uploads) {
            if (result?.type === "text" && result.content != null) {
                parts.push({
                    type: "text",
                    text: `[${filename}]\n${result.content}`,
                });
            } else if (result?.type === "image" && result.data != null) {
                parts.push({
                    type: "image_url",
                    image_url: {
                        url: `data:${result.mime_type};base64,${result.data}`,
                    },
                });
            }
        }
        if (text) parts.push({ type: "text", text });
        return parts;
    }

    async function handleSubmit() {
        // 3-4: Hinweis beim Senden löschen
        assistantSwitchHint = null;

        const readyAttachments = attachments.filter(
            (a) => a.status === "ready",
        );
        if ((!input.trim() && readyAttachments.length === 0) || isStreaming)
            return;
        if (attachments.some((a) => a.status === "uploading")) return;
        if (piiChecking) return;

        const userMessage = input.trim();

        // PII-Eingabe-Gate (Phase 14): nur getippten Text lokal prüfen, bevor
        // gesendet wird. Anhänge sind nicht Teil der Prüfung — Schwerpunkt ist das
        // unbeabsichtigte Tippen personenbezogener Daten. Fail-open in scanForPii.
        if (shouldScanForPii({ text: userMessage, suppressed: piiWarningSuppressed })) {
            piiChecking = true;
            let spans;
            try {
                spans = await scanForPii(userMessage);
            } finally {
                piiChecking = false;
            }
            if (spans.length > 0) {
                piiText = userMessage;
                piiSpans = spans;
                piiDialogOpen = true;
                return; // Senden pausiert bis zur Bestätigung im Dialog
            }
        }

        performSend();
    }

    // Dialog: „Bearbeiten" — Senden abbrechen, Eingabe bleibt erhalten.
    function handlePiiEdit() {
        piiDialogOpen = false;
        piiSpans = [];
        piiText = "";
        textarea?.focus();
    }

    // Dialog: „Trotzdem senden" — optional für diese Konversation stumm schalten.
    function handlePiiSendAnyway(suppress) {
        piiDialogOpen = false;
        piiSpans = [];
        piiText = "";
        if (suppress) piiWarningSuppressed = true;
        performSend();
    }

    async function performSend() {
        // Neu: auch senden, wenn nur Anhänge vorhanden (kein Text nötig)
        const readyAttachments = attachments.filter(
            (a) => a.status === "ready",
        );
        if ((!input.trim() && readyAttachments.length === 0) || isStreaming)
            return;
        // Neu: Senden blockieren, solange noch Uploads laufen
        if (attachments.some((a) => a.status === "uploading")) return;

        const userMessage = input.trim();
        input = "";
        adjustTextareaHeight();

        // Bearbeiten (0.19): die alte Nachricht und alles danach fallen weg — auch aus dem
        // Verlauf, der ans Modell geht. Das Backend blendet beide aus (`ersetzt_letzte`).
        const ersetztLetzte = bearbeitung !== null && bearbeitung === letzteEigeneIndex(messages);
        if (ersetztLetzte) messages = messages.slice(0, bearbeitung);
        bearbeitung = null;

        // Neu: Anhänge snapshotten und sofort leeren
        const snapshotAttachments = readyAttachments.map((a) => ({
            filename: a.filename,
            result: a.result,
        }));
        attachments = [];

        // Neu: message-Objekt mit Attachment-Metadaten für Anzeige
        messages = [
            ...messages,
            mitSchluessel({
                role: "user",
                content: userMessage,
                uploadedAttachments: snapshotAttachments,
            }),
        ];

        // Assistent-Placeholder
        let assistantIndex = messages.length;
        messages = [...messages, mitSchluessel({ role: "assistant", content: "" })];

        isStreaming = true;
        phase = phaseBeginnen(Date.now());
        abbruch = new AbortController();
        const signal = abbruch.signal;
        const meineNummer = ++streamNummer;
        const assistentBeenden = beendenBeimSenden;
        beendenBeimSenden = false;

        try {
            // Neu: Content je User-Nachricht aufbauen
            const apiMessages = messages
                .slice(0, assistantIndex)
                .filter((m) => m.role === "user" || m.role === "assistant")
                .map((m) => ({
                    role: m.role,
                    content:
                        m.role === "user"
                            ? buildUserContent(
                                  m.content,
                                  m.uploadedAttachments ?? [],
                              )
                            : m.content,
                }));
            // Anhang-Metadaten nur für die aktuelle (letzte) Nachricht mitsenden
            const currentMsg = messages[assistantIndex - 1];
            if (
                currentMsg?.role === "user" &&
                currentMsg.uploadedAttachments?.length > 0
            ) {
                apiMessages[apiMessages.length - 1].attachments =
                    currentMsg.uploadedAttachments.map((a) => ({
                        name: a.filename,
                        type: a.result.type,
                    }));
            }
            // 3-3: assistant_id und model_id immer mitsenden
            // Mit Assistent wählen nur Lehrkräfte (0.51, AV); „Assistent beenden“ ist freier Chat.
            const modelId = zuSendendesModell({
                mitAssistent: !!(selectedAssistant || conversationAssistant) && !assistentBeenden,
                istLehrkraft,
                frei: selectedModelId,
                imAssistenten: assistentenModell,
            });
            const assistantId = selectedAssistant?.id ?? null;

            for await (const item of streamChat(
                apiMessages,
                conversationId,
                modelId,
                assistantId,
                false, // isTest
                pendingSubjectId, // subjectId
                pendingGroupId, // groupId
                pendingStundeId, // stundeId
                {
                    signal, ersetztLetzte, assistentBeenden,
                    produktIds: conversationId ? [] : pendingProdukte.map((p) => p.artifact_id),
                    curriculumId: conversationId ? null : pendingCurriculumId,
                    kontextIds: conversationId ? [] : pendingContextNodes.map((n) => n.node_id),
                },
            )) {
                if (meineNummer === streamNummer) phase = phaseWeiter(phase, item, Date.now());
                // Phase (BG): nur für die Anzeige, kein Text
                if (item.type === "phase") continue;
                // Start-Event mit conversationId
                if (item.type === "start") {
                    const wasNewConversation = conversationId == null;
                    conversationId = item.conversationId;
                    // Auch im Store, nicht nur lokal: Von einer **neu entstandenen**
                    // Konversation erfuhren die Stores bisher erst beim nächsten
                    // Seitenaufbau — Fach und Gruppe werden unten ja schon gesetzt,
                    // die ID fehlte. Daran hängen das Konversationsmenü im Kopf und
                    // der Chat-Anhang einer Rückmeldung.
                    activeConversationId.set(item.conversationId);
                    currentConversationModel = selectedAssistant
                        ? selectedAssistant.name
                        : selectedModelId || currentConversationModel;
                    // Das wirksame Modell zeigt der Wähler im Assistenten-Chat (0.51).
                    if ((selectedAssistant || conversationAssistant) && item.model) {
                        assistentenModell = item.model;
                    }

                    // Trenner bei Modell- oder Assistent-Wechsel
                    if (
                        !wasNewConversation &&
                        (item.model || item.assistantId != null)
                    ) {
                        const prev = lastAssistantMessage(
                            messages.slice(0, assistantIndex),
                        );
                        const weitergeleitetVon = weitergeleitetAus(item.model, item.gewaehlt);
                        const modelChanged = modellGewechselt(prev, {
                            model: item.model,
                            weitergeleitetVon,
                        });
                        const assistantChanged =
                            prev &&
                            item.assistantId != null &&
                            item.assistantId !== prev.assistantId;
                        if (modelChanged || assistantChanged) {
                            const separator = mitSchluessel({
                                role: "change",
                                model: item.gewaehlt || item.model,
                                assistantId: item.assistantId,
                                assistantName:
                                    selectedAssistant?.name ??
                                    conversationAssistant?.name ??
                                    null,
                            });
                            messages = [
                                ...messages.slice(0, assistantIndex),
                                separator,
                                ...messages.slice(assistantIndex),
                            ];
                            assistantIndex += 1;
                        }
                    }

                    // Modell/Assistent an den Streaming-Placeholder heften
                    messages[assistantIndex] = {
                        ...messages[assistantIndex],
                        model: item.model,
                        weitergeleitetVon: weitergeleitetAus(item.model, item.gewaehlt),
                        assistantId: item.assistantId,
                    };
                    messages = messages;

                    // Assistenten-Referenz für laufende Konversation speichern — auch nach
                    // „Assistent beenden“ (C2): dann ohne Assistenten.
                    if (selectedAssistant || assistentBeenden) {
                        conversationAssistant = selectedAssistant;
                        activeConversationAssistantId.set(selectedAssistant?.id ?? null);
                    }
                    if (selectedAssistant) {
                        // subject_id aus Assistent übernehmen; group_id bleibt null
                        activeConversationSubjectId.set(
                            selectedAssistant.subject_id ?? null,
                        );
                        activeConversationGroupId.set(null);
                    }
                    // Pending-Kontext in aktive Stores übernehmen (neue Konversation)
                    if (
                        wasNewConversation &&
                        (pendingSubjectId || pendingGroupId)
                    ) {
                        activeConversationSubjectId.set(pendingSubjectId);
                        activeConversationGroupId.set(pendingGroupId);
                        pendingSubjectId = null;
                        pendingGroupId = null;
                    }
                    if (wasNewConversation) {
                        pendingStundeId = null;
                        pendingCurriculumId = null;
                    }
                    // Sidebar-Zähler aktualisieren für neue Konversation
                    if (wasNewConversation) {
                        refreshConversationCounts();
                    }
                    // Produkte hängen schon serverseitig an (`produkt_ids`).
                    if (wasNewConversation && pendingProdukte.length > 0) {
                        produkteImChat = pendingProdukte;
                        pendingProdukte = [];
                    }
                    // Gepufferte Bausteine hat der Server mit der ersten Nachricht angeheftet
                    // (`kontext_node_ids`, 0.41) — vorher geschah das erst hier, nach dem
                    // Kontextaufbau, und die erste Antwort sah sie nicht.
                    if (wasNewConversation && pendingContextNodes.length > 0) {
                        contextNodes = pendingContextNodes;
                        pendingContextNodes = [];
                    }
                    continue;
                }
                // Stundenbezug und Gruppe, von einem Werkzeug gesetzt (`waehle_stunde`, 0.15) —
                // sonst stimmte die Fachanzeige über dem Eingabefeld erst nach dem Neuladen.
                if (item.type === "bezug") {
                    activeConversationGroupId.set(item.groupId);
                    activeConversationSubjectId.set(item.subjectId);
                    activeConversationStunde.set(item.stunde ?? null);
                    activeConversationCurriculum.set(item.curriculum ?? null);
                    continue;
                }
                // Titel-Event
                if (item.type === "title") {
                    updateConversationTitle(conversationId, item.title);
                    pageTitle.set(item.title);
                    continue;
                }
                // Krisen-Hilfe-Banner (ADR-008): an die **auslösende** Nachricht
                // heften, nicht an die Antwort.
                //
                // Zwei Gründe. Erstens Sichtbarkeit: Eine lange Modellantwort schob
                // das Banner unter den Rand, man musste erst scrollen. Zweitens
                // Übereinstimmung: Beim Neuladen baut das Backend es aus dem Flag
                // wieder auf, und das zeigt auf die Nutzer-Nachricht. Hinge es live
                // woanders, sprängen die Banner beim Neuladen um.
                if (item.type === "crisis") {
                    const ausloeser = assistantIndex - 1;
                    if (ausloeser >= 0 && messages[ausloeser]?.role === "user") {
                        messages[ausloeser] = {
                            ...messages[ausloeser],
                            crisis: item.crisis,
                        };
                        messages = messages;
                    }
                    continue;
                }
                // Generiertes Bild (Phase 16): Referenz an die Assistenten-Nachricht heften
                // (Anzeige folgt in Schritt 6 in der MessageBubble).
                // Nachrichten-ID (kommt unmittelbar vor [DONE]): belegt später die
                // Herkunft eines aus dieser Antwort gespeicherten Diagramms/Dokuments.
                if (item.type === "message" && item.message_id) {
                    messages[assistantIndex] = {
                        ...messages[assistantIndex],
                        id: item.message_id,
                        // Der Betrag steht beim Streamende nicht fest — er wird
                        // im Hintergrund nachgetragen. Ohne diesen Zustand sähe
                        // die Blase aus, als hätte die Antwort nichts gekostet.
                        cost_status: "ausstehend",
                    };
                    messages = messages;
                    kostenNachschlagen(conversationId);
                    // C2: Die Antwort ist fertig — Eingabe frei, auch wenn der Strom noch auf
                    // einen Assistenten-Vorschlag wartet.
                    if (meineNummer === streamNummer) {
                        isStreaming = false;
                        abbruch = null;
                    }
                    continue;
                }
                // Assistenten-Vorschlag (C2) — nur an den jüngsten Strom; schrieb die
                // Schüler:in schon weiter, verfällt er.
                if (item.type === "vorschlag") {
                    if (meineNummer === streamNummer && item.optionen.length) {
                        messages[assistantIndex] = {
                            ...messages[assistantIndex],
                            vorschlag: item.optionen,
                        };
                        messages = messages;
                    }
                    continue;
                }
                if (item.type === "modell_hinweis") {
                    modellHinweis = item.detail;
                    if (item.modell) assistentenModell = item.modell;
                    continue;
                }
                // Bausteine der Antwort (0.14) — kommen nach dem Speichern, wie
                // `message.kontext` beim Neuladen.
                if (item.type === "kontext") {
                    messages[assistantIndex] = {
                        ...messages[assistantIndex],
                        kontext: item.bausteine,
                    };
                    messages = messages;
                    continue;
                }
                if (item.type === "image") {
                    messages[assistantIndex] = {
                        ...messages[assistantIndex],
                        images: [
                            ...(messages[assistantIndex].images ?? []),
                            {
                                image_id: item.image_id,
                                size: item.size,
                                bildart: item.bildart,
                                provider_model: item.provider_model,
                                prompt: item.prompt,
                            },
                        ],
                    };
                    messages = messages;
                    continue;
                }
                // Token von Assistant
                messages[assistantIndex] = {
                    ...messages[assistantIndex],
                    content: messages[assistantIndex].content + item,
                };
                messages = messages;
            }
        } catch (err) {
            if (err instanceof ApiError && err.status === 401) {
                await goto("/");
                return;
            }
            // Stopp-Knopf (0.19): kein Fehler. Was bis hierher kam, bleibt stehen; das
            // Backend speichert es als abgebrochen.
            if (istAbbruch(err, signal)) {
                if (messages[assistantIndex]) {
                    messages[assistantIndex] = { ...messages[assistantIndex], abgebrochen: true };
                    messages = messages;
                }
                return;
            }

            // Leeren Assistent-Platzhalter entfernen, falls kein Token ankam.
            //
            // Die frühere Ausnahme („behalten, wenn ein Krisen-Banner daran hängt")
            // ist entfallen: Das Banner hängt seit 09/2026 an der auslösenden
            // Nutzer-Nachricht, nicht an der Antwort. Sie stehen zu lassen hieße,
            // eine leere Blase gegen ein Banner zu verteidigen, das woanders sitzt.
            if (messages[assistantIndex]?.content === "") {
                messages = [
                    ...messages.slice(0, assistantIndex),
                    ...messages.slice(assistantIndex + 1),
                ];
            }

            messages = [
                ...messages,
                mitSchluessel({ role: "error", content: chatFehlertext(err) }),
            ];
        } finally {
            if (meineNummer === streamNummer) {
                isStreaming = false;
                abbruch = null;
                phase = null;
            }
            // Konversationen in Sidebar neu laden
            triggerSidebarRefresh();
            refreshBudget(); // neu: Budget-Store aktualisieren
        }
    }

    function handleKeydown(e) {
        // @-Dropdown Navigation
        if (mentionOpen) {
            if (e.key === "ArrowDown") {
                e.preventDefault();
                mentionSelectedIndex = Math.min(
                    mentionSelectedIndex + 1,
                    mentionListe.length - 1,
                );
                return;
            }
            if (e.key === "ArrowUp") {
                e.preventDefault();
                mentionSelectedIndex = Math.max(mentionSelectedIndex - 1, 0);
                return;
            }
            if (e.key === "Enter" || e.key === "Tab") {
                if (mentionListe.length > 0) {
                    e.preventDefault();
                    waehleEintrag(mentionListe[mentionSelectedIndex]);
                    return;
                }
            }
            if (e.key === "Escape") {
                mentionOpen = false;
                return;
            }
        }

        // Ob Enter sendet, entscheidet die Einstellung — auf Touch-Geräten macht Enter
        // sonst eine neue Zeile (0.15.1). Strg/⌘+Enter sendet immer.
        const aktion = tastenAktion(e, {
            modus: enterModusWert,
            beruehrung: $grobZeiger,
        });
        if (aktion === "senden") {
            e.preventDefault();
            if (subjectPickerOpen || pickerOpen || mentionOpen) return;
            handleSubmit();
        } else if (
            e.key === "Enter" &&
            !e.shiftKey &&
            (subjectPickerOpen || pickerOpen || mentionOpen)
        ) {
            // Enter wählt dort aus — keine neue Zeile im Textfeld.
            e.preventDefault();
        }
    }

    function handleInput(e) {
        adjustTextareaHeight();
        // /-Shortcut für Assistenten-Auswahl
        // e.target.value statt input: bind:value aktualisiert input erst nach dem Handler
        if (e.target.value === "/" && angezeigteAssistenten.length > 0) {
            input = "";
            pickerOpen = true;
            return;
        }
        // #-Shortcut für Fach-Zuweisung
        if (e.target.value === "#" && hasFachItems) {
            input = "";
            subjectPickerOpen = true;
            return;
        }

        // @-Trigger: suche @ links vom Cursor. ⚠️ `e.target.value`, nicht `input` —
        // aus demselben Grund wie oben. Mit dem gebundenen `input` hinkte die Anfrage
        // dem Getippten um ein Zeichen hinterher, und `selectionStart` (aktuell) zeigte
        // in einen veralteten Text.
        const cursorPos = e.target.selectionStart ?? e.target.value.length;
        const anfrage = mentionAnfrage(e.target.value.slice(0, cursorPos));
        if (anfrage !== null) {
            mentionQuery = anfrage;
            mentionOpen = true;
            mentionSelectedIndex = 0;
            clearTimeout(mentionDebounceTimer);
            mentionDebounceTimer = setTimeout(
                () => fetchMentionResults(mentionQuery),
                200,
            );
        } else {
            mentionOpen = false;
            mentionResults = [];
            mentionProdukte = [];
        }
    }

    // Laufende Nummer gegen überholende Antworten: Bei mehrwortigen Anfragen tippt man
    // schnell, und eine langsamere frühere Antwort dürfte die neuere nicht überschreiben.
    let mentionLauf = 0;

    async function fetchMentionResults(q) {
        const lauf = ++mentionLauf;
        try {
            // Namensnachschlag: nur die Identifikation. Die thematische Auswahl kostete
            // je Tastendruck einen Embedding-Netzaufruf für Treffer, die hier weder
            // gezeigt noch gewollt sind.
            // Dazu die eigenen Produkte (0.41, Schritt 10) — nicht in der Vorschau.
            const [umschlag, produkte] = await Promise.all([
                searchContextNodes(q, conversationId, {
                    identification_only: true,
                    conversation_subject_id: activeSubjectId,
                }).catch(() => null),
                inVorschau ? [] : getAnhaengbareProdukte(q, 5).catch(() => []),
            ]);
            if (lauf !== mentionLauf) return;
            mentionResults = (umschlag?.identifikation?.treffer ?? []).slice(0, 8);
            mentionProdukte = produkte ?? [];
        } catch {
            if (lauf !== mentionLauf) return;
            mentionResults = [];
            mentionProdukte = [];
        }
        // Abbruchregel: Ohne Treffer schließt das Dropdown. Nicht nur der Optik wegen —
        // solange `mentionOpen` gilt, fängt `handleKeydown` die Eingabetaste ab; ein
        // offenes, leeres Dropdown ließe die Nachricht nicht mehr abschicken.
        if (mentionListe.length === 0) mentionOpen = false;
    }

    function waehleEintrag(eintrag) {
        if (!eintrag) return;
        if (eintrag.art === "produkt") selectProdukt(eintrag.produkt);
        else selectMention(eintrag.node);
    }

    function mentionSchliessen() {
        mentionOpen = false;
        mentionResults = [];
        mentionProdukte = [];
        // @-Fragment im Eingabefeld entfernen — mit derselben Regel, die es erkannt hat.
        const cursorPos = textarea?.selectionStart ?? input.length;
        const replaced = ohneMentionFragment(input.slice(0, cursorPos));
        input = replaced + input.slice(cursorPos);
    }

    async function selectProdukt(produkt) {
        mentionSchliessen();
        if (conversationId) {
            try {
                const angehaengt = await addChatProdukt(conversationId, produkt.artifact_id);
                produkteImChat = mitProdukt(produkteImChat, angehaengt);
            } catch (err) {
                console.error("Produkt konnte nicht angehängt werden:", err);
            }
        } else {
            pendingProdukte = mitProdukt(pendingProdukte, produkt);
        }
        textarea?.focus();
    }

    async function selectMention(node) {
        mentionSchliessen();

        // Knoten zum Kontext hinzufügen. Der Ergebnisumschlag führt `node_id`, die
        // frühere Auflistung führte `id` — hier hängt die richtige Kennung dran.
        if (conversationId) {
            try {
                const added = await addChatContextNode(conversationId, node.node_id);
                if (!contextNodes.some((n) => n.node_id === added.node_id)) {
                    contextNodes = [...contextNodes, added];
                }
            } catch (err) {
                console.error(
                    "Kontext-Knoten konnte nicht hinzugefügt werden:",
                    err,
                );
            }
        } else {
            // Neue Konversation: puffern — nach erstem Send wird conversationId bekannt
            const alreadyPending = pendingContextNodes.some(
                (n) => n.node_id === node.node_id,
            );
            if (!alreadyPending) {
                pendingContextNodes = [
                    ...pendingContextNodes,
                    {
                        node_id: node.node_id,
                        category: node.category,
                        title: node.title,
                        content_type: node.content_type,
                        added_at: new Date().toISOString(),
                    },
                ];
            }
        }

        textarea?.focus();
    }

    function handleTextareaBlur() {
        setTimeout(() => {
            mentionOpen = false;
        }, 100);
    }

    async function handleLookupRequest() {
        const query = input.trim();
        if (!query) return;
        try {
            // `activeSubjectId` statt nur der Konversations-ID: Wer einen **neuen** Chat
            // per `#` einem Fach zuordnet, hat noch keine Konversation — die entsteht
            // erst beim ersten Senden. Ohne die Angabe wäre die Zuordnung für die Suche
            // unsichtbar und „nennen" lieferte Operatoren quer durch alle Fächer.
            const umschlag = await searchContextNodes(query, conversationId, {
                conversation_subject_id: activeSubjectId,
            });
            suggestionQuery = query;
            pendingSuggestions = umschlag;
        } catch (err) {
            console.error("Kontext-Suche fehlgeschlagen:", err);
        }
    }

    // Picker-Callbacks
    function handleAssistantSelect(assistant) {
        // Hinweis nur bei laufender Konversation und tatsächlichem Wechsel
        if (conversationId && assistant.id !== conversationAssistant?.id) {
            assistantSwitchHint = `Assistent gewechselt zu „${assistant.name}“. Der bisherige Chatverlauf bleibt im Kontext sichtbar.`;
        }
        selectedAssistant = assistant;
        // Neuer Assistent: wieder „wie der Assistent“ (0.51) — eine Wahl gilt je Konversation.
        // In einem neuen Chat setzt der Effekt unten den Startwert (Vorliebe bei Planung).
        if (conversationId && assistant.id !== conversationAssistant?.id) assistentenModell = "";
        pickerOpen = false;
        textarea?.focus();
    }

    function handlePickerClose() {
        pickerOpen = false;
        textarea?.focus();
    }

    // Subject-Picker-Callbacks
    async function handleSubjectSelect(item) {
        subjectPickerOpen = false;
        textarea?.focus();

        if (conversationId) {
            // Bestehende Konversation: sofort patchen (item == null → Kontext entfernen)
            const newSubjectId =
                item == null
                    ? null
                    : item.type === "subject"
                      ? item.id
                      : (item.subjectId ?? null);
            const newGroupId =
                item == null ? null : item.type === "group" ? item.id : null;
            try {
                const result = await patchConversationContext(
                    conversationId,
                    newSubjectId,
                    newGroupId,
                );
                activeConversationSubjectId.set(result.subject_id);
                activeConversationGroupId.set(result.group_id);
                // Wer die Gruppe wechselt oder entfernt, verliert den Stundenbezug (Backend).
                if (result.group_id !== $activeConversationStunde?.group_id) {
                    activeConversationStunde.set(null);
                }
            } catch (err) {
                console.error("Fehler beim Fach-Zuweisen:", err);
            }
        } else {
            // Neue Konversation: pending speichern (null → Kontext entfernen). Ein anderer
            // Kontext passt nicht mehr zur Stunde — der Bezug fällt weg, wie beim Server
            // (`PATCH /conversations`).
            pendingStundeId = null;
            pendingGroupId =
                item == null ? null : item.type === "group" ? item.id : null;
            pendingSubjectId =
                item == null
                    ? null
                    : item.type === "subject"
                      ? item.id
                      : (item.subjectId ?? null);
        }
    }

    function handleSubjectPickerClose() {
        subjectPickerOpen = false;
        textarea?.focus();
    }

    // Laden der Konversation basierend auf URL-Parameter
    async function loadConversation() {
        const id = $page.url.searchParams.get("id");
        conversationError = null;

        // PII-Gate pro Konversation zurücksetzen (Phase 14)
        piiWarningSuppressed = false;
        piiDialogOpen = false;

        if (id) {
            loadingConversation = true;
            try {
                const data = await getConversationMessages(id);
                // Map messages mit model, assistantId, assistantName
                const rawMessages = data.messages.map((m) => ({
                    id: m.id ?? null,
                    role: m.role,
                    content: m.content,
                    cost_usd: m.cost_usd ?? null,
                    cost_status: m.cost_status ?? null,
                    crisis: m.crisis ?? null,
                    uploadedAttachments: m.attachments?.length
                        ? m.attachments.map((a) => ({
                              filename: a.name,
                              result: { type: a.type },
                          }))
                        : undefined,
                    model: m.model ?? null,
                    weitergeleitetVon: m.weitergeleitet_von ?? null,
                    assistantId: m.assistant_id ?? null,
                    assistantName: m.assistant_name ?? null,
                    images: m.images?.length ? m.images : undefined,
                    kontext: m.kontext?.length ? m.kontext : undefined,
                    abgebrochen: m.abgebrochen ?? false,
                    werkzeuge_mit_wirkung: m.werkzeuge_mit_wirkung ?? [],
                    rating: m.rating ?? null,
                }));
                messages = insertSeparators(rawMessages).map(mitSchluessel);
                conversationId = data.id;
                // Daumen an den Antworten (0.31) — der Server kennt Test- und Vorschau-Chats.
                bewertbar = data.bewertbar ?? false;
                currentConversationModel = data.model_used;
                assistentenModell = data.model_used ?? "";
                modellHinweis = null;
                totalCostUsd = data.total_cost_usd ?? null;
                selectedAssistant = null;
                conversationAssistant = data.assistant_name
                    ? { id: data.assistant_id, name: data.assistant_name }
                    : null;
                // 3-1: Selector auf Konversations-Modell vorbelegen
                if (availableModels.some((m) => m.id === data.model_used)) {
                    selectedModelId = data.model_used;
                }
                pageTitle.set(data.title || "");
                activeConversationId.set(data.id);
                activeConversationAssistantId.set(data.assistant_id ?? null);
                activeConversationSubjectId.set(data.subject_id ?? null);
                activeConversationGroupId.set(data.group_id ?? null);
                activeConversationStunde.set(data.stunde ?? null);
                activeConversationCurriculum.set(data.curriculum ?? null);
                // Kontext-Knoten laden
                try {
                    contextNodes = await getChatContextNodes(data.id);
                } catch {
                    contextNodes = [];
                }
                try {
                    produkteImChat = await getChatProdukte(data.id);
                } catch {
                    produkteImChat = [];
                }
                pendingSuggestions = null;
            } catch (err) {
                if (err instanceof ApiError) {
                    conversationError = err.message;
                    // Bei 403 oder 404: Konversation nicht gefunden
                    if (err.status === 403 || err.status === 404) {
                        messages = [];
                        conversationId = null;
                        currentConversationModel = null;
                        pageTitle.set("");
                        activeConversationId.set(null);
                        activeConversationAssistantId.set(null);
                        activeConversationSubjectId.set(null);
                        activeConversationGroupId.set(null);
                        activeConversationStunde.set(null);
                        activeConversationCurriculum.set(null);
                        pendingSuggestions = null;
                    }
                } else {
                    conversationError = "Fehler beim Laden der Konversation";
                    currentConversationModel = null;
                    pageTitle.set("");
                    activeConversationId.set(null);
                    activeConversationAssistantId.set(null);
                    activeConversationSubjectId.set(null);
                    activeConversationGroupId.set(null);
                    activeConversationStunde.set(null);
                    activeConversationCurriculum.set(null);
                }
                pendingSuggestions = null;
            } finally {
                loadingConversation = false;
            }
        } else {
            // Neue Konversation
            messages = [];
            conversationId = null;
            // Ein neuer Chat ist bewertbar — außer in der Vorschau (Plan F6).
            bewertbar = !$user?.vorschau;
            currentConversationModel = null;
            totalCostUsd = null;
            conversationError = null;
            pageTitle.set("");
            activeConversationId.set(null);
            activeConversationAssistantId.set(null);
            activeConversationSubjectId.set(null);
            activeConversationGroupId.set(null);
            activeConversationStunde.set(null);
            activeConversationCurriculum.set(null);
            conversationAssistant = null;
            assistentenModell = "";
            modellHinweis = null;
            // Neuer Chat beginnt mit der Vorliebe (0.51, F4), nicht mit dem Modell des letzten.
            selectedModelId = startModellFrei({
                vorlieben: $user?.preferences,
                verfuegbar: availableModels,
                gespeichert: selectedModelId,
                vorgabe: selectedModelId,
            });
            pickerOpen = false;
            subjectPickerOpen = false;
            pendingSubjectId = null;
            pendingGroupId = null;
            pendingStundeId = null;
            pendingCurriculumId = null;
            contextNodes = [];
            // Bausteine, die von der Suchseite mitgegeben wurden („Neuen Chat damit
            // starten"). Einmalig — `uebernehmen()` verbraucht die Übergabe, sonst
            // tauchten sie beim nächsten neuen Chat ungefragt wieder auf.
            pendingContextNodes = uebernehmen();
            // „Im Chat verwenden“ aus der Werkstatt (0.41, Schritt 10) — ebenso einmalig.
            produkteImChat = [];
            pendingProdukte = inVorschau ? [] : produkteUebernehmen();
            // selectedAssistant nur zurücksetzen, wenn kein assistant_id-Parameter
            if (!$page.url.searchParams.get("assistant_id")) {
                selectedAssistant = null;
            }
        }
    }

    // Reagieren auf URL-Änderungen — **nur** auf sie. ⚠️ Ohne `untrack` zählte alles, was
    // `loadConversation` vor dem ersten `await` liest, als Abhängigkeit: seit 0.51 auch
    // `selectedModelId` und `availableModels` (Start mit der Vorliebe). Jeder Modellwechsel und
    // das Laden der Modelle setzten dann einen neuen Chat zurück — Modell zurück auf die
    // Vorliebe, Gruppe und Fach aus der Adresse weg (Jan, 28.11.2026).
    $effect(() => {
        $page.url;
        untrack(() => loadConversation());
    });

    // Assistenten-ID aus URL-Parameter auswerten
    $effect(() => {
        const paramId = $page.url.searchParams.get("assistant_id");
        if (paramId && availableAssistants.length > 0) {
            const found = availableAssistants.find(
                (a) => String(a.id) === paramId,
            );
            if (found) selectedAssistant = found;
        }
    });

    // Vorbelegung aus der Adresse: Fach und/oder Gruppe für die neue Konversation.
    // ⚠️ **`subject_id` fehlte hier bis zum 27.09.2026** — `pendingSubjectId` gab es,
    // aber kein Parameter füllte es. Wer von der Fachseite kam, chattete ohne Fach und
    // bekam damit eine schlechtere Suche als über den Umweg „Fach von Hand wählen".
    // Was der Link schreibt und was hier gelesen wird, steht in `$lib/chatziel.js`.
    $effect(() => {
        const { subjectId, groupId, stundeId, curriculumId, faehigkeit: genannt } = chatVorgaben($page.url.searchParams);
        if (subjectId !== null && !conversationId) {
            pendingSubjectId = subjectId;
        }
        if (stundeId !== null && !conversationId) {
            pendingStundeId = stundeId;
        }
        if (curriculumId !== null && stundeId === null && !conversationId) {
            pendingCurriculumId = curriculumId;
        }
        if (groupId !== null && !conversationId) {
            pendingGroupId = groupId;
        }
        // Nennt der Einstieg keinen Assistenten, sucht er einen nach Fähigkeit — in der
        // festen Reihenfolge aus F7 (`$lib/assistentenwahl.js`). Bis 0.14 hieß das „der erste
        // mit `planning`", und ein zweiter solcher Assistent machte die Wahl zum Zufall.
        const faehigkeit = einstiegsFaehigkeit({ stundeId, curriculumId, faehigkeit: genannt });
        fehlendeFaehigkeit = null;
        if (
            faehigkeit &&
            !conversationId &&
            !$page.url.searchParams.get("assistant_id") &&
            assistentenGeladen &&
            !selectedAssistant
        ) {
            const [erster] = passendeAssistenten(availableAssistants, faehigkeit, {
                pseudonym: $user?.pseudonym ?? null,
                fachId: subjectId,
            });
            if (erster) selectedAssistant = erster;
            else fehlendeFaehigkeit = faehigkeit;
        }
    });

    // Vorausgefüllter Text aus ?q= (z. B. von der Welcome-Seite)
    $effect(() => {
        const prefillText = $page.url.searchParams.get("q");
        if (prefillText && !conversationId) {
            input = prefillText;
            // Fokus auf das Textarea setzen
            tick().then(() => {
                textarea?.focus();
            });
        }
    });

    // Assistenten laden (parallel zu Modellen)
    async function loadAssistants() {
        try {
            const data = await getAssistants();
            availableAssistants = data.items;
            assistentenGeladen = true;
        } catch {
            // kein hard fail — Assistenten sind optional
        }
    }

    // Stores zurücksetzen beim Verlassen der Seite
    onMount(() => {
        loadModels();
        loadAssistants();
    });

    onDestroy(() => {
        pageTitle.set("");
        activeConversationId.set(null);
        activeConversationAssistantId.set(null);
        activeConversationSubjectId.set(null);
        activeConversationGroupId.set(null);
        activeConversationStunde.set(null);
        activeConversationCurriculum.set(null);
    });

    // Automatisch Konversationen neu laden nach Stream-Ende
    // (wird aus Sidebar aufgerufen via refreshConversations)
    function triggerSidebarRefresh() {
        const limit = $user?.preferences?.sidebar_recent_chats_limit ?? 10;
        refreshConversations(limit);
    }

    // Scroll to bottom when messages change (aber nicht beim initialen Laden)
    $effect(() => {
        messages;
        if (!loadingConversation) {
            requestAnimationFrame(() => {
                if (scrollAnchor) {
                    scrollAnchor.scrollIntoView({
                        behavior: "smooth",
                        block: "end",
                    });
                }
            });
        }
    });
</script>

<div class="h-full flex flex-col">
    <div class="flex-1 overflow-y-auto px-4 py-4">
        {#if loadingConversation}
            <div class="flex items-center justify-center h-full">
                <div
                    class="flex flex-col items-center gap-2 text-light-tx-2 dark:text-dark-tx-2"
                >
                    <Loader2 class="w-6 h-6 animate-spin" />
                    <p>Konversation wird geladen...</p>
                </div>
            </div>
        {:else if conversationError}
            <div class="flex items-center justify-center h-full">
                <div
                    class="flex items-start gap-2 bg-light-re-bg dark:bg-dark-re-bg/20
                            border border-red-200 dark:border-red-900
                            rounded-lg px-4 py-3 text-light-re dark:text-dark-re max-w-md"
                >
                    <AlertCircle class="w-4 h-4 mt-0.5 shrink-0" />
                    <p class="text-sm">{conversationError}</p>
                </div>
            </div>
        {:else if messages.length === 0}
            <div class="flex items-center justify-center h-full">
                <div class="text-center text-light-tx-2 dark:text-dark-tx-2">
                    <p class="text-lg">Womit kann ich helfen?</p>
                    {#if fehlendeFaehigkeit && !selectedAssistant}
                        <div class="mt-4 max-w-md text-left">
                            <WarningBanner
                                message={`Kein Assistent mit der Fähigkeit „${FAEHIGKEIT_NAMEN[fehlendeFaehigkeit]}“ verfügbar — dieser Chat läuft ohne Assistenten und kann ${fehlendeFaehigkeit === "lesson_planning" ? "die Stunde" : "den Plan"} nicht bearbeiten.`}
                            />
                        </div>
                    {/if}
                </div>
            </div>
        {:else}
            <div class="space-y-4 max-w-4xl mx-auto">
                {#each messages as message, i (blasenSchluessel(message, i))}
                    <MessageBubble
                        {message}
                        userPrompt={messages[i - 1]?.role === "user"
                            ? messages[i - 1].content
                            : null}
                        isStreaming={isStreaming && i === messages.length - 1}
                        phase={isStreaming && i === messages.length - 1 ? phase : null}
                        ohneFett={schuelerAssistenten.has(message.assistantId)}
                        {bewertbar}
                        kostenSichtbar={granularity === "message" ||
                            granularity === "both"}
                        kontextStufe={kontextAnzeige}
                        kontextZurueck={conversationId ? `/chat?id=${conversationId}` : null}
                        onBearbeiten={message.role === "user" && bearbeitung === null &&
                            istBearbeitbar(messages, i, { isStreaming, conversationId })
                            ? () => bearbeiten(i)
                            : null}
                        costEur={granularity === "message" ||
                        granularity === "both"
                            ? kostenEinheiten(
                                  message.cost_usd,
                                  $budget?.eur_usd_rate,
                              )
                            : null}
                    />
                    {#if vorschlagSichtbar(messages, i, isStreaming)}
                        <AssistentVorschlag
                            optionen={message.vorschlag}
                            onWaehlen={(o) => vorschlagWaehlen(i, o)}
                            onBleiben={() => vorschlagBleiben(i)}
                        />
                    {/if}
                {/each}
            </div>
        {/if}
        <div bind:this={scrollAnchor} class="h-0"></div>
    </div>

    <div
        class="flex-shrink-0 border-t border-light-ui-3 dark:border-dark-ui-3 px-4 {kompakt
            ? 'pt-2 pb-2'
            : 'pt-3 pb-4'}"
    >
        <div class="max-w-4xl mx-auto space-y-2 relative">
            <!-- AssistantPicker Overlay -->
            {#if pickerOpen}
                <AssistantPicker
                    assistants={angezeigteAssistenten}
                    subjectId={activeSubjectId}
                    onselect={handleAssistantSelect}
                    onclose={handlePickerClose}
                />
            {/if}

            <!-- SubjectPicker Overlay -->
            {#if subjectPickerOpen}
                <SubjectPicker
                    onselect={handleSubjectSelect}
                    onclose={handleSubjectPickerClose}
                />
            {/if}

            {#if formel}
                <FormelDialog
                    start={formel.start}
                    abgesetzt={formel.abgesetzt}
                    onEinfuegen={formelUebernehmen}
                    onClose={() => (formel = null)}
                />
            {/if}

            <!-- PII-Eingabe-Gate (Phase 14) -->
            {#if piiDialogOpen}
                <PiiWarningDialog
                    text={piiText}
                    spans={piiSpans}
                    onedit={handlePiiEdit}
                    onsend={handlePiiSendAnyway}
                />
            {/if}

            <!-- Konversationskosten (verdichtet ausgeblendet) -->
            {#if !kompakt && (granularity === "conversation" || granularity === "both") && totalCostUsd != null}
                <div
                    class="text-xs text-right text-light-tx-2 dark:text-dark-tx-2"
                >
                    Kosten dieses Chats: {kostenEinheiten(
                        totalCostUsd,
                        $budget?.eur_usd_rate,
                    )}
                </div>
            {/if}

            <!-- Über der Eingabe, was für den ganzen Chat gilt (0.49): Assistent (nur bei
                 neuer Konversation mit gewähltem Assistenten) und Fach bzw. Gruppe. -->
            {#if (selectedAssistant && !conversationId && !conversationAssistant) || activeSubjectId || activeGroupId}
                <div class="flex flex-wrap gap-1.5">
                {#if selectedAssistant && !conversationId && !conversationAssistant}
                    {@const chipColor =
                        selectedAssistant.subject_id != null
                            ? ($subjectMap[selectedAssistant.subject_id]?.color ??
                              null)
                            : null}
                    <span
                        class={chipKlasse(chipColor)}
                        style={fachAkzentStil(chipColor)}
                    >
                        <Bot size={CHIP_ICON} class="shrink-0" />
                        {selectedAssistant.name}
                        <button
                            type="button"
                            onclick={() => {
                                selectedAssistant = null;
                            }}
                            class="text-light-tx-2 dark:text-dark-tx-2 hover:text-light-tx dark:hover:text-dark-tx ml-0.5"
                            title="Assistenten entfernen"
                            aria-label="Assistent {selectedAssistant.name} entfernen"
                        >
                            <X class="w-3 h-3" />
                        </button>
                    </span>
                {/if}
                {#if activeSubjectId || activeGroupId}
                    {@const subj = $subjectMap[activeSubjectId]}
                    <div
                        class={chipKlasse(subj?.color)}
                        style={fachAkzentStil(subj?.color)}
                    >
                        <SubjectIcon
                            name={subj?.icon ?? null}
                            color={subj?.color ?? null}
                            size={CHIP_ICON}
                            class="shrink-0"
                        />
                        <span>
                            {#if activeGroupId}
                                <!-- Lehrkraft: die Gruppe; Schüler:in: das Fach,
                                     wie in der Fachauswahl (gruppenmarke.js) -->
                                {chatKontextText(activeGroupId, {
                                    istLehrkraft,
                                    gruppen: $myGroups,
                                    schuelerAuswahl: $studentPickerItems,
                                    fachName: subj?.name ?? null,
                                })}
                            {:else}
                                {subj?.name ?? ""}
                            {/if}
                        </span>
                    </div>
                {/if}
                </div>
            {/if}

            <!-- Hinweis bei Assistentenwechsel -->
            {#if assistantSwitchHint}
                <p
                    class="text-xs text-light-tx-2 dark:text-dark-tx-2 flex items-center gap-1 mb-2"
                >
                    <Info class="w-3.5 h-3.5 shrink-0" />
                    {assistantSwitchHint}
                </p>
            {/if}

            <!-- Kontext-Vorschläge aus LLM-Tool-Call -->
            {#if pendingSuggestions !== null}
                <ContextSuggestions
                    umschlag={pendingSuggestions}
                    frage={suggestionQuery}
                    onconfirm={handleSuggestionsConfirm}
                    ondismiss={handleSuggestionsDismiss}
                />
            {/if}

            <!-- @-Mention Dropdown -->
            {#if mentionOpen && mentionListe.length > 0}
                <div
                    class="absolute bottom-full left-0 right-0 mb-1 z-50
                           bg-light-bg-2 dark:bg-dark-bg-2
                           border border-light-ui-3 dark:border-dark-ui-3
                           rounded-lg shadow-lg overflow-hidden"
                >
                    {#each mentionListe as eintrag, i (eintrag.schluessel)}
                        {#if eintrag.gruppe}
                            <div class="px-3 pt-2 pb-1 text-xs font-medium text-light-tx-2 dark:text-dark-tx-2">
                                {eintrag.gruppe}
                            </div>
                        {/if}
                        <button
                            type="button"
                            class="w-full text-left px-3 py-2 text-sm flex items-center gap-2
                                   {i === mentionSelectedIndex
                                ? 'bg-light-ui dark:bg-dark-ui text-light-tx dark:text-dark-tx'
                                : 'text-light-tx dark:text-dark-tx hover:bg-light-ui dark:hover:bg-dark-ui'}"
                            onmousedown={(e) => {
                                e.preventDefault();
                                waehleEintrag(eintrag);
                            }}
                        >
                            {#if eintrag.art === "produkt"}
                                <Hammer class="w-4 h-4 shrink-0 text-light-tx-2 dark:text-dark-tx-2" />
                                <span class="truncate">{eintrag.produkt.title}</span>
                                <span class="ml-auto shrink-0 text-xs text-light-tx-2 dark:text-dark-tx-2">
                                    {kindLabel(eintrag.produkt.kind)}
                                </span>
                            {:else}
                                <ContextNodeLabel
                                    node={eintrag.node}
                                    fassung={mentionFassungen.get(eintrag.node.node_id)}
                                />
                            {/if}
                        </button>
                    {/each}
                </div>
            {/if}

            {#if bearbeitung !== null}
                <!-- Letzte Nachricht bearbeiten (0.19). Was die alte Antwort bewirkt hat,
                     bleibt — das muss man vor dem Senden wissen (Plan F6). -->
                {@const antwort = messages.slice(bearbeitung + 1).find((m) => m.role === "assistant")}
                <div class="mb-2 space-y-1">
                    <div class="flex items-center gap-2 text-sm text-light-tx-2 dark:text-dark-tx-2">
                        <span>Du bearbeitest deine letzte Nachricht — Senden ersetzt sie samt Antwort.</span>
                        <button class="underline hover:text-light-bl dark:hover:text-dark-bl"
                                onclick={bearbeitenAbbrechen}>Abbrechen</button>
                    </div>
                    {#if wirkungsHinweis(antwort)}
                        <WarningBanner message={wirkungsHinweis(antwort)} />
                    {/if}
                    {#if hatteAnhaenge(messages[bearbeitung])}
                        <InfoBanner message="Die ursprüngliche Nachricht hatte Anhänge. Füg sie bitte neu hinzu, wenn sie wieder dabei sein sollen." />
                    {/if}
                </div>
            {/if}

            <!-- Eingabe-Zeile: Upload + Textarea + Send -->
            <div class="flex gap-2 items-start">
                <input
                    bind:this={fileInput}
                    type="file"
                    multiple
                    accept={ACCEPTED_EXTENSIONS.join(",")}
                    onchange={handleFilesSelected}
                    class="sr-only"
                    aria-hidden="true"
                />
                <!-- Upload-Button -->
                <button
                    type="button"
                    onclick={handleUploadClick}
                    disabled={isStreaming || attachments.length >= MAX_FILES}
                    title={attachments.length >= MAX_FILES
                        ? `Maximal ${MAX_FILES} Anhänge`
                        : "Datei hochladen"}
                    aria-label="Datei hochladen"
                    class="p-2 rounded-lg border border-light-ui-3 dark:border-dark-ui-3
                         text-light-tx-2 dark:text-dark-tx-2
                         hover:bg-light-ui dark:hover:bg-dark-ui
                         disabled:opacity-40 disabled:cursor-not-allowed shrink-0
                         transition-colors"
                >
                    <Paperclip class="w-5 h-5" />
                </button>

                <!-- Textarea -->
                <textarea
                    bind:this={textarea}
                    rows={textAreaRows}
                    onkeydown={handleKeydown}
                    enterkeyhint={enterSendet(enterModusWert, $grobZeiger)
                        ? "send"
                        : "enter"}
                    oninput={handleInput}
                    onblur={handleTextareaBlur}
                    bind:value={input}
                    disabled={isStreaming}
                    placeholder={isStreaming ? "" : "Nachricht eingeben…"}
                    class="flex-1 resize-none rounded-lg border border-light-ui-3 dark:border-dark-ui-3
                           bg-light-bg-2 dark:bg-dark-bg-2 text-light-tx dark:text-dark-tx
                           px-3 py-2
                           disabled:opacity-50 disabled:cursor-not-allowed
                           focus:outline-none focus:ring-2 focus:ring-primary"
                ></textarea>

                <!-- Formel-Knopf (0.38) -->
                <button
                    type="button"
                    onclick={formelOeffnen}
                    disabled={isStreaming}
                    title="Formel einfügen – steht der Cursor in einer Formel, wird sie geändert"
                    aria-label="Formel einfügen"
                    class="p-2 rounded-lg border border-light-ui-3 dark:border-dark-ui-3
                           text-light-tx-2 dark:text-dark-tx-2
                           hover:bg-light-ui dark:hover:bg-dark-ui
                           disabled:opacity-40 disabled:cursor-not-allowed shrink-0
                           transition-colors"
                >
                    <Sigma class="w-5 h-5" />
                </button>

                <!-- Kontext-Lookup-Button -->
                <button
                    type="button"
                    onclick={handleLookupRequest}
                    disabled={isStreaming || !input.trim()}
                    title="Passende Kontextknoten zum eingetippten Text suchen"
                    aria-label="Kontext-Lookup"
                    class="p-2 rounded-lg border border-light-ui-3 dark:border-dark-ui-3
                           text-light-tx-2 dark:text-dark-tx-2
                           hover:bg-light-ui dark:hover:bg-dark-ui
                           disabled:opacity-40 disabled:cursor-not-allowed shrink-0
                           transition-colors"
                >
                    <Search class="w-5 h-5" />
                </button>

                {#if isStreaming}
                <!-- Stopp (0.19): beendet die Antwort; gespeichert wird, was bis dahin kam. -->
                <button
                    onclick={stoppen}
                    title="Antwort stoppen"
                    aria-label="Antwort stoppen"
                    class="p-2 bg-primary dark:bg-primary-dark text-on-fill rounded-lg hover:bg-primary/90 dark:hover:bg-primary-dark/90
                         transition-colors flex items-center justify-center min-w-[44px] shrink-0"
                >
                    <Square class="w-5 h-5" />
                </button>
                {:else}
                <!-- Send-Button -->
                <button
                    onclick={handleSubmit}
                    disabled={isStreaming ||
                        piiChecking ||
                        attachments.some((a) => a.status === "uploading") ||
                        (!input.trim() &&
                            !attachments.some((a) => a.status === "ready"))}
                    class="p-2 bg-primary dark:bg-primary-dark text-on-fill rounded-lg
                         hover:bg-primary/90 dark:hover:bg-primary-dark/90 disabled:opacity-50 disabled:cursor-not-allowed
                         transition-colors flex items-center justify-center min-w-[44px] shrink-0"
                >
                    {#if piiChecking}
                        <Loader2 class="w-5 h-5 animate-spin" />
                    {:else}
                        <Send class="w-5 h-5" />
                    {/if}
                </button>
                {/if}
            </div>
            <!-- Unter der Eingabe, was an der nächsten Nachricht hängt (0.49): Bausteine,
                 Produkte aus der Werkstatt, hochgeladene Dateien. Fach und Assistent gelten
                 für den ganzen Chat und stehen über der Eingabe. -->
            {#if anhangHinweis}
                <div class="mt-2 -mb-2">
                    <InfoBanner
                        title={ANHANG_HINWEIS_TITEL}
                        message={ANHANG_HINWEIS_TEXT}
                        onaction={anhangHinweisAbschalten}
                        actionLabel="Nicht mehr anzeigen"
                    />
                </div>
            {/if}
            <NachrichtenChips
                nodes={displayContextNodes}
                produkte={displayProdukte}
                anhaenge={attachments}
                onremoveNode={handleRemoveContextNode}
                onremoveProdukt={handleRemoveProdukt}
                onremoveAnhang={removeAttachment}
                disabled={isStreaming}
                einklappen={kompakt}
            />
            <!-- Toolbar-Zeile: Modell-Auswahl / Assistenten-Anzeige + Hinweistexte.
                 Verdichtet ausgeblendet: Mit offener Tastatur wählt niemand ein Modell,
                 und jede Zeile hier fehlt der Antwort darüber. -->
            <div
                class="flex flex-wrap items-center gap-x-3 gap-y-1 {kompakt
                    ? 'hidden'
                    : ''}"
            >
                {#if conversationAssistant || selectedAssistant}
                    <!-- Assistenten-Anzeige statt Modell -->
                    <span
                        class="flex items-center gap-1.5 text-xs text-light-bl dark:text-dark-bl shrink-0"
                    >
                        <Bot class="w-3.5 h-3.5" />
                        {selectedAssistant?.name || conversationAssistant?.name}
                        <!-- Kosten und Dokumente (0.27): Die laufende Konversation kennt nur Kennung
                             und Namen; die vollen Angaben stehen in der Assistentenliste. -->
                        <AssistentInfo assistent={assistentFuerInfo} />
                    </span>
                    <!-- Lehrkräfte stellen auch hier um (0.51, AV); bei Fähigkeiten nur ⚙-Modelle. -->
                    {#if assistentenModelle}
                        <ModellWahl
                            id="chat-model-assistent"
                            modelle={assistentenModelle}
                            bind:wert={assistentenModell}
                            disabled={isStreaming || modelsLoading}
                            vorgabe={vorgabeText(aktiverAssistent)}
                            leerText="Kein passendes Modell"
                        />
                    {:else if assistentenModell}
                        <!-- Schüler:innen: das Modell des Assistenten als Angabe, ohne Wahl. -->
                        <span class="text-xs text-light-tx-2 dark:text-dark-tx-2">
                            Modell: {assistentenModell}
                        </span>
                    {/if}
                {:else}
                    <!-- Modell-Auswahl -->
                    <ModellWahl
                        id="chat-model"
                        modelle={availableModels}
                        bind:wert={selectedModelId}
                        disabled={isStreaming || modelsLoading}
                        onchange={handleModelChange}
                        leerText="Nur Assistenten verfügbar"
                    />
                {/if}

                <!-- Modell-Statustexte (Laden / Fehler) -->
                {#if modelsLoading}
                    <span class="text-xs text-light-tx-2 dark:text-dark-tx-2">
                        Modelle werden geladen…
                    </span>
                {:else if modelsError}
                    <span class="text-xs text-light-re dark:text-dark-re"
                        >{modelsError}</span
                    >
                {/if}
            </div>
            {#if modellHinweis}
                <!-- Das bevorzugte Modell griff nicht (0.51, AV Schritt 4). -->
                <WarningBanner message={modellHinweis} />
            {/if}
            <div>
                <!-- Globaler Hinweistext. Die beiden Absätze wiegen NICHT gleich viel:
                     Absatz 1 ist ein Transparenzhinweis und bleibt immer stehen
                     (Entscheidung Jan, 18.09.2026). Die Tastenkürzel-Legende darunter ist
                     reine Bedienhilfe — auf einem schmalen Telefon nahm sie drei bis vier
                     Zeilen, die dem Chatverlauf fehlten, und klappt deshalb unterhalb
                     `sm` hinter den i-Knopf. Ab `sm` steht sie unverändert da — außer
                     verdichtet (wenig sichtbare Höhe, 0.15.1): Dann klappt sie ebenso.

                     Nachgesehen, weil die ursprüngliche Notiz eine Zusage vermutete:
                     WEDER ADR-008 NOCH ADR-009 verlangen diesen Satz. Die Pflicht aus
                     Art. 50 KI-VO („mit einer KI zu sprechen ist erkennbar") ruht laut
                     ADR-009 auf dem Art.-13-Hinweis beim ersten Login, den
                     Assistentennamen und der UI-Gestaltung — nicht hier. Der Satz ist
                     eine freiwillige Zusage. Das macht ihn nicht weniger wert, verschiebt
                     aber, wo Vorsicht nötig ist: Wer Transparenz kürzen will, darf an
                     JENEN Stellen nichts wegnehmen. -->
                <p
                    class="text-xs text-light-tx-2 dark:text-dark-tx-2 flex items-center gap-1.5"
                >
                    <b
                        >KI kann Fehler machen. Ergebnisse immer kritisch
                        prüfen.</b
                    >
                    <button
                        type="button"
                        class="{kompakt
                            ? ''
                            : 'sm:hidden'} shrink-0 rounded hover:text-light-tx dark:hover:text-dark-tx"
                        aria-label="Tastenkürzel anzeigen"
                        aria-expanded={legendeOffen}
                        aria-controls="chat-legende"
                        onclick={() => (legendeOffen = !legendeOffen)}
                    >
                        <Info class="w-4 h-4" />
                    </button>
                </p>
                <p
                    id="chat-legende"
                    class="text-xs text-light-tx-2 dark:text-dark-tx-2 {legendeOffen
                        ? ''
                        : 'hidden'} {kompakt ? '' : 'sm:block'}"
                >
                    {#if angezeigteAssistenten.length > 0}
                        Verwende <code>/</code> um {selectedAssistant ||
                        conversationAssistant
                            ? "den Assistenten zu wechseln"
                            : "Assistenten zu starten"},
                    {/if}
                    <code>@</code> um Kontexte aus dem Speicher zu verknüpfen
                    und <code>#</code> um den Chat einem Fach zuzuordnen.
                </p>
            </div>
        </div>
    </div>
</div>

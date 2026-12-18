const BASE = "/api";

export class ApiError extends Error {
  /**
   * @param {number} status
   * @param {string|object} detail — FastAPI liefert bei manchen Fehlern ein Objekt
   *   statt eines Satzes (z. B. 409 beim Löschen: Grund, Nachricht, Referenzliste).
   *   `message` bleibt in jedem Fall lesbar, das Objekt steht in `detail`.
   */
  constructor(status, detail) {
    const text =
      typeof detail === "string"
        ? detail
        : (detail?.nachricht ?? detail?.detail ?? `Fehler ${status}`);
    super(text);
    this.status = status;
    this.detail = detail;
  }
}

export async function login(username, password) {
  const res = await fetch(`${BASE}/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password }),
    credentials: "include",
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new Error(data.detail ?? "Login fehlgeschlagen");
  }
  const data = await res.json();
  // Nur UI-Anzeige; endet mit Tab-Lebenszyklus (sessionStorage)
  sessionStorage.setItem("display_name", data.display_name ?? username);
}

// Step-up-Re-Authentifizierung (Phase 12): beschreibt den Re-Auth-Weg.
// Step-up wird an genau eine Aktion (approve|deny|read|export) und Ressource (request_id)
// gebunden (Sicherheits-Audit #3) — action + resourceId sind Pflicht.
export async function getStepUpChallenge(returnTo, action, resourceId) {
  const params = new URLSearchParams({
    return_to: returnTo ?? "/welcome",
    action: action ?? "",
    resource_id: resourceId ?? "",
  });
  const res = await fetch(`${BASE}/auth/step-up?${params}`, {
    credentials: "include",
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new ApiError(res.status, data.detail);
  }
  return res.json(); // { mode: "direct" } | { mode: "redirect", redirect_url }
}

// Step-up im direct-Modus (Dev/Test): Passwort-Re-Entry → setzt stepup-Cookie.
export async function stepUpDirect(username, password, action, resourceId) {
  const res = await fetch(`${BASE}/auth/step-up`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password, action, resource_id: resourceId }),
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new ApiError(res.status, data.detail);
  }
  return res.json(); // { ok: true }
}

export async function logout() {
  await fetch(`${BASE}/auth/logout`, {
    method: "POST",
    credentials: "include",
  });
}

// „Kurz neu anmelden" (0.18.3): abmelden und über die Anmeldeseite zurück nach `returnTo`.
// Mit dem Schulkonto geht das ohne Eingabe — die Anmeldeseite leitet gleich weiter.
export async function neuAnmelden(returnTo) {
  await logout();
  window.location.href = `/?return_to=${encodeURIComponent(returnTo)}`;
}

export async function getMe() {
  const res = await fetch(`${BASE}/auth/me`, {
    credentials: "include",
  });
  if (!res.ok) throw new Error("Nicht angemeldet");
  return res.json(); // { pseudonym, roles: string[], grade }
}

export async function getPreferences() {
  const res = await fetch(`${BASE}/preferences`, { credentials: "include" });
  if (!res.ok) return {};
  return res.json();
}

// „Meine Daten“ (0.72, Päckchen BP): alles, was die Plattform zur eigenen Person speichert.
export async function getMeineDaten() {
  const res = await fetch(`${BASE}/datenschutz/meine-daten`, { credentials: "include" });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new ApiError(res.status, data.detail ?? "Übersicht nicht verfügbar");
  }
  return res.json(); // { eigene: [...], spuren: [...], ausserhalb: [...] }
}

// „Alle meine Inhalte löschen“ (0.72, Päckchen BP): Konto und Budget bleiben.
export async function loescheMeineInhalte(bestaetigung) {
  const res = await fetch(`${BASE}/datenschutz/inhalte-loeschen`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ bestaetigung }),
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new ApiError(res.status, data.detail ?? "Löschen fehlgeschlagen");
  }
  return res.json(); // { chats, chats_aufbewahrt, werkstatt, bausteine, assistenten, zugaenge }
}

export async function patchPreferences(updates) {
  const res = await fetch(`${BASE}/preferences`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify(updates),
  });
  // Wirft bei Fehlschlag, statt ihn zu verschlucken: Seit dem WebUntis-Kürzel kann der
  // Server eine Einstellung ablehnen (422 unbekanntes Kürzel, 503 Quelle nicht erreichbar).
  // Stillschweigend zu tun, als sei gespeichert worden, wäre die schlechteste Auskunft.
  // Die beiden bisherigen Aufrufer fangen bereits ab (theme.js, subjectVisibility.js).
  if (!res.ok) {
    const detail = await res
      .json()
      .then((body) => body?.detail)
      .catch(() => null);
    throw new Error(detail || `Einstellung konnte nicht gespeichert werden (${res.status})`);
  }
  return res.json().catch(() => ({}));
}

export async function getCalendarStatus() {
  const res = await fetch(`${BASE}/calendar/status`, { credentials: "include" });
  if (!res.ok) throw new Error(`Kalender-Status nicht abrufbar (${res.status})`);
  return res.json();
}

export async function getSchoolYear() {
  const res = await fetch(`${BASE}/calendar/school-year`, { credentials: "include" });
  if (!res.ok) throw new Error(`Schuljahr nicht abrufbar (${res.status})`);
  return res.json();
}

export async function getCalendarTeachers() {
  // Unterscheidet drei Fälle, die sich sonst alle als „nicht eingerichtet" tarnen und
  // das Feld kommentarlos verschwinden lassen:
  //   nicht zuständig (403)  → Abschnitt ausblenden, richtig so
  //   nicht erreichbar       → Abschnitt zeigen MIT Hinweis, sonst rätselt man
  //   eingerichtet           → normal
  let res;
  try {
    res = await fetch(`${BASE}/calendar/teachers`, { credentials: "include" });
  } catch {
    return {
      configured: false,
      teachers: [],
      error: "Der Server ist nicht erreichbar.",
      allowed: true,
    };
  }
  if (res.status === 401 || res.status === 403) {
    return { configured: false, teachers: [], error: null, allowed: false };
  }
  if (!res.ok) {
    return {
      configured: false,
      teachers: [],
      error: `Die Stundenplanquelle konnte nicht abgefragt werden (${res.status}).`,
      allowed: true,
    };
  }
  return { ...(await res.json()), allowed: true };
}

export async function getRecentConversations(limit = 10, offset = 0) {
  const params = new URLSearchParams({ limit, offset });
  const res = await fetch(`${BASE}/conversations?${params}`, {
    credentials: "include",
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new ApiError(
      res.status,
      data.detail ?? "Fehler beim Laden der Konversationen",
    );
  }
  return res.json();
}

/**
 * Lädt Konversationen mit optionalen Filtern.
 * @param {{ limit?: number, offset?: number, subjectId?: number|null, groupId?: number|null }} opts
 */
export async function getConversations({
  limit = 25,
  offset = 0,
  subjectId = null,
  groupId = null,
  excludeGroups = false,
} = {}) {
  const params = new URLSearchParams({ limit, offset });
  if (subjectId != null) params.set("subject_id", subjectId);
  if (groupId != null) params.set("group_id", groupId);
  if (excludeGroups) params.set("exclude_groups", "true");
  const res = await fetch(`${BASE}/conversations?${params}`, {
    credentials: "include",
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new ApiError(
      res.status,
      data.detail ?? "Fehler beim Laden der Konversationen",
    );
  }
  return res.json(); // { items: ConversationItem[], total: int, limit: int, offset: int }
}

export async function getConversationMessages(conversationId) {
  const res = await fetch(`${BASE}/conversations/${conversationId}/messages`, {
    credentials: "include",
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    if (res.status === 404) {
      throw new ApiError(404, "Konversation nicht gefunden");
    }
    if (res.status === 403) {
      throw new ApiError(403, "Zugriff verweigert");
    }
    throw new ApiError(
      res.status,
      data.detail ?? "Fehler beim Laden der Konversation",
    );
  }
  return res.json();
}

export async function getModels() {
  const res = await fetch(`${BASE}/models`, { credentials: "include" });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new ApiError(
      res.status,
      data.detail ?? "Fehler beim Laden der Modelle",
    );
  }
  return res.json();
}

export async function getBudget() {
  try {
    const res = await fetch(`${BASE}/budget/me`, { credentials: "include" });
    if (!res.ok) return null;
    return res.json();
  } catch {
    return null;
  }
}

/** Eigener Verbrauch aus den eigenen Chats (Päckchen AI, E29): Wochen, Modelle, Assistenten. */
export async function holeVerbrauchStatistik() {
  const res = await fetch(`${BASE}/budget/me/statistik`, { credentials: "include" });
  if (!res.ok) throw new ApiError(res.status, "Die Statistik ist gerade nicht verfügbar.");
  return res.json();
}

/**
 * Hilfe-Abschnitte nach Sinn (Päckchen BN, Schritt 6): `[{ titel, pfad }]`. Eine Einbettung je
 * Anfrage auf dem Systemkonto; die Textsuche läuft davor im Browser.
 */
export async function holeHilfeNachSinn(frage) {
  const res = await fetch(`${BASE}/context/hilfe-suche?q=${encodeURIComponent(frage)}`, {
    credentials: "include",
  });
  if (!res.ok) throw new ApiError(res.status, "Die Suche nach Sinn ist gerade nicht verfügbar.");
  return (await res.json()).treffer ?? [];
}

/**
 * Nachschlag aus dem Schultopf holen (Päckchen AI). Gibt die neue Budget-Auskunft zurück;
 * 409 mit lesbarem Grund, wenn es gerade keinen gibt.
 */
export async function holeNachschlag() {
  const res = await fetch(`${BASE}/budget/me/nachschlag`, {
    method: "POST",
    credentials: "include",
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new ApiError(res.status, data.detail ?? "Der Nachschlag hat nicht geklappt.");
  }
  return res.json();
}

export async function renameConversation(conversationId, title) {
  const res = await fetch(`${BASE}/conversations/${conversationId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ title }),
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new ApiError(res.status, data.detail ?? "Fehler beim Umbenennen");
  }
  return res.json();
}

export async function getMyGroups() {
  const res = await fetch(`${BASE}/groups/me`, { credentials: "include" });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json(); // { items: GroupOut[] }
}

export async function getAllGroups() {
  // Nur für Admins als Fallback wenn getMyGroups() leer zurückkommt
  const res = await fetch(`${BASE}/groups`, { credentials: "include" });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json(); // { items: GroupOut[] }
}

// Ersetzt patchConversationSubject
export async function patchConversationContext(
  conversationId,
  subjectId,
  groupId,
) {
  // Nur die geänderte Seite senden:
  // group_id gesetzt → Backend leitet subject_id ab; wir senden nur group_id
  // nur subject_id → Lehrkraft-Fach-Ebene
  // beides null → Kein Fach (beide explizit senden)
  let body;
  if (groupId !== undefined && groupId !== null) {
    body = { group_id: groupId };
  } else if (subjectId !== undefined && subjectId !== null) {
    body = { subject_id: subjectId };
  } else {
    body = { group_id: null, subject_id: null };
  }
  const res = await fetch(`${BASE}/conversations/${conversationId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new ApiError(
      res.status,
      data.detail ?? "Fehler beim Setzen des Fachs",
    );
  }
  return res.json(); // ConversationItem mit aktualisierten subject_id + group_id
}

export async function getConversationCounts() {
  const res = await fetch(`${BASE}/conversations/counts`, {
    credentials: "include",
  });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json(); // { by_subject: { "1": 3 }, by_group: { "5": 2 } }
}

export async function deleteConversation(conversationId) {
  const res = await fetch(`${BASE}/conversations/${conversationId}`, {
    method: "DELETE",
    credentials: "include",
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new ApiError(res.status, data.detail ?? "Fehler beim Löschen");
  }
}

export async function getAssistants() {
  const res = await fetch(`${BASE}/assistants`, { credentials: "include" });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json(); // { items: AssistantSummary[] }
}

// PII-Scan (Phase 14, Datensparsamkeit): prüft eine Eingabe lokal auf dem
// Schulserver auf Name/Wohnort, bevor sie gesendet wird. Kein Persistieren,
// kein externer Call — nichts verlässt die Schule vor der Bestätigung.
// `signal` erlaubt dem Aufrufer einen Timeout (fail-open in scanForPii).
export async function scanPii(text, { signal } = {}) {
  const res = await fetch(`${BASE}/pii/scan`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ text }),
    signal,
  });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json(); // { spans: [{category, start, end, text}] }
}

export async function* streamChat(
  messages,
  conversationId = null,
  modelId = null,
  assistantId = null,
  isTest = false,
  subjectId = null,
  groupId = null,
  stundeId = null,
  // 0.19: `signal` (Stopp-Knopf, AbortController) und `ersetztLetzte` (die letzte eigene
  // Nachricht samt Antwort wird durch diese ersetzt).
  // C2 (0.24): `assistentBeenden` — zurück zum Standard-Chat in derselben Konversation.
  // 0.41: `produktIds` — Produkte aus der Werkstatt, nur beim Anlegen (erste Antwort sieht sie).
  // 0.41: `kontextIds` — gepufferte Bausteine, ebenso nur beim Anlegen.
  // 0.46: `curriculumId` — Curriculumbezug (Curriculum-Assistent), nur beim Anlegen.
  { signal = null, ersetztLetzte = false, assistentBeenden = false, produktIds = [], kontextIds = [],
    curriculumId = null } = {},
) {
  let res;
  try {
    const body = { messages, conversation_id: conversationId };
    if (ersetztLetzte) body.ersetzt_letzte = true;
    if (assistentBeenden) body.assistent_beenden = true;
    if (modelId) body.model_id = modelId;
    if (assistantId) body.assistant_id = assistantId;
    if (isTest) body.is_test = true;
    // Nur für neue Konversationen (conversationId == null) mitgeben
    if (!conversationId) {
      if (subjectId != null) body.subject_id = subjectId;
      if (groupId != null) body.group_id = groupId;
      if (stundeId != null) body.stunde_node_id = stundeId;
      if (curriculumId != null) body.curriculum_node_id = curriculumId;
      if (produktIds.length) body.produkt_ids = produktIds;
      if (kontextIds.length) body.kontext_node_ids = kontextIds;
    }
    res = await fetch(`${BASE}/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      credentials: "include",
      body: JSON.stringify(body),
      signal: signal ?? undefined,
    });
  } catch (err) {
    // Gewollt abgebrochen — kein Verbindungsfehler; die Chatseite unterscheidet das.
    if (signal?.aborted) throw err;
    throw new ApiError(0, "Verbindung zum Server fehlgeschlagen.");
  }

  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    // Pydantic-Validierungsfehler liefern detail als Array
    const detail = Array.isArray(body.detail)
      ? body.detail.map((e) => e.msg ?? String(e)).join("; ")
      : body.detail;
    throw new ApiError(res.status, detail);
  }

  // X-Conversation-Id Header auslesen
  const conversationIdFromHeader = res.headers.get("X-Conversation-Id");
  const modelFromHeader = res.headers.get("X-Model-Id") || null;
  // Aufgaben-Weiterleitung (7a): das gewählte Modell, wenn ein anderes antwortet.
  const gewaehltFromHeader = res.headers.get("X-Model-Gewaehlt") || null;
  const assistantIdHeader = res.headers.get("X-Assistant-Id");
  const assistantIdFromHeader = assistantIdHeader ? parseInt(assistantIdHeader) : null;

  // Erstes Event: start mit conversationId, model und assistantId
  if (conversationIdFromHeader) {
    yield { type: "start", conversationId: conversationIdFromHeader, model: modelFromHeader, gewaehlt: gewaehltFromHeader, assistantId: assistantIdFromHeader };
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  let currentEventType = null;

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split("\n");
    buffer = lines.pop();

    for (const line of lines) {
      if (line.startsWith("event: ")) {
        currentEventType = line.slice(7).trim();
        continue;
      }
      if (line === "") {
        currentEventType = null;
        continue;
      }
      if (!line.startsWith("data: ")) continue;

      const payload = line.slice(6);

      if (currentEventType === "title") {
        try {
          const { title } = JSON.parse(payload);
          yield { type: "title", title };
        } catch {}
        currentEventType = null;
        continue;
      }

      if (currentEventType === "crisis") {
        try {
          yield { type: "crisis", crisis: JSON.parse(payload) };
        } catch {}
        currentEventType = null;
        continue;
      }

      if (currentEventType === "image") {
        try {
          const { image_id, size, bildart, provider_model, prompt } = JSON.parse(payload);
          yield { type: "image", image_id, size, bildart, provider_model, prompt };
        } catch {}
        currentEventType = null;
        continue;
      }

      // Stundenbezug und Gruppe, von einem Werkzeug gesetzt (`waehle_stunde`, 0.15).
      if (currentEventType === "bezug") {
        try {
          const { group_id, subject_id, stunde_node_id, stunde, curriculum } = JSON.parse(payload);
          yield {
            type: "bezug",
            groupId: group_id ?? null,
            subjectId: subject_id ?? null,
            stundeId: stunde_node_id ?? null,
            // Anzeige und Link im Kopf des Chats (0.19); null ohne Bezug oder Lesezugang.
            stunde: stunde ?? null,
            // Bezugscurriculum (0.46): {curriculum_id, titel, entwurf} oder null.
            curriculum: curriculum ?? null,
          };
        } catch {}
        currentEventType = null;
        continue;
      }

      // Was bis zum ersten Wort passiert (Päckchen BG, Schritt 2–3): Denken, Werkzeug in
      // Vorbereitung oder in Arbeit — mit dem Satz für die Anzeige. `werkzeug` (Funktionsname)
      // wird nie angezeigt; nur die Bild-Schwelle hängt daran (`chat_phase.js`).
      if (currentEventType === "phase") {
        try {
          const { phase, text, runde, werkzeug } = JSON.parse(payload);
          yield { type: "phase", phase, text, runde: runde ?? 1, werkzeug: werkzeug ?? null };
        } catch {}
        currentEventType = null;
        continue;
      }

      // Das bevorzugte Modell griff nicht (0.51, AV): Grund und das Modell, mit dem es läuft.
      if (currentEventType === "modell_hinweis") {
        try {
          const { detail, modell } = JSON.parse(payload);
          yield { type: "modell_hinweis", detail, modell: modell ?? null };
        } catch {}
        currentEventType = null;
        continue;
      }

      // Die Bausteine, die beim Antworten vorlagen (0.14) — nach dem Speichern, vor
      // `message`. Dieselbe Liste liefert das Neuladen als `message.kontext`.
      if (currentEventType === "kontext") {
        try {
          const { bausteine } = JSON.parse(payload);
          yield { type: "kontext", bausteine: bausteine ?? [] };
        } catch {}
        currentEventType = null;
        continue;
      }

      // Nachrichten-ID, unmittelbar vor [DONE]. Belegt später die Herkunft eines aus
      // dieser Antwort gespeicherten Diagramms oder Dokuments.
      if (currentEventType === "message") {
        try {
          // `provider_model` (09.12.2026): das Anbietermodell für „Herkunft“ unter der Antwort.
          const { message_id, provider_model } = JSON.parse(payload);
          yield { type: "message", message_id, provider_model: provider_model ?? null };
        } catch {}
        currentEventType = null;
        continue;
      }

      // Assistenten-Vorschlag (C2, 0.24) — **nach** `message`: Die Antwort ist schon fertig, die
      // Eingabe frei; der Server wartet nur noch auf den Klassifikator.
      if (currentEventType === "vorschlag") {
        try {
          const { optionen } = JSON.parse(payload);
          yield { type: "vorschlag", optionen: optionen ?? [] };
        } catch {}
        currentEventType = null;
        continue;
      }

      // Der Strom zu LiteLLM ist abgerissen (Lese-Timeout, Verbindungsabbruch). Kommt als
      // Letztes vor [DONE] — Text und Nachrichten-ID sind schon da; der Fehler läuft über
      // denselben Weg wie jeder andere. 504 hat in `chat_errors.js` bewusst keinen festen
      // Satz: Es gilt, was das Backend schickt.
      if (currentEventType === "fehler") {
        let detail;
        try {
          ({ detail } = JSON.parse(payload));
        } catch {}
        throw new ApiError(504, detail);
      }

      if (payload === "[DONE]") return;
      try {
        const token = JSON.parse(payload).choices?.[0]?.delta?.content;
        if (token) yield token;
      } catch {
        // unvollständiges JSON oder Metadaten-Zeile — überspringen
      }
      currentEventType = null;
    }
  }
}

export async function getModelMatrix() {
  const res = await fetch(`${BASE}/admin/models/matrix`, {
    credentials: "include",
  });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json(); // { models, teams, allowlists }
}

export async function saveModelMatrix(allowlists) {
  const res = await fetch(`${BASE}/admin/models/matrix`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ allowlists }),
  });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json();
}

export async function getImageModelMatrix() {
  const res = await fetch(`${BASE}/admin/image-models/matrix`, {
    credentials: "include",
  });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json(); // { models, teams, allowlists }
}

export async function saveImageModelMatrix(allowlists) {
  const res = await fetch(`${BASE}/admin/image-models/matrix`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ allowlists }),
  });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json();
}

/**
 * Vorab-Statistik (0.16): Wochenzeilen und Knoten für einen Zeitraum. ``fach`` ist eine
 * Fach-ID, ``"ohne"`` für Chats ohne Fach oder ``null`` für alle.
 */
export async function getVorabStatistik(fromDate = null, toDate = null, fach = null) {
  const url = new URL(`${BASE}/admin/stats/vorab`, location.href);
  if (fromDate) url.searchParams.set("from_date", fromDate);
  if (toDate) url.searchParams.set("to_date", toDate);
  if (fach === "ohne") url.searchParams.set("ohne_fach", "true");
  else if (fach) url.searchParams.set("subject_id", fach);
  const res = await fetch(url, { credentials: "include" });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json();
  // { von, bis, wochen: [{woche, nachrichten, …}], knoten: [{node_id, titel, fach, sicher,
  //   angeboten, nachgeschlagen}], faecher: [{id, name}] }
}

// Antwortbewertung (0.31): Daumen je Assistent oder Modell und je Woche.
export async function getBewertungStatistik(fromDate = null, toDate = null, gruppierung = "assistent") {
  const url = new URL(`${BASE}/admin/stats/ratings`, location.href);
  if (fromDate) url.searchParams.set("from_date", fromDate);
  if (toDate) url.searchParams.set("to_date", toDate);
  url.searchParams.set("gruppierung", gruppierung);
  const res = await fetch(url, { credentials: "include" });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json();
  // { von, bis, gruppierung, zeilen: [{schluessel, name, plus_schueler, minus_schueler,
  //   plus_lehrkraft, minus_lehrkraft}], wochen: [{woche, plus, minus}] }
}

export async function getHeatmap(teamId = null, model = null, weekOffset = 0) {
  const url = new URL(`${BASE}/admin/stats/heatmap`, location.href);
  if (teamId) url.searchParams.set("team_id", teamId);
  if (model) url.searchParams.set("model", model);
  if (weekOffset) url.searchParams.set("week_offset", weekOffset);
  const res = await fetch(url, { credentials: "include" });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json();
  // { week_start, week_end, cells: [{dow, hour, count}], team_id, model }
}

export async function getSpend(
  teamId = null,
  model = null,
  fromDate = null,
  toDate = null,
  granularity = null,
) {
  const url = new URL(`${BASE}/admin/stats/spend`, location.href);
  if (teamId) url.searchParams.set("team_id", teamId);
  if (model) url.searchParams.set("model", model);
  if (fromDate) url.searchParams.set("from_date", fromDate);
  if (toDate) url.searchParams.set("to_date", toDate);
  if (granularity) url.searchParams.set("granularity", granularity);
  const res = await fetch(url, { credentials: "include" });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json();
  // { entries: [{period, usd, eur}], total_usd, total_eur, eur_usd_rate, team_id, model }
}

export async function getStatsTeams() {
  const res = await fetch(`${BASE}/admin/stats/teams`, {
    credentials: "include",
  });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json(); // TeamOption[]  { id, label }
}

export async function getStatsModels() {
  const res = await fetch(`${BASE}/admin/stats/models`, {
    credentials: "include",
  });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json(); // string[]
}

export async function getBudgetGrades() {
  const res = await fetch(`${BASE}/admin/budgets/grades`, {
    credentials: "include",
  });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json();
  // { grades: [{key, label, grade, max_budget_eur, user_count}], eur_usd_rate,
  //   unterrichtswochen } — max_budget_eur ist der Betrag je Unterrichtswoche
}

// ── Export-Vorlagen (Admin, Phase 19) ──────────────────────────────────────────

export async function getExportTemplates() {
  const res = await fetch(`${BASE}/admin/export-templates`, { credentials: "include" });
  if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json();
  // { css, css_updated_at, css_updated_by, has_docx_reference, has_odt_reference }
}

// Herkunftszeile am Ende exportierter Dokumente schulweit ein-/ausschalten.
export async function updateExportProvenance(enabled) {
  const res = await fetch(`${BASE}/admin/export-templates/provenance`, {
    method: "PUT",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ enabled }),
  });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json();
}

export async function updateExportCss(css) {
  const res = await fetch(`${BASE}/admin/export-templates/css`, {
    method: "PUT",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ css }),
  });
  if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? "Speichern fehlgeschlagen");
  return res.json();
}

export async function uploadExportReference(fmt, file) {
  const fd = new FormData();
  fd.append("file", file);
  const res = await fetch(`${BASE}/admin/export-templates/reference/${fmt}`, {
    method: "POST",
    credentials: "include",
    body: fd,
  });
  if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? "Upload fehlgeschlagen");
  return res.json();
}

export async function deleteExportReference(fmt) {
  const res = await fetch(`${BASE}/admin/export-templates/reference/${fmt}`, {
    method: "DELETE",
    credentials: "include",
  });
  if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? "Löschen fehlgeschlagen");
  return res.json();
}

export async function saveBudgetGrades(grades) {
  // grades: [{key, max_budget_eur}]
  const res = await fetch(`${BASE}/admin/budgets/grades`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ grades }),
  });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json(); // { ok, updated_users }
}

// Haushaltsansatz je Haushaltsjahr (0.86, Päckchen AI Teil B)
export async function getBudgetAnsatz() {
  const res = await fetch(`${BASE}/admin/budgets/ansatz`, { credentials: "include" });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json(); // { laufendes_jahr, jahre: [...], grundlage: {...} }
}

// Vorgeplante Wochenbeträge fürs nächste Haushaltsjahr (0.86) — ändert nichts Geltendes
export async function saveBudgetPlanung(jahr, planung) {
  // planung: { betraege: {key: eur}, personen: {key: n} }
  const res = await fetch(`${BASE}/admin/budgets/ansatz/${jahr}/planung`, {
    method: "PUT",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(planung),
  });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json();
}

// Schultopf (0.86): Stand je Topf, Reserve und Korrektur buchen
export async function getSchultopf() {
  const res = await fetch(`${BASE}/admin/budgets/topf`, { credentials: "include" });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json();
}

export async function postSchultopf(buchung) {
  // buchung: { topf, art: "reserve" | "korrektur", betrag_eur, grund }
  const res = await fetch(`${BASE}/admin/budgets/topf`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(buchung),
  });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json();
}

// Haushaltsjahr-Sicht (0.86): Verbrauch Dezember–November je Posten gegen den Ansatz
export async function getHaushaltsjahr(jahr = null) {
  const q = jahr ? `?jahr=${jahr}` : "";
  const res = await fetch(`${BASE}/admin/budgets/haushaltsjahr${q}`, { credentials: "include" });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json();
}

export async function saveBudgetAnsatz(jahr, posten) {
  // posten: { schueler_eur, lehrkraefte_eur, system_eur }
  const res = await fetch(`${BASE}/admin/budgets/ansatz/${jahr}`, {
    method: "PUT",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(posten),
  });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json(); // das gespeicherte Jahr
}

// Zuschläge von Hand (0.12) — Gruppen, auf die sich aufbuchen lässt
export async function getZuschlagGruppen() {
  const res = await fetch(`${BASE}/admin/budgets/grants/gruppen`, { credentials: "include" });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json(); // [{ id, name, typ, schueler, lehrkraefte }]
}

// Zuschlag buchen — mit `probelauf: true` nur zählen und rechnen
export async function postZuschlag(body) {
  const res = await fetch(`${BASE}/admin/budgets/grants`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json(); // Vorschau oder { gebucht, fehlgeschlagen, unbegrenzt }
}

export async function getSiteText(key) {
  const res = await fetch(`${BASE}/site-texts/${key}`, {
    credentials: "include",
  });
  if (!res.ok) throw new Error(await res.text());
  return res.json(); // { key, content, updated_at }
}

export async function saveSiteText(key, content) {
  const res = await fetch(`${BASE}/admin/site-texts/${key}`, {
    method: "PUT",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ content }),
  });
  if (!res.ok) throw new Error(await res.text());
  return res.json(); // { key, updated_at }
}

export async function getGuardrailPrompt() {
  const res = await fetch(`${BASE}/admin/guardrail/prompt`, {
    credentials: "include",
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new ApiError(res.status, data.detail);
  }
  return res.json(); // { prompt: str | null, updated_at: str | null, updated_by: str | null }
}

export async function saveGuardrailPrompt(prompt) {
  const res = await fetch(`${BASE}/admin/guardrail/prompt`, {
    method: "PUT",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ prompt }),
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new ApiError(res.status, data.detail);
  }
  return res.json(); // { prompt, updated_at, updated_by }
}

export async function getLiteLLMGuardrails() {
  const res = await fetch(`${BASE}/admin/guardrail/litellm`, {
    credentials: "include",
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new ApiError(res.status, data.detail);
  }
  return res.json(); // { guardrails: [{ name, mode }], available: bool }
}

// Betriebszustand des Jugendschutz-Klassifikators. Die Zähler stammen aus dem
// LiteLLM-Proxy; `available: false` heißt „kein Bericht vorhanden", NICHT „alles gut".
export async function getGuardrailHealth() {
  const res = await fetch(`${BASE}/admin/guardrail/health`, {
    credentials: "include",
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new ApiError(res.status, data.detail);
  }
  return res.json();
}

// Admin: Betrieb (0.76) — automatische Läufe und Speicherplatz
export async function getBetrieb() {
  const res = await fetch(`${BASE}/admin/betrieb`, {
    credentials: "include",
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new ApiError(res.status, data.detail);
  }
  return res.json();
}

// ── Krisenfälle (seit 0.85, Päckchen BV) ─────────────────────────────────────
// Das Krisenteam (Rolle `review`) sieht die Meldungen, öffnet und liest einen Fall und
// schließt ihn ab. Die Admins bekommen nur Aufträge zur Identifizierung, ohne Inhalt.

async function _json(res) {
  if (!res.ok) {
    // 401 + X-Stepup-Required: Das Frontend öffnet den Dialog zur erneuten Anmeldung und
    // wiederholt die Aktion.
    if (res.status === 401 && res.headers.get("X-Stepup-Required")) {
      const err = new ApiError(401, "Re-Authentifizierung erforderlich");
      err.stepUpRequired = true;
      throw err;
    }
    const data = await res.json().catch(() => ({}));
    throw new ApiError(res.status, data.detail);
  }
  return res.json();
}

// Krisenteam: Meldungen (pseudonymisiert, ohne Chat-Inhalte)
export async function getCrisisFlags({
  status = null,
  severity = null,
  category = null,
  limit = 25,
  offset = 0,
} = {}) {
  const params = new URLSearchParams({ limit, offset });
  if (status) params.set("status", status);
  if (severity) params.set("severity", severity);
  if (category) params.set("category", category);
  return _json(await fetch(`${BASE}/crisis/flags?${params}`, { credentials: "include" }));
  // { items: [{ …, einsicht_id, einsicht_von_mir, meine_einsicht_id, meine_einsicht_bis, identifizierung }], total, limit, offset, kategorien }
}

// Krisenteam: Zähler neuer und laufender Fälle
export async function getCrisisSummary() {
  return _json(await fetch(`${BASE}/crisis/flags/summary`, { credentials: "include" })); // { open, in_review }
}

// Krisenteam: Fall öffnen. Verlangt eine erneute Anmeldung (Aktion `open`, an das Flag gebunden).
export async function openCrisisCase(flagId, windowHours = 48) {
  return _json(await fetch(`${BASE}/crisis/flags/${flagId}/open`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ window_hours: windowHours }),
  })); // { id, flag_id, access_granted_until }
}

// Krisenteam: Auftrag zur Identifizierung an die Admins
export async function requestIdentification(einsichtId) {
  return _json(await fetch(`${BASE}/access-requests/${einsichtId}/identification`, {
    method: "POST",
    credentials: "include",
  })); // { request_id, identifizierung }
}

// Admin: offene Aufträge zur Identifizierung (nur Fall-Nummer und Datum)
export async function getIdentificationOrders() {
  return _json(await fetch(`${BASE}/admin/flags/identifications`, { credentials: "include" })); // { items: [{ id, fall_nummer, erteilt_am }] }
}

export async function getIdentificationCount() {
  return _json(await fetch(`${BASE}/admin/flags/identifications/count`, { credentials: "include" })); // { count }
}

// Admin: Auftrag erledigt melden — `treffer` oder `kein_treffer`, nie ein Name
export async function markIdentificationDone(einsichtId, ergebnis) {
  return _json(await fetch(`${BASE}/admin/flags/identifications/${einsichtId}/done`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ergebnis }),
  }));
}

// Krisenteam: Fall abschließen — Flag → resolved/dismissed, alle Einsichten geschlossen.
export async function resolveAccessRequest(id, { outcome, note }) {
  const res = await fetch(`${BASE}/access-requests/${id}/resolve`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ outcome, note }),
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new ApiError(res.status, data.detail);
  }
  return res.json(); // { request_id, request_status, flag_status }
}

// Reader-View: read-only Einsicht in eine freigegebene Konversation. Wirft
// `stepUpRequired` bei 401 + X-Stepup-Required (frische Auth nötig).
export async function getReaderConversation(id) {
  const res = await fetch(`${BASE}/access-requests/${id}/conversation`, {
    credentials: "include",
  });
  if (!res.ok) {
    if (res.status === 401 && res.headers.get("X-Stepup-Required")) {
      const err = new ApiError(401, "Re-Authentifizierung erforderlich");
      err.stepUpRequired = true;
      throw err;
    }
    const data = await res.json().catch(() => ({}));
    throw new ApiError(res.status, data.detail);
  }
  return res.json();
}

// Protokolliert action='export' und liefert dieselbe Konversation für den Download.
export async function exportReaderConversation(id) {
  const res = await fetch(`${BASE}/access-requests/${id}/export`, {
    method: "POST",
    credentials: "include",
  });
  if (!res.ok) {
    if (res.status === 401 && res.headers.get("X-Stepup-Required")) {
      const err = new ApiError(401, "Re-Authentifizierung erforderlich");
      err.stepUpRequired = true;
      throw err;
    }
    const data = await res.json().catch(() => ({}));
    throw new ApiError(res.status, data.detail);
  }
  return res.json();
}

export async function uploadFile(file) {
  const form = new FormData();
  form.append("file", file);
  let res;
  try {
    res = await fetch(`${BASE}/upload/session`, {
      method: "POST",
      credentials: "include",
      body: form,
    });
  } catch {
    throw new ApiError(0, "Verbindung zum Server fehlgeschlagen.");
  }
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new ApiError(
      res.status,
      data.detail ?? `Upload fehlgeschlagen (${res.status})`,
    );
  }
  return res.json(); // TextUploadResult | ImageUploadResult
}

// Einzelner Assistent (für Bearbeiten) - jetzt gemeinsamer Endpunkt
export async function getAdminAssistant(id) {
  const res = await fetch(`${BASE}/assistants/${id}`, {
    credentials: "include",
  });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json(); // AssistantResponse
}

// Einzelner Assistent für Lehrkräfte (neu)
export async function getMyAssistant(id) {
  const res = await fetch(`${BASE}/assistants/${id}`, {
    credentials: "include",
  });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json(); // AssistantResponse
}

// ── Dokument-API ──────────────────────────────────────────────────────────────

export async function uploadAssistantDocument(assistantId, file) {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(`${BASE}/assistants/${assistantId}/documents`, {
    method: "POST",
    credentials: "include",
    body: form,
  });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json(); // DocumentUploadResponse
}

export async function getAssistantDocuments(assistantId) {
  const res = await fetch(`${BASE}/assistants/${assistantId}/documents`, {
    credentials: "include",
  });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json(); // AssistantDocumentOut[]
}

export async function deleteAssistantDocument(assistantId, docId) {
  const res = await fetch(`${BASE}/assistants/${assistantId}/documents/${docId}`, {
    method: "DELETE",
    credentials: "include",
  });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
}

// Liste (mit optionalen Filtern) - Admin-only
export async function getAdminAssistants(params = {}) {
  const url = new URL(`${BASE}/admin/assistants`, location.href);
  Object.entries(params).forEach(
    ([k, v]) => v != null && url.searchParams.set(k, v),
  );
  const res = await fetch(url, { credentials: "include" });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json(); // { items: AssistantResponse[], total: int }
}

// Freigabe-Warteschlange (Admin): eingereichte Assistenten, mit Kürzel der Lehrkraft (0.27).
export async function getPendingAssistants() {
  const res = await fetch(`${BASE}/admin/assistants/pending?limit=100`, { credentials: "include" });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json(); // { items: AssistantResponse[] (+ urheber_kuerzel), total: int }
}

// Assistenten, deren fest gewähltes Modell es in LiteLLM nicht mehr gibt.
// `checked: false` heißt „Proxy nicht erreichbar" — NICHT „alles in Ordnung".
export async function getAssistantModelCheck() {
  const res = await fetch(`${BASE}/admin/assistants/model-check`, {
    credentials: "include",
  });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json(); // { checked: bool, orphaned: [{ id, name, model, status }] }
}

// Anlegen - jetzt gemeinsamer Endpunkt
// Pädagogische Lernverhalten-Augmentierungen (Key + Label) für den Editor.
export async function getAugmentations() {
  const res = await fetch(`${BASE}/pedagogy/augmentations`, { credentials: "include" });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json(); // { augmentations: [{ key, label }] }
}

// Bausteine hinter dem Prompt (0.26), etwa „Begleiten statt lösen“ — für den Editor.
export async function getBausteine() {
  const res = await fetch(`${BASE}/pedagogy/bausteine`, { credentials: "include" });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json(); // { bausteine: [{ key, label, beschreibung }] }
}

/**
 * Konfigurierte Bildarten samt Freischaltungsstand je Jahrgang.
 * → { bildarten: [{ id, label, beschreibung, modell, formate,
 *                   fehlt_fuer_jahrgaenge, fehlt_fuer_lehrkraefte }],
 *     standard_bildart, freigabe_bekannt }
 * `freigabe_bekannt: false` heißt: Proxy nicht erreichbar — dann NICHT warnen.
 */
/**
 * Erzeugt ein zweites Bild aus demselben Prompt und derselben Bildart.
 * → { image_id, size, bildart }
 */
export async function variiereBild(imageId) {
  const res = await fetch(`${BASE}/images/${imageId}/variieren`, {
    method: "POST",
    credentials: "include",
  });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json();
}

export async function getImageKinds() {
  const res = await fetch(`${BASE}/image-kinds`, { credentials: "include" });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json();
}

/** Was ein Assistent herstellen kann (0.40): `[{ id, marke, filter, faehigkeit }]`. */
export async function getProduktarten() {
  const res = await fetch(`${BASE}/assistants/produktarten`, { credentials: "include" });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json();
}

export async function createAssistant(data) {
  const res = await fetch(`${BASE}/assistants`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json();
}

// Bearbeiten (PATCH) - jetzt gemeinsamer Endpunkt
export async function updateAssistant(id, data) {
  const res = await fetch(`${BASE}/assistants/${id}`, {
    method: "PATCH",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json();
}

// Löschen - jetzt gemeinsamer Endpunkt
export async function deleteAssistant(id) {
  const res = await fetch(`${BASE}/assistants/${id}`, {
    method: "DELETE",
    credentials: "include",
  });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
}

// Aktivieren
export async function activateAssistant(id) {
  const res = await fetch(`${BASE}/admin/assistants/${id}/activate`, {
    method: "POST",
    credentials: "include",
  });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json();
}

export async function deactivateAssistant(id) {
  const res = await fetch(`${BASE}/admin/assistants/${id}/deactivate`, {
    method: "POST",
    credentials: "include",
  });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json();
}

// Export: YAML-Datei herunterladen - jetzt gemeinsamer Endpunkt
export async function exportAssistant(id, filename) {
  const res = await fetch(`${BASE}/assistants/${id}/export`, {
    credentials: "include",
  });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

// Import: YAML-Datei hochladen (optional mit model_override) - jetzt gemeinsamer Endpunkt
export async function importAssistant(file, modelOverride = null) {
  const form = new FormData();
  form.append("file", file);
  if (modelOverride) form.append("model_override", modelOverride);
  const res = await fetch(`${BASE}/assistants/import`, {
    method: "POST",
    credentials: "include",
    body: form,
  });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json();
}

// Import für Lehrkräfte (neu) - alias für importAssistant
export async function importMyAssistant(file, modelOverride = null) {
  return importAssistant(file, modelOverride);
}

// Export als ZIP (Admin-only). Filter wie die Liste in /assistants/manage; leer = alle.
export async function exportAllAssistants({ status = "", audience = "" } = {}) {
  const url = new URL(`${BASE}/admin/assistants/export-all`, location.href);
  if (status) url.searchParams.set("status", status);
  if (audience) url.searchParams.set("audience", audience);
  const res = await fetch(url, {
    credentials: "include",
  });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  const blob = await res.blob();
  const urlObj = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = urlObj;
  a.download = "assistants-export.zip";
  a.click();
  URL.revokeObjectURL(urlObj);
}

export async function getSubjects() {
  const res = await fetch(`${BASE}/subjects`, { credentials: "include" });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json(); // { items: SubjectOut[] }
}

// --- Phase 5: Teaching Groups API ---

export async function getPotentialTeachingGroups() {
  const res = await fetch(`${BASE}/groups/teaching/potential`, {
    credentials: "include",
  });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function createTeachingGroup(classGroupId, subjectId) {
  const res = await fetch(`${BASE}/groups/teaching`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      class_group_id: classGroupId,
      subject_id: subjectId,
    }),
  });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function deleteTeachingGroup(groupId) {
  const res = await fetch(`${BASE}/groups/teaching/${groupId}`, {
    method: "DELETE",
    credentials: "include",
  });
  if (!res.ok) throw new Error(await res.text());
}

export async function getExclusions() {
  const res = await fetch(`${BASE}/groups/exclusions`, {
    credentials: "include",
  });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function getGroupsConfig() {
  const res = await fetch(`${BASE}/groups/config`, { credentials: "include" });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function addExclusion(classGroupId, subjectId) {
  const res = await fetch(`${BASE}/groups/exclusions`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      class_group_id: classGroupId,
      subject_id: subjectId,
    }),
  });
  if (!res.ok) throw new Error(await res.text());
}

export async function removeExclusion(classGroupId, subjectId) {
  const res = await fetch(
    `${BASE}/groups/exclusions/${classGroupId}/${subjectId}`,
    {
      method: "DELETE",
      credentials: "include",
    },
  );
  if (!res.ok) throw new Error(await res.text());
}

// ── Teacher: Eigene Assistenten ──────────────────────────────────────────────

export async function getMyAssistants(params = {}) {
  const url = new URL(`${BASE}/assistants/mine`, location.href);
  Object.entries(params).forEach(([k, v]) => v != null && url.searchParams.set(k, v));
  const res = await fetch(url, { credentials: "include" });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json(); // { items: TeacherAssistantResponse[], total: int }
}

export async function createMyAssistant(data) {
  const res = await fetch(`${BASE}/assistants`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json(); // TeacherAssistantResponse
}

/**
 * Legt einen privaten Stundenassistenten mit dem aktuellen Prompt des schulweiten an (0.15).
 * `subjectId`: das Fach der Stunde, aus der heraus angelegt wird — im Editor änderbar.
 * 404 mit lesbarem `detail`, wenn es keinen schulweiten gibt.
 */
export async function legeEigenenStundenassistentenAn({ subjectId = null } = {}) {
  const res = await fetch(`${BASE}/assistants/eigener-stundenassistent`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ subject_id: subjectId }),
  });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json(); // AssistantResponse
}

export async function updateMyAssistant(id, data) {
  const res = await fetch(`${BASE}/assistants/${id}`, {
    method: "PATCH",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json(); // TeacherAssistantResponse
}

export async function deleteMyAssistant(id) {
  const res = await fetch(`${BASE}/assistants/${id}`, {
    method: "DELETE",
    credentials: "include",
  });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
}

export async function submitMyAssistant(id) {
  const res = await fetch(`${BASE}/assistants/${id}/submit`, {
    method: "POST",
    credentials: "include",
  });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json(); // TeacherAssistantResponse
}

/**
 * Die übrigen Wege durch den Lebenszyklus (Paket 7, AP4).
 *
 * ⚠️ **Welcher Weg offensteht, hängt an der Reichweite, nicht am Status.** Eigene
 * Gruppen-, Fachschafts- und private Assistenten gehören der Lehrkraft — sie ändert,
 * schaltet ab und löscht selbst. Schulweite sind freigegeben; dort gibt es nur den
 * Rückzug vor der Freigabe und danach den Löschantrag.
 */
async function _assistentAktion(id, pfad, { method = "POST", body = null } = {}) {
  const res = await fetch(`${BASE}/assistants/${id}/${pfad}`, {
    method,
    credentials: "include",
    ...(body ? { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {}),
  });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json();
}

/** Eingereichten Assistenten zurückziehen: `pending_review` → `draft`. */
export const withdrawMyAssistant = (id) => _assistentAktion(id, "withdraw");

/** Eigenen, nicht schulweiten Assistenten abschalten. */
export const disableMyAssistant = (id) => _assistentAktion(id, "disable");

/** … und wieder in Betrieb nehmen. */
export const enableMyAssistant = (id) => _assistentAktion(id, "enable");

/** Löschung eines freigegebenen schulweiten Assistenten beantragen. */
export const requestAssistantDeletion = (id, reason) =>
  _assistentAktion(id, "request-deletion", { body: { reason: reason || null } });

/** Den Löschantrag zurücknehmen. */
export const withdrawAssistantDeletionRequest = (id) =>
  _assistentAktion(id, "request-deletion", { method: "DELETE" });

// Admin: Assistent freigeben
export async function approveAssistant(id) {
  const res = await fetch(`${BASE}/admin/assistants/${id}/approve`, {
    method: "POST",
    credentials: "include",
  });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json(); // AssistantResponse
}

// Admin: Assistent ablehnen
export async function rejectAssistant(id, reason = null) {
  const res = await fetch(`${BASE}/admin/assistants/${id}/reject`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ reason }),
  });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json(); // AssistantResponse
}

// ── Kontext-Anker API (KS-Phase-3 Schritt 5) ────────────────────────────────

/**
 * Lädt alle Kontext-Anker für einen Assistenten
 * @param {number|string} assistantId - Die Assistenten-ID
 * @returns {Promise<ContextAnchorRead[]>} Liste der Anker
 */
export async function getContextAnchors(assistantId) {
  const res = await fetch(`${BASE}/context/assistants/${assistantId}/anchors`, {
    credentials: "include",
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new ApiError(res.status, data.detail ?? "Fehler beim Laden der Kontext-Anker");
  }
  return res.json(); // ContextAnchorRead[]
}

/**
 * Fügt einen neuen Kontext-Anker hinzu
 * @param {number|string} assistantId - Die Assistenten-ID
 * @param {string} nodeId - Die Knoten-ID
 * @param {string} role - Die Rolle (z.B. "retrieval_scope")
 * @returns {Promise<ContextAnchorRead>} Der neue Anker
 */
export async function addContextAnchor(assistantId, nodeId, role = "retrieval_scope") {
  const res = await fetch(`${BASE}/context/assistants/${assistantId}/anchors`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ node_id: nodeId, role }),
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new ApiError(res.status, data.detail ?? "Fehler beim Hinzufügen des Kontext-Ankers");
  }
  return res.json(); // ContextAnchorRead
}

/**
 * Entfernt einen Kontext-Anker
 * @param {number|string} assistantId - Die Assistenten-ID
 * @param {string} nodeId - Die Knoten-ID
 * @param {string} role - Die Rolle (z.B. "retrieval_scope")
 */
export async function deleteContextAnchor(assistantId, nodeId, role = "retrieval_scope") {
  const res = await fetch(
    `${BASE}/context/assistants/${assistantId}/anchors/${nodeId}/${role}`,
    {
      method: "DELETE",
      credentials: "include",
    },
  );
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new ApiError(res.status, data.detail ?? "Fehler beim Entfernen des Kontext-Ankers");
  }
}

/**
 * Durchsucht Kontext-Knoten nach Titel
 * @param {string} query - Suchbegriff
 * @param {string[]} contentTypes - Content-Types zum Filtern
 * @returns {Promise<ContextNodeResult[]>} Suchergebnisse
 */
export async function searchContextNodesLegacy(query, contentTypes = []) {
  if (query.length < 2) return [];
  
  const params = new URLSearchParams({ q: query });
  contentTypes.forEach((type) => params.append("content_type", type));
  
  const res = await fetch(`${BASE}/context/nodes?${params}`, {
    credentials: "include",
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new ApiError(res.status, data.detail ?? "Fehler bei der Suche nach Bausteinen");
  }
  return res.json(); // ContextNodeResult[]
}

// ── Fachbegriffe einspielen (Paket 10, AP4) ─────────────────────────────────

/**
 * Ein Bündel Fachbegriffe hochladen — Probelauf oder echter Lauf.
 *
 * ⚠️ **`probelauf` ist die Vorgabe, auch hier.** Der Dialog zeigt erst den Bericht und
 * fragt dann; ein Schreiblauf ist eine ausdrückliche Entscheidung. Derselbe Aufruf
 * liefert in beiden Fällen denselben Bericht — nur einmal mit und einmal ohne Wirkung.
 *
 * @param {string | null} fach Kürzel, Slug oder Name — bei `ausDatei` nur die Vorgabe für
 *   Dateien ohne `fach:`, und dann darf es fehlen
 * @param {File[]} dateien `.md`, `.svg` oder ein `.zip`
 * @param {{ probelauf?: boolean, ueberschreiben?: string[], ausDatei?: boolean }} optionen
 *   `ueberschreiben` nennt die Dateien, deren handveränderte Knoten ersetzt werden
 *   sollen — je Zeile entschieden, nicht für den ganzen Lauf. `ausDatei` (nur Admins,
 *   0.15.2): Jede Datei geht in das Fach, das sie nennt.
 */
export async function importiereFachbegriffe(fach, dateien, optionen = {}) {
  const { probelauf = true, ueberschreiben = [], ausDatei = false } = optionen;
  const params = new URLSearchParams({ probelauf: String(probelauf) });
  if (fach) params.set("fach", fach);
  if (ausDatei) params.set("fach_aus_datei", "true");
  for (const datei of ueberschreiben) params.append("ueberschreiben", datei);

  const fd = new FormData();
  for (const datei of dateien) fd.append("dateien", datei, datei.name);

  const res = await fetch(`${BASE}/context/fachbegriffe/import?${params}`, {
    method: "POST",
    credentials: "include",
    body: fd,
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new ApiError(res.status, data.detail ?? "Import fehlgeschlagen");
  }
  return res.json();
}

/**
 * Den Dateinamen aus `Content-Disposition` lesen, sonst den Rückfall nehmen.
 *
 * ⚠️ **Der Server bestimmt ihn, nicht der Browser.** Beim Export heißt die Datei so wie
 * im Bündel — und das ist der Name, über den der nächste Import den Knoten wiederfindet,
 * solange keine `id` in der Datei steht. Ihn hier neu zu erfinden hieße, aus
 * „Oxidation (Sauerstoffaufnahme).md" ein „oxidation.md" zu machen.
 */
function _dateiname(antwort, rueckfall) {
  const kopf = antwort.headers.get("content-disposition") ?? "";
  const treffer = kopf.match(/filename="([^"]+)"/);
  return treffer ? treffer[1] : rueckfall;
}

async function _herunterladen(antwort, rueckfall) {
  const blob = await antwort.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = _dateiname(antwort, rueckfall);
  a.click();
  URL.revokeObjectURL(url);
}

/** Den Fachbegriffsbestand eines Fachs als Zip herunterladen (AP5, D1). */
export async function exportiereFachbegriffe(fach) {
  const params = new URLSearchParams({ fach });
  const res = await fetch(`${BASE}/context/fachbegriffe/export?${params}`, {
    credentials: "include",
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new ApiError(res.status, data.detail ?? "Export fehlgeschlagen");
  }
  await _herunterladen(res, `fachbegriffe-${fach}.zip`);
}

/** Einen einzelnen Eintrag als Markdown-Datei herunterladen. */
export async function knotenAlsMarkdown(nodeId) {
  const res = await fetch(`${BASE}/context/nodes/${nodeId}/markdown`, {
    credentials: "include",
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new ApiError(res.status, data.detail ?? "Download fehlgeschlagen");
  }
  await _herunterladen(res, `${nodeId}.md`);
}

// ── Context Nodes CRUD ──────────────────────────────────────────────────────

/**
 * Lädt Kontextknoten mit optionalen Filtern.
 * @param {{ q?, category?, content_type?, status?, subject_slug?, group_id?, grade?, owner? }} params
 */
export async function getContextNodes(params = {}) {
  const p = new URLSearchParams()
  if (params.q)             p.set('q', params.q)
  if (params.category)      p.set('category', params.category)
  if (params.status)        p.set('status', params.status)
  if (params.subject_slug)  p.set('subject_slug', params.subject_slug)
  if (params.subject_id != null) p.set('subject_id', params.subject_id)
  if (params.mit_bezugsfaechern) p.set('mit_bezugsfaechern', 'true')
  if (params.subject_id_or_global != null) p.set('subject_id_or_global', params.subject_id_or_global)
  if (params.group_id)      p.set('group_id', params.group_id)
  if (params.grade != null) p.set('grade', params.grade)
  if (params.bp_version)    p.set('bp_version', params.bp_version)
  if (params.limit != null) p.set('limit', params.limit)
  if (params.offset != null) p.set('offset', params.offset)
  if (params.owner)         p.set('owner', params.owner)
  if (params.content_type) {
    const types = Array.isArray(params.content_type) ? params.content_type : [params.content_type]
    types.forEach(t => p.append('content_type', t))
  }
  if (params.exclude_content_type) {
    const types = Array.isArray(params.exclude_content_type)
      ? params.exclude_content_type : [params.exclude_content_type]
    types.forEach(t => p.append('exclude_content_type', t))
  }
  const res = await fetch(`${BASE}/context/nodes?${p}`, { credentials: 'include' })
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    throw new ApiError(res.status, data.detail ?? 'Fehler beim Laden der Bausteine')
  }
  return res.json()
}

/**
 * „Meine Bausteine": eigener Bestand, nach Fach gruppiert, mit Zählwerten.
 *
 * Rollenoffen — anders als `getContextNodes`, das Schüler:innen mit 403 abweist.
 */
export async function getMeineBausteine(params = {}) {
  const p = new URLSearchParams()
  if (params.content_type) p.set('content_type', params.content_type)
  if (params.nur_aufmerksamkeit) p.set('nur_aufmerksamkeit', 'true')
  const res = await fetch(`${BASE}/context/nodes/mine?${p}`, { credentials: 'include' })
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    throw new ApiError(res.status, data.detail ?? 'Fehler beim Laden der eigenen Bausteine')
  }
  return res.json()
}

/** Nur die Zählwerte — für den Sidebar-Zähler auf jeder Seite. */
export async function getMeineBausteineZaehlung() {
  const res = await fetch(`${BASE}/context/nodes/mine/zaehlung`, { credentials: 'include' })
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    throw new ApiError(res.status, data.detail ?? 'Fehler beim Laden der Zählung')
  }
  return res.json()
}

export async function getActiveBpVersion(subjectId, grade) {
  // Aktive BP-Edition für (Fach, Stufe, Schuljahr) — für editionsbewusste Filter
  // (z. B. IK-Autocomplete). Fail-soft: bei Fehler kein Filter (bp_version null).
  try {
    const res = await fetch(
      `${BASE}/context/subjects/${subjectId}/active-bp-version?grade=${grade}`,
      { credentials: 'include' },
    )
    if (!res.ok) return { bp_version: null, available: [] }
    return res.json()
  } catch {
    return { bp_version: null, available: [] }
  }
}

/**
 * Semantische Suche über die sichtbaren Wissensknoten.
 *
 * `conversationId` ist optional und dient nur der Reihenfolge: Hat die Konversation ein
 * Fach, werden dessen Treffer vorgezogen — gefiltert wird nicht, fachfremde Treffer
 * bleiben in der Liste.
 */
export async function searchContextNodes(query, conversationId = null, facetten = {}) {
  const res = await fetch(`${BASE}/context/search`, {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      query,
      conversation_id: conversationId,
      // Facetten verfeinern das Ergebnis, sie sind keine Vorbedingung. Ist eine
      // gesetzt, liefert der Umschlag zusätzlich den gezählten Aufzählungs-Abschnitt.
      ...facetten,
    }),
  })
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    throw new ApiError(res.status, data.detail ?? 'Fehler bei der Kontext-Suche')
  }
  return res.json() // SearchEnvelope
}

export async function getContextNode(nodeId) {
  const res = await fetch(`${BASE}/context/nodes/${nodeId}`, { credentials: 'include' })
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    throw new ApiError(res.status, data.detail ?? 'Baustein nicht gefunden')
  }
  return res.json()
}

export async function createContextNode(payload) {
  const res = await fetch(`${BASE}/context/nodes`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    credentials: 'include',
    body: JSON.stringify(payload),
  })
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    throw new ApiError(res.status, data.detail ?? 'Fehler beim Erstellen')
  }
  return res.json()
}

export async function updateContextNode(nodeId, payload) {
  const res = await fetch(`${BASE}/context/nodes/${nodeId}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    credentials: 'include',
    body: JSON.stringify(payload),
  })
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    throw new ApiError(res.status, data.detail ?? 'Fehler beim Speichern')
  }
  return res.json()
}

// Nur-Titel-Korrektur importierter BP-Knoten (C1, admin-only). Sperrt den Titel
// gegen den nächsten BP-Re-Import (title_locked).
export async function updateNodeTitle(nodeId, title) {
  const res = await fetch(`${BASE}/context/nodes/${nodeId}/title`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    credentials: 'include',
    body: JSON.stringify({ title }),
  })
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    throw new ApiError(res.status, data.detail ?? 'Titel konnte nicht gespeichert werden')
  }
  return res.json()
}

/**
 * Umbenennen, archivieren, Ablaufdatum setzen — die Aktionen aus „Meine Bausteine".
 *
 * Bewusst **nicht** `updateContextNode`: Der generische Weg ändert auch Scopes,
 * Inhalt und Metadaten und bleibt Lehrkräften vorbehalten. Dieser Endpunkt steht
 * allen Rollen offen, weil Selbstverwaltung ein Betroffenenrecht ist — und trägt
 * deshalb einen schmalen Vertrag.
 *
 * `valid_until` braucht das Begleitflag: Ohne es wäre „auf null setzen"
 * (= gilt dauerhaft) nicht von „Feld weggelassen" zu unterscheiden.
 *
 * @param {string} nodeId
 * @param {{title?: string, status?: 'active'|'archived', valid_until?: string|null,
 *          valid_until_gesetzt?: boolean}} aenderung
 */
export async function verwalteBaustein(nodeId, aenderung) {
  const res = await fetch(`${BASE}/context/nodes/${nodeId}/verwalten`, {
    method: 'PATCH',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(aenderung),
  })
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    throw new ApiError(res.status, data.detail ?? 'Die Änderung ist fehlgeschlagen')
  }
  return res.json()
}

/**
 * Löscht einen Baustein.
 *
 * Wirft bei **409** einen `ApiError`, dessen `detail.referenzen` die aktiven Bausteine
 * anderer nennt, die darauf verweisen (F7-Regel: archivieren statt löschen).
 * `force` ist Admins vorbehalten und löscht trotzdem — mitsamt Kaskade.
 */
export async function deleteContextNode(nodeId, { force = false } = {}) {
  const query = force ? '?force=true' : ''
  const res = await fetch(`${BASE}/context/nodes/${nodeId}${query}`, {
    method: 'DELETE',
    credentials: 'include',
  })
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    throw new ApiError(res.status, data.detail ?? 'Fehler beim Löschen')
  }
}

/**
 * Holt einen archivierten Baustein zurück und setzt sein Ablaufdatum neu.
 *
 * Nicht dasselbe wie `updateContextNode(id, {status:'active'})`: Ein wegen Ablauf
 * archivierter Baustein trüge sonst weiter sein altes Datum und wäre in derselben Nacht
 * wieder weg. Das neue Datum bestimmt der Server aus der Bausteinart.
 */
export async function reactivateContextNode(nodeId) {
  const res = await fetch(`${BASE}/context/nodes/${nodeId}/reaktivieren`, {
    method: 'POST',
    credentials: 'include',
  })
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    throw new ApiError(res.status, data.detail ?? 'Fehler beim Reaktivieren')
  }
  return res.json()
}

export async function getArchivedReferences(nodeId) {
  const res = await fetch(`${BASE}/context/nodes/${nodeId}/archived-references`, {
    credentials: 'include',
  })
  if (!res.ok) return []
  return res.json()
}

export async function copyContextNode(nodeId, payload = {}) {
  const res = await fetch(`${BASE}/context/nodes/${nodeId}/copy`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    credentials: 'include',
    body: JSON.stringify(payload),
  })
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    throw new ApiError(res.status, data.detail ?? 'Fehler beim Kopieren')
  }
  return res.json()
}

export async function getNeighborhood(nodeId, { depth = 2, relation = [], category = [] } = {}) {
  const p = new URLSearchParams({ depth })
  relation.forEach(r => p.append('relation', r))
  category.forEach(c => p.append('category', c))
  const res = await fetch(`${BASE}/context/nodes/${nodeId}/neighborhood?${p}`, {
    credentials: 'include',
  })
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    throw new ApiError(res.status, data.detail ?? 'Fehler beim Laden des Graphen')
  }
  return res.json()
}

// ── Chat Context Nodes ──────────────────────────────────────────────────────

export async function getChatContextNodes(conversationId) {
  const res = await fetch(`${BASE}/context/conversations/${conversationId}/nodes`, {
    credentials: 'include',
  });
  if (!res.ok) throw new ApiError(res.status, await res.text());
  return res.json(); // ChatContextNodeRead[]
}

export async function addChatContextNode(conversationId, nodeId) {
  const res = await fetch(`${BASE}/context/conversations/${conversationId}/nodes`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    credentials: 'include',
    body: JSON.stringify({ node_id: nodeId }),
  });
  if (!res.ok) throw new ApiError(res.status, await res.text());
  return res.json(); // ChatContextNodeRead
}

export async function removeChatContextNode(conversationId, nodeId) {
  const res = await fetch(
    `${BASE}/context/conversations/${conversationId}/nodes/${nodeId}`,
    { method: 'DELETE', credentials: 'include' },
  );
  if (!res.ok) throw new ApiError(res.status, await res.text());
}

// ── Produkte im Chat (0.41, Schritt 10) ─────────────────────────────────────
// Gegenstück zu den Kontext-Knoten für Produkte aus der eigenen Werkstatt. Rollenoffen.

export async function getAnhaengbareProdukte(q = '', limit = 8) {
  const params = new URLSearchParams({ q, limit: String(limit) });
  const res = await fetch(`${BASE}/artifacts/anhaengbar?${params}`, { credentials: 'include' });
  if (!res.ok) throw new ApiError(res.status, await res.text());
  return res.json(); // AnhangItem[]
}

export async function getChatProdukte(conversationId) {
  const res = await fetch(`${BASE}/artifacts/chats/${conversationId}`, { credentials: 'include' });
  if (!res.ok) throw new ApiError(res.status, await res.text());
  return res.json(); // AnhangItem[]
}

export async function addChatProdukt(conversationId, artifactId) {
  const res = await fetch(`${BASE}/artifacts/chats/${conversationId}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    credentials: 'include',
    body: JSON.stringify({ artifact_id: artifactId }),
  });
  if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Anhängen fehlgeschlagen');
  return res.json(); // AnhangItem
}

export async function removeChatProdukt(conversationId, artifactId) {
  const res = await fetch(`${BASE}/artifacts/chats/${conversationId}/${artifactId}`, {
    method: 'DELETE', credentials: 'include',
  });
  if (!res.ok) throw new ApiError(res.status, await res.text());
}

// ============================================================================
// KS-Phase-6 Curriculum API
// ============================================================================

export async function getCurriculum(curriculumId) {
  const res = await fetch(`${BASE}/context/curricula/${curriculumId}`, {
    credentials: 'include'
  })
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    throw new ApiError(res.status, data.detail ?? 'Curriculum nicht gefunden')
  }
  return res.json()
}

/**
 * Namen gegen die Begriffe des Curriculum-Fachs abgleichen (0.44, AQ) — Format wie
 * `curriculum.begriffe`. `namen`: `[{name, fassung?}]`.
 */
/**
 * Querverweise des Bildungsplans in andere Fächer, je Kompetenz (AY Teil 1).
 * Kompetenzen ohne Querverweis fehlen in der Antwort. POST nur wegen der Länge der Liste.
 */
// ── Jahresverlaufspläne der Fachschaften (BD, 0.59) ─────────────────────────

async function _verlaufsplan(pfad, { method = 'GET', body } = {}, fehltext) {
  const res = await fetch(`${BASE}/context/verlaufsplaene${pfad}`, {
    method,
    credentials: 'include',
    headers: body ? { 'Content-Type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  })
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    const detail = typeof data.detail === 'string' ? data.detail : fehltext
    throw new ApiError(res.status, detail)
  }
  return res.status === 204 ? null : res.json()
}

/** Pläne eines Fachs (oder alle), mit laufendem Schuljahr und `darf_anlegen`. */
export function getVerlaufsplaene(subjectId) {
  const q = subjectId != null ? `?subject_id=${encodeURIComponent(subjectId)}` : ''
  return _verlaufsplan(q, {}, 'Jahresverlaufspläne konnten nicht geladen werden')
}

export function getVerlaufsplan(id) {
  return _verlaufsplan(`/${id}`, {}, 'Jahresverlaufsplan konnte nicht geladen werden')
}

/**
 * Plan als PDF, DOCX oder ODT herunterladen (BD Teil B, Schritt 7). Den Dateinamen setzt der Server.
 */
export async function exportVerlaufsplan(id, format) {
  const res = await fetch(`${BASE}/context/verlaufsplaene/${id}/export?format=${format}`, { credentials: 'include' })
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    throw new ApiError(res.status, typeof data.detail === 'string' ? data.detail : 'Export fehlgeschlagen')
  }
  const name = /filename="([^"]+)"/.exec(res.headers.get('content-disposition') ?? '')?.[1] ?? `jahresverlaufsplan.${format}`
  const url = URL.createObjectURL(await res.blob())
  const a = document.createElement('a')
  a.href = url
  a.download = name
  a.click()
  URL.revokeObjectURL(url)
}

/** Neuer Plan als Entwurf: `{subject_id, stufe, schuljahr, raster?, abschnitte?}`. */
export function createVerlaufsplan(daten) {
  return _verlaufsplan('', { method: 'POST', body: daten }, 'Jahresverlaufsplan konnte nicht angelegt werden')
}

/** Den ganzen Plan speichern: `{abschnitte, raster}`. */
export function saveVerlaufsplan(id, daten) {
  return _verlaufsplan(`/${id}`, { method: 'PUT', body: daten }, 'Jahresverlaufsplan konnte nicht gespeichert werden')
}

export function beschliesseVerlaufsplan(id) {
  return _verlaufsplan(`/${id}/beschliessen`, { method: 'POST' }, 'Beschluss konnte nicht vermerkt werden')
}

/** Als Entwurf in ein anderes (späteres) Schuljahr übernehmen; Antwort mit `kapitel_entfallen`. */
export function uebernehmeVerlaufsplan(id, schuljahr) {
  return _verlaufsplan(`/${id}/uebernehmen`, { method: 'POST', body: { schuljahr } }, 'Plan konnte nicht übernommen werden')
}

export function deleteVerlaufsplan(id) {
  return _verlaufsplan(`/${id}`, { method: 'DELETE' }, 'Jahresverlaufsplan konnte nicht gelöscht werden')
}

/** Eine weitere Variante als Kopie dieses Plans (Name Pflicht, BJ F5). */
export function legeVerlaufsplanVarianteAn(id, name) {
  return _verlaufsplan(`/${id}/variante`, { method: 'POST', body: { name } }, 'Variante konnte nicht angelegt werden')
}

/** Diese Variante wird die Standardvariante ihres Satzes. */
export function setzeVerlaufsplanStandard(id) {
  return _verlaufsplan(`/${id}/standard`, { method: 'POST' }, 'Standardvariante konnte nicht gesetzt werden')
}

export async function getQuerverweise(kompetenzIds) {
  const res = await fetch(`${BASE}/context/querverweise`, {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ kompetenz_ids: kompetenzIds }),
  })
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    throw new ApiError(res.status, data.detail ?? 'Querverweise konnten nicht geladen werden')
  }
  return res.json()
}

export async function aufloesenCurriculumBegriffe(curriculumId, namen) {
  const res = await fetch(`${BASE}/context/curricula/${curriculumId}/begriffe/aufloesen`, {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ namen }),
  })
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    throw new ApiError(res.status, data.detail ?? 'Begriffe konnten nicht geprüft werden')
  }
  return res.json()
}

/** Download der fehlenden Begriffe: `txt` (Liste) oder `zip` (Gerüste) — gespeicherter Stand (0.44, AQ). */
export function fehlendeBegriffeUrl(curriculumId, format) {
  return `${BASE}/context/curricula/${curriculumId}/begriffe/fehlend?format=${format}`
}

/** Fachmethoden, die in den Curricula des Fachs schon stehen: `[{name, anzahl}]` (0.44, AQ). */
export async function getCurriculumFachmethoden(curriculumId, q = '') {
  const res = await fetch(
    `${BASE}/context/curricula/${curriculumId}/fachmethoden?q=${encodeURIComponent(q)}`,
    { credentials: 'include' },
  )
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    throw new ApiError(res.status, data.detail ?? 'Fachmethoden konnten nicht geladen werden')
  }
  return res.json()
}

/** Übersicht vor dem Veröffentlichen eines Entwurfs (0.45). */
export async function getVeroeffentlichenUebersicht(curriculumId, ersetzen = null) {
  const q = ersetzen ? `?ersetzen=${encodeURIComponent(ersetzen)}` : ''
  const res = await fetch(`${BASE}/context/curricula/${curriculumId}/publish${q}`, { credentials: 'include' })
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    throw new ApiError(res.status, data.detail ?? 'Übersicht konnte nicht geladen werden')
  }
  return res.json()
}

/**
 * Veröffentlicht einen Entwurf; eine Kopie ersetzt ihren Vorgänger (0.45). `ersetzen`: ein
 * veröffentlichtes Curriculum derselben Stufe und Fassung, das der Entwurf ersetzt (0.64).
 */
export async function veroeffentlicheCurriculum(curriculumId, ersetzen = null) {
  const q = ersetzen ? `?ersetzen=${encodeURIComponent(ersetzen)}` : ''
  const res = await fetch(`${BASE}/context/curricula/${curriculumId}/publish${q}`, {
    method: 'POST',
    credentials: 'include',
  })
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    const text = typeof data.detail === 'string' ? data.detail : data.detail?.nachricht
    throw new ApiError(res.status, text ?? 'Veröffentlichen fehlgeschlagen')
  }
  return res.json()
}

/**
 * Was an einem veröffentlichten Curriculum hängt, bevor es archiviert wird (Hilfe-Durchsicht D,
 * Schritt 5): `{ einheiten: [{gruppe, kapitel}], verlaufsplaene: [{id, titel, schuljahr}],
 * darf_archivieren, wer_veroeffentlicht }`.
 */
export async function getArchivierenUebersicht(curriculumId) {
  const res = await fetch(`${BASE}/context/curricula/${curriculumId}/archive`, { credentials: 'include' })
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    throw new ApiError(res.status, data.detail ?? 'Übersicht konnte nicht geladen werden')
  }
  return res.json()
}

/** Archiviert ein veröffentlichtes Curriculum samt Kapiteln und Lernsequenzen. */
export async function archiviereCurriculum(curriculumId) {
  const res = await fetch(`${BASE}/context/curricula/${curriculumId}/archive`, {
    method: 'POST',
    credentials: 'include',
  })
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    throw new ApiError(res.status, data.detail ?? 'Archivieren fehlgeschlagen')
  }
  return res.json()
}

/** Rückgängig im Curriculum-Editor (0.46): `{ anzahl, letzter: { zeit, grund, von_mir } | null }`. */
export async function getCurriculumVerlauf(curriculumId) {
  const res = await fetch(`${BASE}/context/curricula/${curriculumId}/history`, { credentials: 'include' })
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    throw new ApiError(res.status, data.detail ?? 'Verlauf konnte nicht geladen werden')
  }
  return res.json()
}

/** Hält den Stand vor dem Speichern fest; gibt den neuen Verlauf zurück. */
export async function sichereCurriculum(curriculumId) {
  const res = await fetch(`${BASE}/context/curricula/${curriculumId}/history`, {
    method: 'POST',
    credentials: 'include',
  })
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    throw new ApiError(res.status, data.detail ?? 'Stand konnte nicht gesichert werden — nichts gespeichert')
  }
  return res.json()
}

/** Nimmt die letzte Speicherung zurück; gibt `{ zurueckgenommen, anzahl, letzter }` zurück. */
export async function nimmCurriculumZurueck(curriculumId) {
  const res = await fetch(`${BASE}/context/curricula/${curriculumId}/undo`, {
    method: 'POST',
    credentials: 'include',
  })
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    throw new ApiError(res.status, data.detail ?? 'Zurücknehmen fehlgeschlagen')
  }
  return res.json()
}

/**
 * „Als Entwurf kopieren“ (0.45). Gibt `{id}` zurück; gibt es schon einen Entwurf, `{id, schon: true}`.
 */
export async function kopiereCurriculumAlsEntwurf(curriculumId) {
  const res = await fetch(`${BASE}/context/curricula/${curriculumId}/copy`, {
    method: 'POST',
    credentials: 'include',
  })
  const data = await res.json().catch(() => ({}))
  if (res.status === 409 && data.detail?.entwurf_id) return { id: data.detail.entwurf_id, schon: true }
  if (!res.ok) throw new ApiError(res.status, data.detail?.message ?? data.detail ?? 'Kopieren fehlgeschlagen')
  return data
}

/** Abdeckung der Kompetenzen des Bands (0.45): IK verknüpft/partiell/fehlt, PK-Nutzung. */
export async function getCurriculumAbdeckung(curriculumId) {
  const res = await fetch(`${BASE}/context/curricula/${curriculumId}/coverage`, {
    credentials: 'include',
  })
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    throw new ApiError(res.status, data.detail ?? 'Abdeckung konnte nicht geladen werden')
  }
  return res.json()
}

async function _jsonOderFehler(res, meldung) {
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    throw new ApiError(res.status, data.detail ?? meldung)
  }
  return res.json()
}

/** Curricula eines Fachs nach Fassung und Band des Bildungsplans (0.46). */
export async function getCurriculaNachBaendern(subjectId) {
  const res = await fetch(`${BASE}/context/curricula/by-subject/${subjectId}/overview`, { credentials: 'include' })
  return _jsonOderFehler(res, 'Curricula konnten nicht geladen werden')
}

/**
 * Archivierte Curricula eines Fachs als Vorlagen (Hilfe-Durchsicht D, 5.1b). Leer für alle, die
 * nicht kopieren dürfen; `entwurf_id`, wenn es schon einen offenen Entwurf daraus gibt.
 */
export async function getArchivierteCurricula(subjectId) {
  const res = await fetch(`${BASE}/context/curricula/by-subject/${subjectId}/archived`, { credentials: 'include' })
  return _jsonOderFehler(res, 'Archivierte Curricula konnten nicht geladen werden')
}

/** Abdeckung der IK eines Bands über alle ihm zugeordneten Curricula (0.46). */
export async function getBandAbdeckung(subjectId, bpVersion, band, entwuerfe = false) {
  const q = new URLSearchParams({ bp_version: bpVersion, band, entwuerfe: entwuerfe ? 'true' : 'false' })
  const res = await fetch(`${BASE}/context/curricula/by-subject/${subjectId}/band-coverage?${q}`, {
    credentials: 'include',
  })
  return _jsonOderFehler(res, 'Abdeckung konnte nicht geladen werden')
}

/** Schulweite Übersicht einer Leitlinie oder Leitperspektive (0.53, Päckchen AU). */
export async function getLeitlinienUebersicht(nodeId, nurVeroeffentlicht = false) {
  const q = new URLSearchParams({ nur_veroeffentlicht: nurVeroeffentlicht ? 'true' : 'false' })
  const res = await fetch(`${BASE}/context/leitlinien/${nodeId}/uebersicht?${q}`, { credentials: 'include' })
  return _jsonOderFehler(res, 'Übersicht konnte nicht geladen werden')
}

/** Abdeckung der PK einer Fassung über alle Curricula des Fachs in ihr (0.46, Schritt 9). */
export async function getPkAbdeckung(subjectId, bpVersion, entwuerfe = false) {
  const q = new URLSearchParams({ bp_version: bpVersion, entwuerfe: entwuerfe ? 'true' : 'false' })
  const res = await fetch(`${BASE}/context/curricula/by-subject/${subjectId}/pk-coverage?${q}`, {
    credentials: 'include',
  })
  return _jsonOderFehler(res, 'Abdeckung konnte nicht geladen werden')
}

/** Abdeckung als PDF herunterladen (0.46): mit `band` die IK des Bands, ohne die PK der Fassung. */
export async function exportAbdeckung(subjectId, bpVersion, band, { entwuerfe = false, nurLuecken = false } = {}) {
  const q = new URLSearchParams({
    bp_version: bpVersion, entwuerfe: entwuerfe ? 'true' : 'false',
    nur_luecken: nurLuecken ? 'true' : 'false', format: 'pdf',
  })
  if (band) q.set('band', band)
  const pfad = band ? 'band-coverage' : 'pk-coverage'
  const res = await fetch(`${BASE}/context/curricula/by-subject/${subjectId}/${pfad}?${q}`, {
    credentials: 'include',
  })
  if (!res.ok) {
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Export fehlgeschlagen')
  }
  const name = /filename="([^"]+)"/.exec(res.headers.get('content-disposition') ?? '')?.[1] ?? 'abdeckung.pdf'
  const url = URL.createObjectURL(await res.blob())
  const a = document.createElement('a')
  a.href = url
  a.download = name
  a.click()
  URL.revokeObjectURL(url)
}

/** Band eines Curriculums und die Bänder zur Wahl (nur bei parallelen Bändern gefüllt). */
export async function getCurriculumBand(curriculumId) {
  const res = await fetch(`${BASE}/context/curricula/${curriculumId}/band`, { credentials: 'include' })
  return _jsonOderFehler(res, 'Band konnte nicht geladen werden')
}

export async function updateCurriculumMeta(curriculumId, { title, jahrgangsstufe, quelle } = {}) {
  // Titel und Jahrgangsband ändern. Bewusst NICHT über updateContextNode: Das Band steht
  // auch in min_grade/max_grade und in den import_keys des ganzen Baums — der eigene
  // Endpunkt zieht beides nach. Die BP-Edition ist hier nicht änderbar (→ relink).
  const body = {}
  if (title !== undefined) body.title = title
  if (jahrgangsstufe !== undefined) body.jahrgangsstufe = jahrgangsstufe
  // Quelle (Hilfe-Durchsicht D, 5.4): leer entfernt sie.
  if (quelle !== undefined) body.quelle = quelle
  const res = await fetch(`${BASE}/context/curricula/${curriculumId}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    credentials: 'include',
    body: JSON.stringify(body),
  })
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    throw new ApiError(res.status, data.detail ?? 'Änderung fehlgeschlagen')
  }
  return res.json()
}

export async function relinkCurriculum(curriculumId, apply = false) {
  // Curriculum auf die aktuelle BP-Edition aktualisieren.
  // apply=false → Vorschau-Plan; apply=true → anwenden (in-place bzw. Kopie bei Band-Split).
  const res = await fetch(
    `${BASE}/context/curricula/${curriculumId}/relink?apply=${apply ? 'true' : 'false'}`,
    { method: 'POST', credentials: 'include' },
  )
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    throw new ApiError(res.status, data.detail ?? 'Aktualisierung fehlgeschlagen')
  }
  return res.json()
}

/**
 * Vernetzung der Fächer (BE, Teil A): Zeitachse eines Fachs. `fach` = Kürzel oder Kennung;
 * `schuljahr` (etwa „2027/28“) oder `weg` (Bezugsstufe), nicht beides; `entwuerfe`.
 */
export async function getVernetzung({ fach, schuljahr = null, weg = null, entwuerfe = false }) {
  const params = new URLSearchParams({ fach: String(fach) })
  if (schuljahr) params.set('schuljahr', schuljahr)
  if (weg != null) params.set('weg', String(weg))
  if (entwuerfe) params.set('entwuerfe', 'true')
  const res = await fetch(`${BASE}/context/vernetzung?${params}`, { credentials: 'include' })
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    throw new ApiError(res.status, data.detail ?? 'Vernetzung konnte nicht geladen werden')
  }
  return res.json()
}

/** Vernetzung, Teil B (0.67): Fach × Fach einer Klassenstufe; `schuljahr` wie bei der Zeitachse. */
export async function getVernetzungMatrix({ stufe, schuljahr = null, entwuerfe = false }) {
  const params = new URLSearchParams({ stufe: String(stufe) })
  if (schuljahr) params.set('schuljahr', schuljahr)
  if (entwuerfe) params.set('entwuerfe', 'true')
  const res = await fetch(`${BASE}/context/vernetzung/matrix?${params}`, { credentials: 'include' })
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    throw new ApiError(res.status, data.detail ?? 'Übersicht konnte nicht geladen werden')
  }
  return res.json()
}

/** Die Zeitachse als PDF (BE, Schritt 7): `anfrage` aus `pdfAnfrage()` in `$lib/zeitachse_svg.js`. */
export async function ladeVernetzungPdf(anfrage) {
  const res = await fetch(`${BASE}/context/vernetzung/pdf`, {
    method: 'POST', credentials: 'include',
    headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(anfrage),
  })
  if (!res.ok) {
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'PDF konnte nicht erstellt werden')
  }
  const name = /filename="([^"]+)"/.exec(res.headers.get('content-disposition') ?? '')?.[1] ?? 'vernetzung.pdf'
  const url = URL.createObjectURL(await res.blob())
  const a = document.createElement('a')
  a.href = url
  a.download = name
  a.click()
  URL.revokeObjectURL(url)
}

/** Absprachen mit anderen Fächern (0.63, AY Teil 2): je Kapitel `eigene` und `von_aussen`, dazu `fach`. */
export async function getCurriculumAbsprachen(curriculumId) {
  const res = await fetch(`${BASE}/context/curricula/${curriculumId}/absprachen`, { credentials: 'include' })
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    throw new ApiError(res.status, data.detail ?? 'Absprachen konnten nicht geladen werden')
  }
  return res.json()
}

export async function getCurriculaBySubject(subjectId) {
  const res = await fetch(`${BASE}/context/curricula/by-subject/${subjectId}`, {
    credentials: 'include'
  })
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    throw new ApiError(res.status, data.detail ?? 'Fehler beim Laden der Curricula')
  }
  return res.json()
}

export async function getFachplanBySubject(subjectId, band = null, bpVersion = null) {
  const params = new URLSearchParams()
  if (band) {
    params.set('min_grade', band.min_grade)
    params.set('max_grade', band.max_grade)
    params.set('niveau', band.niveau)
  }
  if (bpVersion) params.set('bp_version', bpVersion)
  const qs = params.toString()
  const url = `${BASE}/context/fachplan/by-subject/${subjectId}${qs ? '?' + qs : ''}`
  const res = await fetch(url, { credentials: 'include' })
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    throw new ApiError(res.status, data.detail ?? 'Fehler beim Laden des Bildungsplans')
  }
  return res.json()
}

// Edge API-Funktionen
export async function createEdge(payload) {
  const res = await fetch(`${BASE}/context/edges`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    credentials: 'include',
    body: JSON.stringify(payload)
  })
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    throw new ApiError(res.status, data.detail ?? 'Fehler beim Erstellen der Kante')
  }
  return res.json()
}

export async function deleteEdge(edgeId) {
  const res = await fetch(`${BASE}/context/edges/${edgeId}`, {
    method: 'DELETE',
    credentials: 'include'
  })
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    throw new ApiError(res.status, data.detail ?? 'Fehler beim Löschen der Kante')
  }
}

export async function getNodeEdges(nodeId, relation = null) {
  const url = new URL(`${BASE}/context/nodes/${nodeId}/edges`, location.href)
  if (relation) {
    url.searchParams.set('relation', relation.join(','))
  }
  const res = await fetch(url.toString(), { credentials: 'include' })
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    throw new ApiError(res.status, data.detail ?? 'Fehler beim Laden der Kanten')
  }
  return res.json()
}

/** Legt eine Kante an. Idempotent — dieselbe Kante zweimal ergibt dieselbe. */
export async function createContextEdge(payload) {
  const res = await fetch(`${BASE}/context/edges`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    credentials: 'include',
    body: JSON.stringify(payload),
  })
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    throw new ApiError(res.status, data.detail ?? 'Fehler beim Verknüpfen')
  }
  return res.json()
}

/** Entfernt eine Kante — **nur** die Kante, nie einen Knoten. */
export async function deleteContextEdge(edgeId) {
  const res = await fetch(`${BASE}/context/edges/${edgeId}`, {
    method: 'DELETE',
    credentials: 'include',
  })
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    throw new ApiError(res.status, data.detail ?? 'Fehler beim Entfernen der Verknüpfung')
  }
}

// Curriculum Create
export async function createCurriculum(payload) {
  const res = await fetch(`${BASE}/context/curricula/new`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    credentials: 'include',
    body: JSON.stringify(payload)
  })
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    throw new ApiError(res.status, data.detail ?? 'Fehler beim Erstellen des Curriculums')
  }
  return res.json()
}

// ============================================================================
// KS-Phase-6 Schritt 5a: Curriculum Import API
// ============================================================================

export async function getFachplaene() {
    const res = await fetch(
        // Auch kommende Fassungen (0.46): Curricula entstehen vor dem Wechsel.
        `${BASE}/context/nodes?content_type=fachplan&status=active&status=upcoming`,
        { credentials: 'include' }
    )
    if (!res.ok) throw new ApiError(res.status, 'Fehler beim Laden der Bildungspläne')
    return res.json()
}

/**
 * Curriculum aus YAML (0.56, Päckchen BA): Vorschau. Der echte Import als Entwurf, danach
 * verworfen. Gibt die Vorschau zurück (`ok`, `fehler`, `warnungen`, `kapitel`, `summen`,
 * `vorhanden`, `ersetzen`) — auch bei Fehlern in der Datei.
 */
export async function pruefeCurriculumYaml(yaml, ersetzen = null) {
  const res = await fetch(`${BASE}/context/curricula/import/pruefen`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    credentials: 'include',
    body: JSON.stringify({ yaml, ersetzen }),
  })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) throw new ApiError(res.status, _yamlFehlertext(res.status, data))
  return data
}

/**
 * Curriculum aus YAML anlegen — immer als Entwurf. Gibt die Vorschau mit `id` zurück. Hat die
 * Datei Fehler (`422`), kommt die Vorschau mit den Fehlern zurück statt einer Ausnahme.
 */
export async function importiereCurriculumYaml(yaml, ersetzen = null) {
  const res = await fetch(`${BASE}/context/curricula/import`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    credentials: 'include',
    body: JSON.stringify({ yaml, ersetzen }),
  })
  const data = await res.json().catch(() => ({}))
  if (res.status === 422 && data.detail && typeof data.detail === 'object' && 'fehler' in data.detail) {
    return data.detail
  }
  if (!res.ok) throw new ApiError(res.status, _yamlFehlertext(res.status, data))
  return data
}

function _yamlFehlertext(status, data) {
  if (status === 422) return 'Die Datei ist zu groß (höchstens 200 000 Zeichen).'
  if (typeof data.detail === 'string') return data.detail
  return 'Prüfen fehlgeschlagen'
}

/**
 * Curriculum-Vorlagen gesammelt prüfen (0.62, BH, nur Admins): `dateien` = [{name, yaml}].
 * Antwort: `dateien` (je Datei die Vorschau plus `datei`, `art`, `ersetzt_titel`) und `zahlen`.
 */
export async function pruefeCurriculumVorlagen(dateien) {
  return _curriculumStapel('/context/curricula/import/stapel/pruefen', dateien)
}

/** Dasselbe, und aus jeder fehlerfreien Datei entsteht ein Entwurf (mit `id`). */
export async function importiereCurriculumVorlagen(dateien) {
  return _curriculumStapel('/context/curricula/import/stapel', dateien)
}

async function _curriculumStapel(pfad, dateien) {
  const res = await fetch(`${BASE}${pfad}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    credentials: 'include',
    body: JSON.stringify({ dateien }),
  })
  const data = await res.json().catch(() => ({}))
  if (res.ok) return data
  let text = 'Prüfen fehlgeschlagen'
  if (res.status === 413) text = 'Die Dateien sind zusammen zu groß für den Server — bitte in mehreren Durchgängen.'
  else if (typeof data.detail === 'string') text = data.detail
  else if (Array.isArray(data.detail) && data.detail[0]?.msg) text = data.detail[0].msg.replace(/^Value error, /, '')
  throw new ApiError(res.status, text)
}

// `createCurriculumFromDraft` stand hier und rief `POST /context/curricula` auf. Beides
// am 2026-08-08 entfernt: Der Endpunkt committete nicht, wurde von keiner Seite benutzt
// und doppelte den Admin-Weg über `scripts/import_curriculum.py`. Curricula entstehen in
// der Oberfläche über `createCurriculum` (→ `/curricula/new`) und den Editor.

/**
 * Lädt ein Curriculum als YAML oder PDF herunter.
 * @param {string} curriculumId - UUID des Curriculums
 * @param {string} filename - Dateiname für den Download
 * @param {'yaml'|'pdf'|'docx'|'odt'} format - Exportformat
 */
export async function exportCurriculum(curriculumId, filename, format = 'yaml') {
    const res = await fetch(`${BASE}/context/curricula/${curriculumId}/export?format=${format}`, {
        credentials: 'include',
    })
    if (!res.ok)
        throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Export fehlgeschlagen')
    const blob = await res.blob()
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = filename
    a.click()
    URL.revokeObjectURL(url)
}

// ── Archiv: frühere Unterrichtsgruppen ────────────────────────────────────────

// Gruppen, in denen ich Eigenes habe, ohne noch Mitglied zu sein. Anker ist der
// Inhalt, nicht die Mitgliedschaft — die ist mit dem Schuljahreswechsel weg.
export async function getFormerGroups(subjectId = null) {
    const query = subjectId != null ? `?subject_id=${subjectId}` : ''
    const res = await fetch(`${BASE}/archive/groups${query}`, { credentials: 'include' })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Archiv konnte nicht geladen werden')
    return res.json()
}

// Die nachgetragenen Kosten einer Konversation. Der Chat wartet beim Streamende
// nicht mehr auf die SpendLogs — der Betrag kommt per Hintergrundaufgabe und wird
// hiermit abgeholt. Bewusst schlank: Diese Abfrage läuft nach jeder Antwort.
export async function getConversationCosts(conversationId) {
    const res = await fetch(`${BASE}/conversations/${conversationId}/costs`, { credentials: 'include' })
    if (!res.ok) throw new ApiError(res.status, 'Kosten konnten nicht geladen werden')
    return res.json()
}

// ── Unterrichtsplanung ────────────────────────────────────────────────────────

// Gruppen, in denen ich Lehrkraft bin, mit `aktuell` und Fach-Slug — für das Menü „Planung“ (0.42).
export async function getPlanungsgruppen() {
    const res = await fetch(`${BASE}/planning/groups`, { credentials: 'include' })
    if (!res.ok) throw new ApiError(res.status, 'Gruppen konnten nicht geladen werden')
    return (await res.json()).items ?? []
}

// Archiv der Planung (0.42): Gruppen, dann Einheiten und Stunden einer Gruppe — immer lesend.
// Kopieren als Vorlage (0.42): Stunde in eine Einheit, Einheit samt Stunden — in eine aktuelle
// Gruppe desselben Fachs. Antwort mit `meldungen` (was nicht oder umgestellt übernommen wurde).
async function kopiere(pfad, body) {
    const res = await fetch(`${BASE}${pfad}`, {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
    })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Kopieren ist fehlgeschlagen')
    return res.json()
}

export function copyLesson(nodeId, body) {
    return kopiere(`/planning/lessons/${nodeId}/copy`, body)
}

export function copyUnit(nodeId, body) {
    return kopiere(`/planning/units/${nodeId}/copy`, body)
}

export async function getPlanungsArchiv() {
    const res = await fetch(`${BASE}/planning/archive`, { credentials: 'include' })
    if (!res.ok) throw new ApiError(res.status, 'Archiv konnte nicht geladen werden')
    return (await res.json()).items ?? []
}

export async function getPlanungsArchivGruppe(groupId) {
    const res = await fetch(`${BASE}/planning/archive/groups/${groupId}`, { credentials: 'include' })
    if (!res.ok) {
        throw new ApiError(res.status, res.status === 404
            ? 'Diese Gruppe gibt es im Archiv nicht.' : 'Archiv konnte nicht geladen werden')
    }
    return res.json()
}

// Einheitenansicht des Planers (0.42.3): Einheiten mit Stunden, mit oder ohne Termin —
// dieselbe Form wie das Archiv einer Gruppe.
/** Absprachen mit anderen Fächern an den Kapiteln der Einheiten (0.64, AY Teil 2): je Einheit `{eigene, von_aussen}`. */
export async function getGruppenAbsprachen(groupId) {
    const res = await fetch(`${BASE}/planning/groups/${groupId}/absprachen`, { credentials: 'include' })
    if (!res.ok) throw new ApiError(res.status, 'Die Absprachen konnten nicht geladen werden')
    return res.json()
}

export async function getGruppenInhalt(groupId) {
    const res = await fetch(`${BASE}/planning/groups/${groupId}/inhalt`, { credentials: 'include' })
    if (!res.ok) throw new ApiError(res.status, 'Die Einheiten konnten nicht geladen werden')
    return res.json()
}

/**
 * Jahresverlaufsplan der Fachschaft für Fach, Stufe und laufendes Schuljahr der Gruppe (BD Teil B):
 * `{schuljahr, subject_id, stufe, grund, plan, abschnitt_je_woche}`.
 */
export async function getVerlaufsplanDerGruppe(groupId) {
    const res = await fetch(`${BASE}/planning/groups/${groupId}/verlaufsplan`, { credentials: 'include' })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Jahresverlaufsplan konnte nicht geladen werden')
    return res.json()
}

async function _verlaufsplanGruppe(groupId, pfad, { method = 'GET', body } = {}, fehltext) {
    const res = await fetch(`${BASE}/planning/groups/${groupId}/verlaufsplan/${pfad}`, {
        method,
        credentials: 'include',
        headers: body ? { 'Content-Type': 'application/json' } : undefined,
        body: body ? JSON.stringify(body) : undefined,
    })
    if (!res.ok) {
        const data = await res.json().catch(() => ({}))
        throw new ApiError(res.status, typeof data.detail === 'string' ? data.detail : fehltext)
    }
    return res.json()
}

/** Was „Einheiten aus dem Jahresverlaufsplan anlegen“ täte, je Abschnitt (BD Teil B, Schritt 3). */
export function getVerlaufsplanVorschau(groupId) {
    return _verlaufsplanGruppe(groupId, 'vorschau', {}, 'Vorschau konnte nicht geladen werden')
}

/** Legt die Einheiten an; `{lauf_id, einheiten, stunden}`. */
export function legeVerlaufsplanEinheitenAn(groupId) {
    return _verlaufsplanGruppe(groupId, 'anlegen', { method: 'POST' }, 'Einheiten konnten nicht angelegt werden')
}

/** Nimmt einen Lauf zurück, solange seine Einheiten keine Stunden haben. */
/** Die Variante der Gruppe wählen; `null` = Standardvariante. Antwort wie `getVerlaufsplanDerGruppe`. */
export function setzeVerlaufsplanVariante(groupId, verlaufsplanId) {
    return _verlaufsplanGruppe(groupId, 'variante', { method: 'PUT', body: { verlaufsplan_id: verlaufsplanId } }, 'Variante konnte nicht gewählt werden')
}

export function nimmVerlaufsplanLaufZurueck(groupId, laufId) {
    return _verlaufsplanGruppe(groupId, 'rueckgaengig', { method: 'POST', body: { lauf_id: laufId } }, 'Rückgängig ging nicht')
}

export async function getPlanningOverview(groupId) {
    const res = await fetch(`${BASE}/planning/groups/${groupId}/overview`, { credentials: 'include' })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Planungsübersicht konnte nicht geladen werden')
    return res.json()
}

// Wo die Gruppe gerade steht — laufende/nächste Einheit, letzte und nächste Stunden.
// Eigener, schlanker Endpunkt: `overview` lädt für dieselbe Auskunft zusätzlich
// Wochenmuster, alle Einheiten, die Bilanz und den ganzen Schuljahreskalender.
export async function getPlanningJetzt(groupId) {
    const res = await fetch(`${BASE}/planning/groups/${groupId}/jetzt`, { credentials: 'include' })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Planungsstand konnte nicht geladen werden')
    return res.json()
}

export async function getPlanningOverhang(groupId) {
    const res = await fetch(`${BASE}/planning/groups/${groupId}/overhang`, { credentials: 'include' })
    if (!res.ok) return []
    return res.json()
}

/** Was der Stundenplan-Abgleich in dieser Gruppe gemeldet hat und noch offen ist (Schritt 5). */
export async function getStundenplanHinweise(groupId) {
    const res = await fetch(`${BASE}/planning/groups/${groupId}/stundenplan-hinweise`, { credentials: 'include' })
    if (!res.ok) return []
    return res.json()
}

export async function updateSlot(slotId, updates) {
    const res = await fetch(`${BASE}/planning/slots/${slotId}`, {
        method: 'PATCH',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(updates),
    })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Die Stunde konnte nicht geändert werden')
    return res.json()
}

// Doppelstunde in zwei Einzelstunden teilen (0.19). → { slots: [erste, zweite] }.
// 409, wenn es keine Doppelstunde ist oder sich der Termin seit dem Lesen geändert hat.
export async function teileSlot(slotId, expectedUpdatedAt = null) {
    const res = await fetch(`${BASE}/planning/slots/${slotId}/teilen`, {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ expected_updated_at: expectedUpdatedAt }),
    })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Teilen fehlgeschlagen')
    return res.json()
}

// Geteilte Doppelstunde wieder zusammenlegen — von jeder Hälfte aus (0.19). 409, solange
// die zweite Hälfte eigenen Inhalt trägt; `detail` sagt, welche Stunde.
export async function legeSlotZusammen(slotId, expectedUpdatedAt = null) {
    const res = await fetch(`${BASE}/planning/slots/${slotId}/zusammenlegen`, {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ expected_updated_at: expectedUpdatedAt }),
    })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Zusammenlegen fehlgeschlagen')
    return res.json()
}

export async function swapSlots(groupId, slotAId, slotBId) {
    const res = await fetch(`${BASE}/planning/groups/${groupId}/slots/swap`, {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ slot_a_id: slotAId, slot_b_id: slotBId }),
    })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Tausch fehlgeschlagen')
    return res.json()
}

export async function createUnit(groupId, data) {
    const res = await fetch(`${BASE}/planning/groups/${groupId}/units`, {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data),
    })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'UE konnte nicht erstellt werden')
    return res.json()
}

export async function updateUnit(groupId, nodeId, data) {
    const res = await fetch(`${BASE}/planning/groups/${groupId}/units/${nodeId}`, {
        method: 'PATCH',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data),
    })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'UE konnte nicht geändert werden')
    return res.json()
}

export async function deleteUnit(groupId, nodeId) {
    const res = await fetch(`${BASE}/planning/groups/${groupId}/units/${nodeId}`, {
        method: 'DELETE',
        credentials: 'include',
    })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'UE konnte nicht gelöscht werden')
}

export async function listUnits(groupId) {
    const res = await fetch(`${BASE}/planning/groups/${groupId}/units`, { credentials: 'include' })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'UEs konnten nicht geladen werden')
    return res.json()
}

export async function getGroupCurriculumChapters(groupId) {
    const res = await fetch(`${BASE}/planning/groups/${groupId}/curriculum-chapters`, { credentials: 'include' })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Curriculum-Kapitel konnten nicht geladen werden')
    return res.json()
}

export async function createLesson(unitNodeId, data) {
    const res = await fetch(`${BASE}/planning/units/${unitNodeId}/lessons`, {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data),
    })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Stunde konnte nicht erstellt werden')
    return res.json()
}

/**
 * Entwurf **vom Termin aus** anlegen — auch wenn der Termin noch zu keiner
 * Unterrichtseinheit gehört. Idempotent: Gibt es schon einen, kommt dieser zurück.
 */
/**
 * Die heutigen Fächer aus Schülersicht — **eigener Endpunkt**, nicht derselbe gefiltert.
 * Thema, Einheit und Entwurf stehen dort gar nicht erst drin.
 */
export async function getMeinTagSchueler() {
    const res = await fetch(`${BASE}/planning/mein-tag/schueler`, { credentials: 'include' })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Der Tag konnte nicht geladen werden')
    return res.json()
}

export async function createLessonForSlot(slotId) {
    const res = await fetch(`${BASE}/planning/slots/${slotId}/lesson`, {
        method: 'POST',
        credentials: 'include',
    })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Stunde konnte nicht erstellt werden')
    return res.json()
}

/**
 * Persönlichen Ausfall eintragen. `reichweite` ist `'gruppe'` oder `'tag'`;
 * `'tag'` trifft alle Unterrichtsgruppen der Lehrkraft an diesem Datum.
 */
export async function setzeAusfall({ datum, reichweite, groupId = null, notiz = null }) {
    const res = await fetch(`${BASE}/planning/absences`, {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ datum, reichweite, group_id: groupId, notiz }),
    })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Der Ausfall konnte nicht eingetragen werden')
    return res.json()
}

/** Einen eingetragenen Ausfall zurücknehmen — Angaben als Query, nicht als Rumpf. */
export async function nimmAusfallZurueck({ datum, reichweite, groupId = null }) {
    const p = new URLSearchParams({ datum, reichweite })
    if (groupId !== null) p.set('group_id', String(groupId))
    const res = await fetch(`${BASE}/planning/absences?${p}`, {
        method: 'DELETE',
        credentials: 'include',
    })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Der Ausfall konnte nicht zurückgenommen werden')
    return res.json()
}

export async function setWeekPattern(groupId, halbjahr, patterns) {
    const res = await fetch(`${BASE}/planning/groups/${groupId}/pattern`, {
        method: 'PUT',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ halbjahr, patterns }),
    })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Wochenmuster konnte nicht gespeichert werden')
    return res.json()
}

// `vorlaeufig` kennzeichnet die erzeugten Termine als Annahme — gebraucht für das
// zweite Halbjahr, das zu Schuljahresbeginn aus dem Raster des ersten entsteht.
// `dryRun` rechnet nur: Wie viele Stunden würden umgehängt, wie viele lägen danach auf
// dem Parkplatz? Ohne diese Zahlen ist die Rückfrage vor dem Neuaufbau eine Zumutung.
/** Eine Verlegung von Hand eintragen: die Stunde entfällt, der Zieltermin nimmt sie auf. */
export async function setzeVerlegung({ ursprung_id, ziel_datum, ziel_start_period, notiz = null }) {
    const res = await fetch(`${BASE}/planning/transfers`, {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ursprung_id, ziel_datum, ziel_start_period, notiz }),
    })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Die Verlegung konnte nicht eingetragen werden')
    return res.json()
}

/** Den Inhalt einer verlegten Stunde auf deren neuen Termin verschieben (ohne Assistent). */
export async function verlegtenInhaltVerschieben(slotId, toSlotId) {
    const res = await fetch(`${BASE}/planning/slots/${slotId}/inhalt-verschieben`, {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ to_slot_id: toSlotId }),
    })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Die Inhalte konnten nicht verschoben werden')
    return res.json()
}

/** Eine zusätzliche Stunde anlegen, die der Stundenplan nicht kennt — leer. */
export async function legeZusatztermin({ groupId, datum, start_period, notiz = null }) {
    const res = await fetch(`${BASE}/planning/extra-slots`, {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ group_id: groupId, datum, start_period, notiz }),
    })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Die Stunde konnte nicht angelegt werden')
    return res.json()
}

export async function generateSlots(groupId, halbjahr, regenerate = false, vorlaeufig = false, dryRun = false) {
    const res = await fetch(`${BASE}/planning/groups/${groupId}/slots/generate`, {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ halbjahr, regenerate, vorlaeufig, dry_run: dryRun }),
    })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Die Stunden konnten nicht erzeugt werden')
    return res.json()
}

export async function setGruppenAnzeigename(groupId, displayName) {
    const res = await fetch(`${BASE}/groups/teaching/${groupId}/name`, {
        method: 'PATCH',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ display_name: displayName }),
    })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Der Name konnte nicht gespeichert werden')
    return res.json()
}

export async function getUiLevels() {
    const res = await fetch(`${BASE}/ui/levels`, { credentials: 'include' })
    if (!res.ok) throw new ApiError(res.status, 'Darstellungsstufen konnten nicht geladen werden')
    return res.json()
}

/**
 * Den Jahrgang einer Unterrichtsgruppe festlegen — `null` nimmt die Festlegung zurück,
 * die Plattform leitet dann wieder aus Klasse oder Name ab.
 */
export async function setGruppenJahrgang(groupId, jahrgang) {
    const res = await fetch(`${BASE}/groups/teaching/${groupId}/jahrgang`, {
        method: 'PATCH',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ jahrgang }),
    })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Der Jahrgang konnte nicht gespeichert werden')
    return res.json()
}

/**
 * Gruppe beenden (`endetAm` als ISO-Datum) oder das Ende zurücknehmen (`null`) — BT.
 * Antwort mit `termine_entfernt` / `termine_zurueck`.
 */
export async function setGruppenEnde(groupId, endetAm) {
    const res = await fetch(`${BASE}/groups/teaching/${groupId}/ende`, {
        method: 'PATCH',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ endet_am: endetAm }),
    })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Das Ende konnte nicht gespeichert werden')
    return res.json()
}

export async function setGruppenSchuelerSichtbarkeit(groupId, sichtbar) {
    const res = await fetch(`${BASE}/groups/teaching/${groupId}/student-visible`, {
        method: 'PATCH',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ student_visible: sichtbar }),
    })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Die Freigabe konnte nicht gespeichert werden')
    return res.json()
}

export async function getAbWochen(halbjahr) {
    const res = await fetch(`${BASE}/planning/ab-wochen?halbjahr=${halbjahr}`, { credentials: 'include' })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'A-/B-Wochen konnten nicht geladen werden')
    return res.json()
}

export async function getBalance(groupId) {
    const res = await fetch(`${BASE}/planning/groups/${groupId}/balance`, { credentials: 'include' })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Bilanz konnte nicht geladen werden')
    return res.json()
}

export async function listSnapshots(groupId) {
    const res = await fetch(`${BASE}/planning/groups/${groupId}/snapshots`, { credentials: 'include' })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Verlauf konnte nicht geladen werden')
    return res.json()
}

export async function restoreSnapshot(snapshotId) {
    const res = await fetch(`${BASE}/planning/snapshots/${snapshotId}/restore`, {
        method: 'POST',
        credentials: 'include',
    })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Wiederherstellung fehlgeschlagen')
    return res.json()
}

export async function getLesson(nodeId) {
    const res = await fetch(`${BASE}/planning/lessons/${nodeId}`, { credentials: 'include' })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Stunde konnte nicht geladen werden')
    return res.json()
}

// Stundenentwurf löschen (0.42.4) — endgültig. 403 für Mitlehrkräfte, 409 wenn nachbereitet.
export async function deleteLesson(nodeId) {
    const res = await fetch(`${BASE}/planning/lessons/${nodeId}`, { method: 'DELETE', credentials: 'include' })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Stunde konnte nicht gelöscht werden')
}

export async function patchLesson(nodeId, updates) {
    const res = await fetch(`${BASE}/planning/lessons/${nodeId}`, {
        method: 'PATCH',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(updates),
    })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Stunde konnte nicht gespeichert werden')
    return res.json()
}

/**
 * Begriffe der Stunde aus ihren Phasentexten vorschlagen (0.18). Dauert einige Sekunden.
 * `erzwingen`: auch dann neu, wenn der Entwurf seit dem letzten Vorschlag gleich ist.
 * → `{vorschlag, fehler}`; bei `fehler` bleibt der bisherige Vorschlag stehen.
 */
export async function begriffeVorschlagen(nodeId, erzwingen = false) {
    const res = await fetch(`${BASE}/planning/lessons/${nodeId}/begriffe-vorschlagen?erzwingen=${erzwingen}`, {
        method: 'POST',
        credentials: 'include',
    })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Vorschlag fehlgeschlagen')
    return res.json()
}

export async function exportLesson(nodeId, format = 'md') {
    const res = await fetch(`${BASE}/planning/lessons/${nodeId}/export?format=${format}`, {
        credentials: 'include',
    })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Export fehlgeschlagen')
    return res.blob()
}

export async function createReview(slotId, payload) {
    const res = await fetch(`${BASE}/planning/slots/${slotId}/review`, {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
    })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Nachbereitung fehlgeschlagen')
    return res.json()
}

export async function deleteReview(slotId) {
    const res = await fetch(`${BASE}/planning/slots/${slotId}/review`, {
        method: 'DELETE',
        credentials: 'include',
    })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Undo fehlgeschlagen')
    return res.json()
}

export async function getReviewStatus(groupId) {
    const res = await fetch(`${BASE}/planning/groups/${groupId}/review-status`, {
        credentials: 'include',
    })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Review-Status konnte nicht geladen werden')
    return res.json()
}

// Admin: Nutzer-/Sitzungsverwaltung (Sicherheits-Audit #11 — Rollenentzug wirksam machen)
export async function getAdminUsers(role = null) {
  const url = new URL(`${BASE}/admin/users`, location.href);
  if (role) url.searchParams.set("role", role);
  const res = await fetch(url, { credentials: "include" });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json(); // { users: [{ pseudonym, roles, grade, last_login_at, revoked_all_before }] }
}

export async function revokeUserSessions(pseudonym) {
  const res = await fetch(`${BASE}/admin/users/${encodeURIComponent(pseudonym)}/revoke-sessions`, {
    method: "POST",
    credentials: "include",
  });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json(); // { ok, pseudonym, revoked_all_before }
}

// Admin: Audit-Log lesen (0.28) — nur lesend, Akteure als Pseudonym
export async function getAuditKatalog() {
  const res = await fetch(`${BASE}/admin/audit/katalog`, { credentials: "include" });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json(); // { kategorien: [{ name, bezeichnung, aufbewahrung_tage, ereignisse: [{ name, bezeichnung }] }] }
}

export async function getAuditLog(filter = {}) {
  const url = new URL(`${BASE}/admin/audit`, location.href);
  for (const [k, v] of Object.entries(filter)) {
    if (v !== null && v !== undefined && v !== "") url.searchParams.set(k, v);
  }
  const res = await fetch(url, { credentials: "include" });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail);
  return res.json(); // { eintraege, gesamt, seite, pro_seite }
}

// ── Artefaktbibliothek (Phase 18) ──────────────────────────────────────────────

// „In Bibliothek speichern": ein generiertes Bild dauerhaft ablegen.
export async function saveImageToLibrary(imageId, title = null) {
    const res = await fetch(`${BASE}/artifacts/from-image`, {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ image_id: imageId, title }),
    })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Speichern fehlgeschlagen')
    return res.json()
}

// „In Bibliothek speichern": ein gerendertes Diagramm ablegen. `kind` ∈ circuit|plot|smiles|mermaid.
// Alle werden serverseitig aus `source` neu gerendert (mermaid seit 0.36, Pele im Sidecar);
// ein SVG aus dem Browser schickt der Client nicht mehr mit.
// `messageId` belegt die Herkunft: Das Backend schlägt darüber das Anbietermodell nach.
// Bewusst nur die ID — ein vom Browser behaupteter Modellname hätte in einer
// Quellenangabe keinen Wert.
export async function saveDiagramToLibrary(kind, source, { title = null, messageId = null } = {}) {
    const res = await fetch(`${BASE}/artifacts/from-diagram`, {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ kind, source, title, message_id: messageId }),
    })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Speichern fehlgeschlagen')
    return res.json()
}

// Die eigene Bibliothek laden: { items: [...], used_bytes, quota_bytes }.
// Die eigene Bibliothek. `groupId`/`subjectId` verengen auf den Unterrichtsbezug —
// hergeleitet über den Chat, in dem das Artefakt entstand. `usedBytes`/`quotaBytes`
// in der Antwort beziehen sich immer auf die **ganze** Bibliothek, nie auf den Auszug.
export async function getLibrary({
    groupId = null, subjectId = null, limit = null, offset = 0,
    q = '', art = null, topic = null, baldAblaufend = false, alsBaustein = false, sort = null,
} = {}) {
    const params = new URLSearchParams()
    if (groupId != null) params.set('group_id', String(groupId))
    if (subjectId != null) params.set('subject_id', String(subjectId))
    if (limit != null) params.set('limit', String(limit))
    if (offset) params.set('offset', String(offset))
    // Seit 0.41: Suche, Art, Thema, Merkmale, Sortierung (Werkstatt).
    if (q) params.set('q', q)
    if (art) params.set('art', art)
    if (topic) params.set('topic', topic)
    if (baldAblaufend) params.set('bald_ablaufend', 'true')
    if (alsBaustein) params.set('als_baustein', 'true')
    if (sort) params.set('sort', sort)
    const query = params.toString()
    const res = await fetch(`${BASE}/artifacts${query ? `?${query}` : ''}`, { credentials: 'include' })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Werkstatt konnte nicht geladen werden')
    return res.json()
}

// Titel, Fach, Thema eines Produkts ändern (0.41). Nur gesendete Felder ändern sich;
// `null` bei Fach oder Thema entfernt es.
export async function updateArtefaktAngaben(artifactId, angaben) {
    const res = await fetch(`${BASE}/artifacts/${artifactId}`, {
        method: 'PATCH',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(angaben),
    })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Angaben konnten nicht gespeichert werden')
    return res.json()
}

// Produktansicht (0.41): Angaben eines Produkts ohne die Bytes — Herkunft, Exporte, Baustein.
export async function getProduktInfo(artifactId) {
    const res = await fetch(`${BASE}/artifacts/${artifactId}/info`, { credentials: 'include' })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Produkt konnte nicht geladen werden')
    return res.json()
}

// „Als Kopie speichern“ (nur Dokumente): neues Dokument mit gleichem Inhalt und gleichen Angaben.
export async function produktKopieren(artifactId) {
    const res = await fetch(`${BASE}/artifacts/${artifactId}/kopie`, { method: 'POST', credentials: 'include' })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Kopie konnte nicht angelegt werden')
    return res.json()
}

// Themen zum Vorschlagen: { eigene, einheiten } (Einheiten nur für Lehrkräfte).
export async function getThemenVorschlaege(subjectId = null) {
    const query = subjectId != null ? `?subject_id=${subjectId}` : ''
    const res = await fetch(`${BASE}/artifacts/topics${query}`, { credentials: 'include' })
    if (!res.ok) return { eigene: [], einheiten: [] }
    return res.json()
}

// Ein Artefakt löschen (Row + Datei).
export async function deleteArtifact(artifactId) {
    const res = await fetch(`${BASE}/artifacts/${artifactId}`, {
        method: 'DELETE',
        credentials: 'include',
    })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Löschen fehlgeschlagen')
    return res.json()
}

// ── Übernahme in den Wissensgraphen (AP8) ──────────────────────────────────────

// Vorbelegung des Übernahme-Formulars: welche Bausteinarten diese Rolle wählen darf,
// ob die Sichtbarkeit festliegt, und ob es den Baustein schon gibt.
export async function getBausteinVorschlag(artifactId) {
    const res = await fetch(`${BASE}/artifacts/${artifactId}/baustein`, { credentials: 'include' })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Vorschlag konnte nicht geladen werden')
    return res.json()
}

// „Als Baustein speichern". Gibt es den Baustein schon und hat sich etwas geändert,
// entsteht eine neue Fassung; der alte wandert ins Archiv (`ersetzt_node_id`).
export async function bausteinAusArtefakt(artifactId, payload) {
    const res = await fetch(`${BASE}/artifacts/${artifactId}/baustein`, {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
    })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Übernahme fehlgeschlagen')
    return res.json()
}

// ── Text-Dokumente / Material-Werkstatt (Phase 19) ─────────────────────────────

// Neues Markdown-Dokument anlegen (leer oder aus dem Chat promotet). Gibt u. a. { id } zurück.
export async function createDocument(title, markdown = '', { originConversationId = null, messageId = null } = {}) {
    const res = await fetch(`${BASE}/artifacts/document`, {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            title, markdown,
            origin_conversation_id: originConversationId,
            message_id: messageId,
        }),
    })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Dokument konnte nicht angelegt werden')
    return res.json()
}

// Ein Dokument zum Bearbeiten laden: { id, title, source, kind, ... }.
export async function getDocument(id) {
    const res = await fetch(`${BASE}/artifacts/${id}/document`, { credentials: 'include' })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Dokument konnte nicht geladen werden')
    return res.json()
}

// Ein Dokument überschreiben (Titel + Markdown).
export async function updateDocument(id, title, markdown) {
    const res = await fetch(`${BASE}/artifacts/${id}`, {
        method: 'PUT',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ title, markdown }),
    })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Speichern fehlgeschlagen')
    return res.json()
}

// Dokument exportieren und herunterladen (PDF/DOCX/ODT) — liefert einen Blob.
export async function getDocumentExportBlob(id, format) {
    const res = await fetch(`${BASE}/artifacts/${id}/export?format=${format}`, {
        method: 'POST',
        credentials: 'include',
    })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Export fehlgeschlagen')
    return res.blob()
}

// Dokument exportieren und als Artefakt in der Bibliothek behalten — liefert die Metadaten.
export async function saveDocumentExport(id, format) {
    const res = await fetch(`${BASE}/artifacts/${id}/export?format=${format}&save=true`, {
        method: 'POST',
        credentials: 'include',
    })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Export fehlgeschlagen')
    return res.json()
}

// Rohe Plot-Spec → `.ggb`-Datei (Blob) für den GeoGebra-Download direkt am Plot im Chat.
export async function getPlotGgbBlob(source, title = null) {
    const res = await fetch(`${BASE}/artifacts/ggb`, {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ source, title }),
    })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'GeoGebra-Export fehlgeschlagen')
    return res.blob()
}

export async function getHolidayProposal(schuljahr = null) {
  const query = schuljahr ? `?schuljahr=${encodeURIComponent(schuljahr)}` : "";
  const res = await fetch(`${BASE}/admin/holidays/proposal${query}`, {
    credentials: "include",
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(body?.detail || `Abruf fehlgeschlagen (${res.status})`);
  }
  return body;
}

/** Adresse für einen Download-Link (Stufe B, Schritt 6). Der Link trägt das Login-Cookie mit. */
export function exportUrl(pfad) {
  return `${BASE}${pfad}`;
}

/** Alle Schuljahre in der Datenbank, dazu die Pflichtjahre (Nachtrag 5a). */
export async function getSchuljahre() {
  const res = await fetch(`${BASE}/admin/holidays/schuljahre`, { credentials: "include" });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(body?.detail || `Abruf fehlgeschlagen (${res.status})`);
  }
  return body;
}

/** Ein Schuljahr direkt speichern — ohne Stundenplanquelle (Nachtrag 5a). */
export async function speichereSchuljahr(name, inhalt) {
  const res = await fetch(`${BASE}/admin/holidays/schuljahre/${name}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify(inhalt),
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = Array.isArray(body?.detail)
      ? body.detail.map((d) => d.msg).join(" · ")
      : body?.detail;
    throw new Error(detail || `Speichern fehlgeschlagen (${res.status})`);
  }
  return body;
}

/** Das kommende Schuljahr aus der Quelle anlegen (Stufe B, Schritt 5). */
export async function anlegenNaechstesSchuljahr(halbjahreswechsel) {
  const res = await fetch(`${BASE}/admin/holidays/next-year`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ halbjahreswechsel }),
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(body?.detail || `Anlegen fehlgeschlagen (${res.status})`);
  }
  return body;
}

/** Stichtag des laufenden Schuljahres, MM-TT (Stufe B, Schritt 5, F12). */
export async function setzeStichtag(stichtag) {
  const res = await fetch(`${BASE}/admin/holidays/stichtag`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ stichtag }),
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(body?.detail || `Speichern fehlgeschlagen (${res.status})`);
  }
  return body;
}

export async function applyHolidayProposal(boundsUebernehmen = true, schuljahr = null, halbjahreswechsel = null) {
  const res = await fetch(`${BASE}/admin/holidays/apply`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify({
      bounds_uebernehmen: boundsUebernehmen,
      schuljahr,
      halbjahreswechsel,
    }),
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(body?.detail || `Übernahme fehlgeschlagen (${res.status})`);
  }
  return body;
}

export async function getSyncStatus() {
  const res = await fetch(`${BASE}/calendar/sync/status`, { credentials: "include" });
  if (!res.ok) return { configured: false, kuerzel: null, letzter_lauf: null };
  return res.json();
}

// Was der Abgleich ändern würde, ohne zu schreiben (F, 0.80).
export async function getSyncPreview(wochen = 1) {
  const res = await fetch(`${BASE}/calendar/sync/preview?wochen=${wochen}`, { credentials: "include" });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(body?.detail || `Vorschau fehlgeschlagen (${res.status})`);
  }
  return body;
}

export async function runTimetableSync(wochen = 1) {
  const res = await fetch(`${BASE}/calendar/sync?wochen=${wochen}`, {
    method: "POST",
    credentials: "include",
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(body?.detail || `Abgleich fehlgeschlagen (${res.status})`);
  }
  return body;
}

// Die eigenen Stunden für heute und den nächsten Schultag (Startseite).
export async function getMeinTag() {
  const res = await fetch(`${BASE}/planning/mein-tag`, { credentials: "include" });
  if (!res.ok) throw new Error(`Der Tag konnte nicht geladen werden (${res.status})`);
  return res.json();
}

// ── Angebote für neue SSO-Unterrichtsgruppen ─────────────────────────────────

export async function getGroupOffers(mitIgnorierten = false) {
  const res = await fetch(`${BASE}/groups/offers?mit_ignorierten=${mitIgnorierten}`, {
    credentials: "include",
  });
  if (!res.ok) throw new Error(`Angebote nicht lesbar (${res.status})`);
  return res.json();
}

export async function assignGroupOffer(angebotId, groupId) {
  const res = await fetch(`${BASE}/groups/offers/${angebotId}/assign`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ group_id: groupId }),
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body?.detail || `Zuordnung fehlgeschlagen (${res.status})`);
  return body;
}

export async function createGroupFromOffer(angebotId) {
  const res = await fetch(`${BASE}/groups/offers/${angebotId}/create`, {
    method: "POST",
    credentials: "include",
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body?.detail || `Anlegen fehlgeschlagen (${res.status})`);
  return body;
}

export async function ignoreGroupOffer(angebotId, ignorieren = true) {
  const res = await fetch(`${BASE}/groups/offers/${angebotId}/ignore`, {
    method: ignorieren ? "POST" : "DELETE",
    credentials: "include",
  });
  if (!res.ok) throw new Error(`Konnte nicht gespeichert werden (${res.status})`);
}

// ── Beitrittscodes (AP4) ──────────────────────────────────────────────────────

export async function getJoinCode(groupId) {
  const res = await fetch(`${BASE}/groups/${groupId}/join-code`, { credentials: "include" });
  if (!res.ok) throw new Error(`Beitrittscode nicht lesbar (${res.status})`);
  return res.json();
}

export async function createJoinCode(groupId) {
  const res = await fetch(`${BASE}/groups/${groupId}/join-code`, {
    method: "POST",
    credentials: "include",
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body?.detail || `Code konnte nicht erzeugt werden (${res.status})`);
  return body;
}

export async function revokeJoinCode(groupId) {
  const res = await fetch(`${BASE}/groups/${groupId}/join-code`, {
    method: "DELETE",
    credentials: "include",
  });
  if (!res.ok) throw new Error(`Code konnte nicht widerrufen werden (${res.status})`);
}

// Fehlbeitritte zurücknehmen — als Menge, nie je Person: ohne Namen ist eine
// Einzelauswahl nicht sicher bedienbar. `tag` null = die ganze Code-Runde.
export async function rollbackJoins(groupId, tag = null) {
  const res = await fetch(`${BASE}/groups/${groupId}/join-code/rollback`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ tag }),
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body?.detail || `Rücknahme fehlgeschlagen (${res.status})`);
  return body;
}

export async function joinGroupByCode(code) {
  const res = await fetch(`${BASE}/groups/join`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ code }),
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body?.detail || `Beitritt fehlgeschlagen (${res.status})`);
  return body;
}

// Eine Stundenplan-Lerngruppe von Hand einer eigenen Unterrichtsgruppe zuordnen (Schritt 3).
// Gespeichert gilt sie ab dann, der Abgleich rät für diese Lerngruppe nicht mehr.
export async function setGroupMapping(lerngruppe, groupId, subjectId) {
  const res = await fetch(`${BASE}/calendar/group-mapping`, {
    method: "PUT",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ lerngruppe, group_id: groupId, subject_id: subjectId }),
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(body?.detail || `Zuordnung konnte nicht gespeichert werden (${res.status})`);
  }
  return body;
}

// Eine gespeicherte Zuordnung wieder aufheben.
export async function clearGroupMapping(lerngruppe) {
  const res = await fetch(
    `${BASE}/calendar/group-mapping?lerngruppe=${encodeURIComponent(lerngruppe)}`,
    { method: "DELETE", credentials: "include" },
  );
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(body?.detail || `Zuordnung konnte nicht aufgehoben werden (${res.status})`);
  }
  return body;
}

// Eine im Stundenplan gefundene, auf der Plattform fehlende Gruppe anlegen (AP3).
// `gruppe` ist der Schlüssel aus `fehlende_gruppen`; Name, Fach und Klassen bestimmt
// der Server aus dem eigenen Stundenplan neu — hier geht nur mit, **welche** gemeint ist.
export async function createTeachingGroupFromTimetable(gruppe, subjectId, erbt = null, wochen = 4) {
  const res = await fetch(`${BASE}/calendar/teaching-groups`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ gruppe, subject_id: subjectId, erbt, wochen }),
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(body?.detail || `Gruppe konnte nicht angelegt werden (${res.status})`);
  }
  return body;
}

export async function getWeekPatternProposals(wochen = 4) {
  const res = await fetch(`${BASE}/calendar/week-patterns?wochen=${wochen}`, {
    credentials: "include",
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(body?.detail || `Stundenplan nicht lesbar (${res.status})`);
  }
  return body;
}

// ── Persönliche Zugangstoken (Profil) ────────────────────────────────────────

export async function getTokens() {
  const res = await fetch(`${BASE}/tokens`, { credentials: "include" });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new ApiError(res.status, data.detail);
  }
  return res.json();
}

export async function getTokenScopes() {
  const res = await fetch(`${BASE}/tokens/scopes`, { credentials: "include" });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new ApiError(res.status, data.detail);
  }
  return res.json();
}

// 401 + X-Frische-Anmeldung wird zu `frischeAnmeldung` (seit 0.18.3): Die Sitzung ist älter
// als 15 Minuten, die Oberfläche bietet „Kurz neu anmelden" an (`neuAnmelden`).
export async function createToken({ name, scopes, gueltigBis }) {
  const res = await fetch(`${BASE}/tokens`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, scopes, gueltig_bis: gueltigBis }),
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    const err = new ApiError(res.status, data.detail);
    if (res.status === 401 && res.headers.get("X-Frische-Anmeldung")) {
      err.frischeAnmeldung = true;
    }
    throw err;
  }
  return res.json(); // { token, eintrag } — `token` ist nur hier zu haben
}

export async function revokeToken(id) {
  const res = await fetch(`${BASE}/tokens/${id}`, {
    method: "DELETE",
    credentials: "include",
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new ApiError(res.status, data.detail);
  }
}

// ── Rückmeldungen (ADR-020) ───────────────────────────────────────────────────

// Eine Meldung absenden. 403 bei Spam-Sperre, 429 über dem Stunden-/Tageslimit —
// in beiden Fällen trägt `detail` einen Satz, der angezeigt werden kann.
export async function createFeedback(payload) {
  const res = await fetch(`${BASE}/feedback`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new ApiError(res.status, data.detail);
  }
  return res.json();
}

// Die eigenen Meldungen mit Status und Antwort.
export async function getMyFeedback() {
  const res = await fetch(`${BASE}/feedback/mine`, { credentials: "include" });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new ApiError(res.status, data.detail);
  }
  return res.json();
}

// Eine eigene Meldung zurückziehen — nur solange sie offen ist (sonst 409).
export async function withdrawFeedback(id) {
  const res = await fetch(`${BASE}/feedback/${id}`, {
    method: "DELETE",
    credentials: "include",
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new ApiError(res.status, data.detail);
  }
  return res.json();
}

// Bekannte Probleme (0.31): Titel und Stand, die die Sichtung öffentlich gemacht hat —
// gefiltert nach der eigenen Rolle.
export async function getKnownProblems() {
  const res = await fetch(`${BASE}/feedback/public`, { credentials: "include" });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new ApiError(res.status, data.detail);
  }
  return res.json();
}

// Antwortbewertung (0.31): 1 hilfreich, -1 nicht hilfreich, 0 zurücknehmen → { rating }.
export async function rateMessage(id, rating) {
  const res = await fetch(`${BASE}/messages/${id}/rating`, {
    method: "PUT",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ rating }),
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new ApiError(res.status, data.detail);
  }
  return res.json();
}

// Assistenten der Gruppe aus Schülersicht (0.32): sichtbare und eigene nicht sichtbare mit
// Grund. `jahrgang` nur, wenn die Gruppe keinen bekannten hat (oder zum Ausprobieren).
export async function getGruppenSchuelersicht(groupId, jahrgang = null) {
  const params = jahrgang ? `?jahrgang=${jahrgang}` : "";
  const res = await fetch(`${BASE}/groups/${groupId}/student-assistants${params}`, {
    credentials: "include",
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new ApiError(res.status, data.detail);
  }
  return res.json();
  // { jahrgang, jahrgang_quelle, modelle_bekannt, fuer_die_gruppe, schulweit, eigene_unsichtbar }
}

// Wie kommt mein Assistent an? (0.33) — Gesamtstand der Daumen; Erstellerin oder Admin.
export async function getAssistantRatings(id) {
  const res = await fetch(`${BASE}/assistants/${id}/ratings`, { credentials: "include" });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new ApiError(res.status, data.detail);
  }
  return res.json(); // { schueler, lehrkraefte, mindestzahl }
}

// Admin: der Eingang. Ohne `status` liefert der Server, was Arbeit macht
// (offen + in Bearbeitung). `counts` folgt den übrigen Filtern, nicht dem Status.
export async function getAdminFeedback({
  status = null,
  category = null,
  role = null,
  appVersion = null,
  limit = 50,
  offset = 0,
} = {}) {
  const params = new URLSearchParams({ limit, offset });
  for (const s of status ?? []) params.append("status", s);
  if (category) params.set("category", category);
  if (role) params.set("role", role);
  if (appVersion) params.set("app_version", appVersion);
  const res = await fetch(`${BASE}/admin/feedback?${params}`, {
    credentials: "include",
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new ApiError(res.status, data.detail);
  }
  return res.json(); // { items, total, counts }
}

// Admin: eine Meldung mit dem angehängten Chat.
export async function getAdminFeedbackDetail(id) {
  const res = await fetch(`${BASE}/admin/feedback/${id}`, {
    credentials: "include",
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new ApiError(res.status, data.detail);
  }
  return res.json();
}

// Admin: Status, Antwort, Version, Issue-Referenz. 409 bei unvorgesehenem Wechsel,
// 422 ohne Begründung bei „nicht umgesetzt".
export async function patchAdminFeedback(id, body) {
  const res = await fetch(`${BASE}/admin/feedback/${id}`, {
    method: "PATCH",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new ApiError(res.status, data.detail);
  }
  return res.json();
}

// ── Parkplatz: Planungsinhalt ohne Termin (Jahresplanung) ─────────────────────

// Was beim Umhängen der Jahresplanung keinen Termin fand — samt Überhang-Bilanz,
// damit die Wahl zwischen Umplanen und Kürzen begründet getroffen werden kann.
export async function getParkplatz(groupId) {
    const res = await fetch(`${BASE}/planning/groups/${groupId}/parkplatz`, {
        credentials: 'include',
    })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Der Parkplatz konnte nicht geladen werden')
    return res.json()
}

// Verwirft einen Eintrag. Der Stundenentwurf bleibt im Wissensgraphen erhalten.
export async function deleteParkplatzEintrag(id) {
    const res = await fetch(`${BASE}/planning/parkplatz/${id}`, {
        method: 'DELETE',
        credentials: 'include',
    })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Der Eintrag konnte nicht verworfen werden')
    return res.json()
}

// Holt einen geparkten Inhalt auf eine **freie** Stunde. 409, wenn sie belegt ist —
// Slot und Inhalt stehen 1:1, ein Überschreiben kaskadierte.
export async function unparkEintrag(id, toSlotId) {
    const res = await fetch(`${BASE}/planning/parkplatz/${id}/unpark`, {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ to_slot_id: toSlotId }),
    })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Die Stunde konnte nicht eingeplant werden')
    return res.json()
}


/** Hinweise auf Neuerungen für die eigene Rolle (Startseite, 0.17). */
// `alle`: auch weggeklickte — die Übersicht „Was ist neu“ auf /feedback (0.31).
export async function getNeuigkeiten({ alle = false } = {}) {
    const res = await fetch(`${BASE}/neuigkeiten${alle ? '?alle=true' : ''}`, { credentials: 'include' })
    if (!res.ok) throw new ApiError(res.status, 'Hinweise konnten nicht geladen werden')
    return res.json()
}

/** Einen Hinweis wegklicken — gilt auf jedem Gerät, nicht nur in diesem Browser. */
export async function neuigkeitGelesen(id) {
    const res = await fetch(`${BASE}/neuigkeiten/${encodeURIComponent(id)}/gelesen`, {
        method: 'POST',
        credentials: 'include',
    })
    if (!res.ok) throw new ApiError(res.status, 'Der Hinweis konnte nicht geschlossen werden')
}

// ── Vorschaumodus (0.29, ADR-016) ──────────────────────────────────────────────

// Als Schüler:in ansehen: Das Sitzungs-Cookie trägt danach das Vorschau-Token.
export async function betreteVorschau({ jahrgang, gruppeId = null, assistentId = null }) {
  const res = await fetch(`${BASE}/auth/vorschau`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ jahrgang, gruppe_id: gruppeId, assistent_id: assistentId }),
  });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? "Die Vorschau ließ sich nicht öffnen.");
  return res.json(); // { ok, jahrgang, gruppe_id, assistent_id, ablauf }
}

// Zurück in die eigene Sitzung — auch mit abgelaufenem Vorschau-Token.
export async function verlasseVorschau() {
  const res = await fetch(`${BASE}/auth/vorschau`, { method: "DELETE", credentials: "include" });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? "Die Vorschau ließ sich nicht beenden.");
  return res.json();
}

// Chats aus der Vorschau — die eigene Liste „Vorschau" außerhalb der Vorschau.
export async function getVorschauChats(limit = 25, offset = 0) {
  const params = new URLSearchParams({ limit, offset, vorschau: "true" });
  const res = await fetch(`${BASE}/conversations?${params}`, { credentials: "include" });
  if (!res.ok)
    throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? "Fehler beim Laden der Vorschau-Chats");
  return res.json();
}

// ── Einrichtung beim ersten Login (0.43) ─────────────────────────────────────

/** Fällig?, Stand, Stundenplanquelle, Fristen der Löschläufe, Hinweis der Schule. */
export async function getEinrichtung() {
    const res = await fetch(`${BASE}/einrichtung`, { credentials: 'include' })
    if (!res.ok) throw new ApiError(res.status, 'Die Einrichtung konnte nicht geladen werden')
    return res.json()
}

/** @param {'spaeter'|'erledigt'|'abgewaehlt'} stand @param {number} seite Nummer in der vollen Seitenliste */
export async function putEinrichtung(stand, seite) {
    const res = await fetch(`${BASE}/einrichtung`, {
        method: 'PUT',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ stand, seite }),
    })
    if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({}))).detail ?? 'Der Stand konnte nicht gespeichert werden')
    return res.json()
}

// Zustimmung zu einem KI-Programm (0.55, Päckchen AX): was verbunden werden soll …
export async function getOAuthAnfrage(anfrage) {
  const res = await fetch(`${BASE}/oauth/anfrage?anfrage=${encodeURIComponent(anfrage)}`, {
    credentials: "include",
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new ApiError(res.status, data.detail ?? "Die Anfrage ließ sich nicht laden");
  }
  return res.json(); // { programm, ruecksprung, scope, berechtigung, tage, berechtigungen, nutzungsvereinbarung }
}

// … und die Entscheidung. Antwort `weiter`: die Rücksprungadresse des Programms.
// Seit 0.75 (BC): `scopes` aus den Kästchen und die Fassung der bestätigten Nutzungsvereinbarung.
export async function sendOAuthEntscheidung(anfrage, zulassen, scopes = [], nutzungsvereinbarung = null) {
  const res = await fetch(`${BASE}/oauth/entscheidung`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ anfrage, zulassen, scopes, nutzungsvereinbarung }),
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new ApiError(res.status, data.detail ?? "Die Entscheidung ließ sich nicht senden");
  }
  return res.json();
}

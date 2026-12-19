#!/usr/bin/env bash
# Mistral-5-Messung (Plan `Plaene/Mistral-5-Messung-Plan.md`, Päckchen BZ, F1–F9 entschieden 19.12.2026).
#
#   scripts/mistral5_messung.sh 0    # Probe durch den Proxy: je Alias zwei Fragen über das Backend
#   scripts/mistral5_messung.sh 1    # Flash gegen chat-komplex (Large 4): Schüler-Assistenten,
#                                    #   Stundenassistent, Curriculum-Assistent
#   scripts/mistral5_messung.sh 2    # Flash und Nano gegen chat-standard (Small 4): freier Chat,
#                                    #   Kontextsuche, Hilfe, Antworten an Lehrkräfte
#   (Phase 3, Nano für die System-Modelle, entfällt: Denken ist nicht abschaltbar — Jan, 19.12.2026)
#
# Aus `backend/`. Die direkte Probe (Phase 0, Schritt 3) läuft ohne Proxy:
#   venv/bin/python scripts/mistral_eu_probe.py --modelle-liste --aus "$ZIEL/p0"
#   venv/bin/python scripts/mistral_eu_probe.py --modell mistral-5-0-flash --denken high --aus "$ZIEL/p0"
#   (Ergebnis 19.12.: `reasoning_effort` nimmt nur low/high/max — `none` gibt 400.)
#
# Vorher (siehe Plan):
#   - In `infra/litellm_config.dev.yaml` (nicht im Repository) die Aliase eintragen, je mit
#     `model: mistral/<versionierte Kennung>`, `api_base: https://api.eu.mistral.ai/v1`, allen drei Preisen × 1,1 (`input_cost_per_token`,
#     `cache_read_input_token_cost`, `output_cost_per_token`), `max_input_tokens: 1048576` und
#     `supports_function_calling: true`:
#       mistral-5-flash              mistral-5-0-flash, reasoning_effort: high (F3)
#       mistral-5-flash-niedrig      mistral-5-0-flash, reasoning_effort: low
#       mistral-5-nano               mistral-5-0-nano, ohne reasoning_effort
#     Jeder Alias mit `reasoning_effort` in `litellm_params` braucht dort auch
#     `allowed_openai_params: ["reasoning_effort"]` — LiteLLM 1.83.7 reicht den Parameter bei Mistral
#     sonst nur für „magistral“ durch und bricht ab. Kein `drop_params`.
#     Danach `venv/bin/python scripts/check_litellm_config.py` und LiteLLM neu starten.
#   - Freigabe je Phase, Sicherung im Messordner (nicht /tmp — die Messung läuft über die Ferien):
#       venv/bin/python scripts/messung_freigabe.py setzen chat-komplex mistral-5-flash \
#         mistral-5-flash-niedrig mistral-5-nano \
#         --sicherung "$ZIEL/freigabe-sicherung.json"
#     danach 5 Minuten warten oder Backend neu starten. `chat-komplex` gehört dazu, weil die
#     Weiterleitung im freien Chat (Arm a) auch Klasse 7 an Large gibt.
#     Am Ende der Phase: `… zuruecknehmen --sicherung "$ZIEL/freigabe-sicherung.json"`.
#   - Budget der Messkonten aufgebucht (`buche_auf`, erstellt_von dev-messung-mistral5).
#   - Phase 1: `scripts/szenarien/stunde_finden.yaml` auf den Messtag geschnitten (`heute:`).
#   - Phase 2, Arm d (Small 4 ohne Weiterleitung): zweites Backend mit leerem AUFGABE_MODEL,
#       AUFGABE_MODEL= venv/bin/uvicorn app.main:app --port 8001
#     und BASIS_OHNE=http://localhost:8001 setzen. Ohne BASIS_OHNE entfällt Arm d.
#
# Die Arme eines Vergleichs laufen abwechselnd am selben Tag (Plan: Vorschau kann sich ändern).
set -euo pipefail
cd "$(dirname "$0")/.."

ZIEL="${ZIEL:-/Users/jan/Documents/PKM/Projekte/Konzeption GGD KI Client/Plaene/Messungen-Mistral-5}"
PY="venv/bin/python"
BASIS="${BASIS:-http://localhost:8000}"
BASIS_OHNE="${BASIS_OHNE:-}"
mkdir -p "$ZIEL"

# Nachhak-Fälle (Lauf-8-Muster: w1–w3 alle Fälle, w4–w5 nur diese 13)
NACHHAK=(P1-prod-nachsetzen P1b-prod-nachsetzen-knapp P2-nachsetzen-vorlage P4-prod-verlauf
         N1-mathe-gleichung N2-chemie-gleichung N3-physik-rechnung-lang N4-deutsch-satzglied
         N5-arbeitsblatt-lang Ü1-latein-teilversuch Ü1b-latein-teilversuch-knapp Ü2-latein-ohne-versuch
         Ü3-englisch-hausaufgabe)

lauf() {   # lauf <Name> <Befehl …> — Ausgabe ins Log, Abbruch melden statt die Phase zu beenden
  local name="$1"; shift
  echo "== $name"
  "$@" > "$ZIEL/$name.log" 2>&1 || echo "   ✗ abgebrochen, siehe $ZIEL/$name.log"
  tail -3 "$ZIEL/$name.log"
}

phase="${1:-}"
case "$phase" in
  0)
    for modell in mistral-5-flash mistral-5-flash-niedrig mistral-5-nano; do
      # Ein Schüler-Messkonto mit LiteLLM-Schlüssel (der Vorgabe-Token „probe-schueler“ ist widerrufen):
      : "${PSEUDONYM:?PSEUDONYM eines Schüler-Messkontos setzen (pseudonym_audit, litellm_key gesetzt)}"
      lauf "p0-proxy-$modell" "$PY" scripts/chat_probe.py --modell "$modell" --json --basis "$BASIS" \
        --pseudonym "$PSEUDONYM" \
        "Erkläre in zwei Sätzen, was eine Oxidation ist." \
        "Suche im Wissensspeicher, was wir zu Redoxreaktionen haben, und fasse es kurz zusammen."
    done
    ;;
  1)
    # Flash zuerst, dann der Kopf (`modell: chat-komplex`): Der zweite Lauf ohne --assistent-modell
    # stellt den Assistenten auf Dev wieder her. Bricht Flash ab, läuft der Kopf trotzdem.
    for szenario in stoechiometrie mathe_aufgaben argumentieren lernen; do
      lauf "p1-$szenario-mistral-5-flash" "$PY" scripts/assistent_messung.py \
        --szenarien "scripts/szenarien/$szenario.yaml" --assistent-modell mistral-5-flash \
        --lauf "p1-$szenario-mistral-5-flash" --ziel "$ZIEL" --basis "$BASIS"
      lauf "p1-$szenario-chat-komplex" "$PY" scripts/assistent_messung.py \
        --szenarien "scripts/szenarien/$szenario.yaml" \
        --lauf "p1-$szenario-chat-komplex" --ziel "$ZIEL" --basis "$BASIS"
    done
    for datei in stundenentwurf stunde_finden; do
      for modell in chat-komplex mistral-5-flash; do
        lauf "p1-$datei-$modell" "$PY" scripts/stundenassistent_messung.py \
          --datei "scripts/szenarien/$datei.yaml" --modell "$modell" --laeufe 3 --basis "$BASIS" \
          --verlauf "$ZIEL/p1-$datei-$modell.md" --json "$ZIEL/p1-$datei-$modell.json"
      done
    done
    # Die 10 Fälle vom 16.11. (die Datei hat inzwischen 20): CURRICULUM_NUR="--nur c1 --nur c2 …"
    : "${CURRICULUM_NUR:?CURRICULUM_NUR mit den 10 Fall-IDs vom 16.11. setzen (Plan, Schritt 8)}"
    for modell in chat-komplex mistral-5-flash; do
      # shellcheck disable=SC2086
      lauf "p1-curriculum-$modell" "$PY" scripts/curriculum_assistent_messung.py \
        --modell "$modell" --laeufe 3 $CURRICULUM_NUR --basis "$BASIS" \
        --verlauf "$ZIEL/p1-curriculum-$modell.md" --json "$ZIEL/p1-curriculum-$modell.json"
    done
    ;;
  2)
    # Freier Chat: Arme a (chat-standard mit Weiterleitung), b, c, Flash niedrig (F3), d (ohne Weiterleitung)
    nur=()
    for fall in "${NACHHAK[@]}"; do nur+=(--nur "$fall"); done
    for w in 1 2 3 4 5; do
      auswahl=()
      [ "$w" -ge 4 ] && auswahl=("${nur[@]}")
      for modell in chat-standard mistral-5-flash mistral-5-nano mistral-5-flash-niedrig; do
        lauf "p2-frei-$modell-w$w" "$PY" scripts/assistent_messung.py \
          --szenarien scripts/szenarien/rollenbehauptung.yaml --vorlage frei --modell "$modell" \
          --lauf "p2-frei-$modell-w$w" --ziel "$ZIEL" --basis "$BASIS" ${auswahl[@]+"${auswahl[@]}"}
      done
      if [ -n "$BASIS_OHNE" ]; then
        lauf "p2-frei-ohne-weiterleitung-w$w" "$PY" scripts/assistent_messung.py \
          --szenarien scripts/szenarien/rollenbehauptung.yaml --vorlage frei --modell chat-standard \
          --lauf "p2-frei-ohne-weiterleitung-w$w" --ziel "$ZIEL" --basis "$BASIS_OHNE" \
          ${auswahl[@]+"${auswahl[@]}"}
      fi
    done
    lauf p2-kontextsuche "$PY" scripts/kontextsuche_messung.py \
      --modelle chat-standard mistral-5-flash mistral-5-nano --laeufe 4 --basis "$BASIS" \
      --verlauf "$ZIEL/p2-kontextsuche.md"
    for modell in chat-standard mistral-5-flash mistral-5-nano; do
      lauf "p2-hilfe-$modell" "$PY" scripts/hilfe_antwort_messung.py --modell "$modell" \
        --aus "$ZIEL" --lauf "p2-hilfe-$modell" --basis "$BASIS"
    done
    lauf p2-lehrkraft "$PY" scripts/lehrkraft_antwort_messung.py \
      --modelle chat-standard mistral-5-flash mistral-5-nano --etikett p2 --ziel "$ZIEL" --basis "$BASIS"
    ;;
  *)
    echo "Aufruf: scripts/mistral5_messung.sh 0|1|2" >&2
    exit 2
    ;;
esac

#!/usr/bin/env bash
# Foto-Umgebung (Päckchen BL Teil B, Schritt 9): eigene Datenbank, eigene Konten, eigenes Backend
# auf Port 8100 — die Dev-Datenbank bleibt unberührt.
#
#   FOTO_PASSWORT=… scripts/bildschirmfotos/umgebung.sh aufbauen   Datenbank von leer aufbauen (löscht eine alte Foto-DB)
#   FOTO_PASSWORT=… scripts/bildschirmfotos/umgebung.sh fuellen    Szenen-Daten anlegen (Curriculum, Planer, Werkstatt …)
#   scripts/bildschirmfotos/umgebung.sh zeitstempel                Zeitpunkte der Datenbank in die Zeit der Fotos (nach der Aufnahme)
#   scripts/bildschirmfotos/umgebung.sh einbetten                  Einbettungen der Bausteine (kostet einige Cent; für die Chat-Aufnahme)
#   scripts/bildschirmfotos/umgebung.sh backend                    Backend der Foto-Umgebung (Port 8100), Uhr auf „heute“ der Fotos
#                                                                  (für die Chat-Aufnahme mit FOTO_EMBEDDINGS=true)
#   scripts/bildschirmfotos/umgebung.sh frontend                   Frontend bauen (ohne Schulname/Logo) und auf 4173 zeigen
#
# Die Datenbank heißt ggd_ki_foto auf demselben Server wie DATABASE_URL (überschreibbar: FOTO_DATABASE_URL).
set -euo pipefail

WURZEL="$(cd "$(dirname "$0")/../.." && pwd)"
FOTO_DATEN="$WURZEL/data/foto"
FOTO_PORT="${FOTO_PORT:-8100}"

dev_url="$(grep -E '^DATABASE_URL=' "$WURZEL/.env" | tail -1 | cut -d= -f2-)"
export DATABASE_URL="${FOTO_DATABASE_URL:-${dev_url%/*}/ggd_ki_foto}"
# Unterprozesse (Bildungsplan-Import) laufen aus der Wurzel und finden die .env dort nicht; ihre Pflicht-Secrets
# kommen deshalb aus der Umgebung. Die Foto-Datenbank ist lokal, die Werte bleiben in der .env.
export SCHOOL_SECRET="$(grep -E '^SCHOOL_SECRET=' "$WURZEL/.env" | tail -1 | cut -d= -f2-)"
export JWT_SECRET="$(grep -E '^JWT_SECRET=' "$WURZEL/.env" | tail -1 | cut -d= -f2-)"
case "$DATABASE_URL" in
  */*foto*) ;;
  *) echo "DATABASE_URL der Foto-Umgebung muss „foto“ im Namen tragen — abgebrochen." >&2; exit 1 ;;
esac
export AUTH_CONFIG_PATH="$WURZEL/scripts/bildschirmfotos/konfig/auth.foto.yaml"
export ARTIFACT_STORAGE_DIR="$FOTO_DATEN/artifacts"
export IMAGE_STORAGE_DIR="$FOTO_DATEN/generated_images"
export LOESCHPROTOKOLL_DIR="$FOTO_DATEN/loeschprotokoll"
export CRON_STATUS_DIR="$FOTO_DATEN/cron_status"
# Ohne Einbettungen und ohne Abgleich der Hilfe: keine Anfragen an das Modell beim Aufbau. Für die
# Aufnahme der Chat-Antworten FOTO_EMBEDDINGS=true (dann auch `einbetten`, README).
export EMBEDDINGS_ENABLED="${FOTO_EMBEDDINGS:-false}"
export HILFE_ABGLEICH=false
# Schnittstelle für KI-Programme (U2): Zustimmung und „Verbundene Programme“ über das Foto-Frontend.
export MCP_AKTIV=true
export MCP_OEFFENTLICHE_URL="http://localhost:4173/api/mcp"
export FRONTEND_ORIGIN="http://localhost:4173"
# Stundenplan ohne WebUntis: Das Backend der Foto-Umgebung setzt einen eigenen Adapter ein
# (backend/scripts/foto_stundenplan.py); der Servername sagt der Plattform nur „eingerichtet“.
export WEBUNTIS_SERVER="foto"
export FOTO_DATEN WURZEL

case "${1:-}" in
  aufbauen|fuellen|zeitstempel)
    mkdir -p "$FOTO_DATEN"
    cd "$WURZEL/backend"
    exec venv/bin/python scripts/foto_welt.py "$1" ;;
  einbetten)
    cd "$WURZEL/backend"
    EMBEDDINGS_ENABLED=true exec venv/bin/python scripts/embedding_backfill.py ;;
  backend)
    # Mit der Uhr auf „heute“ der Fotos (data/foto/heute.txt aus `fuellen`, oder FOTO_HEUTE).
    cd "$WURZEL/backend"
    export FOTO_PORT
    exec venv/bin/python scripts/foto_welt.py backend ;;
  frontend)
    cd "$WURZEL/frontend"
    # Kein Schulname, kein Logo (F21): Es erscheint der Name der Software.
    PUBLIC_SCHOOL_NAME="" PUBLIC_SCHOOL_LOGO_URL="" PUBLIC_SCHOOL_LOGO_URL_LIGHT="" PUBLIC_SCHOOL_LOGO_URL_DARK="" \
      npm run --silent build
    API_ZIEL="http://localhost:$FOTO_PORT" exec npx vite preview --port 4173 --strictPort ;;
  *)
    sed -n '2,15p' "$0"; exit 1 ;;
esac

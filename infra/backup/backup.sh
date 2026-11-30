#!/bin/sh
#
# Tägliche Datensicherung (0.73, Päckchen BQ): je Datenbank ein Auszug mit `pg_dump -Fc`.
#
# Läuft im Dienst `backup` der Compose, auf dem Datenbank-Image — dort hat `pg_dump` immer
# die Version des Servers (F1). Die Auszüge landen in `./backups` auf der Platte der VM und
# gehen mit deren Sicherung mit; hier liegen sie nur `BACKUP_KEEP_DAYS` Tage (F2).
#
#   sh backup.sh           wartet jeden Tag bis BACKUP_TIME und sichert dann (Dienst)
#   sh backup.sh --jetzt   sichert einmal sofort und endet (von Hand, Probelauf)
#
# Von Hand auf dem Server:  docker compose exec backup sh /backup.sh --jetzt
#
# Umgebung:
#   PGHOST, PGUSER, PGPASSWORD   Verbindung (PGPASSWORD fällt auf POSTGRES_PASSWORD zurück)
#   BACKUP_DIR                   Ziel, Vorgabe /backups
#   BACKUP_TIME                  Uhrzeit HH:MM, Vorgabe 01:30 — vor den Aufräumläufen ab 02:00
#   BACKUP_KEEP_DAYS             Aufbewahrung auf der Platte, Vorgabe 7
#   BACKUP_DATABASES             Datenbanken, Vorgabe: ggd_ki und die aus LITELLM_DATABASE_URL
#   CRON_STATUS_DIR              Statusdatei `datensicherung.json` für die Übersicht „Betrieb“
#                                (0.76, wie `scripts/cron_lauf.py`); leer = keine Statusdatei
#
# Ein Auszug entsteht erst unter `.unvollstaendig` und wird nach Erfolg umbenannt. Abgeräumt
# wird nur nach einem vollständig gelungenen Lauf: Scheitert die Sicherung, bleiben die
# älteren Auszüge stehen.
set -u

BACKUP_DIR="${BACKUP_DIR:-/backups}"
BACKUP_TIME="${BACKUP_TIME:-01:30}"
BACKUP_KEEP_DAYS="${BACKUP_KEEP_DAYS:-7}"
export PGPASSWORD="${PGPASSWORD:-${POSTGRES_PASSWORD:-}}"

# Derselbe Name wie in infra/db-init/10-litellm-db.sh: letztes Pfadsegment der URL.
_litellm_db() {
    name="$(printf '%s' "${LITELLM_DATABASE_URL:-}" | sed -e 's#?.*##' -e 's#.*/##')"
    printf '%s' "${name:-litellm}"
}
BACKUP_DATABASES="${BACKUP_DATABASES:-ggd_ki $(_litellm_db)}"

log() { echo "[backup] $(date '+%Y-%m-%d %H:%M:%S') $*"; }

_pruefe_einstellungen() {
    case "$BACKUP_KEEP_DAYS" in
        '' | *[!0-9]* | 0) log "FEHLER: BACKUP_KEEP_DAYS='$BACKUP_KEEP_DAYS' ist keine Zahl ab 1."; exit 2 ;;
    esac
    case "$BACKUP_TIME" in
        [0-2][0-9]:[0-5][0-9]) ;;
        *) log "FEHLER: BACKUP_TIME='$BACKUP_TIME' hat nicht die Form HH:MM."; exit 2 ;;
    esac
    for db in $BACKUP_DATABASES; do
        case "$db" in
            *[!A-Za-z0-9_]* | [!A-Za-z_]*) log "FEHLER: '$db' ist kein gültiger Datenbankname."; exit 2 ;;
        esac
    done
}

sichern() {
    umask 077
    if ! { mkdir -p "$BACKUP_DIR" && chmod 700 "$BACKUP_DIR"; }; then
        log "FEHLER: $BACKUP_DIR nicht beschreibbar."
        return 1
    fi
    stempel="$(date '+%Y-%m-%d_%H%M')"
    fehler=0
    for db in $BACKUP_DATABASES; do
        ziel="$BACKUP_DIR/$db-$stempel.dump"
        if pg_dump -Fc --dbname "$db" --file "$ziel.unvollstaendig"; then
            mv "$ziel.unvollstaendig" "$ziel"
            log "gesichert: $(basename "$ziel") ($(du -h "$ziel" | cut -f1))"
        else
            rm -f "$ziel.unvollstaendig"
            log "FEHLER: Auszug von '$db' misslungen."
            fehler=1
        fi
    done
    if [ "$fehler" -ne 0 ]; then
        log "Lauf unvollständig — ältere Auszüge bleiben stehen."
        return 1
    fi
    # `-mtime +N` trifft, was mindestens N+1 volle Tage alt ist: Bei KEEP_DAYS=7 bleiben
    # der heutige und die sechs vorigen Auszüge je Datenbank.
    find "$BACKUP_DIR" -maxdepth 1 -type f -name '*.dump' -mtime +"$((BACKUP_KEEP_DAYS - 1))" \
        -print -exec rm -f {} \; | while read -r weg; do log "abgeräumt: $(basename "$weg")"; done
    # Reste abgebrochener Läufe (Container mitten im Auszug beendet).
    find "$BACKUP_DIR" -maxdepth 1 -type f -name '*.unvollstaendig' -mmin +60 -exec rm -f {} \;
    return 0
}

# Statusdatei im Format von `scripts/cron_lauf.py` (0.76): Beginn, Ende, Exit-Code und die
# letzten 20 Zeilen. Ohne Python im Image, deshalb JSON von Hand: Backslash und Anführungs-
# zeichen maskiert, Steuerzeichen entfernt. Erst als Temporärdatei, dann umbenannt.
_iso() { date -u '+%Y-%m-%dT%H:%M:%S+00:00'; }

_schreibe_status() {  # $1 Beginn, $2 Exit-Code, $3 Datei mit der Ausgabe
    [ -n "${CRON_STATUS_DIR:-}" ] || return 0
    mkdir -p "$CRON_STATUS_DIR" || return 0
    tmp="$CRON_STATUS_DIR/.datensicherung.$$.tmp"
    zeilen="$(tail -n 20 "$3" | tr -d '\000-\010\011\013-\037' \
        | sed -e 's/\\/\\\\/g' -e 's/"/\\"/g' -e 's/^/  "/' -e 's/$/",/' | sed '$ s/,$//')"
    {
        printf '{\n "lauf": "datensicherung",\n "beginn": "%s",\n "ende": "%s",\n' "$1" "$(_iso)"
        printf ' "exit_code": %s,\n "ausgabe": [\n%s\n ]\n}\n' "$2" "$zeilen"
    } > "$tmp" && chmod 644 "$tmp" && mv "$tmp" "$CRON_STATUS_DIR/datensicherung.json"
}

# Ein Lauf mit Statusdatei. Die Ausgabe erscheint am Ende des Laufs im Log, nicht während.
sichern_mit_status() {
    beginn="$(_iso)"
    ausgabe="$(mktemp)"
    sichern > "$ausgabe" 2>&1
    code=$?
    cat "$ausgabe"
    _schreibe_status "$beginn" "$code" "$ausgabe" || log "WARNUNG: Statusdatei nicht geschrieben."
    rm -f "$ausgabe"
    return "$code"
}

# Sekunden bis zum nächsten BACKUP_TIME (GNU date, wie im Datenbank-Image).
_sekunden_bis_zum_lauf() {
    jetzt="$(date +%s)"
    ziel="$(date -d "today $BACKUP_TIME" +%s)"
    [ "$ziel" -gt "$jetzt" ] || ziel="$(date -d "tomorrow $BACKUP_TIME" +%s)"
    echo $((ziel - jetzt))
}

_pruefe_einstellungen

if [ "${1:-}" = "--jetzt" ]; then
    sichern_mit_status
    exit $?
fi

log "Dienst gestartet: täglich $BACKUP_TIME (Zeitzone $(date +%Z), TZ=${TZ:-nicht gesetzt}), $BACKUP_KEEP_DAYS Tage, Datenbanken: $BACKUP_DATABASES, Ziel: $BACKUP_DIR"
while :; do
    warten="$(_sekunden_bis_zum_lauf)"
    log "nächster Lauf: $(date -d "@$(( $(date +%s) + warten ))" '+%Y-%m-%d %H:%M')"
    sleep "$warten"
    sichern_mit_status || true
    # Nicht zweimal in derselben Minute starten.
    sleep 61
done

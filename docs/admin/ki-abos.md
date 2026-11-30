# Schnittstelle für KI-Abos (MCP)

Seit 0.54 kann die Plattform Curricula, Bildungspläne und Leitlinien an ein KI-Programm
liefern, das die Schule abonniert hat, etwa Claude. Lehrkräfte fragen dann dort: „Wo kommt
BNE in unseren Curricula vor?“, „Vergleiche die Curricula Klasse 7 in Mathematik und
Physik.“ Technisch ist das ein **MCP-Server** (Model Context Protocol) im Backend.

Seit 0.55 ist die Plattform dafür auch ein kleiner **OAuth-Autorisierungsserver**. Erst damit
verbinden sich Claude im Browser, in der Desktop-App und auf dem Handy, ChatGPT und Microsoft
365 Copilot: Sie melden Personen nur per OAuth an. Claude Code geht zusätzlich mit einem
Zugangstoken.

Seit 0.75 kann eine Lehrkraft dem Programm auch ihre **eigene Unterrichtsplanung** freigeben:
lesen, und wenn sie will, ändern. Dafür bestätigt sie die Nutzungsvereinbarung der Schule
(siehe [Unterrichtsplanung](#unterrichtsplanung-seit-075)).

Ab Werk ist die Schnittstelle **aus**. Sie einzuschalten ist eine Entscheidung der Schule:
Was das Programm liest, geht an dessen Anbieter.

## Was die Schnittstelle kann

- **Curricula nur lesen.** Elf Werkzeuge: Leitlinien, Leitperspektiven, die Übersicht einer Leitlinie
  oder Leitperspektive, Curricula finden, ein Curriculum lesen, seine Abdeckung, die
  Kompetenzen des Bildungsplans; seit 0.56 ein Curriculum als YAML und die Prüfung eines
  YAML-Entwurfs. Seit 0.58 tragen ein Curriculum und die Kompetenzen des Bildungsplans die
  Querverweise in andere Fächer, samt Curriculum und Kapitel, in denen das andere Fach die
  Stelle behandelt; seit 0.63 auch die Absprachen der Fachschaften mit anderen Fächern, in beide
  Richtungen und mit dem Leserecht der Person (Entwürfe nur für Lehrkräfte), seit 0.64 mit dem
Ergebnis der Prüfung gegen die Jahresverlaufspläne. Das YAML-Format
  kennt Absprachen am Kapitel; die Formatbeschreibung nennt sie dem Programm. Curricula schreiben kann die Schnittstelle nicht; ein Test im Code hält das so.
- **Entwürfe nur über die Lehrkraft.** Ein Programm kann ein Curriculum als YAML entwerfen und
  prüfen — die Prüfung ist der echte Import, der danach verworfen wird. Anlegen kann es nichts:
  Die Lehrkraft lädt die Datei in der Plattform hoch (**Aus YAML importieren**), sieht eine
  Vorschau, und es entsteht ein Entwurf, den die Fachschaft veröffentlicht. Viele Dateien auf
  einmal spielen Admins über **Vorlagen einspielen** ein ([Curriculum-Vorlagen](curriculum-vorlagen.md));
  das Format kennt dafür seit 0.62 das Feld `quelle`, das die Schnittstelle dem Programm nennt.
- **Mit den Rechten der Lehrkraft.** Gelesen wird, was die Person auch im Browser sieht —
  veröffentlichte Curricula und Entwürfe, eigene private, keine fremden privaten.
- **Ohne Personen.** Die Antworten enthalten keine Pseudonyme und keine Namen. Chats, Budgets
  und Verwaltung sind nicht erreichbar, die Unterrichtsplanung nur mit eigener Freigabe (unten).
- **Nur für Lehrkräfte und Admins**, nicht in der Vorschau. Angemeldet per OAuth (Zustimmung
  auf einer Seite der Plattform) oder mit einem persönlichen Zugangstoken mit der Berechtigung
  `curriculum:read`. Diese Berechtigung öffnet sonst keinen Weg in die Plattform.

## Einschalten

In der `.env`:

```bash
MCP_AKTIV=true
MCP_OEFFENTLICHE_URL=https://ki.ihre-schule.de/api/mcp
FRONTEND_ORIGIN=https://ki.ihre-schule.de
```

- `MCP_OEFFENTLICHE_URL` ist die Adresse, wie die Programme sie aufrufen: **`https://`**,
  **mit** `/api` und **mit `/mcp` am Ende**. Aus ihr leitet der Server ab:
  - den OAuth-Issuer: die Adresse ohne `/mcp`, also `https://ki.ihre-schule.de/api`. Die
    Endpunkte `/api/authorize`, `/api/token`, `/api/register` und `/api/revoke` laufen damit
    durch dieselbe Proxy-Regel wie die übrige API;
  - die erlaubten Host- und Origin-Werte. Anfragen mit einem anderen Host-Kopf weist er ab
    (Schutz vor DNS-Rebinding).

  Fehlt die Adresse oder passt sie nicht (seit 0.55.1 auch: ohne `/api`), bleibt die
  Schnittstelle trotz `MCP_AKTIV=true` aus, und das Log des Backends meldet einen Fehler. Ob
  sie läuft, zeigt das Log beim Start:

  ```bash
  docker compose logs backend | grep -i "KI-Abos"
  ```

  Richtig ist `Schnittstelle für KI-Abos (MCP) unter https://…/api/mcp, OAuth-Issuer
  https://…/api`.
- `FRONTEND_ORIGIN` (gibt es schon, für CORS) bestimmt die Adresse der Zustimmungsseite
  `/oauth/consent`. Sie muss die öffentliche Adresse sein.
- Ein neues Geheimnis braucht es nicht: Die OAuth-Anfrage zwischen Programm und
  Zustimmungsseite ist mit `JWT_SECRET` signiert.

Danach den Container des Backends neu erzeugen, damit er die geänderte `.env` liest:

```bash
docker compose up -d --force-recreate backend
```

Im Profil erscheint die Berechtigung „Curricula, Jahresverlaufspläne, Bildungspläne und
Leitlinien lesen — für KI-Programme“ mit der Adresse erst, wenn die Schnittstelle eingeschaltet ist.

## Reverse Proxy

Zwei Pfadgruppen müssen das Backend erreichen:

| Öffentlich | Backend | Zweck |
|---|---|---|
| `/api/mcp`, `/api/authorize`, `/api/token`, `/api/register`, `/api/revoke`, `/api/oauth/…` | ohne `/api` | MCP-Server, OAuth-Endpunkte, Zustimmung |
| `/.well-known/oauth-protected-resource/api/mcp`, `/.well-known/oauth-authorization-server/api` | **unverändert** | Metadaten nach RFC 9728 und RFC 8414 |

Die Metadaten **müssen an der Wurzel der Domain** liegen; die Programme fragen genau dort.
Ohne sie findet Claude keine Anmeldung.

**Der mitgelieferte nginx** (`infra/nginx.conf.template`) leitet beides seit 0.55 weiter:
`location /api/` wie bisher, dazu `location ^~ /.well-known/oauth-` ungekürzt ans Backend.
Andere `/.well-known/`-Pfade (etwa `acme-challenge`) bleiben unberührt. Wer die Vorlage
angepasst hat, übernimmt den neuen Block. Nach einer Änderung `docker compose restart nginx`:
Die Vorlage ist eingehängt, `up -d` startet den Dienst dafür nicht neu.

**Ein Proxy vor dem Stack** (etwa ein eigener nginx, der TLS macht und auf den nginx der
Compose weiterleitet) muss:

1. `/api/…` **und** `/.well-known/oauth-…` an den Stack weiterreichen — **unverändert**, ohne
   `/api` abzuschneiden; das tut der nginx im Stack;
2. den `Host`-Kopf weitergeben (Host-Prüfung von `/mcp`, `ALLOWED_HOSTS`);
3. den Kopf `Authorization` stehen lassen;
4. Formular-Bodies (`application/x-www-form-urlencoded`) an `/api/token` durchlassen.

Außerdem gehört seine Adresse in `TRUSTED_PROXIES`. Sonst sieht das Backend alle Anfragen von
derselben IP, und die Drossel der OAuth-Endpunkte (je IP) bremst alle gemeinsam.

**Erreichbarkeit:** Claude ruft den Server von Anthropics Servern aus auf, nicht vom Gerät der
Lehrkraft — auch die Metadaten und `/api/token`. Wer den Zugang auf Adressbereiche beschränkt,
gibt den Bereich frei, den Anthropic dafür veröffentlicht (Stand 11/2026: `160.79.104.0/21`).
Die Zustimmungsseite öffnet dagegen der Browser der Lehrkraft, und Claude Code ruft vom Gerät
der Lehrkraft aus auf.

## Prüfen

Nach dem Einschalten, **von außen** (also durch alle Proxys):

```bash
# 1. Metadaten der Ressource: JSON mit "resource" = MCP_OEFFENTLICHE_URL
curl -s https://ki.ihre-schule.de/.well-known/oauth-protected-resource/api/mcp

# 2. Metadaten des Autorisierungsservers: JSON mit "issuer" = https://ki.ihre-schule.de/api
curl -s https://ki.ihre-schule.de/.well-known/oauth-authorization-server/api

# 3. Ohne Token: 401, im Kopf WWW-Authenticate mit resource_metadata="…" (die Adresse aus 1.)
curl -s -D - -o /dev/null -X POST https://ki.ihre-schule.de/api/mcp \
  -H "content-type: application/json" -d '{}'
```

| Ergebnis | Bedeutung |
|---|---|
| 1. oder 2. liefert HTML | Ein Proxy schickt `/.well-known/oauth-…` an das Frontend. |
| 1., 2. oder 3. liefert `{"detail":"Not Found"}` | Die Anfrage erreicht das Backend, die Route fehlt dort: Die Schnittstelle ist aus (Logzeile oben prüfen), oder ein Proxy reicht `/api/…` am nginx des Stacks vorbei direkt ans Backend. |
| 1. oder 2. liefert eine andere `404` | Ein Proxy schneidet den Pfad oder kennt ihn nicht. |
| 3. liefert eine andere `404` | `/api/mcp` kommt nicht am Stack an. |
| 3. liefert `421` oder `400` | Der `Host`-Kopf passt nicht zu `MCP_OEFFENTLICHE_URL`. |

Danach einmal mit einem echten Programm verbinden (Claude Code: `claude mcp add --transport
http schule <Adresse>`, dann `/mcp` → *Authenticate*; Claude: siehe unten). Die Verbindung muss
im Profil unter „Verbundene Programme“ erscheinen.

## Konnektor in Claude anlegen

Bei einem Abo für die Organisation (Team, Enterprise) legt ein Owner den Konnektor einmal für
alle an; die Lehrkräfte verbinden sich danach selbst. Bei Einzelabos (Pro, Max) legt ihn jede
Lehrkraft selbst an — die Schritte stehen in der Hilfe unter Profil → „KI-Programme verbinden“
(`/help/profil#ki-programme-verbinden`); den Link können Sie weitergeben.

1. In Claude *Organization settings → Connectors* → *Add* → *Custom* → *Web*.
2. Name, etwa „Schulplattform“, und die Adresse aus `MCP_OEFFENTLICHE_URL`. *Continue*.
3. Die erkannten Einstellungen prüfen:
   - **Authentication:** *Sign in when needed* (oder *Sign in now*).
   - **OAuth client: *Register automatically*.** Nicht die Voreinstellung *Use Claude's
     published identity*: Die Plattform kennt nur die automatische Registrierung, mit der
     Voreinstellung scheitert die Anmeldung.
   - **Request headers:** leer lassen.
4. *Add*.

Die Lehrkräfte finden den Konnektor dann in Claude unter *Customize → Connectors* (mit dem
Etikett „Custom“) und klicken *Connect*. Die Bezeichnungen der Oberfläche sind die von Claude,
Stand 11/2026; sie können sich ändern.

## Unterrichtsplanung (seit 0.75)

Beim Verbinden wählt die Lehrkraft auf der Zustimmungsseite, was das Programm darf. Jede
Berechtigung ist ein eigenes Kästchen:

| Berechtigung | Scope | Was |
|---|---|---|
| Curricula lesen | `curriculum:read` | wie bisher; immer dabei |
| Unterrichtsplanung lesen | `planning:read` | eigene Unterrichtsgruppen des laufenden Schuljahrs: Namen, Termine, Einheiten, Themen, Stundenentwürfe mit Phasen |
| Unterrichtsplanung ändern | `planning:write` | Einheiten und Stunden anlegen, Stunden einplanen, Themen und Kategorien setzen, Phasen schreiben, den Plan umbauen, Nachbereitung eintragen; schließt Lesen ein |

**Nutzungsvereinbarung.** Die Planung lässt sich erst freigeben, wenn unter **Einstellungen →
Texte** die „Nutzungsvereinbarung KI-Programme“ (`nutzungsvereinbarung_mcp`) hinterlegt ist.
Ohne Text bietet die Zustimmungsseite nur „Curricula lesen“ an. Die Lehrkraft liest den Text auf
der Zustimmungsseite und bestätigt ihn; Fassung (der Stand des Texts) und Datum stehen an der
Verbindung, das Profil zeigt das Datum. Ändern Sie den Text, gilt das für neue Verbindungen;
bestehende bleiben bei der Fassung, der die Lehrkraft zugestimmt hat. Ein Muster für den Text
liefert die Plattform nicht — er gehört zu den Datenschutzunterlagen der Schule.

**Grenzen:**

- Nur **eigene** Gruppen des **laufenden** Schuljahrs. Das Archiv und fremde Gruppen sind nicht
  erreichbar.
- **Nachbereitung geht nie hinaus:** Reflexion, Notizen an Termin und Stunde und offene
  Kompetenzen fehlen in jeder Antwort. Eintragen kann ein Programm die Nachbereitung, lesen nicht.
  Der Stand der Phasen (erledigt, offen, gestrichen) geht hinaus.
- **Gelöscht wird nichts.** Stunden und Einheiten löscht nur die Lehrkraft in der Plattform.
- **Jede Änderung ist gesichert und gekennzeichnet.** Vorher legt die Plattform einen
  Wiederherstellungspunkt an. Im Verlauf des Planers steht er als „Über KI-Programm“ mit dem
  Namen des Programms; ein geänderter Stundenentwurf zeigt einen Hinweis, bis die Lehrkraft ihn
  im Editor speichert. Das Programm kann nur eine Änderung zurücknehmen, die selbst über ein
  Programm kam.
- Höchstens **60 Änderungen je Verbindung und Stunde** (Eimer `mcp_schreiben`).

**Nur per OAuth.** Ein persönliches Zugangstoken bekommt über die Schnittstelle nie die
Planung, auch wenn es `planning:read` oder `planning:write` trägt (diese Scopes gibt es für die
REST-Schnittstelle): Die Nutzungsvereinbarung bestätigt die Lehrkraft nur beim Verbinden.

Bestehende Verbindungen behalten nach dem Update nur „Curricula lesen“. Für die Planung
verbindet die Lehrkraft neu.

## Verbindungen einsehen

Jede Lehrkraft sieht und beendet ihre Verbindungen im Profil. Wie viele es schulweit gibt:

```sql
SELECT name, count(*) FROM personal_access_tokens
WHERE oauth_client_id IS NOT NULL AND revoked_at IS NULL AND expires_at > now()
GROUP BY name;
```

Eine Verbindung gilt 90 Tage ab der Zustimmung, dann verbindet die Lehrkraft neu. Ein
Zugriffstoken gilt eine Stunde; das Programm erneuert es selbst (Refresh mit Rotation). Kommt
ein schon eingelöster Refresh-Token noch einmal, endet die Verbindung — er gilt als gestohlen.

## Drossel und Aufräumen

- `/api/mcp`: je Token höchstens 60 Nachrichten in der Minute (Eimer `mcp`), davon höchstens
  60 ändernde je Verbindung und Stunde (Eimer `mcp_schreiben`, seit 0.75).
- `/api/register`, `/api/token`, `/api/revoke`: je IP höchstens 30 in der Minute (Eimer
  `oauth`). Registrieren kann jedes Programm, ohne Anmeldung — das ist Standard und Claude
  braucht es. Einen Zugang bekommt ein Programm erst mit Zustimmung einer Lehrkraft.
- Danach `429` mit `Retry-After`. Einstellbar in `config/rate_limits.yaml`.
- Der Cron-Lauf `cleanup_oauth` (täglich 04:20) löscht Registrierungen, die 30 Tage nie benutzt
  wurden, abgelaufene Codes und Token und eingelöste Refresh-Token nach 7 Tagen.

## Datenschutz

Die Schnittstelle liefert Curricula, Jahresverlaufspläne (seit 0.60, mit demselben Scope —
bestehende Verbindungen lesen sie ohne neue Zustimmung), Bildungspläne und Leitlinien, keine
personenbezogenen Daten aus der Plattform.

Die Unterrichtsplanung (seit 0.75) ist die eigene Arbeit der Lehrkraft. Hinaus gehen auch die
Namen ihrer Unterrichtsgruppen — sie können Kürzel von Lehrkräften enthalten; die
Zustimmungsseite sagt das. Daten über Schüler:innen enthält die Planung nicht, die Nachbereitung
bleibt in der Plattform (siehe oben). Beschreiben Sie in DSFA und Verarbeitungsverzeichnis, ob
Lehrkräfte dafür nur das Abo der Schule oder auch ein eigenes nutzen dürfen; die
Nutzungsvereinbarung ist der Ort, das den Lehrkräften zu sagen. In den Freitexten eines Curriculums oder den Notizen
eines Plans kann trotzdem etwas stehen, das nicht hinausgehen soll. Ob und mit welchem Anbieter die Schule das nutzt, entscheidet sie;
dazu gehört ein Vertrag zur Auftragsverarbeitung mit dem Anbieter des Abos und ein Eintrag im
Verarbeitungsverzeichnis.

Gespeichert werden je Verbindung Programm, Pseudonym, Berechtigungen, Zeitpunkte, die Fassung
der bestätigten Nutzungsvereinbarung und die Token als Hash. Mit
dem Konto (90 Tage ohne Anmeldung) gehen auch seine Verbindungen und offenen Codes.

## Abschalten

`MCP_AKTIV=false` und das Backend neu starten. Die Routen verschwinden (`404`); vorhandene
Verbindungen und Token bleiben gespeichert, führen aber nirgends hin. Einzelne Verbindungen
beendet die Lehrkraft im Profil.

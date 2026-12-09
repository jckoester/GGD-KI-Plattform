# Bildschirmfotos

Bilder für die Hilfe (`frontend/static/help-images/`) und die Produktseite (`site/seiten/bilder/`) aus einer
Szenenliste, nicht von Hand. **Ausführlich: [`docs/dev/bildschirmfotos.md`](../../docs/dev/bildschirmfotos.md)**
— Foto-Welt, Stundenplan ohne WebUntis, Chat-Mitschnitte, eine Szene ergänzen, Wächter, Fallen.

```bash
# einmalig
npm install && npx playwright install chromium
../../backend/venv/bin/pip install -r requirements.txt

# Foto-Umgebung (von der Repo-Wurzel)
export FOTO_PASSWORT=…
scripts/bildschirmfotos/umgebung.sh aufbauen     # löscht und baut die Foto-DB neu
scripts/bildschirmfotos/umgebung.sh fuellen
scripts/bildschirmfotos/umgebung.sh einbetten    # nur für die Chat-Aufnahme, kostet
scripts/bildschirmfotos/umgebung.sh backend      # eigenes Terminal (FOTO_EMBEDDINGS=true zum Aufnehmen)
scripts/bildschirmfotos/umgebung.sh frontend     # eigenes Terminal

# Fotos (hier im Ordner)
node fotografieren.mjs --pruefen
FOTO_PASSWORT=… node fotografieren.mjs --probe --aufnehmen   # fehlende Mitschnitte echt aufnehmen (kostet)
FOTO_PASSWORT=… node fotografieren.mjs --probe               # alle Szenen nach /tmp
FOTO_PASSWORT=… node fotografieren.mjs                       # ins Repository
node einsetzen.mjs --pruefen && node einsetzen.mjs           # Fotos in die Hilfe einsetzen
```

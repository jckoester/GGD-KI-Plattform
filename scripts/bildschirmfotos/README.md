# Bildschirmfotos

Bilder für die Hilfe (`frontend/static/help-images/`) und die Produktseite (`site/seiten/bilder/`) entstehen
aus einer Szenenliste, nicht von Hand — nach jeder Änderung der Oberfläche neu erzeugbar (Päckchen BL Teil B,
BN Teil 2). Eigene `package.json`, damit Playwright nicht in den Abhängigkeiten der App landet.

## Einrichten

```bash
cd scripts/bildschirmfotos
npm install
npx playwright install chromium
```

## Fotografieren

Gegen das **gebaute** Frontend, ohne Entwickler-Einblendungen; das Backend läuft wie gewohnt auf Port 8000.

```bash
cd frontend && npm run build && npx vite preview --port 4173 --strictPort   # eigenes Terminal
cd scripts/bildschirmfotos
node fotografieren.mjs --pruefen                     # nur die Liste prüfen
FOTO_PASSWORT=… node fotografieren.mjs --probe       # alle Szenen, Bilder in den Temp-Ordner
FOTO_PASSWORT=… node fotografieren.mjs --szene hilfe/chat   # nur diese Kennung oder dieses Präfix, ins Repository
```

- **Darstellung:** 1280 × 800, doppelte Pixeldichte, hell, „Bewegung reduzieren“, deutsch, Europe/Berlin.
- **Anmeldung** über `POST /api/auth/login` des Testadapters, einmal je Konto. Das Passwort kommt aus
  `FOTO_PASSWORT` (oder der Variablen in `passwort_env` am Konto).
- **Adresse** der Plattform: `basis` in `szenen.yaml`, überschreibbar mit `FOTO_BASIS`.

## Eine Szene ergänzen

In `szenen.yaml` einen Eintrag mit Kennung, Konto, Adresse, Schritten, Ausschnitt, Ziel und **Alternativtext**
anlegen (Felder oben in der Datei). `--pruefen` findet fehlende Alternativtexte, doppelte Ziele, unbekannte
Konten und Ziele außerhalb der beiden Bildordner; der Prüflauf (`scripts/test.sh`) testet die Prüfung selbst.

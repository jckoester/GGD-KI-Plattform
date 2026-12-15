"""Ein Befund der Konfigurationsprüfung — als Daten, nicht nur als Logzeile (BY, Stufe A).

Die Wächter (Krisenkategorien, Hausversuche, Darstellungsstufen, Schreibschutz) melden
seit jeher ins Log. Die Status-Seite braucht dieselben Befunde als Daten. Ein Befund hat
bewusst nur Felder, die sich ohne Anrede lesen lassen: Die Oberfläche spricht Admins mit
„du“ an, das Log bleibt beim „Sie“.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Befund:
    datei: str   # Dateiname oder Verzeichnis, um das es geht
    art: str     # "fehlt" · "ignoriert" · "umbenannt" · "nicht schreibbar" · "nicht prüfbar"
    name: str    # betroffener Eintrag bzw. Ziel, z. B. eine Kategorie oder eine Rolle
    folge: str   # ein Satz: was ohne ihn nicht geschieht
    # Zählt als Problem auf der Status-Seite (F6): nur fehlende Sicherheitsauslöser und ein
    # Sicherheitswächter, der nicht prüfen kann. Alles andere steht nur auf der Seite.
    zaehlt: bool = False

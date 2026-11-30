"""Betrieb überwachen (0.76): automatische Läufe und Speicherplatz.

Plan `Betriebsueberwachung-0.76-Plan.md`. Jeder Lauf des Dienstes `cron` geht über
`scripts/cron_lauf.py` und hinterlässt eine Statusdatei unter `CRON_STATUS_DIR`. Bis 0.39.2
scheiterte ein halbes Jahr lang jeder Lauf, ohne dass es auffiel — die Meldung stand nur im
Container-Log.
"""

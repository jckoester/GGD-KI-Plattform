"""PDF-Export ohne Nachladen von fremden Servern (Hilfe-Durchsicht Teil D, Schritt 10).

weasyprint lädt Bilder und Stylesheets, auf die das HTML zeigt — ohne eigenen Fetcher auch von
``https://…``. Steht in einem Dokument ein Bild mit fremder Adresse (ein Modell schrieb etwa
``![Testbild](https://image.pollinations.ai/prompt/…)``), rief beim Export der **Server** diese
Adresse auf: Bild-Prompt an einen Dritten, dazu eine Anfrage aus dem Schulnetz nach außen.

Erlaubt sind nur ``file:`` (Vorlagen, Schriften, Bilder der Plattform auf der Platte) und
``data:`` (eingebettete Bilder, prä-gerenderte Formeln und Diagramme). Ein fremdes Bild fehlt
im PDF; weasyprint protokolliert das und rendert weiter.
"""


def lokaler_fetcher():
    """weasyprint-Fetcher, der nur ``file:`` und ``data:`` lädt."""
    from weasyprint.urls import URLFetcher  # lazy: weasyprint-Import kostet ~1 s

    return URLFetcher(allowed_protocols=("file", "data"))

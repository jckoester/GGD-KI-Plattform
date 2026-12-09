# KI-Ergebnisse zitieren

Wer Ergebnisse aus dieser Plattform in einer GFS, im Seminarkurs oder in einer Facharbeit
verwendet, muss das **kenntlich machen** — genau wie bei jeder anderen Quelle. Dazu gehören
üblicherweise die Plattform, das **Modell**, das geantwortet hat, das **Datum** und die
**eigene Eingabe**.

Alle diese Angaben hält die Plattform bereit. Du musst sie nicht abschreiben.

> [!IMPORTANT]
> **Welche Zitierweise gilt, sagt deine Schule oder deine Lehrkraft.** Die Vorgaben
> unterscheiden sich zwischen Fächern und Arbeitsformen. Die Plattform liefert die
> **Angaben** — in welche Form du sie bringst, steht in deiner Vorgabe.

---

## Im Chat

Unter einer Antwort steht ein kleiner Knopf **„Herkunft"** — immer dann, wenn die Plattform
weiß, welches Modell geantwortet hat. Ein Klick zeigt:

```
Text: gpt-oss-120b
Erzeugt am 29.08.2026, 07:31
```

![„Herkunft“ unter einer Antwort aufgeklappt, mit Modell, Datum und „Angaben zum Zitieren kopieren“](/help-images/zitieren/herkunft.png)

Darunter liegt **„Angaben zum Zitieren kopieren"**. Das legt einen fertigen Textbaustein in
die Zwischenablage:

```
{{plattform}}, Modell gpt-oss-120b, abgerufen am 29.08.2026, 07:31
Eigene Eingabe: „Erkläre mir bitte den Wasserkreislauf für eine Klassenarbeit in Klasse 7."
```

Geklappt hat es, wenn der Knopf kurz **„✓ Kopiert“** zeigt. Dann fügst du den Text in dein
Dokument ein. Zwei Dinge dabei:

- **„Eigene Eingabe“ ist nur deine Frage direkt vor dieser Antwort**, nicht das ganze Gespräch.
  Ist sie länger als 300 Zeichen, endet sie mit „…“. Haben frühere Fragen die Antwort geprägt,
  ergänze sie selbst.
- **Schreib den Modellnamen genau so ab**, wie er dasteht — nicht „ChatGPT“ oder „die KI“.
  Erst der genaue Name sagt, womit die Antwort entstanden ist.

## Bei Bildern

Ein Bild hat eine **eigene** Herkunft — es stammt aus einem anderen Modell als der Text
drumherum. Beides steht deshalb getrennt:

```
Text: gpt-oss-120b
Bild: FLUX.2-klein-4B
```

> [!IMPORTANT]
> **Der Bild-Prompt ist nicht deine Eingabe.** Du hast vielleicht „zeichne mir dazu ein
> Schema" geschrieben — die ausführliche Bildbeschreibung hat das Sprachmodell daraus
> gemacht. Im Textbaustein steht das ausdrücklich dabei:
>
> ```
> Bild erzeugt mit FLUX.2-klein-4B. Bild-Prompt (vom Sprachmodell formuliert):
> „Ein Schema des Wasserkreislaufs mit beschrifteten Pfeilen"
> ```
>
> Diesen Prompt als eigene Formulierung auszugeben wäre eine Falschangabe.

## In der Werkstatt

Unter jedem Eintrag steht, womit er erzeugt wurde („Erzeugt mit `FLUX.2-klein-4B`"), und es
gibt einen Knopf **„Zitieren"** mit demselben Textbaustein.

Das ist der Ort, an dem du nachsiehst, wenn du ein Bild aus der Werkstatt in ein Dokument
übernimmst: Die Angabe bleibt am Produkt, auch wenn der Chat längst gelöscht ist.

## In exportierten Dokumenten

Exportiert deine Schule Arbeitsblätter mit **Herkunftszeile** (eine Einstellung, die die
Administration setzt), steht am Ende jedes PDF-, Word- oder ODT-Exports:

```
Erstellt mit {{plattform}} · Modell gpt-oss-120b · 29.08.2026
```

Sie erscheint nur bei Dokumenten, die aus einer KI-Antwort entstanden sind — was du selbst
geschrieben hast, bleibt unmarkiert.

---

## Weiter

- [Den Chat nutzen](chat.md)
- [Werkstatt](werkstatt.md)
- [Datenschutz](datenschutz.md)

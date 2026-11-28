---
subtitle: "Benutzerhandbuch"
---

# Über dieses Handbuch

Dieses Handbuch richtet sich an Personen, die Texte und Bilder mit EntityGuard anonymisieren. Es erklärt die Oberfläche **Anonymisieren** und gibt einen Überblick, was mit Ihren Daten geschieht. Die Einrichtung beschreibt das Administrationshandbuch, die Anbindung per Programmcode die API-Dokumentation (`docs/api.md`).

EntityGuard ersetzt personenbezogene Angaben (Namen, E-Mail-Adressen, Telefonnummern, Adressen, Datumsangaben, IBAN usw.) durch Platzhalter wie `[NAME_1]` oder `[EMAIL_1]`. Der maskierte Text kann danach ohne Bedenken an ein Sprachmodell oder einen Cloud-Dienst gegeben werden.

> **Wichtig:** Die Erkennung arbeitet automatisiert und kann Treffer übersehen oder zu viel maskieren. Prüfen Sie das Ergebnis, bevor Sie es weitergeben. Die Bilderkennung ist **Beta**.

# Erste Schritte

## Anmelden

1. Öffnen Sie die Adresse Ihrer EntityGuard-Instanz im Browser, z. B. `http://localhost:9500`.
2. Geben Sie **Benutzername** und **Passwort** ein und klicken Sie auf **Anmelden**.

![Anmeldeseite](bilder/benutzer/01-anmeldung.png)

> Nach einem Neustart des Dienstes werden alle Sitzungen beendet. Melden Sie sich dann einfach erneut an.

## Aufbau der Oberfläche

Links finden Sie die Navigation, rechts den Inhalt der gewählten Seite. Ihre Rolle bestimmt, was Sie sehen: **Viewer** können Texte und Bilder anonymisieren und Konfigurationen einsehen, **Admins** können zusätzlich Einstellungen ändern.

![Dashboard](bilder/benutzer/02-dashboard.png)

| Menüpunkt | Zweck |
|---|---|
| **Dashboard** | Überblick über den Zustand der Instanz |
| **Anonymisieren** | Texte und Bilder maskieren |
| **Bild-OCR** | Einstellungen der Bilderkennung |
| **Entitäten** | Arten von Daten, die erkannt werden |
| **Modelle** | Zusätzliche KI-Modelle zur Erkennung |
| **Ausnahmeliste** | Begriffe, die nie maskiert werden |
| **API-Schlüssel**, **Benutzer**, **Audit-Log**, **Tracing** | Nur für Admins |
| **API & Handbuch** | Verweise auf die Handbücher und Schnellstart für die API |

# Text anonymisieren

1. Wählen Sie **Anonymisieren** und oben rechts **Text**.
2. Fügen Sie den Text in das linke Feld ein oder laden Sie eine `.txt`- oder `.md`-Datei mit **Datei laden**.
3. Das Ergebnis erscheint rechts. Treffer sind farbig hervorgehoben.
4. Mit **Kopieren** übernehmen Sie den maskierten Text, mit **Leeren** beginnen Sie neu.

![Text-Modus mit Ergebnis](bilder/benutzer/03-sanitize-text.png)

Jeder Treffer erhält einen nummerierten Platzhalter, z. B. `[EMAIL_1]`, `[EMAIL_2]`. Der Originalwert wird beim Darüberfahren mit der Maus angezeigt. Der Text zwischen den Treffern bleibt Zeichen für Zeichen unverändert.

> Die Seite hält keine Daten vor. Nach dem Schließen des Fensters ist der Inhalt weg.

# Dokument anonymisieren (Bild oder PDF)

Im Modus **Dokument** verarbeitet EntityGuard Bilder und PDFs. Bei einem Bild liest es den Text per OCR, erkennt sensible Angaben und überdeckt sie schwarz. Ein **PDF** wird seitenweise verarbeitet: Hat eine Seite eine brauchbare Textebene, liest EntityGuard den Text direkt (schnell und ohne Lesefehler), sonst per OCR (Scans, Seiten mit eingebetteten Bildern). Sie müssen nichts auswählen.

1. Wählen Sie **Anonymisieren** und oben rechts **Dokument**.
2. Klicken Sie auf **Datei laden** und wählen Sie ein PNG, JPEG, WebP oder PDF. Sie können die Datei auch ablegen.
3. Links sehen Sie das Original mit **roten Markierungen** an den Stellen, die geschwärzt werden. Rechts steht das redigierte Bild.
4. Mit **PNG laden** (Bild) bzw. **PDF laden** (Dokument) speichern Sie das Ergebnis. Bei PDFs blättern Sie über **‹ ›** durch die Seiten. Unter dem Ergebnis steht je Seite, ob Textebene oder OCR benutzt wurde. Das geschwärzte PDF besteht aus Bildern, ohne auswählbaren Text und ohne Metadaten.

![Bild-Modus: Original links, redigiertes Bild rechts](bilder/benutzer/04-sanitize-bild.png)

Unter dem Ergebnis sehen Sie die verwendete OCR-Engine, die Dauer, die Konfidenz und die Anzahl der geschwärzten Stellen, dazu den maskierten OCR-Text zur Kontrolle.

## Grenzen der Bilderkennung

- Erkannt wird nur **gedruckter Text**. Handschrift, Gesichter, Logos und Barcodes werden nicht erkannt.
- Bei kleiner Schrift oder schlechter Auflösung kann der Text falsch gelesen werden. Dann wird auch nicht korrekt geschwärzt.
- Die Standard-Schwärzung deckt die **ganze OCR-Zeile** eines Treffers ab. Das ist robuster gegen Textreste.
- Das Bild wird nur im Arbeitsspeicher verarbeitet und nicht gespeichert.

> **Beta:** Prüfen Sie jedes geschwärzte Bild, bevor Sie es weitergeben. Bei Unsicherheit nutzen Sie den Text-Modus.

# Platzhalter verstehen

| Platzhalter | Bedeutung |
|---|---|
| `[NAME_1]` | Person |
| `[EMAIL_1]` | E-Mail-Adresse |
| `[ADRESSE/ORT_1]` | Ort oder Adresse |
| `[DATUM/ZEIT_1]` | Datum oder Uhrzeit |
| `[SENSITIV_1]` | Treffer ohne eigenen Platzhalter |

Welche Platzhalter es gibt, legen Admins unter **Entitäten** fest. Ohne weitere Einstellung bekommt jedes Vorkommen eine eigene Nummer. Über die API lässt sich einstellen, dass gleiche Werte denselben Platzhalter teilen (`reuse_placeholders`).

# Hilfe und häufige Fragen

Etwas wurde nicht maskiert.
:   Die Erkennung kann Treffer übersehen. Melden Sie das Ihrem Admin: Er kann Muster ergänzen oder zusätzliche Modelle aktivieren.

Ein Begriff wird fälschlich maskiert.
:   Admins können Begriffe in die **Ausnahmeliste** aufnehmen, z. B. Firmennamen.

Das Bild wird nicht verarbeitet.
:   Prüfen Sie Format (PNG, JPEG, WebP) und Größe. Ist die Bildverarbeitung ausgeschaltet, meldet die Seite das. Das lässt sich unter **Bild-OCR** ändern (nur Admins).

Wie binde ich die Funktion in eigene Skripte ein?
:   Siehe `docs/api.md` und die Beispiele in `docs/beispiele/`. Dort liegt auch ein Jupyter Notebook für mehrere PDFs.

![API & Handbuch in der Anwendung](bilder/benutzer/05-howto.png)

![Kassenbon Tracker](https://raw.githubusercontent.com/keesedip/ha-kassenbon-tracker/main/kassenbon_tracker/logo.png)

# Home Assistant App (Add-on): Kassenbon Tracker

Der **Kassenbon Tracker** liest automatisch (täglich, wöchentlich oder per Intervall) deine PDF-Kassenbons aus einem **E-Mail-Postfach (IMAP)** und/oder dem lokalen Home-Assistant-Ordner (`/share/kassenbons`) aus, kategorisiert und gruppiert alle gekauften Produkte und stellt ein eigenes Dashboard in der Home-Assistant-Seitenleiste (Ingress) sowie native **Home Assistant Sensoren** bereit.

## Schnellstart in Home Assistant

1. Konfiguriere auf dem Tab **Konfiguration** deinen Zeitplan sowie optional dein IMAP-Postfach oder eine Hybrid-KI.
2. Aktiviere auf dem Tab **Info** die Option **In der Seitenleiste anzeigen** und starte die App.
3. Öffne **Kassenbons** in der Home-Assistant-Seitenleiste:
   - Lade PDF-Bons direkt per Drag & Drop hoch,
   - lege PDFs über Samba unter `/share/kassenbons` ab,
   - klicke auf **Synchronisieren**, um dein IMAP-Postfach abzurufen, oder
   - teste alles sofort über **Beispiel-Bons laden**.

## E-Mail-Abruf (IMAP) einrichten

Für digitale Supermarkt-Bons (REWE eBon, dm, Lidl, EDEKA, Rossmann, Kaufland):

1. Lege in deinem Postfach idealerweise einen Ordner `Kassenbons` samt automatischer Mail-Regel an.
2. Aktiviere `imap_enabled: true` und trage Serverdaten ein:
   - **Gmail**: `imap.gmail.com`, Port `993`, SSL `true` *(Google App-Passwort verwenden)*
   - **GMX**: `imap.gmx.net`, Port `993`, SSL `true` *(IMAP in GMX freischalten)*
   - **WEB.DE**: `imap.web.de`, Port `993`, SSL `true` *(IMAP in WEB.DE freischalten)*
   - **iCloud**: `imap.mail.me.com`, Port `993`, SSL `true` *(Apple App-spezifisches Passwort verwenden)*
3. Setze `imap_folder: "Kassenbons"`. Wenn in diesem Ordner ausschließlich Bons liegen, kannst du `imap_subject_filter` leer lassen.

## Optionale Hybrid-KI

Standardmäßig läuft die Erkennung **100 % lokal** (`ai_provider: "none"`) inkl. deutschem Tesseract-OCR für gescannte Bons und lernfähigem Regelwerk. Optional kannst du unter **Konfiguration** eine KI zuschalten:

- `ai_provider`: `gemini`, `openai` oder `ollama`
- `ai_mode`:
  - `fallback` *(empfohlen)*: Erst lokaler Parser; die KI springt nur ein, wenn die Summe abweicht oder viele Artikel nicht eindeutig zugeordnet werden konnten.
  - `always`: Jeder Kassenbon wird direkt per KI extrahiert und kategorisiert (lokaler Parser bleibt Offline-Fallback).

## Home Assistant Sensoren

Alle Sensoren werden automatisch über die Supervisor API gepflegt (kein MQTT nötig):

| Entity ID | Bedeutung |
| --- | --- |
| `sensor.kassenbon_ausgaben_woche` | Ausgaben in der aktuellen Kalenderwoche |
| `sensor.kassenbon_ausgaben_monat` | Ausgaben im aktuellen Monat (Attribute: Vormonat, % Veränderung, Kategorien) |
| `sensor.kassenbon_ausgaben_jahr` | Ausgaben im aktuellen Jahr |
| `sensor.kassenbon_durchschnitt_woche` | Wochendurchschnitt |
| `sensor.kassenbon_durchschnitt_monat` | Monatsdurchschnitt |
| `sensor.kassenbon_durchschnitt_jahr` | Jahresdurchschnitt (bei < 12 Monaten hochgerechnet) |
| `sensor.kassenbon_letzter_einkauf` | Betrag des letzten Einkaufs (Attribute: Händler, Datum, Artikelanzahl) |
| `sensor.kassenbon_statistik` | Anzahl eingelesener Bons (Attribute: Gesamtausgaben, Kategorien) |

### Beispiel für dein Home Assistant Dashboard (Lovelace)

```yaml
type: entities
title: Einkaufs- & Lebensmittelkosten
entities:
  - entity: sensor.kassenbon_ausgaben_woche
    name: Diese Woche
  - entity: sensor.kassenbon_ausgaben_monat
    name: Dieser Monat
  - entity: sensor.kassenbon_durchschnitt_woche
    name: Ø pro Woche
  - entity: sensor.kassenbon_durchschnitt_monat
    name: Ø pro Monat
  - entity: sensor.kassenbon_durchschnitt_jahr
    name: Ø pro Jahr
  - entity: sensor.kassenbon_letzter_einkauf
    name: Letzter Einkauf
```

## Datensicherung & Datenschutz

- Alle Daten (`kassenbon_tracker.db` und archivierte PDFs) liegen im Home-Assistant-Datenverzeichnis `/data` der App und werden automatisch in **Home Assistant Backups** einbezogen.
- Ohne aktivierte externe KI (`ai_provider: "none"` oder lokales `ollama`) verlassen deine Kassenbons dein Heimnetz nicht.

## Support & Quellcode

GitHub-Repository: [keesedip/ha-kassenbon-tracker](https://github.com/keesedip/ha-kassenbon-tracker)

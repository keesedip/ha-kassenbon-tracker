# Kassenbon Tracker (Home Assistant App / Add-on)

Der **Kassenbon Tracker** liest automatisch (täglich oder wöchentlich) PDF-Kassenbons aus deinem **E-Mail-Postfach (IMAP)** und/oder dem lokalen Home-Assistant-Ordner (`/share/kassenbons`) aus, kategorisiert und gruppiert alle gekauften Produkte und stellt ein eigenes Dashboard direkt in der Home-Assistant-Seitenleiste (Ingress) sowie native **Home Assistant Sensoren** bereit.

## Funktionen

- **Automatischer Abruf**: Täglich, wöchentlich oder stündlich per Zeitplan + jederzeit manuell über die Oberfläche oder API (`POST /api/sync`).
- **E-Mail-Postfach (IMAP)**: Perfekt für digitale Kassenbons (REWE eBon, dm, Lidl, EDEKA, Rossmann, IKEA, Bauhaus).
- **Lokaler Ordner + Web-Upload**: Zusätzlich werden PDFs aus `/share/kassenbons` sowie per Drag & Drop in der App eingelesen (Duplikate werden per SHA-256 verhindert).
- **Hybrid-Erkennung**:
  - **100 % lokal als Standard**: Layout-bewusste PDF-Textextraktion + deutsches Tesseract-OCR für gescannte Bons + deutsches Supermarkt-Wörterbuch + lernfähige eigene Regeln.
  - **Optionale KI**: Gemini, OpenAI oder lokales Ollama zuschaltbar (`fallback` nur bei schwierigen Bons oder `always`).
- **Auswertung & Kostenverlauf**:
  - Kosten je **Artikel / Produktgruppe** (inkl. Ø-Preis & Preisverlauf / Inflationstrend)
  - Kosten je **Kategorie** (Donut + Monatsdurchschnitt + Klick-Filter)
  - Kosten je **Einkauf** und **Händler**
  - **Kostenverlauf** umschaltbar zwischen **Wöchentlich**, **Monatlich** und **Jährlich** inkl. Durchschnittslinie (**Ø Woche**, **Ø Monat**, **Ø Jahr**).
- **Home Assistant Sensoren**: Automatische Aktualisierung über die Supervisor API (kein MQTT erforderlich).

## Empfohlene Einrichtung: IMAP-Postfach für eBons

1. Lege in deinem E-Mail-Postfach am besten einen eigenen Ordner `Kassenbons` und eine automatische Filterregel an (z. B. Absender `ebon@rewe.de`, `dm.de`, `lidl.de`, `edeka.de` → in Ordner `Kassenbons` verschieben).
2. Aktiviere in den Add-on-Optionen `imap_enabled: true` und trage Server, Benutzername und Passwort ein:
   - **Gmail**: Host `imap.gmail.com`, Port `993`, SSL `true` — *wichtig*: Nutze ein **Google App-Passwort** (bei aktivierter 2FA).
   - **GMX**: Host `imap.gmx.net`, Port `993`, SSL `true` (IMAP in den GMX-Einstellungen freischalten).
   - **WEB.DE**: Host `imap.web.de`, Port `993`, SSL `true`.
   - **iCloud**: Host `imap.mail.me.com`, Port `993`, SSL `true` (Apple App-spezifisches Passwort).
3. Optional: Setze `imap_folder: "Kassenbons"` und lasse `imap_subject_filter` leer, wenn in diesem Ordner ohnehin nur Kassenbons landen.

## Bereitgestellte Home Assistant Sensoren

Nach jedem Import aktualisiert das Add-on automatisch folgende Entitäten:

| Entity ID | Bedeutung |
| --- | --- |
| `sensor.kassenbon_ausgaben_woche` | Ausgaben in der aktuellen Kalenderwoche |
| `sensor.kassenbon_ausgaben_monat` | Ausgaben im aktuellen Monat (inkl. Vormonat & Kategorien als Attribute) |
| `sensor.kassenbon_ausgaben_jahr` | Ausgaben im aktuellen Jahr |
| `sensor.kassenbon_durchschnitt_woche` | Wochendurchschnitt |
| `sensor.kassenbon_durchschnitt_monat` | Monatsdurchschnitt |
| `sensor.kassenbon_durchschnitt_jahr` | Jahresdurchschnitt (bei < 12 Monaten hochgerechnet) |
| `sensor.kassenbon_letzter_einkauf` | Betrag des letzten Einkaufs (Attribute: Händler, Datum, Artikelanzahl) |
| `sensor.kassenbon_statistik` | Gesamtanzahl eingelesener Bons (Attribute: Gesamtausgaben, Kategorien) |

### Beispiel für eine Home Assistant Dashboard-Karte (Lovelace)

```yaml
type: entities
title: Einkaufs- & Lebensmittelkosten
entities:
  - entity: sensor.kassenbon_ausgaben_woche
  - entity: sensor.kassenbon_ausgaben_monat
  - entity: sensor.kassenbon_durchschnitt_woche
  - entity: sensor.kassenbon_durchschnitt_monat
  - entity: sensor.kassenbon_durchschnitt_jahr
  - entity: sensor.kassenbon_letzter_einkauf
```

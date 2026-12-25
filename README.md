<p align="center">
  <img src="docs/images/logo.png" alt="Kassenbon Tracker — Home Assistant App" width="680" />
</p>

<p align="center">
  <a href="https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fkeesedip%2Fha-kassenbon-tracker">
    <img src="https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg" alt="Open your Home Assistant instance and show the add add-on repository dialog with a specific repository URL pre-filled." />
  </a>
</p>

# Home Assistant App (Add-on): Kassenbon Tracker

Der **Kassenbon Tracker** ist eine **Home Assistant App (Add-on)** für Home Assistant OS und Home Assistant Supervised. Sie liest deine PDF-Kassenbons automatisch täglich oder wöchentlich aus, kategorisiert und gruppiert alle gekauften Produkte, erstellt einen interaktiven **Kostenverlauf inkl. Wochen-, Monats- und Jahresdurchschnitt** direkt in der Home-Assistant-Seitenleiste (Ingress) und veröffentlicht native **Home Assistant Sensoren**.

---

## Vorschau

### Übersicht, Kostenverlauf & Durchschnitte
![Übersicht & Kostenverlauf](docs/images/01-overview-dashboard.png)

### Einkäufe prüfen, korrigieren & Regeln lernen
![Einkaufsdetails und Regellernen](docs/images/02-receipt-detail-modal.png)

### Produktgruppen, Ø-Preise & Preisverlauf (Inflationstracker)
| Produktgruppen-Übersicht | Preisverlauf pro Produktgruppe |
| :---: | :---: |
| ![Artikel & Produktgruppen](docs/images/03-products-overview.png) | ![Preisverlauf Milch](docs/images/04-product-price-history.png) |

### Automatischer Sync, PDF-Upload & Home Assistant Sensoren
![Sync & Home Assistant Sensoren](docs/images/05-sync-ha-sensors.png)

---

## Funktionsumfang

- **Direkt in Home Assistant integriert (Ingress)**: Eigenes, offline-fähiges Dashboard in der Home-Assistant-Seitenleiste – ohne Portfreigabe und ohne separaten Login.
- **Automatischer Abruf (täglich / wöchentlich / Intervall)**:
  - **E-Mail-Postfach (IMAP)** – ideal für digitale Kassenbons (REWE eBon, dm, Lidl, EDEKA, Rossmann, Kaufland, Bauhaus, IKEA).
  - **Lokaler Home-Assistant-Ordner (`/share/kassenbons`)** – z. B. über das Samba-Share-Add-on oder Syncthing.
  - **Direkt-Upload in der App** – einfach per Drag & Drop am PC oder vom Smartphone über die Home Assistant Companion App.
  - Automatischer **Duplikatsschutz** per SHA-256-Prüfsumme.
- **Hybrid-PDF-Erkennung**:
  - **100 % lokal als Standard**: Layout-genaue PDF-Textextraktion + integriertes deutsches Tesseract-OCR für gescannte Papierbons + deutsches Supermarkt-Regelwerk (17 Kategorien, Erkennung von Mengen/Gewichten, Pfand & Rabatten).
  - **Lernfähige Regeln**: Korrigierst du einen Artikel in der Oberfläche, speichert ein Klick die Regel dauerhaft und wendet sie rückwirkend auf bestehende Einkäufe an.
  - **Optionale KI (Hybrid)**: Gemini, OpenAI oder lokales Ollama zuschaltbar (`fallback` nur bei unsicheren Bons oder `always`).
- **Auswertungen & Kostenverlauf**:
  - Kosten je **Einkauf**, **Händler**, **Kategorie** und **Produktgruppe / Artikel** (inkl. Preisverlauf & Inflationstrend).
  - Interaktiver Kostenverlauf umschaltbar zwischen **Wöchentlich**, **Monatlich** und **Jährlich** inkl. Durchschnittslinie (**Ø Woche**, **Ø Monat**, **Ø Jahr**).
  - Excel-kompatibler **CSV-Export**.
- **Native Home Assistant Sensoren**: Automatische Aktualisierung von 8 `sensor.kassenbon_*`-Entitäten über die Supervisor API (kein MQTT-Broker erforderlich).
- **Automatisch im Home Assistant Backup**: Datenbank (`/data/kassenbon_tracker.db`) und archivierte PDFs (`/data/pdfs`) werden automatisch in regulären Home Assistant Backups mitgesichert.

---

## Installation in Home Assistant

### Methode 1: 1-Klick-Installation (empfohlen)

1. Klicke oben auf den Button **„Add Repository“** (My Home Assistant).
2. Bestätige in deiner Home-Assistant-Instanz das Hinzufügen des Repositories `https://github.com/keesedip/ha-kassenbon-tracker`.
3. Öffne im **Add-on Store** die App **Kassenbon Tracker** und klicke auf **Installieren**.

### Methode 2: Manuell im Home Assistant Add-on Store

1. Öffne in Home Assistant **Einstellungen → Apps (Add-ons) → Add-on Store**.
2. Klicke oben rechts auf **⋮ → Repositories**.
3. Füge folgende URL hinzu und klicke auf **Hinzufügen**:
   ```text
   https://github.com/keesedip/ha-kassenbon-tracker
   ```
4. Lade die Seite ggf. kurz neu, wähle **Kassenbon Tracker** aus und klicke auf **Installieren**.

### Nach der Installation

1. Wechsle auf den Tab **Konfiguration** und stelle deinen gewünschten Zeitplan sowie optional IMAP / KI ein (siehe unten).
2. Aktiviere auf dem Tab **Info** die Option **In der Seitenleiste anzeigen** (und bei Bedarf **Watchdog** sowie **Beim Booten starten**).
3. Klicke auf **Starten** und öffne anschließend **Kassenbons** in der Home-Assistant-Seitenleiste (oder klicke auf **Web-UI öffnen**).

> **Tipp zum schnellen Ausprobieren:** Wenn du noch keine eigenen PDFs hochgeladen hast, kannst du auf der Startseite der App mit einem Klick **„Beispiel-Bons laden“** wählen, um alle Diagramme, Durchschnitte und Sensoren sofort mit realistischen deutschen Supermarkt-Bons zu testen.

---

## Konfiguration in Home Assistant

Alle Einstellungen werden direkt in Home Assistant unter **Einstellungen → Apps (Add-ons) → Kassenbon Tracker → Konfiguration** vorgenommen.

### 1. Zeitplan

| Option | Standard | Beschreibung |
| --- | --- | --- |
| `schedule_mode` | `daily` | `daily` (täglich), `weekly` (wöchentlich), `interval_hours` (alle X Stunden) oder `manual` (nur manuell) |
| `schedule_time` | `06:30` | Uhrzeit (`HH:MM`) für den täglichen oder wöchentlichen Abruf |
| `schedule_weekday` | `sun` | Wochentag bei `weekly` (`mon`, `tue`, `wed`, `thu`, `fri`, `sat`, `sun`) |
| `schedule_interval_hours` | `24` | Intervall in Stunden bei `interval_hours` (1–168) |

### 2. E-Mail-Abruf (IMAP) für digitale Kassenbons

Digitale Kassenbons (z. B. **REWE eBon**, **dm**, **Lidl**, **EDEKA**, **Rossmann**, **Kaufland**) kommen in Deutschland meist direkt als PDF per E-Mail.

**Empfohlener Aufbau im Postfach:** Lege in deinem Mailkonto einen eigenen Ordner `Kassenbons` sowie eine Filterregel für deine Supermarkt-Absender an, sodass alle eBons automatisch dort landen.

| Option | Standard | Beschreibung |
| --- | --- | --- |
| `imap_enabled` | `false` | Aktiviert den automatischen IMAP-Abruf |
| `imap_host` | `""` | IMAP-Server (siehe Tabelle unten) |
| `imap_port` | `993` | Port (Standard `993` für SSL/TLS) |
| `imap_use_ssl` | `true` | Verschlüsselte SSL/TLS-Verbindung |
| `imap_username` | `""` | E-Mail-Adresse / Benutzername |
| `imap_password` | `""` | Passwort bzw. **App-Passwort** |
| `imap_folder` | `INBOX` | Zu durchsuchender Ordner (z. B. `Kassenbons`) |
| `imap_subject_filter` | `eBon,Kassenbon,Beleg,Quittung,Rechnung,Receipt` | Kommagetrennte Betreff-Stichwörter (leer lassen, um alle Mails mit PDF im Ordner zu prüfen) |
| `imap_sender_filter` | `""` | Optionaler Absender-Filter, z. B. `rewe,edeka,lidl,dm,rossmann` |
| `imap_processed_folder` | `""` | Optionaler Zielordner zum Verschieben bereits eingelesener Mails |
| `imap_lookback_days` | `90` | Rückblick-Zeitraum in Tagen |

**Typische IMAP-Serverdaten:**

| Anbieter | IMAP-Server | Port / SSL | Hinweis |
| --- | --- | --- | --- |
| **Gmail** | `imap.gmail.com` | `993` / SSL | **Google App-Passwort** erforderlich (bei 2-Faktor-Authentifizierung) |
| **GMX** | `imap.gmx.net` | `993` / SSL | IMAP/POP3 in den GMX-Einstellungen aktivieren |
| **WEB.DE** | `imap.web.de` | `993` / SSL | IMAP/POP3 in den WEB.DE-Einstellungen aktivieren |
| **iCloud Mail** | `imap.mail.me.com` | `993` / SSL | Apple **App-spezifisches Passwort** nutzen |
| **mailbox.org** | `imap.mailbox.org` | `993` / SSL | Reguläres Postfach-Passwort |

### 3. Lokaler Home-Assistant-Ordner & OCR

| Option | Standard | Beschreibung |
| --- | --- | --- |
| `watch_folder` | `/share/kassenbons` | Überwachter Ordner in Home Assistant (per Samba-Share erreichbar unter `\\homeassistant\share\kassenbons`) |
| `ocr_enabled` | `true` | Nutzt lokales deutsches Tesseract-OCR, falls ein PDF ein reiner Foto-Scan ohne Textebene ist |

### 4. Optionale Hybrid-KI

Standardmäßig arbeitet das Add-on **100 % lokal und kostenlos**. Bei Bedarf kannst du optional eine KI zuschalten:

| Option | Standard | Beschreibung |
| --- | --- | --- |
| `ai_provider` | `none` | `none` (rein lokal), `gemini`, `openai` oder `ollama` (lokal im Heimnetz) |
| `ai_mode` | `fallback` | `fallback` = erst lokaler Parser, KI nur bei niedriger Sicherheit oder vielen „Sonstiges“-Artikeln; `always` = immer KI nutzen |
| `ai_api_key` | `""` | API-Schlüssel für Gemini oder OpenAI (für Ollama leer lassen) |
| `ai_model` | `gemini-2.5-flash` | Modellname, z. B. `gemini-2.5-flash`, `gpt-4o-mini` oder `llama3.2` |
| `ai_base_url` | `http://localhost:11434` | URL für lokales Ollama (z. B. `http://192.168.1.50:11434`) oder OpenAI-kompatible APIs |

### 5. Home Assistant Sensoren & Allgemeines

| Option | Standard | Beschreibung |
| --- | --- | --- |
| `ha_sensors_enabled` | `true` | Veröffentlicht automatisch alle `sensor.kassenbon_*`-Entitäten in Home Assistant |
| `currency` | `EUR` | Währungscode für Dashboard und Sensoren |
| `log_level` | `info` | Protokoll-Detailgrad (`debug`, `info`, `warning`, `error`) |

---

## Home Assistant Sensoren

Die App aktualisiert beim Start sowie nach jedem Import oder Bearbeiten automatisch folgende Entitäten über die Home Assistant Supervisor API:

| Entity ID | Einheit | Beschreibung | Wichtige Attribute |
| --- | --- | --- | --- |
| `sensor.kassenbon_ausgaben_woche` | `EUR` | Ausgaben der aktuellen Kalenderwoche | `wochendurchschnitt` |
| `sensor.kassenbon_ausgaben_monat` | `EUR` | Ausgaben des aktuellen Monats | `vormonat`, `veraenderung_prozent`, `monatsdurchschnitt`, `kategorien` |
| `sensor.kassenbon_ausgaben_jahr` | `EUR` | Ausgaben des aktuellen Jahres | `jahresdurchschnitt`, `hochgerechnet` |
| `sensor.kassenbon_durchschnitt_woche` | `EUR` | Wochendurchschnitt | `erfasste_wochen` |
| `sensor.kassenbon_durchschnitt_monat` | `EUR` | Monatsdurchschnitt | `erfasste_monate` |
| `sensor.kassenbon_durchschnitt_jahr` | `EUR` | Jahresdurchschnitt (bei < 12 Monaten hochgerechnet) | `hochgerechnet`, `erfasste_jahre` |
| `sensor.kassenbon_letzter_einkauf` | `EUR` | Betrag des letzten Einkaufs | `haendler`, `datum`, `artikelanzahl` |
| `sensor.kassenbon_statistik` | `Bons` | Gesamtanzahl eingelesener Bons | `gesamtausgaben`, `artikel_gesamt`, `durchschnitt_pro_einkauf`, `kategorien_monat`, `kategorien_gesamt` |

---

## Dashboard- & Automations-Beispiele für Home Assistant

### Lovelace-Karten: Kostenübersicht + Monatskategorien

```yaml
type: vertical-stack
cards:
  - type: entities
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

  - type: markdown
    title: Kategorien (Aktueller Monat)
    content: >
      {% set cats = state_attr('sensor.kassenbon_ausgaben_monat', 'kategorien') or {} %}
      {% if cats | length == 0 %}
        Noch keine Ausgaben in diesem Monat.
      {% else %}
      | Kategorie | Ausgaben |
      | :--- | ---: |
      {% for name, amount in cats.items() -%}
      | {{ name }} | **{{ '%.2f' | format(amount) | replace('.', ',') }} €** |
      {% endfor %}
      {% endif %}
```

### Automation: Budget-Warnung per Home Assistant App

```yaml
alias: "Kassenbon: Monatsbudget-Warnung"
description: "Sendet eine Benachrichtigung, sobald die Monatsausgaben 500 € überschreiten."
trigger:
  - platform: numeric_state
    entity_id: sensor.kassenbon_ausgaben_monat
    above: 500
action:
  - service: notify.notify
    data:
      title: "Monatsbudget erreicht"
      message: >
        Deine Einkaufsausgaben in diesem Monat liegen aktuell bei
        {{ states('sensor.kassenbon_ausgaben_monat') }} €
        (Ø Monat: {{ states('sensor.kassenbon_durchschnitt_monat') }} €).
mode: single
```

### Automation: Wöchentliche Ausgaben-Zusammenfassung (Sonntagabend)

```yaml
alias: "Kassenbon: Wöchentlicher Rückblick"
trigger:
  - platform: time
    at: "20:00:00"
condition:
  - condition: time
    weekday:
      - sun
action:
  - service: notify.notify
    data:
      title: "Einkaufskosten diese Woche"
      message: >
        Diese Woche: {{ states('sensor.kassenbon_ausgaben_woche') }} €
        (Ø Woche: {{ states('sensor.kassenbon_durchschnitt_woche') }} €).
        Aktueller Monat: {{ states('sensor.kassenbon_ausgaben_monat') }} €.
mode: single
```

---

## Fehlerbehebung

- **Protokolle prüfen**: Öffne in Home Assistant **Einstellungen → Apps (Add-ons) → Kassenbon Tracker → Protokoll** (für ausführliche Ausgaben `log_level: debug` aktivieren).
- **IMAP-Anmeldung schlägt fehl**: Bei Gmail und iCloud funktioniert das normale Kontopasswort nicht – erstelle dort ein App-Passwort. Bei GMX/WEB.DE muss IMAP in den Webmail-Einstellungen aktiviert sein.
- **Sensoren erscheinen nach HA-Neustart kurz als „unbekannt“**: Klicke in der App unter **Sync & HA-Sensoren** auf **„Sensoren aktualisieren“** oder starte das Add-on neu; beim nächsten geplanten Sync werden alle Sensoren ebenfalls automatisch neu gesetzt.
- **Einzelne Artikel landen in „Sonstiges“**: Öffne den Einkauf im Tab **Einkäufe**, wähle die gewünschte Kategorie/Produktgruppe, setze den Haken bei **„Als Regel merken“** und speichere – ab sofort werden alle passenden Artikel automatisch richtig zugeordnet.

---

## Lizenz

MIT

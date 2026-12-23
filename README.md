# Home Assistant Add-on (App): Kassenbon Tracker

Ein vollständiges **Home Assistant Add-on (App)**, das PDF-Kassenbons automatisch täglich oder wöchentlich aus einem **E-Mail-Postfach (IMAP)** sowie dem lokalen Ordner `/share/kassenbons` ausliest, Produkte kategorisiert & gruppiert, Kostenverläufe inkl. **Wochen-, Monats- und Jahresdurchschnitt** visualisiert und native **Home Assistant Sensoren** bereitstellt.

## Installation in Home Assistant

### Variante A: Als lokales Add-on (am schnellsten, ohne GitHub)

1. Kopiere den Ordner `kassenbon_tracker/` in das Verzeichnis `/addons/kassenbon_tracker/` deiner Home-Assistant-Instanz (z. B. über das Samba-Share Add-on oder SSH).
2. Öffne in Home Assistant **Einstellungen → Add-ons (Apps) → Add-on Store → ⋮ (oben rechts) → Nach Updates suchen**.
3. Scrolle nach unten zu **Lokale Add-ons** → **Kassenbon Tracker** → **Installieren**.
4. Konfiguriere unter **Konfiguration** deinen Zeitplan, optional dein IMAP-Postfach und ggf. einen KI-Anbieter.
5. Aktiviere **In der Seitenleiste anzeigen** und starte das Add-on.

### Variante B: Über ein eigenes GitHub-Repository

1. Lade dieses gesamte Verzeichnis (`repository.yaml` + `kassenbon_tracker/`) in ein GitHub-Repository hoch.
2. Öffne in Home Assistant **Einstellungen → Add-ons (Apps) → Add-on Store → ⋮ → Repositories** und füge die GitHub-URL hinzu.
3. Installiere **Kassenbon Tracker** aus dem Store.

### Variante C: Standalone via Docker Compose (z. B. für Home Assistant Container)

```bash
docker compose up -d --build
```

Die Oberfläche ist anschließend unter `http://<HOST>:8099` erreichbar. Über `KT_HA_BASE_URL` und `KT_HA_TOKEN` in `docker-compose.yml` können auch im Standalone-Betrieb alle `sensor.kassenbon_*` Entitäten direkt an Home Assistant gesendet werden.

## Architekturüberblick

- `kassenbon_tracker/app/parser.py`: Deutscher Kassenbon-PDF-Parser (`pdfplumber` Layout-Extraktion, `pypdf` & `tesseract-ocr-deu` Fallback, Erkennung von Mengen-/Gewichtszeilen, Pfand & Rabatten, Konfidenz-Prüfung).
- `kassenbon_tracker/app/categorizer.py`: 17 deutsche Alltagskategorien, Eigenmarken-Normalisierung zu Produktgruppen & priorisiertes benutzerdefiniertes Regelwerk.
- `kassenbon_tracker/app/ai_enhancer.py`: Optionale Hybrid-KI für Gemini, OpenAI und lokales Ollama (`fallback` oder `always`).
- `kassenbon_tracker/app/ingestion.py`: IMAP-Abruf (SSL/STARTTLS, Absender-/Betreff-Filter, optionales Verschieben verarbeiteter Mails), `/share/kassenbons`-Scanner & SHA-256-Duplikatsschutz.
- `kassenbon_tracker/app/analytics.py`: Kostenverlauf (wöchentlich/monatlich/jährlich), Wochen-/Monats-/Jahresdurchschnitt, Kategorie-/Händler-Aufteilung und Artikel-Preisverlauf.
- `kassenbon_tracker/app/ha_sensors.py`: Veröffentlicht 8 native `sensor.kassenbon_*` Entitäten in Home Assistant.
- `kassenbon_tracker/app/static/`: Offline-fähiges Home-Assistant-Ingress-Dashboard mit interaktiven SVG-Diagrammen, Inline-Bearbeitung und Ein-Klick-Regellernen.

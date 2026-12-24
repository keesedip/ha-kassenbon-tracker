# Changelog

## 1.0.2

- Fix im Einkaufs-Modal: Der obere Button **Speichern** speichert jetzt sowohl die Kopfdaten als auch **alle geänderten Positionen und „Als Regel merken“-Haken** (zählt ungespeicherte Änderungen als `Alle speichern (N)` und markiert bearbeitete Zeilen).
- Verbesserte PDF-Textextraktion für EDEKA-eBons (verhindert ineinander geschobene Zeichen wie `Haferfloc0k,e8n5 € x 2`) inkl. Erkennung von Inline-Mengenangaben (`0,85 € x 2`).
- Erweiterte deutsche Kategorisierungsregeln (z. B. `*creme` wie `Handcreme`, `*brød`/`*brot`, `Haferflocken`, `Linsen`) und automatische Regel-Deduplizierung.

## 1.0.1

- Docker-Build-Fix für Home Assistant OS / Supervisor: `build.yaml` an das Supervisor-Schema angepasst und `Dockerfile` + `run.sh` sowohl für Debian (`apt-get`) als auch Alpine (`apk` / `/bin/ash`) kompatibel gemacht.

## 1.0.0

- Erstveröffentlichung des Home Assistant Add-ons **Kassenbon Tracker**.
- Automatischer täglicher/wöchentlicher PDF-Abruf über IMAP (E-Mail) und lokalen Ordner `/share/kassenbons`.
- Hybrid-PDF-Parser für deutsche Supermarkt-Kassenbons inkl. Tesseract-OCR-Fallback und optionaler KI (Gemini, OpenAI, Ollama).
- Lernfähiges Kategorie- und Produktgruppen-Regelwerk.
- Interaktives Home Assistant Ingress Dashboard mit Wochen-, Monats- und Jahresdurchschnitt, Kostenverlauf, Kategorie-/Händler-Analyse und Produkt-Preisverlauf.
- Automatische Veröffentlichung nativer Home Assistant Sensoren (`sensor.kassenbon_*`).

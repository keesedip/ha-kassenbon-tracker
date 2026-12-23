# Changelog

## 1.0.1

- Docker-Build-Fix für Home Assistant OS / Supervisor: `build.yaml` an das Supervisor-Schema angepasst und `Dockerfile` + `run.sh` sowohl für Debian (`apt-get`) als auch Alpine (`apk` / `/bin/ash`) kompatibel gemacht.

## 1.0.0

- Erstveröffentlichung des Home Assistant Add-ons **Kassenbon Tracker**.
- Automatischer täglicher/wöchentlicher PDF-Abruf über IMAP (E-Mail) und lokalen Ordner `/share/kassenbons`.
- Hybrid-PDF-Parser für deutsche Supermarkt-Kassenbons inkl. Tesseract-OCR-Fallback und optionaler KI (Gemini, OpenAI, Ollama).
- Lernfähiges Kategorie- und Produktgruppen-Regelwerk.
- Interaktives Home Assistant Ingress Dashboard mit Wochen-, Monats- und Jahresdurchschnitt, Kostenverlauf, Kategorie-/Händler-Analyse und Produkt-Preisverlauf.
- Automatische Veröffentlichung nativer Home Assistant Sensoren (`sensor.kassenbon_*`).

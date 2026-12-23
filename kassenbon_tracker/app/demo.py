"""Sample realistic German supermarket receipts for quick testing and UI exploration."""

from __future__ import annotations

import hashlib
from datetime import date, timedelta

from app.config import AppConfig
from app.database import Database
from app.parser import parse_receipt_text


SAMPLE_RECEIPT_TEMPLATES: list[tuple[int, str, str]] = [
    (
        2,
        "rewe_ebon_aktuell.pdf",
        """REWE Markt GmbH
Hauptstr. 42, 80331 München
Datum: {date}  Uhrzeit: 17:42
----------------------------------------
JA! H-VOLLMILCH 3,5% 1L           2,18 B
  2 Stk x 1,09
REWE BIO BANANEN                  1,89 B
  0,790 kg x 2,39 EUR/kg
KERRYGOLD ORIG. BUTTER            2,49 B
GOUDA JUNG SCHEIBEN 400G          2,99 B
HÄHNCHENBRUSTFILET 400G           5,49 B
BARILLA SPAGHETTI NO.5            1,99 B
PASSIERTE TOMATEN 500G            0,89 B
RISPENTOMATEN                     2,49 B
SALATGURKE STÜCK                  0,99 B
GEROLSTEINER SPRUDEL 6X1,5L       4,99 A
PFAND 6X0,25 EINWEG               1,50 A
PFAND RÜCKGABE                   -1,00 A
PAYBACK COUPON RABATT            -1,50 B
----------------------------------------
SUMME EUR                        25,39
EC-KARTE                         25,39
""",
    ),
    (
        7,
        "lidl_plus_bon.pdf",
        """LIDL Dienstleistung GmbH & Co. KG
Berliner Allee 15, 10117 Berlin
Datum: {date}  11:18
----------------------------------------
MILBONA SKYR NATUR 500G           1,49 B
2x MILBONA FRISCHMILCH 1,5%       2,18 B
BIO EIER 10 STÜCK                 3,29 B
LAUGENBREZEL                      1,18 B
  2 Stk x 0,59
VOLLKORNBROT 500G                 1,79 B
PAPRIKA MIX 500G                  2,29 B
KARTOFFELN 2,5KG                  2,99 B
LACHFILET FRISCH 300G             6,99 B
MILKA ALPENMILCH SCHOKOLADE       1,49 B
LIDL PLUS RABATT                 -1,20 B
----------------------------------------
ZU ZAHLEN EUR                    22,49
GIROCARD                         22,49
""",
    ),
    (
        14,
        "dm_drogerie_ebon.pdf",
        """dm-drogerie markt GmbH + Co. KG
Am Platz 8, 70173 Stuttgart
Datum: {date}  15:05
----------------------------------------
BALEA DUSCHGEL SENSITIVE          0,65 A
ELMEX ZAHNPASTA 75ML              3,45 A
SANFT&SICHER TOILETTENPAPIER      4,25 A
DENKMIT SPÜLMASCHINENTABS         4,95 A
DENKMIT ALLZWECKREINIGER          1,45 A
DM BIO HAFERDRINK BARISTA         2,90 B
  2 Stk x 1,45
DM BIO HAFERFLOCKEN 500G          1,25 B
----------------------------------------
GESAMT EUR                       18,90
MASTERCARD                       18,90
""",
    ),
    (
        23,
        "edeka_kassenbon.pdf",
        """EDEKA Center Südwest
Marktplatz 3, 79098 Freiburg
Datum: {date}  18:20
----------------------------------------
JACOBS KRÖNUNG KAFFEE 500G        6,99 B
RINDERHACKFLEISCH 500G            5,79 B
G&G MOZZARELLA 125G               0,89 B
CHAMPIGNONS BRAUN 400G            2,29 B
BROKKOLI 500G                     1,69 B
ÄPFEL ELSTAR 1KG                  2,49 B
PAULANER SPEZI 0,5L               4,74 A
  6 Stk x 0,79
PFAND 6X0,08 MEHRWEG              0,48 A
DR. OETKER PIZZA SALAMI           3,49 B
HARIBO GOLDBÄREN                  1,19 B
----------------------------------------
SUMME EUR                        30,04
EC-KARTE                         30,04
""",
    ),
    (
        35,
        "rewe_ebon_vormonat_1.pdf",
        """REWE Markt GmbH
Hauptstr. 42, 80331 München
Datum: {date}  16:50
----------------------------------------
JA! H-VOLLMILCH 3,5% 1L           2,10 B
  2 Stk x 1,05
KERRYGOLD ORIG. BUTTER            2,29 B
REWE BIO BANANEN                  1,79 B
SALAMI EDEL 150G                  2,49 B
TOASTBROT VOLLKORN                1,59 B
OLIVENÖL NATIV EXTRA 500ML        7,49 B
BASMATI REIS 1KG                  2,99 B
KROMBACHER PILS 6X0,5L            5,99 A
PFAND 6X0,08                      0,48 A
FUNNY-FRISCH CHIPSFRISCH          1,99 B
----------------------------------------
SUMME EUR                        29,20
EC-KARTE                         29,20
""",
    ),
    (
        49,
        "kaufland_bon_vormonat.pdf",
        """Kaufland Warenhandel GmbH
Industriestr. 20, 50667 Köln
Datum: {date}  10:12
----------------------------------------
K-CLASSIC VOLLMILCH 1L            2,97 B
  3 Stk x 0,99
K-CLASSIC GOUDA 400G              2,79 B
K-CLASSIC EIER 10ER               2,99 B
PUTENBRUST AUFSCHNITT             1,89 B
KAROTTEN 1KG                      1,39 B
ZWIEBELN 1KG                      1,49 B
AVOCADO STÜCK                     2,98 B
  2 Stk x 1,49
HOHES C ORANGENSAFT 1L            2,69 B
PERSIL WASCHMITTEL GEL            8,99 A
KÜCHENROLLE 4 ROLLEN              2,49 A
----------------------------------------
SUMME EUR                        30,67
GIROCARD                         30,67
""",
    ),
    (
        68,
        "aldi_sued_bon.pdf",
        """ALDI SÜD Dienstleistungs-SE
Ringstr. 11, 60311 Frankfurt
Datum: {date}  14:33
----------------------------------------
MILSANI H-MILCH 3,5%              1,90 B
  2 Stk x 0,95
BIO BANANEN                       1,69 B
BIO HAFERFLOCKEN                  0,89 B
SCHWEINESCHNITZEL 500G            4,99 B
PENNE RIGATE 500G                 0,99 B
PESTO BASILIKUM                   1,49 B
MINERALWASSER MEDIUM 6X1,5L       1,74 A
PFAND 6X0,25                      1,50 A
PFAND RÜCKGABE                   -1,50 A
RITTER SPORT NUSS                 1,39 B
----------------------------------------
SUMME EUR                        15,08
EC-KARTE                         15,08
""",
    ),
    (
        85,
        "rewe_ebon_vor_3_monaten.pdf",
        """REWE Markt GmbH
Hauptstr. 42, 80331 München
Datum: {date}  18:02
----------------------------------------
JACOBS KRÖNUNG KAFFEE 500G        6,49 B
JA! H-VOLLMILCH 3,5% 1L           1,98 B
  2 Stk x 0,99
KERRYGOLD ORIG. BUTTER            2,19 B
ERDBEEREN 500G                    3,49 B
FELDSALAT 150G                    1,79 B
BROT BAUERNKRUSTE                 2,89 B
ROTWEIN PRIMITIVO 0,75L           5,99 A
TOILETTENPAPIER 8 ROLLEN          3,99 A
----------------------------------------
SUMME EUR                        28,81
EC-KARTE                         28,81
""",
    ),
]


def seed_demo_receipts(db: Database, config: AppConfig) -> int:
    """Insert realistic German supermarket receipts (deduplicated by hash) for exploration."""
    today = date.today()
    rules = db.list_rules()
    imported = 0

    for days_ago, filename, template in SAMPLE_RECEIPT_TEMPLATES:
        dt = today - timedelta(days=days_ago)
        text = template.format(date=dt.strftime("%d.%m.%Y"))
        file_hash = hashlib.sha256(f"demo::{filename}::{dt.isoformat()}".encode("utf-8")).hexdigest()
        if db.receipt_exists_by_hash(file_hash):
            continue
        parsed = parse_receipt_text(
            text=text,
            filename=filename,
            custom_rules=rules,
            currency=config.currency,
            fallback_date=dt,
        )
        db.save_receipt(
            parsed=parsed,
            file_hash=file_hash,
            source="demo",
            filename=filename,
            source_ref="Demo-Kassenbon",
        )
        imported += 1

    return imported

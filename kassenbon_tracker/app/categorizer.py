"""German grocery product categorization and product-group normalization engine."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable


@dataclass(frozen=True)
class CategoryDef:
    name: str
    color: str
    icon: str


DEFAULT_CATEGORIES: list[CategoryDef] = [
    CategoryDef("Obst & Gemüse", "#22c55e", "🥦"),
    CategoryDef("Milchprodukte & Eier", "#38bdf8", "🥛"),
    CategoryDef("Fleisch & Wurst", "#ef4444", "🥩"),
    CategoryDef("Fisch & Meeresfrüchte", "#06b6d4", "🐟"),
    CategoryDef("Backwaren & Brot", "#f59e0b", "🥖"),
    CategoryDef("Grundnahrungsmittel & Konserven", "#eab308", "🍝"),
    CategoryDef("Tiefkühl & Fertiggerichte", "#6366f1", "🧊"),
    CategoryDef("Süßwaren & Snacks", "#ec4899", "🍫"),
    CategoryDef("Getränke Alkoholfrei", "#0ea5e9", "🥤"),
    CategoryDef("Alkohol", "#a855f7", "🍷"),
    CategoryDef("Kaffee & Tee", "#92400e", "☕"),
    CategoryDef("Drogerie & Hygiene", "#14b8a6", "🧴"),
    CategoryDef("Haushalt & Reinigung", "#64748b", "🧽"),
    CategoryDef("Tierbedarf", "#84cc16", "🐾"),
    CategoryDef("Pfand & Leergut", "#10b981", "♻️"),
    CategoryDef("Rabatte & Coupons", "#f97316", "🏷️"),
    CategoryDef("Sonstiges", "#94a3b8", "📦"),
]

CATEGORY_COLORS: dict[str, str] = {c.name: c.color for c in DEFAULT_CATEGORIES}
CATEGORY_ICONS: dict[str, str] = {c.name: c.icon for c in DEFAULT_CATEGORIES}


@dataclass
class CustomRule:
    id: int
    pattern: str
    match_type: str  # contains | regex | exact
    category: str
    product_group: str
    priority: int = 100


# Built-in German supermarket rules: (keyword_regex, product_group, category)
# Ordered from most specific to more general.
BUILTIN_RULES: list[tuple[str, str, str]] = [
    # Pfand & Leergut
    (r"\b(pfand|leergut|einwegpfand|mehrwegpfand|dpg[- ]?pfand|kastenpfand)\b", "Pfand & Leergut", "Pfand & Leergut"),
    # Rabatte & Coupons
    (r"\b(rabatt|coupon|lidl\s*plus|payback|sofortrabatt|preisnachlass|aktion|treue|gutschein|nachlass|reduziert)\b", "Rabatt / Coupon", "Rabatte & Coupons"),

    # Obst & Gemüse
    (r"\bbanan\w*", "Bananen", "Obst & Gemüse"),
    (r"\b(apfel|äpfel|aepfel|elstar|braeburn|pink\s*lady|jonagold|gala)\b", "Äpfel", "Obst & Gemüse"),
    (r"\b(birne|birnen)\b", "Birnen", "Obst & Gemüse"),
    (r"\b(erdbeer\w*|himbeer\w*|heidelbeer\w*|blaubeer\w*|brombeer\w*|beeren)\b", "Beeren", "Obst & Gemüse"),
    (r"\b(traube\w*|weintraube\w*)\b", "Trauben", "Obst & Gemüse"),
    (r"\b(orange\w*|mandarin\w*|clementin\w*|zitrone\w*|limette\w*|grapefruit)\b", "Zitrusfrüchte", "Obst & Gemüse"),
    (r"\b(avocado\w*)\b", "Avocado", "Obst & Gemüse"),
    (r"\b(mango|ananas|kiwi|melone|wassermelone|pfirsich|nektarine|pflaume|kirsche\w*)\b", "Obst (Sonstiges)", "Obst & Gemüse"),
    (r"\b(tomate\w*|rispentom\w*|cherrytom\w*|cocktailtom\w*|romatom\w*)\b", "Tomaten", "Obst & Gemüse"),
    (r"\b(gurke\w*|salatgurk\w*|minigurk\w*)\b", "Gurken", "Obst & Gemüse"),
    (r"\b(paprika\w*|spitzpaprika)\b", "Paprika", "Obst & Gemüse"),
    (r"\b(kartoffel\w*|drillinge|süßkartoffel\w*|suesskartoffel\w*)\b", "Kartoffeln", "Obst & Gemüse"),
    (r"\b(zwiebel\w*|schalotte\w*|knoblauch|lauch|porree|frühlingszw\w*)\b", "Zwiebeln & Knoblauch", "Obst & Gemüse"),
    (r"\b(möhre\w*|moehre\w*|karotte\w*|bundmöhre\w*)\b", "Karotten", "Obst & Gemüse"),
    (r"\b(salat|rucola|feldsalat|eisbergsalat|romana|spinat|babyspinat)\b", "Salat & Spinat", "Obst & Gemüse"),
    (r"\b(brokkoli|blumenkohl|zucchini|aubergine|champignon\w*|pilze|spargel|kohlrabi|sellerie|radieschen|fenchel|kürbis|kuerbis|weißkohl|rotkohl|wirsing|ingwer|kräuter|basilikum|petersilie|schnittlauch)\b", "Gemüse", "Obst & Gemüse"),

    # Milchprodukte & Eier
    (r"\b(haferdrink|hafermilch|sojadrink|sojamilch|mandeldrink|mandelmilch|barista\s*hafer|oatly)\b", "Pflanzendrink", "Milchprodukte & Eier"),
    (r"\b(vollmilch|h-milch|frischmilch|weidemilch|fettarme\s*milch|milch\s*1,5|milch\s*3,5|milch)\b", "Milch", "Milchprodukte & Eier"),
    (r"\b(butter|kerrygold|süßrahm|suessrahm|margarine|rama|becel|sanella|streichzart)\b", "Butter & Margarine", "Milchprodukte & Eier"),
    (r"\b(gouda|emmentaler|edamer|cheddar|mozzarella|parmesan|grana|feta|hirtenkäse|camembert|brie|bergkäse|frischkäse|philadelphia|exquisa|buko|ricotta|mascarpone|käse|kaese|scheibenkäse|reibekäse)\b", "Käse", "Milchprodukte & Eier"),
    (r"\b(joghurt|jogurt|skyr|quark|speisequark|magerquark|kefir|buttermilch|ayran|actimel|danone|alpro)\b", "Joghurt & Quark", "Milchprodukte & Eier"),
    (r"\b(sahne|schlagsahne|koch sahne|creme\s*fraiche|crème\s*fraîche|schmand|saure\s*sahne)\b", "Sahne & Schmand", "Milchprodukte & Eier"),
    (r"\b(eier|freilandeier|bodenhaltung|bio-eier|10\s*eier|6\s*eier)\b", "Eier", "Milchprodukte & Eier"),
    (r"\b(pudding|milchreis|grießbrei|mousse|monte|dessert)\b", "Milchdessert", "Milchprodukte & Eier"),

    # Fleisch & Wurst
    (r"\b(hähnchen\w*|haehnchen\w*|hühner\w*|pute\w*|puten\w*|geflügel\w*)\b", "Geflügel", "Fleisch & Wurst"),
    (r"\b(hackfleisch|rinderhack|gemischtes\s*hack|schweinehack|tatar|bolognese)\b", "Hackfleisch", "Fleisch & Wurst"),
    (r"\b(rind\w*|steak|entrecote|filet|gulasch|schnitzel|schwein\w*|kotelett|nacken|bauchspeck|bacon|geschnetzeltes)\b", "Frischfleisch", "Fleisch & Wurst"),
    (r"\b(salami|schinken|mortadella|lyoner|leberwurst|mettwurst|bratwurst|bockwurst|wiener|frankfurter|currywurst|fleischwurst|aufschnitt|wurst|würstchen|cabano\w*|bifi|fleischsalat)\b", "Wurst & Aufschnitt", "Fleisch & Wurst"),
    (r"\b(tofu|veggie|vegan\w*\s*(schnitzel|wurst|hack|burger|filet)|plant[- ]?based)\b", "Fleischalternative", "Fleisch & Wurst"),

    # Fisch & Meeresfrüchte
    (r"\b(lachs|räucherlachs|forelle|thunfisch|hering|matjes|makrele|kabeljau|seelachs|dorade|garnele\w*|shrimps|fischstäbchen|fischfilet|fisch)\b", "Fisch & Meeresfrüchte", "Fisch & Meeresfrüchte"),

    # Backwaren & Brot
    (r"\b(brötchen|broetchen|semmel|laugenstange|laugenbrezel|brezel|croissant|baguette|ciabatta)\b", "Brötchen & Gebäck", "Backwaren & Brot"),
    (r"\b(toast|sandwich|vollkornbrot|mischbrot|roggenbrot|bauernbrot|dinkelbrot|knäckebrot|knaeckebrot|zwieback|brot|wraptortilla|wraps|pita)\b", "Brot & Toast", "Backwaren & Brot"),
    (r"\b(kuchen|muffin|donut|berliner|krapfen|teilchen|plunder|torte|hefezopf|stollen)\b", "Kuchen & Süßgebäck", "Backwaren & Brot"),

    # Kaffee & Tee
    (r"\b(kaffee|espresso|cappuccino|latte|bohnen|filterkaffee|kaffeepads|kapseln|nespresso|jacobs|lavazza|tchibo|melitta|dallmayr|senseo)\b", "Kaffee", "Kaffee & Tee"),
    (r"\b(tee|kräutertee|früchtetee|grüntee|schwarztee|kamille|pfefferminz|teekanne|messmer)\b", "Tee", "Kaffee & Tee"),

    # Alkohol
    (r"\b(bier|pils|weizen|helles|kölsch|altbier|radler|ipa|krombacher|warsteiner|bitburger|becks|paulaner|erdinger|augustiner|jever|radeberger|veltin\w*|oettinger)\b", "Bier", "Alkohol"),
    (r"\b(wein|rotwein|weißwein|weisswein|rosé|rosewein|riesling|chardonnay|merlot|primitivo|grauburgunder|sekt|prosecco|champagner|aperol|hugo)\b", "Wein & Sekt", "Alkohol"),
    (r"\b(gin|wodka|vodka|rum|whisky|whiskey|likör|likoer|schnaps|korn|jägermeister|ramazzotti|baileys|tequila)\b", "Spirituosen", "Alkohol"),

    # Getränke Alkoholfrei
    (r"\b(mineralwasser|wasser|sprudel|still|medium|gerolsteiner|apollinaris|volvic|vittel|adelholzener|selters|saskia)\b", "Wasser", "Getränke Alkoholfrei"),
    (r"\b(cola|pepsi|fanta|sprite|mezzo|spezi|paulaner\s*spezi|limonade|limo|eistee|fuze|lipton|red\s*bull|energy|monster|bionade|schweppes|schorle|mate)\b", "Softdrinks & Schorle", "Getränke Alkoholfrei"),
    (r"\b(saft|orangensaft|apfelsaft|multivitamin|nektar|smoothie|hohes\s*c|granini|innocent)\b", "Saft & Smoothie", "Getränke Alkoholfrei"),

    # Süßwaren & Snacks
    (r"\b(schokolade|milka|ritter\s*sport|lindt|kinder|duplo|hanuta|ferrero|nutella|toblerone|snickers|mars|twix|bounty|kitkat|praline\w*|nougat)\b", "Schokolade", "Süßwaren & Snacks"),
    (r"\b(chips|flips|nachos|tortilla\s*chips|salzstangen|brezel\s*snacks|cracker|erdnüsse|nüsse|cashew|pistazien|studentenfutter|pringles|funny[- ]?frisch|lorenz)\b", "Chips & Nüsse", "Süßwaren & Snacks"),
    (r"\b(haribo|gummibär\w*|fruchtgummi|lakritz|bonbon|kaugummi|keks\w*|leibniz|oreo|prinzenrolle|waffel\w*|riegel|müsliriegel)\b", "Süßigkeiten & Kekse", "Süßwaren & Snacks"),

    # Tiefkühl & Fertiggerichte
    (r"\b(pizza|tiefkühl|tk-|pommes|kroketten|lasagne|frosta|iglo|dr\.?\s*oetker|wagner|speiseeis|eiscreme|magnum|ben\s*&\s*jerry|häagen|langnese|pfannengericht|fertiggericht)\b", "Tiefkühl & Fertiggerichte", "Tiefkühl & Fertiggerichte"),

    # Grundnahrungsmittel & Konserven
    (r"\b(nudeln|pasta|spaghetti|penne|fusilli|macaroni|tagliatelle|gnocchi|spätzle|barilla|de\s*cecco)\b", "Pasta & Nudeln", "Grundnahrungsmittel & Konserven"),
    (r"\b(reis|basmati|jasminreis|risotto|couscous|bulgur|quinoa|linsen|kichererbsen|bohnen)\b", "Reis & Hülsenfrüchte", "Grundnahrungsmittel & Konserven"),
    (r"\b(mehl|zucker|puderzucker|vanillezucker|backpulver|hefe|salz|pfeffer|gewürz|zimt|paprikapulver|curry|brühe|gemüsebrühe)\b", "Backzutaten & Gewürze", "Grundnahrungsmittel & Konserven"),
    (r"\b(olivenöl|rapsöl|sonnenblumenöl|speiseöl|essig|balsamico|öl\b|oel\b)\b", "Öl & Essig", "Grundnahrungsmittel & Konserven"),
    (r"\b(müsli|muesli|haferflocken|cornflakes|cerealien|granola|porridge|kellogg)\b", "Müsli & Cerealien", "Grundnahrungsmittel & Konserven"),
    (r"\b(marmelade|konfitüre|honig|aufstrich|erdnussbutter|hummus|pesto|tomatenmark|passata|passierte|gehackte\s*tomaten|ketchup|senf|mayonnaise|mayo|sojasauce|sauce|soße|dressing|suppe|eintopf|konserve|mais|erbsen|oliven)\b", "Soßen, Aufstriche & Konserven", "Grundnahrungsmittel & Konserven"),

    # Drogerie & Hygiene
    (r"\b(shampoo|duschgel|duschbad|seife|handseife|deo|deodorant|zahnpasta|zahnbürste|mundspülung|zahnseide|creme|lotion|bodylotion|sonnencreme|lippenpflege|rasierer|rasierklinge|rasierschaum|parfüm|nivea|dove|balea|isana|elmex|oral-b|colgate)\b", "Körperpflege", "Drogerie & Hygiene"),
    (r"\b(toilettenpapier|klopapier|taschentücher|tempo|küchenrolle|zewa|kosmetiktücher|wattepads|wattestäbchen|feuchttücher|windeln|pampers|tampons|binden|slipeinlagen|pflaster)\b", "Hygiene & Papierwaren", "Drogerie & Hygiene"),

    # Haushalt & Reinigung
    (r"\b(waschmittel|weichspüler|persil|ariel|lenor|spülmittel|spülmaschin\w*|geschirrspül\w*|finish|somat|pril|allzweckreiniger|badreiniger|wc[- ]?reiniger|glasreiniger|entkalker|scheuermilch|schwamm|lappen|müllbeutel|gefrierbeutel|alufolie|backpapier|frischhaltefolie|kerze|batterie|glühbirne|tragetasche|tüte)\b", "Haushalt & Reinigung", "Haushalt & Reinigung"),

    # Tierbedarf
    (r"\b(katzenfutter|hundefutter|katzenstreu|leckerli|whiskas|felix|sheba|pedigree|frolic|tiernahrung|vogelfutter)\b", "Tierbedarf", "Tierbedarf"),
]

# Common brand / packaging prefixes & suffixes to strip when creating fallback product groups
BRAND_PREFIXES = re.compile(
    r"^(ja!|gut\s*&\s*günstig|g&g|k-classic|k-bio|rewe\s*(beste\s*wahl|bio|feine\s*welt)?|"
    r"edeka(\s*bio)?|alnatura|bio|dm\s*bio|balea|denkmit|isana|milbona|solevita|freeway|"
    r"alesto|w5|cien|tandil|milsani|gut\s*drei\s*eichen|rio\s*d'oro|penny|netto|"
    r"orig\.?|frisch\w*|dt\.?|ital\.?)\s+",
    re.IGNORECASE,
)

UNIT_SUFFIX = re.compile(
    r"\b\d+(?:[.,]\d+)?\s*(?:x\s*\d+(?:[.,]\d+)?)?\s*(?:kg|g|mg|ml|cl|l|stk|st|er|pack|pck|beutel|dose|fl|%)\b",
    re.IGNORECASE,
)


def normalize_fallback_group(raw_name: str) -> str:
    """Create a clean readable fallback product group name from a raw receipt item string."""
    cleaned = raw_name.strip()
    cleaned = re.sub(r"[*_#@]+", " ", cleaned)
    # Strip trailing tax letters or codes
    cleaned = re.sub(r"\s+[A-D12]$", "", cleaned)
    # Repeatedly strip known supermarket private-label prefixes
    for _ in range(3):
        next_cleaned = BRAND_PREFIXES.sub("", cleaned).strip()
        if next_cleaned == cleaned:
            break
        cleaned = next_cleaned
    cleaned = UNIT_SUFFIX.sub("", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" -.,/()")
    if not cleaned:
        cleaned = raw_name.strip()
    # Keep first 3 meaningful words for grouping
    words = cleaned.split()
    short = " ".join(words[:3]) if len(words) > 3 else cleaned
    return short.title() if short.isupper() else short


def categorize_item(
    raw_name: str,
    custom_rules: Iterable[CustomRule] = (),
    is_deposit: bool = False,
    is_discount: bool = False,
) -> tuple[str, str]:
    """Return (category, product_group) for a receipt line item.

    Custom user rules always take precedence over built-in rules.
    """
    text = raw_name.strip()
    lower = text.lower()

    # 1. Check user-defined custom rules ordered by priority descending
    sorted_rules = sorted(custom_rules, key=lambda r: (-r.priority, r.id))
    for rule in sorted_rules:
        pat = rule.pattern.strip()
        if not pat:
            continue
        matched = False
        if rule.match_type == "exact":
            matched = lower == pat.lower()
        elif rule.match_type == "regex":
            try:
                matched = bool(re.search(pat, text, re.IGNORECASE))
            except re.error:
                matched = False
        else:  # contains
            matched = pat.lower() in lower

        if matched:
            group = rule.product_group.strip() if rule.product_group else normalize_fallback_group(text)
            return rule.category, group

    # 2. Explicit flags from parser
    if is_deposit:
        return "Pfand & Leergut", "Pfand & Leergut"
    if is_discount:
        return "Rabatte & Coupons", "Rabatt / Coupon"

    # 3. Built-in German supermarket rules
    for pattern, product_group, category in BUILTIN_RULES:
        if re.search(pattern, text, re.IGNORECASE):
            return category, product_group

    # 4. Fallback
    return "Sonstiges", normalize_fallback_group(text)

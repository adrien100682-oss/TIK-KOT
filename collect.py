#!/usr/bin/env python3
"""Collecte PAL : catalogue IGDB + annonces eBay -> data/*.json (sans dépendance externe)."""
import os, json, time, re, base64, datetime, urllib.request, urllib.parse, urllib.error, unicodedata, zlib

MAIN_MARKET = "EBAY_FR"      # eBay France
OTHER_MARKETS = ["EBAY_BE", "EBAY_GB", "EBAY_DE", "EBAY_IT", "EBAY_ES"]   # comparaison autres pays (jeux de valeur seulement)
MIN_VALUE = 50               # (autres pays) prix mini pour chercher un jeu
FOREIGN_MAX = 60             # (autres pays) nombre max de jeux cherchés par pays
GBP_EUR = 1.15               # taux approximatif livre -> euro
MAX_CALLS = 4900             # budget d'appels eBay par jour (quota gratuit estimé à ~5000)
DATA = "data"
TODAY = datetime.date.today().isoformat()
EUROPE = {"FR", "BE", "LU", "CH", "DE", "IT", "ES", "GB", "IE", "NL", "PT", "AT"}   # pays de vendeur acceptés
PRIORITY = ["ps3", "x360", "ps4", "xone", "wii", "wiiu", "ds", "3ds", "psp", "ps2"]   # consoles faciles à trouver en brocante/magasin : traitées en premier
CHEAP_MAX = 10          # € : un jeu dont les annonces FR "complet" valent en moyenne moins que ça est jugé "bon marché"
CHEAP_MIN_ADS = 3       # il faut au moins 3 annonces pour être sûr qu'il est bon marché
CHEAP_RECHECK = 30      # jours entre deux contrôles d'un jeu bon marché
PRIORITY_SHARE = 0.7    # au plus 70 % du budget du jour pour les consoles prioritaires : le reste est garanti aux autres consoles (Xbox One, Switch, Saturn, Dreamcast…)
PER_CONSOLE_MAX = 700   # appels max par console et par jour : aucune console ne peut plus monopoliser le quota
CAT_V = 3               # version du catalogue : l'augmenter force sa reconstruction (v3 : titres français/européens d'IGDB)
FRAGILE_MIN = 30        # € : une cote à partir de ce prix qui ne repose que sur UNE annonce est « fragile »
FRAGILE_MAX = 60        # jeux « fragiles » max par console et par jour, revérifiés sur eBay Belgique et Allemagne
FAMOUS_MIN = 30         # notoriété IGDB (notes + abonnés) à partir de laquelle un jeu jamais trouvé est signalé dans le rapport
FR_ALT = re.compile(r"fr|europ|pal|belg|qu[eé]bec", re.I)
MIN_FAME = {"ps4": 3, "xone": 3, "switch": 3, "wiiu": 2, "3ds": 2}   # consoles récentes : on ignore les jeux sans (ou presque) aucune note IGDB (jeux numériques/indépendants invisibles en boutique)
LEFT_OK = 25           # une console est « terminée » s'il reste au plus 25 jeux non cherchés (requêtes en échec)
# Jeux jamais vus en vente : objectif « au moins 1 annonce par jeu du fullset PAL »
# Objectif : au moins 1 annonce pour chaque jeu PHYSIQUE sorti en Europe. Les versions numériques et les jeux non officiels ne nous intéressent pas.
SOLID_ADS = 3           # cote solide = 3 annonces françaises dans la même zone de prix (la plus chère <= 1,5 x la moins chère),
ZONE = 1.5              #   pour le complet ET pour la cartouche seule (consoles à cartouche) : le jeu est alors mis de côté…
SOLID_RECHECK = 30      # … et revérifié seulement une fois par mois
# Jeu déjà vu mais à qui il manque un prix (complet, ou cartouche seule pour le rétro) : recherché chaque semaine (HUNT_EVERY)
TRY_EVERY = 3           # jeu physique sans annonce : nouvel essai tous les 3 jours, avec un intitulé différent à chaque fois…
MAX_TRIES = 3           # … pendant les 3 premiers essais…
HUNT_EVERY = 7          # … puis chaque semaine, sans jamais abandonner (jeux de la liste PAL de référence)
DIGITAL_DAYS = 180      # jeu absent de la liste PAL (ou console sans liste, après 3 essais) : sans doute numérique ou non officiel -> contrôle tous les 6 mois
COMPLETION_SHARE = 0.8  # jusqu'à 80 % des recherches d'une console vont aux jeux sans annonce
# Listes de référence des jeux sortis en Europe (fichiers No-Intro / Redump publiés par libretro), rafraîchies tous les 30 jours
FS_URL = "https://raw.githubusercontent.com/libretro/libretro-database/master/metadat/"
FS_REFRESH = 30
DATS = {"nes": "no-intro/Nintendo - Nintendo Entertainment System.dat", "snes": "no-intro/Nintendo - Super Nintendo Entertainment System.dat",
        "n64": "no-intro/Nintendo - Nintendo 64.dat", "gb": "no-intro/Nintendo - Game Boy.dat", "gbc": "no-intro/Nintendo - Game Boy Color.dat",
        "gba": "no-intro/Nintendo - Game Boy Advance.dat", "ds": "no-intro/Nintendo - Nintendo DS.dat", "3ds": "no-intro/Nintendo - Nintendo 3DS.dat",
        "md": "no-intro/Sega - Mega Drive - Genesis.dat", "sms": "no-intro/Sega - Master System - Mark III.dat", "gg": "no-intro/Sega - Game Gear.dat",
        "ps1": "redump/Sony - PlayStation.dat", "ps2": "redump/Sony - PlayStation 2.dat", "ps3": "redump/Sony - PlayStation 3.dat",
        "psp": "redump/Sony - PlayStation Portable.dat", "gc": "redump/Nintendo - GameCube.dat", "wii": "redump/Nintendo - Wii.dat",
        "xbox": "redump/Microsoft - Xbox.dat", "x360": "redump/Microsoft - Xbox 360.dat", "dc": "redump/Sega - Dreamcast.dat", "saturn": "redump/Sega - Saturn.dat"}
FS_EU = {"europe", "france", "germany", "uk", "united kingdom", "italy", "spain", "netherlands", "sweden", "scandinavia", "belgium", "austria",
         "switzerland", "portugal", "greece", "denmark", "finland", "norway", "poland", "world"}
FS_BAD = re.compile(r"\b(beta|proto|prototype|demo|sample|kiosk|unl|pirate|aftermarket|program|bios|debug|virtual console|switch online|promo|preview|"
                    r"homebrew|magazine|cheat|cheats|playable|psi2|jampack|action replay|gameshark|codebreaker|code breaker|demo disc|"
                    r"official playstation|sampler|xploder|bonus disc|press disc)\b", re.I)
RESET_ONCE = {"ps2": "v2", "gba": "v1"}     # repart de zéro UNE seule fois (efface l'ancien historique, pollué par d'anciennes erreurs de tri)
CJK = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")                      # titres en japonais/chinois/coréen : ignorés

# Consoles dans l'ordre de priorité. Chaque jour, le script traite celles qui sont "à renouveler" (selon "every"),
# les plus en retard d'abord, tant qu'il reste du budget d'appels. Pour en retirer une, supprime sa ligne.
CONSOLES = [
    {"key": "ps1", "name": "PlayStation 1", "igdb": 7, "q": "ps1", "need": [" ps1 ", " psx ", " ps one ", " psone ", " playstation 1 ", " playstation one "], "every": 2},
    {"key": "ps2", "name": "PlayStation 2", "igdb": 8, "q": "ps2", "need": [" ps2 ", " playstation 2 ", " ps 2 "], "every": 2},
    {"key": "gc", "name": "GameCube", "igdb": 21, "q": "gamecube", "need": [" gamecube ", " game cube ", " ngc "], "every": 5},
    {"key": "xbox", "name": "Xbox", "igdb": 11, "q": "xbox", "need": [" xbox "], "every": 5},
    {"key": "ps3", "name": "PlayStation 3", "igdb": 9, "q": "ps3", "need": [" ps3 ", " playstation 3 ", " ps 3 "], "every": 5},
    {"key": "x360", "name": "Xbox 360", "igdb": 12, "q": "xbox 360", "need": [" xbox 360 ", " x360 ", " 360 "], "every": 5},
    {"key": "ps4", "name": "PlayStation 4", "igdb": 48, "q": "ps4", "need": [" ps4 ", " playstation 4 ", " ps 4 "], "every": 5},
    {"key": "xone", "name": "Xbox One", "igdb": 49, "q": "xbox one", "need": [" xbox one ", " xone "], "every": 5},
    {"key": "switch", "name": "Nintendo Switch", "igdb": 130, "q": "switch", "need": [" switch ", " nintendo switch "], "every": 5, "ban": [" switch 2 "]},
    {"key": "wii", "name": "Wii", "igdb": 5, "q": "wii", "need": [" wii "], "every": 12, "ban": [" wii u ", " wiiu "]},
    {"key": "wiiu", "name": "Wii U", "igdb": 41, "q": "wii u", "need": [" wii u ", " wiiu "], "every": 7},
    {"key": "n64", "name": "Nintendo 64", "igdb": 4, "q": "n64", "need": [" n64 ", " nintendo 64 "], "every": 12},
    {"key": "snes", "name": "Super Nintendo", "igdb": 19, "q": "super nintendo", "need": [" snes ", " super nintendo ", " super nes ", " super famicom "], "every": 12},
    {"key": "nes", "name": "NES", "igdb": 18, "q": "nes", "need": [" nes ", " nintendo nes "], "every": 12},
    {"key": "md", "name": "Mega Drive", "igdb": 29, "q": "mega drive", "need": [" mega drive ", " megadrive ", " genesis "], "every": 12},
    {"key": "sms", "name": "Master System", "igdb": 64, "q": "master system", "need": [" master system ", " mastersystem ", " sms "], "every": 12},
    {"key": "gg", "name": "Game Gear", "igdb": 35, "q": "game gear", "need": [" game gear ", " gamegear "], "every": 12},
    {"key": "dc", "name": "Dreamcast", "igdb": 23, "q": "dreamcast", "need": [" dreamcast "], "every": 12},
    {"key": "saturn", "name": "Saturn", "igdb": 32, "q": "saturn", "need": [" saturn ", " sega saturn "], "every": 12},
    {"key": "gba", "name": "Game Boy Advance", "igdb": 24, "q": "game boy advance", "need": [" gba ", " game boy advance ", " gameboy advance "], "every": 12},
    {"key": "gbc", "name": "Game Boy Color", "igdb": 22, "q": "game boy color", "need": [" game boy color ", " gameboy color ", " gbc "], "every": 12},
    {"key": "gb", "name": "Game Boy", "igdb": 33, "q": "game boy", "need": [" game boy ", " gameboy ", " gb "], "every": 12},
    {"key": "ds", "name": "Nintendo DS", "igdb": 20, "q": "nintendo ds", "need": [" nds ", " nintendo ds ", " ds "], "every": 12},
    {"key": "3ds", "name": "Nintendo 3DS", "igdb": 37, "q": "3ds", "need": [" 3ds ", " nintendo 3ds "], "every": 12},
    {"key": "psp", "name": "PSP", "igdb": 38, "q": "psp", "need": [" psp "], "every": 12},
]
for c in CONSOLES:   # mots interdits = mots des autres consoles (sauf ceux contenus dans les nôtres)
    others = {w for o in CONSOLES if o is not c for w in o["need"]}
    c["_ban"] = [w for w in others if not any(w in n for n in c["need"])] + c.get("ban", [])
CART_KEYS = {"nes", "snes", "n64", "gb", "gbc", "gba", "md", "sms", "gg", "ds", "3ds"}   # jeux sur cartouche : on suit le prix de la CARTOUCHE SEULE (« loose »)
for c in CONSOLES:
    c["cart"] = c["key"] in CART_KEYS
ORDER = ["ps2", "ps1", "ps3", "x360", "wii", "ds", "psp", "ps4", "gc", "xbox", "xone", "switch", "wiiu", "3ds", "gba", "gbc", "gb",
         "n64", "snes", "nes", "md", "sms", "gg", "dc", "saturn"]
EVERY = {"ps2": 2, "ps1": 2, "ps3": 3, "x360": 3, "wii": 3, "ds": 4, "psp": 4, "ps4": 4, "gc": 5, "xbox": 5, "xone": 7, "switch": 7}
for c in CONSOLES:
    c["every"] = EVERY.get(c["key"], c["every"])
CONSOLES.sort(key=lambda c: ORDER.index(c["key"]) if c["key"] in ORDER else 99)
COUNTRY_LANG = {"FR": "FR", "BE": "FR", "DE": "DE", "IT": "IT", "ES": "ES", "GB": "EN", "IE": "EN"}   # BE = français « probable »


def http(url, data=None, headers=None, method=None):
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    for i in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503) and i < 2:
                time.sleep(3 * (i + 1))
                continue
            raise RuntimeError(f"HTTP {e.code} sur {url.split('?')[0]} : {e.read()[:200]}")
        except urllib.error.URLError:
            time.sleep(2)
    raise RuntimeError("réseau indisponible")


def load(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return default


def save(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))


def norm(s):
    s = unicodedata.normalize("NFKD", s.lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return " " + re.sub(r"[^a-z0-9]+", " ", s).strip() + " "


STOP = {"the", "a", "an", "of", "and", "de", "la", "le", "les", "du", "des", "et", "der", "die", "das"}

def toks(s):
    return frozenset(w for w in norm(s).split() if w not in STOP)


# ---------- Catalogue IGDB ----------
_TOK = {}

def build_catalog(cfg):
    cid, sec = os.environ["TWITCH_CLIENT_ID"], os.environ["TWITCH_CLIENT_SECRET"]
    if "t" not in _TOK:
        q = urllib.parse.urlencode({"client_id": cid, "client_secret": sec, "grant_type": "client_credentials"})
        _TOK["t"] = http("https://id.twitch.tv/oauth2/token?" + q, data=b"", method="POST")["access_token"]
    tok = _TOK["t"]
    h = {"Client-ID": cid, "Authorization": "Bearer " + tok}
    P = cfg["igdb"]
    typ = ["game_type=(0,8,9,10,11)", "category=(0,8,9,10,11)"]   # jeux principaux, remakes, remasters (pas les DLC, bundles, extensions)
    variantes = [f"platforms=({P}) & release_dates.region=(1,8) & version_parent=null & {t}" for t in typ] + [   # du plus précis au plus large : on garde la première qui renvoie des jeux
        f"platforms=({P}) & release_dates.region=(1,8) & version_parent=null",
        f"platforms=({P}) & release_dates.release_region=(1,8) & version_parent=null",
        f"platforms=({P}) & release_dates.region=(1,8)",
        f"platforms=({P}) & version_parent=null",
        f"platforms=({P})",
    ]
    fields = "name,cover.image_id,platforms"       # + notoriété (nombre de notes / d'abonnés IGDB) + titres alternatifs si IGDB l'accepte
    for f in ("name,cover.image_id,platforms,total_rating_count,follows,alternative_names.name,alternative_names.comment",
              "name,cover.image_id,platforms,total_rating_count,follows", "name,cover.image_id,platforms,total_rating_count"):
        try:
            http("https://api.igdb.com/v4/games", f"fields {f}; where platforms=({P}); limit 1;".encode(), h, "POST")
            fields = f
            break
        except RuntimeError as e:
            print(f"Champs de notoriété refusés ({f}) : {e}")
    def page(where, off):
        body = f"fields {fields}; where {where}; sort id asc; limit 500; offset {off};"
        return http("https://api.igdb.com/v4/games", body.encode(), h, "POST")
    where, first = None, []
    for i, w in enumerate(variantes):
        try:
            first = page(w, 0)
        except RuntimeError as e:
            print(f"Variante {i + 1} refusée : {e}")
            continue
        print(f"Variante {i + 1} : {len(first)} jeux sur la première page")
        if first:
            where = w
            break
    if not where:
        raise RuntimeError(f"IGDB ne renvoie aucun jeu pour {cfg['name']} (numéro de plateforme à vérifier).")
    games, seen, off, pg = [], set(), 0, first
    while True:
        for g in pg:
            n = norm(g["name"])
            if n in seen:
                continue
            seen.add(n)
            img = (g.get("cover") or {}).get("image_id")
            e = {"id": g["id"], "t": g["name"], "cover": img, "x": 1 if g.get("platforms") == [P] else 0,
                 "r": g.get("total_rating_count") or 0, "f": g.get("follows") or 0}
            fr = fr_name(g)
            if fr:
                e["fr"] = fr
            games.append(e)
        if len(pg) < 500:
            break
        off += 500
        time.sleep(0.4)
        pg = page(where, off)
    print(f"Catalogue {cfg['name']} : {len(games)} jeux (avant filtre de notoriété), dont {sum(1 for g in games if g.get('fr'))} avec un titre français/européen")
    mf = MIN_FAME.get(cfg["key"], 0)
    if mf:
        kept = [g for g in games if (g.get("r", 0) + g.get("f", 0)) >= mf]
        if len(kept) >= 300:
            games = kept
            print(f"Catalogue {cfg['name']} : {len(games)} jeux après filtre de notoriété (>= {mf})")
    return {"date": TODAY, "v": CAT_V, "games": games}


def fr_name(g):
    """Titre français (sinon européen) donné par IGDB, s'il est différent du titre principal."""
    best, base = None, toks(g.get("name") or "")
    for a in g.get("alternative_names") or []:
        n, c = (a.get("name") or "").strip(), a.get("comment") or ""
        if not n or CJK.search(n) or not FR_ALT.search(c) or not toks(n) or toks(n) == base:
            continue
        if re.search(r"fr|french|fran", c, re.I):
            return n
        best = best or n
    return best


# ---------- Classement des annonces ----------
def has(t, words):
    return any(w in t for w in words)

BAD = [" lot ", " lots ", " bundle ", " pack ", " custom ", " repro ", " reproduction ", " copie ", " copy ", " backup ",
       " burned ", " grave ", " console ", " manette ", " controller ", " memory card ", " carte memoire ", " poster ",
       " guide ", " film ", " movie ", " soundtrack ", " ost ", " figurine ", " peluche ", " x2 ", " x3 ", " x4 ", " 2 jeux ", " 3 jeux ",
       # cartmods, repros et copies : des faux qui tirent la cote des jeux chers vers le bas
       " cartmod ", " cart mod ", " cardmod ", " modded ", " flash cart ", " flashcart ", " everdrive ", " fan made ", " fanmade ", " homebrew ",
       " translation ", " traduction ", " hack ", " unofficial ", " non officiel ", " bootleg ", " fake ", " faux ", " contrefacon ",
       " au choix ", " a choisir ", " choisissez ", " votre choix ", " your choice ", " choose ", " selection ", " zur auswahl ", " a scelta ", " a elegir ", " plusieurs jeux ", " jeux divers ", " vrac "]
# Jeux japonais / américains / importés : jamais comptés comme PAL
NOT_PAL = [" ntsc ", " nstc ", " ntcs ", " jap ", " japan ", " japon ", " japonais ", " japanese ", " jp ", " usa ", " us import ", " import ", " asia "]
BOX_ONLY = [" boite seule ", " boitier seul ", " boite vide ", " case only ", " box only ", " empty case ", " sans jeu ",
            " jaquette seule ", " notice seule ", " cover only ", " manual only ", " nur ovp ", " nur hulle ", " cover seule "]
DISC_ONLY = [" disque seul ", " cd seul ", " dvd seul ", " loose ", " disc only ", " game only ", " sans boite ",
             " sans boitier ", " sans jaquette ", " sans etui ", " jeu seul ", " cd only ", " ohne hulle ", " ohne ovp ",
             " nur disc ", " nur spiel ", " senza custodia ", " sin caja "]
LOOSE_CART = [" cartouche seule ", " cartouche seul ", " cartouche uniquement ", " cart only ", " cartridge only ", " module seul ",
              " nur modul ", " nur cartridge ", " solo cartucho ", " solo cartuccia ", " en loose "]
INCOMPLETE = [" sans notice ", " sans manuel ", " no manual ", " ohne anleitung ", " notice manquante ", " sans livret "]
NEW_WORDS = [" sealed ", " blister ", " scelle ", " brand new ", " neuf sous ", " factory sealed "]
COMPLETE = [" complet ", " complete ", " cib ", " avec notice ", " avec boite ", " avec boitier ", " boite et notice ",
            " notice incluse ", " with manual ", " avec manuel ", " vollstandig ", " komplett ", " mit anleitung ", " mit ovp ",
            " completo ", " con caja ", " con scatola ", " en boite ", " with box ", " boxed ", " compleet ", " met boekje "]
LANGS = {
    "FR": [" pal fr ", " pal fra ", " francais ", " version francaise ", " fra ", " vf ", " vfr ", " fr ", " frans ", " franse "],
    "DE": [" pal de ", " pal ger ", " deutsch ", " german ", " allemand ", " version allemande "],
    "IT": [" pal it ", " pal ita ", " italiano ", " italian ", " italien ", " ita "],
    "ES": [" pal es ", " pal esp ", " espanol ", " spanish ", " espagnol ", " esp "],
    "EN": [" pal uk ", " pal eng ", " english ", " anglais ", " uk ", " eng "],
}
# Éditions spéciales : le prix ne doit PAS être mélangé avec celui de la version standard
SPECIAL = {
    "collector": [" collector ", " collectors ", " edition collector ", " coffret ", " steelbook ", " ultimate edition ", " deluxe "],
    "limitee": [" limited ", " limitee ", " edition limitee ", " special edition ", " edition speciale ", " anniversary ", " edition anniversaire "],
    "budget": [" platinum ", " greatest hits ", " best of ", " classics ", " player s choice ", " the best ", " essentials "],
    "presse": [" presse ", " press ", " promo ", " promotional ", " not for resale ", " nfr ", " demo ", " preview ",
               " review copy ", " vente interdite ", " exemplaire de presse "],
}

def special(title, gname):
    """Étiquette d'édition spéciale (collector/limitee/budget/presse) ou ''. Ignore les mots qui font partie du nom du jeu."""
    t, gn = norm(title), norm(gname)
    for label, words in SPECIAL.items():
        for w in words:
            if w in t and w not in gn:
                return label
    return ""

def classify(title, cond_id, cfg):
    """Retourne l'état : neuf / complet / disque / boite, ou None si douteux (annonce ignorée)."""
    t = norm(title)
    if has(t, BAD) or has(t, NOT_PAL) or has(t, cfg["_ban"]) or not has(t, cfg["need"]):
        return None
    if has(t, BOX_ONLY):
        return "boite"
    cart = cfg.get("cart")
    if has(t, DISC_ONLY) or (cart and has(t, LOOSE_CART)):
        return "loose" if cart else "disque"
    if has(t, INCOMPLETE):
        return None
    if cond_id in ("1000", "1500") or has(t, NEW_WORDS):
        return "neuf"
    if has(t, COMPLETE):
        return "complet"
    if cond_id in ("2750", "3000", "4000", "5000", "6000"):
        # occasion sans mention de boîte/notice : état incertain (pour une cartouche, le site la compte avec la cartouche seule mais l'indique à part)
        return "incertain"
    return None

def language(title, country):
    """(langue, certaine?) : titre explicite sinon pays du vendeur (probable)."""
    t = norm(title)
    found = [l for l, ws in LANGS.items() if has(t, ws)]
    if len(found) == 1:
        return found[0], True
    if len(found) > 1:
        return None, False
    l = COUNTRY_LANG.get(country)
    return (l, False) if l else (None, False)

def to_eur(v, cur):
    if cur == "EUR":
        return v
    if cur == "GBP":
        return v * GBP_EUR
    return None

def num(v):
    """Lit un nombre même écrit « 26,60 », « 1 249,00 » ou « 1,249.00 »."""
    s = str(v).strip().replace(" ", "").replace("\u00a0", "")
    if "," in s and "." in s:
        s = s.replace(",", "") if s.rfind(".") > s.rfind(",") else s.replace(".", "").replace(",", ".")
    elif "," in s:
        s = s.replace(",", ".")
    return float(s)

def total_price(it):
    p = it.get("price") or {}
    cur = p.get("currency")
    base = to_eur(num(p["value"]), cur) if p.get("value") is not None else None
    if base is None:
        return None
    ship = None
    for o in it.get("shippingOptions") or []:
        c = o.get("shippingCost") or {}
        if c.get("value") is not None and c.get("currency", cur) == cur:
            v = num(c["value"])
            ship = v if ship is None else min(ship, v)
    if ship is None:
        return None          # port inconnu : on ignore plutôt que de fausser le prix
    return round(base + to_eur(ship, cur), 2)

def photo(it):
    u = (it.get("image") or {}).get("imageUrl")
    if not u or not u.startswith("https://"):
        return None
    return re.sub(r"/s-l\d+\.", "/s-l500.", u)

def photos(it):
    """Jusqu'à 5 photos de l'annonce (celles déjà fournies par la recherche : aucun appel eBay supplémentaire)."""
    urls = [(it.get("image") or {}).get("imageUrl")] + [(x or {}).get("imageUrl") for x in it.get("additionalImages") or []]
    out = []
    for u in urls:
        if u and u.startswith("https://"):
            u = re.sub(r"/s-l\d+\.", "/s-l500.", u)
            if u not in out:
                out.append(u)
    return out[:5]


# ---------- eBay ----------
def ebay_token():
    raw = f"{os.environ['EBAY_APP_ID']}:{os.environ['EBAY_CERT_ID']}".encode()
    h = {"Authorization": "Basic " + base64.b64encode(raw).decode(),
         "Content-Type": "application/x-www-form-urlencoded"}
    body = urllib.parse.urlencode({"grant_type": "client_credentials",
                                   "scope": "https://api.ebay.com/oauth/api_scope"}).encode()
    return http("https://api.ebay.com/identity/v1/oauth2/token", body, h, "POST")["access_token"]

def ebay_search(tok, market, q):
    p = urllib.parse.urlencode({"q": q, "limit": 100, "filter": "buyingOptions:{FIXED_PRICE}"})
    h = {"Authorization": "Bearer " + tok, "X-EBAY-C-MARKETPLACE-ID": market,
         "X-EBAY-C-ENDUSERCTX": "contextualLocation=country%3DFR%2Czip%3D77000"}
    return http("https://api.ebay.com/buy/browse/v1/item_summary/search?" + p, headers=h).get("itemSummaries", [])


def misses(info):
    """Nombre de recherches d'affilée sans aucune annonce (anciennes données sans compteur : 1)."""
    if not info or info[2]:
        return 0
    return info[3] if len(info) > 3 else 1

def zone_ok(ps):
    ps = sorted(ps)
    return any(ps[i + 2] <= ZONE * ps[i] for i in range(len(ps) - 2))

def lacking(ks, cfg):
    """Prix manquants : ["complet"] et/ou ["loose"] (cartouche seule, consoles à cartouche)."""
    out = []
    for grp in ((("complet",), ("loose", "incertain")) if cfg.get("cart") else (("complet",),)):
        if not any(len(k.split("|")) == 2 and k.split("|")[1] in grp and h.get("last") for k, h in ks.items()):
            out.append(grp[0])
    return out

def quality(ks, cfg):
    """0 : il manque un prix (complet, ou cartouche seule pour une console à cartouche) ;
    1 : les prix sont connus, mais pas encore 3 annonces françaises dans la même zone de prix ; 2 : cote solide."""
    q = 2
    for grp in ((("complet",), ("loose", "incertain")) if cfg.get("cart") else (("complet",),)):
        has, ps = False, []
        for k, h in ks.items():
            p = k.split("|")
            if len(p) == 2 and p[1] in grp and h.get("last"):
                has = True
                now = h.get("now") or {}
                if p[0] == "FR" and now.get("d") == h.get("date"):
                    ps += [x[0] for x in now.get("top", [])]
        if not has:
            return 0
        if len(ps) < SOLID_ADS or not zone_ok(ps):
            q = 1
    return q

def due(info, fs=1, q=0):
    """Faut-il (re)chercher ce jeu aujourd'hui ?  info = [date, bon_marché, déjà_vu, échecs d'affilée, annonces trouvées] ou None (jamais cherché).
    fs = 2 : jeu de la liste PAL de référence (physique sûr) ; 1 : console sans liste ; 0 : absent de la liste (numérique, non officiel…).
    q = qualité de la cote (voir quality)."""
    if not info:
        return True                       # jamais cherché : un premier essai pour tout le monde
    age = (datetime.date.today() - datetime.date.fromisoformat(info[0])).days
    if info[2]:
        if q == 2 or (info[1] and q == 1):
            return age >= (SOLID_RECHECK if q == 2 else CHEAP_RECHECK)   # cote solide (ou jeu à moins de 10 €) : mis de côté
        return True                       # il manque un prix, ou cote pas encore solide : au rythme de la console
    k = misses(info)
    if fs == 2:
        return age >= (TRY_EVERY if k < MAX_TRIES else HUNT_EVERY)
    if fs == 1 and k < MAX_TRIES:
        return age >= TRY_EVERY
    return age >= DIGITAL_DAYS

def variants(g):
    """Intitulés à essayer tour à tour pour un jeu jamais trouvé : titre, titre PAL, titre français, titre sans sous-titre."""
    v = []
    for x in (g["t"], g.get("pal"), g.get("fr")):
        if x and toks(x) and all(toks(x) != toks(y) for y in v):
            v.append(x)
    short = re.split(r"\s+[-:–]\s+|:\s+", g["t"])[0].strip()
    if short != g["t"] and len(toks(short)) >= 2 and all(toks(short) != toks(y) for y in v):
        v.append(short)
    return v


# ---------- Fullset PAL de référence (No-Intro / Redump via libretro) ----------
_ART = re.compile(r"^(.*?), (The|A|An|Le|La|Les|L'|Des|Un|Une|Der|Die|Das|El|Los|Las|Il|Lo|Gli|I)( - |$)(.*)$")
_ROM = {"ii": "2", "iii": "3", "iv": "4", "vi": "6", "vii": "7", "viii": "8"}

def rtoks(s):
    return frozenset(_ROM.get(w, w) for w in toks(s))

def build_fullset(key):
    with urllib.request.urlopen(FS_URL + urllib.parse.quote(DATS[key]), timeout=90) as r:
        raw = r.read().decode("utf-8", "replace")
    out = {}
    for line in raw.splitlines():
        m = re.match(r'\s*name "(.*)"$', line)
        if not m:
            continue
        n = m.group(1)
        if n.endswith((".iso", ".bin")):
            continue
        tags = re.findall(r"\(([^)]*)\)", n)
        base = re.sub(r"\s*[\(\[].*$", "", n).strip()
        a = _ART.match(base)
        if a:
            base = f"{a.group(2)} {a.group(1)}{a.group(3)}{a.group(4)}".strip()
        if not base or FS_BAD.search(base) or any(FS_BAD.search(t) for t in tags):
            continue
        regs = {p.strip().lower() for t in tags for p in t.split(",")} & FS_EU
        k = toks(base)
        if regs and k:
            out.setdefault(k, [base, set()])[1].update(regs)
    fr = {"europe", "france", "belgium", "switzerland"}        # sorties visibles en France
    return {"date": TODAY, "eu": sorted(v[0] for v in out.values() if v[1] & fr),
            "world": sorted(v[0] for v in out.values() if not v[1] & fr)}   # sorties « monde » ou d'un seul autre pays européen

def get_fullset(key):
    if key not in DATS:
        return None
    path = f"{DATA}/{key}/fullset.json"
    old = load(path)
    if old and (datetime.date.today() - datetime.date.fromisoformat(old["date"])).days < FS_REFRESH:
        return old
    try:
        fs = build_fullset(key)
        if len(fs["eu"]) >= 50:
            os.makedirs(f"{DATA}/{key}", exist_ok=True)
            save(path, fs)
            print(f"Fullset de référence {key} : {len(fs['eu'])} jeux sortis en Europe")
            return fs
    except Exception as e:
        print(f"Liste de référence {key} indisponible : {e}")
    return old

def merge_fullset(games, fs):
    """Marque les jeux du catalogue qui font partie du fullset PAL (fs=1) et ajoute ceux qu'IGDB ne connaît pas (titre PAL)."""
    if not fs:
        for g in games:
            g["fs"] = 1                   # pas de liste de référence (PS4, Xbox One, Switch, Wii U) : on garde tout le catalogue
        return games
    idx = {}
    for g in games:
        g["fs"] = 0
        for x in (g["t"], g.get("fr")):
            if x and rtoks(x):
                idx.setdefault(rtoks(x), g)
    byw = {}
    for k, g in idx.items():
        for w in k:
            byw.setdefault(w, set()).add(k)
    def near(t):                          # même jeu écrit un peu autrement (« 007 - Le monde… » / « Le monde… », sous-titre en plus…)
        k = rtoks(t)
        c = {k2 for w in k for k2 in byw.get(w, ())}
        ok = [k2 for k2 in c if len(k & k2) >= 2 and (k <= k2 or k2 <= k) and len(k ^ k2) <= 2 and not idx[k2].get("fs")]
        return idx[ok[0]] if len(ok) == 1 else None
    extra, used = [], set()
    for t in fs["eu"]:
        g = idx.get(rtoks(t)) or near(t) or near(re.split(r"\s+-\s+", t)[0])
        if g:
            g["fs"] = 2
            if toks(t) != toks(g["t"]) and not g.get("pal"):
                g["pal"] = t
        elif rtoks(t) not in used:
            used.add(rtoks(t))
            extra.append({"id": -(zlib.crc32(t.encode()) % 2000000000 + 1), "t": t, "cover": None, "x": 1, "r": 0, "f": 0, "fs": 2, "ref": 1})
    for t in fs.get("world", []):
        g = idx.get(rtoks(t))
        if g:
            g["fs"] = 2
    return games + extra

def load_scan(key):
    return {} if is_fresh(key) else load(f"{DATA}/{key}/scan.json", {})

def is_fresh(key):
    return key in RESET_ONCE and not os.path.exists(f"{DATA}/{key}/reset_{RESET_ONCE[key]}.flag")

def run_console(cfg, games, tok, budget, refresh=True):
    """Collecte une console. Retourne (appels utilisés, arrêt d'urgence ?, jeux restant à chercher)."""
    key = cfg["key"]
    D = f"{DATA}/{key}"
    os.makedirs(D, exist_ok=True)
    def ld(name, default):          # ancienne organisation : les données PS2 étaient à la racine
        v = load(f"{D}/{name}")
        return v if v is not None else (load(f"{DATA}/{name}", default) if key == "ps2" else default)

    games = [g for g in games if toks(g["t"])]
    gt = {g["id"]: toks(g["t"]) for g in games}
    names = {}                            # tous les intitulés d'un jeu : titre, titre PAL, titre français
    for g in games:
        L = []
        for x in (g["t"], g.get("pal"), g.get("fr")):
            if x and toks(x) and toks(x) not in L:
                L.append(toks(x))
        names[g["id"]] = L
    byw = {}
    for g2, L in names.items():
        for t2 in L:
            for w in t2:
                byw.setdefault(w, set()).add(g2)
    def sup_of(t, gid):           # intitulés d'autres jeux qui contiennent strictement tous les mots de celui-ci (suites, éditions…)
        cands = set.intersection(*(byw.get(w, set()) for w in t)) if t else set()
        return [t2 for g2 in cands if g2 != gid for t2 in names[g2] if t < t2]
    nsup = {gid: [sup_of(t, gid) for t in L] for gid, L in names.items()}
    # Annonce qui contient AUSSI le nom d'un autre jeu plus long (ex. « Vandal Hearts II ... Suikoden 2 » : démo en bonus) :
    # elle appartient à l'autre jeu, pas à celui-ci.
    df = {}
    for t in gt.values():
        for w in t:
            df[w] = df.get(w, 0) + 1
    byrare = {}
    for gid, t in gt.items():
        if t:
            byrare.setdefault(min(t, key=lambda w: (df[w], w)), []).append(gid)
    def other_game(gid, tt):
        t = gt[gid]
        for w in tt:
            for g2 in byrare.get(w, ()):
                t2 = gt[g2]
                if g2 != gid and len(t2) > len(t) and t2 <= tt and not t <= t2:
                    return True
        return False
    flag = f"{D}/reset_{RESET_ONCE[key]}.flag" if key in RESET_ONCE else None
    fresh = is_fresh(key)                                 # première collecte après remise à zéro ?
    if fresh:
        print(f"{cfg['name']} : remise à zéro de l'historique (une seule fois).")
    hist = {} if fresh else ld("history.json", {})
    fxd = {} if fresh else load(f"{D}/fx.json", {})   # jeux dont les autres pays ont été cherchés : date
    sinfo = {} if fresh else load(f"{D}/scan.json", {})   # par jeu : [date de recherche, bon marché ?, déjà vu en vente ?]
    hval = {int(gid): max([h["last"] for h in ks.values() if h.get("last")] or [0]) for gid, ks in hist.items()}
    qcache = {}
    def qual(g):
        if g["id"] not in qcache:
            qcache[g["id"]] = quality(hist.get(str(g["id"])) or {}, cfg)
        return qcache[g["id"]]
    age = lambda g: (datetime.date.today() - datetime.date.fromisoformat((sinfo.get(str(g["id"])) or [TODAY])[0])).days
    todo = [g for g in games if due(sinfo.get(str(g["id"])), g.get("fs", 1), qual(g))]
    seenb = lambda g: (sinfo.get(str(g["id"])) or [0, 0, 0])[2] or g["id"] in hval
    refr = [g for g in todo if seenb(g)]  # déjà vus en vente : on renouvelle leur cote (les plus chers d'abord)
    refr.sort(key=lambda g: (qual(g), -hval.get(g["id"], 0), (sinfo.get(str(g["id"])) or [""])[0]))   # prix manquant d'abord, puis cotes pas encore solides
    hunt = [g for g in refr if qual(g) == 0 and age(g) >= HUNT_EVERY]   # vus, mais il manque le prix complet ou loose : chaque semaine
    hset = {g["id"] for g in hunt}
    refr = [g for g in refr if g["id"] not in hset]
    if not refresh:
        refr = []                         # passage « complétion seule » : la console n'est pas encore à renouveler
    comp = [g for g in todo if not seenb(g)]   # jamais vus : on complète le fullset (jamais cherchés d'abord, puis les plus connus)
    comp.sort(key=lambda g: (-g.get("fs", 1), misses(sinfo.get(str(g["id"]))), -(g.get("r", 0) + g.get("f", 0))))
    print(f"{cfg['name']} : {len(refr)} cotes à renouveler, {len(comp)} jeux jamais vus à chercher, {len(hunt)} jeux à qui il manque un prix, sur {len(games)} jeux")
    seen, rows, searched = set(), [], set()
    state = {"calls": 0, "errors": 0, "stop": False, "amb": 0, "fr": 0, "frag": 0, "new": 0}

    def scan(g, m, q=None):
        if state["stop"] or state["calls"] >= budget:
            return
        state["calls"] += 1
        try:
            items = ebay_search(tok, m, f"{q or g['t']} {cfg['q']}")
        except RuntimeError as e:
            print("Erreur :", e)
            state["errors"] += 1
            if state["errors"] >= 5:
                print("Trop d'erreurs d'affilée : arrêt (quota dépassé ou panne eBay).")
                state["stop"] = True
            return
        state["errors"] = 0
        gid = g["id"]
        qt = toks(q) if q else None
        qsup = sup_of(qt, gid) if qt and qt not in names[gid] else None
        got = 0
        for it in items:
            iid = it["itemId"]
            title = it.get("title", "")
            tt = toks(title)
            ok = next((j for j, t in enumerate(names[gid]) if t <= tt and not any(sp <= tt for sp in nsup[gid][j])), None)
            if ok is None and qsup is not None and qt <= tt and not any(sp <= tt for sp in qsup):
                ok = 9                    # intitulé court (sans sous-titre) recherché aujourd'hui
            ok_en = ok == 0
            if iid in seen or ok is None:
                continue
            if it.get("itemGroupType") or it.get("itemGroupHref") or it.get("itemHref", "").count("|") >= 2:
                continue                  # annonce « au choix » (plusieurs jeux/variantes sous une même annonce) : le prix affiché est celui du moins cher, pas de ce jeu
            if ok_en and other_game(gid, tt):
                state["amb"] += 1
                continue                  # le titre contient le nom d'un autre jeu (démo/bonus) : on ne l'attribue pas à celui-ci
            country = (it.get("itemLocation") or {}).get("country")
            if (country and country not in EUROPE) or CJK.search(title):
                continue                  # vendeur hors Europe ou titre asiatique : on ignore
            cond = classify(title, it.get("conditionId"), cfg)
            lang, sure = language(title, country)
            tot = total_price(it)
            if not cond or not lang or tot is None:
                continue
            if tot >= 300 and state.get("hp", 0) < 30:
                state["hp"] = state.get("hp", 0) + 1
                print("PRIX ÉLEVÉ :", title[:70], "| prix brut :", it.get("price"), "| port :",
                      [o.get("shippingCost") for o in it.get("shippingOptions") or []])
            sp = special(title, g["t"] if ok_en else (q or g.get("pal") or g.get("fr") or g["t"]))
            if not ok_en:
                state["fr"] += 1
            got += 1
            seen.add(iid)
            rows.append({"id": iid, "g": gid, "k": f"{lang}|{cond}" + (f"|{sp}" if sp else ""), "p": tot,
                         "u": it.get("itemWebUrl"), "s": sure, "m": m, "i": photo(it), "im": photos(it), "ti": title[:120]})
        searched.add((gid, m))
        if got and m == MAIN_MARKET and gid in compset:
            state["new"] += 1

    compset = {g["id"] for g in comp}
    comp += hunt
    reserve = min(len(comp), int(budget * COMPLETION_SHARE))
    for g in refr:                        # 1) cotes à renouveler sur eBay.fr (en laissant une part pour compléter le fullset)
        if state["calls"] >= budget - reserve:
            break
        scan(g, MAIN_MARKET)
    for g in comp:                        # 2) jeux jamais vus (un intitulé différent à chaque essai : titre, titre PAL, titre français, titre court), puis prix manquants
        v = variants(g)
        scan(g, MAIN_MARKET, v[misses(sinfo.get(str(g["id"]))) % len(v)])
    for g in refr:                        # 3) s'il reste du budget, la suite des cotes à renouveler
        if (g["id"], MAIN_MARKET) not in searched:
            scan(g, MAIN_MARKET)
    left = sum(1 for g in refr + comp if (g["id"], MAIN_MARKET) not in searched)   # jeux pas encore cherchés (budget épuisé)
    print(f"{cfg['name']} : {state['new']} jeux jamais vus trouvés aujourd'hui, {state['fr']} annonces trouvées grâce à un autre intitulé")
    val = {}                              # 2) autres pays : jeux de valeur seulement
    for r in rows:
        val[r["g"]] = max(val.get(r["g"], 0), r["p"])
    for gid, ks in hist.items():
        for h in ks.values():
            if h.get("last"):
                val[int(gid)] = max(val.get(int(gid), 0), h["last"])
    cand = [g for g in sorted(games, key=lambda g: -val.get(g["id"], 0)) if val.get(g["id"], 0) >= MIN_VALUE]
    per = max(0, min(FOREIGN_MAX, (budget - state["calls"]) // max(1, len(OTHER_MARKETS)))) if refresh else 0
    for m in OTHER_MARKETS:
        for g in cand[:per]:
            scan(g, m)
    # 3) cotes fragiles : chères mais une seule annonce eBay.fr -> on cherche une confirmation en Belgique et en Allemagne
    mc = ("loose", "incertain") if cfg.get("cart") else ("complet",)
    nfr = {}
    for r in rows:
        if r["m"] == MAIN_MARKET and r["k"].count("|") == 1 and r["k"].split("|")[1] in mc and r["k"].startswith("FR|"):
            nfr.setdefault(r["g"], []).append(r["p"])
    done_fx = {g["id"] for g in cand[:per]}
    frag = []
    for g in games:
        gid = g["id"]
        if gid in done_fx:
            continue
        if gid in nfr:
            ps = nfr[gid]
            if len(ps) == 1 and ps[0] >= FRAGILE_MIN:
                frag.append((ps[0], g))
        else:
            for k, h in (hist.get(str(gid)) or {}).items():
                if k.startswith("FR|") and k.count("|") == 1 and k.split("|")[1] in mc and (h.get("last") or 0) >= FRAGILE_MIN and (h.get("now") or {}).get("n", 0) == 1 and (gid, MAIN_MARKET) in searched:
                    frag.append((h["last"], g))
                    break
    frag.sort(key=lambda x: -x[0])
    for _, g in frag[:FRAGILE_MAX]:
        for m in ("EBAY_BE", "EBAY_DE"):
            scan(g, m)
        state["frag"] += 1
    if frag:
        print(f"{cfg['name']} : {len(frag)} cotes fragiles (une seule annonce à {FRAGILE_MIN} € ou plus), {state['frag']} revérifiées en Belgique/Allemagne")
    for g in cand[:per]:
        if (g["id"], OTHER_MARKETS[0] if OTHER_MARKETS else MAIN_MARKET) in searched:
            fxd[str(g["id"])] = TODAY
    save(f"{D}/fx.json", fxd)
    print(f"{cfg['name']} : {state['calls']} appels eBay, {len(rows)} annonces retenues, "
          f"{state['amb']} écartées (titre contenant le nom d'un autre jeu)")

    # Garde-fou : prix aberrant (>= 500 € et >= 40 fois la médiane des autres annonces du même jeu) = ignoré
    bygame = {}
    for r in rows:
        bygame.setdefault(r["g"], []).append(r)
    bad = set()
    for gid, lst in bygame.items():
        for r in lst:
            others = sorted(x["p"] for x in lst if x is not r)
            if r["p"] >= 500 and len(others) >= 2 and r["p"] >= 40 * others[len(others) // 2]:
                bad.add(r["id"])
                print(f"Prix aberrant ignoré : {r['p']} € (autres annonces : {others[:4]}) {r['u']}")
    rows = [r for r in rows if r["id"] not in bad]

    # Mémoire par jeu : bon marché (on le recontrôlera rarement) ou jamais vu (on continue de le chercher)
    by = {}
    for r in rows:
        if r["k"].count("|") == 1 and r["k"].split("|")[1] in (("loose", "incertain") if cfg.get("cart") else ("complet",)):
            by.setdefault(r["g"], {}).setdefault(r["k"].split("|")[0], []).append(r["p"])
    def cheap(gid):
        langs = by.get(gid) or {}
        if len(langs.get("FR", [])) < CHEAP_MIN_ADS:
            return False
        return all(sum(sorted(ps)[:3]) / len(sorted(ps)[:3]) < CHEAP_MAX for ps in langs.values())
    rowg = {r["g"] for r in rows}
    for gid in {g for g, m in searched if m == MAIN_MARKET}:
        was = str(gid) in hist and any(h.get("last") for h in hist[str(gid)].values())
        old = sinfo.get(str(gid))
        vu = 1 if (gid in rowg or was) else 0
        sinfo[str(gid)] = [TODAY, 1 if cheap(gid) else 0, vu, 0 if vu else misses(old) + 1]
    save(f"{D}/scan.json", sinfo)
    print(f"{cfg['name']} : {sum(1 for v in sinfo.values() if v[1])} jeux jugés bon marché (< {CHEAP_MAX} €), "
          f"{sum(1 for v in sinfo.values() if not v[2])} jamais vus en vente")

    # Annonces disparues depuis hier = ventes estimées
    prev = {} if fresh else ld("snap.json", {})
    today_ids = {r["id"] for r in rows}
    gone, snap = {}, {r["id"]: [r["g"], r["k"], r["m"]] for r in rows}
    for iid, v in prev.items():
        gid, k, m = v[0], v[1], (v[2] if len(v) > 2 else MAIN_MARKET)
        if iid in today_ids:
            continue
        if (gid, m) in searched:
            gone[(gid, k)] = gone.get((gid, k), 0) + 1
        else:
            snap[iid] = v                 # pas cherché aujourd'hui : on le garde pour demain
    save(f"{D}/snap.json", snap)

    # Agrégation du jour
    groups = {}
    for r in rows:
        groups.setdefault((r["g"], r["k"]), []).append(r)

    for gk in set(groups) | set(gone):
        gid, k = gk
        lst = sorted(groups.get(gk, []), key=lambda r: r["p"])
        ref = round(sum(r["p"] for r in lst[:3]) / len(lst[:3]), 2) if lst else None
        h = hist.setdefault(str(gid), {}).setdefault(k, {"s": []})
        if ref is not None:
            h["last"], h["date"] = ref, TODAY
        h["s"] = (h["s"] + [[TODAY, ref, len(lst), gone.get(gk, 0)]])[-400:]
        if lst:
            h["now"] = {"n": len(lst), "ref": ref, "min": lst[0]["p"], "url": lst[0]["u"],
                        "top": [[r["p"], r["u"], r.get("i") if j == 0 else None, r.get("ti")] for j, r in enumerate(lst[:3])],
                        "sure": sum(1 for r in lst if r["s"]), "d": TODAY, "imgs": lst[0].get("im") or []}
        else:
            h.pop("now", None)
    scanned = {g for g, m in searched}
    for gid, ks in hist.items():          # annonces plus vues : on retire l'état « en vente »
        for k, h in ks.items():
            if (int(gid), k) in groups or "now" not in h:
                continue
            old = (datetime.date.today() - datetime.date.fromisoformat(h["now"].get("d", TODAY))).days
            if int(gid) not in scanned:   # jeu pas cherché aujourd'hui (bon marché) : on garde l'ancien état un moment
                if old >= 21:
                    h.pop("now")
                continue
            if (k.startswith("FR|") and (int(gid), MAIN_MARKET) in searched) or old >= 7:
                h.pop("now")
    save(f"{D}/history.json", hist)

    # Fichier lu par le site
    limit = (datetime.date.today() - datetime.timedelta(days=30)).isoformat()
    out = []
    for g in games:
        ks = hist.get(str(g["id"]))
        if not ks:
            continue
        d = {}
        for k, h in ks.items():
            e = dict(h.get("now") or {})
            e["last"], e["date"] = h.get("last"), h.get("date")
            e["sold30"] = sum(x[3] for x in h["s"] if x[0] >= limit)
            e["since"] = h["s"][0][0]
            d[k] = e
        out.append({"id": g["id"], "t": g["t"], "cover": g["cover"], "x": g.get("x", 0), "r": g.get("r", 0), "f": g.get("f", 0), "fx": fxd.get(str(g["id"])), "k": d,
                    "fs": g.get("fs", 1)})
    save(f"{D}/latest.json", {"updated": TODAY, "console": cfg["name"], "catalog_total": len(games), "fullset_total": sum(1 for g in games if g.get("fs", 1)), "games": out})
    miss = []                             # jeux physiques sans cote, ou à qui il manque le prix complet / loose (pour le classeur)
    for g in games:
        ks = hist.get(str(g["id"])) or {}
        fsv, k = g.get("fs", 1), misses(sinfo.get(str(g["id"])))
        if not any(h.get("last") for h in ks.values()):
            if fsv == 2 or (fsv == 1 and k < MAX_TRIES):
                miss.append({"id": g["id"], "t": g["t"], "pal": g.get("pal") or g.get("fr"), "cover": g.get("cover"), "m": "", "n": k,
                             "f": g.get("r", 0) + g.get("f", 0)})
        else:
            lk = lacking(ks, cfg)
            if lk:
                miss.append({"id": g["id"], "t": g["t"], "pal": g.get("pal") or g.get("fr"), "cover": g.get("cover"), "m": "/".join(lk), "n": 0,
                             "f": g.get("r", 0) + g.get("f", 0)})
    save(f"{D}/missing.json", {"updated": TODAY, "cart": 1 if cfg.get("cart") else 0, "games": miss})
    if fresh and not state["stop"]:
        with open(flag, "w") as f:
            f.write(TODAY)
    pending = sum(1 for g in games if not (sinfo.get(str(g["id"])) or [0, 0, 0])[2] and str(g["id"]) not in hist
                  and (g.get("fs", 1) == 2 or (g.get("fs", 1) == 1 and misses(sinfo.get(str(g["id"]))) < MAX_TRIES)))   # jeux physiques encore sans annonce
    pending += sum(1 for gid in hist if quality(hist[gid], cfg) == 0 and any(h.get("last") for h in hist[gid].values()))   # … ou sans prix complet / loose
    return state["calls"], state["stop"], left, pending


def main():
    os.makedirs(DATA, exist_ok=True)
    state = load(f"{DATA}/state.json", {})
    def retard(c):          # >= 1 : la console est à renouveler (jamais traitée = en tête)
        d = state.get(c["key"])
        return 1e9 if not d else (datetime.date.today() - datetime.date.fromisoformat(d)).days / c["every"]
    def essais(c):          # des jeux physiques n'ont encore aucune annonce : la console repasse tous les 3 jours, rien que pour eux
        r = (state.get("_run") or {}).get(c["key"])
        return (state.get("_open") or {}).get(c["key"], 0) > 0 and (not r or (datetime.date.today() - datetime.date.fromisoformat(r)).days >= TRY_EVERY)
    order = sorted([c for c in CONSOLES if retard(c) >= 1 or essais(c)],
                   key=lambda c: (c["key"] not in PRIORITY, (state.get("_run") or {}).get(c["key"]) or "0000-00-00",   # prioritaires d'abord ; ensuite celles passées le moins récemment (rotation)
                                  PRIORITY.index(c["key"]) if c["key"] in PRIORITY else 99))
    have_ebay = bool(os.environ.get("EBAY_APP_ID") and os.environ.get("EBAY_CERT_ID"))
    tok, used, ran, used_prio = (ebay_token() if have_ebay else None), 0, 0, 0
    for cfg in order:
        prio = cfg["key"] in PRIORITY
        room = min(MAX_CALLS - used, PER_CONSOLE_MAX)
        if prio:
            room = min(room, int(MAX_CALLS * PRIORITY_SHARE) - used_prio)
        if MAX_CALLS - used < 100:
            print("Budget d'appels du jour épuisé : les autres consoles attendront.")
            break
        if room < 100:
            print(f"{cfg['name']} : part du budget des consoles prioritaires épuisée, on passe aux autres consoles.")
            continue
        D = f"{DATA}/{cfg['key']}"
        os.makedirs(D, exist_ok=True)
        cat = load(f"{D}/catalog.json") or (load(f"{DATA}/catalog.json") if cfg["key"] == "ps2" else None)
        if not cat or not cat.get("games") or "x" not in cat["games"][0] or "r" not in cat["games"][0] or cat.get("v") != CAT_V or (datetime.date.today() - datetime.date.fromisoformat(cat["date"])).days >= 7:
            try:
                cat = build_catalog(cfg)
            except RuntimeError as e:
                print("Catalogue impossible :", e)
                continue
            save(f"{D}/catalog.json", cat)
        if not have_ebay:
            print("Clés eBay absentes : seul le catalogue a été mis à jour.")
            break
        renew = retard(cfg) >= 1
        calls, stop, left, pending = run_console(cfg, merge_fullset([dict(g) for g in cat["games"]], get_fullset(cfg["key"])), tok, room, renew)
        state.setdefault("_open", {})[cfg["key"]] = pending
        used += calls
        if prio:
            used_prio += calls
        ran += 1
        state.setdefault("_run", {})[cfg["key"]] = TODAY
        if renew and left <= LEFT_OK and not stop:
            state[cfg["key"]] = TODAY             # console terminée : prochaine fois dans "every" jours
        elif left > LEFT_OK or stop:
            print(f"{cfg['name']} : {left} jeux restent à chercher, la suite à la prochaine collecte (cette console reste prioritaire).")
        save(f"{DATA}/state.json", state)
        if stop:
            break
    index = []
    for cfg in CONSOLES:
        lt = load(f"{DATA}/{cfg['key']}/latest.json") or (load(f"{DATA}/latest.json") if cfg["key"] == "ps2" else None)
        if lt:
            index.append({"key": cfg["key"], "name": cfg["name"], "updated": lt["updated"], "games": len(lt["games"])})
    save(f"{DATA}/consoles.json", index)
    try:
        export_game()
    except Exception as e:
        print("Export pour le jeu impossible :", e)
    try:
        report()
    except Exception as e:            # le rapport ne doit jamais faire échouer la collecte
        print("Rapport de contrôle impossible :", e)
    print(f"Total : {used} appels eBay, {ran} console(s) traitée(s)")


GAME_CK = ["ps1", "ps2", "ps3", "ps4", "x360", "xbox", "xone", "wii", "wiiu", "gc", "switch", "ds", "3ds", "psp", "gba", "gbc", "gb", "n64",
           "snes", "nes", "md", "sms", "gg", "dc", "saturn"]

def export_game():
    """data/games.json pour le jeu « Lequel cote ? » : [titre, console, cote FR en €, notoriété 0-9, jaquette],
    jeux physiques PAL seulement (cartouche seule pour les consoles à cartouche, complet pour les CD/DVD)."""
    out = []
    for cfg in CONSOLES:
        if cfg["key"] not in GAME_CK:
            continue
        lt = load(f"{DATA}/{cfg['key']}/latest.json")
        if not lt:
            continue
        rows = []
        for g in lt["games"]:
            if g.get("fs") == 0 or not g.get("cover"):
                continue
            best = {}
            for k, e in (g.get("k") or {}).items():
                p = k.split("|")
                if len(p) != 2 or p[0] != "FR" or not e.get("last"):
                    continue
                st = "loose" if p[1] in ("loose", "incertain") and cfg.get("cart") else p[1]
                if st in ("loose", "complet") and (st not in best or e["last"] < best[st]):
                    best[st] = e["last"]
            v = (best.get("loose") or best.get("complet")) if cfg.get("cart") else best.get("complet")
            if v:
                rows.append([g["t"], GAME_CK.index(cfg["key"]), round(v), g.get("r", 0) + g.get("f", 0), g["cover"]])
        rows.sort(key=lambda r: r[3])
        for i, r in enumerate(rows):
            r[3] = min(9, i * 10 // max(1, len(rows)))   # notoriété : rang dans la console, de 0 (inconnu) à 9 (très connu)
        out += rows
    if len(out) > 500:
        save(f"{DATA}/games.json", out)
        print(f"Jeu : {len(out)} jeux exportés")

def report():
    """data/report.json : couverture par console, cotes fragiles, jeux connus jamais trouvés (aucun appel eBay)."""
    cov, fragile, missing, aside = [], [], [], []
    GEN = {"nes": 3, "sms": 3, "gb": 4, "gg": 4, "md": 4, "snes": 4, "gbc": 5, "ps1": 5, "n64": 5, "saturn": 5, "dc": 6, "ps2": 6, "gc": 6,
           "xbox": 6, "gba": 6, "ds": 7, "psp": 7, "wii": 7, "ps3": 7, "x360": 7, "3ds": 8, "wiiu": 8, "ps4": 8, "xone": 8, "switch": 9}
    older = {}                            # titre -> plus ancienne génération où il existe (pour repérer les rééditions numériques)
    for cfg in CONSOLES:
        for g in (load(f"{DATA}/{cfg['key']}/catalog.json") or {}).get("games") or []:
            n = norm(g["t"])
            older[n] = min(older.get(n, 99), GEN.get(cfg["key"], 99))
    for cfg in CONSOLES:
        D = f"{DATA}/{cfg['key']}"
        cat = (load(f"{D}/catalog.json") or {}).get("games") or []
        if not cat:
            continue
        cat = merge_fullset([dict(g) for g in cat], load(f"{D}/fullset.json") if cfg["key"] in DATS else None)
        sc, hist = load(f"{D}/scan.json", {}), load(f"{D}/history.json", {})
        mc = ("loose", "incertain") if cfg.get("cart") else ("complet",)
        priced = 0
        for g in cat:
            ks = hist.get(str(g["id"])) or {}
            fr = [(h, k) for k, h in ks.items() if k.startswith("FR|") and k.count("|") == 1 and k.split("|")[1] in mc and h.get("last")]
            if fr:
                priced += 1
                h, k = min(fr, key=lambda x: x[0]["last"])
                now = h.get("now") or {}
                if h["last"] >= FRAGILE_MIN and now.get("n", 0) <= 1:
                    fragile.append({"c": cfg["key"], "t": g["t"], "p": h["last"], "n": now.get("n", 0), "d": h.get("date"), "u": now.get("url")})
            info = sc.get(str(g["id"]))
            if g.get("fs", 1) == 2 and info and not info[2] and str(g["id"]) not in hist and misses(info) >= MAX_TRIES:
                aside.append({"c": cfg["key"], "t": g["t"], "pal": g.get("pal") or g.get("fr"), "fame": g.get("r", 0) + g.get("f", 0), "d": info[0], "ref": g.get("ref", 0)})
            if info and not info[2] and (g.get("r", 0) + g.get("f", 0)) >= FAMOUS_MIN:
                missing.append({"c": cfg["key"], "t": g["t"], "fr": g.get("fr"), "fame": g.get("r", 0) + g.get("f", 0), "d": info[0],
                                "num": 1 if older.get(norm(g["t"]), 99) < GEN.get(cfg["key"], 99) else 0, "k": info[3] if len(info) > 3 else 1})
        fsg = [g for g in cat if g.get("fs", 1)]
        qs = {gid: quality(ks, cfg) for gid, ks in hist.items() if any(h.get("last") for h in ks.values())}
        cov.append({"c": cfg["key"], "n": cfg["name"], "ref": 1 if cfg["key"] in DATS and load(f"{D}/fullset.json") else 0, "fs": len(fsg),
                    "fs_seen": sum(1 for g in fsg if (sc.get(str(g["id"])) or [0, 0, 0])[2] or str(g["id"]) in hist),
                    "fs_hunt": sum(1 for g in fsg if str(g["id"]) in sc and not sc[str(g["id"])][2] and str(g["id"]) not in hist
                                   and (g.get("fs") == 2 or misses(sc[str(g["id"])]) < MAX_TRIES)),
                    "fs_dig": sum(1 for g in fsg if g.get("fs") == 1 and str(g["id"]) not in hist and misses(sc.get(str(g["id"]))) >= MAX_TRIES),
                    "solid": sum(1 for q in qs.values() if q == 2), "partial": sum(1 for q in qs.values() if q == 1),
                    "noprice": sum(1 for q in qs.values() if q == 0),
                    "fs_new": sum(1 for g in fsg if str(g["id"]) not in sc),
                    "cat": len(cat), "scan": sum(1 for g in cat if str(g["id"]) in sc),
                    "seen": sum(1 for g in cat if (sc.get(str(g["id"])) or [0, 0, 0])[2]), "priced": priced,
                    "fr_titles": sum(1 for g in cat if g.get("fr"))})
    fragile.sort(key=lambda x: -x["p"])
    missing.sort(key=lambda x: (x["num"], -x["fame"]))
    aside.sort(key=lambda x: -x["fame"])
    save(f"{DATA}/report.json", {"date": TODAY, "coverage": cov, "fragile": fragile[:400], "fragile_total": len(fragile),
                                 "missing": missing[:400], "missing_total": len(missing), "aside": aside[:600], "aside_total": len(aside)})
    print(f"Rapport : {len(fragile)} cotes fragiles, {len(missing)} jeux connus jamais trouvés")


if __name__ == "__main__":
    main()

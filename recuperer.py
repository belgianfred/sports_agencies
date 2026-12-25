#!/usr/bin/env python3
"""Lit le guide TV Proximus Pickx (toutes les chaînes, environ une semaine) et le
calendrier Pickx Sports (semaines suivantes, sans heures), garde le sport et écrit
programme.js, que index.html affiche.

Aucune dépendance : Python 3.9 ou plus récent suffit.
"""
import html as html_lib
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from collections import Counter
from datetime import date, datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path
from zoneinfo import ZoneInfo

API = "https://api.prod-ntvbe.tvapi-web.pickx.be/AGL/1.5/A/NLD/WEB/PXS/TRAY/"
REGION = 4  # numérotation de la Flandre
OFFRES = "136,145,154,160,193,196,214,217,223,226,232"  # celles que le site public affiche
URL_CALENDRIER = "https://sports.pickx.be/nl/"
JOURS = 8
SORTIE = Path(__file__).resolve().parent / "programme.js"
PREFIXE = "window.PROGRAMME = "
BRUXELLES = ZoneInfo("Europe/Brussels")
PAUSE = 0.15  # secondes entre deux demandes, pour ménager le site

MOIS = {m: i for i, m in enumerate(
    "januari februari maart april mei juni juli augustus september "
    "oktober november december".split(), 1)}
LANGUES = {"nld": "NL", "dut": "NL", "fra": "FR", "fre": "FR", "eng": "EN", "deu": "DE",
           "ger": "DE", "ita": "IT", "spa": "ES", "por": "PT", "ara": "AR", "tur": "TR"}
# Chaînes de rediffusions ou de remplissage : masquées au départ dans la page.
AUTRES_SPORT = re.compile(r"eurosport|sport 10|motorvision|automoto|w-sport|horse|extreme sports|"
                          r"inplus|plattelands|myzen", re.I)
RESUMES = re.compile(r"samenvatting|jaaroverzicht|highlights|hoogtepunten|\bbest of\b|matchdag|weekly|"
                     r"match of the day|final score|\bpodcast\b|\br[ée]sum[ée]", re.I)
FITNESS = re.compile(r"nederland in beweging|yoga|fitness|sport [àa] la maison|aerobic|pilates", re.I)
MAGAZINES = "Samenvattingen en magazines"
RADIO = re.compile(r"\bradio\b|studio brussel|\bklara\b|\bmnm\b|classic 21|musiq|vivacit|la premi[eè]re|"
                   r"\bnostalgie\b|\bjoe\b|\btopradio\b|\bnrj\b|\bfun\b", re.I)

# Le premier motif trouvé gagne : du plus précis au plus général.
SPORTS = [(re.compile(m, re.I), s) for m, s in [
    (r"american ?football|football ?american|\bnfl\b", "American football"),
    (r"veldrij|cyclo-?\s?cross|superprestige|x[²2]o badkamers", "Veldrijden"),
    (r"zaalvoetbal|futsal", "Zaalvoetbal"),
    (r"mountain ?bik|\bvtt\b|\bbmx\b", "Mountainbike"),
    (r"basket|\bnba\b|\bbnxt\b", "Basketbal"),
    (r"beach ?voll|volley", "Volleybal"),
    (r"handbal", "Handbal"),
    (r"ice ?hockey|ijshockey|\bnhl\b", "IJshockey"),
    (r"hockey", "Hockey"),
    (r"padel", "Padel"),
    (r"table ?tennis|tafeltennis", "Tafeltennis"),
    (r"tennis", "Tennis"),
    (r"darts", "Darts"),
    (r"snooker|billiard|biljart|\bpool\b", "Snooker"),
    (r"formul[ea] ?[1e]|\bf1\b|motor|\bmoto|\brally|\bdtm\b|nascar|\bcar racing|autosport|racing cars|karting", "Autosport"),
    (r"biathlon|\bski|skiing|skiën|langlauf|snowboard|schansspring|bobsle|\bluge|skeleton|schaats|skating|curling|winter ?sport|wintersports", "Wintersport"),
    (r"golf", "Golf"),
    (r"rugby", "Rugby"),
    (r"box(ing|en|e)\b|boks|\bmma\b|\bufc\b|kickbox|wrestl|worstel|judo|karate|martial|\bglory\b", "Vechtsport"),
    (r"horse|equestr|paarden|jumping|ruitersport|hippi", "Paardensport"),
    (r"athleti[ck]s|atletiek|marathon|running|trail run|golden trail|walking", "Atletiek"),
    (r"swim|zwem|water ?sport|sailing|zeil|surf|rowing|roeien|diving", "Watersport"),
    (r"baseball|\bmlb\b|honkbal", "Honkbal"),
    (r"cricket", "Cricket"),
    (r"triathlon", "Triatlon"),
    (r"gymnast|turnen", "Turnen"),
    (r"cycling|wielren|cyclisme|\bronde van\b|\btour de\b", "Wielrennen"),
    (r"soccer|football|voetbal", "Voetbal"),
]]


# ----------------------------------------------------------------- Outils
def telecharger(url):
    for essai in range(3):
        try:
            requete = urllib.request.Request(url, headers={
                "User-Agent": "Mozilla/5.0 (programme sport pour agences)",
                "Accept-Language": "nl-BE,nl;q=0.9",
                "Origin": "https://tv.pickx.be", "Referer": "https://tv.pickx.be/"})
            with urllib.request.urlopen(requete, timeout=40) as reponse:
                return reponse.read().decode("utf-8", "replace")
        except OSError:
            if essai == 2:
                raise
            time.sleep(2 + 3 * essai)


def api(chemin, **parametres):
    time.sleep(PAUSE)
    donnees = json.loads(telecharger(API + chemin + "?" + urllib.parse.urlencode(parametres)))
    if donnees.get("resultCode") != "OK":
        raise ValueError(f"{chemin} : {donnees.get('message') or donnees.get('resultCode')}")
    return donnees["resultObj"]


def propre(texte):
    texte = html_lib.unescape(texte or "").replace("\u00a0", " ")
    return re.sub(r"\s+", " ", texte).strip()


def trouver_sport(*textes):
    for texte in textes:
        for motif, sport in SPORTS:
            if texte and motif.search(texte):
                return sport
    return None


# ---------------------------------------------------------------- Chaînes
def groupe(nom):
    if re.match(r"(Pickx|DAZN|Proximus Showcase)", nom, re.I):
        return "pickx"      # le direct y est indiqué
    return "sport" if AUTRES_SPORT.search(nom) else "algemeen"


def lire_chaines():
    chaines, debut, total = {}, 0, 1
    while debut < total:
        lot = api("LIVECHANNELS", filter_regionId=REGION, filter_technicalPackages=OFFRES,
                  filter_isAdult="false", **{"from": debut, "to": debut + 49, "sortOrder": "asc"})
        total = lot.get("total", 0)
        if not lot.get("containers"):
            break
        debut += len(lot["containers"])
        for c in lot["containers"]:
            m = c["metadata"]
            nom = propre(m["channelName"])
            numeros = [r["regionalChannelNumber"] for r in c.get("regions", [])
                       if r.get("regionId") == REGION and r.get("regionalChannelNumber")]
            if m.get("isAdult") or RADIO.search(nom) or not numeros or min(numeros) >= 800:  # 800+ = radios
                continue
            fiche = chaines.setdefault(m["channelId"], {
                "n": re.sub(r"\s+[NF]$", "", nom),
                "l": LANGUES.get((m.get("channelLanguage") or "").lower(), "--"),
                "g": groupe(nom), "numeros": set()})
            fiche["numeros"].update(numeros)
    if len(chaines) < 20:
        raise ValueError(f"seulement {len(chaines)} chaînes trouvées")
    for f in chaines.values():
        # Certaines chaînes sport ont deux numéros (14 et 101) : on garde celui du bloc sport.
        numeros = f.pop("numeros")
        hauts = [n for n in numeros if n >= 100]
        f["nr"] = min(hauts) if f["g"] != "algemeen" and hauts else min(numeros)
    # La même chaîne existe parfois en plusieurs exemplaires : on n'en montre qu'un.
    uniques = {}
    for canal, f in sorted(chaines.items(), key=lambda c: (c[1]["g"] == "pickx" and c[1]["nr"] < 100, c[1]["nr"])):
        uniques.setdefault((f["n"], f["l"]), canal)
    return {canal: chaines[canal] for canal in uniques.values()}


# ------------------------------------------------------------------ Guide
def lire_lot(ids, debut, fin):
    """Programmes de plusieurs chaînes ; coupe la demande si la réponse est incomplète."""
    r = api("EPG", filter_startTime=debut, filter_endTime=fin,
            filter_channelIds=",".join(map(str, ids)), metasubset="epg_small")
    programmes = [(p.get("channel", {}).get("channelId") or c["metadata"]["channelId"], p["metadata"])
                  for c in r.get("containers", []) for p in c.get("containers", [])]
    if r.get("total", 0) > len(programmes):
        if len(ids) > 1:
            m = len(ids) // 2
            return lire_lot(ids[:m], debut, fin) + lire_lot(ids[m:], debut, fin)
        if fin - debut > 2 * 3600 * 1000:
            m = (debut + fin) // 2
            return lire_lot(ids, debut, m) + lire_lot(ids, m, fin)
    return programmes


def garder(m, chaine):
    """Transforme un programme du guide en ligne de la page, ou None."""
    brut = propre(m.get("title"))
    genres = " ".join(m.get("genres") or [])
    direct = bool(re.match(r"(LIVE|EN DIRECT|DIRECT)\s*:", brut, re.I))
    if "Filler" in genres or not (direct or m.get("subcategory") == "Sports"):
        return None
    if chaine["g"] == "pickx" and not direct:
        return None         # rediffusion ou magazine
    titre = re.sub(r"^(LIVE|EN DIRECT|DIRECT)\s*:\s*", "", brut, flags=re.I)
    mots = (m.get("extendedMetadata") or {}).get("keywords", "")
    detail = propre(m.get("episodeTitle")) or propre(m.get("longDescription"))
    detail = re.sub(r"^(LIVE|EN DIRECT|DIRECT)\s*:\s*", "", detail, flags=re.I)
    if FITNESS.search(titre):
        return None
    if not direct and (re.search(r"magazine|documentary|\btalk|news", genres, re.I) or RESUMES.search(titre + " " + detail)):
        sport = MAGAZINES
    elif trouver_sport(titre) == "Veldrijden":
        sport = "Veldrijden"    # Proximus le range parfois dans « Cycling »
    else:
        sport = trouver_sport(genres, titre, mots, detail) or "Andere sport"
    if len(detail) > 110:
        detail = detail[:107].rsplit(" ", 1)[0] + "…"
    if detail.strip(".").lower() in ("", titre.lower(), "sports"):
        detail = ""
    d = datetime.fromtimestamp(m["airingStartTime"] / 1000, BRUXELLES)
    f = datetime.fromtimestamp(m["airingEndTime"] / 1000, BRUXELLES)
    return {"d": d.date().isoformat(), "h": d.strftime("%H:%M"), "f": f.strftime("%H:%M"),
            "s": m["airingStartTime"], "e": m["airingEndTime"], "sport": sport,
            "t": titre, "st": detail, "live": direct, "z": [chaine]}


def regrouper(lignes):
    """Même émission au même moment sur plusieurs chaînes = une seule ligne."""
    lignes.sort(key=lambda x: (x["s"], x["z"][0]["nr"]))
    resultat = []
    for x in lignes:
        for y in reversed(resultat):
            if x["s"] - y["s"] > 30 * 60 * 1000:
                continue
            if (y["t"].lower() == x["t"].lower() and y["live"] == x["live"] and y["sport"] == x["sport"]
                    and x["z"][0]["nr"] not in [z["nr"] for z in y["z"]]):
                y["z"] += x["z"]
                y["e"], y["f"] = max((y["e"], y["f"]), (x["e"], x["f"]))
                break
        else:
            resultat.append(x)
    # Émission découpée en morceaux qui se suivent sur la même chaîne = une seule ligne.
    suite = []
    for y in resultat:
        y["z"].sort(key=lambda z: z["nr"])
        x = next((x for x in suite[-60:] if x["e"] == y["s"] and x["t"] == y["t"] and x["z"] == y["z"]
                  and x["sport"] == y["sport"] and not y["live"]), None)
        if x:
            x["e"], x["f"] = y["e"], y["f"]
        else:
            suite.append(y)
    return suite


def lire_guide(aujourdhui):
    chaines = lire_chaines()
    ids, lignes, vus, rates, demandes = list(chaines), [], set(), 0, 0
    for j in range(JOURS):
        jour = aujourdhui + timedelta(days=j)
        debut, fin = (int(datetime(x.year, x.month, x.day, tzinfo=BRUXELLES).timestamp() * 1000)
                      for x in (jour, jour + timedelta(days=1)))
        for i in range(0, len(ids), 10):
            demandes += 1
            try:
                lot = lire_lot(ids[i:i + 10], debut, fin - 1)
            except (OSError, ValueError, KeyError) as e:
                rates += 1
                print(f"Note : {jour} lot {i // 10 + 1} non lu ({e})")
                continue
            for canal, m in lot:
                cle = (canal, m.get("airingStartTime"))
                if canal not in chaines or not cle[1] or cle in vus:
                    continue
                vus.add(cle)
                ligne = garder(m, chaines[canal])
                if ligne:
                    lignes.append(ligne)
    if rates * 5 > demandes:
        raise ValueError(f"{rates} demandes sur {demandes} ont échoué")
    if not lignes:
        raise ValueError("aucun sport trouvé : le guide a peut-être changé")
    print(f"Guide : {len(chaines)} chaînes, {len(vus)} programmes, {len(lignes)} de sport")
    dernier = max(datetime.fromtimestamp(s / 1000, BRUXELLES).date() for _, s in vus)
    return {"items": regrouper(lignes), "jusqu_au": dernier.isoformat(),
            "chaines": sorted(chaines.values(), key=lambda c: c["nr"])}


# ------------------------------------------------------------- Calendrier
class LecteurCalendrier(HTMLParser):
    """<h2>Zaterdag 26 december</h2> puis des <li> : sport, match, chaîne."""

    def __init__(self):
        super().__init__()
        self.titre = self.ligne = None
        self.jour, self.lignes = "", []

    def handle_starttag(self, tag, attrs):
        if tag == "h2":
            self.titre = []
        elif tag == "li":
            self.ligne = []

    def handle_endtag(self, tag):
        if tag == "h2" and self.titre is not None:
            self.jour, self.titre = propre("".join(self.titre)), None
        elif tag == "li" and self.ligne is not None:
            if len(self.ligne) >= 3:
                self.lignes.append((self.jour, self.ligne))
            self.ligne = None

    def handle_data(self, data):
        if self.titre is not None:
            self.titre.append(data)
        elif self.ligne is not None and propre(data):
            self.ligne.append(propre(data))


def deviner_annee(jour, mois, aujourdhui):
    options = []
    for annee in (aujourdhui.year - 1, aujourdhui.year, aujourdhui.year + 1):
        try:
            options.append(date(annee, mois, jour))
        except ValueError:
            pass
    return min(options, key=lambda d: abs((d - aujourdhui).days))


def lire_calendrier(page, aujourdhui):
    lecteur = LecteurCalendrier()
    lecteur.feed(page)
    items = []
    for titre, morceaux in lecteur.lignes:
        d = re.search(r"(\d{1,2})\s+([a-z]+)", titre.lower())
        intitule = " ".join(morceaux[1:-1])
        if not d or d.group(2) not in MOIS or "podcast" in intitule.lower():
            continue
        m = re.match(r"(.*?)\s*((?:\d+/)+\d+)$", morceaux[-1])   # « DAZN Pro League 1/2 »
        noms = [f"{m.group(1)} {n}" for n in m.group(2).split("/")] if m else [morceaux[-1]]
        competition, sep, reste = intitule.partition(": ")
        items.append({
            "d": deviner_annee(int(d.group(1)), MOIS[d.group(2)], aujourdhui).isoformat(),
            "sport": trouver_sport(morceaux[0]) or morceaux[0],
            "t": reste if sep else intitule, "st": competition if sep else "", "noms": noms})
    if not items:
        raise ValueError("aucune ligne trouvée : la page a peut-être changé")
    return {"items": items}


def completer(calendrier, guide):
    """Jours après la fin du guide TV : pas d'heure, numéros pris dans la liste des chaînes."""
    resultat = []
    for x in calendrier["items"]:
        if x["d"] <= guide["jusqu_au"]:
            continue
        z = []
        for nom in x["noms"]:
            trouvees = [c for c in guide["chaines"] if c["n"].lower() == nom.lower()]
            z += trouvees or [{"n": nom, "l": langue, "g": groupe(nom), "nr": None} for langue in ("NL", "FR")]
        resultat.append({"d": x["d"], "h": None, "f": None, "s": None, "e": None, "sport": x["sport"],
                         "t": x["t"], "st": x["st"], "live": False, "z": z})
    return sorted(resultat, key=lambda x: x["d"])


# ----------------------------------------------------------------- Écriture
def ancien_programme():
    try:
        texte = SORTIE.read_text(encoding="utf-8").strip()
        return json.loads(texte[len(PREFIXE):].rstrip(";"))
    except (OSError, ValueError):
        return {}


def construire(sources, maintenant, ancien):
    lu, etat, erreurs = {}, {}, []
    for nom, fonction in sources.items():
        try:
            lu[nom] = fonction(maintenant.date())
            etat[nom] = {"ok": True, "lu_le": maintenant.isoformat(timespec="minutes")}
        except Exception as e:  # une source en panne ne doit pas vider la page
            erreurs.append(f"{nom} : {e}")
            etat[nom] = {"ok": False, "lu_le": ancien.get("sources", {}).get(nom, {}).get("lu_le")}
    anciens = ancien.get("items", [])
    guide = lu.get("guide") or {
        "items": [x for x in anciens if x["h"]], "chaines": ancien.get("chaines", []),
        "jusqu_au": ancien.get("jusqu_au") or (maintenant.date() - timedelta(days=1)).isoformat()}
    if "calendrier" in lu:
        plus_tard = completer(lu["calendrier"], guide)
    else:
        plus_tard = [x for x in anciens if not x["h"] and x["d"] > guide["jusqu_au"]]
    aujourdhui, debut = maintenant.date().isoformat(), int(maintenant.timestamp() * 1000)
    items = [x for x in guide["items"] if x["e"] > debut] + [x for x in plus_tard if x["d"] >= aujourdhui]
    return {"sources": etat, "jusqu_au": guide["jusqu_au"], "chaines": guide["chaines"], "items": items}, erreurs


def ecrire(programme):
    SORTIE.write_text(PREFIXE + json.dumps(programme, ensure_ascii=False, separators=(",", ":")) + ";\n",
                      encoding="utf-8")


def main():
    programme, erreurs = construire({
        "guide": lire_guide,
        "calendrier": lambda j: lire_calendrier(telecharger(URL_CALENDRIER), j),
    }, datetime.now(BRUXELLES), ancien_programme())
    ecrire(programme)
    print(f"{len(programme['items'])} lignes écrites dans {SORTIE.name}")
    for sport, n in Counter(x["sport"] for x in programme["items"]).most_common():
        print(f"  {n:4} {sport}")
    for e in erreurs:
        print("ERREUR", e, file=sys.stderr)
    return 1 if erreurs else 0


if __name__ == "__main__":
    sys.exit(main())

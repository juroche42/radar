"""LinkedIn sans compte : pages publiques « jobs-guest » (voir docs/sources-offres.md).

Requêtes espacées (config linkedin.delai_s), 429 = pause puis un seul nouvel essai,
et arrêt de LinkedIn pour la nuit après deux refus de suite.
"""
import html
import random
import re
import time

import requests

from ..journal import log
from ..texte import cle_offre, detecter_contrat, html_vers_texte, lieu_teletravail

RECHERCHE = "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
FICHE = "https://www.linkedin.com/jobs/view/{id}"
# LinkedIn compte la distance en miles
MILES = [(10, 5), (20, 10), (40, 25), (80, 50), (10_000, 100)]


def _txt(fragment: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment or ""))).strip()


def _classe(bloc: str, classe: str) -> str:
    m = re.search(r'<[a-z0-9]+[^>]*class="[^"]*\b' + re.escape(classe) + r'\b[^"]*"[^>]*>(.*?)</[a-z0-9]+>', bloc, re.S)
    return _txt(m.group(1)) if m else ""


def analyser_recherche(page: str) -> list:
    offres = []
    for bloc in re.findall(r"<li[^>]*>(.*?)</li>", page or "", re.S):
        m = re.search(r"jobPosting:(\d+)", bloc) or re.search(r"/jobs/view/[^\"?]*?-?(\d{6,})(?:[?\"])", bloc)
        if not m:
            continue
        jid = m.group(1)
        titre = _classe(bloc, "base-search-card__title")
        if not titre:
            continue
        date = re.search(r'datetime="([^"]+)"', bloc)
        salaire = _classe(bloc, "job-search-card__salary-info")
        offres.append({
            "source": "linkedin",
            "source_id": jid,
            "title": titre,
            "company": _classe(bloc, "base-search-card__subtitle"),
            "location": _classe(bloc, "job-search-card__location"),
            "salary": salaire or None,
            "published": date.group(1) if date else None,
            "url": f"https://www.linkedin.com/jobs/view/{jid}",
            "description": None,
            "contract": None,
        })
    return offres


def analyser_fiche(page: str) -> dict:
    m = re.search(r'class="[^"]*show-more-less-html__markup[^"]*"[^>]*>(.*?)</div>', page or "", re.S)
    description = html_vers_texte(m.group(1)) if m else ""
    criteres = {}
    for h, v in re.findall(r'description__job-criteria-subheader[^>]*>(.*?)</h3>\s*<span[^>]*>(.*?)</span>',
                           page or "", re.S):
        criteres[_txt(h).lower().replace("’", "'")] = _txt(v)
    type_emploi = criteres.get("type d'emploi") or criteres.get("employment type") or ""
    code = detecter_contrat(type_emploi)
    if not code:
        t = type_emploi.lower()
        if "stage" in t or "intern" in t:
            code = "STAGE"
        elif "temps plein" in t or "full-time" in t:
            code = ""  # ne dit pas CDI ou CDD
        elif "contrat" in t or "contract" in t:
            code = "CDD"
        elif "intérim" in t or "temporary" in t or "temporaire" in t:
            code = "INTERIM"
    return {"description": description[:8000], "contract": code or None, "type_emploi": type_emploi}


class LinkedIn:
    def __init__(self, cfg: dict, session=None, dormir=time.sleep):
        self.cfg = cfg
        self.s = session or requests.Session()
        self.s.headers.update({"User-Agent": cfg["user_agent"], "Accept-Language": "fr-FR,fr;q=0.9"})
        self.dormir = dormir
        self._dernier = 0.0
        self.refus = 0
        self.coupe = False
        self.requetes = 0

    def _get(self, url, params=None):
        if self.coupe:
            return None
        for essai in range(2):
            attente = self.cfg["delai_s"] + random.uniform(0, 3) - (time.time() - self._dernier)
            if attente > 0:
                self.dormir(attente)
            self._dernier = time.time()
            self.requetes += 1
            try:
                r = self.s.get(url, params=params, timeout=20)
            except requests.RequestException as e:
                log("LinkedIn :", type(e).__name__)
                return None
            if r.status_code == 200:
                self.refus = 0
                return r.text
            if r.status_code == 429 and essai == 0:
                log(f"LinkedIn : 429, pause {self.cfg['pause_429_s']} s")
                self.dormir(self.cfg["pause_429_s"])
                continue
            log(f"LinkedIn : HTTP {r.status_code}")
            break
        self.refus += 1
        if self.refus >= 2:
            self.coupe = True
            log("LinkedIn : trop de refus, on arrête pour cette nuit")
        return None

    def chercher(self, profil: dict, fenetre_s: int) -> list:
        ville = profil["ville"]["nom"]
        rayon = profil.get("rayon") or 20
        miles = next(m for km, m in MILES if rayon <= km)
        return self._chercher(profil, fenetre_s, {"location": f"{ville}, France", "distance": miles})

    def chercher_teletravail(self, profil: dict, fenetre_s: int) -> list:
        """Offres 100 % télétravail partout en France (filtre LinkedIn « À distance »)."""
        offres = self._chercher(profil, fenetre_s, {"location": "France", "f_WT": "2"})
        for o in offres:
            o["location"] = lieu_teletravail(o["location"])
        return offres

    def _chercher(self, profil: dict, fenetre_s: int, lieu: dict) -> list:
        params = {
            "keywords": profil["metier"],
            **lieu,
            "f_TPR": f"r{int(fenetre_s)}",
            "sortBy": "DD",
        }
        contrats = profil.get("contrats") or []
        if contrats == ["STAGE"]:
            params["f_JT"] = "I"
        offres, vus = [], set()
        for page in range(self.cfg["pages"]):
            params["start"] = page * 10
            html_page = self._get(RECHERCHE, params)
            if not html_page:
                break
            lot = [o for o in analyser_recherche(html_page) if o["source_id"] not in vus]
            for o in lot:
                vus.add(o["source_id"])
                o["key"] = cle_offre(o["company"], o["title"], o["location"])
                o["contract"] = detecter_contrat(o["title"]) or None
            offres.extend(lot)
            if len(lot) < 10:
                break
        return offres

    def fiche(self, jid: str):
        page = self._get(FICHE.format(id=jid))
        return analyser_fiche(page) if page else None

"""Station F (jobs.stationf.co) : offres des start-up du campus, sans compte.

Le site est un « career site » Welcome Kit : même moteur Algolia que Welcome to the Jungle, index
`wk_cms_jobs_production_careers`, avec une clé de recherche publique restreinte au site Station F, lue à
chaque tournée dans la page /search (elle peut changer). Les fiches ont la même forme que celles de WTTJ :
on réutilise wttj.convertir. Environ la moitié des offres sont aussi sur WTTJ : la tournée fusionne les
doublons (même entreprise, même titre, même ville).
L'index ne filtre pas par date : on lit les 100 plus pertinentes autour de la ville et on garde la fenêtre.
"""
import html
import json
import re
import time
from datetime import datetime

import requests

from ..journal import log
from ..texte import html_vers_texte, titre_proche
from .wttj import WTTJ, convertir

SITE = "https://jobs.stationf.co"
APP_ID = "CSEKHVMS53"
INDEX = "wk_cms_jobs_production_careers"


def lire_cle(page: str):
    m = re.search(r'id="algolia_api_key"[^>]*value="([^"]+)"', page or "") or \
        re.search(r'value="([^"]+)"[^>]*id="algolia_api_key"', page or "")
    return m.group(1) if m else None


def horodatage(iso: str):
    try:
        return datetime.fromisoformat((iso or "").replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def convertir_sf(h: dict) -> dict:
    h = dict(h, contract_type=(h.get("contract_type") or "").lower(), objectID=h.get("objectID") or h.get("reference", ""))
    o = convertir(h)
    org, slug = (h.get("organization") or {}).get("slug", ""), h.get("slug", "")
    o.update(source="stationf", source_id=f"{org}/{slug}", url=f"{SITE}/companies/{org}/jobs/{slug}")
    return o


def analyser_fiche(page: str):
    for bloc in re.findall(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', page or "", re.S):
        if "JobPosting" not in bloc:
            continue
        try:
            d = json.loads(bloc, strict=False)  # retours à la ligne bruts dans la description
        except ValueError:
            continue
        desc = html_vers_texte(html.unescape(d.get("description") or "")).strip()
        return {"description": desc[:8000], "contract": None, "salary": None} if desc else None
    return None


class StationF(WTTJ):
    nom = "Station F"
    chercher_teletravail = None  # recherche propre au campus, pas de filtre télétravail
    code = "stationf"

    def __init__(self, cfg: dict, session=None):
        super().__init__(cfg, session)
        self.s.headers.update({"User-Agent": cfg["user_agent"]})
        self._cle = None

    def cle(self):
        if self._cle is None:
            try:
                self._cle = lire_cle(self.s.get(SITE + "/search", timeout=20).text) or ""
            except requests.RequestException as e:
                log("Station F : page de recherche illisible :", type(e).__name__)
                self._cle = ""
            if not self._cle:
                log("Station F : clé de recherche introuvable dans la page")
                self.coupe = True
        return self._cle

    def chercher(self, profil: dict, fenetre_s: int) -> list:
        if self.coupe or not self.cle():
            return []
        corps = {"query": profil["metier"][:80], "hitsPerPage": int(self.cfg.get("max_resultats", 100))}
        c = self.centre(profil["ville"])
        if not c:  # sans centre, pas de recherche fiable par lieu : Station F est surtout à Paris
            return []
        corps["aroundLatLng"] = f"{c[0]},{c[1]}"
        corps["aroundRadius"] = int(profil.get("rayon") or 20) * 1000
        corps["aroundPrecision"] = corps["aroundRadius"]  # toute la zone à égalité : le tri reste celui du texte
        try:
            r = self.s.post(f"https://{APP_ID}-dsn.algolia.net/1/indexes/{INDEX}/query", json=corps, timeout=20,
                            headers={"x-algolia-application-id": APP_ID, "x-algolia-api-key": self.cle(),
                                     "Referer": SITE + "/", "Origin": SITE})
        except requests.RequestException as e:
            log("Station F :", type(e).__name__)
            return []
        if r.status_code != 200:
            log(f"Station F : HTTP {r.status_code} {r.text[:150]}")
            if r.status_code in (401, 403):
                self.coupe = True
            return []
        debut = time.time() - fenetre_s
        return [convertir_sf(h) for h in r.json().get("hits", [])
                if h.get("slug") and (horodatage(h.get("published_at")) or 0) >= debut
                and titre_proche(h.get("name") or "", profil["metier"])]

    def fiche(self, source_id: str):
        try:
            org, _, slug = source_id.partition("/")
            r = self.s.get(f"{SITE}/companies/{org}/jobs/{slug}", timeout=20)
        except requests.RequestException as e:
            log("Station F, fiche :", type(e).__name__)
            return None
        return analyser_fiche(r.text) if r.status_code == 200 else None

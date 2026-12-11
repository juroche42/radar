"""Welcome to the Jungle : index de recherche public (Algolia) utilisé par le site lui-même.

Non officiel : identifiants publics du site (config wttj.app_id / wttj.cle), qui peuvent changer.
Recherche autour du centre de la commune (geo.api.gouv.fr), offres publiées dans la fenêtre.
"""
import time

import requests

from ..journal import log
from ..texte import cle_offre, detecter_contrat, html_vers_texte, lieu_teletravail

GEO = "https://geo.api.gouv.fr/communes/{insee}"
CONTRATS = {"full_time": "CDI", "temporary": "CDD", "internship": "STAGE", "apprenticeship": "ALT",
            "freelance": "FREELANCE", "vie": "CDD"}
PERIODES = {"yearly": "par an", "monthly": "par mois", "daily": "par jour", "hourly": "de l'heure"}


def _salaire(h):
    mini, maxi = h.get("salary_minimum"), h.get("salary_maximum")
    if not (mini or maxi):
        return None
    p = PERIODES.get(h.get("salary_period") or "", "")
    if mini and maxi and mini != maxi:
        return f"{int(mini)} - {int(maxi)} € {p}".strip()
    return f"{int(maxi or mini)} € {p}".strip()


def convertir(h: dict) -> dict:
    org = h.get("organization") or {}
    titre = h.get("name") or ""
    bureau = (h.get("offices") or [{}])[0]
    lieu = bureau.get("city") or bureau.get("local_city") or ""
    morceaux = [h.get("summary") or ""]
    if h.get("key_missions"):
        morceaux.append("Missions : " + " ; ".join(h["key_missions"]))
    if h.get("profile"):
        morceaux.append("Profil : " + html_vers_texte(h["profile"]))
    if h.get("remote") in ("partial", "punctual"):
        morceaux.append("Télétravail partiel possible.")
    elif h.get("remote") == "fulltime":
        morceaux.append("Télétravail complet possible.")
    return {
        "source": "wttj",
        "source_id": h["objectID"],
        "key": cle_offre(org.get("name") or "", titre, lieu),
        "title": titre,
        "company": org.get("name") or "Entreprise non précisée",
        "location": lieu,
        "contract": detecter_contrat(titre) or CONTRATS.get(h.get("contract_type") or ""),
        "salary": _salaire(h),
        "url": f"https://www.welcometothejungle.com/fr/companies/{org.get('slug', '')}/jobs/{h.get('slug', '')}",
        "description": "\n".join(m for m in morceaux if m)[:8000],
        "published": h.get("published_at"),
    }


class WTTJ:
    nom = "Welcome to the Jungle"

    def __init__(self, cfg: dict, session=None):
        self.cfg = cfg
        self.s = session or requests.Session()
        self._centres = {}
        self.coupe = False

    def centre(self, ville: dict):
        """(lat, lng) de la commune, gardé en mémoire pour la nuit."""
        insee = ville.get("insee")
        if not insee:
            return None
        if insee not in self._centres:
            try:
                r = self.s.get(GEO.format(insee=insee), params={"fields": "centre"}, timeout=10)
                lng, lat = r.json()["centre"]["coordinates"]
                self._centres[insee] = (lat, lng)
            except Exception as e:  # réseau ou réponse inattendue
                log("WTTJ : centre de la commune introuvable :", type(e).__name__)
                self._centres[insee] = None
        return self._centres[insee]

    def chercher(self, profil: dict, fenetre_s: int) -> list:
        corps = self._corps(profil, fenetre_s)
        c = self.centre(profil["ville"])
        if c:
            corps["aroundLatLng"] = f"{c[0]},{c[1]}"
            corps["aroundRadius"] = int(profil.get("rayon") or 20) * 1000
        else:
            corps["query"] += " " + profil["ville"]["nom"]
        return self._requete(corps)

    def chercher_teletravail(self, profil: dict, fenetre_s: int) -> list:
        """Offres en télétravail complet partout en France."""
        corps = self._corps(profil, fenetre_s)
        corps["filters"] += " AND remote:fulltime"
        offres = self._requete(corps)
        for o in offres:
            o["location"] = lieu_teletravail(o["location"])
        return offres

    def _corps(self, profil: dict, fenetre_s: int) -> dict:
        return {"query": profil["metier"][:80], "hitsPerPage": self.cfg.get("max_resultats", 50),
                "numericFilters": [f"published_at_timestamp>{int(time.time() - fenetre_s)}"],
                "filters": "offices.country_code:FR"}

    def _requete(self, corps: dict) -> list:
        if self.coupe:
            return []
        url = f"https://{self.cfg['app_id']}-dsn.algolia.net/1/indexes/{self.cfg['index']}/query"
        try:
            r = self.s.post(url, json=corps, timeout=20, headers={
                "x-algolia-application-id": self.cfg["app_id"], "x-algolia-api-key": self.cfg["cle"],
                "Referer": "https://www.welcometothejungle.com/", "Origin": "https://www.welcometothejungle.com"})
        except requests.RequestException as e:
            log("WTTJ :", type(e).__name__)
            return []
        if r.status_code != 200:
            log(f"WTTJ : HTTP {r.status_code} {r.text[:150]}")
            if r.status_code in (401, 403):
                self.coupe = True
            return []
        return [convertir(h) for h in r.json().get("hits", []) if h.get("objectID")]

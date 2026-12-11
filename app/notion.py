"""Envoi des offres retenues dans une base Notion (API officielle, jeton d'intégration interne).

La base doit avoir les propriétés « Poste » (titre), « Entreprise » (texte), « Lien de l'offre » (URL) et
« Statut » (statut, avec l'option donnée par config notion.statut, « À postuler » par défaut), et être
partagée avec l'intégration (menu ••• de la base → Connexions).
Une offre dont le lien est déjà dans la base n'est jamais recréée.
"""
import requests

from .texte import CONTRATS, salaire_max_k

API = "https://api.notion.com/v1"
VERSION = "2022-06-28"
POSTE, ENTREPRISE, LIEN, STATUT = "Poste", "Entreprise", "Lien de l'offre", "Statut"
MAX_TEXTE = 1900  # Notion refuse plus de 2000 caractères par morceau de texte
MAX_DESCRIPTION = 6000


class NotionErreur(Exception):
    def __init__(self, code, texte):
        super().__init__(f"Notion HTTP {code} : {texte[:200]}")
        self.code = code


def _texte(s: str) -> list:
    s = s or ""
    return [{"type": "text", "text": {"content": s[i:i + MAX_TEXTE]}} for i in range(0, len(s), MAX_TEXTE)] or []


def _gras(etiquette: str, valeur: str) -> list:
    return [{"type": "text", "text": {"content": etiquette}, "annotations": {"bold": True}},
            {"type": "text", "text": {"content": f" : {valeur}"[:MAX_TEXTE]}}]


def _puce(etiquette, valeur):
    return {"object": "block", "type": "bulleted_list_item", "bulleted_list_item": {"rich_text": _gras(etiquette, valeur)}}


def _titre(texte):
    return {"object": "block", "type": "heading_2", "heading_2": {"rich_text": _texte(texte)}}


def _paragraphe(texte):
    return {"object": "block", "type": "paragraph", "paragraph": {"rich_text": _texte(texte)}}


def page_offre(o: dict, base_id: str, statut: str, nom_source: str = "") -> dict:
    """Corps de la requête de création de page : propriétés + récap dans le même format que les fiches
    remplies à la main (Récap de l'offre, Question à poser, Question que je peux recevoir)."""
    recap = [_puce("Entreprise", o.get("company") or "non précisée")]
    if o.get("location"):
        recap.append(_puce("Lieu", o["location"] + (f" (à {o['km']} km)" if o.get("km") is not None else "")))
    if o.get("contract"):
        recap.append(_puce("Contrat", CONTRATS.get(o["contract"], o["contract"])))
    if o.get("salary") and salaire_max_k(o["salary"]):
        recap.append(_puce("Salaire", o["salary"]))
    if o.get("why"):
        recap.append(_puce("Pourquoi ça colle", o["why"]))
    if o.get("score") is not None:
        recap.append(_puce("Note du radar", f"{o['score']}/100"))
    if o.get("published"):
        recap.append(_puce("Publiée", str(o["published"])[:10]))
    if nom_source:
        recap.append(_puce("Source", nom_source))

    enfants = [_titre("Récap de l'offre"), *recap]
    desc = (o.get("description") or "").strip()
    if desc:
        enfants.append(_titre("Description"))
        desc = desc[:MAX_DESCRIPTION] + ("…" if len(desc) > MAX_DESCRIPTION else "")
        for bloc in [b for b in desc.split("\n\n") if b.strip()][:60]:
            enfants.append(_paragraphe(bloc.strip()))
    enfants += [_titre("Question à poser"), _titre("Question que je peux recevoir")]

    return {
        "parent": {"database_id": base_id},
        "properties": {
            POSTE: {"title": _texte((o.get("title") or "Offre")[:200])},
            ENTREPRISE: {"rich_text": _texte((o.get("company") or "")[:200])},
            LIEN: {"url": o.get("url") or None},
            STATUT: {"status": {"name": statut}},
        },
        "children": enfants[:100],  # limite de l'API par requête
    }


class Notion:
    def __init__(self, jeton: str, cfg: dict, session=None):
        self.jeton = jeton
        self.base = cfg["base"].replace("-", "")
        self.statut = cfg.get("statut") or "À postuler"
        self.s = session or requests.Session()

    def _appel(self, methode, chemin, corps=None):
        r = self.s.request(methode, API + chemin, json=corps, timeout=30, headers={
            "Authorization": f"Bearer {self.jeton}", "Notion-Version": VERSION, "Content-Type": "application/json"})
        if r.status_code != 200:
            raise NotionErreur(r.status_code, r.text)
        return r.json()

    def verifier(self) -> list:
        """Problèmes de configuration de la base (liste vide = tout va bien) ; lève NotionErreur si
        le jeton est refusé ou si la base n'est pas partagée avec l'intégration."""
        props = self._appel("GET", f"/databases/{self.base}").get("properties", {})
        attendus = {POSTE: "title", ENTREPRISE: "rich_text", LIEN: "url", STATUT: "status"}
        problemes = [f"propriété « {n} » ({t}) absente" for n, t in attendus.items()
                     if (props.get(n) or {}).get("type") != t]
        options = [x.get("name") for x in ((props.get(STATUT) or {}).get("status") or {}).get("options", [])]
        if STATUT in props and self.statut not in options:
            problemes.append(f"statut « {self.statut} » absent de « {STATUT} » (options : {', '.join(options)})")
        return problemes

    def existe(self, url: str) -> bool:
        if not url:
            return False
        r = self._appel("POST", f"/databases/{self.base}/query",
                        {"filter": {"property": LIEN, "url": {"equals": url}}, "page_size": 1})
        return bool(r.get("results"))

    def creer(self, o: dict, nom_source: str = "") -> str:
        return self._appel("POST", "/pages", page_offre(o, self.base, self.statut, nom_source)).get("url", "")

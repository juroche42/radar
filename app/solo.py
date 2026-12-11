"""Mode « pour moi seul » : un profil écrit dans config/profil.json, collecte du lundi au vendredi,
et les offres retenues arrivent dans une base Notion (statut « À postuler ») au lieu de Telegram.

  python -m app.solo              # tourne en continu (collecte 7 h 15, envoi 8 h, voir config.json)
  python -m app.solo --maintenant # une tournée tout de suite, puis s'arrête
"""
import json
import os
import sys
import threading
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from .config import RACINE, Secrets, charger_config
from .db import ouvrir
from .geo import Lieux, chercher_communes
from .journal import log
from .main import autres_sources, planificateur
from .notion import Notion, NotionErreur
from .sources.linkedin import LinkedIn
from .tournee import Tournee

CHEMIN_PROFIL = Path(os.environ.get("PROFIL_FILE", RACINE / "config" / "profil.json"))
MOI = 1  # identifiant fixe de l'unique « ami » dans la base


def charger_profil(chemin: Path = CHEMIN_PROFIL, geo=chercher_communes) -> dict:
    """Lit le profil ; « ville » (et les villes de « lieux ») peuvent être un simple nom, géocodé ici."""
    if not chemin.exists():
        log(f"Profil introuvable : copie config/profil.exemple.json vers {chemin} et adapte-le.")
        raise SystemExit(2)
    with open(chemin, encoding="utf-8") as f:
        p = json.load(f)
    p.pop("_commentaire", None)

    def commune(v):
        if isinstance(v, dict):
            return v
        trouvees = geo(v)
        if not trouvees:
            raise SystemExit(f"Ville inconnue dans le profil : {v}")
        return trouvees[0]

    if p.get("ville"):
        p["ville"] = commune(p["ville"])
    for lieu in p.get("lieux") or []:
        lieu["ville"] = commune(lieu["ville"])
    if not (p.get("metier") and p.get("ville")):
        raise SystemExit("Le profil doit avoir au moins « metier » et « ville ».")
    return p


def preparer(db, profil: dict):
    db.user_ou_nouveau(MOI, profil.get("prenom") or "Moi")
    db.maj_user(MOI, invited=1, active=1, step=None, profile=profil)


def connecter_notion(secrets, cfg) -> Notion:
    if not secrets.notion:
        log("Secret manquant : NOTION_TOKEN (notion.so/profile/integrations → nouvelle intégration interne).")
        raise SystemExit(2)
    if not cfg["notion"].get("base"):
        log("Base Notion absente : mets son id dans config/config.local.json → notion.base.")
        raise SystemExit(2)
    notion = Notion(secrets.notion, cfg["notion"])
    try:
        problemes = notion.verifier()
    except NotionErreur as e:
        if e.code in (401, 403):
            log("Notion : jeton refusé, vérifie NOTION_TOKEN.")
        elif e.code == 404:
            log("Notion : base introuvable. Partage-la avec l'intégration (••• de la base → Connexions).")
        else:
            log("Notion :", e)
        raise SystemExit(2)
    for x in problemes:
        log("Notion :", x)
    if problemes:
        raise SystemExit(2)
    log("Notion : base prête")
    return notion


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    cfg = charger_config()
    secrets = Secrets()
    notion = connecter_notion(secrets, cfg)
    db = ouvrir()
    profil = charger_profil()
    preparer(db, profil)
    log(f"Profil : {profil['metier']} autour de {profil['ville']['nom']} ({profil.get('rayon') or 20} km)"
        + (" + télétravail complet" if profil.get("teletravail") else ""))
    tournee = Tournee(db, cfg, secrets, lieux=Lieux(db))

    if "--maintenant" in argv:
        jour = datetime.now(ZoneInfo(cfg["fuseau"])).strftime("%Y-%m-%d")
        tournee.li = LinkedIn(cfg["linkedin"]) if cfg["linkedin"]["actif"] else None
        tournee.autres = autres_sources(cfg)
        db.x("DELETE FROM kv WHERE k=?", (f"premier:{MOI}",))  # traité même hors des jours d'envoi
        tournee.collecter(jour)
        tournee.envoyer_notion(notion, jour)
        return

    arret = threading.Event()
    try:
        planificateur(tournee, lambda j: tournee.envoyer_notion(notion, j), cfg, db, arret)
    except KeyboardInterrupt:
        arret.set()


if __name__ == "__main__":
    main()

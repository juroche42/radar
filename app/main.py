"""Point d'entrée : bot Telegram (long polling) + planificateur collecte/envoi."""
import threading
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from . import admin
from .bot import COMMANDES, Bot
from .config import Secrets, charger_config, verifier_ou_quitter
from .db import ouvrir
from .geo import Lieux, chercher_communes
from .journal import log
from .sources.francetravail import FranceTravail
from .sources.francetravail_site import FranceTravailSite
from .sources.emploiculture_ge import EmploiCultureGE
from .sources.hellowork import HelloWork
from .sources.profilculture import Profilculture
from .sources.servicepublic import ServicePublic
from .sources.stationf import StationF
from .sources.indeed import Indeed
from .sources.linkedin import LinkedIn
from .sources.wttj import WTTJ
from .telegram import Telegram, TelegramErreur
from .tournee import Tournee


def autres_sources(cfg) -> list:
    """Sites en plus de France Travail et LinkedIn, recréés chaque nuit (compteurs de refus remis à zéro)."""
    out = []
    for cle, classe in (("indeed", Indeed), ("wttj", WTTJ), ("hellowork", HelloWork),
                        ("francetravail_site", FranceTravailSite), ("profilculture", Profilculture),
                        ("emploiculture_ge", EmploiCultureGE), ("servicepublic", ServicePublic), ("stationf", StationF)):
        if (cfg.get(cle) or {}).get("actif"):
            out.append(classe(cfg[cle]))
    return out


def _heure(texte):
    h, m = texte.split(":")
    return int(h), int(m)


def a_faire(maintenant: datetime, cfg: dict, db) -> list:
    """Tâches dues à cet instant : ['collecte'], ['envoi'], les deux ou aucune."""
    if maintenant.weekday() not in cfg["jours_envoi"] and not db.nouveaux():
        return []  # week-end : on ne tourne que pour un nouvel inscrit (premières offres dès le lendemain)
    jour = maintenant.strftime("%Y-%m-%d")
    hc, mc = _heure(cfg["heure_collecte"])
    he, me = _heure(cfg["heure_envoi"])
    t_collecte = maintenant.replace(hour=hc, minute=mc, second=0, microsecond=0)
    t_envoi = maintenant.replace(hour=he, minute=me, second=0, microsecond=0)
    limite = t_envoi + timedelta(hours=cfg["retard_max_envoi_h"])
    taches = []
    if db.get("envoi:jour") == jour or maintenant >= limite:
        return []
    if maintenant >= t_collecte and db.get("collecte:jour") != jour:
        taches.append("collecte")
    if maintenant >= t_envoi:
        taches.append("envoi")
    return taches


def planificateur(tournee, envoi, cfg, db, arret):
    """envoi(jour) : envoie les offres retenues du jour (Telegram, Notion…)."""
    tz = ZoneInfo(cfg["fuseau"])
    while not arret.is_set():
        try:
            maintenant = datetime.now(tz)
            jour = maintenant.strftime("%Y-%m-%d")
            taches = a_faire(maintenant, cfg, db)
            if "collecte" in taches:
                tournee.li = LinkedIn(cfg["linkedin"]) if cfg["linkedin"]["actif"] else None
                tournee.autres = autres_sources(cfg)
                tournee.collecter(jour, seulement_nouveaux=maintenant.weekday() not in cfg["jours_envoi"])
            if "envoi" in taches and db.get("collecte:jour") == jour:
                envoi(jour)
        except Exception as e:
            log("Planificateur :", type(e).__name__, e)
            time.sleep(300)
        arret.wait(30)


def main():
    cfg = charger_config()
    secrets = Secrets()
    verifier_ou_quitter(secrets, log)
    db = ouvrir()
    tg = Telegram(secrets.telegram)
    try:
        moi = tg.appel("getMe")
    except TelegramErreur as e:
        log("Jeton Telegram refusé :", e.code, "— vérifie TELEGRAM_BOT_TOKEN dans le panneau Secrets.")
        raise SystemExit(2)
    log(f"Bot @{moi.get('username')} démarré")
    try:
        tg.commandes(COMMANDES)
    except TelegramErreur as e:
        log("setMyCommands :", e)

    ft = None
    if secrets.ft_id and secrets.ft_secret and cfg["francetravail"]["actif"]:
        ft = FranceTravail(secrets.ft_id, secrets.ft_secret, cfg["francetravail"])
        try:
            ft.jeton()
            log("France Travail : identifiants acceptés")
        except Exception as e:
            log("France Travail : identifiants refusés —", e)
    tournee = Tournee(db, cfg, secrets, francetravail=ft, lieux=Lieux(db))

    bot = Bot(tg, db, secrets)
    bot.geo = chercher_communes
    arret = threading.Event()
    threading.Thread(target=planificateur, args=(tournee, lambda j: tournee.envoyer(tg, j), cfg, db, arret), daemon=True).start()
    admin.lancer(db, tg)

    offset = int(db.get("telegram:offset", 0) or 0)
    while True:
        try:
            for upd in tg.updates(offset):
                offset = upd["update_id"] + 1
                bot.traiter(upd)
                db.set("telegram:offset", offset)
        except TelegramErreur as e:
            if e.code == 401:
                log("Jeton Telegram révoqué : arrêt.")
                raise SystemExit(2)
            if e.code == 409:
                log("Un autre programme lit déjà ce bot (409) : nouvelle tentative dans 30 s.")
                time.sleep(30)
            else:
                log("getUpdates :", e)
                time.sleep(5)


if __name__ == "__main__":
    main()

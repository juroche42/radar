"""Chargement de la configuration (config/config.json) et des secrets (variables d'environnement)."""
import json
import os
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
CHEMIN_CONFIG = Path(os.environ.get("CONFIG_FILE", RACINE / "config" / "config.json"))


def fusionner(base: dict, ajout: dict) -> dict:
    """Fusion récursive : les valeurs de `ajout` complètent ou remplacent celles de `base`."""
    out = dict(base)
    for k, v in ajout.items():
        out[k] = fusionner(out[k], v) if isinstance(out.get(k), dict) and isinstance(v, dict) else v
    return out


def charger_config(chemin: Path = CHEMIN_CONFIG) -> dict:
    """config.json (dans git) + config.local.json à côté (ignoré par git : identifiants Telegram des amis,
    adresse Tailscale de la tour), fusionné par-dessus s'il existe."""
    with open(chemin, encoding="utf-8") as f:
        cfg = json.load(f)
    local = Path(chemin).with_name(Path(chemin).stem + ".local.json")
    if local.exists():
        with open(local, encoding="utf-8") as f:
            cfg = fusionner(cfg, json.load(f))
    return cfg


class Secrets:
    def __init__(self, env=None):
        env = os.environ if env is None else env
        self.telegram = env.get("TELEGRAM_BOT_TOKEN", "").strip()
        self.code = env.get("CODE_INVITATION", "").strip()
        self.ft_id = env.get("FRANCE_TRAVAIL_CLIENT_ID", "").strip()
        self.ft_secret = env.get("FRANCE_TRAVAIL_CLIENT_SECRET", "").strip()
        self.mistral = env.get("MISTRAL_API_KEY", "").strip()
        self.anthropic = env.get("ANTHROPIC_API_KEY", "").strip()
        self.notion = env.get("NOTION_TOKEN", "").strip()

    def manquants_bloquants(self) -> list:
        manque = []
        if not self.telegram:
            manque.append("TELEGRAM_BOT_TOKEN")
        if not self.code:
            manque.append("CODE_INVITATION")
        return manque


def verifier_ou_quitter(secrets: Secrets, log) -> None:
    manque = secrets.manquants_bloquants()
    if manque:
        log(f"Secret manquant : {', '.join(manque)}. Saisis-le dans le panneau Secrets du projet.")
        sys.exit(2)
    if not (secrets.ft_id and secrets.ft_secret):
        log("France Travail : identifiants absents, cette source sera ignorée.")
    if not (secrets.mistral or secrets.anthropic):
        log("IA : la tour seule (pas de clé Mistral ni Claude) ; si elle ne répond pas, tri par mots-clés.")
    elif not secrets.anthropic:
        log("IA : clé Claude absente, pas de relais après Mistral.")

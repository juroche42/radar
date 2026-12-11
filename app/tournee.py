"""Tournée de nuit (collecte + tri) et envoi du matin."""
import time
from datetime import date, datetime

from .ia import NOMS, joignable, ordre
from .journal import log
from .score import classer, rayon_max
from .texte import CONTRATS, echapper, est_teletravail, intitules, jours_ami, jours_lieux, lieux_ami, \
    meme_annonce, norm, plusieurs_villes, profil_culture, salaire_max_k, texte_lieux

FENETRE_MAX_S = 80 * 3600  # le lundi on rattrape le week-end, jamais plus de ~3 jours
FENETRE_NOUVEAU_S = 7 * 24 * 3600  # première recherche d'un profil : la dernière semaine d'offres


def cle_recherche(p: dict) -> str:
    """Clé d'une recherche sur la ville principale du profil (une seule ville)."""
    v = p.get("ville") or {}
    return "|".join([",".join(sorted(norm(t) for t in intitules(p))), v.get("insee") or norm(v.get("nom")), str(p.get("rayon") or 20),
                     ",".join(sorted(p.get("contrats") or []))])


def recherches_ami(p: dict, jsem: int | None = None) -> list:
    """[(clé, profil réduit à une ville)] : une recherche par ville de l'ami (principale puis autres villes).
    La ville principale garde la même clé qu'avant l'ajout des autres villes.
    jsem (0 = lundi) : avec plusieurs villes, seulement la ou les villes dont c'est le jour."""
    out, vues = [], set()
    multi = plusieurs_villes(p)
    for ville, rayon, j in jours_lieux(p):
        if multi and jsem is not None and j != jsem:
            continue
        q = {**p, "ville": ville, "rayon": rayon, "lieux": []}
        ck = cle_recherche(q)
        if ck not in vues:
            vues.add(ck)
            out.append((ck, q))
    return out


# code de source -> nom affiché sous chaque offre
NOMS_SOURCES = {"linkedin": "LinkedIn", "francetravail": "France Travail", "indeed": "Indeed",
                "wttj": "Welcome to the Jungle", "hellowork": "HelloWork", "profilculture": "Profilculture",
                "emploiculture_ge": "Emploi Culture Grand Est", "servicepublic": "Choisir le service public", "stationf": "Station F"}


def fusionner(offres: list) -> list:
    """Dédoublonne sur la clé (entreprise + titre + ville) ; garde la version la plus riche."""
    par_cle = {}
    for o in offres:
        ex = par_cle.get(o["key"])
        if ex is None:
            par_cle[o["key"]] = dict(o)
        else:
            for champ in ("description", "salary", "contract"):
                if not ex.get(champ) and o.get(champ):
                    ex[champ] = o[champ]
    return list(par_cle.values())


def sans_doublons(cands: list, deja: list) -> list:
    """Retire les candidates déjà envoyées sous un autre titre ou depuis un autre site (historique),
    et ne garde qu'une version d'une annonce présente plusieurs fois (celle qui a une description)."""
    gardees = []
    for o in sorted(cands, key=lambda x: not x.get("description")):
        if any(meme_annonce(o["key"], k) for k in deja):
            continue
        if any(meme_annonce(o["key"], g["key"]) for g in gardees):
            continue
        gardees.append(o)
    return gardees


class Tournee:
    def __init__(self, db, cfg, secrets, linkedin=None, francetravail=None, session=None, autres=None, lieux=None):
        self.db = db
        self.cfg = cfg
        self.secrets = secrets
        self.li = linkedin
        self.ft = francetravail
        self.session = session
        # autres sites (Indeed, Welcome to the Jungle, HelloWork…) : objets avec .nom, .chercher(), et
        # .fiche() s'ils ne donnent pas la description dans la recherche
        self.autres = list(autres or [])
        self.lieux = lieux  # geo.Lieux : distance offre-ami pour écarter ce qui sort du rayon (None = pas de filtre)

    def distances(self, cands: list, p: dict) -> list:
        """Pose o['km'] (distance à la ville de l'ami qui convient le mieux) et o['rayon_ami'] (rayon choisi
        pour cette ville) quand le lieu est connu (lus par score.eliminee et l'IA)."""
        villes = lieux_ami(p)
        # une ville sans code INSEE (géocodage en panne à l'inscription) : pas de filtre de distance
        if not (self.lieux and villes and all(v.get("insee") for v, _ in villes)):
            return cands
        for o in cands:
            o["km"], o["rayon_ami"] = None, None
            if est_teletravail(o):  # télétravail complet : pas de distance à respecter
                continue
            meilleur = None
            for v, rayon in villes:
                try:
                    km = self.lieux.distance(o.get("location") or "", v["insee"])
                except Exception as e:  # le géocodage ne doit jamais bloquer l'envoi
                    log("  Distance inconnue :", type(e).__name__)
                    km = None
                if km is None:
                    continue
                if meilleur is None or km - rayon < meilleur[0] - meilleur[1]:
                    meilleur = (km, rayon)
            if meilleur:
                o["km"], o["rayon_ami"] = meilleur
        return cands

    def lecteurs_fiche(self) -> dict:
        """source -> objet capable de lire la fiche complète d'une offre."""
        out = {"linkedin": self.li} if self.li else {}
        for s in self.autres:
            if hasattr(s, "fiche"):
                out[getattr(s, "code", s.nom.lower())] = s
        return out

    def fenetre_s(self, maintenant, ck, hebdo=False):
        """Depuis la dernière collecte de cette recherche ; 7 jours pour une recherche nouvelle (nouvel ami
        ou profil modifié), pour que le premier message ne soit pas vide. hebdo : ville cherchée une fois par
        semaine (son jour), on remonte jusqu'à 7 jours."""
        dernier = float(self.db.get(f"collecte:fin:{ck}", 0) or 0)
        if not dernier:
            return FENETRE_NOUVEAU_S
        plafond = FENETRE_NOUVEAU_S if hebdo else FENETRE_MAX_S
        return int(min(plafond, max(6 * 3600, maintenant - dernier + 1800)))

    def collecter(self, jour: str, seulement_nouveaux=False):
        debut = time.time()
        source = self.db.nouveaux() if seulement_nouveaux else self.db.amis_actifs()
        amis = [u for u in source if u["profile"].get("metier") and u["profile"].get("ville")]
        if not amis:
            log("Collecte : aucun ami actif")
            self.db.set("collecte:jour", jour)
            self.db.set("collecte:fin", time.time())
            return
        jsem = date.fromisoformat(jour).weekday()
        neufs = {n["chat_id"] for n in self.db.nouveaux()}
        recherches, quotidiennes = {}, set()
        for u in amis:
            # plusieurs villes : chaque ville n'est cherchée que son jour (toutes pour un premier envoi)
            for ck, q in recherches_ami(u["profile"], None if u["chat_id"] in neufs else jsem):
                recherches.setdefault(ck, q)
                if not plusieurs_villes(u["profile"]):
                    quotidiennes.add(ck)
        log(f"Collecte {jour} : {len(amis)} ami(s){' nouveau(x)' if seulement_nouveaux else ''}, "
            f"{len(recherches)} recherche(s)")

        for ck, p in recherches.items():
            fenetre = self.fenetre_s(debut, ck, hebdo=ck not in quotidiennes)
            log(f"  Recherche sur {fenetre // 3600} h autour de {(p.get('ville') or {}).get('nom')}"
                f" ({p.get('rayon') or 20} km)")
            lot = []
            # sites de la culture (Profilculture…) : seulement si le profil relève de la culture
            sites = [s for s in self.autres if not getattr(s, "culture", False) or profil_culture(p)]
            for nom in intitules(p):  # une recherche par intitulé (métier + autres noms)
                q = {**p, "metier": nom}
                if self.ft:
                    try:
                        r = self.ft.chercher(q, fenetre)
                        log(f"  France Travail « {nom} » : {len(r)} offre(s)")
                        lot += r
                    except Exception as e:
                        log("  France Travail en échec :", type(e).__name__, str(e)[:150])
                if self.li:
                    r = self.li.chercher(q, fenetre)
                    log(f"  LinkedIn « {nom} » : {len(r)} offre(s)")
                    lot += r
                for s in sites:
                    try:
                        r = s.chercher(q, fenetre)
                        log(f"  {s.nom} « {nom} » : {len(r)} offre(s)")
                        lot += r
                    except Exception as e:  # un site en panne ne doit pas bloquer les autres
                        log(f"  {s.nom} en échec :", type(e).__name__, str(e)[:150])
                if p.get("teletravail"):  # en plus : télétravail complet partout en France
                    for s in [self.li, *sites]:
                        if not (s and callable(getattr(s, "chercher_teletravail", None))):
                            continue
                        nom_site = getattr(s, "nom", "LinkedIn")
                        try:
                            r = s.chercher_teletravail(q, fenetre)
                            log(f"  {nom_site} « {nom} » en télétravail complet : {len(r)} offre(s)")
                            lot += r
                        except Exception as e:
                            log(f"  {nom_site} (télétravail) en échec :", type(e).__name__, str(e)[:150])
            for o in fusionner(lot):
                self.db.enregistrer_offre(o, ck)
            self.db.set(f"collecte:fin:{ck}", debut)

        # tri par ami ; les fiches (LinkedIn, HelloWork) ne sont lues que pour les meilleures pistes
        lecteurs = self.lecteurs_fiche()
        budget_fiches = self.cfg["linkedin"]["fiches_max"] if lecteurs else 0
        ordre_ia = ordre(self.secrets, self.cfg["ia"])
        if ordre_ia and ordre_ia[0][0] == "local":
            attente = int(self.cfg["ia"]["local"].get("attente_max_min", 20)) * 60
            if not joignable(ordre_ia[0][1], attente):
                log("  La tour ne répond pas : on passe à la suite")
                ordre_ia = ordre_ia[1:]
        log("  Tri par " + (" puis ".join(NOMS[n] for n, _ in ordre_ia) if ordre_ia else "mots-clés (aucune clé IA)"))
        # seuls les amis dont c'est le jour (ou qui n'ont encore rien reçu) sont triés et recevront un message
        amis = [u for u in amis if u["chat_id"] in neufs or jsem in jours_ami(u["profile"])]
        for u in amis:
            # la ou les villes du jour (toutes pour un premier envoi)
            ck = [c for c, _ in recherches_ami(u["profile"], None if u["chat_id"] in neufs else jsem)]
            ck_fiche = ck[0]
            # depuis le dernier tri de cet ami : un envoi espacé regroupe les jours sautés
            depuis = min(debut, float(self.db.get(f"tri:fin:{u['chat_id']}", 0) or 0) or debut - FENETRE_NOUVEAU_S)
            self.db.set(f"tri:fin:{u['chat_id']}", debut)
            cands = self.db.candidats(u["chat_id"], ck, depuis)
            if not cands:
                self.db.poser_picks(u["chat_id"], jour, [])
                log(f"  {u['first_name'] or u['chat_id']} : aucune nouvelle offre")
                continue
            cands = self.distances(cands, u["profile"])
            sans_desc = [o for o in cands if o["source"] in lecteurs and not o["description"]]
            if sans_desc and budget_fiches > 0:
                pre = classer(sans_desc, u["profile"], [], self.cfg)
                for x in pre[: min(budget_fiches, 5)]:
                    o = self.db.offre(x["key"])
                    f = lecteurs[o["source"]].fiche(o["source_id"])
                    budget_fiches -= 1
                    if f and f["description"]:
                        o.update(description=f["description"], contract=f["contract"] or o["contract"],
                                 salary=o.get("salary") or f.get("salary"))
                        self.db.enregistrer_offre(o, ck_fiche)
                cands = self.db.candidats(u["chat_id"], ck, depuis)
            avant = len(cands)
            cands = sans_doublons(cands, self.db.cles_envoyees(u["chat_id"]))
            if len(cands) < avant:
                log(f"  {avant - len(cands)} doublon(s) écarté(s) (déjà envoyées ou même annonce sur 2 sites)")
            cands = self.distances(cands, u["profile"])
            loin = [o for o in cands if o.get("km") is not None and o["km"] > rayon_max(u["profile"], o)]
            if loin:
                log(f"  {len(loin)} offre(s) hors du rayon ({texte_lieux(u['profile'])}) écartée(s)")
            classes = classer(cands, u["profile"], ordre_ia, self.cfg, self.session)
            ia = any(x["ia"] for x in classes)
            seuil = seuil_ami(self.cfg, u["chat_id"], ia)
            retenues = [x for x in classes if x["score"] >= seuil][: self.cfg["offres_par_envoi"]]
            self.db.poser_picks(u["chat_id"], jour, retenues)
            log(f"  {u['first_name'] or u['chat_id']} : {len(cands)} candidate(s), {len(retenues)} retenue(s)"
                f" ({'IA' if ia else 'mots-clés'}, seuil {seuil})")

        self.db.purger(time.time() - self.cfg["garde_offres_jours"] * 86400)
        self.db.set(f"tries:{jour}", ",".join(str(u["chat_id"]) for u in amis))
        self.db.set("collecte:jour", jour)
        self.db.set("collecte:fin", time.time())
        log(f"Collecte terminée en {int(time.time() - debut)} s"
            + (f" ({self.li.requetes} requête(s) LinkedIn)" if self.li else ""))

    def envoyer(self, tg, jour: str):
        from .telegram import TelegramErreur
        total = 0
        tries = set((self.db.get(f"tries:{jour}") or "").split(","))
        for u in self.db.amis_actifs():
            picks = self.db.picks(u["chat_id"], jour)
            if not picks and str(u["chat_id"]) not in tries:
                continue  # inscrit après la collecte : on attend le lendemain
            try:
                tg.envoyer(u["chat_id"], message(u, picks) if picks else message_rien(u))
            except TelegramErreur as e:
                if e.code == 403:
                    self.db.maj_user(u["chat_id"], active=0)
                    log(f"{u['chat_id']} a bloqué le bot : mis en pause")
                else:
                    log("Envoi en échec :", e)
                continue
            for o in picks:
                self.db.marquer_envoyee(u["chat_id"], o["key"])
            self.db.set(f"premier:{u['chat_id']}", jour)
            total += 1
        self.db.set("envoi:jour", jour)
        log(f"Envoi {jour} : {total} message(s)")


    def envoyer_notion(self, notion, jour: str):
        """Crée une page Notion par offre retenue (sauf si son lien est déjà dans la base)."""
        creees = deja = 0
        for u in self.db.amis_actifs():
            for o in self.db.picks(u["chat_id"], jour):
                try:
                    if notion.existe(o["url"]):
                        deja += 1
                    else:
                        notion.creer(o, NOMS_SOURCES.get(o["source"], o["source"]))
                        creees += 1
                except Exception as e:  # on réessaiera cette offre au prochain envoi du jour
                    log("Notion en échec :", type(e).__name__, str(e)[:200])
                    continue
                self.db.marquer_envoyee(u["chat_id"], o["key"])
            self.db.set(f"premier:{u['chat_id']}", jour)
        self.db.set("envoi:jour", jour)
        log(f"Envoi {jour} : {creees} offre(s) ajoutée(s) dans Notion" + (f", {deja} déjà présente(s)" if deja else ""))


def seuil_ami(cfg: dict, chat_id, ia: bool) -> int:
    """Note minimale pour cet ami : « seuils_amis » (par id Telegram, note IA) sinon le seuil commun.
    Le tri par mots-clés garde son propre seuil, décalé d'autant que celui de l'ami."""
    perso = (cfg.get("seuils_amis") or {}).get(str(chat_id))
    if perso is None:
        return cfg["seuil"] if ia else cfg["seuil_mots"]
    return int(perso) if ia else max(0, cfg["seuil_mots"] + int(perso) - cfg["seuil"])


def message_rien(u: dict) -> str:
    prenom = echapper(u.get("first_name") or "")
    return f"☀️ Bonjour {prenom} ! Rien pour toi ce matin." if prenom else "☀️ Rien pour toi ce matin."


def message(u: dict, picks: list) -> str:
    prenom = echapper(u.get("first_name") or "")
    n = len(picks)
    tete = f"☀️ Bonjour {prenom} ! {n} offre{'s' if n > 1 else ''} pour toi ce matin :" if prenom \
        else f"☀️ {n} offre{'s' if n > 1 else ''} pour toi ce matin :"
    blocs = [tete]
    for i, o in enumerate(picks, 1):
        infos = [echapper(o["location"] or "")]
        if o.get("contract") in CONTRATS:
            infos.append(CONTRATS[o["contract"]])
        if o.get("salary") and salaire_max_k(o["salary"]):
            infos.append(echapper(o["salary"])[:40])
        source = NOMS_SOURCES.get(o["source"], o["source"])
        blocs.append(
            f"<b>{i}. {echapper(o['title'])}</b>\n"
            f"🏢 {echapper(o['company'] or '')}\n"
            f"📍 {' · '.join(x for x in infos if x)}\n"
            f"💡 {echapper(o['why'] or '')}\n"
            f"<a href=\"{echapper(o['url'])}\">Voir l'offre</a> ({source})"
        )
    blocs.append("<i>/profil pour ajuster ta recherche, /stop pour arrêter.</i>")
    texte = "\n\n".join(blocs)
    return texte[:4000]


def aujourd_hui(tz) -> datetime:
    return datetime.now(tz)

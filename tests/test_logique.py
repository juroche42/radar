import json
import sys
import time
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))

from app import bot as botmod  # noqa: E402
from app.config import Secrets, charger_config  # noqa: E402
from app.db import DB  # noqa: E402
from app.main import a_faire  # noqa: E402
from app.geo import analyser_lieu  # noqa: E402
from app.score import (classer, ecart_anglais, ecart_langues, ecart_niveau, eliminee, langues_exigees, positif,  # noqa: E402
                       score_mots)
from app.texte import jours_ami, jours_lieux, lire_langues, texte_rythme  # noqa: E402
from app.sources.francetravail import convertir  # noqa: E402
from app.sources.linkedin import analyser_fiche, analyser_recherche  # noqa: E402
from app.sources.hellowork import age_s as hw_age, analyser_fiche as hw_fiche, analyser_recherche as hw_recherche  # noqa: E402
from app.sources.indeed import convertir as indeed_convertir  # noqa: E402
from app.sources.francetravail_site import age_s as ft_age, analyser_detail as ft_detail, analyser_recherche as ft_recherche  # noqa: E402
from app.sources.wttj import convertir as wttj_convertir  # noqa: E402
from app.sources import emploiculture_ge as ecge, profilculture as pcu  # noqa: E402
from app.texte import cle_offre, detecter_contrat, intitules, meme_annonce, repartir_metiers, reponse_negative, salaire_max_k  # noqa: E402
from app.tournee import Tournee, cle_recherche, fusionner, recherches_ami, message, sans_doublons, seuil_ami  # noqa: E402

FIX = RACINE / "tests" / "fixtures"
CFG = charger_config()
URL_TOUR = CFG["ia"]["local"].get("url") or "http://tour.exemple:11434"
CFG["ia"]["local"]["url"] = ""  # les tests ne parlent jamais à la tour
PARIS = ZoneInfo("Europe/Paris")


class Texte(unittest.TestCase):
    def test_cle_identique_entre_sources(self):
        a = cle_offre("CGI", "Développeur(se) Java F/H", "Lyon, Auvergne-Rhône-Alpes, France")
        b = cle_offre("CGI France", "Développeur(se) Java (H/F)", "69 - Lyon 3e")
        self.assertEqual(a, b)

    def test_contrat(self):
        self.assertEqual(detecter_contrat("Alternance - Développeur web"), "ALT")
        self.assertEqual(detecter_contrat("Stagiaire comptable"), "STAGE")
        self.assertEqual(detecter_contrat("Développeur CDI"), "CDI")
        self.assertEqual(detecter_contrat("Développeur web"), "")

    def test_salaire(self):
        self.assertEqual(salaire_max_k("Annuel de 45000.0 Euros à 55000.0 Euros sur 12 mois"), 55)
        self.assertEqual(salaire_max_k("65-75 k€"), 75)
        self.assertEqual(salaire_max_k("Mensuel de 2500 Euros"), 30)
        self.assertEqual(salaire_max_k("45 000 € - 52 000 €"), 52)
        self.assertIsNone(salaire_max_k("Selon profil"))


class Sources(unittest.TestCase):
    def test_linkedin_recherche(self):
        offres = analyser_recherche((FIX / "linkedin_recherche.html").read_text(encoding="utf-8"))
        self.assertEqual(len(offres), 10)
        o = offres[0]
        self.assertTrue(o["source_id"].isdigit())
        self.assertTrue(o["title"] and o["company"] and o["location"])
        self.assertTrue(o["url"].endswith(o["source_id"]))

    def test_linkedin_fiche(self):
        f = analyser_fiche((FIX / "linkedin_fiche.html").read_text(encoding="utf-8"))
        self.assertGreater(len(f["description"]), 300)
        self.assertEqual(f["type_emploi"], "Temps plein")

    def test_france_travail(self):
        r = {"id": "201ABCD", "intitule": "Développeur web H/F", "description": "PHP, Symfony",
             "entreprise": {"nom": "ACME"}, "lieuTravail": {"libelle": "69 - Lyon 2e"},
             "typeContrat": "CDI", "salaire": {"libelle": "Annuel de 38000 Euros à 42000 Euros"},
             "dateCreation": "2026-11-25T06:00:00.000Z"}
        o = convertir(r)
        self.assertEqual(o["contract"], "CDI")
        self.assertIn("201ABCD", o["url"])
        self.assertEqual(o["key"], cle_offre("ACME", "Développeur web", "Lyon"))
        self.assertEqual(convertir({**r, "alternance": True})["contract"], "ALT")


PROFIL = {"metier": "développeur web", "ville": {"nom": "Lyon", "insee": "69123", "cp": "69001", "dep": "69"},
          "rayon": 20, "contrats": ["CDI"], "salaire": 40, "mots": ["React", "Node"], "exclus": ["commercial"]}


def offre(**k):
    base = {"key": k.get("title", "x"), "source": "linkedin", "source_id": "1", "title": "Développeur web",
            "company": "ACME", "location": "Lyon", "contract": None, "salary": None, "url": "https://x/1",
            "description": ""}
    base.update(k)
    return base


class Score(unittest.TestCase):
    def test_eliminations(self):
        self.assertIsNotNone(eliminee(offre(title="Alternance développeur web"), PROFIL))
        self.assertIsNotNone(eliminee(offre(contract="CDD"), PROFIL))
        self.assertIsNotNone(eliminee(offre(title="Développeur web / commercial"), PROFIL))
        self.assertIsNotNone(eliminee(offre(salary="28 000 €"), PROFIL))
        self.assertIsNone(eliminee(offre(contract="CDI", salary="45-50 k€"), PROFIL))

    def test_ordre_mots(self):
        bon = score_mots(offre(title="Développeur web React", description="React, Node.js, CDI"), PROFIL)
        moyen = score_mots(offre(title="Développeur Java"), PROFIL)
        loin = score_mots(offre(title="Chef de projet marketing"), PROFIL)
        self.assertGreater(bon[0], moyen[0])
        self.assertGreater(moyen[0], loin[0])
        self.assertGreaterEqual(bon[0], CFG["seuil_mots"])
        self.assertIn("React", bon[1])

    def test_autres_intitules(self):
        p = dict(PROFIL, autres=["Intégrateur web"])
        sans = score_mots(offre(title="Intégrateur web H/F", description="HTML, CSS, React"), PROFIL)
        avec = score_mots(offre(title="Intégrateur web H/F", description="HTML, CSS, React"), p)
        self.assertGreater(avec[0], sans[0])
        self.assertIn("Intégrateur web", avec[1])
        self.assertEqual(intitules(dict(PROFIL, autres=["développeur WEB", "Dev front", "b", "c", "d", "e", "trop"])),
                         [PROFIL["metier"], "Dev front", "b", "c", "d"])  # doublon du métier écarté, 5 lus au plus

    def test_niveau(self):
        deb = dict(PROFIL, niveau="debutant")
        senior = offre(title="Développeur web senior", description="React")
        ans = offre(title="Développeur web", description="React. 5 ans d'expérience minimum exigés.")
        simple = offre(title="Développeur web", description="React, débutants bienvenus")
        self.assertEqual(ecart_niveau(senior, deb), 30)
        self.assertEqual(ecart_niveau(ans, deb), 30)
        self.assertEqual(ecart_niveau(simple, deb), 0)
        self.assertEqual(ecart_niveau(senior, PROFIL), 0)  # niveau non précisé : rien
        self.assertEqual(ecart_niveau(offre(title="Développeur web junior"), dict(PROFIL, niveau="senior")), 25)
        cdp = dict(PROFIL, metier="Chef de projet", niveau="debutant")
        self.assertEqual(ecart_niveau(offre(title="Chef de projet digital"), cdp), 0)
        self.assertGreater(score_mots(simple, deb)[0], score_mots(senior, deb)[0])

    def test_anglais(self):
        exige = offre(title="Développeur web", description="React. Anglais courant indispensable.")
        en = offre(title="Web developer", description=" ".join(["We are looking for a developer with React and "
                                                                 "you will join our team and work with the best"] * 3))
        fr = offre(title="Développeur web", description="React, équipe sympa, anglais technique apprécié.")
        self.assertEqual(ecart_anglais(exige, dict(PROFIL, anglais="aucun")), 30)
        self.assertEqual(ecart_anglais(exige, dict(PROFIL, anglais="scolaire")), 15)
        self.assertEqual(ecart_anglais(en, dict(PROFIL, anglais="scolaire")), 15)
        self.assertEqual(ecart_anglais(fr, dict(PROFIL, anglais="aucun")), 0)
        self.assertEqual(ecart_anglais(exige, dict(PROFIL, anglais="courant")), 0)

    def test_autres_langues(self):
        self.assertEqual(lire_langues("Espagnol courant, allemand (notions) et italien bilingue, anglais"),
                         ({"espagnol": "courant", "allemand": "scolaire", "italien": "bilingue"}, []))
        self.assertEqual(lire_langues("klingon courant")[1], ["klingon courant"])
        self.assertEqual(lire_langues("portugais")[0], {"portugais": "courant"})
        de = offre(title="Développeur web", description="React. Allemand courant indispensable.")
        de2 = offre(title="Développeur web germanophone", description="React.")
        es = offre(title="Développeur web", description="React. Maîtrise de l'espagnol exigée.")
        cite = offre(title="Développeur web", description="React, pour le marché allemand.")
        self.assertEqual(langues_exigees(de), {"allemand"})
        self.assertEqual(langues_exigees(de2), {"allemand"})
        self.assertEqual(langues_exigees(es), {"espagnol"})
        self.assertEqual(langues_exigees(cite), set())
        self.assertEqual(ecart_langues(de, PROFIL)[0], 30)
        self.assertEqual(ecart_langues(de, dict(PROFIL, langues={"allemand": "scolaire"}))[0], 15)
        malus, bonus, raison = ecart_langues(es, dict(PROFIL, langues={"espagnol": "courant"}))
        self.assertEqual((malus, bonus), (0, 10))
        self.assertIn("espagnol", raison)
        self.assertGreater(score_mots(es, dict(PROFIL, langues={"espagnol": "bilingue"}))[0], score_mots(es, PROFIL)[0])

    def test_repli_sans_cle(self):
        out = classer([offre(title="Développeur web React", key="a"), offre(title="Boulanger", key="b")],
                      PROFIL, [], CFG)
        self.assertEqual(out[0]["key"], "a")
        self.assertFalse(out[0]["ia"])

    def test_mistral_simule(self):
        class R:
            status_code = 200

            def json(self):
                return {"choices": [{"message": {"content": json.dumps(
                    {"offres": [{"id": "0", "note": 30, "pourquoi": "Bof"}, {"id": "1", "note": 90, "pourquoi": "Top"}]})}}]}

        class S:
            def post(self, *a, **k):
                self.corps = k["json"]
                return R()

        s = S()
        out = classer([offre(title="Développeur web React", key="a"), offre(title="Développeur web", key="b")],
                      PROFIL, [("mistral", "cle")], CFG, session=s)
        self.assertEqual(out[0]["key"], "b")
        self.assertEqual(out[0]["why"], "Top")
        self.assertTrue(out[0]["ia"])

    def test_bascule_mistral_claude(self):
        from datetime import date
        from app.ia import ordre
        deux = Secrets({"MISTRAL_API_KEY": "m", "ANTHROPIC_API_KEY": "c"})
        self.assertEqual([n for n, _ in ordre(deux, CFG["ia"], date(2026, 12, 20))], ["mistral", "claude"])
        self.assertEqual([n for n, _ in ordre(deux, CFG["ia"], date(2026, 12, 21))], ["claude", "mistral"])
        self.assertEqual(ordre(Secrets({"MISTRAL_API_KEY": "m"}), CFG["ia"], date(2027, 1, 5)), [("mistral", "m")])
        self.assertEqual(ordre(Secrets({}), CFG["ia"]), [])
        avec_tour = {**CFG["ia"], "local": {**CFG["ia"]["local"], "url": URL_TOUR}}
        self.assertEqual([n for n, _ in ordre(deux, avec_tour, date(2026, 12, 21))], ["local", "claude", "mistral"])
        self.assertEqual(ordre(Secrets({}), avec_tour), [("local", URL_TOUR)])

    def test_tour_ollama_simulee(self):
        class R:
            status_code = 200

            def json(self):
                return {"message": {"content": '{"offres":[{"id":"0","note":77,"pourquoi":"Bien"}]}'}}

        class S:
            def post(self, url, **k):
                self.url, self.corps = url, k["json"]
                return R()

        s = S()
        cfg = {**CFG, "ia": {**CFG["ia"], "local": {**CFG["ia"]["local"], "url": URL_TOUR}}}
        out = classer([offre(title="Développeur web", key="a")], PROFIL, [("local", URL_TOUR)], cfg, session=s)
        self.assertTrue(s.url.endswith("/api/chat"))
        self.assertEqual(s.corps["model"], "mistral-small:24b")
        self.assertEqual((out[0]["score"], out[0]["ia"]), (77, True))

    def test_mistral_refuse_claude_prend_le_relais(self):
        class R:
            def __init__(self, code, data=None):
                self.status_code, self._d = code, data

            def json(self):
                return self._d

        class S:
            def __init__(self):
                self.urls = []

            def post(self, url, **k):
                self.urls.append(url)
                if "mistral" in url:
                    return R(401)
                self.entetes = k["headers"]
                texte = 'Voici : {"offres":[{"id":"0","note":88,"pourquoi":"Colle bien"}]}'
                return R(200, {"content": [{"type": "text", "text": texte}]})

        s = S()
        out = classer([offre(title="Développeur web", key="a")], PROFIL,
                      [("mistral", "m"), ("claude", "c")], CFG, session=s)
        self.assertEqual(len(s.urls), 2)
        self.assertEqual(s.entetes["x-api-key"], "c")
        self.assertEqual((out[0]["score"], out[0]["why"], out[0]["ia"]), (88, "Colle bien", True))


class FauxTG:
    def __init__(self):
        self.envois = []

    def envoyer(self, cid, texte, boutons=None):
        self.envois.append((cid, texte, boutons))
        return {"message_id": len(self.envois)}

    def modifier(self, cid, mid, texte, boutons=None):
        self.envois.append((cid, texte, boutons))

    def repondre_bouton(self, *a):
        pass


def msg(cid, texte):
    return {"message": {"chat": {"id": cid, "type": "private"}, "from": {"first_name": "Léa"}, "text": texte}}


def bouton(cid, data):
    return {"callback_query": {"id": "q", "data": data, "message": {"chat": {"id": cid}, "message_id": 1}}}


class Conversation(unittest.TestCase):
    def setUp(self):
        self.db = DB(":memory:")
        self.tg = FauxTG()
        self.b = botmod.Bot(self.tg, self.db, Secrets({"CODE_INVITATION": "Soleil42"}))
        self.b.geo = lambda nom: [{"nom": "Lyon", "insee": "69123", "cp": "69001", "dep": "69"}]

    def test_mauvais_code_puis_silence(self):
        self.b.traiter(msg(1, "/start"))
        for _ in range(6):
            self.b.traiter(msg(1, "faux"))
        n = len(self.tg.envois)
        self.b.traiter(msg(1, "soleil42"))
        self.assertEqual(len(self.tg.envois), n)  # bloqué après 5 essais
        self.assertFalse(self.db.user(1)["invited"])

    def test_parcours_complet(self):
        self.b.traiter(msg(2, "/start SOLEIL42"))
        self.b.traiter(msg(2, "Développeur web"))
        pdf = {"message": {"chat": {"id": 2, "type": "private"}, "document": {"file_id": "x", "file_name": "cv.pdf"}}}
        self.b.traiter(pdf)  # un fichier n'est pas une réponse : la question reste posée
        self.assertIn("messages texte", self.tg.envois[-1][1])
        self.assertEqual(self.db.user(2)["step"], "autres")
        self.b.traiter(msg(2, "Intégrateur web, développeur front, dev fullstack"))
        self.b.traiter(msg(2, "lyon"))
        self.b.traiter(bouton(2, "rayon:30"))
        self.assertEqual(self.db.user(2)["step"], "lieux")
        self.b.traiter(bouton(2, "lx:ok"))  # pas d'autre ville
        self.b.traiter(bouton(2, "ct:CDI"))
        self.b.traiter(bouton(2, "ct:CDD"))
        self.b.traiter(bouton(2, "ct:CDD"))
        self.b.traiter(bouton(2, "ct:ok"))
        self.b.traiter(bouton(2, "niv:debutant"))
        self.b.traiter(msg(2, "42 k€"))
        self.b.traiter(msg(2, "React, Node, télétravail"))
        self.b.traiter(bouton(2, "skip:exclus"))
        self.b.traiter(msg(2, "courant"))  # texte au lieu d'un bouton : on redemande
        self.assertEqual(self.db.user(2)["step"], "anglais")
        self.b.traiter(bouton(2, "ang:scolaire"))
        self.assertEqual(self.db.user(2)["step"], "langues")
        self.b.traiter(msg(2, "elfique"))  # langue inconnue : on redemande
        self.assertEqual(self.db.user(2)["step"], "langues")
        self.b.traiter(msg(2, "Espagnol courant, allemand scolaire"))
        self.assertEqual(self.db.user(2)["step"], "frequence")
        self.b.traiter(bouton(2, "frq:4"))  # valeur inconnue : ignorée
        self.assertEqual(self.db.user(2)["step"], "frequence")
        self.b.traiter(bouton(2, "frq:2"))  # dernière question
        self.assertEqual(self.db.user(2)["profile"]["frequence"], 2)
        self.assertIn("lundi et jeudi", self.tg.envois[-1][1])
        u = self.db.user(2)
        p = u["profile"]
        self.assertEqual(p["metier"], "Développeur web")
        self.assertEqual(p["autres"], ["Intégrateur web", "développeur front", "dev fullstack"])
        self.assertEqual(p["niveau"], "debutant")
        self.assertEqual(p["anglais"], "scolaire")
        self.assertEqual(p["langues"], {"espagnol": "courant", "allemand": "scolaire"})
        self.assertIn("espagnol courant", self.tg.envois[-1][1])
        self.assertIn("Débutant", self.tg.envois[-1][1])
        self.assertEqual(p["ville"]["insee"], "69123")
        self.assertEqual(p["rayon"], 30)
        self.assertEqual(p["contrats"], ["CDI"])
        self.assertEqual(p["salaire"], 42)
        self.assertEqual(p["mots"], ["React", "Node", "télétravail"])
        self.assertEqual(p["exclus"], [])
        self.assertTrue(u["active"])
        self.assertIsNone(u["step"])
        self.assertFalse(any(k.startswith("_") for k in p))
        self.assertIn("Profil enregistré", self.tg.envois[-1][1])

        self.b.traiter(msg(2, "/stop"))
        self.assertFalse(self.db.user(2)["active"])
        self.b.traiter(msg(2, "/profil"))
        self.b.traiter(bouton(2, "edit:metier"))
        self.b.traiter(msg(2, "Développeur React"))
        u = self.db.user(2)
        self.assertEqual(u["profile"]["metier"], "Développeur React")
        self.assertFalse(u["active"])  # modifier ne relance pas les envois
        self.assertEqual(u["profile"]["rayon"], 30)
        self.b.traiter(msg(2, "/reprendre"))
        self.assertTrue(self.db.user(2)["active"])
        self.b.traiter(msg(2, "/supprimer"))
        self.b.traiter(bouton(2, "del:oui"))
        self.assertIsNone(self.db.user(2))

    def test_autres_villes(self):
        communes = {
            "lyon": [{"nom": "Lyon", "insee": "69123", "cp": "69001", "dep": "69"}],
            "bordeaux": [{"nom": "Bordeaux", "insee": "33063", "cp": "33000", "dep": "33"}],
            "saint-denis": [{"nom": "Saint-Denis", "insee": "93066", "cp": "93200", "dep": "93"},
                            {"nom": "Saint-Denis", "insee": "97411", "cp": "97400", "dep": "974"}],
        }
        self.b.geo = lambda nom: communes.get(nom.lower(), [])
        self.b.traiter(msg(3, "/start SOLEIL42"))
        self.b.traiter(msg(3, "Comptable"))
        self.b.traiter(bouton(3, "skip:autres"))
        self.b.traiter(msg(3, "Lyon"))
        self.b.traiter(bouton(3, "rayon:10"))
        self.assertIn("Lyon (10 km)", self.tg.envois[-1][1])
        self.b.traiter(bouton(3, "lx:add"))
        self.assertEqual(self.db.user(3)["step"], "jour")  # d'abord le jour de Lyon
        self.b.traiter(bouton(3, "jr:0"))
        self.assertEqual(self.db.user(3)["step"], "lieu_ville")
        self.b.traiter(msg(3, "lyon"))  # déjà la ville principale : refusée
        self.assertIn("déjà dans ta recherche", self.tg.envois[-2][1])
        self.assertEqual(self.db.user(3)["step"], "lieux")
        self.b.traiter(bouton(3, "lx:add"))
        self.assertEqual(self.db.user(3)["step"], "lieu_ville")  # jour de Lyon déjà choisi
        self.b.traiter(msg(3, "Bordeaux"))
        self.assertEqual(self.db.user(3)["step"], "lieu_rayon")
        self.b.traiter(bouton(3, "lrayon:20"))
        self.assertEqual(self.db.user(3)["step"], "lieu_jour")
        jours_proposes = [b["callback_data"] for l in self.tg.envois[-1][2] for b in l]
        self.assertNotIn("lj:0", jours_proposes)  # lundi pris par Lyon
        self.b.traiter(bouton(3, "lj:0"))  # refusé
        self.assertEqual(self.db.user(3)["step"], "lieu_jour")
        self.b.traiter(bouton(3, "lj:2"))
        self.assertEqual(self.db.user(3)["step"], "lieux")  # une place reste
        self.b.traiter(bouton(3, "lx:add"))
        self.b.traiter(msg(3, "Saint-Denis"))  # homonymes : choix
        self.assertEqual(self.db.user(3)["step"], "lieu_choix")
        self.b.traiter(bouton(3, "ville:0"))
        self.b.traiter(bouton(3, "lrayon:30"))
        self.b.traiter(bouton(3, "lj:4"))
        self.assertEqual(self.db.user(3)["step"], "lieux")  # encore 2 places (5 villes max)
        self.b.traiter(bouton(3, "lx:ok"))
        u = self.db.user(3)
        self.assertEqual(u["step"], "contrats")
        self.assertEqual([(l["ville"]["insee"], l["rayon"], l["jour"]) for l in u["profile"]["lieux"]],
                         [("33063", 20, 2), ("93066", 30, 4)])
        self.assertEqual(u["profile"]["jour"], 0)
        self.assertNotIn("_lieu", u["profile"])
        self.assertEqual(texte_rythme(u["profile"]), "Lyon le lundi, Bordeaux le mercredi, Saint-Denis le vendredi")
        self.assertEqual(jours_ami(u["profile"]), [0, 2, 4])
        # retirer depuis /profil
        self.b.traiter(bouton(3, "edit:lieux"))
        self.b.traiter(bouton(3, "lx:vider"))
        self.b.traiter(bouton(3, "lx:ok"))
        u = self.db.user(3)
        self.assertEqual(u["profile"]["lieux"], [])
        self.assertIsNone(u["step"])


class FauteSource:
    def __init__(self, offres):
        self.offres = offres
        self.requetes = 0

    def chercher(self, p, fenetre):
        return [dict(o) for o in self.offres]

    def fiche(self, jid):
        return {"description": "React et Node au quotidien", "contract": "CDI"}


class AutresSites(unittest.TestCase):
    """Lecture des réponses réelles (raccourcies) d'Indeed, Welcome to the Jungle et HelloWork."""

    def test_indeed(self):
        o = indeed_convertir(json.loads((FIX / "indeed_offre.json").read_text(encoding="utf-8")))
        self.assertEqual(o["source"], "indeed")
        self.assertEqual(o["company"], "AXOPEN")
        self.assertEqual(o["contract"], "CDI")  # « CDI » dans le titre
        self.assertTrue(o["url"].startswith("https://fr.indeed.com/viewjob?jk="))
        self.assertGreater(len(o["description"]), 500)
        self.assertEqual(o["key"], cle_offre("AXOPEN", "Développeur web fullstack H/F – Lyon - CDI", "Lyon"))

    def test_wttj(self):
        o = wttj_convertir(json.loads((FIX / "wttj_offre.json").read_text(encoding="utf-8")))
        self.assertEqual((o["company"], o["location"], o["contract"]), ("Framatome", "Lyon", "STAGE"))
        self.assertIn("/fr/companies/framatome-1/jobs/", o["url"])
        self.assertIn("Missions :", o["description"])
        self.assertEqual(o["salary"], "9000 - 17400 € par an")

    def test_hellowork(self):
        offres = hw_recherche((FIX / "hellowork_recherche.html").read_text(encoding="utf-8"))
        self.assertEqual(len(offres), 3)
        self.assertTrue(all(o["url"].startswith("https://www.hellowork.com/fr-fr/emplois/") for o in offres))
        self.assertTrue(all(o["title"] and o["location"] for o in offres))
        self.assertIsNotNone(offres[0]["_age"])
        f = hw_fiche((FIX / "hellowork_fiche.html").read_text(encoding="utf-8"))
        self.assertIsNotNone(f)
        self.assertGreater(len(f["description"]), 500)
        self.assertEqual(hw_age("il y a 14 heures"), 14 * 3600)
        self.assertEqual(hw_age("il y a 2 jours"), 2 * 86400)
        self.assertIsNone(hw_age("bientôt"))


class SitesCulture(unittest.TestCase):
    """Profilculture (liste HTML + fiche) et Emploi Culture Grand Est (flux RSS)."""
    MAINTENANT = datetime(2026, 11, 27, 12, 0, tzinfo=ZoneInfo("UTC")).timestamp()

    def test_profilculture_liste(self):
        offres = pcu.analyser_liste((FIX / "profilculture_liste.html").read_text(encoding="utf-8"), self.MAINTENANT)
        self.assertEqual(len(offres), 3)
        o = offres[0]
        self.assertEqual((o["title"], o["company"], o["location"], o["contract"]),
                         ("Administrateur.rice", "Théâtre du Soleil", "Paris 12e", "CDD"))
        self.assertEqual(o["source_id"], "administrateur-rice-502546")
        self.assertEqual(o["url"], "https://www.profilculture.com/annonce/administrateur-rice-502546.html")
        self.assertEqual(o["_age"], 36 * 3600)  # publiée le 26/11 (minuit), lue le 27 à midi
        self.assertEqual(offres[1]["contract"], "CDI")
        self.assertIsNone(pcu.age_s("bientôt"))

    def test_profilculture_fiche(self):
        f = pcu.analyser_fiche((FIX / "profilculture_fiche.html").read_text(encoding="utf-8"))
        self.assertTrue(f["description"].startswith("Description du poste"))
        self.assertIn("Diogène Productions", f["description"])
        self.assertEqual(f["contract"], "CDD")
        self.assertIn("2 000,00 €", f["salary"])
        self.assertIsNone(pcu.analyser_fiche("<html></html>"))

    def test_profilculture_adresse(self):
        p = {"metier": "chargé de communication", "ville": {"nom": "Metz", "dep": "57"}}
        self.assertEqual(pcu.Profilculture.adresse(p, 2), "https://www.profilculture.com/annonce/index/liste/"
                         "motcle/charg%C3%A9-de-communication/region/grand-est-6/page/2")
        self.assertEqual(pcu.region({"dep": "75"}), "ile-france-8")
        self.assertIsNone(pcu.region({}))
        self.assertEqual(pcu.contrat("Intermittent du spectacle"), "FREELANCE")

    def test_emploiculture_ge(self):
        offres = ecge.analyser_flux((FIX / "emploiculture_ge_flux.xml").read_text(encoding="utf-8"), self.MAINTENANT)
        self.assertEqual(len(offres), 2)
        a, b = offres
        self.assertEqual((a["source_id"], a["company"], a["location"], a["contract"]),
                         ("14951926", "Le PréO Scène", "67205 Oberhausbergen", "STAGE"))
        self.assertGreater(len(a["description"]), 500)
        self.assertEqual(a["_age"], int(self.MAINTENANT - datetime(2026, 11, 26, 8, 33, 4, tzinfo=ZoneInfo("UTC")).timestamp()))
        self.assertEqual((b["location"], b["contract"]), ("51100 Reims", "CDD"))
        self.assertEqual(analyser_lieu(b["location"])[0], "Reims")
        self.assertEqual(ecge.analyser_flux("pas du xml"), [])

    def test_profil_culture(self):
        from app.texte import profil_culture
        ons = {"metier": "Médiateur culturel", "autres": ["Responsable développement des publics"]}
        tessy = {"metier": "Chef de projet", "autres": ["assistant chef de projet", "visuel merchandising",
                                                         "chargé de communication", "chef de projet influence"]}
        self.assertTrue(profil_culture(ons))
        self.assertFalse(profil_culture(tessy))
        self.assertTrue(profil_culture({"metier": "Régisseuse lumière"}))
        self.assertTrue(profil_culture({"metier": "Chargé de communication", "mots": ["théâtre"]}))
        self.assertFalse(profil_culture({"metier": "Développeur web"}))

    def test_emploiculture_ge_hors_region(self):
        class Session:
            headers = {}
            appels = 0

            def get(self, *a, **k):
                Session.appels += 1
                raise AssertionError("pas d'appel hors Grand Est")
        s = ecge.EmploiCultureGE({"user_agent": "x"}, session=Session())
        self.assertEqual(s.chercher({"metier": "régisseur", "ville": {"nom": "Lyon", "dep": "69"}}, 86400), [])
        self.assertEqual(Session.appels, 0)
        self.assertTrue(ecge.en_grand_est({"cp": "67000"}))


class ServicePublicTest(unittest.TestCase):
    MAINTENANT = datetime(2026, 11, 27, 12, 0, tzinfo=ZoneInfo("UTC")).timestamp()

    def test_liste(self):
        from app.sources import servicepublic as sp
        offres = sp.analyser_liste((FIX / "servicepublic_liste.html").read_text(encoding="utf-8"), self.MAINTENANT)
        self.assertEqual(len(offres), 4)
        a = offres[1]
        self.assertEqual((a["title"], a["company"], a["location"]),
                         ("Chargé des publics (CDD) H/F", "Centre des Monuments Nationaux (CMN)", "Paris"))
        self.assertEqual(a["url"], "https://choisirleservicepublic.gouv.fr/offre-emploi/charge-des-publics-cdd-hf-reference-CMN_2026-426/")
        self.assertEqual(a["_age"], 60 * 3600)  # en ligne depuis le 25/11, lue le 27 à midi
        m = offres[3]  # employeur « Communes » : le vrai nom est en fin de titre
        self.assertEqual((m["title"], m["company"]),
                         ("Adjoint de bibliothèque - Section jeunesse et médiation culturelle h/f", "Mairie du VESINET"))
        self.assertIsNone(analyser_lieu(m["location"]))  # « Yvelines (78) » : vague, l'offre reste
        self.assertEqual(analyser_lieu("Vienne (38)")[0], "Vienne")

    def test_fiche(self):
        from app.sources import servicepublic as sp
        f = sp.analyser_fiche((FIX / "servicepublic_fiche.html").read_text(encoding="utf-8"))
        self.assertTrue(f["description"].startswith("Emploi ouvert aux titulaires et aux contractuels"))
        self.assertIn("Paris Musées", f["description"])
        self.assertIsNone(sp.analyser_fiche("<html></html>"))

    def test_recherche(self):
        from app.sources import servicepublic as sp
        p = {"metier": "Médiateur culturel", "ville": {"nom": "Montreuil", "dep": "93"}}
        self.assertEqual(sp.ServicePublic.adresse(p, 7 * 86400),
                         "https://choisirleservicepublic.gouv.fr/nos-offres/filtres/mot-cles/M%C3%A9diateur%20culturel/"
                         "localisation/284-283-286-287/date-de-publication/7_derniers_jours/")
        self.assertIn("localisation/236/date-de-publication/dernieres_48_heures/page/2/",
                      sp.ServicePublic.adresse({"metier": "x", "ville": {"cp": "67000"}}, 86400, 2))
        self.assertIsNone(sp.ServicePublic.adresse({"metier": "x", "ville": {}}, 86400))
        self.assertTrue(sp.proche("Chargé de mission médiation culturelle", "Médiateur culturel"))
        self.assertFalse(sp.proche("Infirmier - Suppléance F/H", "visuel merchandising"))
        self.assertFalse(sp.proche("Chef du bureau des marchés", "Chef de projet"))


class StationFTest(unittest.TestCase):
    class Rep:
        def __init__(self, status, texte="", donnees=None):
            self.status_code, self.text, self._d = status, texte, donnees

        def json(self):
            return self._d

    class Session:
        def __init__(self, hits):
            self.headers, self.hits, self.corps = {}, hits, None

        def get(self, url, timeout=None):
            if url.endswith("/search"):
                return StationFTest.Rep(200, '<input type="hidden" id="algolia_api_key" value="CLE-PUBLIQUE" />')
            return StationFTest.Rep(200, (FIX / "stationf_fiche.html").read_text(encoding="utf-8"))

        def post(self, url, json=None, timeout=None, headers=None):
            self.corps, self.cle = json, headers["x-algolia-api-key"]
            return StationFTest.Rep(200, donnees={"hits": self.hits})

    def test_chercher_et_fiche(self):
        from app.sources import stationf as sf
        hits = json.loads((FIX / "stationf_hits.json").read_text(encoding="utf-8"))
        s = self.Session(hits)
        src = sf.StationF({"user_agent": "UA", "max_resultats": 100}, session=s)
        src.centre = lambda ville: (48.8566, 2.3522)
        maintenant = time.time
        try:
            time.time = lambda: datetime(2026, 11, 27, 12, tzinfo=ZoneInfo("UTC")).timestamp()
            r = src.chercher({"metier": "Sales manager", "ville": {"nom": "Paris"}, "rayon": 20}, 30 * 86400)
            self.assertEqual(src.chercher({"metier": "Sales manager", "ville": {"nom": "Paris"}}, 86400), [])
        finally:
            time.time = maintenant
        self.assertEqual(s.cle, "CLE-PUBLIQUE")
        self.assertEqual(s.corps["aroundRadius"], 20000)
        self.assertEqual(len(r), 2)  # « Bras droit … (Sales & Marketing) » partage « sales »
        self.assertEqual(len(src.chercher({"metier": "Bras droit", "ville": {"nom": "Paris"}}, 10 ** 9)), 1)
        o = r[0]
        self.assertEqual((o["title"], o["company"], o["source"], o["source_id"]),
                         ("Sales manager", "Estuaire", "stationf", "estuaire/sales-manager_paris"))
        self.assertEqual(o["url"], "https://jobs.stationf.co/companies/estuaire/jobs/sales-manager_paris")
        self.assertEqual(o["contract"], "CDI")
        self.assertIn("Estuaire", src.fiche(o["source_id"])["description"])
        self.assertIsNone(sf.analyser_fiche("<html></html>"))
        self.assertIsNone(sf.lire_cle("<html></html>"))

    def test_titre_proche(self):
        from app.texte import titre_proche
        self.assertTrue(titre_proche("STAGE - Chef.fe de projets Innovation", "Chef de projet"))
        self.assertFalse(titre_proche("Senior Software Engineer (Python)", "chargé de communication"))
        self.assertTrue(titre_proche("Tout poste", "Chef"))  # intitulé sans mot utile : on garde


class FranceTravailSiteTest(unittest.TestCase):
    """Site public candidat.francetravail.fr (l'API officielle a été retirée)."""

    def test_recherche(self):
        offres = ft_recherche((FIX / "francetravail_recherche.html").read_text(encoding="utf-8"))
        self.assertEqual(len(offres), 3)
        o = offres[0]
        self.assertEqual((o["source"], o["source_id"], o["company"]), ("francetravail", "9170850", "IT Link"))
        self.assertEqual(o["title"], "Développeur Java H/F")
        self.assertEqual(o["location"], "69 - Lyon 1er Arrondissement")
        self.assertEqual(o["contract"], "CDI")
        self.assertEqual(o["_age"], 0)
        self.assertEqual(o["url"], "https://candidat.francetravail.fr/offres/recherche/detail/9170850")

    def test_detail(self):
        f = ft_detail(json.loads((FIX / "francetravail_detail.json").read_text(encoding="utf-8")))
        self.assertEqual(f["contract"], "CDI")
        self.assertEqual(f["salary"], "Annuel de 42000 € à 50000 €")
        self.assertIn("IT Link", f["description"])
        self.assertIsNone(ft_detail({"descriptif": ""}))
        self.assertIsNone(ft_detail({"descriptif": "x", "salaire": "selon profil"})["salary"])
        self.assertEqual(ft_detail({"descriptif": "x", "syntheseContrat": "CDD - Contrat apprentissage"})["contract"], "ALT")

    def test_age(self):
        self.assertEqual(ft_age("Publié hier"), 86400)
        self.assertEqual(ft_age("Publié il y a 4 jours"), 4 * 86400)
        self.assertIsNone(ft_age("?"))


class Planning(unittest.TestCase):
    def test_horaires(self):
        db = DB(":memory:")
        lundi = datetime(2026, 11, 30, 5, 0, tzinfo=PARIS)
        self.assertEqual(a_faire(lundi, CFG, db), [])
        self.assertEqual(a_faire(lundi.replace(hour=7), CFG, db), [])  # la tour vient de s'allumer
        self.assertEqual(a_faire(lundi.replace(hour=7, minute=20), CFG, db), ["collecte"])
        db.set("collecte:jour", "2026-11-30")
        self.assertEqual(a_faire(lundi.replace(hour=7, minute=40), CFG, db), [])
        self.assertEqual(a_faire(lundi.replace(hour=8, minute=1), CFG, db), ["envoi"])
        db.set("envoi:jour", "2026-11-30")
        self.assertEqual(a_faire(lundi.replace(hour=9), CFG, db), [])
        samedi = datetime(2026, 11, 28, 8, 30, tzinfo=PARIS)
        self.assertEqual(a_faire(samedi, CFG, db), [])
        mardi_tard = datetime(2026, 12, 1, 12, 0, tzinfo=PARIS)
        self.assertEqual(a_faire(mardi_tard, CFG, db), [])
        mardi_redemarrage = datetime(2026, 12, 1, 9, 0, tzinfo=PARIS)
        self.assertEqual(a_faire(mardi_redemarrage, CFG, db), ["collecte", "envoi"])

    def test_rythme_par_ami(self):
        db = DB(":memory:")
        for cid, nom, f in ((7, "Ana", 5), (8, "Bob", 1)):
            db.user_ou_nouveau(cid, nom)
            db.maj_user(cid, invited=1, active=1, profile=dict(PROFIL, frequence=f))
            db.set(f"premier:{cid}", "2026-11-20")  # déjà servis
        t = Tournee(db, CFG, Secrets({}), linkedin=FauteSource([offre(title="Développeur web React", source_id="21", key="m1")]))
        t.collecter("2026-11-25")  # mercredi : seulement Ana
        tg = FauxTG()
        t.envoyer(tg, "2026-11-25")
        self.assertEqual([e[0] for e in tg.envois], [7])
        t.li = FauteSource([offre(title="Développeur web Node", source_id="22", key="m2")])
        t.collecter("2026-11-30")  # lundi : Bob reçoit aussi l'offre de mercredi, regroupée
        tg = FauxTG()
        t.envoyer(tg, "2026-11-30")
        self.assertEqual(sorted(e[0] for e in tg.envois), [7, 8])
        bob = [e[1] for e in tg.envois if e[0] == 8][0]
        self.assertIn("2 offres", bob)

    def test_api_abonnes(self):
        from app import admin
        db = DB(":memory:")
        db.user_ou_nouveau(9, "Zoé")
        db.maj_user(9, invited=1, active=1, profile=dict(PROFIL, frequence=3))
        db.user_ou_nouveau(10, "")
        db.maj_user(10, invited=1, active=1)
        db.user_ou_nouveau(11, "Intrus")  # pas invité : jamais listé
        liste = admin.abonnes(db)
        self.assertEqual([(a["prenom"], a["parSemaine"], a["etat"]) for a in liste],
                         [("Zoé", 3, "actif"), ("Sans prénom", 5, "inscription")])
        self.assertNotIn("metier", json.dumps(liste))  # aucune info de profil
        tg = FauxTG()
        self.assertTrue(admin.arreter(db, tg, 9))
        self.assertFalse(admin.arreter(db, tg, 11))
        self.assertEqual(db.user(9)["active"], 0)
        self.assertEqual(admin.abonnes(db)[0]["etat"], "arrete")
        self.assertIn("/reprendre", tg.envois[-1][1])
        b = botmod.Bot(FauxTG(), db, Secrets({"CODE_INVITATION": "x"}))
        b.traiter(msg(9, "/reprendre"))
        self.assertEqual(admin.abonnes(db)[0]["etat"], "actif")

    def test_api_abonnes_http(self):
        import urllib.error
        import urllib.request
        from app import admin
        db = DB(":memory:")
        db.user_ou_nouveau(9, "Zoé")
        db.maj_user(9, invited=1, active=1, profile=PROFIL)
        srv = admin.lancer(db, FauxTG(), "127.0.0.1", 0)
        try:
            base = f"http://127.0.0.1:{srv.server_address[1]}"
            r = json.load(urllib.request.urlopen(base + "/abonnes"))
            self.assertEqual(r["actifs"], 1)
            with self.assertRaises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(urllib.request.Request(base + "/abonnes/9/stop", method="POST"))
            self.assertEqual(e.exception.code, 403)
            req = urllib.request.Request(base + "/abonnes/9/stop", method="POST", headers={"X-R2D2": "1"})
            self.assertTrue(json.load(urllib.request.urlopen(req))["ok"])
            self.assertEqual(db.user(9)["active"], 0)
        finally:
            srv.shutdown()
            srv.server_close()

    def test_nouvel_inscrit_le_week_end(self):
        db = DB(":memory:")
        db.user_ou_nouveau(5, "Léa")
        db.maj_user(5, invited=1, active=1, profile=PROFIL)
        db.user_ou_nouveau(6, "Tom")
        db.maj_user(6, invited=1, active=1, profile=dict(PROFIL, metier="Comptable"))
        db.set("premier:6", "2026-11-27")  # Tom reçoit déjà ses offres
        samedi = datetime(2026, 11, 28, 7, 20, tzinfo=PARIS)
        self.assertEqual(a_faire(samedi, CFG, db), ["collecte"])  # Léa vient de s'inscrire
        li = FauteSource([offre(title="Développeur web React", source_id="11", key="k1")])
        t = Tournee(db, CFG, Secrets({}), linkedin=li)
        self.assertEqual(t.fenetre_s(time.time(), cle_recherche(PROFIL)), 7 * 24 * 3600)
        t.collecter("2026-11-28", seulement_nouveaux=True)
        tg = FauxTG()
        t.envoyer(tg, "2026-11-28")
        self.assertEqual([e[0] for e in tg.envois], [5])  # seulement Léa, pas Tom
        self.assertEqual(db.nouveaux(), [])
        db.set("envoi:jour", "")
        self.assertEqual(a_faire(samedi.replace(day=29), CFG, db), [])  # dimanche : plus personne de nouveau
        self.assertLess(t.fenetre_s(time.time(), cle_recherche(PROFIL)), 7 * 24 * 3600)

    def test_tournee_sans_doublon(self):
        db = DB(":memory:")
        db.user_ou_nouveau(5, "Léa")
        db.maj_user(5, invited=1, active=1, profile=PROFIL)
        li = [offre(title="Développeur web React", source_id="11", company="CGI", key=cle_offre("CGI", "Développeur web React", "Lyon")),
              offre(title="Boulanger", source_id="12", key=cle_offre("ACME", "Boulanger", "Lyon"))]
        ft = [{**li[0], "source": "francetravail", "source_id": "FT1", "description": "React, Node", "contract": "CDI",
               "location": "69 - Lyon 2e", "key": cle_offre("CGI", "Développeur web React (H/F)", "69 - Lyon 2e")}]
        self.assertEqual(len(fusionner(li + ft)), 2)
        t = Tournee(db, CFG, Secrets({}), linkedin=FauteSource(li), francetravail=FauteSource(ft))
        t.collecter("2026-11-30")
        tg = FauxTG()
        t.envoyer(tg, "2026-11-30")
        self.assertEqual(len(tg.envois), 1)
        texte = tg.envois[0][1]
        self.assertIn("Développeur web React", texte)
        self.assertNotIn("Boulanger", texte)
        # le lendemain, la même offre revient : elle n'est pas renvoyée
        t.collecter("2026-12-01")
        tg2 = FauxTG()
        t.envoyer(tg2, "2026-12-01")
        self.assertEqual(len(tg2.envois), 1)
        self.assertIn("Rien pour toi ce matin", tg2.envois[0][1])
        # un ami inscrit après la collecte ne reçoit pas de « rien »
        db.user_ou_nouveau(6, "Tom")
        db.maj_user(6, invited=1, active=1, profile=PROFIL)
        tg3 = FauxTG()
        t.envoyer(tg3, "2026-12-01")
        self.assertEqual([c for c, _, _ in tg3.envois], [5])

    def test_plusieurs_metiers(self):
        texte = ("Chef de projet, assistant chef de projet, visuel merchandising, chargé de communication, "
                 "chef de projet influence")
        m, a = repartir_metiers(texte, ["Normalement non"])
        self.assertEqual(m, "Chef de projet")
        self.assertEqual(a, ["assistant chef de projet", "visuel merchandising", "chargé de communication",
                             "chef de projet influence"])
        self.assertEqual(repartir_metiers("Développeur web", ["Intégrateur"]), ("Développeur web", ["Intégrateur"]))
        m, a = repartir_metiers("Comptable, comptable ; Aide-comptable", ["Aide comptable", "Gestionnaire paie"])
        self.assertEqual((m, a), ("Comptable", ["Aide-comptable", "Gestionnaire paie"]))
        for t in ("non", "Normalement non", "Aucun.", "rien", "non merci"):
            self.assertTrue(reponse_negative(t), t)
        self.assertFalse(reponse_negative("Non-voyant accompagnant"))
        # ancien profil enregistré avec « Non » : nettoyé à la lecture
        db = DB(":memory:")
        db.user_ou_nouveau(7, "Léa")
        db.maj_user(7, profile={"metier": "Chef de projet", "exclus": ["Non"], "autres": ["Normalement non"],
                                "mots": ["Luxe", "mode"]})
        p = db.user(7)["profile"]
        self.assertEqual((p["exclus"], p["autres"], p["mots"]), ([], [], ["Luxe", "mode"]))

    def test_meme_annonce(self):
        a = cle_offre("AXOPEN", "Développeur web fullstack H/F – Lyon - CDI", "Lyon")
        self.assertTrue(meme_annonce(a, cle_offre("Axopen", "Développeur Web Fullstack (H/F)", "Lyon 3e")))
        self.assertFalse(meme_annonce(a, cle_offre("AXOPEN", "Développeur web fullstack", "Paris")))
        self.assertFalse(meme_annonce(a, cle_offre("Sopra", "Développeur web fullstack", "Lyon")))
        self.assertFalse(meme_annonce(a, cle_offre("AXOPEN", "Chef de projet web", "Lyon")))

    def test_historique_sans_doublon(self):
        db = DB(":memory:")
        db.user_ou_nouveau(5, "Léa")
        db.maj_user(5, invited=1, active=1, profile=PROFIL)
        # envoyée la semaine dernière depuis LinkedIn
        db.marquer_envoyee(5, cle_offre("AXOPEN", "Développeur web fullstack", "Lyon"))
        cands = [offre(key=cle_offre("AXOPEN", "Développeur web fullstack H/F - CDI", "Lyon"), source="indeed"),
                 offre(key=cle_offre("Basikon", "Développeur JS", "Lyon"), source="wttj", description=None),
                 offre(key=cle_offre("Basikon", "Développeur JS (H/F)", "Lyon 2e"), source="hellowork",
                        description="Stack React")]
        restent = sans_doublons(cands, db.cles_envoyees(5))
        self.assertEqual([o["source"] for o in restent], ["hellowork"])  # la version avec description

    def test_autres_sites_dans_la_tournee(self):
        db = DB(":memory:")
        db.user_ou_nouveau(5, "Léa")
        db.maj_user(5, invited=1, active=1, profile=PROFIL)

        class Site(FauteSource):
            nom, code = "HelloWork", "hellowork"
        hw = Site([offre(title="Développeur web React", source="hellowork", source_id="H1", key="h1",
                         description=None, url="https://www.hellowork.com/fr-fr/emplois/1.html")])

        class Panne:
            nom = "Indeed"

            def chercher(self, p, f):
                raise RuntimeError("site en panne")
        t = Tournee(db, CFG, Secrets({}), autres=[Panne(), hw])
        t.collecter("2026-11-30")  # la panne d'un site n'empêche pas les autres
        self.assertEqual(db.offre("h1")["description"], "React et Node au quotidien")  # fiche lue
        tg = FauxTG()
        t.envoyer(tg, "2026-11-30")
        self.assertIn("(HelloWork)", tg.envois[0][1])

    def test_lieux_analyses(self):
        self.assertEqual(analyser_lieu("93000 Bobigny"), ("Bobigny", "93000", ""))
        self.assertEqual(analyser_lieu("Paris 20e - 75"), ("Paris", "", "75"))
        self.assertEqual(analyser_lieu("92 - ISSY LES MOULINEAUX"), ("ISSY LES MOULINEAUX", "", "92"))
        self.assertEqual(analyser_lieu("Montrouge (92)"), ("Montrouge", "", "92"))
        self.assertEqual(analyser_lieu("75 - Paris 4e Arrondissement"), ("Paris", "", "75"))
        self.assertEqual(analyser_lieu("75002 Paris 2e"), ("Paris", "75002", ""))
        self.assertEqual(analyser_lieu("Neuilly-sur-Seine, Île-de-France, France")[0], "Neuilly-sur-Seine")
        for vague in ("France", "Île-de-France", "Île-de-France, France", "Paris et périphérie", ""):
            self.assertIsNone(analyser_lieu(vague), vague)

    def test_hors_rayon_ecarte(self):
        p = {**PROFIL, "rayon": 10}
        self.assertIsNone(eliminee(offre(contract="CDI", km=14), p))  # marge de 5 km
        self.assertEqual(eliminee(offre(contract="CDI", km=60), p), "à 60 km")
        self.assertIsNone(eliminee(offre(contract="CDI", km=None), p))  # lieu inconnu : reste

        class Geo:  # Lyon -> Villeurbanne (proche), Lyon -> Rouen (loin), « France » inconnu
            def distance(self, lieu, insee):
                return {"Villeurbanne": 4, "76 - Rouen": 470}.get(lieu)
        db = DB(":memory:")
        db.user_ou_nouveau(5, "Léa")
        db.maj_user(5, invited=1, active=1, profile=PROFIL)
        li = [offre(title="Développeur web React", source_id=str(i), location=lieu, company=f"E{i}",
                    description="React et Node", contract="CDI", key=cle_offre(f"E{i}", "Développeur web React", lieu))
              for i, lieu in enumerate(["Villeurbanne", "76 - Rouen", "France"])]
        t = Tournee(db, CFG, Secrets({}), linkedin=FauteSource(li), lieux=Geo())
        t.collecter("2026-11-30")
        lieux = sorted(db.offre(x["key"])["location"] for x in db.picks(5, "2026-11-30"))
        self.assertEqual(lieux, ["France", "Villeurbanne"])

    def test_plusieurs_villes(self):
        """Lyon 20 km + Bordeaux 10 km : une recherche par ville, chaque offre jugée sur la ville la plus favorable."""
        p = {**PROFIL, "jour": 0, "lieux": [{"ville": {"nom": "Bordeaux", "insee": "33063", "cp": "33000",
                                                       "dep": "33"}, "rayon": 10, "jour": 2}]}
        rs = recherches_ami(p)
        self.assertEqual(len(rs), 2)
        self.assertEqual(rs[0][0], cle_recherche(PROFIL))  # la ville principale garde sa clé
        self.assertEqual((rs[1][1]["ville"]["nom"], rs[1][1]["rayon"]), ("Bordeaux", 10))
        # chaque ville son jour : lundi Lyon, mercredi Bordeaux, mardi rien
        self.assertEqual([q["ville"]["nom"] for _, q in recherches_ami(p, 0)], ["Lyon"])
        self.assertEqual([q["ville"]["nom"] for _, q in recherches_ami(p, 2)], ["Bordeaux"])
        self.assertEqual(recherches_ami(p, 1), [])
        self.assertEqual(jours_ami(p), [0, 2])
        # jours absents ou en double : jours libres attribués d'office
        self.assertEqual([j for *_, j in jours_lieux({**p, "jour": None, "lieux": [{**p["lieux"][0], "jour": None}]})],
                         [0, 2])
        self.assertEqual(jours_ami(PROFIL), [0, 1, 2, 3, 4])  # une seule ville : le rythme choisi
        # 5 villes = les 5 jours, une ville par jour ; une 6e est ignorée
        cinq = {**PROFIL, "lieux": [{"ville": {"nom": f"V{i}", "insee": str(i)}, "rayon": 10} for i in range(5)]}
        self.assertEqual(len(jours_lieux(cinq)), 5)
        self.assertEqual(jours_ami(cinq), [0, 1, 2, 3, 4])
        self.assertEqual([len(recherches_ami(cinq, j)) for j in range(5)], [1, 1, 1, 1, 1])

        class Geo:
            D = {("Villeurbanne", "69123"): 4, ("Villeurbanne", "33063"): 550,
                 ("Mérignac", "69123"): 550, ("Mérignac", "33063"): 8,
                 ("Libourne", "69123"): 520, ("Libourne", "33063"): 30}

            def distance(self, lieu, insee):
                return self.D.get((lieu, insee))

        class ParVille(FauteSource):  # renvoie les offres de la ville cherchée
            def chercher(self, q, fenetre):
                self.requetes += 1
                return [o for o in self.offres if o["_ville"] == q["ville"]["nom"]]

        db = DB(":memory:")
        db.user_ou_nouveau(6, "Max")
        db.maj_user(6, invited=1, active=1, profile=p)
        li = [{**offre(title="Développeur web React", source_id=str(i), location=lieu, company=f"E{i}",
                       description="React et Node", contract="CDI",
                       key=cle_offre(f"E{i}", "Développeur web React", lieu)), "_ville": v}
              for i, (lieu, v) in enumerate([("Villeurbanne", "Lyon"), ("Mérignac", "Bordeaux"),
                                             ("Libourne", "Bordeaux")])]
        src = ParVille(li)
        t = Tournee(db, CFG, Secrets({}), linkedin=src, lieux=Geo())
        # même le premier envoi suit les jours : samedi rien, lundi seulement Lyon
        self.assertEqual(db.nouveaux(), [])
        t.collecter("2026-11-28", seulement_nouveaux=True)
        self.assertEqual(src.requetes, 0)
        t.collecter("2026-11-30")
        self.assertEqual(src.requetes, 1)
        lieux = sorted(db.offre(x["key"])["location"] for x in db.picks(6, "2026-11-30"))
        self.assertEqual(lieux, ["Villeurbanne"])
        # mardi rien, mercredi seulement Bordeaux
        t.collecter("2026-12-01")
        self.assertEqual(src.requetes, 1)
        self.assertEqual(db.picks(6, "2026-12-01"), [])
        t.collecter("2026-12-02")
        self.assertEqual(src.requetes, 2)
        lieux = sorted(db.offre(x["key"])["location"] for x in db.picks(6, "2026-12-02"))
        self.assertEqual(lieux, ["Mérignac"])  # Libourne : 30 km > 10 + 5

    def test_pourquoi_positif(self):
        self.assertEqual(positif("Le métier est bon mais le contrat n'est pas précisé."), "Le métier est bon.")
        self.assertEqual(positif("Médiation culturelle à Paris, cependant le salaire est bas"),
                         "Médiation culturelle à Paris.")
        self.assertEqual(positif("Bon mais loin"), "Bon mais loin")  # trop court : on garde tel quel
        self.assertEqual(positif("Médiation culturelle en CDI à Paris"), "Médiation culturelle en CDI à Paris")

    def test_seuil_par_ami(self):
        cfg = {"seuil": 60, "seuil_mots": 40, "seuils_amis": {"42": 50}}
        self.assertEqual(seuil_ami(cfg, 42, True), 50)
        self.assertEqual(seuil_ami(cfg, 42, False), 30)  # mots-clés décalés d'autant
        self.assertEqual(seuil_ami(cfg, 7, True), 60)
        self.assertEqual(seuil_ami(cfg, 7, False), 40)
        self.assertEqual(seuil_ami({"seuil": 60, "seuil_mots": 40}, 42, True), 60)

    def test_config_locale_fusionnee(self):
        import tempfile
        from app.config import charger_config
        with tempfile.TemporaryDirectory() as d:
            base = Path(d) / "config.json"
            base.write_text(json.dumps({"seuil": 60, "ia": {"local": {"modele": "m", "delai_s": 300}}}), encoding="utf-8")
            self.assertNotIn("seuils_amis", charger_config(base))  # pas de fichier local : config seule
            (Path(d) / "config.local.json").write_text(json.dumps(
                {"seuils_amis": {"42": 50}, "ia": {"local": {"url": "http://x:1"}}}), encoding="utf-8")
            cfg = charger_config(base)
        self.assertEqual(cfg["seuils_amis"], {"42": 50})
        self.assertEqual(cfg["ia"]["local"], {"modele": "m", "delai_s": 300, "url": "http://x:1"})  # fusion profonde
        self.assertEqual(cfg["seuil"], 60)

    def test_message_echappe(self):
        u = {"first_name": "<Léa>"}
        txt = message(u, [{**offre(title="Dev <script>", contract="CDI", salary="45 k€"), "why": "a & b"}])
        self.assertIn("&lt;Léa&gt;", txt)
        self.assertIn("&lt;script&gt;", txt)
        self.assertIn("a &amp; b", txt)


if __name__ == "__main__":
    unittest.main()


class Solo(unittest.TestCase):
    def test_teletravail_sans_filtre_de_distance(self):
        from app.texte import lieu_teletravail

        class Loin:
            def distance(self, lieu, insee):
                return 400
        t = Tournee(DB(":memory:"), CFG, Secrets({}), lieux=Loin())
        p = {"metier": "Développeur web", "ville": {"nom": "Paris", "insee": "75056"}, "rayon": 30}
        o1 = {"location": lieu_teletravail("Lyon")}
        o2 = {"location": "Lyon"}
        t.distances([o1, o2], p)
        self.assertIsNone(o1["km"])
        self.assertEqual(o2["km"], 400)
        self.assertEqual(o1["location"], "Télétravail complet · Lyon")

    def test_niveau_junior_confirme(self):
        p = {"metier": "Développeur web", "niveau": "junior_confirme"}
        self.assertEqual(ecart_niveau({"title": "Développeur web junior"}, p), 0)
        self.assertEqual(ecart_niveau({"title": "Développeur web"}, p), 0)
        self.assertGreater(ecart_niveau({"title": "Développeur web senior"}, p), 0)
        self.assertGreater(ecart_niveau({"title": "Développeur web", "description": "8 ans d'expérience minimum"}, p), 0)
        self.assertGreater(ecart_niveau({"title": "Développeur web", "description": "vous avez 7 années d'expérience minimum"}, p), 0)

    def test_page_notion(self):
        from app.notion import page_offre
        o = {"title": "Développeur React", "company": "Acme", "location": "Paris", "contract": "CDI",
             "salary": "45 - 50 k€", "url": "https://exemple.fr/o/1", "why": "React et TypeScript", "score": 82,
             "description": "Paragraphe 1\n\n" + "x" * 5000}
        page = page_offre(o, "base123", "À postuler", "LinkedIn")
        props = page["properties"]
        self.assertEqual(page["parent"], {"database_id": "base123"})
        self.assertEqual(props["Poste"]["title"][0]["text"]["content"], "Développeur React")
        self.assertEqual(props["Statut"], {"status": {"name": "À postuler"}})
        self.assertEqual(props["Lien de l'offre"], {"url": "https://exemple.fr/o/1"})
        titres = [b["heading_2"]["rich_text"][0]["text"]["content"] for b in page["children"] if b["type"] == "heading_2"]
        self.assertEqual(titres, ["Récap de l'offre", "Description", "Question à poser", "Question que je peux recevoir"])
        for b in page["children"]:
            for rt in b[b["type"]]["rich_text"]:
                self.assertLessEqual(len(rt["text"]["content"]), 2000)

    def test_envoi_notion(self):
        db = DB(":memory:")
        db.user_ou_nouveau(1, "Moi")
        db.maj_user(1, invited=1, active=1, profile={"metier": "Développeur web"})
        for k, url in (("a", "https://exemple.fr/a"), ("b", "https://exemple.fr/b")):
            db.enregistrer_offre({"key": k, "source": "linkedin", "source_id": k, "title": "Dev " + k, "url": url}, "s")
        db.poser_picks(1, "2026-12-14", [{"key": "a", "score": 80, "why": "ok"}, {"key": "b", "score": 70, "why": "ok"}])

        class FauxNotion:
            def __init__(self):
                self.creees = []
            def existe(self, url):
                return url.endswith("/b")
            def creer(self, o, source):
                self.creees.append((o["title"], source))
        n = FauxNotion()
        Tournee(db, CFG, Secrets({}), lieux=None).envoyer_notion(n, "2026-12-14")
        self.assertEqual(n.creees, [("Dev a", "LinkedIn")])
        self.assertTrue(db.deja_envoyee(1, "a") and db.deja_envoyee(1, "b"))
        self.assertEqual(db.get("envoi:jour"), "2026-12-14")

    def test_profil_solo(self):
        import tempfile
        from app.solo import charger_profil
        chemin = Path(tempfile.mkdtemp()) / "profil.json"
        chemin.write_text((RACINE / "config" / "profil.exemple.json").read_text(encoding="utf-8"), encoding="utf-8")
        p = charger_profil(chemin, geo=lambda nom: [{"nom": nom, "insee": "75056", "cp": "75001", "dep": "75"}])
        self.assertEqual(p["ville"]["insee"], "75056")
        self.assertNotIn("_commentaire", p)
        self.assertTrue(p["teletravail"])
        from app.score import _profil_texte
        self.assertIn("Parcours et attentes : ", _profil_texte(p))

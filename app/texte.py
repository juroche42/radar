"""Outils de texte : normalisation, clé de dédoublonnage, contrat, salaire, HTML."""
import html
import re
import unicodedata

CONTRATS = {
    "CDI": "CDI",
    "CDD": "CDD",
    "ALT": "Alternance",
    "STAGE": "Stage",
    "FREELANCE": "Freelance",
    "INTERIM": "Intérim",
}

NIVEAUX = {
    "debutant": "Débutant (0-2 ans)",
    "confirme": "Confirmé (3-5 ans)",
    "senior": "Senior (6 ans et +)",
    "junior_confirme": "Junior à confirmé (0-5 ans)",
}
ANGLAIS = {
    "aucun": "Pas d'anglais",
    "scolaire": "Scolaire",
    "courant": "Courant",
    "bilingue": "Bilingue",
}
# Autres langues que l'anglais : nom affiché -> façons de l'écrire (sans accents, minuscules), FR et EN
LANGUES = {
    "espagnol": ("espagnol", "spanish", "castillan", "espanol"),
    "allemand": ("allemand", "german", "deutsch"),
    "italien": ("italien", "italian", "italiano"),
    "portugais": ("portugais", "portuguese", "portugues"),
    "néerlandais": ("neerlandais", "dutch", "flamand", "hollandais"),
    "arabe": ("arabe", "arabic"),
    "chinois": ("chinois", "mandarin", "chinese"),
    "japonais": ("japonais", "japanese"),
    "russe": ("russe", "russian"),
    "polonais": ("polonais", "polish"),
    "turc": ("turc", "turkish"),
    "roumain": ("roumain", "romanian"),
    "ukrainien": ("ukrainien", "ukrainian"),
    "coréen": ("coreen", "korean"),
    "hébreu": ("hebreu", "hebrew"),
    "suédois": ("suedois", "swedish"),
    "danois": ("danois", "danish"),
    "norvégien": ("norvegien", "norwegian"),
    "grec": ("grec", "greek"),
    "hindi": ("hindi",),
    "vietnamien": ("vietnamien", "vietnamese"),
    "créole": ("creole",),
    "breton": ("breton",),
    "basque": ("basque",),
    "catalan": ("catalan",),
    "corse": ("corse",),
    "langue des signes": ("langue des signes", "lsf"),
}
_MOTS_NIVEAU = [  # (niveau, mots qui l'annoncent) ; « courant » par défaut
    ("bilingue", ("bilingue", "natif", "native", "maternelle", "c2", "parfait", "parfaitement")),
    ("scolaire", ("scolaire", "notions", "notion", "debutant", "debutante", "basique", "bases", "base", "un peu",
                  "a1", "a2", "b1", "moyen", "petit")),
    ("courant", ("courant", "bon", "bien", "professionnel", "pro", "b2", "c1", "fluent", "couramment", "operationnel")),
]


def lire_langues(texte: str):
    """« Espagnol courant, allemand (notions) » -> ({"espagnol": "courant", "allemand": "scolaire"}, [non reconnus])."""
    trouvees, inconnues = {}, []
    for morceau in re.split(r"[,;/\n]+|\bet\b", texte or ""):
        n = norm(morceau)
        if not n:
            continue
        langue = next((nom for nom, formes in LANGUES.items()
                       if any(re.search(rf"\b{re.escape(f)}\b", n) for f in formes)), None)
        if not langue:
            if not re.search(r"\b(anglais|english|francais|french)\b", n):  # déjà demandées à part
                inconnues.append(morceau.strip())
            continue
        niveau = next((niv for niv, mots_n in _MOTS_NIVEAU
                       if any(re.search(rf"\b{re.escape(m)}\b", n) for m in mots_n)), "courant")
        trouvees[langue] = niveau
    return trouvees, inconnues


def texte_langues(langues: dict) -> str:
    return ", ".join(f"{l} {n}" for l, n in (langues or {}).items())


FREQUENCES = {  # envois par semaine -> jours (0 = lundi), texte
    5: ([0, 1, 2, 3, 4], "Tous les jours de semaine"),
    3: ([0, 2, 4], "Lundi, mercredi et vendredi"),
    2: ([0, 3], "Lundi et jeudi"),
    1: ([0], "Le lundi"),
}


def frequence(p: dict) -> int:
    f = p.get("frequence")
    return f if f in FREQUENCES else 5


AUTRES_MAX = 5  # intitulés en plus du métier (chacun coûte une recherche France Travail)

MOTS_VIDES = {"de", "du", "des", "la", "le", "les", "et", "en", "a", "au", "aux", "un", "une", "pour", "d", "l",
              "h", "f", "hf", "fh", "x", "cdi", "cdd", "the", "and", "of"}


def sans_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s or "") if unicodedata.category(c) != "Mn")


def norm(s: str) -> str:
    s = sans_accents(s or "").lower()
    s = re.sub(r"\((?:h|f|x)\s*/\s*(?:h|f|x)(?:\s*/\s*(?:h|f|x))?\)", " ", s)
    s = re.sub(r"\b(?:h|f)\s*/\s*(?:h|f)\b", " ", s)
    s = re.sub(r"[^a-z0-9+#]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def mots(s: str) -> list:
    return [m for m in norm(s).split() if m not in MOTS_VIDES and len(m) > 1]


def ville_courte(lieu: str) -> str:
    """« 69 - Lyon 3e », « Lyon, Auvergne-Rhône-Alpes, France » -> « lyon »."""
    s = re.sub(r"^\s*\d{2,3}\s*-\s*", "", lieu or "")
    s = s.split(",")[0]
    s = norm(s)
    s = re.sub(r"\b\d+(?:er|e|eme)?\b", " ", s)
    s = re.sub(r"\barrondissement\b", " ", s)
    parts = s.split()
    return parts[0] if parts else ""


def cle_offre(entreprise: str, titre: str, lieu: str) -> str:
    ent = re.sub(r"\b(sas|sasu|sa|sarl|group|groupe|france)\b", " ", norm(entreprise))
    ent = re.sub(r"\s+", " ", ent).strip()
    return f"{ent}|{' '.join(mots(titre))}|{ville_courte(lieu)}"


# mots du titre qui changent d'un site à l'autre pour la même annonce (contrat, « confirmé·e », etc.)
_MOTS_VARIABLES = {"cdi", "cdd", "stage", "alternance", "interim", "freelance", "temps", "plein", "partiel",
                   "poste", "offre", "emploi", "se", "euse", "ice", "eur", "rice", "hf", "fh"}


def _mots_titre(cle: str) -> set:
    ent, titre, ville = (cle.split("|") + ["", "", ""])[:3]
    return {m for m in titre.split() if m not in _MOTS_VARIABLES and m != ville}


def meme_annonce(cle_a: str, cle_b: str) -> bool:
    """Deux clés d'offre (entreprise|titre|ville) qui désignent sans doute la même annonce,
    publiée sur deux sites avec un titre un peu différent (« – Lyon – CDI » en plus, etc.)."""
    if cle_a == cle_b:
        return True
    ea, _, va = (cle_a.split("|") + ["", "", ""])[:3]
    eb, _, vb = (cle_b.split("|") + ["", "", ""])[:3]
    if va != vb:
        return False
    anonyme = {"", "entreprise non precisee"}
    if ea != eb and ea not in anonyme and eb not in anonyme:
        return False
    a, b = _mots_titre(cle_a), _mots_titre(cle_b)
    if not a or not b:
        return False
    commun = len(a & b) / len(a | b)
    # entreprise cachée d'un côté : on exige des titres quasi identiques
    return commun >= (0.9 if ea != eb else 0.7)


_DETECT = [
    ("ALT", r"\b(alternance|alternant|alternante|apprenti|apprentie|apprentissage|contrat pro(?:fessionnalisation)?|work[- ]study)\b"),
    ("STAGE", r"\b(stage|stagiaire|internship|intern)\b"),
    ("FREELANCE", r"\b(freelance|free-lance|independant|portage salarial)\b"),
    ("INTERIM", r"\b(interim|interimaire)\b"),
    ("CDD", r"\bcdd\b"),
    ("CDI", r"\bcdi\b"),
]


def detecter_contrat(*textes) -> str:
    t = sans_accents(" ".join(x or "" for x in textes)).lower()
    for code, motif in _DETECT:
        if re.search(motif, t):
            return code
    return ""


def salaire_max_k(s: str):
    """Plus grand montant annuel en k€ trouvé dans un libellé de salaire, sinon None."""
    if not s:
        return None
    t = sans_accents(s).lower().replace("\u202f", " ").replace("\xa0", " ")
    mensuel = bool(re.search(r"mensuel|/\s*mois|par mois", t)) and "annuel" not in t
    horaire = bool(re.search(r"horaire|/\s*h\b|de l'heure", t))
    valeurs = []
    for m in re.finditer(r"(\d{1,3}(?:[ .]\d{3})+|\d+(?:[.,]\d+)?)\s*(k)?", t):
        brut = m.group(1).replace(" ", "")
        if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", brut):
            brut = brut.replace(".", "")
        try:
            v = float(brut.replace(",", "."))
        except ValueError:
            continue
        if m.group(2):
            v *= 1000
        valeurs.append(v)
    if not valeurs:
        return None
    v = max(valeurs)
    if horaire and v < 500:
        v = v * 1607
    elif mensuel or v < 12000 and v > 900:
        v = v * 12
    if v < 5000:
        return None
    return round(v / 1000)


def echapper(s: str) -> str:
    return html.escape(s or "", quote=False)


def html_vers_texte(s: str) -> str:
    s = re.sub(r"(?i)<br\s*/?>|</p>|</li>|</div>|</h\d>", "\n", s or "")
    s = re.sub(r"(?i)<li[^>]*>", "• ", s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    s = re.sub(r"\n\s*\n+", "\n", s)
    return s.strip()


LIEUX_MAX = 4  # villes en plus de la principale : 5 villes = 5 jours (lundi-vendredi), une ville par jour


def lieux_ami(p: dict) -> list:
    """[(ville, rayon)] : la ville principale du profil d'abord, puis les autres villes choisies."""
    out = []
    if p.get("ville"):
        out.append((p["ville"], int(p.get("rayon") or 20)))
    for l in list(p.get("lieux") or [])[:LIEUX_MAX]:
        if l.get("ville"):
            out.append((l["ville"], int(l.get("rayon") or 20)))
    return out


TELETRAVAIL = "Télétravail complet"


def lieu_teletravail(lieu: str) -> str:
    """« Télétravail complet · Lyon » : marque une offre trouvée par la recherche en télétravail complet
    (le filtre de distance la laisse passer)."""
    lieu = (lieu or "").strip()
    return f"{TELETRAVAIL} · {lieu}" if lieu else TELETRAVAIL


def est_teletravail(o: dict) -> bool:
    return (o.get("location") or "").startswith(TELETRAVAIL)


def texte_lieux(p: dict) -> str:
    """« Paris (10 km), Lyon (20 km) »."""
    return ", ".join(f"{v.get('nom')} ({r} km)" for v, r in lieux_ami(p))


JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi"]  # jours d'envoi possibles (0 = lundi)
ORDRE_JOURS = [0, 2, 4, 1, 3]  # jours proposés par défaut : bien espacés


def jours_lieux(p: dict) -> list:
    """[(ville, rayon, jour)] : avec plusieurs villes, chaque ville a son jour de recherche (un jour différent
    par ville). Un jour manquant prend le premier jour libre (lundi, mercredi, vendredi…)."""
    lieux = lieux_ami(p)
    voulus = [p.get("jour")] + [l.get("jour") for l in list(p.get("lieux") or [])[:LIEUX_MAX] if l.get("ville")]
    pris, out = set(), []
    for (v, r), j in zip(lieux, voulus):
        if not (isinstance(j, int) and 0 <= j < len(JOURS)) or j in pris:
            j = next(x for x in ORDRE_JOURS if x not in pris)
        pris.add(j)
        out.append((v, r, j))
    return out


def plusieurs_villes(p: dict) -> bool:
    return len(lieux_ami(p)) > 1


def jours_ami(p: dict) -> list:
    """Jours d'envoi : ceux des villes s'il y en a plusieurs, sinon le rythme choisi."""
    if plusieurs_villes(p):
        return sorted(j for _, _, j in jours_lieux(p))
    return FREQUENCES[frequence(p)][0]


def texte_rythme(p: dict) -> str:
    """« Paris le lundi, Bordeaux le mercredi » ou « Lundi, mercredi et vendredi »."""
    if plusieurs_villes(p):
        return ", ".join(f"{v.get('nom')} le {JOURS[j]}" for v, _, j in sorted(jours_lieux(p), key=lambda x: x[2]))
    return FREQUENCES[frequence(p)][1]


def intitules(p: dict) -> list:
    """Métier + autres intitulés du profil, sans doublon, métier en premier."""
    out, vus = [], set()
    for t in [p.get("metier")] + list(p.get("autres") or [])[:AUTRES_MAX]:
        n = norm(t or "")
        if n and n not in vus:
            vus.add(n)
            out.append((t or "").strip())
    return out


# mots trop généraux pour dire qu'un titre parle du même métier
_GENERAUX = {"responsable", "chef", "cheffe", "charge", "chargee", "assistant", "assistante", "adjoint", "adjointe",
             "agent", "directeur", "directrice", "mission", "poste", "service", "stage", "stagiaire"}


def _racines(s: str) -> set:
    return {m[:6] for m in mots(s) if m not in _GENERAUX and len(m) > 2}


def titre_proche(titre: str, metier: str) -> bool:
    """Pour les sites dont la recherche est très large (Choisir le service public, Station F : « visuel
    merchandising » y remonte des infirmiers ou des développeurs) : le titre partage au moins un mot utile
    avec l'intitulé cherché (« culturel » / « culturelle »)."""
    r = _racines(metier)
    return not r or bool(r & _racines(titre))


# mots (début de mot, sans accents) qui signalent un métier de la culture : les sites spécialisés
# (Profilculture, Emploi Culture Grand Est) ne sont interrogés que pour ces profils
_CULTURE = re.compile(r"\b(cultur|artist|artistiq|spectacle|theatr|muse[eu]|museal|patrimoin|exposition|galerie|"
                      r"festival|cinema|audiovisuel|regisseu|regie|scenograph|danse|musique|musical|orchestr|opera|"
                      r"cirque|edition|editori|librair|bibliothe|mediathe|archiv|conservat|billetteri|booking|"
                      r"tournee|publics|plasticien|comedien|photographe|illustrat)")


def profil_culture(p: dict) -> bool:
    """Un intitulé ou un mot-clé du profil relève de la culture (« Médiateur culturel », « régisseur »…)."""
    textes = intitules(p) + list(p.get("autres") or []) + list(p.get("mots") or [])
    return any(_CULTURE.search(norm(t)) for t in textes if isinstance(t, str))


def reponse_negative(s: str) -> bool:
    """« non », « normalement non », « aucun », « rien »… : l'ami n'a rien à ajouter."""
    n = norm(s or "").strip(" .!")
    return bool(re.fullmatch(r"((normalement|pas vraiment|je crois|je pense|bah|euh|ben)\s*)*"
                             r"(non|nan|aucun|aucune|rien|pas d autres?|non merci|nope|-)(\s*merci)?", n))


def repartir_metiers(texte: str, autres=None) -> tuple:
    """« A, B; C » -> (« A », [B, C] + anciens autres noms), sans doublon, AUTRES_MAX au plus."""
    morceaux = [m.strip(" .") for m in re.split(r"[,;\n]+", texte or "")]
    morceaux = [m[:80] for m in morceaux if len(m.strip()) >= 2]
    if not morceaux:
        return (texte or "").strip()[:80], list(autres or [])
    metier, suite, vus = morceaux[0], [], {norm(morceaux[0])}
    for t in morceaux[1:] + [a for a in (autres or []) if not reponse_negative(a)]:
        if norm(t) not in vus:
            vus.add(norm(t))
            suite.append(t)
    return metier, suite[:AUTRES_MAX]


def liste_mots(s: str) -> list:
    out = []
    for p in re.split(r"[,;\n]+", s or ""):
        p = p.strip()
        if p and p not in out:
            out.append(p[:40])
    return out[:15]

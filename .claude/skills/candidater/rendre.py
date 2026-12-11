#!/usr/bin/env python3
"""Outils de la commande /candidater (bibliothèque standard + Chrome + poppler).

  rendre.py pdf <entree.html> <sortie.pdf>          HTML → PDF A4 avec Chrome headless, puis contrôles ATS
  rendre.py couverture <cv.pdf> "React,Node.js,AWS"   mots-clés de l'offre présents / absents dans le texte extrait
  rendre.py envoyer <upload_url> <fichier> '<json des en-têtes>'   envoi d'un fichier vers une URL d'upload Notion

Contrôles de « pdf » (code de sortie 1 si l'un échoue) : une seule page, aucun {{…}} oublié,
polices embarquées en TrueType (pas de Type 3), texte extractible qui contient le nom.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path

CHROME = os.environ.get("CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
NOM = os.environ.get("CANDIDAT_NOM", "Roche")


def _exige(outil):
    if not shutil.which(outil):
        sys.exit(f"{outil} introuvable (brew install poppler)")


def texte_pdf(pdf: str) -> str:
    _exige("pdftotext")
    return subprocess.run(["pdftotext", "-layout", pdf, "-"], capture_output=True, text=True, check=True).stdout


def rendre(entree: str, sortie: str) -> int:
    entree, sortie = Path(entree).resolve(), Path(sortie).resolve()
    html = entree.read_text(encoding="utf-8")
    problemes = []
    restes = re.findall(r"\{\{[^}]*\}\}", html)
    if restes:
        problemes.append(f"champs non remplis : {', '.join(sorted(set(restes)))}")
    if not Path(CHROME).exists():
        sys.exit(f"Chrome introuvable : {CHROME} (variable CHROME pour un autre chemin)")
    with tempfile.TemporaryDirectory() as profil:
        r = subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                            "--virtual-time-budget=5000", f"--user-data-dir={profil}",
                            f"--print-to-pdf={sortie}", entree.as_uri()], capture_output=True, text=True, timeout=120)
    if not sortie.exists():
        sys.exit(f"Chrome n'a pas produit de PDF : {r.stderr[-500:]}")

    _exige("pdfinfo")
    info = subprocess.run(["pdfinfo", str(sortie)], capture_output=True, text=True).stdout
    pages = int(re.search(r"Pages:\s+(\d+)", info).group(1))
    if pages != 1:
        problemes.append(f"{pages} pages au lieu d'une : raccourcir le texte")
    polices = subprocess.run(["pdffonts", str(sortie)], capture_output=True, text=True).stdout.splitlines()[2:]
    if not polices:
        problemes.append("aucune police : le PDF est une image")
    if any("Type 3" in l for l in polices):
        problemes.append("police Type 3 (mal lue par certains ATS) : vérifier les @font-face vers polices/")
    if any(len(l.split()) >= 5 and l.split()[-5] == "no" for l in polices):  # colonne « emb »
        problemes.append("police non embarquée")
    texte = texte_pdf(str(sortie))
    if NOM.lower() not in texte.lower():
        problemes.append("le nom n'apparaît pas dans le texte extrait")

    print(f"{sortie.name} : {pages} page(s), {len(texte.split())} mots extraits")
    for p in problemes:
        print("PROBLÈME :", p)
    return 1 if problemes else 0


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    return "".join(c for c in s if not unicodedata.combining(c))


def couverture(pdf: str, mots: str) -> int:
    texte = _norm(texte_pdf(pdf))
    texte = re.sub(r"\s+", " ", texte)
    presents, absents = [], []
    for m in [x.strip() for x in mots.split(",") if x.strip()]:
        motif = r"(?<![\w])" + re.escape(_norm(m)) + r"(?![\w])"
        (presents if re.search(motif, texte) else absents).append(m)
    total = len(presents) + len(absents)
    print(f"Couverture : {len(presents)}/{total}")
    print("Présents :", ", ".join(presents) or "—")
    print("Absents  :", ", ".join(absents) or "—")
    return 0


def envoyer(url: str, fichier: str, entetes: str) -> int:
    """POST multipart du fichier (champ « file ») avec les en-têtes donnés par notion-create-file-upload."""
    h = json.loads(entetes) if entetes else {}
    cmd = ["curl", "-sS", "-X", "POST", url, "-F", f"file=@{fichier};type=application/pdf"]
    for k, v in h.items():
        if k.lower() != "content-type":  # curl pose lui-même le boundary multipart
            cmd += ["-H", f"{k}: {v}"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    print(r.stdout[:800] or r.stderr[:800])
    try:
        return 0 if json.loads(r.stdout).get("status") == "uploaded" else 1
    except ValueError:
        return 1


if __name__ == "__main__":
    a = sys.argv[1:]
    if len(a) == 3 and a[0] == "pdf":
        sys.exit(rendre(a[1], a[2]))
    if len(a) == 3 and a[0] == "couverture":
        sys.exit(couverture(a[1], a[2]))
    if len(a) in (3, 4) and a[0] == "envoyer":
        sys.exit(envoyer(a[1], a[2], a[3] if len(a) == 4 else ""))
    sys.exit(__doc__)

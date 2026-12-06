"""Démo « Écrin de Nuances » : jeu de données fictif, rapprochement calculé, conversation sans LLM.

Rien ici ne touche au réseau, au courrier ni au magasin réel de l'application.
Bibliothèque standard seulement. Tout ce qui est fictif porte la marque « [DEMO] ».

Vrai (public) : nom du salon, adresse, horaires, carte de prestations et tarifs.
Fictif : clientes, tickets, factures, banque, fournisseurs, stocks, immobilisations,
provisions, brouillons, agenda. Pas de vrai SIRET ni IBAN, pas de numéro de téléphone du salon.

Le générateur est déterministe : même ancre de date, même résultat. L'ancre est
injectable (par défaut : aujourd'hui). Les montants internes sont en centimes (entiers) ;
les sections JSON (`DemoLaura.section`) les convertissent en euros.
"""
from __future__ import annotations

import csv
import io
import math
import random
import re
import sqlite3
import time
import unicodedata
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path

MARQUE = "[DEMO]"
SEED = 20261205
DUREE_DEMO_S = 2 * 3600
TVA_TAUX = 20  # en %, hypothèse (régime à confirmer : question 1 du cadrage)
TAUX_URSSAF_DEMO = 0.22  # HYPOTHÈSE de démonstration, à confirmer avec le comptable
SEUIL_CHARGE_HT_CTS = 50000  # achat en dessous : charge, à confirmer par le comptable
SEUIL_TRESO_CTS = 150000
REGLES_BANQUE = [("RETRAIT DAB", "prelevement_exploitant"), ("APPORT EXPLOITANTE", "apport_exploitant"),
                 ("FRAIS TENUE DE COMPTE", "frais_bancaires"), ("COMMISSION TPE", "frais_bancaires")]
JOURS_PERIODE = 91
FERMES = {(1, 11), (11, 11)}
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
        "septembre", "octobre", "novembre", "décembre"]

ENTREPRISE = {
    "marque_demo": MARQUE,
    "nom": "Écrin de Nuances",
    "adresse": "41 rue de la Corderie, 16000 Angoulême",
    "exploitante": "Laura Godet",
    "forme": "EI (entreprise individuelle)",
    "ape": "96.02A",
    "positionnement": "Salon mixte, spécialiste des boucles. Keune (femme), American Crew (homme). Planity.",
    "horaires": "mar–jeu 9h–18h30, ven 8h30–18h30, sam 8h30–16h30. Fermé dimanche et lundi, le 01/11 et le 11/11.",
    "siret": "123 456 789 00010",  # inventé, invalide (contrôle de Luhn en échec)
    "iban": "FR00 0000 0000 0000 0000 0000 000",  # inventé, invalide
    "regime_hypothese": "EI au réel simplifié, TVA 20 % (HYPOTHÈSE : régime à confirmer, question 1 du cadrage)",
    "avertissement": "MODE DÉMO : données fictives [DEMO]. Rien n'est envoyé.",
}

ECRANS = {
    "banque": "#demo/banque", "rapprochement": "#demo/rapprochement", "ventes": "#demo/ventes",
    "stocks": "#demo/stocks", "immobilisations": "#demo/immobilisations",
    "provisions": "#demo/provisions", "relances": "#demo/relances", "brouillons": "#demo/brouillons",
    "agenda": "#demo/agenda", "briefing": "#demo/briefing", "journal": "#demo/journal",
    "exports": "#demo/exports", "fournisseurs": "#demo/fournisseurs",
}

# --------------------------------------------------------------------------- utilitaires


def _nrm(texte: str) -> str:
    s = unicodedata.normalize("NFKD", str(texte))
    s = "".join(c for c in s if not unicodedata.combining(c))
    return s.upper()


def _tokens(texte: str) -> set[str]:
    return {t for t in re.split(r"[^A-Z0-9]+", _nrm(texte)) if len(t) >= 2 and t != "DEMO"}


def _eur(cts: int) -> float:
    return round(cts / 100, 2)


def fmt_eur(cts: int) -> str:
    signe = "-" if cts < 0 else ""
    v = abs(int(cts))
    entier, dec = divmod(v, 100)
    return f"{signe}{entier:,}".replace(",", " ") + f",{dec:02d} €"


def _ht_tva(ttc: int, taux: int = TVA_TAUX) -> tuple[int, int]:
    ht = round(ttc * 100 / (100 + taux))
    return ht, ttc - ht


def _ttc_depuis_ht(ht: int, taux: int = TVA_TAUX) -> tuple[int, int]:
    tva = round(ht * taux / 100)
    return ht + tva, tva


def est_ouvert(d: date) -> bool:
    return d.weekday() in (1, 2, 3, 4, 5) and (d.day, d.month) not in FERMES


def horaires(d: date) -> tuple[int, int]:
    """Ouverture et fermeture en minutes depuis minuit."""
    wd = d.weekday()
    if wd == 5:
        return 8 * 60 + 30, 16 * 60 + 30
    if wd == 4:
        return 8 * 60 + 30, 18 * 60 + 30
    return 9 * 60, 18 * 60 + 30


def _hhmm(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"


def _jours(debut: date, fin: date):
    d = debut
    while d <= fin:
        yield d
        d += timedelta(days=1)


def _prochain_ouvert(d: date) -> date:
    while not est_ouvert(d):
        d += timedelta(days=1)
    return d


def _lundi(d: date) -> date:
    return d - timedelta(days=d.weekday())


def _mois_lisible(cle: str) -> str:
    """« 2026-11 » -> « novembre 2026 » (texte lu par la cliente, jamais de clé technique)."""
    return f"{MOIS[int(cle[-2:]) - 1]} {cle[:4]}"


def _mois_cle(d: date) -> str:
    return f"{d.year}-{d.month:02d}"


def _mk(**kw):
    kw["marque_demo"] = MARQUE
    return kw


def _arrondi_pack(q: int, pack: int) -> int:
    return int(math.ceil(q / pack) * pack)


# --------------------------------------------------------------------------- catalogue (tarifs publics)

# code, libellé, famille, prix TTC en centimes, durée en minutes
PRESTATIONS = [
    ("COACH50", "Coaching & conseils personnalisés (30 min)", "coaching", 5000, 30),
    ("CT47", "Shampoing Coupe Brushing, cheveux très courts", "coupe_brush", 4700, 75),
    ("CT54", "Shampoing Soin Coupe Brushing, cheveux très courts", "coupe_brush_soin", 5400, 90),
    ("CM53", "Shampoing Coupe Brushing, cheveux mi-longs", "coupe_brush", 5300, 80),
    ("CM60", "Shampoing Soin Coupe Brushing, cheveux mi-longs", "coupe_brush_soin", 6000, 95),
    ("SB90", "Coupe Sublime Boucles", "boucles", 9000, 105),
    ("SB120", "Coupe Sublime Boucles & soin profond", "boucles_soin", 12000, 120),
    ("SB65", "Coupe Sublime Boucles, moins de 18 ans", "boucles", 6500, 90),
    ("SB60", "Coupe Sublime Boucles, moins de 12 ans", "boucles", 6000, 75),
    ("BR27", "Shampoing Brushing, cheveux très courts", "brushing", 2700, 40),
    ("BR35", "Shampoing Soin Brushing, cheveux très courts", "brushing_soin", 3500, 45),
    ("BR32", "Shampoing Brushing, cheveux mi-longs", "brushing", 3200, 45),
    ("BR40", "Shampoing Soin Brushing, cheveux mi-longs", "brushing_soin", 4000, 50),
    ("BR37", "Shampoing Brushing, cheveux longs", "brushing", 3700, 55),
    ("ENFF50", "Shampoing Coupe Coiffage, fille moins de 12 ans", "enfant", 5000, 50),
    ("ENFG25", "Shampoing Coupe Coiffage, garçon moins de 12 ans", "enfant", 2500, 30),
    ("H28", "Homme : shampoing coupe coiffage", "homme", 2800, 30),
    ("H35", "Homme : shampoing coupe coiffage + massage crânien", "homme", 3500, 40),
    ("H45", "Homme : shampoing coupe cheveux longs", "homme_long", 4500, 45),
    ("H80", "Homme : shampoing coupe défrisage, cheveux courts", "homme_long", 8000, 120),
    ("H120", "Homme : shampoing coupe wavy, cheveux courts", "homme_long", 12000, 150),
    ("COL79", "Couleur racine, soin, coupe, brushing, très courts", "couleur", 7900, 125),
    ("COL89", "Couleur racine, soin, coupe, brushing, mi-longs", "couleur", 8900, 135),
    ("COL99", "Couleur racine, soin, coupe, brushing, longs", "couleur", 9900, 145),
    ("COL65", "Couleur racine, soin, brushing, très courts", "couleur", 6500, 95),
    ("COL74", "Couleur racine, soin, brushing, mi-longs", "couleur", 7400, 105),
    ("BAL170", "Balayage / mèches / ombré + patine + soin coupe brushing, très courts (dès)", "balayage", 17000, 180),
    ("BAL190", "Balayage / mèches / ombré + patine + soin coupe brushing, mi-longs (dès)", "balayage", 19000, 195),
    ("BAL210", "Balayage / mèches / ombré + patine + soin coupe brushing, longs (dès)", "balayage", 21000, 210),
    ("BAL230", "Balayage / mèches / ombré + patine + soin coupe brushing, très longs (dès)", "balayage", 23000, 225),
    ("BALDOSE10", "Dose supplémentaire balayage (dès)", "supplement_balayage", 1000, 1),
    ("PATC120", "Patine, coupe, soin, brushing, cheveux courts", "patine", 12000, 90),
    ("PAT100", "Patine, soin, brushing, cheveux courts", "patine", 10000, 70),
    ("PAT120", "Patine, soin, brushing, mi-longs", "patine", 12000, 80),
    ("PAT130", "Patine, soin, brushing, longs", "patine", 13000, 90),
    ("PAT140", "Patine, soin, brushing, très longs", "patine", 14000, 95),
    ("BOT110", "Soin botox brésilien, cheveux courts", "botox", 11000, 120),
    ("BOT130", "Soin botox brésilien, mi-longs", "botox", 13000, 135),
    ("BOT150", "Soin botox brésilien, longs", "botox", 15000, 150),
    ("LIS200", "Lissage brésilien haute nutrition, cheveux courts", "lissage", 20000, 180),
    ("LIS250", "Lissage brésilien haute nutrition, mi-longs", "lissage", 25000, 210),
    ("HYD50", "Soin Hydraplex, booster d'hydratation", "hydraplex", 5000, 20),
]
_PREST = {p[0]: p for p in PRESTATIONS}

SEGMENTS = {
    "f_boucles": {"SB90": 30, "SB120": 16, "CT47": 3, "CM53": 4, "CT54": 2, "CM60": 3, "BR32": 5, "COL65": 2,
                  "COL74": 4, "COL89": 3, "BAL190": 4, "BAL210": 3, "PAT120": 2, "BOT130": 2, "LIS250": 1,
                  "COACH50": 1},
    "f_lisse": {"CT47": 10, "CM53": 14, "CT54": 6, "CM60": 8, "BR27": 5, "BR32": 6, "BR37": 5, "COL79": 6,
                "COL89": 7, "COL99": 4, "BAL170": 3, "BAL190": 5, "BAL210": 3, "PAT100": 2, "PAT120": 3,
                "BOT110": 2, "LIS200": 1},
    "h": {"H28": 48, "H35": 30, "H45": 12, "H80": 3, "H120": 2},
    "e12f": {"ENFF50": 60, "SB60": 40},
    "e12g": {"ENFG25": 100},
    "e18": {"SB65": 70, "CT47": 30},
}
POOL_SEGMENTS = [("f_boucles", 40), ("f_lisse", 28), ("h", 20), ("e12f", 4), ("e12g", 5), ("e18", 3)]
PRENOMS = {
    "f": ["Aélis", "Maëlwenn", "Ysaline", "Théodora", "Oriane", "Solenn", "Nahia", "Calista", "Iseult",
          "Perrine", "Anouk", "Liséa", "Garance", "Séverine", "Ondine", "Clothilde", "Mélusine", "Alizée",
          "Roxane", "Tiphaine", "Eloïse", "Aurélise", "Nolwenn", "Faustine", "Bérénice", "Océane",
          "Salomé", "Yaëlle", "Domitille", "Armelle", "Léocadie", "Capucine", "Priscille", "Gwenaëlle",
          "Mathilde", "Jocelyne", "Rosalie", "Véroniane", "Zélie", "Hortense"],
    "h": ["Elouan", "Idriss", "Calixte", "Baptiste", "Maxence", "Anselme", "Corentin", "Lazare",
          "Evrard", "Thaddée", "Gaspard", "Octave", "Aymeric", "Quentin", "Lysandre", "Mathis",
          "Valentin", "Amaury", "Soren", "Tancrède"],
    "e": ["Lilou", "Maïwenn", "Tom", "Noé", "Ambre", "Jules", "Inès", "Apolline", "Gabin", "Mila", "Léonie", "Rémi"],
}
NOMS = ["Verdoux", "Maurelle", "Quenouille", "Tarvel", "Brisbarre", "Ferrandon", "Lacépède", "Montrelay",
        "Vauquelin", "Daragon", "Pelissard", "Chambonnet", "Rouvillois", "Delmotte", "Sauvaget", "Trémouille",
        "Beaudrier", "Lanthéric", "Guibourdon", "Marsaudon", "Pontvianne", "Escarra", "Ribéraud", "Chastelain",
        "Fontvieille", "Hauterive", "Mazerolle", "Orvillier", "Peyrissac", "Quillivic", "Roquefeuil",
        "Salvagnac", "Taillefer", "Urbanel", "Vigneras", "Xanthier", "Yvrande", "Zamaron", "Bellegarde",
        "Cazaubon", "Dufaure", "Esparbès", "Faucheur", "Galopin", "Hennequin", "Imbaud", "Jauzion",
        "Kervella", "Larchevêque", "Mouchard", "Nauroy", "Orsonneau", "Puymirol", "Rastoul", "Sarrazac",
        "Tourtelier", "Vallongue", "Arnoudet", "Brochenin", "Cothenet", "Dordilly", "Eyquem", "Fargeaudou",
        "Gauvrit", "Hurtebize", "Isambart", "Jouvenel", "Lamboley", "Maubourg", "Noailhac", "Olivarès",
        "Pétureau", "Quéméner", "Ranchoux", "Sabourdy", "Thibaudet", "Uzureau", "Vermorel", "Wallerand",
        "Yonnet", "Abelard", "Boisbelaud", "Camenen", "Delaunoy", "Escoubet", "Fouchaud", "Grelaud",
        "Hautefaye", "Ingrand", "Jeanteur", "Kerhoas", "Lavaupot", "Mirebeau", "Nadaillac", "Ouvrard"]

# --------------------------------------------------------------------------- stocks (références fictives)

# sku, marque, nom, catégorie, unité, conditionnement, coût HT unitaire (cts), prix de vente TTC (cts) ou None
REFS = [
    ("KEU-R01", "Keune", "Shampooing boucles 300 ml", "revente", "flacon", 6, 790, 1690),
    ("KEU-R02", "Keune", "Masque hydratant boucles 200 ml", "revente", "pot", 6, 1090, 2290),
    ("KEU-R03", "Keune", "Crème définition boucles 200 ml", "revente", "tube", 6, 880, 1890),
    ("KEU-R04", "Keune", "Gel boucles fixation souple 250 ml", "revente", "tube", 6, 840, 1790),
    ("KEU-R05", "Keune", "Huile nourrissante 100 ml", "revente", "flacon", 4, 1190, 2490),
    ("KEU-R06", "Keune", "Spray anti-frisottis 150 ml", "revente", "spray", 6, 760, 1650),
    ("KEU-R07", "Keune", "Après-shampooing 250 ml", "revente", "flacon", 6, 820, 1790),
    ("KEU-R08", "Keune", "Shampooing doux quotidien 250 ml", "revente", "flacon", 6, 680, 1490),
    ("KEU-R09", "Keune", "Soin sans rinçage 150 ml", "revente", "flacon", 6, 980, 2090),
    ("AC-R01", "American Crew", "Cire coiffante 85 g", "revente", "pot", 6, 840, 1790),
    ("AC-R02", "American Crew", "Pommade 85 g", "revente", "pot", 6, 860, 1850),
    ("AC-R03", "American Crew", "Shampooing homme 250 ml", "revente", "flacon", 6, 640, 1490),
    ("AC-R04", "American Crew", "Fibre texturisante 85 g", "revente", "pot", 6, 880, 1890),
    ("AC-R05", "American Crew", "Baume barbe 50 ml", "revente", "pot", 4, 720, 1590),
    ("KEU-T01", "Keune", "Shampooing technique (dose 15 ml)", "technique", "dose", 66, 14, None),
    ("KEU-T02", "Keune", "Masque technique (dose)", "technique", "dose", 33, 45, None),
    ("KEU-T03", "Keune", "Soin profond kératine (dose)", "technique", "dose", 20, 160, None),
    ("KEU-T04", "Keune", "Coloration tube 60 ml, teinte 6.0", "technique", "tube", 12, 520, None),
    ("KEU-T05", "Keune", "Coloration tube 60 ml, teinte 7.1", "technique", "tube", 12, 520, None),
    ("KEU-T06", "Keune", "Coloration tube 60 ml, teinte 5.3", "technique", "tube", 12, 520, None),
    ("KEU-T07", "Keune", "Oxydant 20 vol (dose)", "technique", "dose", 50, 30, None),
    ("KEU-T08", "Keune", "Poudre décolorante (dose)", "technique", "dose", 20, 220, None),
    ("KEU-T09", "Keune", "Patine / gloss tube 60 ml", "technique", "tube", 6, 480, None),
    ("KEU-T10", "Keune", "Produit coiffant (dose)", "technique", "dose", 40, 25, None),
    ("KEU-T11", "Keune", "Protecteur thermique (dose)", "technique", "dose", 50, 20, None),
    ("KEU-T12", "Keune", "Booster hydratation (dose)", "technique", "dose", 10, 380, None),
    ("KEU-T13", "Keune", "Kératine brésilienne (dose)", "technique", "dose", 6, 900, None),
    ("KEU-T14", "Keune", "Sérum pointes (dose)", "technique", "dose", 30, 40, None),
    ("AC-T01", "American Crew", "Shampooing homme technique (dose)", "technique", "dose", 66, 14, None),
    ("AC-T02", "American Crew", "Produit coiffant homme (dose)", "technique", "dose", 40, 22, None),
]
_REF = {r[0]: r for r in REFS}
REVENTE_F = [r[0] for r in REFS if r[3] == "revente" and r[1] == "Keune"]
REVENTE_H = [r[0] for r in REFS if r[3] == "revente" and r[1] == "American Crew"]

CONSO = {
    "coupe_brush": [("KEU-T01", 1), ("KEU-T10", 1), ("KEU-T11", 1)],
    "coupe_brush_soin": [("KEU-T01", 1), ("KEU-T02", 1), ("KEU-T10", 1), ("KEU-T11", 1)],
    "boucles": [("KEU-T01", 1), ("KEU-T02", 1), ("KEU-T10", 1), ("KEU-T14", 1)],
    "boucles_soin": [("KEU-T01", 1), ("KEU-T02", 1), ("KEU-T03", 1), ("KEU-T10", 1), ("KEU-T14", 1)],
    "brushing": [("KEU-T01", 1), ("KEU-T11", 1)],
    "brushing_soin": [("KEU-T01", 1), ("KEU-T02", 1), ("KEU-T11", 1)],
    "couleur": [("KEU-T07", 3), ("KEU-T01", 1), ("KEU-T10", 1)],  # + 2 tubes (teinte tirée)
    "balayage": [("KEU-T08", 3), ("KEU-T07", 3), ("KEU-T09", 1), ("KEU-T01", 1), ("KEU-T02", 1), ("KEU-T11", 1)],
    "patine": [("KEU-T09", 1), ("KEU-T02", 1), ("KEU-T01", 1)],
    "botox": [("KEU-T13", 2), ("KEU-T01", 1)],
    "lissage": [("KEU-T13", 3), ("KEU-T01", 1)],
    "hydraplex": [("KEU-T12", 1)],
    "enfant": [("KEU-T01", 1)],
    "homme": [("AC-T01", 1), ("AC-T02", 1)],
    "homme_long": [("AC-T01", 1), ("AC-T02", 2)],
    "coaching": [],
}

IMMOS = [
    # libellé, valeur HT (cts), durée (années), mise en service
    ("2 fauteuils de coupe", 250000, 7, date(2025, 3, 7)),
    ("2 bacs à shampoing", 290000, 7, date(2025, 3, 7)),
    ("Fauteuil de coiffage", 69000, 7, date(2025, 3, 7)),
    ("Postes de coiffage et miroirs (3)", 180000, 10, date(2025, 3, 7)),
    ("Sèche-cheveux et tondeuses professionnels", 98000, 5, date(2025, 3, 7)),
    ("Informatique (poste de caisse, tablette)", 76000, 3, date(2025, 3, 7)),
    ("Agencement du salon", 640000, 10, date(2025, 3, 7)),
]


# --------------------------------------------------------------------------- amortissement


def _jours_360(d: date) -> int:
    """Jours d'utilisation dans l'exercice civil de d (base 360, convention comptable)."""
    return (12 - d.month) * 30 + (30 - min(d.day, 30) + 1)


def amortissement(valeur_cts: int, duree_ans: int, mise_en_service: date, annee: int) -> dict:
    """Linéaire, prorata temporis la 1re année (base 360), exercice civil."""
    reste = valeur_cts
    cumul = 0
    dot_annee = 0
    annuite = valeur_cts / duree_ans
    for an in range(mise_en_service.year, annee + 1):
        if an == mise_en_service.year:
            dot = round(annuite * _jours_360(mise_en_service) / 360)
        else:
            dot = round(annuite)
        dot = min(dot, reste)
        reste -= dot
        cumul += dot
        if an == annee:
            dot_annee = dot
    return {"dotation_cts": dot_annee, "cumul_cts": cumul, "vnc_cts": valeur_cts - cumul}


# --------------------------------------------------------------------------- rapprochement (algorithme réel)


def rapprocher(lignes: list[dict], pieces: list[dict], regles: list[tuple[str, str]], tolerance_jours: int = 6) -> list[dict]:
    """Rapproche les lignes de relevé et les pièces sur montant, date et libellé.

    Une ligne est rapprochée si une pièce libre a le même montant exact (signe compris),
    une date attendue à moins de `tolerance_jours` jours, et un score ≥ 70 :
    40 (montant exact) + 30 max (proximité de date) + 15 par mot commun (30 max).
    Un mot commun au moins est obligatoire. Si la pièce a une référence bancaire,
    elle doit apparaître intégralement dans le libellé.
    Les lignes de règle (retrait, frais bancaires) sont classées sans pièce.
    Le reste est classé en exception d'après sa nature (jamais écrit à la main).
    """
    def ref_compatible(lg, piece):
        ref = piece.get("reference_libelle")
        return not ref or re.search(r"(?<![A-Z0-9])" + re.escape(_nrm(ref)) + r"(?![A-Z0-9])", _nrm(lg["libelle"]))

    res: dict[str, dict] = {}
    libres = {p["ref"]: p for p in pieces}
    for lg in lignes:
        for mot, categorie in regles:
            if mot in _nrm(lg["libelle"]):
                res[lg["id"]] = {"statut": "rapproche", "methode": "regle", "piece": None, "score": 100,
                                 "categorie": categorie, "motif": f"Règle libellé « {mot.lower()} »"}
                break
    for lg in lignes:
        if lg["id"] in res:
            continue
        d = date.fromisoformat(lg["date"])
        mots = _tokens(lg["libelle"])
        meilleur, score_max = None, 0
        for p in libres.values():
            if p["montant_cts"] != lg["montant_cts"] or not ref_compatible(lg, p):
                continue
            ecart = abs((date.fromisoformat(p["date_attendue"]) - d).days)
            if ecart > tolerance_jours:
                continue
            communs = mots & _tokens(" ".join(p["mots"]))
            if not communs:
                continue
            score = 40 + max(0, 30 - 5 * ecart) + min(30, 15 * len(communs))
            if score > score_max:
                meilleur, score_max = p, score
        if meilleur is not None and score_max >= 70:
            del libres[meilleur["ref"]]
            res[lg["id"]] = {"statut": "rapproche", "methode": "montant+date+libelle", "piece": meilleur["ref"],
                             "score": score_max, "categorie": meilleur["categorie"],
                             "motif": f"Pièce {meilleur['ref']} : montant exact, date à {abs((date.fromisoformat(meilleur['date_attendue']) - d).days)} j"}
    # écart de remise CB : même famille de pièce, montant différent
    for lg in lignes:
        if lg["id"] in res or lg["montant_cts"] <= 0 or "REMISE CB" not in _nrm(lg["libelle"]):
            continue
        d = date.fromisoformat(lg["date"])
        cand = [p for p in libres.values() if p["type"] == "remise_cb" and ref_compatible(lg, p)
                and abs((date.fromisoformat(p["date_attendue"]) - d).days) <= tolerance_jours
                and abs(p["montant_cts"] - lg["montant_cts"]) <= 0.1 * p["montant_cts"]]
        if cand:
            p = min(cand, key=lambda x: abs((date.fromisoformat(x["date_attendue"]) - d).days))
            del libres[p["ref"]]
            res[lg["id"]] = {"statut": "exception", "type": "ecart_remise_cb", "piece": p["ref"], "score": 0,
                             "categorie": "ventes_cb",
                             "ecart_cts": lg["montant_cts"] - p["montant_cts"], "attendu_cts": p["montant_cts"],
                             "motif": "Remise CB différente du total Planity de la semaine"}
    # doublon de prélèvement : même libellé et montant qu'une ligne déjà rapprochée
    par_id = {lg["id"]: lg for lg in lignes}
    for lg in lignes:
        if lg["id"] in res or lg["montant_cts"] >= 0:
            continue
        d = date.fromisoformat(lg["date"])
        for autre_id, r in list(res.items()):
            a = par_id[autre_id]
            if (r["statut"] == "rapproche" and a["montant_cts"] == lg["montant_cts"]
                    and _nrm(a["libelle"]) == _nrm(lg["libelle"])
                    and abs((date.fromisoformat(a["date"]) - d).days) <= 10):
                res[lg["id"]] = {"statut": "exception", "type": "double_prelevement", "piece": None, "score": 0,
                                 "categorie": r["categorie"], "double_de": autre_id,
                                 "motif": "Même libellé et même montant déjà prélevés"}
                break
    for lg in lignes:
        if lg["id"] in res:
            continue
        if lg["montant_cts"] > 0:
            res[lg["id"]] = {"statut": "exception", "type": "virement_inconnu", "piece": None, "score": 0,
                             "categorie": "a_classer", "motif": "Crédit sans pièce ni client connu"}
        elif "CB" in _tokens(lg["libelle"]):
            res[lg["id"]] = {"statut": "exception", "type": "sans_justificatif", "piece": None, "score": 0,
                             "categorie": "a_classer", "motif": "Achat par carte sans facture ni ticket"}
        else:
            res[lg["id"]] = {"statut": "exception", "type": "non_rapproche", "piece": None, "score": 0,
                             "categorie": "a_classer", "motif": "Aucune pièce correspondante"}
    return [dict(res[lg["id"]], ligne=lg["id"]) for lg in lignes]


# --------------------------------------------------------------------------- générateur


def generer(anchor: date | None = None, seed: int = SEED) -> dict:
    """Construit tout le jeu de données. Déterministe pour (anchor, seed)."""
    anchor = anchor or date.today()
    if isinstance(anchor, datetime):
        anchor = anchor.date()
    debut = anchor - timedelta(days=JOURS_PERIODE)
    fin = anchor - timedelta(days=1)
    rng = random.Random(f"{seed}|{anchor.isoformat()}")
    data: dict = {"anchor": anchor, "debut": debut, "fin": fin, "seed": seed}

    # ---- clientes ---------------------------------------------------------
    clients: list[dict] = []
    noms = NOMS[:]
    rng.shuffle(noms)
    prenoms_pris: set[tuple[str, str]] = set()
    n = 0
    for seg, nb in POOL_SEGMENTS:
        genre = "f" if seg.startswith("f") else ("h" if seg == "h" else "e")
        for _ in range(nb):
            while True:
                pre = rng.choice(PRENOMS[genre])
                nom = noms[n % len(noms)]
                n += 1
                if (pre, nom) not in prenoms_pris:
                    prenoms_pris.add((pre, nom))
                    break
            n_id = len(clients) + 1
            clients.append(_mk(
                id=f"DEMO-C-{n_id:03d}", prenom=pre, nom=nom, segment=seg,
                email=f"{_nrm(pre).lower()}.{_nrm(nom).lower()}@exemple.invalid".replace(" ", ""),
                poids=rng.choice([1, 1, 1, 2, 2, 3, 4]), photo=None))
    data["clients"] = clients
    par_segment: dict[str, list[dict]] = {}
    for c in clients:
        par_segment.setdefault(c["segment"], []).append(c)

    # ---- rendez-vous et tickets -----------------------------------------------
    jours = [d for d in _jours(debut, fin) if est_ouvert(d)]
    cible_tickets = 337
    poids_jour = {d: (1.3 if d.weekday() == 5 else 1.0) for d in jours}
    total_poids = sum(poids_jour.values())
    rdvs: list[dict] = []
    par_jour_rdv: dict[date, list[dict]] = {d: [] for d in jours}
    seg_poids = {s: sum(c["poids"] for c in cs) for s, cs in par_segment.items()}
    segs = [s for s, _ in POOL_SEGMENTS]

    def choisir_client(d: date, deja: set[str]) -> dict:
        for _ in range(30):
            seg = rng.choices(segs, weights=[seg_poids[s] for s in segs])[0]
            pool = par_segment[seg]
            c = rng.choices(pool, weights=[x["poids"] for x in pool])[0]
            if c["id"] not in deja:
                return c
        return rng.choice(clients)

    def choisir_prestation(c: dict) -> tuple:
        poids = SEGMENTS[c["segment"]]
        code = rng.choices(list(poids), weights=list(poids.values()))[0]
        return _PREST[code]

    def remplir(d: date, n_cible: int) -> int:
        ouv, fer = horaires(d)
        jr = par_jour_rdv[d]
        curseur = max([r["_fin_min"] for r in jr], default=ouv + rng.choice([0, 0, 15, 30]))
        deja = {r["client"] for r in jr}
        ajoutes = 0
        while ajoutes < n_cible:
            c = choisir_client(d, deja)
            p = choisir_prestation(c)
            for _ in range(8):
                if curseur + p[4] <= fer:
                    break
                c = choisir_client(d, deja)
                p = choisir_prestation(c)
            else:
                p = _PREST["H28"] if c["segment"] == "h" else _PREST["BR27"]
                if curseur + p[4] > fer:
                    break
            debut_min = curseur
            fin_min = debut_min + p[4]
            curseur = fin_min + rng.choice([5, 10, 15])
            jr.append({"id": None, "date": d, "client": c["id"], "code": p[0], "debut_min": debut_min,
                       "_fin_min": fin_min, "statut": "honore"})
            deja.add(c["id"])
            ajoutes += 1
        return ajoutes

    restant = cible_tickets
    for d in jours:
        part = max(3, min(8, round(cible_tickets * poids_jour[d] / total_poids + rng.choice([-1, 0, 0, 1]))))
        restant -= remplir(d, part)
    garde = 0
    while restant > 0 and garde < 400:
        garde += 1
        d = rng.choice(jours)
        restant -= remplir(d, 1)
    if restant < 0:  # trop de tickets : retire les derniers jours en trop
        for d in reversed(jours):
            while restant < 0 and len(par_jour_rdv[d]) > 3:
                par_jour_rdv[d].pop()
                restant += 1

    # annulations / absences ≈ 8 % des rendez-vous
    n_honores = sum(len(v) for v in par_jour_rdv.values())
    n_annul = round(n_honores * 0.08 / 0.92)
    for _ in range(n_annul):
        d = rng.choice(jours)
        ouv, fer = horaires(d)
        c = choisir_client(d, set())
        p = choisir_prestation(c)
        deb = ouv + 15 * rng.randint(0, max(0, (fer - ouv - p[4]) // 15))
        par_jour_rdv[d].append({"id": None, "date": d, "client": c["id"], "code": p[0], "debut_min": deb,
                                "_fin_min": deb + p[4], "statut": rng.choice(["annule", "annule", "absent"])})
    seq = 0
    for d in jours:
        par_jour_rdv[d].sort(key=lambda r: (r["debut_min"], r["id"] or ""))
        for r in par_jour_rdv[d]:
            seq += 1
            r["id"] = f"DEMO-R-{seq:05d}"
            r["fin_min"] = r.pop("_fin_min")
            r["marque_demo"] = MARQUE
            rdvs.append(r)
    data["rdvs"] = rdvs

    # tickets (factures) -------------------------------------------------------
    factures_t: list[dict] = []
    consos: list[dict] = []  # sorties techniques
    ventes_produits: list[dict] = []
    cli_par_id = {c["id"]: c for c in clients}
    for r in rdvs:
        if r["statut"] != "honore":
            continue
        c = cli_par_id[r["client"]]
        code, libelle, famille, prix, duree = _PREST[r["code"]]
        extra = 0
        if famille == "balayage":
            extra = rng.choice([0, 0, 0, 1000, 2000, 3000])  # dose supplémentaire / longueur : variation fictive
        lignes = [{"type": "prestation", "code": code, "libelle": libelle, "qte": 1, "pu_ttc_cts": prix + extra,
                   "ttc_cts": prix + extra}]
        if famille in ("couleur", "balayage") and rng.random() < 0.12:
            h = _PREST["HYD50"]
            lignes.append({"type": "prestation", "code": h[0], "libelle": h[1], "qte": 1, "pu_ttc_cts": h[3], "ttc_cts": h[3]})
        if famille != "coaching" and rng.random() < (0.16 if c["segment"] != "h" else 0.12):
            sku = rng.choice(REVENTE_H if c["segment"] == "h" else REVENTE_F)
            ref = _REF[sku]
            lignes.append({"type": "produit", "code": sku, "libelle": f"{ref[1]} {ref[2]}", "qte": 1,
                           "pu_ttc_cts": ref[7], "ttc_cts": ref[7]})
        ttc = sum(l["ttc_cts"] for l in lignes)
        mode = rng.choices(["CB", "especes", "cheque"], weights=[64, 28, 8])[0]
        factures_t.append({"date": r["date"], "rdv": r["id"], "client": c["id"], "lignes": lignes, "ttc_cts": ttc,
                           "mode": mode, "origine": "ticket"})
    # conso technique et ventes
    for f in factures_t:
        for l in f["lignes"]:
            if l["type"] == "produit":
                ventes_produits.append({"date": f["date"], "sku": l["code"], "qte": 1, "doc": f})
            else:
                fam = _PREST[l["code"]][2]
                for sku, q in CONSO[fam]:
                    consos.append({"date": f["date"], "sku": sku, "qte": q})
                if fam == "couleur":
                    consos.append({"date": f["date"], "sku": rng.choice(["KEU-T04", "KEU-T05", "KEU-T06"]), "qte": 2})

    # ---- factures spéciales : acompte mariage, formation, paiement différé ----------
    def jour_ouvert_avant(d: date) -> date:
        while not est_ouvert(d):
            d -= timedelta(days=1)
        return d

    spec: list[dict] = []
    d_mar = jour_ouvert_avant(anchor - timedelta(days=12))
    cl_mar = clients[10]
    spec.append({"date": d_mar, "rdv": None, "client": cl_mar["id"], "origine": "acompte_mariage", "mode": "cheque",
                 "lignes": [{"type": "prestation", "code": "ACOMPTE", "libelle": "Acompte coiffure mariage (30 %) [DEMO]",
                             "qte": 1, "pu_ttc_cts": 30000, "ttc_cts": 30000}], "ttc_cts": 30000,
                 "cheque_non_remis": True})
    d_for = jour_ouvert_avant(anchor - timedelta(days=46))
    spec.append({"date": d_for, "rdv": None, "client": None, "origine": "formation", "mode": None,
                 "tiers": "Institut Les Trois Tours [DEMO] (contact@lestroistours.exemple.invalid)",
                 "lignes": [{"type": "prestation", "code": "FORM", "libelle": "Formation coupe et définition des boucles, 1 journée [DEMO]",
                             "qte": 1, "pu_ttc_cts": 57600, "ttc_cts": 57600}], "ttc_cts": 57600,
                 "echeance": d_for + timedelta(days=30)})
    # paiement différé : un ticket récent à montant élevé, réglé en partie
    cands = [f for f in factures_t if f["date"] >= anchor - timedelta(days=35) and f["ttc_cts"] >= 15000 and f["mode"] != "especes"]
    if not cands:
        cands = sorted(factures_t, key=lambda f: -f["ttc_cts"])[:1]
    diff = max(cands, key=lambda f: (f["date"], f["ttc_cts"])) if cands else None
    if diff is not None:
        diff["differe"] = {"paye_cts": 10000, "reste_cts": diff["ttc_cts"] - 10000,
                           "promesse": anchor + timedelta(days=6)}

    toutes = factures_t + spec
    toutes.sort(key=lambda f: (f["date"], f["origine"] != "ticket", f.get("rdv") or "", f["client"] or ""))
    compteur: dict[int, int] = {}
    factures: list[dict] = []
    for f in toutes:
        compteur[f["date"].year] = compteur.get(f["date"].year, 0) + 1
        f["numero"] = f"DEMO-F-{f['date'].year}-{compteur[f['date'].year]:04d}"
        f["ht_cts"], f["tva_cts"] = _ht_tva(f["ttc_cts"])
        f["marque_demo"] = MARQUE
        factures.append(f)

    # avoir : retour d'un produit
    avoir = None
    vente_retour = next((v for v in ventes_produits if v["date"] >= debut + timedelta(days=21)
                         and v["date"] <= anchor - timedelta(days=14)), None)
    if vente_retour is not None:
        f0 = vente_retour["doc"]
        l0 = next(l for l in f0["lignes"] if l["type"] == "produit")
        d_av = _prochain_ouvert(vente_retour["date"] + timedelta(days=4))
        ht, tva = _ht_tva(l0["ttc_cts"])
        avoir = _mk(numero=f"DEMO-AV-{d_av.year}-0001", date=d_av, facture_origine=f0["numero"], client=f0["client"],
                    lignes=[dict(l0, ttc_cts=-l0["ttc_cts"], pu_ttc_cts=-l0["ttc_cts"])],
                    ttc_cts=-l0["ttc_cts"], ht_cts=-ht, tva_cts=-tva, motif="Retour produit (démo)", sku=l0["code"])
    data["avoir"] = avoir

    # ---- règlements ----------------------------------------------------------
    paiements: list[dict] = []
    pid = 0

    def ajouter_paiement(facture: str, d: date, mode: str, montant: int, **kw):
        nonlocal pid
        pid += 1
        paiements.append(_mk(id=f"DEMO-P-{pid:05d}", facture=facture, date=d, mode=mode, montant_cts=montant, **kw))

    for f in factures:
        if f["origine"] == "ticket":
            if f.get("differe"):
                ajouter_paiement(f["numero"], f["date"], f["mode"], f["differe"]["paye_cts"], canal="planity")
            else:
                ajouter_paiement(f["numero"], f["date"], f["mode"], f["ttc_cts"], canal="planity")
        elif f["origine"] == "acompte_mariage":
            ajouter_paiement(f["numero"], f["date"], "cheque", f["ttc_cts"], canal="hors_planity", remis=False)
    if avoir is not None:
        ajouter_paiement(avoir["numero"], avoir["date"], "especes", avoir["ttc_cts"], canal="planity")

    # lots de remise (CB hebdomadaire, espèces hebdomadaire, chèques toutes les 2 semaines)
    def lot_de(p: dict) -> tuple[str, date] | None:
        if p["mode"] == "CB":
            lun = _lundi(p["date"])
            iso = lun.isocalendar()
            return f"CB-{iso[0]}-S{iso[1]:02d}", lun + timedelta(days=7)
        if p["mode"] == "especes":
            lun = _lundi(p["date"])
            iso = lun.isocalendar()
            return f"ESP-{iso[0]}-S{iso[1]:02d}", lun + timedelta(days=8)
        if p["mode"] == "cheque" and p.get("remis", True):
            lun = _lundi(p["date"])
            iso = lun.isocalendar()
            sem = iso[1] - (iso[1] % 2)
            lun2 = lun - timedelta(days=7 * (iso[1] % 2))
            return f"CHQ-{iso[0]}-S{sem:02d}", lun2 + timedelta(days=15)
        return None

    lots: dict[str, dict] = {}
    for p in paiements:
        lot = lot_de(p)
        if lot is None:
            continue
        ref, d_banque = lot
        p["lot"] = ref
        typ = {"CB": "remise_cb", "ESP": "depot_especes", "CHQ": "remise_cheques"}[ref.split("-")[0]]
        lots.setdefault(ref, {"ref": ref, "type": typ, "date_banque": d_banque, "montant_cts": 0, "nb": 0})
        lots[ref]["montant_cts"] += p["montant_cts"]
        lots[ref]["nb"] += 1
    lots_envoyes = {k: v for k, v in lots.items() if v["date_banque"] <= fin and v["montant_cts"] > 0}

    # ---- stocks ---------------------------------------------------------------
    jours_periode = (fin - debut).days + 1
    semaines = jours_periode / 7
    conso_par_sku: dict[str, list[tuple[date, int]]] = {}
    for c in consos:
        conso_par_sku.setdefault(c["sku"], []).append((c["date"], c["qte"]))
    for v in ventes_produits:
        conso_par_sku.setdefault(v["sku"], []).append((v["date"], v["qte"]))
    usage_hebdo = {sku: sum(q for _, q in conso_par_sku.get(sku, [])) / semaines for sku in _REF}

    def demande(sku: str, d1: date, d2: date) -> int:
        """Consommation réelle entre d1 (inclus) et d2 (exclu), plus estimation moyenne au-delà de fin."""
        reel = sum(q for d, q in conso_par_sku.get(sku, []) if d1 <= d < d2 and d <= fin)
        if d2 > fin + timedelta(days=1):
            reel += math.ceil(usage_hebdo[sku] * (d2 - max(d1, fin + timedelta(days=1))).days / 7)
        return reel

    seuil_base = {sku: max(2, math.ceil(usage_hebdo[sku] * 1.5)) for sku in _REF}
    lundi0 = _lundi(debut)
    dates_cmd = {"Keune": [], "American Crew": []}
    for k in (1, 4, 7, 10):
        d = _prochain_ouvert(lundi0 + timedelta(days=7 * k))
        if debut < d <= fin:
            dates_cmd["Keune"].append(d)
    for k in (2, 8):
        d = _prochain_ouvert(lundi0 + timedelta(days=7 * k + 1))
        if debut < d <= fin:
            dates_cmd["American Crew"].append(d)
    design = [rng.choice([s for s in REVENTE_F]), rng.choice(REVENTE_H),
              rng.choice([r[0] for r in REFS if r[3] == "technique" and r[1] == "Keune"
                          and usage_hebdo[r[0]] >= 2]),
              rng.choice([r[0] for r in REFS if r[3] == "technique" and r[1] == "Keune"
                          and usage_hebdo[r[0]] >= 2 and r[0] not in ("KEU-T01",)])]
    while len(set(design)) < 4:
        design[3] = rng.choice([r[0] for r in REFS if r[3] == "revente"])
    mouvements: list[dict] = []
    for sku, r in _REF.items():
        premiere = (dates_cmd[r[1]] or [fin + timedelta(days=1)])[0]
        q0 = demande(sku, debut, premiere) + seuil_base[sku] + 1 + rng.randint(0, 2)
        cout0 = round(r[6] * rng.uniform(0.97, 1.0))
        mouvements.append({"date": debut - timedelta(days=1), "sku": sku, "type": "stock_initial", "qte": q0,
                           "cout_cts": cout0, "doc": "INVENTAIRE-INITIAL"})
    commandes: list[dict] = []
    for marque, ds in dates_cmd.items():
        for j, d in enumerate(ds):
            horizon = ds[j + 1] if j + 1 < len(ds) else fin + timedelta(days=22)
            derniere = j + 1 == len(ds)
            lignes = []
            for sku, r in _REF.items():
                if r[1] != marque:
                    continue
                # stock au jour d de commande = initial + entrées − sorties avant d
                s = sum(m["qte"] for m in mouvements if m["sku"] == sku and m["date"] < d and m["type"] in ("stock_initial", "entree_achat")) \
                    - sum(q for dd, q in conso_par_sku.get(sku, []) if dd < d)
                if derniere and sku in design:
                    cible = demande(sku, d, fin + timedelta(days=1)) + seuil_base[sku] - 1
                    qte = max(0, cible - s)
                else:
                    cible = demande(sku, d, horizon) + seuil_base[sku] + 1
                    qte = _arrondi_pack(cible - s, r[5]) if cible > s else 0
                if qte > 0:
                    pu = max(1, round(r[6] * rng.uniform(0.99, 1.04)))
                    lignes.append({"sku": sku, "nom": r[2], "qte": qte, "pu_ht_cts": pu})
            if lignes:
                commandes.append({"marque": marque, "date": d, "lignes": lignes})
                for l in lignes:
                    mouvements.append({"date": d, "sku": l["sku"], "type": "entree_achat", "qte": l["qte"],
                                       "cout_cts": l["pu_ht_cts"], "doc": f"CMD-{marque[:3].upper()}-{d.isoformat()}"})
    for c in consos:
        mouvements.append({"date": c["date"], "sku": c["sku"], "type": "sortie_conso", "qte": c["qte"],
                           "cout_cts": None, "doc": "SERVICE"})
    for v in ventes_produits:
        mouvements.append({"date": v["date"], "sku": v["sku"], "type": "sortie_vente", "qte": v["qte"],
                           "cout_cts": None, "doc": v["doc"]["numero"]})
    if avoir is not None:
        mouvements.append({"date": avoir["date"], "sku": avoir["sku"], "type": "retour_client", "qte": 1,
                           "cout_cts": None, "doc": avoir["numero"]})
    ordre_type = {"stock_initial": 0, "entree_achat": 1, "retour_client": 2, "sortie_vente": 3, "sortie_conso": 3}
    mouvements.sort(key=lambda m: (m["date"], ordre_type[m["type"]], m["sku"]))
    stocks = []
    for sku, r in _REF.items():
        qte = 0
        valeur = 0.0
        ent = sor = ini = 0
        for m in mouvements:
            if m["sku"] != sku:
                continue
            if m["type"] in ("stock_initial", "entree_achat"):
                valeur += m["qte"] * m["cout_cts"]
                qte += m["qte"]
                if m["type"] == "stock_initial":
                    ini += m["qte"]
                else:
                    ent += m["qte"]
            elif m["type"] == "retour_client":
                valeur += m["qte"] * (valeur / qte if qte else r[6])
                qte += m["qte"]
                ent += m["qte"]
            else:
                valeur -= m["qte"] * (valeur / qte if qte else 0)
                qte -= m["qte"]
                sor += m["qte"]
        cmup = valeur / qte if qte else 0.0
        seuil = seuil_base[sku]
        if sku in design:
            seuil = max(seuil, qte)
        stocks.append(_mk(sku=sku, marque=r[1], nom=r[2], categorie=r[3], unite=r[4], conditionnement=r[5],
                          initial=ini, entrees=ent, sorties=sor, quantite=qte, seuil=seuil,
                          cmup_cts=round(cmup, 2), valeur_cts=round(qte * cmup), alerte=qte <= seuil,
                          prix_vente_ttc_cts=r[7]))
    # inventaire : un écart sur une référence de revente bien fournie
    inv_sku = next(s for s in stocks if s["categorie"] == "revente" and s["quantite"] >= 5 and not s["alerte"])
    for s in stocks:
        s["comptage"] = s["quantite"] - 2 if s["sku"] == inv_sku["sku"] else s["quantite"]
        s["ecart_inventaire"] = s["comptage"] - s["quantite"]
    data.update(stocks=stocks, mouvements_stock=mouvements, commandes=commandes, date_inventaire=fin)

    # ---- fournisseurs -------------------------------------------------------------
    four: list[dict] = []
    fid = 0

    def facture_four(fournisseur: str, d: date, ht: int, categorie: str, mode: str, delai: int = 0,
                     tva_taux: int = TVA_TAUX, justificatif: bool = True, numero: str | None = None,
                     mots: list[str] | None = None, libelle: str | None = None, **kw) -> dict:
        nonlocal fid
        fid += 1
        ttc, tva = _ttc_depuis_ht(ht, tva_taux)
        dp = d + timedelta(days=delai)
        f = _mk(id=f"DEMO-FF-{fid:03d}", fournisseur=fournisseur, numero_fournisseur=numero or f"{fid:05d}", date=d,
                ht_cts=ht, tva_cts=tva, ttc_cts=ttc, categorie=categorie, mode_paiement=mode, date_paiement=dp,
                payee=dp <= fin, justificatif=f"justificatifs/DEMO-FF-{fid:03d}.pdf" if justificatif else None,
                mots=mots or [], libelle_banque=libelle or fournisseur.upper(), **kw)
        four.append(f)
        return f

    def jour_mois(annee: int, mois: int, j: int) -> date | None:
        try:
            return date(annee, mois, j)
        except ValueError:
            return None

    mensuels = [
        ("Bailleur du local [DEMO]", 5, 72000, "loyer", "prlv", 0, "LOYER LOCAL", ["LOYER"], 0),
        ("Énergie Charente [DEMO]", 12, 9800, "energie", "prlv", 0, "ENERGIE CHARENTE", ["ENERGIE"], 10),
        ("Assurance Pro Salon [DEMO]", 9, 5800, "assurance", "prlv", 0, "ASSURANCE PRO SALON", ["ASSURANCE"], 0),
        ("Planity [DEMO]", 3, 7400, "logiciel_planity", "prlv", 0, "PLANITY ABONNEMENT", ["PLANITY"], 20),
        ("Cabinet Comptable Nuance [DEMO]", 15, 12000, "comptable", "vir", 0, "CABINET COMPTABLE", ["COMPTABLE"], 20),
        ("Télécom Boucle Fibre [DEMO]", 20, 2500, "telecom", "prlv", 0, "TELECOM BOUCLE FIBRE", ["TELECOM"], 20),
        ("Blanchisserie du Centre [DEMO]", 25, 4200, "consommables", "prlv", 0, "BLANCHISSERIE CENTRE", ["BLANCHISSERIE"], 20),
        ("Prévoyance Artisans [DEMO]", 27, 4600, "assurance", "prlv", 0, "PREVOYANCE ARTISANS", ["PREVOYANCE"], 0),
    ]
    mois_a_couvrir = sorted({(d.year, d.month) for d in _jours(debut, fin)})
    planity_ids: list[dict] = []
    for fournisseur, j, ht, cat, mode, delai, lib, mots, tva in mensuels:
        for (an, mo) in mois_a_couvrir:
            d = jour_mois(an, mo, j)
            if d is None or not (debut <= d <= fin):
                continue
            variation = rng.randint(-300, 300) if cat == "energie" else 0
            f = facture_four(fournisseur, d, ht + variation, cat, mode, 0, tva_taux=tva, mots=mots, libelle=lib,
                             numero=f"{_nrm(mots[0])[:3]}-{an}{mo:02d}")
            if cat == "logiciel_planity":
                planity_ids.append(f)
    for c in commandes:
        ht = sum(l["qte"] * l["pu_ht_cts"] for l in c["lignes"])
        mark = c["marque"]
        nom = "Keune Distribution [DEMO]" if mark == "Keune" else "American Crew Pro [DEMO]"
        mot = "KEUNE" if mark == "Keune" else "AMERICAN"
        doc = facture_four(nom, c["date"], ht, "produits_capillaires", "vir", 14, mots=[mot], libelle=nom.split(" [")[0].upper(),
                           numero=f"{mot[:3]}-{c['date']:%Y%m%d}", lignes=c["lignes"])
        reference_cmd = f"CMD-{mark[:3].upper()}-{c['date'].isoformat()}"
        for m in mouvements:
            if m["doc"] == reference_cmd:
                m["doc"] = doc["id"]
    dernier_keune = [f for f in four if f["categorie"] == "produits_capillaires" and f["fournisseur"].startswith("Keune")]
    if dernier_keune:
        orig = dernier_keune[0]
        facture_double = dict(orig)
        fid += 1
        facture_double.update(id=f"DEMO-FF-{fid:03d}", date_import=orig["date"] + timedelta(days=3),
                              justificatif=f"justificatifs/DEMO-FF-{fid:03d}.pdf")
        four.append(facture_double)
    # consommables payés par carte (avec ticket)
    for k in range(4):
        d = _prochain_ouvert(debut + timedelta(days=12 + 21 * k + rng.randint(0, 5)))
        if d <= fin:
            ht = rng.randint(3200, 7400)
            facture_four("Grossiste Pro Beauté [DEMO]", d, ht, "consommables", "cb", 0, mots=["GROSSISTE"],
                         libelle="CB GROSSISTE PRO BEAUTE", numero=f"TK-{d.strftime('%m%d')}")
    # immobilisations : vapozone achetée dans la période + achat sous le seuil (charge)
    d_vap = _prochain_ouvert(anchor - timedelta(days=26))
    vap = facture_four("Matériel Salon Pro [DEMO]", d_vap, 159000, "immobilisation", "vir", 0, mots=["MATERIEL"],
                       libelle="MATERIEL SALON PRO", numero="MSP-2026-0412", immobilisation=True)
    d_mir = _prochain_ouvert(debut + timedelta(days=30))
    mir = facture_four("Matériel Salon Pro [DEMO]", d_mir, 38900, "petit_materiel", "cb", 0, mots=["MATERIEL"],
                       libelle="CB MATERIEL SALON PRO", numero="MSP-2026-0207", sous_seuil=True,
                       a_confirmer="Charge (sous le seuil de 500 € HT) : à confirmer par le comptable")
    vus = {}
    facture_double = None
    for doc in four:
        cle = (_nrm(doc["fournisseur"]), doc["numero_fournisseur"], doc["ttc_cts"])
        if cle in vus:
            doc.update(doublon_de=vus[cle], payee=False)
            facture_double = doc
        else:
            vus[cle] = doc["id"]
    data["fournisseurs"] = four
    data["facture_double"] = facture_double

    immos = []
    for lib, val, dur, d0 in IMMOS:
        immos.append(dict(libelle=lib, valeur_cts=val, duree=dur, acquis_le=d0, mise_en_service=d0, origine="avant_periode"))
    immos.append(dict(libelle="Casque / vapozone", valeur_cts=vap["ht_cts"], duree=7, acquis_le=vap["date"], mise_en_service=vap["date"],
                      origine="achat_periode", facture=vap["id"]))
    exercice = anchor.year
    tableau = []
    for i, a in enumerate(immos, 1):
        am = amortissement(a["valeur_cts"], a["duree"], a["mise_en_service"], exercice)
        tableau.append(_mk(id=f"DEMO-I-{i:02d}", **a, exercice=exercice, **am,
                           hypothese="Linéaire, prorata temporis la 1re année (base 360), exercice civil"))
    data["immobilisations"] = tableau
    data["exercice"] = exercice
    data["charge_sous_seuil"] = _mk(facture=mir["id"], libelle="Miroir d'appoint (sous le seuil de charge)",
                                    ht_cts=mir["ht_cts"], seuil_ht_cts=SEUIL_CHARGE_HT_CTS,
                                    traitement="Charge", a_confirmer="À confirmer par le comptable")

    # ---- relevé bancaire -------------------------------------------------------------
    urssaf = []
    for (an, mo) in mois_a_couvrir:
        d = jour_mois(an, mo, 20)
        if d is not None and debut <= d <= fin:
            urssaf.append((d, rng.randint(38500, 42500)))
    pret = []
    for (an, mo) in mois_a_couvrir:
        d = jour_mois(an, mo, 10)
        if d is not None and debut <= d <= fin:
            pret.append((d, 21400))
    cb_envoyes = sorted(k for k, v in lots_envoyes.items() if v["type"] == "remise_cb" and v["montant_cts"] > 43500)
    ref_ecart = cb_envoyes[len(cb_envoyes) // 2] if cb_envoyes else None

    def construire_banque() -> list[dict]:
        r2 = random.Random(f"{seed}|{anchor.isoformat()}|banque")
        raw: list[dict] = []

        def ajoute(d: date, libelle: str, montant: int):
            raw.append({"date": d, "libelle": libelle, "montant_cts": montant})

        for ref, lot in sorted(lots_envoyes.items()):
            if lot["type"] == "remise_cb":
                m = lot["montant_cts"] - (4350 if ref == ref_ecart else 0)
                ajoute(lot["date_banque"], f"REMISE CB COMMERCANT 0000123 {ref}", m)
            elif lot["type"] == "depot_especes":
                ajoute(lot["date_banque"], f"VERSEMENT ESPECES AGENCE ANGOULEME {ref}", lot["montant_cts"])
            else:
                ajoute(lot["date_banque"], f"REMISE CHEQUES {ref} ({lot['nb']})", lot["montant_cts"])
        # retraits personnels hebdomadaires (≈ 50 % des encaissements de la semaine)
        enc_sem: dict[date, int] = {}
        for p in paiements:
            if p.get("canal") == "planity" and p["montant_cts"] > 0:
                enc_sem[_lundi(p["date"])] = enc_sem.get(_lundi(p["date"]), 0) + p["montant_cts"]
        for lun, tot in sorted(enc_sem.items()):
            d = lun + timedelta(days=7 + 3)
            if debut <= d <= fin:
                ajoute(d - timedelta(days=1), "COMMISSION TPE HEBDOMADAIRE", -round(tot / 200))
                ajoute(d, "RETRAIT DAB AGENCE ANGOULEME", -round(tot * r2.uniform(0.40, 0.62) / 1000) * 1000)
        for f in four:
            if f.get("doublon_de") or not f["payee"]:
                continue
            lib = {"prlv": "PRLV SEPA ", "vir": "VIR SEPA ", "cb": ""}[f["mode_paiement"]] + f["libelle_banque"]
            lib += f" REF {f['numero_fournisseur']}"
            ajoute(f["date_paiement"], lib, -f["ttc_cts"])
        for d, m in urssaf:
            ajoute(d, "PRLV SEPA URSSAF COTISATIONS", -m)
        for d, m in pret:
            ajoute(d, "ECHEANCE PRET PROFESSIONNEL N 0001234", -m)
        for (an, mo) in mois_a_couvrir:
            d = jour_mois(an, mo, 28)
            if d is not None and debut <= d <= fin:
                ajoute(d, "FRAIS TENUE DE COMPTE ET COTISATION CARTE", -1890)
        # anomalies (sans lien avec une pièce)
        pl = [f for f in four if f["categorie"] == "logiciel_planity" and f["payee"]]
        if pl:
            p0 = pl[len(pl) // 2]
            ajoute(p0["date_paiement"] + timedelta(days=2), f"PRLV SEPA {p0['libelle_banque']} REF {p0['numero_fournisseur']}", -p0["ttc_cts"])
        d_a = _prochain_ouvert(debut + timedelta(days=33 + r2.randint(0, 3)))
        ajoute(d_a, "CB AMAZON PAYMENTS EU", -6490)
        d_v = _prochain_ouvert(anchor - timedelta(days=17))
        ajoute(d_v, "VIR INST M. XANDRE POLLEN", 18000)
        raw.sort(key=lambda x: (x["date"], 0 if x["montant_cts"] > 0 else 1, x["libelle"]))
        return raw

    def episodes(raw: list[dict], ouverture: int, seuil: int) -> tuple[int, int | None, int]:
        solde = ouverture
        nb, dedans, premiere = 0, False, None
        for i, l in enumerate(raw):
            solde += l["montant_cts"]
            if solde < seuil and not dedans:
                nb += 1
                dedans = True
                premiere = premiere if premiere is not None else i
            elif solde >= seuil:
                dedans = False
        return nb, premiere, solde

    raw = construire_banque()
    # Un décaissement exceptionnel réel dans le scénario : retrait de l'exploitante,
    # suivi d'une restitution partielle. L'ouverture couvre les autres creux.
    cumul = minimum = 0
    for ligne in raw:
        cumul += ligne["montant_cts"]
        minimum = min(minimum, cumul)
    ouverture = SEUIL_TRESO_CTS - minimum + 55000
    i = len(raw) // 2
    solde_avant = ouverture + sum(l["montant_cts"] for l in raw[:i])
    retrait = solde_avant - SEUIL_TRESO_CTS + 17500
    jour_alerte = raw[i]["date"]
    raw[i:i] = [
        {"date": jour_alerte, "libelle": "RETRAIT DAB EXCEPTIONNEL EXPLOITANTE", "montant_cts": -retrait},
        {"date": jour_alerte, "libelle": "APPORT EXPLOITANTE RETOUR DE TRESORERIE", "montant_cts": retrait - 25000},
    ]
    lignes_banque = []
    solde = ouverture
    for i, l in enumerate(raw, 1):
        solde += l["montant_cts"]
        lignes_banque.append(_mk(id=f"DEMO-L-{i:03d}", date=l["date"], libelle=l["libelle"], montant_cts=l["montant_cts"],
                                 solde_cts=solde))
    data["banque"] = {"ouverture_cts": ouverture, "lignes": lignes_banque, "solde_cts": solde,
                      "seuil_alerte_cts": SEUIL_TRESO_CTS, "iban": ENTREPRISE["iban"]}

    # ---- pièces et rapprochement -----------------------------------------------------
    pieces = []
    for ref, lot in lots_envoyes.items():
        pieces.append({"ref": ref, "reference_libelle": ref, "type": lot["type"], "date_attendue": lot["date_banque"], "montant_cts": lot["montant_cts"],
                       "mots": {"remise_cb": ["REMISE", "CB", ref], "depot_especes": ["VERSEMENT", "ESPECES", ref],
                                "remise_cheques": ["REMISE", "CHEQUES", ref]}[lot["type"]],
                       "categorie": {"remise_cb": "ventes_cb", "depot_especes": "ventes_especes",
                                     "remise_cheques": "ventes_cheques"}[lot["type"]]})
    for f in four:
        if f.get("doublon_de") or not f["payee"]:
            continue
        pieces.append({"ref": f["id"], "reference_libelle": f["numero_fournisseur"], "type": "facture_fournisseur", "date_attendue": f["date_paiement"],
                       "montant_cts": -f["ttc_cts"], "mots": f["mots"] + [f["numero_fournisseur"]], "categorie": f["categorie"]})
    for i, (d, m) in enumerate(urssaf, 1):
        pieces.append({"ref": f"DEMO-URSSAF-{i}", "type": "echeancier", "date_attendue": d, "montant_cts": -m,
                       "mots": ["URSSAF", "COTISATIONS"], "categorie": "cotisations_sociales"})
    for i, (d, m) in enumerate(pret, 1):
        pieces.append({"ref": f"DEMO-PRET-{i}", "type": "echeancier", "date_attendue": d, "montant_cts": -m,
                       "mots": ["PRET", "PROFESSIONNEL", "ECHEANCE"], "categorie": "remboursement_pret"})
    pieces_json = [dict(p, date_attendue=p["date_attendue"].isoformat(), mots=[_nrm(x) for x in p["mots"]]) for p in pieces]
    lignes_json = [dict(l, date=l["date"].isoformat()) for l in lignes_banque]
    resultats = rapprocher(lignes_json, pieces_json,
                           REGLES_BANQUE)
    res_par_ligne = {r["ligne"]: r for r in resultats}
    for l in lignes_banque:
        l["rapprochement"] = {k: v for k, v in res_par_ligne[l["id"]].items() if k != "ligne"}

    exceptions: list[dict] = []
    libel_exc = {
        "double_prelevement": ("Abonnement prélevé 2 fois", "Demander le remboursement du doublon au fournisseur."),
        "sans_justificatif": ("Achat par carte sans justificatif", "Retrouver le ticket ou demander la facture."),
        "virement_inconnu": ("Virement reçu d'un tiers inconnu", "Identifier l'expéditeur avant de l'affecter."),
        "ecart_remise_cb": ("Écart entre la remise CB et le total Planity", "Vérifier le terminal et les paiements refusés."),
    }
    for l in lignes_banque:
        r = l["rapprochement"]
        if r["statut"] == "exception":
            titre, action = libel_exc.get(r["type"], ("Ligne non rapprochée", "À examiner."))
            exceptions.append(_mk(id=f"DEMO-X-{len(exceptions) + 1}", type=r["type"], titre=titre, ligne=l["id"],
                                  date=l["date"], libelle=l["libelle"], montant_cts=l["montant_cts"],
                                  detail=r["motif"], ecart_cts=r.get("ecart_cts"), action_proposee=action,
                                  ecran="rapprochement"))
    if facture_double is not None:
        exceptions.append(_mk(id=f"DEMO-X-{len(exceptions) + 1}", type="facture_double", titre="Facture fournisseur reçue en double",
                              ligne=None, date=facture_double["date_import"], libelle=f"{facture_double['fournisseur']} n° {facture_double['numero_fournisseur']}",
                              montant_cts=-facture_double["ttc_cts"], detail=f"Même numéro et même montant que {facture_double['doublon_de']}",
                              ecart_cts=None, action_proposee="Ne payer qu'une fois ; demander l'annulation au fournisseur.",
                              ecran="fournisseurs", facture=facture_double["id"]))
    nb, prem, _ = episodes([{"montant_cts": l["montant_cts"]} for l in lignes_banque], ouverture, SEUIL_TRESO_CTS)
    if prem is not None:
        l = lignes_banque[prem]
        exceptions.append(_mk(id=f"DEMO-X-{len(exceptions) + 1}", type="seuil_tresorerie", titre="Seuil d'alerte de trésorerie franchi",
                              ligne=l["id"], date=l["date"], libelle=l["libelle"], montant_cts=l["solde_cts"],
                              detail=f"Solde {fmt_eur(l['solde_cts'])} sous le seuil de {fmt_eur(SEUIL_TRESO_CTS)}",
                              ecart_cts=None, action_proposee="Décaler une dépense ou anticiper une remise.", ecran="banque",
                              episodes=nb))
    data["exceptions"] = exceptions
    data["pieces"] = pieces_json
    data["lots"] = [dict(l, date_banque=l["date_banque"].isoformat(), envoye=l["ref"] in lots_envoyes) for l in lots.values()]
    data["paiements"] = paiements
    data["factures"] = factures
    data["urssaf_appels"] = [(d, m) for d, m in urssaf]

    # ---- impayés -------------------------------------------------------------------
    impayes = []
    pm = next((p for p in paiements if p.get("remis") is False), None)
    fm = next((f for f in factures if f["origine"] == "acompte_mariage"), None)
    if pm and fm:
        impayes.append(_mk(id="DEMO-IMP-1", type="cheque_non_remis", facture=fm["numero"], tiers=f"{cli_par_id[fm['client']]['prenom']} {cli_par_id[fm['client']]['nom']}",
                           montant_cts=pm["montant_cts"], date=fm["date"], echeance=None,
                           detail=f"Chèque d'acompte mariage reçu le {fm['date'].strftime('%d/%m')} et non remis en banque ({(anchor - fm['date']).days} j).",
                           action_proposee="Remettre le chèque à la prochaine remise.", ecran="relances"))
    ff = next((f for f in factures if f["origine"] == "formation"), None)
    if ff:
        impayes.append(_mk(id="DEMO-IMP-2", type="facture_echue", facture=ff["numero"], tiers="Institut Les Trois Tours",
                           montant_cts=ff["ttc_cts"], date=ff["date"], echeance=ff["echeance"],
                           detail=f"Facture formation échue depuis {(anchor - ff['echeance']).days} j.",
                           action_proposee="Envoyer la relance (brouillon prêt).", ecran="relances"))
    if diff is not None:
        impayes.append(_mk(id="DEMO-IMP-3", type="paiement_differe", facture=diff["numero"],
                           tiers=f"{cli_par_id[diff['client']]['prenom']} {cli_par_id[diff['client']]['nom']}",
                           montant_cts=diff["differe"]["reste_cts"], date=diff["date"], echeance=diff["differe"]["promesse"],
                           detail=f"Reste dû, règlement promis le {diff['differe']['promesse'].strftime('%d/%m')}.",
                           action_proposee="Rappel courtois la veille de la promesse.", ecran="relances"))
    data["impayes"] = impayes

    # ---- provisions ---------------------------------------------------------------------
    mois_rows = []
    for (an, mo) in mois_a_couvrir:
        cle = f"{an}-{mo:02d}"
        fs = [f for f in factures if _mois_cle(f["date"]) == cle and f["origine"] == "ticket"]
        av = avoir["ttc_cts"] if avoir and _mois_cle(avoir["date"]) == cle else 0
        av_ht = avoir["ht_cts"] if avoir and _mois_cle(avoir["date"]) == cle else 0
        av_tva = avoir["tva_cts"] if avoir and _mois_cle(avoir["date"]) == cle else 0
        autres = [f for f in factures if _mois_cle(f["date"]) == cle and f["origine"] != "ticket"]
        ca_ttc = sum(f["ttc_cts"] for f in fs + autres) + av
        ca_ht = sum(f["ht_cts"] for f in fs + autres) + av_ht
        tva_c = sum(f["tva_cts"] for f in fs + autres) + av_tva
        tva_d = sum(f["tva_cts"] for f in four if _mois_cle(f["date"]) == cle and not f.get("doublon_de"))
        mois_rows.append(_mk(mois=cle, partiel=(_mois_cle(debut) == cle and debut.day > 1)
                                     or (_mois_cle(anchor) == cle),
                             nb_tickets=len(fs), ca_ttc_cts=ca_ttc, ca_ht_cts=ca_ht, tva_collectee_cts=tva_c,
                             tva_deductible_cts=tva_d, tva_estimee_cts=max(0, tva_c - tva_d),
                             urssaf_theorique_cts=round(ca_ht * TAUX_URSSAF_DEMO)))
    fen_debut = max(debut, (anchor.replace(day=1) - timedelta(days=1)).replace(day=1))
    en_fen = [m for m in mois_rows if m["mois"] >= _mois_cle(fen_debut)]
    ca_ht_fen = sum(m["ca_ht_cts"] for m in en_fen)
    urs_paye = sum(m for d, m in urssaf if d >= fen_debut)
    urs_brut = round(ca_ht_fen * TAUX_URSSAF_DEMO)
    prov_urssaf = max(0, urs_brut - urs_paye)
    dernier_mois = mois_rows[-1]
    prov_tva = dernier_mois["tva_estimee_cts"]
    data["provisions"] = {
        "taux_urssaf": TAUX_URSSAF_DEMO, "fenetre_debut": fen_debut, "ca_ht_fenetre_cts": ca_ht_fen,
        "urssaf_brute_cts": urs_brut, "urssaf_deja_prelevee_cts": urs_paye, "urssaf_a_provisionner_cts": prov_urssaf,
        "mois_tva": dernier_mois["mois"], "tva_collectee_cts": dernier_mois["tva_collectee_cts"],
        "tva_deductible_cts": dernier_mois["tva_deductible_cts"], "tva_a_provisionner_cts": prov_tva,
        "total_cts": prov_urssaf + prov_tva, "solde_bancaire_cts": solde,
        "tresorerie_disponible_cts": solde - prov_urssaf - prov_tva, "mois": mois_rows,
    }

    # ---- exports Planity simulés --------------------------------------------------------
    def csv_texte(entetes: list[str], lignes: list[list]) -> str:
        buf = io.StringIO()
        w = csv.writer(buf, delimiter=";", lineterminator="\n")
        w.writerow(entetes + ["marque"])
        for l in lignes:
            w.writerow(l + [MARQUE])
        return buf.getvalue()

    ticket_par_rdv = {f["rdv"]: f for f in factures if f.get("rdv")}
    exp_rdv, exp_prest, exp_enc = [], [], []
    for r in rdvs:
        c = cli_par_id[r["client"]]
        p = _PREST[r["code"]]
        exp_rdv.append([r["id"], r["date"].isoformat(), _hhmm(r["debut_min"]), _hhmm(r["fin_min"]), c["id"],
                        f"{c['prenom']} {c['nom'][0]}.", p[1], r["statut"], p[4]])
        f = ticket_par_rdv.get(r["id"])
        if f:
            for l in f["lignes"]:
                if l["type"] == "prestation":
                    exp_prest.append([r["id"], r["date"].isoformat(), l["libelle"], f"{l['ttc_cts'] / 100:.2f}"])
    for p in paiements:
        if p.get("canal") == "planity":
            exp_enc.append([p["facture"], p["date"].isoformat(), p["mode"], f"{p['montant_cts'] / 100:.2f}"])
    data["exports_planity"] = {
        "rendez_vous.csv": csv_texte(["id_rdv", "date", "debut", "fin", "id_cliente", "cliente", "prestation", "statut", "duree_min"], exp_rdv),
        "prestations.csv": csv_texte(["id_rdv", "date", "prestation", "prix_ttc"], exp_prest),
        "encaissements.csv": csv_texte(["ticket", "date", "mode", "montant_ttc"], exp_enc),
    }

    # ---- agenda ------------------------------------------------------------------------------
    agenda: list[dict] = []
    futurs = [d for d in _jours(anchor, anchor + timedelta(days=13)) if est_ouvert(d)]
    rs = random.Random(f"{seed}|{anchor.isoformat()}|agenda")
    for d in futurs:
        ouv, fer = horaires(d)
        cur = ouv + rs.choice([0, 15, 30])
        disponibles = clients[:]
        for _ in range(rs.randint(3, 6)):
            c = rs.choices(disponibles, weights=[x["poids"] for x in disponibles])[0]
            disponibles.remove(c)
            p = _PREST[rs.choices(list(SEGMENTS[c["segment"]]), weights=list(SEGMENTS[c["segment"]].values()))[0]]
            if cur + p[4] > fer:
                continue
            agenda.append(_mk(type="rdv", date=d, debut=_hhmm(cur), fin=_hhmm(cur + p[4]), debut_min=cur, fin_min=cur + p[4],
                              titre=f"{c['prenom']} {c['nom'][0]}. : {p[1]}", client=c["id"], statut="confirmé"))
            cur += p[4] + rs.choice([5, 10, 15])
    # échéances
    def echeance(d: date, titre: str, ecran: str, montant: int | None = None):
        if anchor <= d <= anchor + timedelta(days=13):
            agenda.append(_mk(type="echeance", date=d, debut=None, fin=None, titre=titre, montant_cts=montant, ecran=ecran))

    for an, mo in sorted({(d.year, d.month) for d in _jours(anchor, anchor + timedelta(days=13))}):
        for fournisseur, j, ht, cat, mode, delai, lib, mots, tva in mensuels:
            d = jour_mois(an, mo, j)
            if d is not None:
                echeance(d, f"Prélèvement : {fournisseur.replace(' [DEMO]', '')}", "fournisseurs", -_ttc_depuis_ht(ht, tva)[0])
        d = jour_mois(an, mo, 20)
        if d is not None:
            echeance(d, "Prélèvement URSSAF (appel provisionnel)", "provisions", -urssaf[-1][1] if urssaf else None)
        d = jour_mois(an, mo, 10)
        if d is not None:
            echeance(d, "Échéance du prêt professionnel", "banque", -21400)
    for im in impayes:
        if im["echeance"] and anchor <= im["echeance"] <= anchor + timedelta(days=13):
            echeance(im["echeance"], f"Promesse de paiement : {im['tiers']}", "relances", im["montant_cts"])
    echeance(_prochain_ouvert(anchor), "Remettre le chèque d'acompte mariage en banque", "relances", 30000)
    echeance(_prochain_ouvert(anchor + timedelta(days=2)), "Relancer le devis mariage (sans réponse)", "relances")
    for marque in ("Keune", "American Crew"):
        nb_reassort = sum(s["alerte"] and s["marque"] == marque for s in stocks)
        if nb_reassort:
            echeance(_prochain_ouvert(anchor + timedelta(days=3)),
                     f"Préparer le réassort {marque} ({nb_reassort} réf.)", "stocks")
    echeance(_prochain_ouvert(anchor + timedelta(days=1)), "Envoyer le dossier du mois au comptable", "brouillons")
    agenda.sort(key=lambda a: (a["date"], a["debut_min"] if a.get("debut_min") is not None else -1, a["titre"]))
    data["agenda"] = agenda

    # ---- brouillons -------------------------------------------------------------------------------
    alertes = [s for s in stocks if s["alerte"]]
    ex = {e["type"]: e for e in exceptions}
    clienteg = clients[3]
    creneaux = creneaux_libres(agenda, _prochain_ouvert(anchor + timedelta(days=2)))
    dr = []

    def brouillon(sujet: str, dest: str, corps: str, lien: str, categorie: str):
        dr.append(_mk(id=f"DEMO-B-{len(dr) + 1}", categorie=categorie, a=dest, objet=sujet, corps=corps,
                      statut="brouillon", envoye=False, ecran="brouillons", lie_a=lien))

    brouillon(f"Votre rendez-vous : créneaux disponibles", clienteg["email"],
              f"Bonjour {clienteg['prenom']},\n\nMerci pour votre message. Je peux vous proposer : "
              + (", ".join(f"{c['jour']} à {c['debut']}" for c in creneaux[:3]) or "contactez-moi pour un créneau")
              + ".\nPour une coupe boucles, pensez à venir cheveux lavés de la veille, sans brushing.\n\nÀ bientôt,\nLaura\nÉcrin de Nuances [DEMO]",
              "agenda", "reponse_cliente")
    if ff:
        brouillon(f"Facture {ff['numero']} échue", "contact@lestroistours.exemple.invalid",
                  f"Bonjour,\n\nSauf erreur de notre part, la facture {ff['numero']} de {fmt_eur(ff['ttc_cts'])} TTC, "
                  f"échue le {ff['echeance'].strftime('%d/%m/%Y')}, reste à régler. Merci de procéder au virement ou de me dire si un point bloque.\n\n"
                  "Cordialement,\nLaura Godet, Écrin de Nuances [DEMO]", ff["numero"], "relance_impaye")
    if diff is not None:
        cd = cli_par_id[diff["client"]]
        brouillon("Petit rappel pour votre règlement", f"{_nrm(cd['prenom']).lower()}.{_nrm(cd['nom']).lower()}@exemple.invalid",
                  f"Bonjour {cd['prenom']},\n\nUn petit rappel : il reste {fmt_eur(diff['differe']['reste_cts'])} à régler pour votre prestation du "
                  f"{diff['date'].strftime('%d/%m')}, comme convenu le {diff['differe']['promesse'].strftime('%d/%m')}.\nÀ très vite,\nLaura [DEMO]",
                  diff["numero"], "relance_impaye")
    sj = ex.get("sans_justificatif")
    if sj:
        brouillon("Demande de justificatif", "service-client@amazon-demo.exemple.invalid",
                  f"Bonjour,\n\nPouvez-vous m'envoyer la facture de l'achat du {sj['date'].strftime('%d/%m/%Y')} de {fmt_eur(-sj['montant_cts'])} ?\n"
                  "Merci d'avance.\nLaura Godet, Écrin de Nuances [DEMO]", sj["ligne"], "justificatif")
    nb_exc = len(exceptions)
    brouillon(f"Dossier du mois : {nb_exc} points à valider", "cabinet@comptable-demo.exemple.invalid",
              "Bonjour,\n\nVoici le dossier du mois (exports Planity, relevé, justificatifs). Trois questions :\n"
              "1. Confirmez-vous mon régime (EI au réel simplifié) et la TVA à 20 % ?\n"
              f"2. Le miroir d'appoint ({fmt_eur(mir['ht_cts'])} HT) passe-t-il bien en charge (seuil 500 € HT) ?\n"
              "3. Quel taux de provision pour les cotisations ? J'utilise 22 % en attendant votre retour.\n\n"
              "Merci,\nLaura Godet [DEMO]", "provisions", "comptable")
    lignes_cmd = "\n".join(f"- {s['nom']} ({s['sku']}) : {_arrondi_pack(max(1, 2 * s['seuil'] - s['quantite']), s['conditionnement'])} {s['unite']}(s)"
                           for s in alertes if s["marque"] == "Keune") or "- (aucune référence Keune en alerte)"
    brouillon("Commande de réassort Keune", "commandes@keune-demo.exemple.invalid",
              f"Bonjour,\n\nMerci de préparer cette commande :\n{lignes_cmd}\n\nLivraison au salon, 41 rue de la Corderie, 16000 Angoulême.\n"
              "Laura Godet [DEMO]", "stocks", "reassort")
    dd = ex.get("double_prelevement")
    if dd:
        brouillon("Prélèvement en double de l'abonnement", "support@planity-demo.exemple.invalid",
                  f"Bonjour,\n\nMon abonnement a été prélevé deux fois le mois dernier ({fmt_eur(-dd['montant_cts'])}). "
                  "Pouvez-vous rembourser le doublon ?\nMerci,\nLaura Godet, Écrin de Nuances [DEMO]", dd["ligne"], "fournisseur")
    brouillon("Votre devis coiffure mariage", "mariage.devis@exemple.invalid",
              "Bonjour,\n\nJe reviens vers vous au sujet du devis envoyé il y a quelques jours pour la coiffure de mariage. "
              "Avez-vous eu le temps de le regarder ? Je bloque la date pour vous jusqu'à la fin de la semaine.\nLaura [DEMO]",
              "DEMO-DEVIS-M1", "relance_devis")
    data["brouillons"] = dr

    # ---- relances -----------------------------------------------------------------------------------
    relances = []
    for im in impayes:
        relances.append(_mk(id=f"DEMO-REL-{len(relances) + 1}", type="impaye", reference=im["facture"], tiers=im["tiers"],
                            montant_cts=im["montant_cts"], depuis=im["date"], detail=im["detail"], brouillon=None))
    relances.append(_mk(id=f"DEMO-REL-{len(relances) + 1}", type="devis", reference="DEMO-DEVIS-M1", tiers="Mariage (2 invitées + mariée)",
                        montant_cts=64000, depuis=anchor - timedelta(days=9), detail="Devis coiffure mariage envoyé, sans réponse.", brouillon=None))
    relances.append(_mk(id=f"DEMO-REL-{len(relances) + 1}", type="devis", reference="DEMO-DEVIS-F1", tiers="Institut Les Trois Tours",
                        montant_cts=57600, depuis=anchor - timedelta(days=14), detail="Devis formation (2e journée) envoyé, sans réponse.", brouillon=None))
    for r in relances:
        if r["type"] == "impaye":
            r["brouillon"] = next((b["id"] for b in dr if b["lie_a"] == r["reference"]), None)
        elif r["reference"] == "DEMO-DEVIS-M1":
            r["brouillon"] = next((b["id"] for b in dr if b["lie_a"] == "DEMO-DEVIS-M1"), None)
    data["relances"] = relances
    return data


def creneaux_libres(agenda: list[dict], d: date, minutes: int = 60) -> list[dict]:
    """Créneaux libres d'au moins `minutes` un jour d'ouverture, d'après les rendez-vous de l'agenda."""
    if not est_ouvert(d):
        return []
    ouv, fer = horaires(d)
    occ = sorted((a["debut_min"], a["fin_min"]) for a in agenda if a["type"] == "rdv" and a["date"] == d)
    res, cur = [], ouv
    for deb, fn in occ + [(fer, fer)]:
        if deb - cur >= minutes:
            res.append({"date": d.isoformat(), "jour": f"{JOURS[d.weekday()]} {d.day} {MOIS[d.month - 1]}",
                        "debut": _hhmm(cur), "fin": _hhmm(deb), "duree_min": deb - cur})
        cur = max(cur, fn + 5)
    return res


# --------------------------------------------------------------------------- Sections JSON et agent de démo

def _json(v):
    """Copie pour transport : dates ISO, montants en euros, marque sur chaque objet."""
    if isinstance(v, dict):
        return {**{k.removesuffix("_cts"): _eur(x) if k.endswith("_cts") and x is not None else _json(x)
                   for k, x in v.items()}, "marque_demo": MARQUE}
    if isinstance(v, (list, tuple)):
        return [_json(x) for x in v]
    if isinstance(v, date):
        return v.isoformat()
    return v


def _briefing(data: dict, faites: set[str]) -> dict:
    p = data["provisions"]
    exceptions = [e for e in data["exceptions"] if e["id"] not in faites]
    priorites = [e for e in exceptions if e["type"] in ("seuil_tresorerie", "double_prelevement", "sans_justificatif")]
    cap = (priorites or exceptions or [{"titre": "Préparer le dossier du mois", "ecran": "brouillons"}])[0]
    return {
        "date": data["anchor"], "exceptions_a_traiter": len(exceptions), "impayes": len(data["impayes"]),
        "alertes_stock": sum(s["alerte"] for s in data["stocks"]),
        "rdvs_du_jour": sum(a["type"] == "rdv" and a["date"] == data["anchor"] for a in data["agenda"]),
        "tresorerie_disponible_cts": p["tresorerie_disponible_cts"], "cap_du_jour": cap["titre"],
        "lien_cap_du_jour": ECRANS[cap["ecran"]],
    }


def section(data: dict, nom: str, *, actions=(), approbations=(), journal=()) -> dict:
    """Projection JSON non mutante. Une section inconnue lève KeyError."""
    ventes = {"factures": data["factures"], "avoir": data["avoir"], "clients": data["clients"],
              "paiements": data["paiements"], "mois": data["provisions"]["mois"],
              "catalogue": [dict(code=c, libelle=l, famille=f, prix_public_ttc_cts=p, prix_minimum=f in ("balayage", "supplement_balayage"))
                            for c, l, f, p, _ in PRESTATIONS]}
    sections = {
        "entreprise": ENTREPRISE,
        "ventes": ventes,
        "banque": data["banque"],
        "rapprochement": {"lignes": data["banque"]["lignes"], "pieces": data["pieces"], "lots": data["lots"],
                          "exceptions": [dict(e, traitee=e["id"] in actions) for e in data["exceptions"]]},
        "fournisseurs": {"factures": data["fournisseurs"]},
        "stocks": {"references": data["stocks"], "mouvements": data["mouvements_stock"], "date_inventaire": data["date_inventaire"]},
        "immobilisations": {"immobilisations": data["immobilisations"], "exercice": data["exercice"],
                             "charge_sous_seuil": data["charge_sous_seuil"]},
        "provisions": dict(data["provisions"], hypothese="Taux URSSAF de démonstration et EI au réel simplifié avec TVA 20 % : à confirmer avec le comptable."),
        "brouillons": {"brouillons": [dict(b, statut="approuve" if b["id"] in approbations else "brouillon")
                                     for b in data["brouillons"]]},
        "relances": {"impayes": data["impayes"], "relances": data["relances"]},
        "agenda": {"evenements": data["agenda"], "du": data["anchor"], "au": data["anchor"] + timedelta(days=13)},
        "briefing": _briefing(data, set(actions)),
        "journal": {"evenements": list(journal)},
        "exports": {"simulation": "Colonnes fictives : ne présume pas du format officiel Planity.", "csv": data["exports_planity"]},
    }
    return _json({"section": nom, "lien": ECRANS.get(nom), "du": data["debut"], "au": data["fin"], **sections[nom]})


def repondre(data: dict, question: str, *, actions=(), approbations=()) -> dict:
    """Classe des intentions par mots-clés. Lecture seule : aucun texte n'est exécuté ou persisté."""
    q = _nrm(question)
    solde = data["banque"]["solde_cts"]
    p = data["provisions"]
    if re.search(r"\b(URSSAF|TVA|PROVISIONS?|TRESORERIE|SOLDE)\b", q) and not re.search(r"RAPPROCH|CATEGORIS|EXCEPTIONS?", q):
        nom = "provisions"
        mois = p["mois"][-1]
        texte = (f"CA facturé HT ({_mois_lisible(mois['mois'])}) : {fmt_eur(mois['ca_ht_cts'])}. Solde bancaire : {fmt_eur(solde)}. "
                 f"Réserve URSSAF : {fmt_eur(p['urssaf_a_provisionner_cts'])} (hypothèse {p['taux_urssaf']:.0%} du CA HT depuis {p['fenetre_debut']:%d/%m}, appels déjà payés déduits). "
                 f"TVA estimée ({_mois_lisible(p['mois_tva'])}) : {fmt_eur(p['tva_a_provisionner_cts'])}. "
                 f"Trésorerie réellement disponible : {fmt_eur(p['tresorerie_disponible_cts'])}. Régime et taux à confirmer avec le comptable.")
    elif re.search(r"RAPPROCH|RELEVE|CATEGORIS|EXCEPTIONS?|BANQUE|REMISE CB|ANOMALIES?", q):
        nom = "rapprochement"
        lignes = data["banque"]["lignes"]
        mois_demande = next((i for i, nom_mois in enumerate(MOIS, 1) if _nrm(nom_mois) in _tokens(q)), None)
        if mois_demande:
            lignes = [l for l in lignes if l["date"].month == mois_demande]
        n = sum(l["rapprochement"]["statut"] == "rapproche" for l in lignes)
        exc = [e for e in data["exceptions"] if not mois_demande or e["date"].month == mois_demande]
        nc = sum(e["id"] not in actions for e in exc)
        texte = (f"{n} lignes rapprochées ou classées sur {len(lignes)}. {len(exc)} exceptions, dont {nc} à traiter. "
                 + " ; ".join(f"{e['titre']} ({e['date']:%d/%m})" for e in exc))
    elif re.search(r"\b(CA|VENTES?|TICKETS?|ENCAISSEMENTS?|CHIFFRE D.AFFAIRES)\b", q):
        nom = "ventes"
        mois_demande = next((i for i, m in enumerate(MOIS, 1) if _nrm(m) in _tokens(q)), None)
        rows = [r for r in p["mois"] if not mois_demande or int(r["mois"][-2:]) == mois_demande]
        if "DU MOIS" in q and not mois_demande:
            rows = rows[-1:]
        texte = "; ".join(f"{_mois_lisible(r['mois'])} : {fmt_eur(r['ca_ttc_cts'])} TTC (facturé, avoir déduit)" for r in rows)
        texte = texte or "Mois hors de la période de démo."
    elif re.search(r"STOCK|REASSORT|INVENTAIRE|KEUNE", q):
        nom = "stocks"
        stocks = data["stocks"]
        alertes = [s for s in stocks if s["alerte"]]
        texte = (f"{len(stocks)} références, valorisées {fmt_eur(sum(s['valeur_cts'] for s in stocks))} HT au coût moyen. "
                 f"{len(alertes)} à réassortir : " + ", ".join(s["sku"] for s in alertes)
                 + f". {sum(bool(s['ecart_inventaire']) for s in stocks)} écart d'inventaire.")
    elif re.search(r"IMMOBILISATION|AMORTISSEMENT|VAPOZONE", q):
        nom = "immobilisations"
        immos = data["immobilisations"]
        texte = (f"{len(immos)} immobilisations. Dotation {data['exercice']} : {fmt_eur(sum(i['dotation_cts'] for i in immos))}. "
                 f"Achat sous le seuil de charge de {fmt_eur(SEUIL_CHARGE_HT_CTS)} HT : "
                 f"{fmt_eur(data['charge_sous_seuil']['ht_cts'])} HT, traitement à confirmer avec le comptable.")
    elif re.search(r"BROUILLON|COURRIEL|\bMAILS?\b", q):
        nom = "brouillons"
        texte = f"{len(data['brouillons'])} brouillons, {len(approbations)} approuvés en simulation. Aucun envoi possible."
    elif re.search(r"IMPAY|RELANC|DEVIS|CHEQUE NON REMIS", q):
        nom = "relances"
        texte = (f"{len(data['impayes'])} règlements à suivre, total {fmt_eur(sum(i['montant_cts'] for i in data['impayes']))}, "
                 f"dont un chèque d'acompte reçu mais non remis. {sum(r['type'] == 'devis' for r in data['relances'])} devis à relancer.")
    elif re.search(r"AGENDA|CRENEAUX?|RENDEZ.VOUS|\bRDV\b", q):
        nom = "agenda"
        jour = next((i for i, j in enumerate(JOURS) if _nrm(j) in _tokens(q)), None)
        d = data["anchor"]
        if jour is not None:
            d += timedelta(days=(jour - d.weekday()) % 7)
        elif "DEMAIN" in _tokens(q):
            d += timedelta(days=1)
        else:
            d = _prochain_ouvert(d)
        libres = creneaux_libres(data["agenda"], d)
        texte = f"{JOURS[d.weekday()].capitalize()} {d:%d/%m} : "
        if not est_ouvert(d):
            texte += "salon fermé."
        elif not libres:
            texte += "pas de créneau libre d'une heure."
        else:
            texte += "; ".join(f"{c['debut']}–{c['fin']}" for c in libres)
    elif re.search(r"EXPORT|CSV", q):
        nom = "exports"
        texte = f"{len(data['exports_planity'])} exports Planity simulés : rendez-vous, prestations et encaissements."
    elif re.search(r"JOURNAL|AUDIT", q):
        nom = "journal"
        texte = f"{len(actions)} actions marquées faites, {len(approbations)} brouillons approuvés. Aucun envoi."
    else:
        nom = "briefing"
        b = _briefing(data, set(actions))
        texte = (f"Cap du jour : {b['cap_du_jour']}. {b['exceptions_a_traiter']} exceptions à traiter, "
                 f"{b['rdvs_du_jour']} rendez-vous aujourd'hui, {b['alertes_stock']} références à réassortir. "
                 "Je peux aussi détailler le relevé, les provisions, les relances, les brouillons ou l'agenda.")
    return _mk(intention=nom, texte=f"{MARQUE} {texte}", lien=ECRANS[nom])


class DemoInactive(RuntimeError):
    """Aucune session consultable ; l'interface doit sortir du mode démo."""


class DemoLaura:
    """Session unique par fichier SQLite dédié, fourni par l'intégrateur.

    Lui seul contrôle les droits d'accès et choisit un chemin distinct du store Atlas.
    À la sortie ou au premier accès après 2 h : purge de l'ancre et des actions ; seul
    le journal minimal de bascule demeure. Les données métier ne sont jamais persistées.
    `horloge` retourne des secondes Unix (injectable pour les tests).
    """

    def __init__(self, chemin: str | Path, *, horloge=time.time):
        self.chemin = Path(chemin)
        self.horloge = horloge
        with closing(sqlite3.connect(self.chemin)) as db, db:
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            if tables - {"demo_session", "demo_actions", "demo_bascules"}:
                raise ValueError("La démo requiert un fichier SQLite dédié.")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS demo_session (
                    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
                    ancre TEXT NOT NULL, expire_a REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS demo_actions (
                    type TEXT NOT NULL, reference TEXT NOT NULL, instant REAL NOT NULL,
                    PRIMARY KEY (type, reference)
                );
                CREATE TABLE IF NOT EXISTS demo_bascules (
                    id INTEGER PRIMARY KEY, evenement TEXT NOT NULL, instant REAL NOT NULL
                );
            """)

    def _transaction(self, lecture):
        with closing(sqlite3.connect(self.chemin)) as db, db:
            db.execute("PRAGMA secure_delete = ON")
            db.execute("BEGIN IMMEDIATE")
            now = self.horloge()
            row = db.execute("SELECT ancre, expire_a FROM demo_session").fetchone()
            expire = row is not None and now >= row[1]
            if expire:
                self._purger(db, "expiration", row[1])
                row = None
            return lecture(db, row, now, expire)

    @staticmethod
    def _purger(db, evenement, instant):
        db.execute("DELETE FROM demo_actions")
        db.execute("DELETE FROM demo_session")
        db.execute("INSERT INTO demo_bascules (evenement, instant) VALUES (?, ?)", (evenement, instant))

    @staticmethod
    def _etat(db, row):
        if row is None:
            derniere = db.execute("SELECT evenement FROM demo_bascules ORDER BY id DESC LIMIT 1").fetchone()
            statut = "expire" if derniere == ("expiration",) else "inactif"
            return _mk(statut=statut, actif=False, actions_faites=[], brouillons_approuves=[])
        actions = db.execute("SELECT type, reference FROM demo_actions ORDER BY reference").fetchall()
        return _mk(statut="actif", actif=True, ancre=row[0], expire_a=row[1],
                   actions_faites=[ref for t, ref in actions if t == "action_faite"],
                   brouillons_approuves=[ref for t, ref in actions if t == "brouillon_approuve"])

    def etat(self) -> dict:
        return self._transaction(lambda db, row, now, expire: self._etat(db, row))

    def activer(self, ancre: date | None = None) -> dict:
        ancre = ancre or date.today()
        if isinstance(ancre, datetime):
            ancre = ancre.date()

        def activer(db, row, now, expire):
            if row is None:
                row = (ancre.isoformat(), now + DUREE_DEMO_S)
                db.execute("INSERT INTO demo_session VALUES (1, ?, ?)", row)
                db.execute("INSERT INTO demo_bascules (evenement, instant) VALUES ('activation', ?)", (now,))
            return self._etat(db, row)
        return self._transaction(activer)

    def quitter(self) -> dict:
        def quitter(db, row, now, expire):
            if row is not None:
                self._purger(db, "sortie", now)
            return self._etat(db, None)
        return self._transaction(quitter)

    def _active(self, operation):
        def active(db, row, now, expire):
            return None if row is None else operation(db, row, now)
        resultat = self._transaction(active)
        if resultat is None:
            # Lever hors de la transaction pour ne pas annuler une éventuelle purge.
            raise DemoInactive("La session de démonstration n'est pas active.")
        return resultat

    def _marquer(self, type_action, reference, collection):
        def marquer(db, row, now):
            data = generer(date.fromisoformat(row[0]))
            if reference not in {r["id"] for r in data[collection]}:
                raise KeyError(reference)
            db.execute("INSERT OR IGNORE INTO demo_actions VALUES (?, ?, ?)", (type_action, reference, now))
            return self._etat(db, row)
        return self._active(marquer)

    def traiter_exception(self, reference: str) -> dict:
        return self._marquer("action_faite", reference, "exceptions")

    def approuver_brouillon(self, reference: str) -> dict:
        """Simulation uniquement ; ne fournit ni file d'envoi ni fonction de transmission."""
        return self._marquer("brouillon_approuve", reference, "brouillons")

    def journal(self) -> dict:
        """Accessible après purge : bascules sans contenu ; actions seulement tant que la démo est active."""
        def journal(db, row, now, expire):
            events = [_mk(type=t, instant=i) for t, i in db.execute("SELECT evenement, instant FROM demo_bascules ORDER BY id")]
            events += [_mk(type=t, instant=i, reference=r) for t, r, i in db.execute("SELECT type, reference, instant FROM demo_actions ORDER BY instant, reference")]
            return _mk(section="journal", lien=ECRANS["journal"], evenements=sorted(events, key=lambda a: a["instant"]))
        return self._transaction(journal)

    def section(self, nom: str) -> dict:
        if nom == "journal":
            return self.journal()
        etat = self.etat()
        if not etat["actif"]:
            raise DemoInactive("La session de démonstration n'est pas active.")
        return section(generer(date.fromisoformat(etat["ancre"])), nom,
                       actions=etat["actions_faites"], approbations=etat["brouillons_approuves"])

    def repondre(self, question: str) -> dict:
        etat = self.etat()
        if not etat["actif"]:
            raise DemoInactive("La session de démonstration n'est pas active.")
        return repondre(generer(date.fromisoformat(etat["ancre"])), question,
                        actions=etat["actions_faites"], approbations=etat["brouillons_approuves"])

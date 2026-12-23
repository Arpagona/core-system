"""PME industrielle fictive et vivante — moteur de démonstration pour l'instance Atlas.

Rien ici ne parle au réseau, au courrier, au paiement ni aux bases réelles.
Bibliothèque standard seulement. Chaque jour simulé produit des événements cohérents
(devis → commande → production → facture → anomalie), rangés dans un fichier SQLite
dédié fourni par l'intégrateur. Tout ce qui est fictif porte la marque « [DÉMO] ».

Principes :
- déterministe : même graine et même jour donnent le même contenu ;
- quotidien idempotent : une journée n'est écrite qu'une fois (clé primaire date) ;
- effets externes toujours simulés : un brouillon reste « à valider » puis passe
  « ENVOYE_SIMULE » par une validation humaine, sans aucun envoi ;
- journal : chaque ajout de jour, déclenchement réel, validation, agent, instantané
  et rejeu laisse une trace horodatée ;
- instantané / rejeu : le rejeu travaille sur une COPIE jetable de la base, jamais
  sur la chronologie réelle.
"""
from __future__ import annotations

import hashlib
import json
import random
import re
import shutil
import sqlite3
import tempfile
import time
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

MARQUE = "[DÉMO]"
SEED_DEFAUT = 20261223
HEURE_DEFAUT = "06:30"
FUSEAU = "Europe/Paris"
JOURS_MAX = 15
TVA_TAUX = 20

ENTREPRISE = {
    "marque_demo": MARQUE,
    "nom": "Métallerie des Deux Ponts",
    "forme": "SAS fictive — 18 salariés",
    "secteur": "Usinage et tôlerie de précision",
    "site": "Zone des Deux Ponts (adresse fictive)",
    "clients": ["Aéroval Systèmes", "Transrail Technologie", "Hydroval Fluides"],
    "fournisseurs": ["Métallia Approvisionnements", "Outillage Perrin", "Traitements Val d'Oise"],
    "avertissement": "MODE DÉMO : entreprise et données fictives [DÉMO]. Aucun envoi, paiement ou publication.",
}

JOURS_SEMAINE = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
        "septembre", "octobre", "novembre", "décembre"]

PIECES = [
    ("flasques usinées AV-220", "inox 316L"),
    ("brides inox 304L", "inox 304L"),
    ("supports de capteur SC-14", "alu 6060"),
    ("bagues de centrage BC-6", "acier 42CD4"),
    ("carters soudés CT-8", "tôle inox 2 mm"),
]

CLIENTS_ARC = ["Aéroval Systèmes", "Transrail Technologie", "Hydroval Fluides"]

INSTRUCTIONS_AGENT = (
    "Tu es le copilote d'une PME industrielle FICTIVE de démonstration. "
    "Rédige une note de pilotage courte (3 à 5 puces, 120 mots maximum) : ce qui est arrivé, "
    "le risque principal, la prochaine action. Aucune donnée réelle. "
    "Aucun envoi, paiement ou publication. Termine par « Simulation uniquement. »"
)

STATUTS_LIBELLES = {
    "A_CHIFFRER": "À chiffrer", "A_VALIDER": "À valider (simulé)", "ENVOYE_SIMULE": "Envoyé — simulé",
    "ACCEPTE": "Accepté", "REFUSE": "Refusé", "CONFIRMEE": "Confirmée", "EN_COURS": "En cours",
    "EN_ATTENTE_MATIERE": "Attente matière", "ARRETE_PANNE": "Arrêté (panne)", "TERMINE": "Terminé",
    "OUVERTE": "Ouverte", "DIAGNOSTIQUEE": "Diagnostiquée", "RESOLUE": "Résolue",
    "EMISE": "Émise", "PAYEE": "Payée", "RETARD": "En retard",
}


class DemoPmeErreur(RuntimeError):
    """Opération refusée ou impossible (document inconnu, entrée invalide…)."""


def _eur(centimes: int) -> str:
    signe = "-" if centimes < 0 else ""
    v = abs(int(centimes))
    entier, dec = divmod(v, 100)
    return f"{signe}{entier:,}".replace(",", " ") + f",{dec:02d} €"


def _hhmm_ok(v: str) -> bool:
    return bool(re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", v or ""))


def _date_longue(d: date) -> str:
    return f"{JOURS_SEMAINE[d.weekday()]} {d.day} {MOIS[d.month - 1]} {d.year}"


SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS jours (
    date TEXT PRIMARY KEY, numero INTEGER NOT NULL, mode TEXT NOT NULL,
    produit_le REAL NOT NULL, resume TEXT NOT NULL, payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS documents (
    ref TEXT PRIMARY KEY, type TEXT NOT NULL, libelle TEXT NOT NULL, statut TEXT NOT NULL,
    date_creation TEXT NOT NULL, date_maj TEXT NOT NULL, payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS evenements (
    id INTEGER PRIMARY KEY AUTOINCREMENT, cle TEXT NOT NULL UNIQUE, date TEXT NOT NULL,
    type TEXT NOT NULL, titre TEXT NOT NULL, detail TEXT NOT NULL, mode TEXT NOT NULL,
    scene INTEGER NOT NULL DEFAULT 0, effet_externe INTEGER NOT NULL DEFAULT 0,
    statut TEXT NOT NULL DEFAULT 'info', reference TEXT, payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS journal (
    id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, kind TEXT NOT NULL,
    date_simulee TEXT, mode TEXT, detail TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS validations (
    id INTEGER PRIMARY KEY AUTOINCREMENT, evenement_id INTEGER NOT NULL UNIQUE,
    decision TEXT NOT NULL, par TEXT NOT NULL, at TEXT NOT NULL, note TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS scenes (
    id INTEGER PRIMARY KEY AUTOINCREMENT, cle TEXT NOT NULL UNIQUE, date TEXT NOT NULL,
    ordre INTEGER NOT NULL, titre TEXT NOT NULL, narration TEXT NOT NULL,
    ecran TEXT NOT NULL, angle TEXT NOT NULL, evenement_id INTEGER
);
CREATE TABLE IF NOT EXISTS instantanes (
    nom TEXT PRIMARY KEY, at TEXT NOT NULL, etat TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS agents (
    id INTEGER PRIMARY KEY AUTOINCREMENT, cle TEXT NOT NULL UNIQUE, date TEXT NOT NULL,
    statut TEXT NOT NULL, run_id TEXT, demande TEXT NOT NULL, reponse TEXT,
    erreur TEXT, at TEXT, termine_le TEXT
);
"""

TABLES_ETAT = ("meta", "jours", "documents", "evenements", "journal", "validations", "scenes", "agents")


# --------------------------------------------------------------------------- le monde

def _devis_montant(qte: int, pu_centimes: int) -> int:
    return qte * pu_centimes


def _evenements_arc(numero: int, date_iso: str) -> list[dict]:
    """Jours 1 à 6 : la trame d'histoire, cohérente et lisible en démo."""
    j = numero
    if j == 1:
        return [
            {"type": "demande_devis", "titre": "Demande de devis — Aéroval Systèmes",
             "detail": "240 flasques usinées AV-220 en inox 316L. Réponse attendue sous 48 h.",
             "docs": [{"ref": "DEVIS-2026-041", "type": "devis", "libelle": "Devis Aéroval — 240 flasques AV-220",
                       "statut": "A_CHIFFRER", "payload": {"client": "Aéroval Systèmes", "qte": 240,
                                                             "piece": "flasques usinées AV-220",
                                                             "matiere": "inox 316L"}}],
             "scene": {"titre": "Une demande de devis entre",
                       "narration": "Aéroval demande 240 flasques. Le copilote prépare le chiffrage.",
                       "ecran": "devis", "angle": "vertical"}},
            {"type": "production", "titre": "OF-2026-207 en cours — 40 %",
             "detail": "80 supports SC-14 pour Transrail Technologie. Échéance à J+4.",
             "docs": [{"ref": "OF-2026-207", "type": "of", "libelle": "OF-2026-207 — 80 supports SC-14",
                       "statut": "EN_COURS", "payload": {"client": "Transrail Technologie",
                                                          "avancement": 40, "qte": 80}}]},
        ]
    if j == 2:
        return [
            {"type": "devis_etabli", "titre": "Devis 2026-041 prêt à partir",
             "detail": "240 flasques AV-220 : 18 480 € HT, validité 30 jours, délai 3 semaines.",
             "effet_externe": {"doc_ref": "DEVIS-2026-041", "statut_apres": "ENVOYE_SIMULE",
                               "brouillon_sujet": "Votre devis 2026-041 — 240 flasques AV-220",
                               "brouillon_dest": "achats@aeroval.invalid",
                               "brouillon_corps": "Madame, Monsieur,\n\nVeuillez trouver notre devis 2026-041 : "
                                                  "240 flasques AV-220 en inox 316L, 18 480 € HT, délai 3 semaines.\n\n"
                                                  "Ceci est une SIMULATION de démonstration : aucun message n'est envoyé."},
             "docs": [{"ref": "DEVIS-2026-041", "type": "devis", "libelle": "Devis Aéroval — 240 flasques AV-220",
                       "statut": "A_VALIDER", "payload": {"client": "Aéroval Systèmes", "qte": 240,
                                                           "montant_ht_cents": 1848000, "delai_jours": 21}}],
             "scene": {"titre": "Le devis est chiffré, l'envoi attend une validation",
                       "narration": "18 480 € HT pour 240 flasques. Rien ne part sans accord humain.",
                       "ecran": "devis", "angle": "vertical"}},
        ]
    if j == 3:
        return [
            {"type": "commande_recue", "titre": "Commande CMD-2026-118 confirmée",
             "detail": "Aéroval confirme le devis 2026-041 : 240 flasques, 18 480 € HT.",
             "docs": [{"ref": "DEVIS-2026-041", "type": "devis", "libelle": "Devis Aéroval — 240 flasques AV-220",
                       "statut": "ACCEPTE", "payload": {}},
                      {"ref": "CMD-2026-118", "type": "commande", "libelle": "Commande Aéroval — 240 flasques AV-220",
                       "statut": "CONFIRMEE", "payload": {"client": "Aéroval Systèmes", "qte": 240,
                                                           "montant_ht_cents": 1848000}}]},
            {"type": "panne_machine", "titre": "Panne du centre d'usinage CN-2",
             "detail": "Broche immobilisée (capteur de position). OF-2026-207 arrêté, décalage estimé à 2 jours.",
             "docs": [{"ref": "PANNE-2026-014", "type": "panne", "libelle": "CN-2 — capteur de position broche",
                       "statut": "OUVERTE", "payload": {"machine": "CN-2", "impact_jours": 2}},
                      {"ref": "OF-2026-207", "type": "of", "libelle": "OF-2026-207 — 80 supports SC-14",
                       "statut": "ARRETE_PANNE", "payload": {"avancement": 45}}],
             "scene": {"titre": "La panne du centre d'usinage",
                       "narration": "CN-2 est à l'arrêt. L'ordre de fabrication 207 glisse de deux jours.",
                       "ecran": "production", "angle": "horizontal"}},
            {"type": "production", "titre": "OF-2026-208 ouvert — 240 flasques",
             "detail": "Nouvel ordre pour la commande Aéroval. Démarrage prévu dès livraison matière.",
             "docs": [{"ref": "OF-2026-208", "type": "of", "libelle": "OF-2026-208 — 240 flasques AV-220",
                       "statut": "EN_ATTENTE_MATIERE", "payload": {"client": "Aéroval Systèmes",
                                                                   "avancement": 0, "qte": 240}}]},
        ]
    if j == 4:
        return [
            {"type": "retard_fournisseur", "titre": "Retard fournisseur — Métallia Approvisionnements",
             "detail": "Barre inox 316L livrée avec 5 jours de retard. OF-2026-208 reste en attente matière.",
             "docs": [{"ref": "ALERTE-2026-021", "type": "alerte",
                       "libelle": "Retard 5 j — inox 316L (Métallia)",
                       "statut": "OUVERTE", "payload": {"fournisseur": "Métallia Approvisionnements",
                                                         "retard_jours": 5, "impact": "OF-2026-208"}}],
             "scene": {"titre": "Retard fournisseur sur la matière",
                       "narration": "Cinq jours de retard sur la barre inox : la production 208 attend.",
                       "ecran": "fournisseurs", "angle": "vertical"}},
            {"type": "anomalie", "titre": "Anomalie qualité — écart de 6 pièces",
             "detail": "Écart entre bon de livraison et réception sur les bagues BC-6. Avoir à demander.",
             "docs": [{"ref": "ANO-2026-009", "type": "anomalie", "libelle": "Écart de 6 pièces — bagues BC-6",
                       "statut": "OUVERTE", "payload": {"ecart_pieces": 6, "piece": "bagues BC-6"}}],
             "scene": {"titre": "Six pièces manquent à la réception",
                       "narration": "L'écart est relevé et rattaché au fournisseur.",
                       "ecran": "anomalies", "angle": "vertical"}},
            {"type": "reparation", "titre": "Diagnostic CN-2 confirmé",
             "detail": "Capteur à remplacer : 1 250 € HT, intervention prévue à J+2. OF-2026-207 toujours arrêté.",
             "docs": [{"ref": "PANNE-2026-014", "type": "panne", "libelle": "CN-2 — capteur de position broche",
                       "statut": "DIAGNOSTIQUEE", "payload": {"cout_reparation_ht_cents": 125000,
                                                               "intervention": "J+2"}}]},
        ]
    if j == 5:
        return [
            {"type": "production", "titre": "OF-2026-207 terminé — 80 pièces",
             "detail": "Les 80 supports SC-14 sont conformes. Expédition possible vers Transrail.",
             "docs": [{"ref": "OF-2026-207", "type": "of", "libelle": "OF-2026-207 — 80 supports SC-14",
                       "statut": "TERMINE", "payload": {"avancement": 100}}],
             "scene": {"titre": "La production 207 sort conforme",
                       "narration": "Après la panne, les 80 supports sont prêts à partir.",
                       "ecran": "production", "angle": "vertical"}},
            {"type": "facture", "titre": "Facture 2026-093 prête à partir",
             "detail": "Transrail Technologie : 80 supports SC-14, 8 640 € HT, échéance 30 jours.",
             "effet_externe": {"doc_ref": "FAC-2026-093", "statut_apres": "ENVOYE_SIMULE",
                               "brouillon_sujet": "Facture 2026-093 — Transrail Technologie",
                               "brouillon_dest": "compta@transrail.invalid",
                               "brouillon_corps": "Bonjour,\n\nVeuillez trouver la facture 2026-093 : "
                                                  "80 supports SC-14, 8 640 € HT, échéance 30 jours.\n\n"
                                                  "SIMULATION de démonstration : aucun message n'est envoyé."},
             "docs": [{"ref": "FAC-2026-093", "type": "facture", "libelle": "Facture Transrail — 80 supports SC-14",
                       "statut": "A_VALIDER", "payload": {"client": "Transrail Technologie",
                                                           "montant_ht_cents": 864000,
                                                           "echeance_jours": 30}}],
             "scene": {"titre": "La facture attend un accord humain",
                       "narration": "8 640 € HT rapprochés de l'ordre 207. Envoi simulé seulement.",
                       "ecran": "factures", "angle": "horizontal"}},
        ]
    if j == 6:
        return [
            {"type": "demande_devis", "titre": "Demande de devis — Hydroval Fluides",
             "detail": "60 brides inox 304L à chiffrer. Réponse attendue sous 72 h.",
             "docs": [{"ref": "DEVIS-2026-042", "type": "devis", "libelle": "Devis Hydroval — 60 brides inox 304L",
                       "statut": "A_CHIFFRER", "payload": {"client": "Hydroval Fluides", "qte": 60,
                                                           "piece": "brides inox 304L",
                                                           "matiere": "inox 304L"}}],
             "scene": {"titre": "Une deuxième opportunité arrive",
                       "narration": "Hydroval demande 60 brides : le carnet ne dépend plus d'un seul client.",
                       "ecran": "devis", "angle": "vertical"}},
            {"type": "paiement", "titre": "Règlement reçu — facture 2026-091",
             "detail": "5 400 € HT reçus (écriture simulée). Trésorerie : +6 480 € TTC.",
             "docs": [{"ref": "FAC-2026-091", "type": "facture", "libelle": "Facture 2026-091 — Hydroval",
                       "statut": "PAYEE", "payload": {"montant_ht_cents": 540000, "regle": True}}]},
        ]
    return []


def generer_jour(numero: int, date_iso: str, seed: int = SEED_DEFAUT) -> dict:
    """Contenu déterministe d'une journée : événements, documents, scènes, résumé."""
    if numero <= 6:
        events = _evenements_arc(numero, date_iso)
        resumes = {
            1: "Une demande de devis entre ; la production 207 avance.",
            2: "Devis 2026-041 chiffré : envoi simulé en attente de validation.",
            3: "Commande Aéroval confirmée ; panne du CN-2 et arrêt de l'OF 207.",
            4: "Retard fournisseur sur l'inox ; écart de 6 pièces ; CN-2 diagnostiqué.",
            5: "OF 207 terminé ; facture Transrail prête (validation requise).",
            6: "Nouvelle demande Hydroval ; règlement de la facture 091 reçu.",
        }
        return {"evenements": events, "resume": resumes[numero]}

    rng = random.Random(seed * 1000003 + numero)
    k = numero - 6
    events: list[dict] = []
    if k % 2 == 1:
        n = (k + 1) // 2
        client = CLIENTS_ARC[n % len(CLIENTS_ARC)]
        piece, matiere = PIECES[n % len(PIECES)]
        qte = 60 + (n * 20) % 180
        pu = 6500 + rng.randrange(0, 40) * 100
        montant = _devis_montant(qte, pu)
        ref = f"DEVIS-2026-{41 + n:03d}"
        events.append({
            "type": "demande_devis", "titre": f"Demande de devis — {client}",
            "detail": f"{qte} {piece} ({matiere}). Réponse attendue sous 48 h.",
            "docs": [{"ref": ref, "type": "devis",
                      "libelle": f"Devis {client} — {qte} {piece}", "statut": "A_CHIFFRER",
                      "payload": {"client": client, "qte": qte, "piece": piece, "matiere": matiere}}],
            "scene": {"titre": f"Une demande de devis entre : {client}",
                      "narration": f"{qte} {piece}. Le copilote prépare le chiffrage.",
                      "ecran": "devis", "angle": "vertical"},
        })
        events.append({
            "type": "devis_etabli", "titre": f"Devis 2026-{41 + n:03d} prêt à partir",
            "detail": f"{qte} {piece} : {_eur(montant)} HT, validité 30 jours.",
            "effet_externe": {"doc_ref": ref, "statut_apres": "ENVOYE_SIMULE",
                              "brouillon_sujet": f"Votre devis 2026-{41 + n:03d} — {qte} {piece}",
                              "brouillon_dest": f"achats@{client.split()[0].lower()}.invalid",
                              "brouillon_corps": f"Devis 2026-{41 + n:03d} : {qte} {piece}, "
                                                 f"{_eur(montant)} HT. SIMULATION : aucun message n'est envoyé."},
            "docs": [{"ref": ref, "type": "devis", "libelle": f"Devis {client} — {qte} {piece}",
                      "statut": "A_VALIDER", "payload": {"client": client, "qte": qte,
                                                          "montant_ht_cents": montant, "delai_jours": 21}}],
            "scene": {"titre": "Le devis est chiffré, l'envoi attend une validation",
                      "narration": f"{_eur(montant)} HT. Rien ne part sans accord humain.",
                      "ecran": "devis", "angle": "vertical"},
        })
        if n >= 2:
            of_ref = f"OF-2026-{206 + n:03d}"
            av = 20 + rng.randrange(0, 5) * 10
            events.append({
                "type": "production", "titre": f"{of_ref} — {av} %",
                "detail": f"Usinage en cours pour {client}.",
                "docs": [{"ref": of_ref, "type": "of", "libelle": f"{of_ref} — {client}",
                          "statut": "EN_COURS", "payload": {"client": client, "avancement": av}}]})
    else:
        n = k // 2
        client = CLIENTS_ARC[n % len(CLIENTS_ARC)]
        ref_devis = f"DEVIS-2026-{41 + n:03d}"
        piece, _ = PIECES[n % len(PIECES)]
        qte = 60 + (n * 20) % 180
        pu = 6500 + rng.randrange(0, 40) * 100
        montant = _devis_montant(qte, pu)
        cmd = f"CMD-2026-{118 + n:03d}"
        events.append({
            "type": "commande_recue", "titre": f"Commande {cmd} confirmée",
            "detail": f"{client} confirme le devis {ref_devis} : {qte} {piece}, {_eur(montant)} HT.",
            "docs": [{"ref": cmd, "type": "commande", "libelle": f"Commande {client} — {qte} {piece}",
                      "statut": "CONFIRMEE", "payload": {"client": client, "qte": qte,
                                                          "montant_ht_cents": montant}},
                     {"ref": ref_devis, "type": "devis", "libelle": f"Devis {client} — {qte} {piece}",
                      "statut": "ACCEPTE", "payload": {}}],
            "scene": {"titre": "Une commande se confirme",
                      "narration": f"{client} passe commande : {qte} {piece}.",
                      "ecran": "commandes", "angle": "horizontal"},
        })
        of_ref = f"OF-2026-{206 + n:03d}"
        events.append({
            "type": "production", "titre": f"{of_ref} lancé",
            "detail": f"Ordre de fabrication ouvert pour {client}, {qte} {piece}.",
            "docs": [{"ref": of_ref, "type": "of", "libelle": f"{of_ref} — {qte} {piece}",
                      "statut": "EN_COURS", "payload": {"client": client, "avancement": 10}}]})
        fac = f"FAC-2026-{93 + n:03d}"
        events.append({
            "type": "facture", "titre": f"Facture {fac} prête à partir",
            "detail": f"{client} : {_eur(montant)} HT, échéance 30 jours.",
            "effet_externe": {"doc_ref": fac, "statut_apres": "ENVOYE_SIMULE",
                              "brouillon_sujet": f"Facture {fac} — {client}",
                              "brouillon_dest": f"compta@{client.split()[0].lower()}.invalid",
                              "brouillon_corps": f"Facture {fac} : {_eur(montant)} HT. "
                                                 "SIMULATION : aucun message n'est envoyé."},
            "docs": [{"ref": fac, "type": "facture", "libelle": f"Facture {client}",
                      "statut": "A_VALIDER", "payload": {"client": client,
                                                          "montant_ht_cents": montant,
                                                          "echeance_jours": 30}}],
            "scene": {"titre": "La facture attend un accord humain",
                      "narration": f"{_eur(montant)} HT. Envoi simulé seulement.",
                      "ecran": "factures", "angle": "vertical"},
        })

    if rng.random() < 0.34:
        fournisseur = ENTREPRISE["fournisseurs"][rng.randrange(0, len(ENTREPRISE["fournisseurs"]))]
        retard = 2 + rng.randrange(0, 4)
        ref = f"ALERTE-2026-{21 + k:03d}"
        events.append({
            "type": "retard_fournisseur", "titre": f"Retard fournisseur — {fournisseur}",
            "detail": f"Matière livrée avec {retard} jours de retard sur une commande en cours.",
            "docs": [{"ref": ref, "type": "alerte",
                      "libelle": f"Retard {retard} j — {fournisseur}", "statut": "OUVERTE",
                      "payload": {"fournisseur": fournisseur, "retard_jours": retard}}],
            "scene": {"titre": "Retard fournisseur",
                      "narration": f"{fournisseur} annonce {retard} jours de retard.",
                      "ecran": "fournisseurs", "angle": "vertical"},
        })
    if rng.random() < 0.28:
        piece, _ = PIECES[rng.randrange(0, len(PIECES))]
        ecart = 1 + rng.randrange(0, 6)
        ref = f"ANO-2026-{9 + k:03d}"
        events.append({
            "type": "anomalie", "titre": f"Anomalie qualité — écart de {ecart} pièce(s)",
            "detail": f"Écart relevé à la réception sur {piece}.",
            "docs": [{"ref": ref, "type": "anomalie",
                      "libelle": f"Écart de {ecart} pièce(s) — {piece}", "statut": "OUVERTE",
                      "payload": {"ecart_pieces": ecart, "piece": piece}}],
            "scene": {"titre": "Anomalie à la réception",
                      "narration": f"Écart de {ecart} pièce(s) : le fournisseur est interpellé.",
                      "ecran": "anomalies", "angle": "vertical"},
        })
    if rng.random() < 0.22:
        machine = "CN-1" if rng.random() < 0.5 else "CN-3"
        ref = f"PANNE-2026-{14 + k:03d}"
        events.append({
            "type": "panne_machine", "titre": f"Panne — centre d'usinage {machine}",
            "detail": "Arrêt machine signalé en atelier. Diagnostic à confirmer.",
            "docs": [{"ref": ref, "type": "panne", "libelle": f"{machine} — arrêt machine",
                      "statut": "OUVERTE", "payload": {"machine": machine}}],
            "scene": {"titre": "Panne machine en atelier",
                      "narration": f"{machine} est à l'arrêt.",
                      "ecran": "production", "angle": "horizontal"},
        })
    resume = " ; ".join(e["titre"] for e in events[:3]) or "Journée calme."
    return {"evenements": events, "resume": resume}


# --------------------------------------------------------------------------- stockage

def _connect(chemin: str | Path) -> sqlite3.Connection:
    db = sqlite3.connect(str(chemin), timeout=15, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode = WAL")
    db.execute("PRAGMA synchronous = FULL")
    return db


def _schema(db: sqlite3.Connection) -> None:
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    autorisees = set(re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", SCHEMA)) | {"sqlite_sequence"}
    inconnues = {t for t in tables if t not in autorisees and not t.startswith("sqlite_")}
    if inconnues:
        raise ValueError("La démo PME requiert un fichier SQLite dédié.")
    db.executescript(SCHEMA)


def _meta(db, key, default=None):
    row = db.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row[0] if row else default


def _set_meta(db, key, value):
    db.execute("INSERT INTO meta(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
               (key, str(value)))


def _maintenant(maintenant=None) -> datetime:
    if maintenant is None:
        return datetime.now(ZoneInfo(FUSEAU))
    if maintenant.tzinfo is None:
        return maintenant.replace(tzinfo=ZoneInfo(FUSEAU))
    return maintenant.astimezone(ZoneInfo(FUSEAU))


def _horodatage(now: datetime) -> str:
    return now.isoformat(timespec="seconds")


class DemoPme:
    """Moteur de la PME fictive. Un fichier SQLite dédié par instance ; aucune donnée réelle."""

    def __init__(self, chemin: str | Path, *, graine: int = SEED_DEFAUT, heure: str = HEURE_DEFAUT,
                 date_debut: date | None = None, maintenant=None):
        self.chemin = Path(chemin)
        self.chemin.parent.mkdir(parents=True, exist_ok=True)
        self.graine = int(graine)
        self.heure = heure if _hhmm_ok(heure) else HEURE_DEFAUT
        with closing(_connect(self.chemin)) as db:
            _schema(db)
            db.execute("BEGIN IMMEDIATE")
            try:
                if _meta(db, "graine") is None:
                    _set_meta(db, "graine", self.graine)
                    _set_meta(db, "heure", self.heure)
                    _set_meta(db, "cree_le", _horodatage(_maintenant(maintenant)))
                    _set_meta(db, "numero", 0)
                    _set_meta(db, "jour_courant", "")
                    debut = date_debut or (_maintenant(maintenant).date() - timedelta(days=1))
                    self._appliquer_jour(db, 1, debut, "initial", _maintenant(maintenant))
                db.execute("COMMIT")
            except Exception:
                db.execute("ROLLBACK")
                raise
            self.graine = int(_meta(db, "graine") or self.graine)
            self.heure = _meta(db, "heure") or self.heure

    # --- lecture ------------------------------------------------------------
    def _db(self):
        return _connect(self.chemin)

    def _docs(self, db, types=None) -> list[dict]:
        rows = db.execute("SELECT * FROM documents ORDER BY date_maj DESC, ref DESC").fetchall()
        pendants = {r["reference"]: r["id"] for r in db.execute(
            "SELECT id, reference FROM evenements WHERE effet_externe = 1 AND statut = 'a_valider'")}
        out = []
        for r in rows:
            if types and r["type"] not in types:
                continue
            item = {"ref": r["ref"], "type": r["type"], "libelle": r["libelle"], "statut": r["statut"],
                    "statut_libelle": STATUTS_LIBELLES.get(r["statut"], r["statut"]),
                    "date_creation": r["date_creation"], "date_maj": r["date_maj"]}
            item.update(json.loads(r["payload"] or "{}"))
            if r["ref"] in pendants:
                item["doc_action"] = pendants[r["ref"]]
            out.append(item)
        return out

    def kpis(self, db=None) -> dict:
        propre = db is None
        if propre:
            db = self._db()
        try:
            docs = self._docs(db)
            def n(t, statuts=None):
                return sum(1 for d in docs if d["type"] == t and (statuts is None or d["statut"] in statuts))
            factures = [d for d in docs if d["type"] == "facture"]
            ca = sum(int(d.get("montant_ht_cents", 0)) for d in factures)
            en_attente = db.execute("SELECT COUNT(*) FROM evenements WHERE effet_externe = 1 AND statut = 'a_valider'").fetchone()[0]
            agents = db.execute("SELECT COUNT(*) FROM agents WHERE statut IN ('a_traiter','en_cours')").fetchone()[0]
            return {
                "devis_a_traiter": n("devis", {"A_CHIFFRER", "A_VALIDER"}),
                "devis_envoyes_simules": n("devis", {"ENVOYE_SIMULE"}),
                "commandes_en_cours": n("commande", {"CONFIRMEE"}),
                "of_en_cours": n("of", {"EN_COURS", "EN_ATTENTE_MATIERE", "ARRETE_PANNE"}),
                "pannes_ouvertes": n("panne", {"OUVERTE", "DIAGNOSTIQUEE"}),
                "retards_fournisseurs": n("alerte", {"OUVERTE"}),
                "anomalies_ouvertes": n("anomalie", {"OUVERTE"}),
                "factures_emises": len(factures),
                "factures_a_valider": sum(1 for d in factures if d["statut"] == "A_VALIDER"),
                "factures_payees": n("facture", {"PAYEE"}),
                "ca_facture_ht_cents": ca,
                "ca_facture_ht": round(ca / 100, 2),
                "validations_en_attente": en_attente,
                "agents_en_attente": agents,
            }
        finally:
            if propre:
                db.close()

    def _jour_courant(self, db) -> dict:
        date_iso = _meta(db, "jour_courant", "")
        numero = int(_meta(db, "numero", "0") or 0)
        row = db.execute("SELECT * FROM jours WHERE date = ?", (date_iso,)).fetchone()
        d = date.fromisoformat(date_iso) if date_iso else None
        return {"date": date_iso, "date_longue": _date_longue(d) if d else "",
                "numero": numero, "mode_dernier": row["mode"] if row else "",
                "resume": row["resume"] if row else ""}

    def etat(self) -> dict:
        db = self._db()
        try:
            jour = self._jour_courant(db)
            sc = db.execute("SELECT id, cle, titre, narration, ecran, angle FROM scenes WHERE date = ? ORDER BY ordre",
                            (jour["date"],)).fetchall()
            jour["scenes"] = [dict(r) for r in sc]
            return {
                "entreprise": ENTREPRISE,
                "jour": jour,
                "kpis": self.kpis(db),
                "heure_quotidienne": self.heure,
                "derniere_quotidienne_reelle": _meta(db, "derniere_quotidienne_reelle"),
                "premier_declenchement_reel": _meta(db, "premier_declenchement_reel"),
                "graine": self.graine,
            }
        finally:
            db.close()

    def section(self, nom: str) -> dict:
        db = self._db()
        try:
            jour = self._jour_courant(db)
            if nom == "entreprise":
                out = self.etat()
                out["documents_recents"] = sorted(self._docs(db), key=lambda d: d["date_maj"], reverse=True)[:12]
                return out
            if nom in ("devis", "commandes", "production", "fournisseurs", "factures", "anomalies"):
                mapping = {"devis": ("devis", "devis"), "commandes": ("commande", "commandes"),
                           "production": (("of", "panne"), "production"),
                           "fournisseurs": (("alerte",), "fournisseurs"),
                           "factures": (("facture",), "factures"),
                           "anomalies": (("anomalie",), "anomalies")}
                types, cle = mapping[nom]
                if isinstance(types, str):
                    types = (types,)
                docs = self._docs(db, types)
                return {"section": nom, "jour": jour, "documents": docs,
                        "kpis": self.kpis(db), "statuts": STATUTS_LIBELLES}
            if nom == "journal":
                jours = [dict(r) for r in db.execute("SELECT date, numero, mode, resume FROM jours ORDER BY date")]
                events = [dict(r) for r in db.execute(
                    "SELECT id, date, type, titre, detail, mode, statut, effet_externe, reference "
                    "FROM evenements ORDER BY id")]
                validations = [dict(r) for r in db.execute(
                    "SELECT v.id, v.evenement_id, v.decision, v.par, v.at, v.note, e.titre "
                    "FROM validations v JOIN evenements e ON e.id = v.evenement_id ORDER BY v.id DESC")]
                entries = [dict(r) for r in db.execute(
                    "SELECT id, at, kind, date_simulee, mode, detail FROM journal ORDER BY id DESC LIMIT 80")]
                agents = [dict(r) for r in db.execute(
                    "SELECT id, date, statut, run_id, reponse, erreur, at, termine_le FROM agents ORDER BY id DESC")]
                return {"section": "journal", "jour": jour, "jours": jours, "evenements": events,
                        "validations": validations, "journal": entries, "agents": agents}
            if nom == "scenes":
                scenes = [dict(r) for r in db.execute(
                    "SELECT id, cle, date, ordre, titre, narration, ecran, angle FROM scenes ORDER BY date DESC, ordre")]
                return {"section": "scenes", "jour": jour, "scenes": scenes}
            if nom == "instantanes":
                rows = db.execute("SELECT nom, at FROM instantanes ORDER BY at DESC").fetchall()
                return {"section": "instantanes", "instantanes": [dict(r) for r in rows]}
            raise DemoPmeErreur("section inconnue")
        finally:
            db.close()

    # --- écriture d'un jour -------------------------------------------------
    def _appliquer_jour(self, db, numero: int, d: date, mode: str, now: datetime) -> bool:
        """Écrit une journée une seule fois. L'appelant tient la transaction."""
        date_iso = d.isoformat()
        if db.execute("SELECT 1 FROM jours WHERE date = ?", (date_iso,)).fetchone():
            return False
        contenu = generer_jour(numero, date_iso, self.graine)
        etamp = _horodatage(now)
        db.execute("INSERT INTO jours(date, numero, mode, produit_le, resume, payload) VALUES(?,?,?,?,?,?)",
                   (date_iso, numero, mode, now.timestamp(), contenu["resume"],
                    json.dumps({"evenements": contenu["evenements"]}, ensure_ascii=False)))
        for i, ev in enumerate(contenu["evenements"]):
            cle = f"{date_iso}:{i}:{ev['type']}"
            ext = ev.get("effet_externe")
            doc_ref = (ext or {}).get("doc_ref")
            payload = {"docs": ev.get("docs", []), "effet_externe": ext, "scene": ev.get("scene")}
            cur = db.execute(
                "INSERT INTO evenements(cle, date, type, titre, detail, mode, scene, effet_externe, statut, reference, payload) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (cle, date_iso, ev["type"], ev["titre"], ev.get("detail", ""), mode,
                 1 if ev.get("scene") else 0, 1 if ext else 0,
                 "a_valider" if ext else "info", doc_ref, json.dumps(payload, ensure_ascii=False)))
            ev_id = cur.lastrowid
            for doc in ev.get("docs", []):
                statut = "A_VALIDER" if (ext and doc["ref"] == doc_ref and doc.get("statut") == "A_VALIDER") else doc["statut"]
                ancien = db.execute("SELECT payload, date_creation FROM documents WHERE ref = ?", (doc["ref"],)).fetchone()
                base = json.loads(ancien["payload"]) if ancien else {}
                base.update(doc.get("payload") or {})
                db.execute(
                    "INSERT INTO documents(ref, type, libelle, statut, date_creation, date_maj, payload) "
                    "VALUES(?,?,?,?,?,?,?) ON CONFLICT(ref) DO UPDATE SET "
                    "libelle = excluded.libelle, statut = excluded.statut, date_maj = excluded.date_maj, "
                    "payload = excluded.payload",
                    (doc["ref"], doc["type"], doc["libelle"], statut,
                     ancien["date_creation"] if ancien else date_iso, date_iso,
                     json.dumps(base, ensure_ascii=False)))
            if ev.get("scene"):
                sc = ev["scene"]
                db.execute(
                    "INSERT OR IGNORE INTO scenes(cle, date, ordre, titre, narration, ecran, angle, evenement_id) "
                    "VALUES(?,?,?,?,?,?,?,?)",
                    (f"{cle}:scene", date_iso, i + 1, sc["titre"], sc.get("narration", ""),
                     sc.get("ecran", "entreprise"), sc.get("angle", "vertical"), ev_id))
        demande = (f"Journée {date_iso} (jour {numero}). "
                   + " | ".join(e["titre"] for e in contenu["evenements"])
                   + ". Rédige la note de pilotage de la journée.")
        db.execute("INSERT OR IGNORE INTO agents(cle, date, statut, demande) VALUES(?,?,?,?)",
                   (f"agent:{date_iso}", date_iso, "a_traiter", demande))
        _set_meta(db, "jour_courant", date_iso)
        _set_meta(db, "numero", numero)
        db.execute("INSERT INTO journal(at, kind, date_simulee, mode, detail) VALUES(?,?,?,?,?)",
                   (etamp, "jour_ajoute", date_iso, mode, f"Jour {numero} ajouté — {contenu['resume']}"))
        return True

    def avancer(self, jours: int = 1, mode: str = "accelere", maintenant=None) -> dict:
        if mode not in ("accelere",):
            raise DemoPmeErreur("mode refusé")
        try:
            jours = int(jours)
        except (TypeError, ValueError):
            raise DemoPmeErreur("nombre de jours invalide")
        if not 1 <= jours <= JOURS_MAX:
            raise DemoPmeErreur(f"1 à {JOURS_MAX} jours")
        now = _maintenant(maintenant)
        db = self._db()
        ajoutes = []
        try:
            db.execute("BEGIN IMMEDIATE")
            try:
                date_iso = _meta(db, "jour_courant", "")
                numero = int(_meta(db, "numero", "0") or 0)
                d = date.fromisoformat(date_iso) if date_iso else now.date()
                for _ in range(jours):
                    d = d + timedelta(days=1)
                    numero += 1
                    if self._appliquer_jour(db, numero, d, mode, now):
                        ajoutes.append(d.isoformat())
                db.execute("COMMIT")
            except Exception:
                db.execute("ROLLBACK")
                raise
            out = self.etat()
            out["jours_ajoutes"] = ajoutes
            return out
        finally:
            db.close()

    def cycle_quotidien(self, maintenant=None) -> dict:
        """Déclencheur quotidien réel : une seule journée par date réelle, après l'heure configurée."""
        now = _maintenant(maintenant)
        today = now.date().isoformat()
        db = self._db()
        try:
            db.execute("BEGIN IMMEDIATE")
            try:
                if _meta(db, "derniere_quotidienne_reelle") == today:
                    db.execute("COMMIT")
                    return {"declenche": False, "raison": "journée réelle déjà exécutée", "date_reelle": today}
                h, m = (int(x) for x in self.heure.split(":"))
                if (now.hour, now.minute) < (h, m):
                    db.execute("COMMIT")
                    return {"declenche": False, "raison": f"avant {self.heure}", "date_reelle": today}
                date_iso = _meta(db, "jour_courant", "")
                numero = int(_meta(db, "numero", "0") or 0) + 1
                d = (date.fromisoformat(date_iso) if date_iso else now.date()) + timedelta(days=1)
                self._appliquer_jour(db, numero, d, "quotidien_reel", now)
                _set_meta(db, "derniere_quotidienne_reelle", today)
                if _meta(db, "premier_declenchement_reel") is None:
                    _set_meta(db, "premier_declenchement_reel", _horodatage(now))
                db.execute("INSERT INTO journal(at, kind, date_simulee, mode, detail) VALUES(?,?,?,?,?)",
                           (_horodatage(now), "declencheur_reel", d.isoformat(), "quotidien_reel",
                            f"Déclencheur quotidien réel exécuté le {today} à {now.strftime('%H:%M')} — jour {numero}"))
                db.execute("COMMIT")
                return {"declenche": True, "date_reelle": today, "jour_simule": d.isoformat(), "numero": numero}
            except Exception:
                db.execute("ROLLBACK")
                raise
        finally:
            db.close()

    # --- événement à la demande --------------------------------------------
    def evenement(self, type_: str, maintenant=None) -> dict:
        types = {"demande_devis", "panne_machine", "retard_fournisseur", "anomalie", "paiement"}
        if type_ not in types:
            raise DemoPmeErreur("type d'événement inconnu")
        now = _maintenant(maintenant)
        db = self._db()
        try:
            db.execute("BEGIN IMMEDIATE")
            try:
                jour = self._jour_courant(db)
                date_iso = jour["date"]
                rang = db.execute("SELECT COUNT(*) FROM evenements WHERE date = ?", (date_iso,)).fetchone()[0] + 1
                n = db.execute("SELECT COUNT(*) FROM evenements WHERE type = ?", (type_,)).fetchone()[0] + 1
                ev = self._gabarit_evenement(type_, n, date_iso)
                cle = f"{date_iso}:x{rang}:{type_}"
                ext = ev.get("effet_externe")
                payload = {"docs": ev.get("docs", []), "effet_externe": ext, "scene": ev.get("scene"),
                           "demande": True}
                cur = db.execute(
                    "INSERT INTO evenements(cle, date, type, titre, detail, mode, scene, effet_externe, statut, reference, payload) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                    (cle, date_iso, ev["type"], ev["titre"], ev["detail"], "evenement_demande",
                     1, 1 if ext else 0, "a_valider" if ext else "info", (ext or {}).get("doc_ref"),
                     json.dumps(payload, ensure_ascii=False)))
                for doc in ev.get("docs", []):
                    db.execute(
                        "INSERT INTO documents(ref, type, libelle, statut, date_creation, date_maj, payload) "
                        "VALUES(?,?,?,?,?,?,?) ON CONFLICT(ref) DO UPDATE SET statut = excluded.statut, "
                        "date_maj = excluded.date_maj, payload = excluded.payload",
                        (doc["ref"], doc["type"], doc["libelle"], doc["statut"], date_iso, date_iso,
                         json.dumps(doc.get("payload") or {}, ensure_ascii=False)))
                sc = ev["scene"]
                db.execute(
                    "INSERT OR IGNORE INTO scenes(cle, date, ordre, titre, narration, ecran, angle, evenement_id) "
                    "VALUES(?,?,?,?,?,?,?,?)",
                    (f"{cle}:scene", date_iso, rang, sc["titre"], sc["narration"], sc["ecran"],
                     sc["angle"], cur.lastrowid))
                db.execute("INSERT INTO journal(at, kind, date_simulee, mode, detail) VALUES(?,?,?,?,?)",
                           (_horodatage(now), "evenement_demande", date_iso, "evenement_demande",
                            f"Événement à la demande : {ev['titre']}"))
                db.execute("COMMIT")
            except Exception:
                db.execute("ROLLBACK")
                raise
            return {"ok": True, "evenement": {"id": cur.lastrowid, "date": date_iso, "type": type_,
                                              "titre": ev["titre"], "scene": sc}, "etat": self.etat()}
        finally:
            db.close()

    @staticmethod
    def _gabarit_evenement(type_: str, n: int, date_iso: str) -> dict:
        if type_ == "demande_devis":
            client = CLIENTS_ARC[n % len(CLIENTS_ARC)]
            piece, matiere = PIECES[n % len(PIECES)]
            ref = f"DEVIS-2026-{91 + n:03d}"
            return {"type": type_, "titre": f"Demande de devis — {client} (à la demande)",
                    "detail": f"{piece} ({matiere}). Demandé pendant le rendez-vous de démonstration.",
                    "docs": [{"ref": ref, "type": "devis", "libelle": f"Devis {client} — {piece}",
                              "statut": "A_CHIFFRER", "payload": {"client": client, "piece": piece,
                                                                   "matiere": matiere}}],
                    "scene": {"titre": "Une demande de devis arrive en direct",
                              "narration": f"{client} demande {piece}.", "ecran": "devis",
                              "angle": "vertical"}}
        if type_ == "panne_machine":
            ref = f"PANNE-2026-{190 + n:03d}"
            return {"type": type_, "titre": "Panne machine signalée pendant la démo",
                    "detail": "Centre d'usinage CN-3 : arrêt broche.",
                    "docs": [{"ref": ref, "type": "panne", "libelle": "CN-3 — arrêt broche",
                              "statut": "OUVERTE", "payload": {"machine": "CN-3"}}],
                    "scene": {"titre": "Panne machine en direct",
                              "narration": "CN-3 s'arrête pendant la démonstration.", "ecran": "production",
                              "angle": "horizontal"}}
        if type_ == "retard_fournisseur":
            ref = f"ALERTE-2026-{190 + n:03d}"
            return {"type": type_, "titre": "Retard fournisseur annoncé pendant la démo",
                    "detail": "Métallia Approvisionnements : 4 jours de retard sur l'inox 316L.",
                    "docs": [{"ref": ref, "type": "alerte", "libelle": "Retard 4 j — inox 316L (Métallia)",
                              "statut": "OUVERTE", "payload": {"fournisseur": "Métallia Approvisionnements",
                                                                "retard_jours": 4}}],
                    "scene": {"titre": "Retard fournisseur en direct",
                              "narration": "Quatre jours de retard sur la matière.", "ecran": "fournisseurs",
                              "angle": "vertical"}}
        if type_ == "anomalie":
            ref = f"ANO-2026-{190 + n:03d}"
            return {"type": type_, "titre": "Anomalie qualitative relevée pendant la démo",
                    "detail": "Écart de 4 pièces à la réception des bagues BC-6.",
                    "docs": [{"ref": ref, "type": "anomalie", "libelle": "Écart de 4 pièces — bagues BC-6",
                              "statut": "OUVERTE", "payload": {"ecart_pieces": 4}}],
                    "scene": {"titre": "Anomalie en direct",
                              "narration": "Quatre pièces manquent à la réception.", "ecran": "anomalies",
                              "angle": "vertical"}}
        # paiement
        ref = f"FAC-2026-{590 + n:03d}"
        return {"type": type_, "titre": "Règlement reçu (simulé)",
                "detail": "2 400 € HT reçus sur une facture antérieure — écriture simulée.",
                "docs": [{"ref": ref, "type": "facture", "libelle": "Facture réglée (démo)",
                          "statut": "PAYEE", "payload": {"montant_ht_cents": 240000, "regle": True}}],
                "scene": {"titre": "Un règlement entre",
                          "narration": "2 400 € HT reçus, trésorerie simulée.", "ecran": "factures",
                          "angle": "vertical"}}

    # --- validation humaine, effets simulés --------------------------------
    def valider(self, evenement_id, decision: str, par: str = "thibaud", note: str = "", maintenant=None) -> dict:
        if decision not in ("valide", "refuse"):
            raise DemoPmeErreur("décision invalide")
        now = _maintenant(maintenant)
        db = self._db()
        try:
            db.execute("BEGIN IMMEDIATE")
            try:
                ev = db.execute("SELECT * FROM evenements WHERE id = ?", (evenement_id,)).fetchone()
                if not ev:
                    raise DemoPmeErreur("événement inconnu")
                if not ev["effet_externe"]:
                    raise DemoPmeErreur("effet externe seulement")
                if ev["statut"] != "a_valider":
                    db.execute("COMMIT")
                    return {"ok": False, "raison": f"déjà traité ({ev['statut']})", "statut": ev["statut"]}
                payload = json.loads(ev["payload"])
                ext = payload.get("effet_externe") or {}
                ref = ext.get("doc_ref") or ev["reference"]
                doc_statut = ext.get("statut_apres", "ENVOYE_SIMULE") if decision == "valide" else "REFUSE"
                etat_ev = "simule_envoye" if decision == "valide" else "refuse"
                db.execute("UPDATE evenements SET statut = ? WHERE id = ?", (etat_ev, evenement_id))
                if ref:
                    doc = db.execute("SELECT payload FROM documents WHERE ref = ?", (ref,)).fetchone()
                    if doc:
                        p = json.loads(doc["payload"])
                        p["mention"] = ("EFFET SIMULÉ — validé humainement, aucun envoi réel"
                                        if decision == "valide" else "REFUSÉ — aucun envoi")
                        db.execute("UPDATE documents SET statut = ?, date_maj = ?, payload = ? WHERE ref = ?",
                                   (doc_statut, _meta(db, "jour_courant", ""),
                                    json.dumps(p, ensure_ascii=False), ref))
                db.execute("INSERT INTO validations(evenement_id, decision, par, at, note) VALUES(?,?,?,?,?)",
                           (evenement_id, decision, par[:60], _horodatage(now), note[:200]))
                db.execute("INSERT INTO journal(at, kind, date_simulee, mode, detail) VALUES(?,?,?,?,?)",
                           (_horodatage(now), "validation", _meta(db, "jour_courant", ""), "validation",
                            f"Validation {decision} de l'événement {evenement_id} ({ev['type']}) — effet simulé"))
                db.execute("COMMIT")
            except Exception:
                db.execute("ROLLBACK")
                raise
            return {"ok": True, "evenement_id": evenement_id, "decision": decision,
                    "statut": etat_ev, "effet": "aucun envoi réel (simulation)"}
        finally:
            db.close()

    # --- agent réel ---------------------------------------------------------
    def agent_executer(self, client, id_=None, timeout_s: float = 120.0, maintenant=None) -> dict:
        """Exécute avec le moteur Hermès réel la note de pilotage en attente. Aucun effet externe."""
        if client is None:
            raise DemoPmeErreur("moteur non configuré")
        now = _maintenant(maintenant)
        db = self._db()
        try:
            db.execute("BEGIN IMMEDIATE")
            try:
                if id_ is None:
                    row = db.execute("SELECT * FROM agents WHERE statut = 'a_traiter' ORDER BY id LIMIT 1").fetchone()
                else:
                    row = db.execute("SELECT * FROM agents WHERE id = ? AND statut = 'a_traiter'", (int(id_),)).fetchone()
                if not row:
                    db.execute("COMMIT")
                    return {"fait": False, "raison": "aucune note en attente"}
                db.execute("UPDATE agents SET statut = 'en_cours', at = ? WHERE id = ?",
                           (_horodatage(now), row["id"]))
                db.execute("COMMIT")
            except Exception:
                db.execute("ROLLBACK")
                raise
            aid, date_iso, demande = row["id"], row["date"], row["demande"]
        finally:
            db.close()
        statut, run_id, reponse, erreur = "echec", None, "", ""
        try:
            run_id = client.start_run(demande, f"demo-pme-{date_iso}", f"demo-pme-agent-{date_iso}-{aid}",
                                      instructions=INSTRUCTIONS_AGENT)
            fin = time.time() + timeout_s
            etat = ""
            while time.time() < fin:
                st = client.run_status(run_id)
                etat = str(st.get("status") or "")
                if etat in ("completed", "failed", "cancelled"):
                    reponse = str(st.get("output") or "")
                    break
                time.sleep(1.0)
            if etat == "completed":
                statut = "termine"
            elif etat == "failed":
                erreur = "le moteur a échoué"
            elif etat == "cancelled":
                erreur = "exécution annulée"
            else:
                erreur = "délai dépassé"
        except Exception as exc:  # le détail reste local, aucune donnée sensible
            erreur = f"moteur : {type(exc).__name__}"
        db = self._db()
        try:
            db.execute("BEGIN IMMEDIATE")
            db.execute("UPDATE agents SET statut = ?, run_id = ?, reponse = ?, erreur = ?, termine_le = ? WHERE id = ?",
                       (statut, run_id, reponse, erreur, _horodatage(_maintenant(maintenant)), aid))
            db.execute("INSERT INTO journal(at, kind, date_simulee, mode, detail) VALUES(?,?,?,?,?)",
                       (_horodatage(_maintenant(maintenant)), "agent", date_iso, statut,
                        f"Note de pilotage {date_iso} — {statut}" + (f" (run {run_id})" if run_id else "")))
            db.execute("COMMIT")
        finally:
            db.close()
        return {"fait": True, "agent_id": aid, "statut": statut, "run_id": run_id,
                "reponse": reponse, "erreur": erreur}

    # --- instantané et rejeu isolé -----------------------------------------
    @staticmethod
    def _nom_instantane(nom: str) -> str:
        nom = (nom or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", nom):
            raise DemoPmeErreur("nom d'instantané invalide")
        return nom

    def instantane(self, nom: str, maintenant=None) -> dict:
        nom = self._nom_instantane(nom)
        now = _maintenant(maintenant)
        db = self._db()
        try:
            etat = {t: [dict(r) for r in db.execute(f"SELECT * FROM {t}")] for t in TABLES_ETAT}
            db.execute("BEGIN IMMEDIATE")
            db.execute("INSERT INTO instantanes(nom, at, etat) VALUES(?,?,?) "
                       "ON CONFLICT(nom) DO UPDATE SET at = excluded.at, etat = excluded.etat",
                       (nom, _horodatage(now), json.dumps(etat, ensure_ascii=False)))
            db.execute("INSERT INTO journal(at, kind, date_simulee, mode, detail) VALUES(?,?,?,?,?)",
                       (_horodatage(now), "instantane", _meta(db, "jour_courant", ""), "instantane",
                        f"Instantané « {nom} »"))
            db.execute("COMMIT")
            return {"ok": True, "nom": nom, "at": _horodatage(now),
                    "jours": len(etat["jours"]), "documents": len(etat["documents"])}
        finally:
            db.close()

    @staticmethod
    def _empreinte(db) -> str:
        """Empreinte logique de la chronologie (hors journal et brouillons d'instantané)."""
        h = hashlib.sha256()
        for t in ("jours", "documents", "evenements", "scenes", "validations", "meta"):
            rows = db.execute(f"SELECT * FROM {t} ORDER BY rowid").fetchall()
            for r in rows:
                h.update(json.dumps(dict(r), sort_keys=True, ensure_ascii=False).encode("utf-8"))
        return h.hexdigest()

    def rejouer(self, nom: str, jours: int = 3, maintenant=None) -> dict:
        """Rejoue N jours depuis un instantané dans une COPIE jetable : la chronologie réelle est intacte."""
        nom = self._nom_instantane(nom)
        try:
            jours = int(jours)
        except (TypeError, ValueError):
            raise DemoPmeErreur("nombre de jours invalide")
        if not 1 <= jours <= JOURS_MAX:
            raise DemoPmeErreur(f"1 à {JOURS_MAX} jours")
        db = self._db()
        try:
            row = db.execute("SELECT etat, at FROM instantanes WHERE nom = ?", (nom,)).fetchone()
            if not row:
                raise DemoPmeErreur("instantané inconnu")
            etat = json.loads(row["etat"])
            avant_kpis = self.kpis(db)
            avant_jour = self._jour_courant(db)
            avant_emp = self._empreinte(db)
        finally:
            db.close()
        tmpdir = tempfile.mkdtemp(prefix="demo-pme-rejeu-")
        copie = Path(tmpdir) / "rejeu.db"
        try:
            # Base jetable reconstruite depuis l'instantané.
            cdb = _connect(copie)
            try:
                _schema(cdb)
                for t in TABLES_ETAT:
                    for r in etat.get(t, []):
                        cols = list(r)
                        cdb.executemany(
                            f"INSERT INTO {t}({','.join(cols)}) VALUES({','.join('?' * len(cols))})",
                            [[r[c] for c in cols]])
            finally:
                cdb.close()
            # Rejoue les jours sur la copie, jamais sur la base réelle.
            copie_moteur = DemoPme.__new__(DemoPme)
            copie_moteur.chemin = copie
            copie_moteur.graine = self.graine
            copie_moteur.heure = self.heure
            db2 = _connect(copie)
            try:
                db2.execute("BEGIN IMMEDIATE")
                date_iso = _meta(db2, "jour_courant", "")
                numero = int(_meta(db2, "numero", "0") or 0)
                d = date.fromisoformat(date_iso)
                now = _maintenant(maintenant)
                for _ in range(jours):
                    d = d + timedelta(days=1)
                    numero += 1
                    copie_moteur._appliquer_jour(db2, numero, d, "rejeu_isole", now)
                db2.execute("COMMIT")
                nouveaux = [dict(r) for r in db2.execute(
                    "SELECT date, numero, mode, resume FROM jours WHERE date > ? ORDER BY date", (date_iso,))]
                scenes = [dict(r) for r in db2.execute(
                    "SELECT date, titre, narration, ecran, angle FROM scenes WHERE date > ? ORDER BY date, ordre",
                    (date_iso,))]
                kpis_apres = copie_moteur.kpis(db2)
            finally:
                db2.close()
            db = self._db()
            try:
                apres_emp = self._empreinte(db)
                db.execute("BEGIN IMMEDIATE")
                db.execute("INSERT INTO journal(at, kind, date_simulee, mode, detail) VALUES(?,?,?,?,?)",
                           (_horodatage(_maintenant(maintenant)), "rejeu", avant_jour["date"],
                            "rejeu_isole", f"Rejeu isolé de « {nom} » sur {jours} jour(s) — chronologie réelle intacte"))
                db.execute("COMMIT")
            finally:
                db.close()
            return {"ok": True, "snapshot": nom, "jours_rejoues": jours,
                    "jours": nouveaux, "scenes": scenes,
                    "kpis_avant": avant_kpis, "kpis_apres": kpis_apres,
                    "chronologie_inchangee": avant_emp == apres_emp,
                    "empreinte_avant": avant_emp[:16], "empreinte_apres": apres_emp[:16]}
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)

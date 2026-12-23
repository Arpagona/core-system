"""Émetteurs FICTIFS des bancs de test. Le code de production n'en connaît aucun (Compta vide par défaut)."""
from arpagona_api import compta

ENTITES_TEST = {
    "lab3d": {"nom": "LAB3D", "code": "L3D", "logo": "logo-lab3d.png"},
    "arpagona": {"nom": "ARPAGONA", "code": "ARP"},
}


def installer():
    compta.configure_entites(ENTITES_TEST)

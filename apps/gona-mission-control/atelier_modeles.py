"""L'Atelier — modèle effectif et libellé court des workers (30/12/2026).

Règle de Thibaud : dans L'Atelier, un worker affiché s'appelle par le **modèle
qui le motorise**, en libellé **court** (« DeepSeek », « Astra », « Opus »,
« Qwen ») — sans numéro de version ni identifiant de carte —, jamais par son
profil (`gpt5`).

Le modèle effectif est résolu ici, côté serveur : `model_override` s'il existe
(fournisseur `provider_override`), sinon le défaut de la politique des cartes
(`worker_policy.choose(None)` → deepseek-v4.1-flash, affiché « DeepSeek »). Le JavaScript ne résout
rien : il affiche le libellé reçu.

Table explicite et repli : aucun devinette par sous-chaîne. Un identifiant
inconnu s'affiche tel quel.
"""
from __future__ import annotations

INCONNU = 'modèle inconnu'

#: identifiant technique -> libellé lisible (table centrale, testée).
LIBELLES = {
    'deepseek-v4.1-flash': 'DeepSeek',
    'deepseek/deepseek-v4.1-flash-1017': 'DeepSeek',
    'gpt-6.3-astra': 'Astra',
    'gpt-6-astra': 'Astra',
    'claude-opus-5-6': 'Opus',
    'qwen3.8-27b-exl3': 'Qwen',
    'nemochonk-nano': 'Mistral',
    'gpt-6.1-terra': 'Terra',
}


def _defaut():
    """Défaut de la politique des cartes, lu dans worker_policy (jamais le profil)."""
    try:
        import worker_policy
        modele, fournisseur = worker_policy.choose(None)
        if isinstance(modele, str) and modele:
            return modele, fournisseur
    except Exception:  # pragma: no cover - repli si le module n'est pas disponible
        pass
    return 'deepseek-v4.1-flash', 'opencode-go'


DEFAUT_MODELE, DEFAUT_FOURNISSEUR = _defaut()
SOURCE_DEFAUT = 'defaut'
SOURCE_EPINGLE = 'epingle'


def libelle(modele):
    """Libellé lisible d'un identifiant de modèle ; id inconnu = id brut ; absent = inconnu."""
    if not isinstance(modele, str) or not modele.strip():
        return INCONNU
    modele = modele.strip()
    return LIBELLES.get(modele) or modele


def effectif(modele_override, fournisseur_override=None, defaut_modele=None, defaut_fournisseur=None):
    """Modèle effectif d'une carte : (modele_id, fournisseur, source).

    `model_override` s'il existe, sinon défaut de la politique des cartes.
    """
    if isinstance(modele_override, str) and modele_override.strip():
        return modele_override.strip(), fournisseur_override, SOURCE_EPINGLE
    modele = defaut_modele if isinstance(defaut_modele, str) and defaut_modele.strip() else DEFAUT_MODELE
    fournisseur = defaut_fournisseur if defaut_fournisseur else DEFAUT_FOURNISSEUR
    return modele, fournisseur, SOURCE_DEFAUT


def nom_worker(modele, carte_id=None):
    """Nom affiché d'un worker : libellé court du modèle, rien d'autre.

    `carte_id` est conservé pour la signature : il n'est plus affiché (Thibaud
    30/12/2026 : ni « · t_xxxx » ni numéro de version derrière le nom).
    """
    return libelle(modele)


def role_worker(modele=None):
    """Rôle affiché d'un worker : jamais le profil, jamais de doublon du modèle.

    Le nom porte déjà le modèle (« DeepSeek », « Qwen ») : le rôle dit seulement
    ce qu'est le worker (« worker Hermes »).
    """
    return 'worker Hermes'

"""Garde-fous de coût : estimation depuis les jetons, seuil, plafonds, tâches planifiées.

Logique pure, sans réseau ni base : le serveur l'applique, jamais le modèle.
Le moteur Hermès (v0.23.1) ne donne pas de coût en dollars : il donne des jetons.
Le coût est donc estimé (jetons × tarif réglable) et signalé comme tel.
"""
from __future__ import annotations

import math

DEFAULT_ALERT_USD = 0.25
DEFAULT_MONTH_USD = 10.0
# Hypothèse prudente (USD par million de jetons), à régler par l'administrateur.
DEFAULT_TARIF_IN = 0.30
DEFAULT_TARIF_OUT = 1.20
MAX_USD = 10_000.0


def valid_amount(value, *, positive: bool = True, maximum: float = MAX_USD) -> float | None:
    """Nombre fini dans les bornes, sinon None. Un booléen ou un texte n'est jamais accepté."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    if not math.isfinite(number) or number < 0 or number > maximum or (positive and number == 0):
        return None
    return number


def estimate_usd(tokens_in: int, tokens_out: int, tarif_in: float, tarif_out: float) -> float:
    """Coût estimé, arrondi vers le haut au micro-dollar."""
    raw = (max(0, tokens_in) * tarif_in + max(0, tokens_out) * tarif_out) / 1_000_000
    return math.ceil(raw * 1_000_000 - 1e-9) / 1_000_000


def run_cost(usage: dict, tarif_in: float, tarif_out: float) -> tuple[float | None, str | None]:
    """(coût, source) d'une exécution terminée : fournisseur si fourni, sinon estimé depuis les jetons."""
    raw = usage.get("cost_usd") if isinstance(usage, dict) else None
    if raw is not None:
        number = valid_amount(raw, positive=False)
        if number is not None:
            return number, "fournisseur"
    tin, tout = (usage or {}).get("input_tokens"), (usage or {}).get("output_tokens")
    if all(isinstance(v, int) and not isinstance(v, bool) and v >= 0 for v in (tin, tout)):
        return estimate_usd(tin, tout, tarif_in, tarif_out), "estimé"
    return None, None


def alert_text(spent: float, alert: float, hard: float) -> str:
    """Avertissement non bloquant : la mission continue ; seul le plafond dur l'arrête."""
    text = (f"⚠ Coût : cette mission a atteint environ {spent:.4f} $ (estimé), au-delà de votre seuil d'alerte "
            f"de {alert:.2f} $.")
    if hard:
        text += f" Elle continue ; le plafond dur de {hard:.2f} $ l'arrêterait."
    return text


def monthly_estimate(costs: list[float], repeat_days: int | None, planned_soon: bool) -> dict | None:
    """Coût mensuel estimé d'une tâche planifiée. None si aucun passage mesuré (« estimation indisponible »)."""
    if not costs:
        return None
    average = sum(costs) / len(costs)
    per_month = 30.0 / repeat_days if repeat_days else (1.0 if planned_soon else 0.0)
    return {"cout_passage": round(average, 6), "passages_mois": round(per_month, 3),
            "cout_mensuel": round(average * per_month, 6), "passages_mesures": len(costs)}

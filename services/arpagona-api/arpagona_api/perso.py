"""Modules personnels par compte : Compta, PDCA, Pilotage (Stratégie).

Règles (décision du 05/12/2026) :
- Les données de chaque compte vivent dans SON dossier : ``<racine>/<login>/`` (0700). Aucun chemin partagé,
  aucune lecture du profil d'un poste voisin. Deux comptes n'ont jamais le même fichier ni la même base.
- Un module n'existe que pour les comptes autorisés (ARPAGONA_PERSONAL_MODULES). Pour les autres : aucun onglet
  (``/api/me`` ne le liste pas) ET réponse 404 côté serveur, identique à une route inconnue.
- Un humain connecté agit ici. L'agent du compte n'a qu'une route étroite sur Compta (``handle_agent``) : chercher un client,
  préparer ou corriger un brouillon de devis, le relire, le supprimer. Validation, émission, envoi, paiement : 403.
  Rien n'est envoyé à un tiers.
- Aucune donnée n'est importée d'ailleurs sans geste volontaire (routes « importer » du titulaire).
Bibliothèque standard seulement.
"""
from __future__ import annotations

import os
import re
import threading
from pathlib import Path

from . import compta as compta_lib
from . import compta_pdf
from . import pdca as pdca_lib
from . import pilotage as pilotage_lib

MODULES = ("compta", "pdca", "pilotage")
# Ce que l'agent d'un compte peut faire sur Compta : préparer des brouillons, rien d'autre.
AGENT_COMPTA_OPS = ("client_chercher", "devis_vocal", "devis_corriger", "doc_supprimer")
DEFAULT_GRANTS = "thibaud=pdca,pilotage"   # Compta : jamais par défaut (décision 06/12/2026), seulement par ARPAGONA_PERSONAL_MODULES + émetteurs configurés
LOGIN_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")


def parse_grants(raw: str | None) -> dict[str, tuple[str, ...]]:
    """« thibaud=compta,pdca,pilotage;laura=compta » → {login: modules}. Tout ce qui est douteux est écarté."""
    grants: dict[str, tuple[str, ...]] = {}
    for part in (raw if raw is not None else DEFAULT_GRANTS).replace("\n", ";").split(";"):
        login, _, mods = part.partition("=")
        login = login.strip().lower()
        if not LOGIN_RE.fullmatch(login):
            continue
        wanted = [m.strip().lower() for m in mods.split(",")]
        keep = tuple(m for m in MODULES if m in wanted)
        if keep:
            grants[login] = keep
    return grants


class Reply:
    """Réponse neutre : le serveur HTTP en fait ce qu'il veut."""

    def __init__(self, status: int, payload=None, ctype: str | None = None, headers: dict | None = None):
        self.status, self.payload, self.ctype, self.headers = status, payload, ctype, headers or {}


def _err(status: int, message: str, extra: dict | None = None) -> Reply:
    return Reply(status, dict(extra or {}, error=message))


class Perso:
    def __init__(self, root: Path | str, grants: dict[str, tuple[str, ...]], kanban_for=None):
        self.root = Path(root)
        self.grants = dict(grants)
        self.kanban_for = kanban_for      # login -> client Kanban commun ou None
        self._lock = threading.Lock()
        self._compta: dict[str, compta_lib.Compta] = {}

    # --- accès ---------------------------------------------------------------------------------------
    def modules(self, login: str) -> list[str]:
        return list(self.grants.get(login, ())) if LOGIN_RE.fullmatch(login or "") else []

    def allowed(self, login: str, module: str) -> bool:
        return module in self.modules(login)

    def home(self, login: str) -> Path:
        if not LOGIN_RE.fullmatch(login or ""):
            raise ValueError("compte invalide")
        home = self.root / login
        home.mkdir(parents=True, exist_ok=True)
        os.chmod(self.root, 0o700)
        os.chmod(home, 0o700)
        return home

    def _compta_for(self, login: str) -> compta_lib.Compta:
        with self._lock:
            c = self._compta.get(login)
            if c is None:
                c = self._compta[login] = compta_lib.Compta(self.home(login) / "compta", git=False)
            return c

    def _pilotage_for(self, login: str) -> pilotage_lib.Pilotage:
        return pilotage_lib.Pilotage(self.home(login) / "pilotage" / "state.json")

    def _pdca_for(self, login: str) -> pdca_lib.Pdca:
        client = self.kanban_for(login) if self.kanban_for else None

        def card(ident):
            if client is None:
                return None
            status, data = client.call("show", {"id": str(ident)})
            if status != 200 or not isinstance(data, dict):
                return None
            return data.get("task", data)

        def cards():
            if client is None:
                return []
            status, data = client.call("list", {})
            return data if status == 200 and isinstance(data, list) else []

        def etat():
            p = self._pilotage_for(login)
            try:
                return p.load() if p.enabled else None
            except pilotage_lib.PilotageError:
                return None

        return pdca_lib.Pdca(self.home(login) / "pdca" / "pdca.json", card=card, cards=cards, pilotage=etat)

    # --- entrée unique -------------------------------------------------------------------------------
    def handle(self, login: str, module: str, method: str, parts: list[str], query: dict, body: dict | None) -> Reply:
        """Le serveur a déjà vérifié la session ; l'autorisation du module se vérifie ICI, à chaque appel."""
        if not self.allowed(login, module):
            return _err(404, "inconnu")
        try:
            if module == "compta":
                return self._compta_get(login, parts, query) if method == "GET" else self._compta_post(login, parts, body or {})
            if module == "pdca":
                return self._pdca_get(login) if method == "GET" else self._pdca_post(login, parts, body or {})
            return self._pilotage_get(login) if method == "GET" else self._pilotage_post(login, parts, body or {})
        except compta_lib.ComptaError as exc:
            return _err(exc.status, str(exc), exc.extra)
        except (pdca_lib.PdcaError, pilotage_lib.PilotageError) as exc:
            return _err(exc.status, str(exc))
        except (ValueError, TypeError, KeyError):
            return _err(400, "Requête invalide")

    def handle_agent(self, login: str, method: str, parts: list[str], body: dict | None) -> Reply:
        """Route de l'AGENT du compte (jeton de service + session rattachée à ``login``), module Compta seulement.

        Même cloisonnement que l'humain (dossier du compte, compte autorisé sinon 404). Liste blanche d'opérations ;
        toute autre opération connue de Compta répond 403 (validation et envoi restent humains), le reste 404.
        """
        if not self.allowed(login, "compta"):
            return _err(404, "inconnu")
        try:
            C = self._compta_for(login)
            if method == "GET":
                if len(parts) == 3 and parts[1] == "doc":
                    return Reply(200, C.document(parts[0], int(parts[2])))
                return _err(404, "inconnu")
            if len(parts) != 2:
                return _err(404, "inconnu")
            entity, op = parts
            if op in AGENT_COMPTA_OPS:
                return self._compta_post(login, parts, body or {}, actor="agent")
            if op in self._COMPTA_OPS:
                return _err(403, "Action réservée au titulaire du compte (validation humaine) : %s" % op)
            return _err(404, "inconnu")
        except compta_lib.ComptaError as exc:
            return _err(exc.status, str(exc), exc.extra)
        except (ValueError, TypeError, KeyError):
            return _err(400, "Requête invalide")

    # --- Compta --------------------------------------------------------------------------------------
    def _logos(self) -> list[str]:
        try:
            return sorted(p for p in os.listdir(compta_pdf.ASSETS) if p.lower().endswith(".png"))
        except OSError:
            return []

    def _compta_get(self, login, parts, query) -> Reply:
        C = self._compta_for(login)
        if not parts:
            entites = C.resume()   # vide tant qu'aucune entreprise n'est configurée : alors aucun logo du code commun n'est listé non plus
            return Reply(200, {"enabled": True, "entites": entites, "logos": self._logos() if entites else [], "agent": False})
        entity = parts[0]
        demo = query.get("demo", ["0"])[0] == "1"
        if len(parts) == 1:
            return Reply(200, C.etat(entity, demo))
        what = parts[1]
        if what in ("pdf", "facturx") and len(parts) == 3:
            did = int(parts[2])
            fx = what == "facturx" or query.get("facturx", ["0"])[0] == "1"
            data = C.pdf(entity, did, facturx=fx)
            d = C.document(entity, did)
            name = re.sub(r"[^A-Za-z0-9_.-]", "_", d["number"] or "brouillon-%s" % d["id"]) + ("-facturx" if fx else "") + ".pdf"
            return Reply(200, data, "application/pdf", {"Content-Disposition": 'inline; filename="%s"' % name})
        if what == "xml" and len(parts) == 3:
            return Reply(200, C.facturx_xml(entity, int(parts[2])).encode("utf-8"), "application/xml; charset=utf-8")
        if what == "doc" and len(parts) == 3:
            return Reply(200, C.document(entity, int(parts[2])))
        if what == "relance" and len(parts) == 3:
            return Reply(200, C.relance_texte(entity, int(parts[2])))
        if what == "recettes.csv":
            return Reply(200, C.recettes_csv(entity, query.get("annee", [None])[0], demo).encode("utf-8-sig"), "text/csv; charset=utf-8",
                         {"Content-Disposition": 'attachment; filename="recettes.csv"'})
        if what == "controle":
            return Reply(200, C.controle(entity))
        return _err(404, "inconnu")

    _COMPTA_OPS = ("client", "doc", "client_chercher", "devis_vocal", "devis_corriger", "devis_valider", "doc_supprimer",
                   "devis_statut", "convertir", "emettre", "envoye", "paiement", "paiement_annuler", "avoir", "profil",
                   "profil_confirmer", "demo_charger", "demo_retirer")

    def _compta_post(self, login, parts, b, actor="human") -> Reply:
        if len(parts) != 2:
            return _err(404, "inconnu")
        entity, op = parts
        C = self._compta_for(login)
        demo = bool(b.get("demo"))
        if op == "client":
            return Reply(200, C.save_client(entity, b, actor, demo=demo))
        if op == "doc":
            return Reply(200, C.save_doc(entity, b, actor, demo=demo))
        if op == "client_chercher":
            res = C.chercher_clients(entity, b.get("q") or b.get("client") or "", demo)
            return Reply(200, {"ok": True, "niveau": res["niveau"], "clients": [C._client_court(x) for x in res["clients"]]})
        if op == "devis_vocal":
            return Reply(200, C.devis_vocal(entity, b, actor, demo=demo))
        if op == "devis_corriger":
            return Reply(200, C.devis_corriger(entity, b.get("id"), b, actor))
        if op == "devis_valider":
            return Reply(200, C.devis_valider(entity, b.get("id"), actor, b.get("phrase") or ""))
        if op == "doc_supprimer":
            return Reply(200, C.supprimer_brouillon(entity, b.get("id"), actor))
        if op == "devis_statut":
            return Reply(200, C.devis_statut(entity, b.get("id"), b.get("statut"), actor))
        if op == "convertir":
            return Reply(200, C.convertir(entity, b.get("id"), actor))
        if op == "emettre":
            return Reply(200, C.emettre(entity, b.get("id"), actor, b.get("service_date"), b.get("due_date")))
        if op == "envoye":
            return Reply(200, C.envoye(entity, b.get("id"), actor, b.get("canal") or "manuel"))
        if op == "paiement":
            return Reply(200, C.paiement(entity, b.get("id"), b.get("amount"), b.get("date"), b.get("mode") or "virement", b.get("ref") or "", actor))
        if op == "paiement_annuler":
            return Reply(200, C.annuler_paiement(entity, b.get("payment_id"), b.get("motif"), actor))
        if op == "avoir":
            return Reply(200, C.avoir(entity, b.get("id"), b.get("reason"), b.get("lines"), actor))
        if op == "profil":
            if b.get("logo") and b["logo"] not in self._logos():
                return _err(422, "Logo inconnu")
            return Reply(200, C.set_profil(entity, b, actor))
        if op == "profil_confirmer":
            return Reply(200, C.confirmer_profil(entity, actor))
        if op == "demo_charger":
            return Reply(200, C.demo_charger(entity, actor))
        if op == "demo_retirer":
            return Reply(200, C.demo_retirer(entity, actor))
        return _err(404, "inconnu")

    # --- PDCA ----------------------------------------------------------------------------------------
    def _pdca_get(self, login) -> Reply:
        P = self._pdca_for(login)
        if not P.enabled:
            return Reply(200, {"enabled": False})
        return Reply(200, P.snapshot())

    def _pdca_post(self, login, parts, b) -> Reply:
        if parts != ["importer"]:
            return _err(404, "inconnu")
        return Reply(200, self._pdca_for(login).ecrire(b.get("config")))

    # --- Pilotage (Stratégie) ------------------------------------------------------------------------
    def _pilotage_get(self, login) -> Reply:
        P = self._pilotage_for(login)
        P.initialiser()
        snap = P.snapshot()
        try:   # progression par projet : facultative, absente si PDCA absent ou illisible
            pd = self._pdca_for(login)
            snap["calcul"]["projets"] = pdca_lib.progression_projets(pd.snapshot()) if pd.enabled else []
        except Exception:
            snap["calcul"]["projets"] = []
        return Reply(200, dict(snap, enabled=True))

    def _pilotage_post(self, login, parts, b) -> Reply:
        P = self._pilotage_for(login)
        P.initialiser()
        if parts == ["cocher"]:
            return Reply(200, P.cocher(b.get("id"), b.get("fait")))
        if parts == ["action"]:
            return Reply(201, P.ajouter_action(b.get("titre"), b.get("date"), b.get("type"), b.get("resultat"), b.get("pourquoi")))
        if parts == ["importer"]:
            return Reply(200, P.ecrire(b.get("state")))
        return _err(404, "inconnu")

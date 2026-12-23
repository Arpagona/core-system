"""Dossiers FICTIFS pour la démonstration « relances de devis » (aucune donnée réelle, domaines .invalid).

    python3 dev/lancer.py --reset --port 8791 --data /tmp/demo-relances --echeances 3
    python3 dev/seed_relances.py --data /tmp/demo-relances --port 8791 --delai 20

Crée trois devis dont l'échéance tombe dans `--delai` secondes ; la détection périodique du serveur les traite seule.
  A : sans réponse, source fraîche  -> relance proposée, un seul contact
  B : réponse déjà reçue            -> aucune relance
  C : deux « Jean Martin »          -> choix du destinataire obligatoire
  D : source non synchronisée       -> « réponse non vérifiable », pas de relance (compte distinct)
"""
from __future__ import annotations

import argparse
import http.client
import json
import sqlite3
import time
from pathlib import Path

DEMO, MDP = "demo", "demo-arpagona-2026"


def requete(port, methode, chemin, corps=None, entetes=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    h = {"Content-Type": "application/json", "X-Arpagona": "1", **(entetes or {})}
    conn.request(methode, chemin, json.dumps(corps) if corps is not None else None, h)
    rep = conn.getresponse()
    brut = rep.read().decode()
    cookie = rep.getheader("Set-Cookie")
    conn.close()
    return rep.status, (json.loads(brut) if brut else {}), cookie


def contexte(a):
    st, _, cookie = requete(a.port, "POST", "/api/login", {"login": DEMO, "password": MDP})
    assert st == 200, "connexion refusée"
    session = {"Cookie": (cookie or "").split(";")[0]}
    requete(a.port, "GET", "/api/conversation", None, session)
    base = sqlite3.connect(str(a.data / "arpagona.db"))
    hermes_session = base.execute(
        "SELECT hermes_session_id FROM conversations c JOIN users u ON u.id=c.user_id"
        " WHERE u.login='demo' AND c.closed_at IS NULL").fetchone()[0]
    jeton = (a.data / "service_token").read_text().strip()
    return session, {"X-Arpagona-Service": jeton, "X-Hermes-Session": hermes_session}


def reponse_tardive(a, now) -> int:
    _, service = contexte(a)
    st, rep, _ = requete(a.port, "POST", "/internal/devis/reponses", {
        "source": "boite-fictive", "synchronise_le": now, "reponses": [
            {"ref": a.reponse, "recu_le": now - 5, "de": "client-fictif@exemple.invalid"}]}, service)
    print("réponse tardive", a.reponse, st, rep)
    return 0 if st == 200 else 1


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--data", type=Path, required=True)
    p.add_argument("--port", type=int, default=8791)
    p.add_argument("--delai", type=float, default=20.0, help="secondes avant l'échéance des relances")
    p.add_argument("--reponse", metavar="REF", help="simule l'arrivée tardive d'une réponse pour ce devis (flux synchronisé à l'instant)")
    p.add_argument("--compte-second", action="store_true", help="crée le compte fictif demo2 (isolation entre comptes)")
    a = p.parse_args()
    now = time.time()
    if a.compte_second:
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "services/arpagona-api"))
        from arpagona_api.store import Store
        store = Store(str(a.data / "arpagona.db"))
        if not store.user_by_login("demo2"):
            store.add_user("demo2", "Second compte fictif", "demo2-arpagona-2026")
        store.close()
        print("compte demo2 prêt")
        return 0
    if a.reponse:
        return reponse_tardive(a, now)
    st, _, cookie = requete(a.port, "POST", "/api/login", {"login": DEMO, "password": MDP})
    assert st == 200, "connexion refusée"
    session = {"Cookie": (cookie or "").split(";")[0]}
    requete(a.port, "GET", "/api/conversation", None, session)  # ouvre la conversation (session du moteur)
    jeton = (a.data / "service_token").read_text().strip()
    base = sqlite3.connect(str(a.data / "arpagona.db"))
    hermes_session = base.execute(
        "SELECT hermes_session_id FROM conversations c JOIN users u ON u.id=c.user_id"
        " WHERE u.login='demo' AND c.closed_at IS NULL").fetchone()[0]
    dossiers = [
        ("D-DEMO-A", "Atelier Fictif A", "200 supports usinés", [("Claire Durand", "claire.durand@atelier-fictif-a.invalid")]),
        ("D-DEMO-B", "Forge Fictive B", "50 brides inox", [("Marc Leroy", "marc.leroy@forge-fictive-b.invalid")]),
        ("D-DEMO-C", "Martin Industrie Fictive", "120 carters", [("Jean Martin", "jean.martin@martin-sa.invalid"),
                                                                 ("Jean Martin", "jmartin@martin-industrie.invalid")]),
    ]
    for ref, client, objet, contacts in dossiers:
        st, rep, _ = requete(a.port, "POST", "/api/devis", {
            "ref": ref, "client": client, "objet": objet, "envoye_le": now - 10 * 86400,
            "relance_le": now + a.delai, "contacts": [{"nom": n, "courriel": c} for n, c in contacts]}, session)
        print(ref, st, rep)
    # Flux de réponses d'une boîte fictive : B a répondu il y a 2 jours ; synchronisé à l'instant.
    st, rep, _ = requete(a.port, "POST", "/internal/devis/reponses", {
        "source": "boite-fictive", "synchronise_le": now, "reponses": [
            {"ref": "D-DEMO-B", "recu_le": now - 2 * 86400, "de": "marc.leroy@forge-fictive-b.invalid"}]},
        {"X-Arpagona-Service": jeton, "X-Hermes-Session": hermes_session})
    print("flux", st, rep)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

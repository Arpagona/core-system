"""« Ce que l'agent retient » : consulter, corriger, oublier — droits, preuves et traçabilité.

Chaîne testée : navigateur (client HTTP) -> API réelle -> console RÉELLE du portier -> faux Hindsight.
Le faux Hindsight imite le comportement observé sur Atlas (Hindsight 1.2.1) : un fait invalidé sort du rappel,
un document supprimé emporte ses faits, une correction de texte re-consolide les observations APRÈS un délai,
l'extrait brut (chunk) garde l'ancienne formulation tant que le document existe.
Données fictives uniquement. La preuve sur le vrai moteur est faite sur le banc (rapport daté).
"""
import hashlib
import json
import re
import sys
import tempfile
import threading
import unittest
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hindsight-gate"))
import gate  # noqa: E402

from arpagona_api.hermes import HermesClient  # noqa: E402
from arpagona_api.memoire import Console, Memoire, MemoireConfig, clean_text, echoes, fingerprint  # noqa: E402
from arpagona_api.server import App, make_handler  # noqa: E402
from arpagona_api.store import Store  # noqa: E402
from test_api import Client  # noqa: E402

TEAM = "bank-equipe"
BANKS = {"alice": "bank-alice", "bruno": "bank-bruno", "carla": "bank-carla"}
PW = {"alice": "mot-de-passe-alice-1", "bruno": "mot-de-passe-bruno-1", "carla": "mot-de-passe-carla-1",
      "externe": "mot-de-passe-externe-1"}
WORD = re.compile(r"\w+", re.UNICODE)


class FakeHindsight:
    """Faux moteur de mémoire (une instance, plusieurs banques)."""

    def __init__(self):
        self.units: dict[str, dict] = {}          # id -> unité (faits et observations)
        self.docs: dict[tuple[str, str], str] = {}  # (banque, document) -> texte brut
        self.lag = 0          # nombre de rappels pendant lesquels une observation corrigée garde l'ancien texte
        self.sticky = False   # défaut simulé : le moteur ne retire pas les observations d'un fait oublié
        self.recalls = 0
        self.seen: list[tuple[str, str]] = []
        self.lock = threading.Lock()
        engine = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                return

            def _go(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n) or b"{}") if n else {}
                with engine.lock:
                    try:
                        status, payload = engine.handle(self.command, self.path, body)
                    except Exception:  # un défaut du faux moteur doit se voir, pas se confondre avec un refus
                        import traceback
                        traceback.print_exc()
                        status, payload = 500, {"detail": "faux moteur en défaut"}
                engine.seen.append((self.command, urlsplit(self.path).path))
                data = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST = do_PATCH = do_DELETE = _go

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def stop(self):
        self.server.shutdown()
        self.server.server_close()

    # --- données de test -------------------------------------------------------
    def add_doc(self, bank, doc, raw, facts, tags=(), metadata=None):
        """Un document source et ses faits (+ une observation dérivée par fait). Retourne les ids des faits."""
        ids = []
        with self.lock:
            self.docs[(bank, doc)] = raw
            for i, text in enumerate(facts):
                uid = str(uuid.uuid4())
                self.units[uid] = {"id": uid, "bank": bank, "text": text + " | Involving: témoin", "context": "témoin fictif",
                                   "date": f"2026-12-0{i + 1}T10:00:00+00:00", "type": "world", "document_id": doc,
                                   "chunk_id": f"{bank}_{doc}_0", "tags": list(tags), "metadata": dict(metadata or {}),
                                   "state": "valid", "source_memory_ids": []}
                ids.append(uid)
                self._observe(bank, uid, text)
        return ids

    def _observe(self, bank, uid, text, stale_text=None):
        oid = str(uuid.uuid4())
        self.units[oid] = {"id": oid, "bank": bank, "text": text, "context": "", "date": "2026-12-01T10:00:00+00:00",
                           "type": "observation", "document_id": None, "chunk_id": None, "tags": [], "metadata": {},
                           "state": "valid", "source_memory_ids": [uid], "stale_text": stale_text, "stale_recalls": self.lag if stale_text else 0}

    def bank_units(self, bank, **kw):
        return [u for u in self.units.values() if u["bank"] == bank and all(u.get(k) == v for k, v in kw.items())]

    def everything_recalled(self, bank):
        """Tout le texte que le moteur peut rendre pour cette banque : faits valides, observations et extraits bruts."""
        texts = [u["text"] for u in self.bank_units(bank) if u["state"] == "valid"]
        texts += [u.get("stale_text") or "" for u in self.bank_units(bank) if u["state"] == "valid"]
        texts += [raw for (b, _), raw in self.docs.items() if b == bank]
        return "\n".join(texts)

    # --- API Hindsight imitée ----------------------------------------------------
    def handle(self, method, raw_path, body):
        parts = urlsplit(raw_path)
        path, query = parts.path, parse_qs(parts.query)
        m = re.match(r"^/v1/default/banks/([^/]+)(/.*)?$", path)
        if not m:
            return 404, {}
        bank, rest = m.group(1), m.group(2) or ""
        if method == "GET" and rest == "/memories/list":
            items = [u for u in self.bank_units(bank)
                     if (not query.get("state") or u["state"] == query["state"][0])
                     and (not query.get("type") or u["type"] == query["type"][0])
                     and (not query.get("document_id") or u["document_id"] == query["document_id"][0])
                     and (not query.get("q") or query["q"][0].lower() in u["text"].lower())]
            items.sort(key=lambda u: u["date"], reverse=True)
            limit, offset = int(query.get("limit", ["100"])[0]), int(query.get("offset", ["0"])[0])
            out = [{**u, "fact_type": u["type"]} for u in items[offset:offset + limit]]
            return 200, {"items": out, "total": len(items), "limit": limit, "offset": offset}
        m2 = re.match(r"^/memories/([0-9a-f-]{36})$", rest)
        if m2:
            unit = self.units.get(m2.group(1))
            if unit is None or unit["bank"] != bank:
                return 404, {"detail": "not found"}
            if method == "GET":
                return 200, dict(unit)
            if method == "PATCH":
                if "text" in body:
                    if not self.sticky:
                        self._drop_observations(unit["id"])
                    old = unit["text"]
                    unit["text"] = body["text"]
                    if "context" in body:
                        unit["context"] = body["context"]
                    if "entities" in body:
                        unit["entities"] = body["entities"]
                    if body["text"] != "[oublié]":
                        self._observe(bank, unit["id"], body["text"], stale_text=old)
                if body.get("state") == "invalidated":
                    unit["state"] = "invalidated"
                    if not self.sticky:
                        self._drop_observations(unit["id"])
                return 200, dict(unit)
        if method == "GET" and (m3 := re.match(r"^/documents/([^/]+)/chunks$", rest)):
            raw = self.docs.get((bank, m3.group(1)))
            if raw is None:
                return 404, {}
            return 200, {"items": [{"chunk_id": f"{bank}_{m3.group(1)}_0", "chunk_text": raw}], "total": 1}
        if method == "DELETE" and (m4 := re.match(r"^/documents/([^/]+)$", rest)):
            doc = m4.group(1)
            if (bank, doc) not in self.docs:
                return 404, {}
            gone = [u["id"] for u in self.bank_units(bank, document_id=doc)]
            for uid in gone:
                self._drop_observations(uid)
                del self.units[uid]
            del self.docs[(bank, doc)]
            return 200, {"success": True, "memory_units_deleted": len(gone)}
        if method == "POST" and rest == "/memories/recall":
            self.recalls += 1
            q = set(w for w in WORD.findall(body["query"].lower()) if len(w) > 3)
            results, chunks = [], {}
            for u in self.bank_units(bank):
                if u["state"] != "valid":
                    continue
                shown = u["text"]
                if u.get("stale_text") and u["stale_recalls"] > 0:
                    shown = u["stale_text"]
                    u["stale_recalls"] -= 1
                    if u["stale_recalls"] <= 0:
                        u["stale_text"] = None
                if q & set(WORD.findall(shown.lower())):
                    results.append({"id": u["id"], "text": shown, "type": u["type"], "chunk_id": u["chunk_id"]})
                    if (body.get("include") or {}).get("chunks") is not None and u["chunk_id"]:
                        raw = self.docs.get((bank, u["document_id"]))
                        if raw is not None:
                            chunks[u["chunk_id"]] = {"id": u["chunk_id"], "text": raw}
            return 200, {"results": results, "chunks": chunks}
        return 404, {"detail": "route inconnue du faux moteur"}

    def _drop_observations(self, uid):
        for oid in [o["id"] for o in self.units.values() if o["type"] == "observation" and uid in o["source_memory_ids"]]:
            del self.units[oid]


class MemoireBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        (root / "web").mkdir()
        (root / "web" / "index.html").write_text("<title>x</title>", encoding="utf-8")
        self.hs = FakeHindsight()
        token = "jeton-console-fictif"
        console = gate.Console(hashlib.sha256(token.encode()).hexdigest(), set(BANKS.values()) | {TEAM})
        self.gate_server = ThreadingHTTPServer(("127.0.0.1", 0), gate.make_handler(console, self.hs.url, "cle-amont"))
        self.gate_server.daemon_threads = True
        threading.Thread(target=self.gate_server.serve_forever, daemon=True).start()
        gate_url = f"http://127.0.0.1:{self.gate_server.server_address[1]}"
        self.store = Store(str(root / "t.db"))
        self.store.add_user("carla", "Carla", PW["carla"])   # le premier compte d'une instance est administrateur
        for login, password in PW.items():
            if login != "carla":
                self.store.add_user(login, login.capitalize(), password, role="membre")
        self.app = App(self.store, HermesClient("http://127.0.0.1:9", "cle"), root / "web", False)
        conf = MemoireConfig(gate_url, token, TEAM, dict(BANKS), verify_seconds=1.5, poll_seconds=0.05)
        self.sleeps = []
        self.app.memoire = Memoire(conf, Console(gate_url, token))
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.app))
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.port = self.server.server_address[1]
        # Jeu fictif : deux comptes avec des souvenirs privés, trois faits d'équipe de deux auteurs.
        self.A_MARK, self.B_MARK, self.T_MARK = "Brumaline-A1", "Opaline-B1", "Cobaltine-T1"
        self.a_multi = self.hs.add_doc(BANKS["alice"], "sess-a1",
                                       f"Alice : mon fournisseur est Valdorine, gabarit {self.A_MARK}. Camille paie à 45 jours fin de mois. Merci.",
                                       [f"Le fournisseur de Camille est Valdorine, gabarit {self.A_MARK}.",
                                        "Camille paie à 45 jours fin de mois."])
        self.a_single = self.hs.add_doc(BANKS["alice"], "sess-a2", "Alice : mon code d'accès fictif est ZZ-91.",
                                        ["Alice range ses échantillons dans le casier ZZ-91."])
        self.b_single = self.hs.add_doc(BANKS["bruno"], "sess-b1", f"Bruno : le casier s'appelle {self.B_MARK}.",
                                        [f"Bruno utilise le casier {self.B_MARK}."])
        # Fait d'équipe issu d'un message privé : le texte brut du document contient un message privé qui ne doit JAMAIS sortir.
        self.PRIVATE = "MESSAGE-PRIVE-SECRET-DE-ALICE"
        self.t_alice = self.hs.add_doc(TEAM, "dep-1", f"{self.PRIVATE} : la peinture standard est {self.T_MARK}.",
                                       [f"La peinture standard de l'atelier Zéphyrine est {self.T_MARK}."],
                                       tags=["auteur:alice", "zone:equipe"], metadata={"auteur": "alice", "source": "agent:alice", "zone": "equipe"})[0]
        self.t_bruno = self.hs.add_doc(TEAM, "dep-2", "Bruno : livraison le jeudi.", ["La livraison de l'atelier Zéphyrine a lieu le jeudi."],
                                       tags=["auteur:bruno", "zone:equipe"], metadata={"auteur": "bruno", "source": "agent:bruno", "zone": "equipe"})[0]
        self.t_nameless = self.hs.add_doc(TEAM, "dep-3", "Fait sans auteur.", ["L'atelier ferme en août."],
                                          tags=["zone:equipe"], metadata={"zone": "equipe", "source": "session:20261201-secret"})[0]

    def tearDown(self):
        for s in (self.server, self.gate_server):
            s.shutdown()
            s.server_close()
        self.hs.stop()
        self.store.close()
        self.tmp.cleanup()

    def client(self, login):
        c = Client(self.port)
        self.assertEqual(c.login(login, PW[login]), 200)
        return c

    def get(self, client, path="/api/memoire"):
        status, raw, _ = client.call("GET", path)
        return status, json.loads(raw)

    def facts(self, client, zone="tout"):
        status, data = self.get(client, f"/api/memoire?zone={zone}")
        self.assertEqual(status, 200, data)
        return data["faits"]

    def find(self, facts, needle):
        found = [f for f in facts if needle in f["texte"]]
        self.assertEqual(len(found), 1, (needle, [f["texte"] for f in facts]))
        return found[0]

    def write(self, client, op, fact, **extra):
        body = {"zone": fact["zone"], "id": fact["id"], "empreinte": fact["empreinte"], "confirme": True}
        body.update(extra)
        status, raw, _ = client.call("POST", f"/api/memoire/{op}", body)
        return status, json.loads(raw)

    def audit_text(self):
        return json.dumps([dict(r) for r in self.store.audit_rows(1000)], ensure_ascii=False)


class ConsultationTest(MemoireBase):
    def test_chacun_voit_son_prive_et_l_equipe_jamais_le_prive_de_l_autre(self):
        alice, bruno = self.facts(self.client("alice")), self.facts(self.client("bruno"))
        a_text, b_text = json.dumps(alice, ensure_ascii=False), json.dumps(bruno, ensure_ascii=False)
        self.assertIn(self.A_MARK, a_text)
        self.assertNotIn(self.B_MARK, a_text)
        self.assertIn(self.B_MARK, b_text)
        self.assertNotIn(self.A_MARK, b_text)
        self.assertEqual({f["zone"] for f in alice}, {"perso", "equipe"})
        # L'équipe se lit des deux côtés.
        for facts in (alice, bruno):
            self.assertIn(self.T_MARK, json.dumps([f for f in facts if f["zone"] == "equipe"], ensure_ascii=False))

    def test_administrateur_ne_lit_pas_le_prive_des_autres(self):
        carla = self.facts(self.client("carla"))
        text = json.dumps(carla, ensure_ascii=False)
        self.assertNotIn(self.A_MARK, text)
        self.assertNotIn(self.B_MARK, text)
        self.assertEqual({f["zone"] for f in carla}, {"equipe"})

    def test_portee_source_et_droits_affiches(self):
        alice = self.client("alice")
        facts = self.facts(alice)
        perso = self.find(facts, "casier ZZ-91")
        self.assertEqual((perso["portee"], perso["zone"]), ("privé", "perso"))
        self.assertTrue(perso["source"]["disponible"] and perso["droits"]["oublier"])
        mine = self.find(facts, self.T_MARK)
        self.assertEqual((mine["portee"], mine["auteur"]), ("équipe", "alice"))
        self.assertFalse(mine["source"]["disponible"])
        self.assertIn("Déposé par alice", mine["source"]["libelle"])
        self.assertTrue(mine["droits"]["corriger"])
        other = self.find(facts, "livraison")
        self.assertFalse(other["droits"]["corriger"] or other["droits"]["oublier"])
        self.assertIn("bruno", other["droits"]["raison"])

    def test_message_prive_source_d_un_fait_d_equipe_jamais_expose(self):
        for login in ("alice", "bruno", "carla"):
            client = self.client(login)
            blob = json.dumps(self.facts(client), ensure_ascii=False)
            self.assertNotIn(self.PRIVATE, blob, login)
            self.assertNotIn("session:20261201-secret", blob, login)  # étiquette de source hors liste blanche : masquée
            status, data = self.get(client, f"/api/memoire/source?id={self.t_alice}")
            self.assertEqual(status, 404, login)                      # la source ne se lit que pour un souvenir PRIVÉ
            self.assertNotIn(self.PRIVATE, json.dumps(data))
        self.assertTrue(all("/chunks" not in p or "bank-equipe" not in p for _, p in self.hs.seen))

    def test_extrait_source_du_prive_reserve_au_proprietaire(self):
        alice, bruno = self.client("alice"), self.client("bruno")
        fact = self.find(self.facts(alice), self.A_MARK)
        status, data = self.get(alice, f"/api/memoire/source?id={fact['id']}")
        self.assertEqual(status, 200)
        self.assertIn("Valdorine", data["extrait"])
        status, data = self.get(bruno, f"/api/memoire/source?id={fact['id']}")
        self.assertEqual(status, 404)
        self.assertNotIn("Valdorine", json.dumps(data))

    def test_faits_sans_auteur_et_texte_propre(self):
        facts = self.facts(self.client("alice"))
        nameless = self.find(facts, "ferme en août")
        self.assertIsNone(nameless["auteur"])
        self.assertFalse(nameless["droits"]["oublier"])
        self.assertTrue(all(" | Involving" not in f["texte"] for f in facts))
        self.assertTrue(all(f["texte"] != "[oublié]" for f in facts))

    def test_sans_session_sans_moteur_ou_sans_memoire(self):
        self.assertEqual(Client(self.port).call("GET", "/api/memoire")[0], 401)
        self.assertEqual(Client(self.port).call("POST", "/api/memoire/oublier", {"zone": "perso"})[0], 401)
        externe = self.client("externe")                       # compte sans banque : refusé, rien d'autre
        self.assertEqual(externe.call("GET", "/api/memoire")[0], 403)
        self.app.memoire = None
        self.assertEqual(self.client("alice").call("GET", "/api/memoire")[0], 503)

    def test_moteur_injoignable(self):
        self.hs.stop()
        status, data = self.get(self.client("alice"), "/api/memoire?zone=perso")
        self.assertEqual(status, 200)  # la liste porte une alerte, pas une erreur muette
        self.assertEqual(data["faits"], [])
        self.assertTrue(data["alertes"])


class DroitsTest(MemoireBase):
    def snapshot(self, uid):
        u = self.hs.units[uid]
        return (u["text"], u["state"])

    def test_refus_croise_prive(self):
        alice, bruno, carla = self.client("alice"), self.client("bruno"), self.client("carla")
        fact = self.find(self.facts(alice), self.A_MARK)
        before = self.snapshot(fact["id"])
        for intruder in (bruno, carla):
            # L'identifiant de souvenir de l'autre, en zone « perso » : introuvable dans SA banque.
            for op, extra in (("oublier", {}), ("corriger", {"texte": "falsifié par un autre compte"})):
                status, data = self.write(intruder, op, fact, **extra)
                self.assertEqual(status, 404, (op, data))
        # Un nom de banque envoyé par le navigateur est ignoré.
        status, raw, _ = bruno.call("POST", "/api/memoire/oublier", {"zone": "perso", "id": fact["id"], "bank": BANKS["alice"],
                                                                        "banque": BANKS["alice"], "empreinte": fact["empreinte"], "confirme": True})
        self.assertEqual(status, 404)
        self.assertEqual(self.snapshot(fact["id"]), before)
        self.assertEqual(self.facts(alice)[0]["zone"] in ("perso", "equipe"), True)

    def test_equipe_modification_selon_habilitation(self):
        alice, bruno, carla = self.client("alice"), self.client("bruno"), self.client("carla")
        fact = self.find(self.facts(bruno), self.T_MARK)          # fait déposé par alice
        before = self.snapshot(fact["id"])
        # Bruno (membre, pas auteur) : lecture oui, modification non.
        for op, extra in (("oublier", {}), ("corriger", {"texte": "La peinture standard est rouge vif."})):
            status, data = self.write(bruno, op, fact, **extra)
            self.assertEqual(status, 403, (op, data))
            self.assertIn("alice", data["error"])
        self.assertEqual(self.snapshot(fact["id"]), before)
        # L'auteur corrige, l'administrateur oublie le fait d'un autre.
        status, data = self.write(alice, "corriger", fact, texte="La peinture standard de l'atelier Zéphyrine est Cobaltine-T2.")
        self.assertEqual(status, 200, data)
        other = self.find(self.facts(carla), "livraison")
        status, data = self.write(carla, "oublier", other)
        self.assertEqual(status, 200, data)
        self.assertNotIn(other["id"], self.hs.units)   # sa source ne portait que ce fait : supprimée avec lui
        # Fait d'équipe sans auteur : administrateur seulement.
        nameless = self.find(self.facts(bruno), "ferme en août")
        self.assertEqual(self.write(bruno, "oublier", nameless)[0], 403)
        self.assertEqual(self.write(carla, "oublier", nameless)[0], 200)

    def test_confirmation_et_empreinte_obligatoires(self):
        alice = self.client("alice")
        fact = self.find(self.facts(alice), "casier ZZ-91")
        for body in ({"zone": "perso", "id": fact["id"], "empreinte": fact["empreinte"]},
                     {"zone": "perso", "id": fact["id"], "empreinte": fact["empreinte"], "confirme": "oui"},
                     {"zone": "perso", "id": fact["id"], "empreinte": fact["empreinte"], "confirme": False}):
            self.assertEqual(alice.call("POST", "/api/memoire/oublier", body)[0], 400, body)
        self.assertEqual(self.write(alice, "oublier", {**fact, "empreinte": "0" * 16})[0], 409)
        self.assertEqual(alice.call("POST", "/api/memoire/oublier", {"zone": "inconnue", "id": fact["id"], "confirme": True})[0], 400)
        self.assertEqual(alice.call("POST", "/api/memoire/oublier", {"zone": "perso", "id": "pas-un-uuid", "confirme": True})[0], 400)
        self.assertEqual(alice.call("POST", "/api/memoire/oublier", {"zone": "perso", "id": fact["id"], "confirme": True}, marker=False)[0], 400)
        self.assertEqual(self.hs.units[fact["id"]]["state"], "valid")  # aucun refus n'a touché le moteur

    def test_correction_equipe_refuse_secret_et_courrier(self):
        alice = self.client("alice")
        fact = self.find(self.facts(alice), self.T_MARK)
        for text in ("le mot de passe du portail est abc", "From: a@x.fr\nTo: b@y.fr\nSubject: x\ncorps"):
            self.assertEqual(self.write(alice, "corriger", fact, texte=text)[0], 422)
        self.assertEqual(self.write(alice, "corriger", fact, texte="x")[0], 400)
        self.assertEqual(self.write(alice, "corriger", fact, texte=clean_text(self.hs.units[fact["id"]]["text"]))[0], 400)
        self.assertIn(self.T_MARK, self.hs.units[fact["id"]]["text"])


class OubliTest(MemoireBase):
    def test_oubli_efface_dans_le_moteur_pas_seulement_a_l_ecran(self):
        alice = self.client("alice")
        fact = self.find(self.facts(alice), "casier ZZ-91")
        # Avant : le moteur rappelle la valeur.
        self.assertIn("ZZ-91", self.hs.everything_recalled(BANKS["alice"]))
        status, data = self.write(alice, "oublier", fact)
        self.assertEqual(status, 200, data)
        proof = data["verification"]
        self.assertTrue(proof["verifie"] and not proof["ancienne_valeur_rappelee"], proof)
        self.assertTrue(proof["source_supprimee"])  # l'échange ne portait que ce souvenir
        # Après : ni fait, ni observation dérivée, ni extrait brut ne contient plus la valeur.
        self.assertNotIn("ZZ-91", self.hs.everything_recalled(BANKS["alice"]))
        self.assertNotIn(fact["id"], [f["id"] for f in self.facts(alice)])
        # Interrogation directe du moteur, comme le fait l'agent (avec extraits bruts demandés).
        rec = self.hs.handle("POST", f"/v1/default/banks/{BANKS['alice']}/memories/recall",
                             {"query": "casier ZZ-91 échantillons", "include": {"chunks": {}}})[1]
        self.assertNotIn("ZZ-91", json.dumps(rec, ensure_ascii=False))
        # Les autres souvenirs d'Alice sont intacts.
        self.assertIn(self.A_MARK, json.dumps(self.facts(alice), ensure_ascii=False))

    def test_oubli_d_un_souvenir_dans_un_echange_partage_signale_la_source_puis_la_purge(self):
        alice = self.client("alice")
        fact = self.find(self.facts(alice), self.A_MARK)
        self.assertEqual(fact["souvenirs_meme_source"], 1)
        status, data = self.write(alice, "oublier", fact)
        self.assertEqual(status, 200, data)
        proof = data["verification"]
        self.assertTrue(proof["verifie"], proof)            # le moteur ne rappelle plus le fait
        self.assertFalse(proof["source_supprimee"])
        self.assertIn("conservée", proof["source_brute"])   # mais le texte brut de l'échange existe encore : dit franchement
        self.assertIn(self.A_MARK, self.hs.docs[(BANKS["alice"], "sess-a1")])
        # Le second souvenir du même échange survit.
        sibling = self.find(self.facts(alice), "45 jours")
        status, data = self.write(alice, "oublier", sibling, purger_source=True)
        self.assertEqual(status, 200, data)
        self.assertTrue(data["verification"]["source_supprimee"])
        self.assertNotIn(self.A_MARK, self.hs.everything_recalled(BANKS["alice"]))
        self.assertNotIn("45 jours", self.hs.everything_recalled(BANKS["alice"]))

    def test_purge_de_la_source_emporte_les_autres_souvenirs_et_le_dit(self):
        alice = self.client("alice")
        fact = self.find(self.facts(alice), self.A_MARK)
        status, data = self.write(alice, "oublier", fact, purger_source=True)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["verification"]["souvenirs_emportes_avec_la_source"], 1)
        self.assertNotIn("Valdorine", self.hs.everything_recalled(BANKS["alice"]))

    def test_oubli_d_un_fait_d_equipe_efface_le_texte_prive_du_document_source(self):
        alice = self.client("alice")
        fact = self.find(self.facts(alice), self.T_MARK)
        status, data = self.write(alice, "oublier", fact)
        self.assertEqual(status, 200, data)
        self.assertTrue(data["verification"]["verifie"] and data["verification"]["source_supprimee"])
        recalled = self.hs.everything_recalled(TEAM)
        self.assertNotIn(self.T_MARK, recalled)
        self.assertNotIn(self.PRIVATE, recalled)
        # Les autres faits d'équipe restent lisibles de tous.
        self.assertIn("livraison", json.dumps(self.facts(self.client("bruno")), ensure_ascii=False))

    def test_la_preuve_n_est_pas_complaisante_un_moteur_qui_garde_l_observation_est_detecte(self):
        self.hs.sticky = True       # défaut simulé : l'observation dérivée du fait oublié reste rappelée
        alice = self.client("alice")
        fact = self.find(self.facts(alice), "45 jours")      # échange partagé : le texte reste, l'observation aussi
        status, data = self.write(alice, "oublier", fact)
        self.assertEqual(status, 200)
        proof = data["verification"]
        self.assertFalse(proof["verifie"], proof)           # l'API ne déclare pas « oublié » sans preuve
        self.assertTrue(proof["ancienne_valeur_rappelee"] or proof["observations_liees"])

    def test_trace_sans_contenu(self):
        alice, carla = self.client("alice"), self.client("carla")
        mine = self.find(self.facts(alice), "casier ZZ-91")
        team = self.find(self.facts(alice), self.T_MARK)
        self.write(alice, "oublier", mine)
        self.write(alice, "corriger", team, texte="La peinture standard est désormais Nacarine-NEW.")
        self.write(carla, "oublier", self.find(self.facts(carla), "livraison"))
        self.write(self.client("bruno"), "oublier", team)   # refus : tracé aussi
        trail = self.audit_text()
        for secret in ("ZZ-91", self.T_MARK, "Nacarine", "livraison", self.PRIVATE, "casier"):
            self.assertNotIn(secret, trail)
        self.assertIn("memoire_oublier", trail)
        self.assertIn("memoire_corriger", trail)
        self.assertIn("memoire_oublier_refus", trail)
        self.assertIn("verifie=True", trail)


class CorrectionTest(MemoireBase):
    def test_correction_remplace_la_valeur_et_le_rappel_suit(self):
        self.hs.lag = 2            # le moteur re-consolide avec retard : l'API doit attendre et relire
        alice = self.client("alice")
        fact = self.find(self.facts(alice), "45 jours")
        status, data = self.write(alice, "corriger", fact, texte="Camille paie à 60 jours fin de mois.")
        self.assertEqual(status, 200, data)
        proof = data["verification"]
        self.assertTrue(proof["verifie"] and not proof["ancienne_valeur_rappelee"], proof)
        self.assertEqual(data["fait"]["texte"], "Camille paie à 60 jours fin de mois.")
        # Le moteur ne rappelle plus « 45 jours » dans les faits ni dans les observations.
        live = [u["text"] for u in self.hs.bank_units(BANKS["alice"]) if u["state"] == "valid"]
        self.assertTrue(any("60 jours" in t for t in live))
        self.assertFalse(any("45 jours" in t for t in live))
        self.assertGreaterEqual(self.hs.recalls, 2)         # la preuve a relu le moteur plusieurs fois (retard simulé)
        # Franchise sur le texte brut de l'échange : il garde l'ancienne formulation, et l'API le dit.
        self.assertIn("45 jours", self.hs.docs[(BANKS["alice"], "sess-a1")])
        self.assertIn("conservée", proof["source_brute"])

    def test_correction_d_un_fait_d_equipe_par_son_auteur(self):
        alice, bruno = self.client("alice"), self.client("bruno")
        fact = self.find(self.facts(alice), self.T_MARK)
        status, data = self.write(alice, "corriger", fact, texte="La peinture standard de l'atelier Zéphyrine est Cobaltine-T2.")
        self.assertEqual(status, 200, data)
        seen_by_bruno = self.find(self.facts(bruno), "peinture standard")
        self.assertIn("Cobaltine-T2", seen_by_bruno["texte"])
        self.assertEqual(seen_by_bruno["auteur"], "alice")   # la correction ne change pas l'auteur
        # L'ancienne empreinte est périmée : un second écran n'écrase pas une correction plus récente.
        self.assertEqual(self.write(alice, "corriger", fact, texte="Autre valeur Cobaltine-T3 pour la peinture.")[0], 409)


class ParamTest(unittest.TestCase):
    def test_echo_et_empreinte(self):
        self.assertTrue(echoes("Camille paie ses factures à 45 jours fin de mois.", "Camille paie ses factures à 45 jours fin de mois. | Involving: C"))
        self.assertFalse(echoes("Camille paie ses factures à 60 jours fin de mois.", "Le casier ZZ-91 sert aux échantillons."))
        self.assertNotEqual(fingerprint("a"), fingerprint("b"))

    def test_configuration(self):
        with tempfile.TemporaryDirectory() as tmp:
            token = Path(tmp, "t")
            token.write_text("abc\n", encoding="ascii")
            conf = Path(tmp, "m.json")
            conf.write_text(json.dumps({"console_url": "http://127.0.0.1:1/", "console_token_file": str(token),
                                        "team_bank": "eq", "banks": {"a": "pa", "b": "pb"}}), encoding="utf-8")
            loaded = MemoireConfig.load(conf)
            self.assertEqual((loaded.console_url, loaded.console_token), ("http://127.0.0.1:1", "abc"))
            conf.write_text(json.dumps({"console_url": "http://x", "console_token_file": str(token),
                                        "team_bank": "pa", "banks": {"a": "pa"}}), encoding="utf-8")
            with self.assertRaises(ValueError):
                MemoireConfig.load(conf)


if __name__ == "__main__":
    unittest.main()

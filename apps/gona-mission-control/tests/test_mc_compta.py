import json, subprocess, sys, tempfile, threading, unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mc_compta


class H(BaseHTTPRequestHandler):
    seen = []

    def log_message(self, *a):
        pass

    def do_GET(self):
        H.seen.append(('GET', self.path, self.headers.get('X-MC-Token')))
        self.send_response(200); self.end_headers(); self.wfile.write(b'%PDF-fixture')

    def do_POST(self):
        body = self.rfile.read(int(self.headers['Content-Length']))
        H.seen.append(('POST', self.path, json.loads(body)))
        self.send_response(403 if self.path.endswith('/emettre') else 200)
        self.send_header('Content-Type', 'application/json'); self.end_headers()
        self.wfile.write(json.dumps({'error': 'Réservé à Thibaud'} if self.path.endswith('/emettre') else {'id': 1, 'status': 'brouillon'}).encode())


class McComptaTests(unittest.TestCase):
    def test_cli_prepare_et_refus(self):
        srv = HTTPServer(('127.0.0.1', 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
        tmp = Path(tempfile.mkdtemp()); (tmp / 'gona-mission-control').mkdir(); (tmp / 'gona-mission-control/token').write_text('tok')
        mc_compta.PROFILE, mc_compta.TOKEN_FILE, mc_compta.PORT = tmp, tmp / 'gona-mission-control/token', str(srv.server_port)
        r = mc_compta.call('/api/compta/lab3d/doc', {'type': 'devis'})
        self.assertEqual(r['status'], 'brouillon')
        r = mc_compta.call('/api/compta/lab3d/emettre', {'id': 1})
        self.assertIn('Thibaud', r['error'])
        out = tmp / 'x.pdf'
        self.assertEqual(mc_compta.main(['pdf', 'lab3d', '1', '--out', str(out)]), 0)
        self.assertEqual(out.read_bytes(), b'%PDF-fixture')
        self.assertEqual(H.seen[-1][2], 'tok')
        self.assertEqual(mc_compta.main(['devis-vocal', 'lab3d', '--client', 'Martin', '--montant', '300', '--prestation', 'Scan', '--demo']), 0)
        self.assertEqual(H.seen[-1][1:], ('/api/compta/lab3d/devis_vocal', {'client': 'Martin', 'prestation': 'Scan', 'montant': '300', 'demo': True}))
        self.assertEqual(mc_compta.main(['devis-corriger', 'lab3d', '7', '--montant', '350', '--ajouter', 'Déplacement:2:40']), 0)
        self.assertEqual(H.seen[-1][1:], ('/api/compta/lab3d/devis_corriger', {'id': 7, 'montant': '350', 'ajouter': {'desc': 'Déplacement', 'qty': '2', 'pu_ht': '40'}}))
        srv.shutdown()


if __name__ == '__main__':
    unittest.main()

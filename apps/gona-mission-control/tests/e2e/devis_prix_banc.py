"""Banc de bout en bout du devis chiffré (démo isolée) : vrai serveur Mission Control en bac à sable, vrai Compta [DEMO],
vrai QCM « À toi », vraie interface (bureau puis mobile), hook réel. Brouillon de mail = fichier .eml ; aucune boîte, aucun envoi,
aucune donnée réelle. Usage : python3 devis_prix_banc.py <dossier captures> [desktop|mobile]"""
import json, os, re, subprocess, sys, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else '.').resolve(); OUT.mkdir(parents=True, exist_ok=True)
VPS = sys.argv[2:] or ['desktop', 'mobile']
tmp = Path(tempfile.mkdtemp(prefix='devis-banc-', dir=os.environ.get('TMPDIR')))
port = 8761
env = dict(os.environ, GONA_MC_COMPTA_DIR=str(tmp / 'compta'), GONA_QCM_DIR=str(tmp / 'qcm'), GONA_QCM_DECISIONS=str(tmp / 'decisions.jsonl'),
           GONA_MC_COMPTA='1', GONA_PROFILE=str(tmp), GONA_MC_PROFILE=str(tmp), GONA_MC_COMPTA_GIT='0')
(tmp / 'qcm' / 'sets').mkdir(parents=True)
(tmp / 'pdca.json').write_text(json.dumps({'maj': '2026-12-17', 'domaines': {}}))
env['GONA_MC_PDCA_FILE'] = str(tmp / 'pdca.json')
srv = subprocess.Popen([sys.executable, str(ROOT / 'tests/e2e/sandbox.py'), str(port)], env=env, stdout=subprocess.PIPE, text=True)
line = srv.stdout.readline()
m = re.search(r'sandbox prêt (\d+) (\S+)', line)
assert m, line
sb = Path(m.group(2)); token = (sb / 'token').read_text().strip()
env.update(GONA_MC_TOKEN_FILE=str(sb / 'token'), GONA_MC_PORT=str(port))
fails = 0


def ok(k, cond, x=''):
    global fails
    print(('PASS ' if cond else 'FAIL ') + k + (' · ' + str(x) if x else ''), flush=True)
    fails += 0 if cond else 1


def cli(*a):
    r = subprocess.run([sys.executable, str(ROOT / 'mc_compta.py'), *a], env=env, capture_output=True, text=True, timeout=120)
    return json.loads(r.stdout.strip().splitlines()[-1]) if r.stdout.strip() else {'ok': False, 'error': r.stderr[:700]}


def attendre(lot, pred, s=40):
    t0 = time.time()
    while time.time() - t0 < s:
        e = cli('devis-prix-etat', lot) if lot else {}
        if pred(e):
            return e
        time.sleep(0.5)
    return e


def node(vp, phase):
    r = subprocess.run(['node', str(ROOT / 'tests/e2e/devis_prix_e2e.mjs'), str(OUT)], capture_output=True, text=True, timeout=180,
                       env=dict(os.environ, TOKEN=token, GONA='http://127.0.0.1:%d' % port, VP=vp, PHASE=phase, CDP_PORT=str(9382 + (vp == 'mobile'))))
    print(r.stdout + r.stderr[:700], flush=True)
    return r.returncode == 0


try:
    import urllib.request
    spec = tmp / 'spec.json'; spec.write_text(json.dumps({'hauteur_mm': 250, 'prepa_h': [3, 6], 'finition_h': [2, 4], 'notes': 'Port facturé en sus, au coût réel.',
                                                          'limites': ['pas de fichier 3D ni de droits', 'hauteur avec ou sans socle à confirmer']}))
    mail = tmp / 'mail.json'; mail.write_text(json.dumps({'box': 'lab3d', 'to': 'hugo.demo@example.invalid', 'subject': 'Re: [DEMO] Figurine 25 cm',
                                                          'in_reply_to': '<demo-source@example.invalid>', 'body': 'Bonjour {prenom},\n\nDevis en pièce jointe : {montant}.\nPort facturé à part.\n\nBien cordialement,\nThibaud — LAB3D\n'}))
    args = ['devis-prix', 'lab3d', '--client', 'Hugo Lapouge', '--email', 'hugo.demo@example.invalid', '--type', 'particulier', '--prestation',
            'Figurine 25 cm impression CMYKW', '--spec', str(spec), '--mail', str(mail), '--demo']
    r1 = cli(*args); lot = r1.get('lot')
    ok('lot « À toi » posé', r1.get('statut') == 'lot_pose', r1)
    ok('2e appel identique : aucun doublon', cli(*args).get('statut') == 'existe' and len(list((tmp / 'qcm/sets').glob('*.json'))) == 1)
    ok('rien créé dans Compta avant le choix', cli('etat', 'lab3d')['tableau']['brouillons_n'] == 0)
    for vp in VPS:
        if vp != VPS[0]:
            break
        ok(vp + ' : phase 1 (UI + clic sur le prix recommandé)', node(vp, '1'))
    e = attendre(lot, lambda x: x.get('statut') == 'brouillon_pret')
    ok('devis brouillon + PDF + mail prêts', e.get('statut') == 'brouillon_pret' and e.get('mime_ok') and Path(e.get('pdf') or '/x').is_file(), e)
    emls = sorted((tmp / 'qcm/devis' / lot).glob('brouillon-*.eml'))
    ok('un seul brouillon de mail (.eml), aucun envoi', len(emls) == 1)
    ttc1 = e.get('ttc')
    ok('devis Compta en brouillon non validé non numéroté', all(d['status'] == 'brouillon' and not d['number'] for d in json.loads(subprocess.run(
        ['curl', '-s', '-H', 'X-MC-Token: ' + token, 'http://127.0.0.1:%d/api/compta/lab3d?demo=1' % port], capture_output=True, text=True).stdout)['docs'] if d['type'] == 'devis'))
    for vp in VPS:
        ok(vp + ' : phase 2 (suite : changer le prix)', node(vp, '2'))
        break
    time.sleep(2)
    sets = sorted(p.stem for p in (tmp / 'qcm/sets').glob('*.json'))
    ok('nouveau lot de prix posé (un seul)', sets == [lot, lot + '-r2', lot + '-suite-1'], sets)
    ok(VPS[0] + ' : phase 3 (montant libre 900 HT)', node(VPS[0], '3'))
    e2 = attendre(lot, lambda x: x.get('ttc') and x.get('ttc') != ttc1)
    ok('prix corrigé sur le même devis, nouveau PDF, ancien brouillon remplacé', e2.get('doc_id') == e.get('doc_id') and e2.get('ttc') in ('1080.00', '1080'), (ttc1, e2.get('ttc')))
    time.sleep(1)
    ok('1 .eml actif + 1 remplacé', len(list((tmp / 'qcm/devis' / lot).glob('brouillon-*.eml'))) == 1 and len(list((tmp / 'qcm/devis' / lot).glob('*.remplace'))) == 1)
    if len(VPS) > 1:     # mobile : même rendu de la question (lot de prix neuf, hors clic) sur un second lot jetable
        for p in (tmp / 'qcm/sets').glob('*.json'):
            p.unlink()
        (tmp / 'qcm/answers.jsonl').unlink(missing_ok=True)
        args2 = [x if x != 'Hugo Lapouge' else 'Camille Banc' for x in args]
        ok('mobile : lot de prix posé', cli(*args2).get('statut') == 'lot_pose')
        ok('mobile : phase 1', node('mobile', '1'))
    ok('aucun message envoyé : le module n\'a aucun code d\'envoi', 'smtplib' not in (ROOT / 'devis_prix.py').read_text())
finally:
    srv.terminate()
print('tout est vert' if not fails else '%d échec(s)' % fails)
sys.exit(1 if fails else 0)

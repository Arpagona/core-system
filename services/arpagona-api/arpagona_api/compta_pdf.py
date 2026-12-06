"""PDF des devis, factures et avoirs (écrit à la main, bibliothèque standard) + XML Factur-X (CII, profil EN 16931).

Le PDF contient les mentions du cadre légal (reports/2026-12-03-compta-cadre-legal.md). Rendu déterministe : même
document = mêmes octets (aucune heure d'exécution dans le fichier), donc l'empreinte d'archive est stable.

Factur-X : le XML CII est produit et peut être joint au PDF (fichier `factur-x.xml`, relation Alternative, métadonnées fx).
Ce PDF n'est PAS validé PDF/A-3 (polices non incorporées, pas de profil ICC) : il sert à préparer l'export. La
conformité réelle (validateur + plateforme agréée) reste à établir avant le 01/09/2027.
"""
import functools
import hashlib
import os
import struct
import unicodedata
import zlib
from datetime import date
from xml.sax.saxutils import escape

W, H = 595.0, 842.0
ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'assets')
LOGO_H = 71.0          # hauteur du logo sur la page : 25 mm
MARGE = 42.0
HELV = [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278] + [556] * 10 + \
    [278, 278, 584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778, 667, 778, 722,
     667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556, 333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500,
     222, 833, 556, 556, 556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584]
BOLD = [278, 333, 474, 556, 556, 889, 722, 238, 333, 333, 389, 584, 278, 333, 278, 278] + [556] * 10 + \
    [333, 333, 584, 584, 584, 611, 975, 722, 722, 722, 722, 667, 611, 778, 722, 278, 556, 722, 611, 833, 722, 778, 667, 778, 722,
     667, 611, 722, 667, 944, 667, 667, 611, 333, 278, 333, 584, 556, 333, 556, 611, 556, 611, 556, 333, 611, 611, 278, 278, 556,
     278, 889, 611, 611, 611, 611, 389, 556, 333, 611, 556, 778, 556, 556, 500, 389, 280, 389, 584]


def _w(ch, bold):
    t = BOLD if bold else HELV
    o = ord(ch)
    if 32 <= o <= 126:
        return t[o - 32]
    base = unicodedata.normalize('NFD', ch)[:1]
    if base and 32 <= ord(base) <= 126 and base != ch:
        return t[ord(base) - 32]
    return {'€': 556, '–': 556, '—': 1000, '·': 278, 'œ': 944, '’': 222, '«': 556, '»': 556, '°': 400, '\u00a0': 278}.get(ch, 556)


def largeur(s, size, bold=False):
    return sum(_w(c, bold) for c in s) * size / 1000.0


@functools.lru_cache(maxsize=8)
def _png(chemin, mtime):
    """Décode un PNG 8 bits (gris, gris+alpha, RGB, RGBA ; non entrelacé) -> (largeur, hauteur, rgb, alpha|None)."""
    with open(chemin, 'rb') as f:
        b = f.read()
    if b[:8] != b'\x89PNG\r\n\x1a\n':
        raise ValueError('PNG attendu')
    i, idat, w = 8, b'', None
    while i < len(b):
        n, t = struct.unpack('>I4s', b[i:i + 8])
        d = b[i + 8:i + 8 + n]
        if t == b'IHDR':
            w, h, prof, ct, _, _, il = struct.unpack('>IIBBBBB', d)
            if prof != 8 or ct not in (0, 2, 4, 6) or il:
                raise ValueError('PNG non géré (8 bits, non entrelacé requis)')
        elif t == b'IDAT':
            idat += d
        i += 12 + n
    nc = {0: 1, 2: 3, 4: 2, 6: 4}[ct]
    raw, st = zlib.decompress(idat), w * nc
    cur, prev, rows = bytearray(st), bytearray(st), []
    for y in range(h):
        o = y * (st + 1)
        ft, line = raw[o], raw[o + 1:o + 1 + st]
        for x in range(st):
            a = cur[x - nc] if x >= nc else 0
            up = prev[x]
            c = prev[x - nc] if x >= nc else 0
            if ft == 0: v = line[x]
            elif ft == 1: v = line[x] + a
            elif ft == 2: v = line[x] + up
            elif ft == 3: v = line[x] + ((a + up) >> 1)
            else:
                pa, pb, pc = abs(up - c), abs(a - c), abs(a + up - 2 * c)
                v = line[x] + (a if pa <= pb and pa <= pc else (up if pb <= pc else c))
            cur[x] = v & 255
        rows.append(bytes(cur)); prev, cur = cur, prev
    px = b''.join(rows)
    if ct == 6:
        return w, h, bytes(px[k] for j in range(0, len(px), 4) for k in (j, j + 1, j + 2)), px[3::4]
    if ct == 4:
        return w, h, bytes(px[k] for j in range(0, len(px), 2) for k in (j, j, j)), px[1::2]
    if ct == 0:
        return w, h, bytes(px[k] for k in range(len(px)) for _ in range(3)), None
    return w, h, px, None


def charger_logo(prof):
    """Logo de l'émetteur (réglage `logo` du profil = nom de fichier dans assets/) -> (largeur px, hauteur px, rgb, alpha) ou None."""
    nom = os.path.basename(str((prof or {}).get('logo') or ''))
    if not nom.lower().endswith('.png'):
        return None
    chemin = os.path.join(ASSETS, nom)
    try:
        return _png(chemin, os.stat(chemin).st_mtime_ns)
    except (OSError, ValueError, zlib.error):
        return None          # logo absent ou illisible : le document reste émis, sans logo


def _enc(s):
    s = s.replace('\u202f', ' ').replace('\u00a0', ' ').replace('’', "'")
    b = s.encode('cp1252', 'replace')
    return b.replace(b'\\', b'\\\\').replace(b'(', b'\\(').replace(b')', b'\\)')


def decouper(s, size, maxw, bold=False):
    out = []
    for para in str(s or '').split('\n'):
        ligne = ''
        for mot in para.split(' '):
            t = (ligne + ' ' + mot) if ligne else mot
            if largeur(t, size, bold) <= maxw:
                ligne = t
            else:
                if ligne:
                    out.append(ligne)
                while largeur(mot, size, bold) > maxw and len(mot) > 1:    # mot plus large que la colonne
                    k = len(mot)
                    while k > 1 and largeur(mot[:k], size, bold) > maxw:
                        k -= 1
                    out.append(mot[:k]); mot = mot[k:]
                ligne = mot
        out.append(ligne)
    return out


def eur(c):
    s = '{:,.2f}'.format(abs(c) / 100).replace(',', '\u202f').replace('.', ',')
    return ('-' if c < 0 else '') + s + '\u202f€'


def fdate(iso):
    return '/'.join(reversed(iso.split('-'))) if iso else '—'


def num(q):
    s = ('%f' % float(q)).rstrip('0').rstrip('.')
    return s.replace('.', ',')


class Page:
    def __init__(self):
        self.ops = []

    def texte(self, x, y, s, size=9, bold=False, gris=0.0, droite=False, centre=False, italique=False):
        if droite:
            x -= largeur(s, size, bold)
        elif centre:
            x -= largeur(s, size, bold) / 2
        f = 'F2' if bold else ('F3' if italique else 'F1')
        self.ops.append(b'BT /%s %.1f Tf %.3f g %.2f %.2f Td (' % (f.encode(), size, gris, x, y) + _enc(s) + b') Tj ET')

    def rect(self, x, y, w, h, gris=0.93, trait=False, rgb=None):
        col = b'%.3f %.3f %.3f' % rgb if rgb else b'%.3f %.3f %.3f' % (gris, gris, gris)
        self.ops.append(col + (b' RG ' if trait else b' rg ') + b'%.2f %.2f %.2f %.2f re ' % (x, y, w, h) + (b'S' if trait else b'f'))

    def ligne(self, x1, y1, x2, y2, gris=0.6, ep=0.5):
        self.ops.append(b'%.3f G %.2f w %.2f %.2f m %.2f %.2f l S' % (gris, ep, x1, y1, x2, y2))

    def image(self, x, y, w, h):
        self.ops.append(b'q %.2f 0 0 %.2f %.2f %.2f cm /Im1 Do Q' % (w, h, x, y))

    def filigrane(self, s):
        self.ops.append(b'q 0.5 0.8660 -0.8660 0.5 170 250 cm BT /F2 64 Tf 0.86 g 0 0 Td (' + _enc(s) + b') Tj ET Q')


def _pdf(pages, titre, auteur, date_iso, xml=None, logo=None):
    objs = []
    add = lambda b: (objs.append(b), len(objs))[1]
    f1 = add(b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>')
    f2 = add(b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>')
    f3 = add(b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Oblique /Encoding /WinAnsiEncoding >>')
    xobj = ''
    if logo:
        lw, lh, rgb, alpha = logo
        sm = ''
        if alpha is not None:
            ab = zlib.compress(alpha, 9)
            sm = ' /SMask %d 0 R' % add(('<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceGray /BitsPerComponent 8 /Length %d /Filter /FlateDecode >>\nstream\n' % (lw, lh, len(ab))).encode() + ab + b'\nendstream')
        ib = zlib.compress(rgb, 9)
        im = add(('<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceRGB /BitsPerComponent 8%s /Length %d /Filter /FlateDecode >>\nstream\n' % (lw, lh, sm, len(ib))).encode() + ib + b'\nendstream')
        xobj = ' /XObject << /Im1 %d 0 R >>' % im
    pages_id = len(objs) + 1 + 2 * len(pages)       # réservé : l'objet /Pages vient après les pages
    kids = []
    for p in pages:
        body = zlib.compress(b'\n'.join(p.ops), 9)
        cid = add(b'<< /Length %d /Filter /FlateDecode >>\nstream\n' % len(body) + body + b'\nendstream')
        kids.append(add(('<< /Type /Page /Parent %d 0 R /MediaBox [0 0 %d %d] /Resources << /Font << /F1 %d 0 R /F2 %d 0 R /F3 %d 0 R >>%s >> /Contents %d 0 R >>'
                         % (pages_id, W, H, f1, f2, f3, xobj, cid)).encode()))
    assert len(objs) + 1 == pages_id
    add(('<< /Type /Pages /Kids [%s] /Count %d >>' % (' '.join('%d 0 R' % k for k in kids), len(kids))).encode())
    cat = '/Type /Catalog /Pages %d 0 R' % pages_id
    if xml is not None:
        xb = zlib.compress(xml, 9)
        ef = add(b'<< /Type /EmbeddedFile /Subtype /text#2Fxml /Params << /Size %d >> /Length %d /Filter /FlateDecode >>\nstream\n' % (len(xml), len(xb)) + xb + b'\nendstream')
        fs = add(('<< /Type /Filespec /F (factur-x.xml) /UF (factur-x.xml) /AFRelationship /Alternative /Desc (Factur-X invoice) /EF << /F %d 0 R /UF %d 0 R >> >>' % (ef, ef)).encode())
        xmp = ('<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?><x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
               '<rdf:Description rdf:about="" xmlns:pdfaid="http://www.aiim.org/pdfa/ns/id/"><pdfaid:part>3</pdfaid:part><pdfaid:conformance>B</pdfaid:conformance></rdf:Description>'
               '<rdf:Description rdf:about="" xmlns:fx="urn:factur-x:pdfa:CrossIndustryDocument:invoice:1p0#"><fx:DocumentType>INVOICE</fx:DocumentType>'
               '<fx:DocumentFileName>factur-x.xml</fx:DocumentFileName><fx:Version>1.0</fx:Version><fx:ConformanceLevel>EN 16931</fx:ConformanceLevel></rdf:Description>'
               '</rdf:RDF></x:xmpmeta><?xpacket end="w"?>').encode('utf-8')
        mx = add(b'<< /Type /Metadata /Subtype /XML /Length %d >>\nstream\n' % len(xmp) + xmp + b'\nendstream')
        cat += ' /AF [%d 0 R] /Names << /EmbeddedFiles << /Names [(factur-x.xml) %d 0 R] >> >> /Metadata %d 0 R' % (fs, fs, mx)
    root = add(('<< %s >>' % cat).encode())
    d = (date_iso or '2026-01-01').replace('-', '')
    info = add(b'<< /Title (' + _enc(titre) + b') /Author (' + _enc(auteur) + b') /Producer (Agent Core Compta) /CreationDate (D:' + d.encode() + b'000000Z) >>')
    out = bytearray(b'%PDF-1.7\n%\xe2\xe3\xcf\xd3\n')
    offs = []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += b'%d 0 obj\n' % i + o + b'\nendobj\n'
    xr = len(out)
    out += b'xref\n0 %d\n0000000000 65535 f \n' % (len(objs) + 1)
    for o in offs:
        out += b'%010d 00000 n \n' % o
    fid = hashlib.md5(bytes(out)).hexdigest().encode()
    out += b'trailer\n<< /Size %d /Root %d 0 R /Info %d 0 R /ID [<%s> <%s>] >>\nstartxref\n%d\n%%%%EOF\n' % (len(objs) + 1, root, info, fid, fid, xr)
    return bytes(out)


TITRES = {'devis': 'DEVIS', 'facture': 'FACTURE', 'avoir': 'AVOIR'}


def _emetteur_lignes(p):
    nom = p.get('nom') or ''
    if p.get('forme') == 'ei':
        nom = nom + ' — Entrepreneur individuel (EI)'
    l = [nom]
    if p.get('nom_commercial') and p['nom_commercial'] != p.get('nom'):
        l.append('Nom commercial : ' + p['nom_commercial'])
    l.append(p.get('adresse', ''))
    l.append(('%s %s' % (p.get('cp', ''), p.get('ville', ''))).strip())
    if p.get('forme') == 'societe':
        l.append('%s au capital de %s' % (p.get('forme_societe', ''), p.get('capital', '')))
        if p.get('rcs'):
            l.append(p['rcs'])
    l.append('SIREN : ' + (p.get('siren') or '—'))
    if p.get('tva_regime') == 'assujetti' and p.get('tva_intra'):
        l.append('TVA intracommunautaire : ' + p['tva_intra'])
    if p.get('email') or p.get('tel'):
        l.append(' · '.join(x for x in (p.get('email'), p.get('tel')) if x))
    return [x for x in l if x]


def rendre(d, prof, facturx=False):
    typ = d['type']
    demo = bool(d.get('demo'))
    brouillon = d['status'] == 'brouillon'
    titre = TITRES[typ]
    numero = d['number'] or ('BROUILLON #%d' % d['id'])
    cl = d.get('client') or d.get('client_snap') or {}
    pages = [Page()]
    pg = pages[0]
    wm = 'DEMO' if demo else ('BROUILLON' if brouillon else None)
    if wm:
        pg.filigrane(wm)

    def nouvelle():
        p = Page()
        if wm:
            p.filigrane(wm)
        pages.append(p)
        return p

    # --- en-tête
    y = H - MARGE
    logo = charger_logo(prof)
    tx = MARGE
    if logo:                                   # logo de l'émetteur : en haut à gauche, 25 mm de haut ; titre à sa droite
        lw = LOGO_H * logo[0] / logo[1]
        pg.image(MARGE, y + 10 - LOGO_H, lw, LOGO_H)
        tx = MARGE + lw + 18
    pg.texte(tx, y - 4, ('[DEMO] ' if demo else '') + titre, 22, True)
    pg.texte(tx, y - 20, 'N° ' + numero, 11, True)
    if d['ref_number'] and typ == 'avoir':
        pg.texte(tx, y - 33, 'Avoir sur la facture ' + d['ref_number'], 9)
    elif d['ref_number'] and typ == 'facture':
        pg.texte(tx, y - 33, 'Suite au devis ' + d['ref_number'], 9)
    dates = []
    if typ == 'devis':
        dates = [('Date du devis', d['issue_date'] or '(à la validation)'), ('Valable jusqu\'au', fdate(d['valid_until']) if d['valid_until'] else '—')]
        if d['issue_date']:
            dates[0] = ('Date du devis', fdate(d['issue_date']))
    else:
        dates = [("Date d'émission", fdate(d['issue_date']) if d['issue_date'] else '(à l\'émission)'),
                 ('Date de la prestation / livraison', fdate(d['service_date']) if d['service_date'] else '(à l\'émission)')]
        if typ == 'facture':
            dates.append(("Date d'échéance", fdate(d['due_date']) if d['due_date'] else '(à l\'émission)'))
    yy = y - 4
    for lab, v in dates:
        pg.texte(W - MARGE, yy, '%s : %s' % (lab, v), 9, droite=True)
        yy -= 12
    y -= 74 if logo else 62
    # --- émetteur / client
    colw = (W - 2 * MARGE - 20) / 2
    pg.rect(MARGE, y - 100, colw, 100, 0.965)
    pg.rect(MARGE + colw + 20, y - 100, colw, 100, 0.965)
    pg.texte(MARGE + 8, y - 13, 'ÉMETTEUR', 7.5, True, 0.4)
    ly = y - 26
    for i, l in enumerate(_emetteur_lignes(prof)):
        for s_ in decouper(l, 9, colw - 16, i == 0):
            if ly < y - 96:
                break
            pg.texte(MARGE + 8, ly, s_, 9, bold=(i == 0)); ly -= 11
    cx = MARGE + colw + 20
    pg.texte(cx + 8, y - 13, 'CLIENT', 7.5, True, 0.4)
    cly = y - 26
    cll = [cl.get('name', '(client à renseigner)')]
    if cl.get('address'): cll.append(cl['address'])
    if cl.get('cp') or cl.get('ville'): cll.append(('%s %s' % (cl.get('cp', ''), cl.get('ville', ''))).strip())
    if cl.get('siren'): cll.append(('SIRET : ' if len(cl['siren']) == 14 else 'SIREN : ') + cl['siren'])
    if cl.get('tva_intra'): cll.append('TVA : ' + cl['tva_intra'])
    for i, l in enumerate(cll):
        for s in decouper(l, 9, colw - 16):
            if cly < y - 96: break
            pg.texte(cx + 8, cly, s, 9, bold=(i == 0)); cly -= 11
    y -= 116
    refs = []
    if d.get('nature'): refs.append('Nature de l\'opération : ' + d['nature'])
    if d.get('po_number'): refs.append('N° de bon de commande : ' + d['po_number'])
    if d.get('delivery_address'): refs.append('Adresse de livraison : ' + d['delivery_address'])
    if typ == 'devis' and d.get('delay_text'): refs.append('Délai : ' + d['delay_text'])
    if typ == 'avoir' and d.get('reason'): refs.append('Motif : ' + d['reason'])
    for r in refs:
        for s in decouper(r, 9, W - 2 * MARGE):
            pg.texte(MARGE, y, s, 9); y -= 12
    y -= 6
    # --- tableau
    xdes, xq, xu, xpu, xtva, xtot = MARGE, MARGE + 282, MARGE + 292, MARGE + 372, MARGE + 412, W - MARGE

    def entete(p, yy):
        p.rect(MARGE, yy - 4, W - 2 * MARGE, 16, 0.12)
        for x, s, al in ((xdes + 4, 'Désignation', 'g'), (xq, 'Qté', 'd'), (xu, 'Unité', 'g'), (xpu, 'PU HT', 'd'), (xtva, 'TVA', 'd'), (xtot - 4, 'Total HT', 'd')):
            p.texte(x, yy, s, 8, True, 1.0, droite=(al == 'd'))
        return yy - 20

    y = entete(pg, y)
    from .compta import calculer   # import tardif : compta importe ce module
    tot = calculer(d['lines'])
    for i, l in enumerate(d['lines']):
        desc = decouper(l['desc'] or '—', 9, 245)
        h = 12 * len(desc) + 4
        if y - h < 230:
            pg = nouvelle(); y = H - MARGE - 10; y = entete(pg, y)
        for k, s in enumerate(desc):
            pg.texte(xdes + 4, y - 12 * k, s, 9)
        pg.texte(xq, y, num(l['qty']), 9, droite=True)
        pg.texte(xu, y, l['unit'], 9)
        pg.texte(xpu, y, eur(int(round(float(l['pu_ht']) * 100))), 9, droite=True)
        pg.texte(xtva, y, (num(l['tva']) + ' %') if d['tva_regime'] != 'franchise' else '—', 9, droite=True)
        pg.texte(xtot - 4, y, eur(tot['lignes_c'][i]), 9, droite=True)
        if float(l.get('remise') or 0):
            pg.texte(xdes + 4, y - 12 * len(desc), 'Remise de %s %% comprise' % num(l['remise']), 7.5, italique=True, gris=0.4)
            h += 10
        y -= h
        pg.ligne(MARGE, y + 8, W - MARGE, y + 8, 0.85)
    y -= 6
    if y < 230:
        pg = nouvelle(); y = H - MARGE - 10
    # --- totaux
    sg = -1 if typ == 'avoir' else 1
    bx = W - MARGE - 210
    pg.texte(bx, y, 'Total HT', 9.5); pg.texte(W - MARGE - 4, y, eur(tot['ht_c']), 9.5, droite=True); y -= 14
    if d['tva_regime'] == 'franchise':
        pg.texte(bx, y, 'TVA non applicable, article 293 B du CGI', 9, italique=True); y -= 14
    else:
        for t in tot['tva_detail']:
            pg.texte(bx, y, 'TVA %s %% (base %s)' % (num(t['taux']), eur(t['base_c'])), 9)
            pg.texte(W - MARGE - 4, y, eur(t['tva_c']), 9, droite=True); y -= 12
    y -= 8
    pg.rect(bx - 6, y - 6, 216, 20, 0.12)
    pg.texte(bx, y, 'Total TTC' + (' à payer' if typ == 'facture' else ''), 10.5, True, 1.0)
    pg.texte(W - MARGE - 4, y, eur(tot['ttc_c']), 10.5, True, 1.0, droite=True)
    y -= 30
    # --- conditions
    cond = []
    if typ == 'facture':
        cond.append(("Règlement", "À payer avant le %s%s." % (fdate(d['due_date']) if d['due_date'] else '(échéance à l\'émission)',
                                                              ' par virement : ' + prof['iban'] if prof.get('iban') else '')))
        cond.append(('Escompte', prof.get('escompte') or 'Escompte pour paiement anticipé : néant'))
        cond.append(('Pénalités de retard', "En cas de retard de paiement : %s. Exigibles sans rappel, dès le lendemain de l'échéance." % (prof.get('penalites') or '')))
        if cl.get('kind') != 'particulier':
            cond.append(('Frais de recouvrement', "Indemnité forfaitaire de 40 € pour frais de recouvrement en cas de retard de paiement (article D441-5 du code de commerce)."))
        if cl.get('kind') == 'particulier' and any(l.get('kind') == 'bien' for l in d['lines']):
            cond.append(('Garantie', "Garantie légale de conformité de 2 ans pour les biens (articles L217-3 et suivants du code de la consommation)."))
        if prof.get('option_debits'):
            cond.append(('TVA', "Option pour le paiement de la taxe d'après les débits."))
    elif typ == 'avoir':
        cond.append(('Règlement', "Cet avoir s'impute sur la facture %s ; tout solde créditeur est remboursé ou reporté." % (d['ref_number'] or '')))
    else:
        cond.append(('Validité', "Offre valable jusqu'au %s. Le devis engage les parties une fois accepté (« Bon pour accord » daté et signé)." % (fdate(d['valid_until']) if d['valid_until'] else '—')))
        cond.append(('Paiement', "Délai de paiement : %s jours à compter de l'émission de la facture. Pénalités de retard : %s." % (prof.get('delai_jours') or 30, prof.get('penalites') or '')))
        if cl.get('kind') != 'particulier':
            cond.append(('Frais de recouvrement', "Indemnité forfaitaire de 40 € en cas de retard de paiement."))
    if cl.get('kind') == 'particulier' and prof.get('mediateur'):
        cond.append(('Médiation', prof['mediateur']))
    if d.get('notes'):
        cond.append(('Notes', d['notes']))
    for lab, v in cond:
        ls = decouper(v, 8, W - 2 * MARGE - 95)
        if y - 11 * len(ls) < 70:
            pg = nouvelle(); y = H - MARGE - 10
        pg.texte(MARGE, y, lab, 8, True)
        for k, s in enumerate(ls):
            pg.texte(MARGE + 95, y - 11 * k, s, 8)
        y -= 11 * len(ls) + 4
    if typ == 'devis':
        y -= 6
        if y < 120:
            pg = nouvelle(); y = H - MARGE - 10
        pg.rect(MARGE, y - 64, W - 2 * MARGE, 64, trait=True, gris=0.5)
        pg.texte(MARGE + 8, y - 14, 'Bon pour accord — date, signature et mention « bon pour accord »', 9, True)
        pg.texte(MARGE + 8, y - 30, 'Nom : ' + cl.get('name', ''), 8.5)
    # --- pied
    n = len(pages)
    for i, p in enumerate(pages, 1):
        p.ligne(MARGE, 40, W - MARGE, 40, 0.8)
        pied = '%s %s · %s' % (titre.capitalize(), numero, prof.get('nom_commercial') or prof.get('nom') or '')
        p.texte(MARGE, 28, ('[DEMO] ' if demo else '') + pied, 7.5, gris=0.4)
        p.texte(W - MARGE, 28, 'Page %d/%d' % (i, n), 7.5, gris=0.4, droite=True)
    xml = cii_xml(d, prof).encode('utf-8') if facturx and typ != 'devis' else None
    return _pdf(pages, '%s %s' % (titre.capitalize(), numero), prof.get('nom') or 'Agent Core Compta', d.get('issue_date') or d.get('created_at', '')[:10], xml, logo)


# ------------------------------------------------------------------ Factur-X (CII, EN 16931)

def _amt(c):
    return '%.2f' % (abs(c) / 100)


def _d(iso):
    return '<udt:DateTimeString format="102">%s</udt:DateTimeString>' % (iso or '').replace('-', '')


def cii_xml(d, prof):
    """CrossIndustryInvoice D16B, profil EN 16931. Montants positifs ; le type 381 marque l'avoir."""
    from .compta import calculer
    cl = d.get('client') or d.get('client_snap') or {}
    tot = calculer(d['lines'])
    franchise = d['tva_regime'] == 'franchise'
    cat = 'E' if franchise else 'S'
    x = ['<?xml version="1.0" encoding="UTF-8"?>',
         '<rsm:CrossIndustryInvoice xmlns:rsm="urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100" '
         'xmlns:ram="urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100" '
         'xmlns:udt="urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100" '
         'xmlns:qdt="urn:un:unece:uncefact:data:standard:QualifiedDataType:100" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">',
         '<rsm:ExchangedDocumentContext><ram:GuidelineSpecifiedDocumentContextParameter><ram:ID>urn:cen.eu:en16931:2017</ram:ID>'
         '</ram:GuidelineSpecifiedDocumentContextParameter></rsm:ExchangedDocumentContext>',
         '<rsm:ExchangedDocument><ram:ID>%s</ram:ID><ram:TypeCode>%s</ram:TypeCode><ram:IssueDateTime>%s</ram:IssueDateTime>' % (
             escape(d['number'] or ''), '381' if d['type'] == 'avoir' else '380', _d(d['issue_date'])),
         ]
    if d.get('reason') or d.get('notes'):
        x.append('<ram:IncludedNote><ram:Content>%s</ram:Content></ram:IncludedNote>' % escape(d.get('reason') or d.get('notes')))
    x.append('</rsm:ExchangedDocument><rsm:SupplyChainTradeTransaction>')
    for i, l in enumerate(d['lines'], 1):
        q = abs(float(l['qty']))
        pu = float(l['pu_ht']) * (1 - float(l.get('remise') or 0) / 100)
        x.append('<ram:IncludedSupplyChainTradeLineItem><ram:AssociatedDocumentLineDocument><ram:LineID>%d</ram:LineID></ram:AssociatedDocumentLineDocument>'
                 '<ram:SpecifiedTradeProduct><ram:Name>%s</ram:Name></ram:SpecifiedTradeProduct>'
                 '<ram:SpecifiedLineTradeAgreement><ram:NetPriceProductTradePrice><ram:ChargeAmount>%.4f</ram:ChargeAmount></ram:NetPriceProductTradePrice></ram:SpecifiedLineTradeAgreement>'
                 '<ram:SpecifiedLineTradeDelivery><ram:BilledQuantity unitCode="C62">%s</ram:BilledQuantity></ram:SpecifiedLineTradeDelivery>'
                 '<ram:SpecifiedLineTradeSettlement><ram:ApplicableTradeTax><ram:TypeCode>VAT</ram:TypeCode><ram:CategoryCode>%s</ram:CategoryCode>'
                 '<ram:RateApplicablePercent>%s</ram:RateApplicablePercent></ram:ApplicableTradeTax>'
                 '<ram:SpecifiedTradeSettlementLineMonetarySummation><ram:LineTotalAmount>%s</ram:LineTotalAmount></ram:SpecifiedTradeSettlementLineMonetarySummation>'
                 '</ram:SpecifiedLineTradeSettlement></ram:IncludedSupplyChainTradeLineItem>' % (
                     i, escape(l['desc'] or '-'), pu, ('%g' % q), cat, '0' if franchise else ('%g' % float(l['tva'])), _amt(tot['lignes_c'][i - 1])))

    def partie(tag, name, siren, adr, cp, ville, tva):
        s = '<ram:%s><ram:Name>%s</ram:Name>' % (tag, escape(name or ''))
        if siren:
            s += '<ram:SpecifiedLegalOrganization><ram:ID schemeID="%s">%s</ram:ID></ram:SpecifiedLegalOrganization>' % ('0009' if len(siren) == 14 else '0002', escape(siren))
        s += '<ram:PostalTradeAddress><ram:PostcodeCode>%s</ram:PostcodeCode><ram:LineOne>%s</ram:LineOne><ram:CityName>%s</ram:CityName><ram:CountryID>FR</ram:CountryID></ram:PostalTradeAddress>' % (
            escape(cp or ''), escape(adr or ''), escape(ville or ''))
        if tva:
            s += '<ram:SpecifiedTaxRegistration><ram:ID schemeID="VA">%s</ram:ID></ram:SpecifiedTaxRegistration>' % escape(tva)
        return s + '</ram:%s>' % tag

    x.append('<ram:ApplicableHeaderTradeAgreement>')
    x.append(partie('SellerTradeParty', prof.get('nom'), (prof.get('siren') or '').replace(' ', ''), prof.get('adresse'), prof.get('cp'), prof.get('ville'),
                    None if franchise else prof.get('tva_intra')))
    x.append(partie('BuyerTradeParty', cl.get('name'), (cl.get('siren') or '').replace(' ', ''), cl.get('address'), cl.get('cp'), cl.get('ville'), cl.get('tva_intra')))
    if d.get('po_number'):
        x.append('<ram:BuyerOrderReferencedDocument><ram:IssuerAssignedID>%s</ram:IssuerAssignedID></ram:BuyerOrderReferencedDocument>' % escape(d['po_number']))
    x.append('</ram:ApplicableHeaderTradeAgreement><ram:ApplicableHeaderTradeDelivery><ram:ActualDeliverySupplyChainEvent><ram:OccurrenceDateTime>%s</ram:OccurrenceDateTime>'
             '</ram:ActualDeliverySupplyChainEvent></ram:ApplicableHeaderTradeDelivery>' % _d(d.get('service_date') or d.get('issue_date')))
    x.append('<ram:ApplicableHeaderTradeSettlement><ram:InvoiceCurrencyCode>EUR</ram:InvoiceCurrencyCode>')
    if d['type'] == 'avoir' and d.get('ref_number'):
        pass
    for t in tot['tva_detail']:
        x.append('<ram:ApplicableTradeTax><ram:CalculatedAmount>%s</ram:CalculatedAmount><ram:TypeCode>VAT</ram:TypeCode>%s<ram:BasisAmount>%s</ram:BasisAmount>'
                 '<ram:CategoryCode>%s</ram:CategoryCode>%s<ram:RateApplicablePercent>%s</ram:RateApplicablePercent></ram:ApplicableTradeTax>' % (
                     _amt(t['tva_c']), '<ram:ExemptionReason>TVA non applicable, article 293 B du CGI</ram:ExemptionReason>' if franchise else '',
                     _amt(t['base_c']), cat, '<ram:ExemptionReasonCode>VATEX-FR-FRANCHISE</ram:ExemptionReasonCode>' if franchise else '',
                     '0' if franchise else ('%g' % float(t['taux']))))
    if d['type'] == 'facture' and d.get('due_date'):
        x.append('<ram:SpecifiedTradePaymentTerms><ram:Description>%s</ram:Description><ram:DueDateDateTime>%s</ram:DueDateDateTime></ram:SpecifiedTradePaymentTerms>' % (
            escape('Pénalités de retard : ' + (prof.get('penalites') or '')), _d(d['due_date'])))
    x.append('<ram:SpecifiedTradeSettlementHeaderMonetarySummation><ram:LineTotalAmount>%s</ram:LineTotalAmount><ram:TaxBasisTotalAmount>%s</ram:TaxBasisTotalAmount>'
             '<ram:TaxTotalAmount currencyID="EUR">%s</ram:TaxTotalAmount><ram:GrandTotalAmount>%s</ram:GrandTotalAmount><ram:DuePayableAmount>%s</ram:DuePayableAmount>'
             '</ram:SpecifiedTradeSettlementHeaderMonetarySummation></ram:ApplicableHeaderTradeSettlement></rsm:SupplyChainTradeTransaction></rsm:CrossIndustryInvoice>' % (
                 _amt(tot['ht_c']), _amt(tot['ht_c']), _amt(tot['tva_c']), _amt(tot['ttc_c']), _amt(tot['ttc_c'])))
    return ''.join(x)

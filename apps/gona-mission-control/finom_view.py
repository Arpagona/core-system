"""Vue Finom (banque) pour l'onglet Compta : LECTURE SEULE, cache court, échec propre.

Données : soldes des comptes, dernières transactions (30 jours), factures. Aucun IBAN, aucun jeton.
Source : MCP Finom via finom_client (liste blanche d'outils de lecture).
"""
import threading
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

import finom_client

TTL = 120          # secondes : un rechargement de page ne rappelle pas Finom
TTL_ECHEC = 30     # un échec n'est pas rejoué en boucle
_lock = threading.Lock()
_cache = {'t': 0.0, 'data': None, 'echec_t': 0.0}


def _c(v):
    """Montant (nombre ou texte) -> centimes entiers ; None si illisible."""
    if v is None or isinstance(v, bool):
        return None
    try:
        return int((Decimal(str(v)) * 100).quantize(Decimal('1')))
    except (InvalidOperation, ValueError):
        return None


def _s(v, n=60):
    v = '' if v is None else str(v)
    v = ' '.join(v.split())
    return v if len(v) <= n else v[:n - 1] + '…'


def _first(d, *keys):
    for k in keys:
        if isinstance(d, dict) and d.get(k) not in (None, ''):
            return d[k]
    return None


def _nom_tiers(d):
    v = _first(d, 'counterpartyName', 'counterparty', 'participantName', 'recipientName', 'senderName', 'name')
    if isinstance(v, dict):
        v = _first(v, 'name', 'displayName')
    return _s(v, 40)


def mapper_wallets(raw):
    ws = []
    for w in raw.get('wallets') or []:
        if w.get('isClosed'):
            continue
        ws.append({'nom': _s(w.get('name'), 40) or 'Compte', 'devise': w.get('currency') or 'EUR',
                   'solde_c': _c(_first(w, 'actualBalance', 'balance')), 'defaut': bool(w.get('isDefault'))})
    tot = raw.get('totalEur') or {}
    return {'comptes': ws, 'total_c': _c(tot.get('currentBalance')), 'disponible_c': _c(tot.get('availableBalance')),
            'societe': _s((raw.get('company') or {}).get('name'), 60)}


def mapper_transactions(raw, n=10):
    out = []
    for t in (raw.get('transactions') or [])[:n]:
        sens = str(_first(t, 'direction', 'flow') or '').lower()
        m = _c(_first(t, 'amount', 'amountValue', 'value'))
        if m is not None and sens.startswith('out') and m > 0:
            m = -m
        date = str(_first(t, 'executedAt', 'executionDate', 'feedDate', 'date', 'createdAt') or '')[:10]
        out.append({'date': date, 'montant_c': m, 'tiers': _nom_tiers(t),
                    'libelle': _s(_first(t, 'description', 'reference', 'purpose'), 60),
                    'statut': _s(t.get('status'), 20)})
    return out


def mapper_factures(raw, n=10):
    out = []
    for i in (raw.get('items') or [])[:n]:
        out.append({'numero': _s(i.get('number'), 30), 'sens': 'emise' if i.get('direction') == 'Outgoing' else 'recue',
                    'date': str(i.get('issueDate') or '')[:10], 'echeance': str(i.get('dueDate') or '')[:10],
                    'total_c': _c(i.get('total')), 'paye_c': _c(i.get('paidAmount')), 'devise': i.get('currencyCode') or 'EUR',
                    'tiers': _s(i.get('counterpartyName'), 40), 'statut_paiement': _s(i.get('paymentStatus'), 20),
                    'en_retard': bool(i.get('isOverdue'))})
    return out


def _lire():
    depuis = (datetime.now(timezone.utc) - timedelta(days=30)).strftime('%Y-%m-%dT00:00:00Z')
    w = finom_client.call('transactions__listWallets')
    t = finom_client.call('transactions__listTransactions', {'dateFrom': depuis, 'limit': 50})
    f = finom_client.call('invoicing__search_invoices', {'limit': 20})
    tx = mapper_transactions(t)
    return {'etat': 'ok', 'lecture_seule': True, **mapper_wallets(w), 'transactions': tx,
            'transactions_30j_n': len(t.get('transactions') or []), 'transactions_plus': bool(t.get('limitReached')),
            'factures': mapper_factures(f), 'factures_plus': bool(f.get('hasMore')), 'factures_partielles': bool(f.get('partial')),
            'maj': datetime.now().strftime('%Y-%m-%dT%H:%M:%S')}


def vue(force=False, now=None):
    """Toujours un dict : jamais d'exception vers le serveur. etat = ok | expire | hors_ligne | erreur."""
    now = time.time() if now is None else now
    with _lock:
        c = _cache
        if not force and c['data'] and now - c['t'] < TTL:
            return dict(c['data'], cache=True)
        if not force and c['echec_t'] and now - c['echec_t'] < TTL_ECHEC and c['data'] is None:
            return {'etat': 'hors_ligne', 'message': 'Finom ne répond pas (nouvel essai dans quelques secondes).', 'lecture_seule': True}
        try:
            data = _lire()
            c['t'], c['data'], c['echec_t'] = now, data, 0.0
            return dict(data, cache=False)
        except finom_client.FinomError as e:
            c['echec_t'] = now
            etat = {'expired': 'expire', 'no_token': 'expire', 'network': 'hors_ligne'}.get(e.code, 'erreur')
            out = {'etat': etat, 'message': e.message, 'lecture_seule': True}
            if etat == 'expire':
                out['action'] = "hermes mcp login finom --flow browser (sur le Ryzen, avec DISPLAY=:0)"
            if c['data']:       # dernières données connues, signalées périmées
                out['derniere'] = c['data']
            return out
        except Exception as e:  # noqa: BLE001 : la vue ne doit jamais casser Compta
            c['echec_t'] = now
            return {'etat': 'erreur', 'message': 'Lecture Finom impossible (%s).' % type(e).__name__, 'lecture_seule': True}

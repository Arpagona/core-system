#!/usr/bin/python3
"""Messagerie FICTIVE pour les bancs : lit le JSON {"ok": bool, "messages": [...]} du fichier FAKE_MAIL. Lecture seule, aucun réseau."""
import json, os, sys
json.load(sys.stdin)
try:
    d = json.load(open(os.environ['FAKE_MAIL']))
except (OSError, ValueError, KeyError):
    d = {'ok': False, 'detail': 'boîte fictive illisible', 'messages': []}
print(json.dumps({'ok': bool(d.get('ok')), 'detail': d.get('detail', 'boîte fictive'), 'messages': d.get('messages', [])}))

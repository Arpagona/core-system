"""Politique des cartes gpt5, jamais du chat, des auxiliaires ou des crons.

Défaut unique, quelle que soit la date : DeepSeek V4.1 Flash. Opus et Astra
ne s'obtiennent que par choix explicite (--model opus / --model astra), pour
les tâches à valeur ajoutée : audit, architecture, conception délicate,
rédaction stratégique.
"""
WORKERS = {
    'opus': ('claude-opus-5-6', 'claude-subscription-directsdk-experimental'),
    'astra': ('gpt-6.3-astra', 'openai-codex'),
    'deepseek': ('deepseek-v4.1-flash', 'opencode-go'),
    'qwen': ('qwen3.8-27b-exl3', 'custom:b70-exl3'),
}
WORKER_NAMES = {pair[0]: ('DeepSeek' if key == 'deepseek' else key.title())
                for key, pair in WORKERS.items()}


def choose(alias=None):
    """Sans alias : DeepSeek V4.1 Flash, défaut des cartes gpt5 à toute date.
    Opus et Astra restent accessibles par choix explicite seulement."""
    if alias is None:
        alias = 'deepseek'
    if not isinstance(alias, str) or alias not in WORKERS:
        raise ValueError('Modèle de tâche inconnu.')
    return WORKERS[alias]


def implicit_pair(event, created_at=None):
    """L'ancien défaut SQL du board n'est pas un choix humain. Ne jamais déduire d'un événement incomplet.
    Sans choix explicite, le défaut est DeepSeek, quelle que soit la date de création."""
    if (event.get('assignee') == 'gpt5' and event.get('model_override', '') is None
            and event.get('provider_override', '') is None and created_at):
        return choose()
    return None


def native_default(context):
    """Lecture seule : une épingle explicite à la création ou ultérieure est prioritaire."""
    import json
    import sqlite3
    from contextlib import closing
    from pathlib import Path
    try:
        card = json.loads(context)
        if card.get('board') != 'gona':
            return None
        with closing(sqlite3.connect(Path(card['db']).resolve().as_uri() + '?mode=ro', uri=True)) as c:
            row = c.execute("select kind,payload,created_at from task_events where task_id=? "
                            "and kind in ('created','model_override_set') order by id desc limit 1",
                            (card['task_id'],)).fetchone()
        if row and row[0] == 'created':
            return implicit_pair(json.loads(row[1]), row[2])
    except (sqlite3.Error, OSError, TypeError, ValueError, KeyError, AttributeError):
        return None
    return None


def allowed(paid, windows):
    return (paid is False and {'session', 'weekly_all'} <= windows.keys()
            and all(type(p) in (float, int) and 0 <= p < 97 for p in windows.values()))


def subscription_ok(home):
    """Sonde Claude Code sans inférence. Aucun doute accepté sur la facturation."""
    import json
    import subprocess
    import sys
    try:
        probe = """import json, sys
from pathlib import Path
from ruamel.yaml import YAML
home = Path(sys.argv[1])
plugin = sys.argv[2]
cfg = YAML(typ='safe').load((home / 'config.yaml').read_text())['plugins']
settings = cfg['entries'][plugin]['settings']
if plugin not in cfg['enabled'] or settings['extra_usage'] != 'stop' or not 0 < settings['extra_usage_reserve_percent'] <= 97:
    sys.exit(1)
sys.path[:0] = [str(home / 'plugins' / plugin), sys.argv[3]]
import directsdk_setup
limits, error = directsdk_setup.fetch_usage()
print(json.dumps([limits['extra_usage']['is_enabled'], limits['limits']]))"""
        from pathlib import Path
        import agent.managed_worker as worker
        result = subprocess.run([sys.executable, '-I', '-c', probe, str(home), WORKERS['opus'][1],
                                 str(Path(worker.__file__).resolve().parents[1])],
                                capture_output=True, timeout=14, check=True)
        paid, limits = json.loads(result.stdout)
        windows = {w['kind']: w['percent'] for w in limits}
        return allowed(paid, windows)
    except (OSError, ImportError, KeyError, TypeError, ValueError, subprocess.SubprocessError):
        return False


def prepare(policy, construct, home, probe=subscription_ok):
    """Dans le processus privé de la carte, avant résolution des identifiants."""
    from dataclasses import replace
    import json
    if policy.source != 'kanban' or not policy.kanban_json:
        return policy
    original = policy.model, policy.provider
    pair = original
    if pair == WORKERS['deepseek']:
        pair = native_default(policy.kanban_json) or original
    if pair not in (WORKERS['opus'], WORKERS['astra']):
        return policy
    if pair == WORKERS['opus'] and not probe(home):
        pair = WORKERS['astra']
    backups = ['astra', 'deepseek'] if pair == WORKERS['opus'] else ['deepseek']
    construct['fallback_model'] = [dict(model=WORKERS[k][0], provider=WORKERS[k][1]) for k in backups]
    if pair == original:
        return policy
    model, provider = pair
    config = json.loads(policy.config_json)
    config['model'] = dict(default=model, provider=provider)
    request = json.loads(policy.request_json)
    request.pop('base_url', None)
    request.update(model=model, provider=provider)
    return replace(policy, model=model, config_json=json.dumps(config),
                   request_json=json.dumps(request), credential_ref=None)

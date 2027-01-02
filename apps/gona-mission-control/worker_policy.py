"""Cartes gpt5 : Astra seul, sans repli."""
WORKERS = {'astra': ('gpt-6.3-astra', 'openai-codex')}
WORKER_NAMES = {'gpt-6.3-astra': 'Astra', 'deepseek-v4.1-flash': 'DeepSeek',
                'claude-opus-5-6': 'Opus', 'qwen3.8-27b-exl3': 'Qwen'}


def choose(alias=None):
    if alias not in (None, 'astra'):
        raise ValueError('Seul Astra est autorisé.')
    return WORKERS['astra']


def implicit_pair(event, created_at=None):
    """L'ancien défaut SQL du board n'est pas un choix humain. Ne jamais déduire d'un événement incomplet.
    Sans choix explicite, le défaut est Astra, quelle que soit la date de création."""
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


def prepare(policy, construct, home, probe=None):
    """Ne jamais convertir une épingle locale en appel distant."""
    from dataclasses import replace
    import json
    if policy.source != 'kanban':
        return policy
    construct['fallback_model'] = []
    pair = choose()
    if (policy.model, policy.provider) == pair:
        return policy
    if (policy.model, policy.provider) not in (
            ('deepseek-v4.1-flash', 'opencode-go'),
            ('claude-opus-5-6', 'claude-subscription-directsdk-experimental')):
        raise ValueError('Route non autorisée : traitement suspendu.')
    model, provider = pair
    config = json.loads(policy.config_json)
    config['fallback_providers'] = []
    config['model'] = dict(default=model, provider=provider)
    request = json.loads(policy.request_json)
    request.pop('base_url', None)
    request.update(model=model, provider=provider)
    return replace(policy, model=model, config_json=json.dumps(config),
                   request_json=json.dumps(request), credential_ref=None)
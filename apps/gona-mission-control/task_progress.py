"""Validated, explicit task plans. Runtime events are not evidence of completed steps."""


def normalize_plan(value):
    if not isinstance(value, dict) or set(value) - {'steps', 'next'}:
        raise ValueError('Plan invalide')
    steps = value.get('steps')
    next_action = value.get('next', '')
    if not isinstance(steps, list) or not 1 <= len(steps) <= 16:
        raise ValueError('Le plan doit contenir 1 à 16 étapes')
    if not isinstance(next_action, str) or len(next_action) > 400:
        raise ValueError('Prochaine action trop longue ou invalide')
    out = []
    labels = set()
    for step in steps:
        if not isinstance(step, dict) or set(step) != {'label', 'done'}:
            raise ValueError('Étape invalide')
        label = step['label']
        if not isinstance(label, str) or not 1 <= len(label.strip()) <= 160 or type(step['done']) is not bool:
            raise ValueError('Étape invalide')
        label = label.strip()
        if label.casefold() in labels:
            raise ValueError('Étape répétée')
        labels.add(label.casefold())
        out.append({'label': label, 'done': step['done']})
    return {'steps': out, 'next': next_action.strip()}

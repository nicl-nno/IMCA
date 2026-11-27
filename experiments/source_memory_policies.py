import math
import re


SIGNALS = ('structural_order', 'bm25', 'edge_frequency', 'graph_degree', 'id_overlap')
GRID = (0, 0.25, 0.5, 2, 4)


def interpret(question, file):
    prefix = 'Find the methods declared directly in class '
    suffix = ' in ' + file + '.'
    if question.startswith(prefix) and question.endswith(suffix):
        name = question[len(prefix):-len(suffix)]
        if not re.fullmatch(r'[A-Za-z_]\w*', name):
            raise ValueError('Invalid class name')
        return {'intent': 'class_methods', 'class_name': name, 'file_path': file}
    if question == 'Find the functions declared directly in ' + file + '.':
        return {'intent': 'module_functions', 'file_path': file}
    raise ValueError('Unsupported question template')


def route_query(question, file, class_symbols):
    intent = interpret(question, file)
    if intent['intent'] == 'module_functions':
        return {'query': {'op': 'file_symbols', 'file_path': file}, 'status': 'resolved', **intent}
    matches = sorted({item['id'] for item in class_symbols
                      if item['name'] == intent['class_name'] and item['sourcePath'] == file})
    if len(matches) != 1:
        return {'query': None, 'status': 'unresolved_class_anchor', 'anchor_candidates': matches, **intent}
    return {'query': {'op': 'contained_by', 'sym_stable_id': matches[0]}, 'status': 'resolved', **intent}


def active_signals(candidates):
    return [signal for signal in SIGNALS
            if any(row.get('signals', {}).get(signal, {}).get('weight', 0) != 0 for row in candidates)]


def key(row, position, signal=None, alpha=1.0):
    values = row.get('signals', {})
    score = sum(value['contribution'] * (alpha if name == signal else 1.0)
                for name, value in values.items()) if values else row.get('score', 0.0)
    if not math.isfinite(score):
        raise ValueError('Non-finite candidate score')
    return (-score, row['corpus_order'], position)


def order(candidates, signal=None, alpha=1.0):
    if len({row['id'] for row in candidates}) != len(candidates):
        raise ValueError('Duplicate candidate ID')
    return [row['id'] for _, row in sorted(enumerate(candidates),
                                          key=lambda pair: key(pair[1], pair[0], signal, alpha))]


def actions(candidates):
    return sorted(({'signal': signal, 'alpha': alpha}
                   for signal in active_signals(candidates) for alpha in GRID),
                  key=lambda action: (abs(action['alpha'] - 1), SIGNALS.index(action['signal']), action['alpha']))


def choose(route, target, cutoff, policy):
    if policy not in ('local_pair', 'full_candidates', 'replay_grid'):
        raise ValueError('Unknown policy')
    candidates = route['candidates']
    baseline = order(candidates)
    if not 1 <= cutoff <= min(5, len(baseline)) or target not in baseline or baseline.index(target) < cutoff:
        raise ValueError('Expected an original ranking-loss target')
    if route.get('fallback') or not active_signals(candidates):
        return None
    boundary = baseline[cutoff - 1]
    rows = {row['id']: (position, row) for position, row in enumerate(candidates)}
    for action in actions(candidates):
        signal, alpha = action['signal'], action['alpha']
        position, row = rows[target]
        target_key = key(row, position, signal, alpha)
        if policy == 'local_pair':
            boundary_position, boundary_row = rows[boundary]
            success = target_key < key(boundary_row, boundary_position, signal, alpha)
        elif policy == 'full_candidates':
            success = 1 + sum(key(item, index, signal, alpha) < target_key
                              for index, item in enumerate(candidates) if item['id'] != target) <= cutoff
        else:
            success = target in order(candidates, signal, alpha)[:cutoff]
        if success:
            return action
    return None


def apply_action(route, action):
    if action is None:
        return order(route['candidates'])[:5]
    if action['signal'] not in active_signals(route['candidates']) or action['alpha'] not in GRID:
        raise ValueError('Action is outside the declared grid')
    return order(route['candidates'], action['signal'], action['alpha'])[:5]

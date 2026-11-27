import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import random
import sys


sys.path.insert(0, str(Path(__file__).resolve().parent))
from source_memory_policies import apply_action, choose, order, route_query


METHODS = ('imca_intent_routing', 'codebase_memory_native_bm25', 'imca_file_scope_default')
POLICIES = ('local_pair', 'full_candidates', 'replay_grid')


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def verify_manifest(root):
    manifest = read(root / 'manifest.json')
    for relative, expected in manifest['sha256'].items():
        path = (root.parent.parent / relative).resolve()
        if not path.is_relative_to(root.parent.parent.resolve()) or not path.is_file():
            raise ValueError('Invalid evidence path: ' + relative)
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError('Changed evidence: ' + relative)


def interval(grouped):
    names = sorted(grouped)
    if not names or any(not grouped[name] for name in names):
        raise ValueError('Empty bootstrap group')
    rng = random.Random(731029)
    samples = []
    for _ in range(10000):
        values = [value for name in rng.choices(names, k=len(names)) for value in grouped[name]]
        samples.append(sum(values) / len(values))
    samples.sort()
    return [samples[249], samples[9749]]


def score(required, returned):
    if not required or len(set(required)) != len(required) or len(returned) > 5:
        raise ValueError('Invalid labels or output budget')
    found = set(required).intersection(returned)
    return {'found': len(found), 'recall': len(found) / len(required),
            'hit': bool(found), 'complete': len(found) == len(required)}


def paired(rows, first, second):
    result = {'both': 0, 'first_only': 0, 'second_only': 0, 'neither': 0}
    for row in rows:
        a, b = first(row), second(row)
        result['both' if a and b else 'first_only' if a else 'second_only' if b else 'neither'] += 1
    return result


def retrieval_summary(data):
    tasks, predictions = data['tasks'], data['predictions']
    ids = [task['id'] for task in tasks]
    if not tasks or len(set(ids)) != len(ids) or any(set(predictions[method]) != set(ids) for method in METHODS):
        raise ValueError('Task population mismatch')
    decisions = {row['task_id']: {key: value for key, value in row.items() if key != 'task_id'}
                 for row in data['routing_decisions']}
    rows = []
    for task in tasks:
        if route_query(task['query_text'], task['source_file'], data['class_symbols']) != decisions[task['id']]:
            raise ValueError('Routing decision mismatch: ' + task['id'])
        rows.append({'id': task['id'], 'file': task['source_file'], 'kind': task['scope_kind'],
                     'required_count': len(task['expected']['required']),
                     'scores': {method: score(task['expected']['required'], predictions[method][task['id']])
                                for method in METHODS}})
    metrics = {}
    for method in METHODS:
        values = [row['scores'][method] for row in rows]
        metrics[method] = {'mean_task_recall_at_5': sum(v['recall'] for v in values) / len(rows),
                           'hit_tasks': sum(v['hit'] for v in values), 'complete_tasks': sum(v['complete'] for v in values),
                           'target_micro_recall_at_5': sum(v['found'] for v in values) / sum(r['required_count'] for r in rows)}
    grouped = defaultdict(list)
    for row in rows:
        grouped[row['file']].append(row['scores'][METHODS[0]]['recall'] - row['scores'][METHODS[1]]['recall'])
    return {'tasks': len(rows), 'source_files_with_tasks': len(grouped),
            'required_declarations': sum(row['required_count'] for row in rows),
            'capacity_feasible_tasks': sum(row['required_count'] <= 5 for row in rows), 'methods': metrics,
            'paired_complete': paired(rows, lambda r: r['scores'][METHODS[0]]['complete'], lambda r: r['scores'][METHODS[1]]['complete']),
            'paired_hit': paired(rows, lambda r: r['scores'][METHODS[0]]['hit'], lambda r: r['scores'][METHODS[1]]['hit']),
            'mean_task_recall_difference': metrics[METHODS[0]]['mean_task_recall_at_5'] - metrics[METHODS[1]]['mean_task_recall_at_5'],
            'file_cluster_bootstrap_95_interval': interval(grouped),
            'by_intent': {kind: {method: {'tasks': sum(r['kind'] == kind for r in rows),
                                         'mean_task_recall': sum(r['scores'][method]['recall'] for r in rows if r['kind'] == kind)
                                         / sum(r['kind'] == kind for r in rows),
                                         'complete_tasks': sum(r['scores'][method]['complete'] for r in rows if r['kind'] == kind)}
                                 for method in METHODS} for kind in ('class', 'module')}}


def assess(required, baseline, after, target):
    before, current = score(required, baseline), score(required, after)
    displaced = sorted((set(required).intersection(baseline) - {target}).difference(after))
    regression = current['recall'] < before['recall'] - 1e-12
    recovered = target in after
    return {'recovered': recovered, 'safe_recovery': recovered and not regression and not displaced,
            'score_regression': regression, 'displaced': bool(displaced)}


def intervention_summary(data, tasks):
    tasks = {task['id']: task for task in tasks}
    routes, cases = data['routes'], data['cases']
    observed = set()
    by_task = defaultdict(list)
    stage = {'retrieved': 0, 'candidate_missing': 0, 'ranking_loss': 0}
    for task_id, task in tasks.items():
        ranked = order(routes[task_id]['candidates'])
        for target in task['expected']['required']:
            stage['candidate_missing' if target not in ranked else 'retrieved' if target in ranked[:5] else 'ranking_loss'] += 1
    for case in cases:
        task_id, target = case['task_id'], case['target_id']
        if (task_id, target) in observed:
            raise ValueError('Duplicate intervention case')
        observed.add((task_id, target))
        route, task = routes[task_id], tasks[task_id]
        baseline = apply_action(route, None)
        if target not in task['expected']['required']:
            raise ValueError('Intervention target is not relevant')
        row = {}
        for policy in POLICIES:
            action = choose(route, target, 5, policy)
            if action != case['actions'][policy]:
                raise ValueError('Selected action mismatch')
            after = apply_action(route, action)
            if after != case['top5'][policy]:
                raise ValueError('Intervention ranking mismatch')
            row[policy] = {**assess(task['expected']['required'], baseline, after, target), 'abstained': action is None}
        by_task[task_id].append(row)
    expected = {(tid, target) for tid, task in tasks.items() for target in task['expected']['required']
                if target in order(routes[tid]['candidates'])[5:]}
    if observed != expected:
        raise ValueError('Ranking-loss population mismatch')
    metrics = {}
    rates = {}
    for tid, rows in by_task.items():
        rates[tid] = {policy: sum(r[policy]['safe_recovery'] for r in rows) / len(rows) for policy in POLICIES}
    for policy in POLICIES:
        values = [r[policy] for rows in by_task.values() for r in rows]
        metrics[policy] = {'recovered_pairs': sum(v['recovered'] for v in values),
                           'safe_recovered_pairs': sum(v['safe_recovery'] for v in values),
                           'abstentions': sum(v['abstained'] for v in values),
                           'task_macro_safe_recovery_at_1': sum(r[policy] for r in rates.values()) / len(rates),
                           'score_regressions': sum(v['score_regression'] for v in values),
                           'displaced_required_target_cases': sum(v['displaced'] for v in values)}
    groups = defaultdict(list)
    for file in sorted({tasks[tid]['source_file'] for tid in by_task}):
        groups[file] = [rates[tid]['full_candidates'] - rates[tid]['local_pair']
                        for tid in sorted(by_task) if tasks[tid]['source_file'] == file]
    return {'tasks': len(tasks), 'ranking_loss_pairs': len(cases), 'affected_tasks': len(by_task),
            'affected_source_files': len(groups), 'stage_counts': stage, 'policies': metrics,
            'task_macro_difference': metrics['full_candidates']['task_macro_safe_recovery_at_1'] - metrics['local_pair']['task_macro_safe_recovery_at_1'],
            'file_cluster_bootstrap_95_interval': interval(groups)}


def whole_task_summary(data, tasks, routes):
    by_id = {task['id']: task for task in tasks}
    if len(data) != len(by_id) or {row['task_id'] for row in data} != set(by_id):
        raise ValueError('Whole-task population mismatch')
    policies = ('no_intervention', *POLICIES)
    rows = []
    for item in data:
        tid = item['task_id']
        task, route = by_id[tid], routes[tid]
        required, ranked = task['expected']['required'], order(route['candidates'])
        baseline = ranked[:5]
        missing = [target for target in required if target not in baseline]
        probe = min(missing, key=lambda name: (ranked.index(name) if name in ranked else float('inf'), name)) if missing else None
        if probe != item['probe_id']:
            raise ValueError('Whole-task probe mismatch')
        results = {}
        for policy in policies:
            action = None if policy == 'no_intervention' or probe is None else choose(route, probe, 5, policy)
            if action != item['actions'][policy]:
                raise ValueError('Whole-task action mismatch')
            after = apply_action(route, action)
            if after != item['top5'][policy]:
                raise ValueError('Whole-task output mismatch')
            before, current = score(required, baseline), score(required, after)
            displaced = bool((set(required) & set(baseline)) - set(after))
            results[policy] = {**current, 'new_complete': current['complete'] and not before['complete'],
                               'improved': current['recall'] > before['recall'], 'regressed': current['recall'] < before['recall'],
                               'displaced': displaced, 'probe_recovered_incomplete': probe in after and not current['complete'] if probe else False}
        rows.append({'file': task['source_file'], 'results': results})
    groups = defaultdict(list)
    for row in rows:
        groups[row['file']].append(int(row['results']['full_candidates']['complete']) - int(row['results']['local_pair']['complete']))
    return {'tasks': len(rows), 'capacity_feasible_tasks': sum(len(t['expected']['required']) <= 5 for t in tasks),
            'policies': {p: {'complete_tasks': sum(r['results'][p]['complete'] for r in rows),
                             'new_completions': sum(r['results'][p]['new_complete'] for r in rows),
                             'mean_task_recall': sum(r['results'][p]['recall'] for r in rows) / len(rows),
                             'score_improved_tasks': sum(r['results'][p]['improved'] for r in rows),
                             'score_regressed_tasks': sum(r['results'][p]['regressed'] for r in rows),
                             'tasks_displacing_required_ids': sum(r['results'][p]['displaced'] for r in rows),
                             'probe_recovered_but_task_incomplete': sum(r['results'][p]['probe_recovered_incomplete'] for r in rows)} for p in policies},
            'paired_complete': paired(rows, lambda r: r['results']['full_candidates']['complete'], lambda r: r['results']['local_pair']['complete']),
            'file_cluster_bootstrap_95_interval': interval(groups)}


def analyze(root):
    verify_manifest(root)
    retrieval = read(root / 'retrieval.json')
    interventions = read(root / 'interventions.json')
    return {'retrieval': {name: retrieval_summary(data) for name, data in retrieval.items()},
            'starlette_interventions': intervention_summary(interventions, retrieval['starlette']['tasks']),
            'starlette_whole_tasks': whole_task_summary(read(root / 'whole-tasks.json'), retrieval['starlette']['tasks'], interventions['routes'])}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--evidence', type=Path, default=Path(__file__).resolve().parent / 'source_memory_evidence')
    args = parser.parse_args()
    summary = analyze(args.evidence)
    if summary != read(args.evidence / 'expected-summary.json'):
        raise ValueError('Recomputed summary differs from the frozen summary')
    print(json.dumps(summary, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()

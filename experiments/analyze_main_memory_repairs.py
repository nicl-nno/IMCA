import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path, PurePosixPath


CONDITIONS = ('without-memory', 'with-imca', 'with-codebase-memory')
DEFAULT_EVIDENCE = Path(__file__).resolve().parent / 'main_memory_evidence'


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def evidence_file(directory, relative):
    if not isinstance(relative, str) or '\\' in relative or ':' in relative:
        raise ValueError('Invalid evidence path')
    name = PurePosixPath(relative)
    path = (directory / relative).resolve()
    if name.is_absolute() or '..' in name.parts or not path.is_relative_to(directory.resolve()) or not path.is_file():
        raise ValueError('Evidence path leaves its directory or is absent')
    return path


def nonnegative(value):
    if type(value) is not int or value < 0:
        raise ValueError('A nonnegative integer is required')
    return value


def check_tests(values, expected):
    if not isinstance(values, dict) or set(values) != expected or any(value not in ('PASSED', 'FAILED', 'ERROR') for value in values.values()):
        raise ValueError('Missing or indeterminate expected test results')
    return all(value == 'PASSED' for value in values.values())


def token_usage(rows, forwards):
    if len(rows) != forwards or [row['number'] for row in rows] != list(range(1, forwards + 1)):
        raise ValueError('Provider usage does not match the forwarded requests')
    totals = dict.fromkeys(('prompt_tokens', 'completion_tokens', 'total_tokens'), 0)
    missing = []
    for row in rows:
        usage = row['usage']
        if usage is None:
            missing.append(row['number'])
            continue
        for key in totals:
            totals[key] += nonnegative(usage[key])
    return dict(totals, missing_usage_forwards=missing)


def check_tools(value):
    for key in ('started', 'finished', 'errors'):
        nonnegative(value[key])
    if value['finished'] > value['started'] or value['errors'] > value['finished'] or sum(value['tools'].values()) != value['started']:
        raise ValueError('Inconsistent tool counts')
    for count in value['tools'].values():
        nonnegative(count)


def summarize(data, protocol, memory):
    if (data.get('schema_version') != 1 or protocol.get('schema_version') != 1 or memory.get('schema_version') != 1
        or data['benchmark'] != protocol['benchmark'] or protocol['conditions'] != list(CONDITIONS)):
        raise ValueError('The comparison schema, benchmark or conditions differ')
    tasks = data['tasks']
    if [row['task'] for row in tasks] != protocol['task_order'] or len({row['task'] for row in tasks}) != len(tasks):
        raise ValueError('The frozen task inventory changed')
    costs = {condition: {'resolved': 0, 'model_forwards': 0, 'active_seconds': 0.0, 'memory_used_attempts': 0,
        'memory_tool_calls': 0, 'task_tool_calls': 0, 'request_limit_attempts': 0, 'prompt_tokens': 0,
        'completion_tokens': 0, 'total_tokens': 0, 'missing_usage_forwards': 0} for condition in CONDITIONS}
    table, observed_memory = [], Counter()
    for task in tasks:
        required, preserved = task['required_tests'], task['preserved_tests']
        if (not required or any(not isinstance(value, str) or not value for value in required + preserved)
            or len(required) != len(set(required)) or len(preserved) != len(set(preserved)) or set(required) & set(preserved)):
            raise ValueError('Invalid benchmark test groups')
        expected = set(required) | set(preserved)
        original = task['source_control']['tests']
        original_passed = check_tests(original, expected)
        if task['source_control']['outcome'] != ('resolved' if original_passed else 'unresolved'):
            raise ValueError('The original-source outcome differs from the observed tests')
        if set(task['conditions']) != set(CONDITIONS):
            raise ValueError('A task does not have all three original conditions')
        failed_required = [name for name in required if original[name] != 'PASSED']
        row = {'task': task['task'], 'original_source_passed': original_passed,
            'required_tests': len(required), 'preserved_tests': len(preserved),
            'required_already_passing_on_original': [name for name in required if original[name] == 'PASSED'],
            'preserved_failing_on_original': [name for name in preserved if original[name] != 'PASSED'], 'conditions': {}}
        for condition in CONDITIONS:
            value = task['conditions'][condition]
            if value['cleanup_succeeded'] is not True or value['runtime_outcome'] not in ('agent_finished', 'request_limit', 'agent_time_limit'):
                raise ValueError('An incomplete or interrupted run cannot enter this completed comparison')
            passed = check_tests(value['tests'], expected)
            if value['outcome'] != ('resolved' if passed else 'unresolved'):
                raise ValueError('A patch outcome differs from its test observations')
            forwards = nonnegative(value['model_forward_attempts'])
            seconds = value['active_agent_seconds']
            if (not 0 < forwards <= protocol['per_attempt_limits']['model_forwards']
                or type(seconds) not in (int, float) or not math.isfinite(seconds) or seconds < 0):
                raise ValueError('Invalid request count or active runtime')
            if value['runtime_outcome'] == 'request_limit' and forwards != protocol['per_attempt_limits']['model_forwards']:
                raise ValueError('A request-limit run did not use its stated allowance')
            check_tools(value['task_tools'])
            check_tools(value['memory_tools'])
            if condition == 'without-memory' and value['memory_tools']['started']:
                raise ValueError('The baseline contains memory calls')
            used = value['memory_tools']['started'] > 0
            tokens = token_usage(value['provider_usage'], forwards)
            cost = costs[condition]
            cost['resolved'] += int(passed)
            cost['model_forwards'] += forwards
            cost['active_seconds'] += seconds
            cost['memory_used_attempts'] += int(used)
            cost['memory_tool_calls'] += value['memory_tools']['started']
            cost['task_tool_calls'] += value['task_tools']['started']
            cost['request_limit_attempts'] += int(value['runtime_outcome'] == 'request_limit')
            for key in ('prompt_tokens', 'completion_tokens', 'total_tokens'):
                cost[key] += tokens[key]
            cost['missing_usage_forwards'] += len(tokens['missing_usage_forwards'])
            row['conditions'][condition] = {'outcome': value['outcome'], 'runtime_outcome': value['runtime_outcome'],
                'model_forwards': forwards, 'active_seconds': seconds, 'memory_used': used,
                'original_required_failures_fixed': [name for name in failed_required if value['tests'][name] == 'PASSED'],
                'original_required_failures_remaining': [name for name in failed_required if value['tests'][name] != 'PASSED'],
                'new_expected_test_failures': [name for name in sorted(expected) if original[name] == 'PASSED' and value['tests'][name] != 'PASSED']}
            for name, count in value['memory_tools']['tools'].items():
                observed_memory[(task['task'], condition, name)] += count
        table.append(row)
    recorded_memory = Counter((row['task'], row['condition'], row['tool']) for row in memory['calls'])
    if recorded_memory != observed_memory:
        raise ValueError('The published memory calls do not match the per-attempt audit counts')
    pair = {'both_resolved': [], 'imca_only_resolved': [], 'codebase_memory_only_resolved': [], 'neither_resolved': []}
    for row in table:
        left = row['conditions']['with-imca']['outcome'] == 'resolved'
        right = row['conditions']['with-codebase-memory']['outcome'] == 'resolved'
        key = 'both_resolved' if left and right else 'imca_only_resolved' if left else 'codebase_memory_only_resolved' if right else 'neither_resolved'
        pair[key].append(row['task'])
    for value in costs.values():
        value['active_seconds'] = round(value['active_seconds'], 3)
        value['mean_active_seconds'] = round(value['active_seconds'] / len(tasks), 3)
    forwards = sum(value['model_forwards'] for value in costs.values())
    if forwards > protocol['maximum_model_forwards']:
        raise ValueError('The comparison exceeded its total request allowance')
    return {'schema_version': 1, 'benchmark': data['benchmark'], 'tasks': len(tasks),
        'original_attempts': len(tasks) * len(CONDITIONS), 'model_forward_attempts': forwards,
        'conditions': costs, 'imca_vs_codebase_memory': pair,
        'all_three_outcomes_equal_tasks': [row['task'] for row in table if len({value['outcome'] for value in row['conditions'].values()}) == 1],
        'task_results': table}


def verify_evidence(directory):
    manifest = read(directory / 'manifest.json')
    if manifest.get('schema_version') != 1:
        raise ValueError('Unknown evidence manifest')
    actual = {path.relative_to(directory).as_posix() for path in directory.rglob('*') if path.is_file() and path.name != 'manifest.json'}
    if actual != set(manifest['files_sha256']):
        raise ValueError('The evidence inventory differs from its manifest')
    for name, expected in manifest['files_sha256'].items():
        if hashlib.sha256(evidence_file(directory, name).read_bytes()).hexdigest() != expected:
            raise ValueError('Evidence checksum mismatch: ' + name)
    data, protocol, memory = (read(directory / name) for name in ('results.json', 'protocol.json', 'memory-calls.json'))
    for task in data['tasks']:
        for row in task['conditions'].values():
            body = evidence_file(directory, row['patch']).read_bytes()
            if len(body) != row['patch_bytes'] or hashlib.sha256(body).hexdigest() != row['patch_sha256']:
                raise ValueError('A prediction differs from its frozen patch bytes')
    for row in protocol['tasks'].values():
        if hashlib.sha256(evidence_file(directory, row['prompt']).read_bytes()).hexdigest() != row['prompt_sha256']:
            raise ValueError('A shared task prompt changed')
    return data, protocol, memory


def reproduce(directory):
    result = summarize(*verify_evidence(directory))
    if result != read(directory / 'expected-summary.json'):
        raise ValueError('The recomputed result differs from the published summary')
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--evidence', type=Path, default=DEFAULT_EVIDENCE)
    args = parser.parse_args()
    print(json.dumps(reproduce(args.evidence), indent=2))


if __name__ == '__main__':
    main()

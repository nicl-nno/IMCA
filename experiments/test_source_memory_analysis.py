from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest


sys.path.insert(0, str(Path(__file__).resolve().parent))
from analyze_source_memory_results import analyze, assess, interval, paired, score, verify_manifest
from source_memory_policies import apply_action, choose, order, route_query


def candidate(name, first, second, position):
    return {'id': name, 'corpus_order': position,
            'signals': {'structural_order': {'weight': 1, 'contribution': first},
                        'bm25': {'weight': 1, 'contribution': second}}}


class MetricTests(unittest.TestCase):
    def test_duplicate_predictions_cannot_inflate_recall(self):
        self.assertEqual(score(['a', 'b'], ['a', 'a'])['recall'], 0.5)

    def test_hit_is_distinct_from_complete(self):
        value = score(['a', 'b'], ['a'])
        self.assertTrue(value['hit'])
        self.assertFalse(value['complete'])

    def test_budget_and_empty_labels_rejected(self):
        for required, returned in [([], []), (['a'], list('abcdef')), (['a', 'a'], ['a'])]:
            with self.subTest(required=required, returned=returned), self.assertRaises(ValueError):
                score(required, returned)

    def test_recovery_can_displace_another_required_element(self):
        value = assess(['a', 'b'], ['a', 'x'], ['b', 'x'], 'b')
        self.assertTrue(value['recovered'])
        self.assertFalse(value['score_regression'])
        self.assertTrue(value['displaced'])
        self.assertFalse(value['safe_recovery'])

    def test_safe_recovery_retains_original_evidence(self):
        self.assertTrue(assess(['a', 'b'], ['a', 'x'], ['a', 'b'], 'b')['safe_recovery'])

    def test_paired_groups_include_both_directions(self):
        result = paired([(True, True), (True, False), (False, True), (False, False)], lambda r: r[0], lambda r: r[1])
        self.assertEqual(result, {'both': 1, 'first_only': 1, 'second_only': 1, 'neither': 1})

    def test_cluster_interval_resamples_all_rows_in_each_cluster(self):
        value = interval({'a': [0.0, 0.0], 'b': [1.0]})
        self.assertEqual(value, [0.0, 1.0])


class PolicyTests(unittest.TestCase):
    def test_local_boundary_can_predict_a_false_recovery(self):
        route = {'fallback': False, 'candidates': [candidate('a', 0.7, 0.3, 0),
                                                  candidate('b', 0, 0.9, 1), candidate('c', 0.4, 0.4, 2)]}
        local = choose(route, 'c', 1, 'local_pair')
        self.assertIsNotNone(local)
        self.assertNotEqual(apply_action(route, local)[0], 'c')
        full = choose(route, 'c', 1, 'full_candidates')
        self.assertIsNone(full)
        self.assertEqual(full, choose(route, 'c', 1, 'replay_grid'))

    def test_selector_does_not_use_other_relevance_labels(self):
        route = {'candidates': [candidate('a', 0.7, 0.3, 0), candidate('b', 0.4, 0.4, 1)]}
        before = deepcopy(route)
        action = choose(route, 'b', 1, 'full_candidates')
        route['other_relevance_labels'] = ['a']
        self.assertEqual(action, choose(route, 'b', 1, 'full_candidates'))
        del route['other_relevance_labels']
        self.assertEqual(route, before)

    def test_fallback_abstains(self):
        route = {'fallback': True, 'candidates': [candidate('a', 1, 0, 0), candidate('b', 0, 0.5, 1)]}
        self.assertIsNone(choose(route, 'b', 1, 'full_candidates'))

    def test_ties_use_corpus_order_then_input_position(self):
        self.assertEqual(order([candidate('a', 1, 0, 9), candidate('b', 1, 0, 2), candidate('c', 1, 0, 2)]), ['b', 'c', 'a'])

    def test_duplicate_ids_and_nonfinite_scores_rejected(self):
        with self.assertRaises(ValueError):
            order([candidate('a', 1, 0, 0), candidate('a', 0, 1, 1)])
        with self.assertRaises(ValueError):
            order([candidate('a', float('nan'), 0, 0)])

    def test_class_routing_uses_public_anchor_not_method_labels(self):
        classes = [{'id': 'class-A', 'name': 'A', 'sourcePath': 'm.py'}]
        value = route_query('Find the methods declared directly in class A in m.py.', 'm.py', classes)
        self.assertEqual(value['query'], {'op': 'contained_by', 'sym_stable_id': 'class-A'})

    def test_ambiguous_anchor_abstains(self):
        classes = [{'id': name, 'name': 'A', 'sourcePath': 'm.py'} for name in ['a', 'b']]
        value = route_query('Find the methods declared directly in class A in m.py.', 'm.py', classes)
        self.assertIsNone(value['query'])

    def test_module_route_is_preserved(self):
        value = route_query('Find the functions declared directly in m.py.', 'm.py', [])
        self.assertEqual(value['query'], {'op': 'file_symbols', 'file_path': 'm.py'})


class EvidenceTests(unittest.TestCase):
    def test_changed_evidence_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / 'experiments/source_memory_evidence'
            root.mkdir(parents=True)
            data = root / 'data.json'
            data.write_bytes(b'{}')
            manifest = {'sha256': {'experiments/source_memory_evidence/data.json': hashlib.sha256(b'{}').hexdigest()}}
            (root / 'manifest.json').write_text(json.dumps(manifest))
            verify_manifest(root)
            data.write_bytes(b'[]')
            with self.assertRaises(ValueError):
                verify_manifest(root)

    def test_manifest_cannot_escape_bundle(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / 'experiments/source_memory_evidence'
            root.mkdir(parents=True)
            (root / 'manifest.json').write_text(json.dumps({'sha256': {'../outside.json': '0' * 64}}))
            with self.assertRaises(ValueError):
                verify_manifest(root)

    def test_all_frozen_decisions_and_summaries_reproduce(self):
        root = Path(__file__).resolve().parent / 'source_memory_evidence'
        expected = json.loads((root / 'expected-summary.json').read_text(encoding='utf-8'))
        self.assertEqual(analyze(root), expected)


if __name__ == '__main__':
    unittest.main()

from copy import deepcopy
from pathlib import Path
import shutil
import sys
import tempfile
import unittest


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import analyze_main_memory_repairs as analysis


class AnalysisTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data, cls.protocol, cls.memory = analysis.verify_evidence(analysis.DEFAULT_EVIDENCE)

    def test_published_results_reproduce_from_individual_observations(self):
        result = analysis.reproduce(analysis.DEFAULT_EVIDENCE)
        self.assertEqual(result['tasks'], 6)
        self.assertEqual(result['original_attempts'], 18)
        self.assertEqual(result['model_forward_attempts'], 229)
        self.assertEqual([row['resolved'] for row in result['conditions'].values()], [4, 4, 4])
        self.assertEqual(result['imca_vs_codebase_memory']['imca_only_resolved'], [])
        self.assertEqual(result['imca_vs_codebase_memory']['codebase_memory_only_resolved'], [])

    def test_failure_cannot_be_relabelled_as_a_success(self):
        data = deepcopy(self.data)
        data['tasks'][0]['conditions']['with-imca']['outcome'] = 'resolved'
        with self.assertRaisesRegex(ValueError, 'outcome differs'):
            analysis.summarize(data, self.protocol, self.memory)

    def test_new_success_is_counted_from_tests_and_paired_by_task(self):
        data = deepcopy(self.data)
        row = data['tasks'][0]['conditions']['with-imca']
        row['tests'] = dict.fromkeys(row['tests'], 'PASSED')
        row['outcome'] = 'resolved'
        result = analysis.summarize(data, self.protocol, self.memory)
        self.assertEqual(result['conditions']['with-imca']['resolved'], 5)
        self.assertEqual(result['imca_vs_codebase_memory']['imca_only_resolved'], [data['tasks'][0]['task']])
        self.assertEqual(result['conditions']['with-codebase-memory']['resolved'], 4)

    def test_a_target_fix_does_not_hide_a_preserved_test_failure(self):
        result = analysis.summarize(self.data, self.protocol, self.memory)
        row = result['task_results'][0]
        self.assertEqual(row['preserved_failing_on_original'], ['test_requests.py::RequestsTestCase::test_pyopenssl_redirect'])
        for condition in analysis.CONDITIONS:
            self.assertEqual(row['conditions'][condition]['outcome'], 'unresolved')
            self.assertEqual(len(row['conditions'][condition]['original_required_failures_fixed']), 1)

    def test_missing_expected_test_cannot_pass(self):
        data = deepcopy(self.data)
        values = data['tasks'][1]['conditions']['without-memory']['tests']
        values.pop(next(iter(values)))
        with self.assertRaisesRegex(ValueError, 'Missing or indeterminate'):
            analysis.summarize(data, self.protocol, self.memory)

    def test_optional_memory_use_is_reported_as_observed(self):
        result = analysis.summarize(self.data, self.protocol, self.memory)
        self.assertEqual(result['conditions']['with-imca']['memory_used_attempts'], 3)
        self.assertEqual(result['conditions']['with-codebase-memory']['memory_used_attempts'], 6)
        partial = next(row for row in result['task_results'] if row['task'] == 'sphinx-doc__sphinx-7462')
        self.assertFalse(partial['conditions']['with-imca']['memory_used'])
        self.assertEqual(len(partial['conditions']['with-imca']['original_required_failures_fixed']), 1)

    def test_memory_audit_counts_must_match_published_calls(self):
        memory = deepcopy(self.memory)
        memory['calls'].pop()
        with self.assertRaisesRegex(ValueError, 'memory calls do not match'):
            analysis.summarize(self.data, self.protocol, memory)

    def test_missing_usage_is_visible_and_not_estimated(self):
        data = deepcopy(self.data)
        data['tasks'][0]['conditions']['with-imca']['provider_usage'][0]['usage'] = None
        result = analysis.summarize(data, self.protocol, self.memory)
        self.assertEqual(result['conditions']['with-imca']['missing_usage_forwards'], 1)
        self.assertEqual(result['conditions']['without-memory']['missing_usage_forwards'], 0)

    def test_usage_must_have_one_record_per_forward(self):
        data = deepcopy(self.data)
        data['tasks'][0]['conditions']['with-imca']['provider_usage'].pop()
        with self.assertRaisesRegex(ValueError, 'usage does not match'):
            analysis.summarize(data, self.protocol, self.memory)

    def test_provider_failure_cannot_enter_the_uninterrupted_matrix(self):
        data = deepcopy(self.data)
        data['tasks'][0]['conditions']['with-imca']['runtime_outcome'] = 'provider_or_transport_failure'
        with self.assertRaisesRegex(ValueError, 'interrupted run'):
            analysis.summarize(data, self.protocol, self.memory)

    def test_changed_task_order_is_rejected(self):
        data = deepcopy(self.data)
        data['tasks'].reverse()
        with self.assertRaisesRegex(ValueError, 'task inventory changed'):
            analysis.summarize(data, self.protocol, self.memory)

    def test_nonfinite_active_time_is_rejected(self):
        data = deepcopy(self.data)
        data['tasks'][0]['conditions']['with-imca']['active_agent_seconds'] = float('nan')
        with self.assertRaisesRegex(ValueError, 'active runtime'):
            analysis.summarize(data, self.protocol, self.memory)

    def test_total_request_allowance_is_enforced(self):
        protocol = deepcopy(self.protocol)
        protocol['maximum_model_forwards'] = 228
        with self.assertRaisesRegex(ValueError, 'total request allowance'):
            analysis.summarize(self.data, protocol, self.memory)

    def test_patch_modification_is_detected_before_analysis(self):
        with tempfile.TemporaryDirectory() as temporary:
            evidence = Path(temporary).resolve() / 'evidence'
            shutil.copytree(analysis.DEFAULT_EVIDENCE, evidence)
            path = evidence / self.data['tasks'][0]['conditions']['with-imca']['patch']
            path.write_bytes(path.read_bytes() + b'changed\n')
            with self.assertRaisesRegex(ValueError, 'checksum mismatch'):
                analysis.reproduce(evidence)

    def test_unlisted_files_cannot_enter_the_evidence_package(self):
        with tempfile.TemporaryDirectory() as temporary:
            evidence = Path(temporary).resolve() / 'evidence'
            shutil.copytree(analysis.DEFAULT_EVIDENCE, evidence)
            (evidence / 'extra.txt').write_text('unexpected', encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'inventory differs'):
                analysis.reproduce(evidence)

    def test_unsafe_evidence_paths_are_rejected(self):
        for relative in ('../outside.json', 'C:/outside.json', '/outside.json', 'folder\\file.json'):
            with self.subTest(path=relative), self.assertRaises(ValueError):
                analysis.evidence_file(analysis.DEFAULT_EVIDENCE, relative)


if __name__ == '__main__':
    unittest.main()

import json
import copy
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import run_agent
from test_web_release_acceptance import temp_workbench
from test_generation_completeness import soap_document


class RunProductStatusTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(socket.socket, 'connect', side_effect=AssertionError('Network is forbidden')))
        self.web, self.root = self.enterContext(temp_workbench())

    def payload(self, root, *, metadata, structured='FAIL', safety='PASS'):
        root.mkdir(exist_ok=True)
        for name, value in {'metadata': metadata, 'structured_check': {'status': structured},
                            'safety_check': {'status': safety, 'rubric_status': 'PASS'}}.items():
            (root / (name + '.json')).write_text(json.dumps(value), encoding='utf-8')
        (root / 'clean_output.md').write_text('partial synthetic output', encoding='utf-8')
        if structured == 'PASS':
            (root / 'structured_output.json').write_text('{"workflow":"W3"}', encoding='utf-8')
        return self.web.load_saved_run_payload({'run_dir': str(root), 'workflow': 'W3'})

    def test_legacy_api_success_cannot_override_structured_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            payload = self.payload(Path(tmp), metadata={'status': 'success', 'structured_status': 'FAIL'})
            result = self.web.product_run_payload(payload)
        self.assertEqual(result['status'], 'error')
        self.assertEqual(result['error_code'], 'structured_output_invalid')
        self.assertEqual(result['validation']['structured_status'], 'FAIL')
        self.assertIsNone(result['validation']['completion_marker_found'])
        self.assertNotIn('metadata', result)
        self.assertTrue(result['retryable'])

    def test_timeout_is_safe_actionable_and_retains_true_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            payload = self.payload(Path(tmp), metadata={'status': 'api_error', 'error_code': 'request_timeout',
                                   'error': 'secret provider details', 'output_complete': False}, structured='skipped')
            result = self.web.product_run_payload(payload)
        self.assertEqual(result['status'], 'error')
        self.assertIn('超时', result['message'])
        self.assertNotIn('secret', json.dumps(result))

    def test_safety_failure_requires_review_not_completed(self):
        with tempfile.TemporaryDirectory() as tmp:
            payload = self.payload(Path(tmp), metadata={'status': 'success', 'output_complete': True}, structured='PASS', safety='FAIL')
            result = self.web.product_run_payload(payload)
        self.assertEqual(result['status'], 'needs_review')
        self.assertFalse(result['retryable'])
        self.assertEqual(result['validation']['safety_status'], 'FAIL')

    def test_api_failure_messages_match_retryability_on_summary_product_and_mobile(self):
        for retryable in (False, True):
            root = self.root / ('api-retryable' if retryable else 'api-blocked')
            payload = self.payload(root, metadata={
                'status': 'error', 'error_code': 'api_error', 'retryable': retryable,
                'output_complete': False,
                'error_message': 'PRIVATE-PROVIDER-DETAIL api-key-synthetic-sensitive',
                'error_detail': 'PRIVATE-PROVIDER-DETAIL C:/private/config',
            }, structured='skipped')
            views = {
                'summary': self.web.run_validation_summary(payload),
                'product': self.web.product_run_payload(payload),
                'mobile': self.web.mobile_safe_run_payload(payload, None, root.name),
            }
            for surface, result in views.items():
                with self.subTest(retryable=retryable, surface=surface):
                    self.assertEqual(result['status'], 'error')
                    self.assertEqual(result['error_code'], 'api_error')
                    self.assertIs(result['retryable'], retryable)
                    rendered = json.dumps(result)
                    self.assertNotIn('PRIVATE-PROVIDER-DETAIL', rendered)
                    self.assertNotIn('api-key-synthetic-sensitive', rendered)
                    self.assertNotIn('C:/private/config', rendered)
                    if retryable:
                        self.assertRegex(result['message'], '重试|再试')
                    else:
                        self.assertNotRegex(result['message'], '重试|再试|重新生成|重新提交')
                        self.assertRegex(result['message'], '维护|配置')

    def test_complete_result_succeeds(self):
        with tempfile.TemporaryDirectory() as tmp:
            payload = self.payload(Path(tmp), metadata={'status': 'success', 'output_complete': True,
                                   'completion_marker_found': True}, structured='PASS')
            result = self.web.product_run_payload(payload)
        self.assertEqual(result['status'], 'success')
        self.assertTrue(result['validation']['output_complete'])

    def test_incomplete_legacy_text_cannot_initialize_word_document(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.payload(root, metadata={'status': 'success', 'structured_status': 'FAIL'})
            module = unittest.mock.Mock()
            module.load_current_document.return_value = None
            self.assertIsNone(self.web.load_or_initialize_current_document(module, root, 'test-run'))
            module.new_document.assert_not_called()

    def test_legacy_activity_uses_current_validation_not_success_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'old-run'
            self.payload(root, metadata={'status': 'success', 'structured_status': 'FAIL'})
            (root / 'output.docx').write_bytes(b'partial synthetic document')
            record = {'run_dir': str(root), 'workflow': 'W3', 'case_id': 3}
            with patch.object(self.web, 'find_web_run_record', return_value=record):
                entries = self.web.product_recent_activity(1, [{'action': 'workflow.run', 'details': {
                    'status': 'success', 'run_dir': str(root)}}])
            detail = entries[0]['details']
            self.assertEqual(detail['status'], 'error')
            self.assertEqual(detail['validation']['structured_status'], 'FAIL')
            self.assertEqual(detail['download_files'], {})

    def registered_document(self, *, structured='FAIL', safety='PASS'):
        web = self.web
        user = web.STORE.create_user('synthetic-review', 'synthetic-review-password')
        run_dir = web.RUN_ROOT / 'synthetic-legacy-run'
        run_dir.mkdir(parents=True)
        payload = self.payload(run_dir, metadata={'status': 'success', 'structured_status': structured},
                               structured=structured, safety=safety)
        (run_dir / 'output.docx').write_bytes(b'synthetic retained Word artifact')
        (run_dir / 'filled_template.docx').write_bytes(b'synthetic retained template')
        web.STORE.register_run_artifact(user['id'], str(run_dir), workflow='W3')
        module = web.get_document_module()
        document = module.new_document(run_dir.name, [
            {'type': 'paragraph', 'runs': [{'text': 'Synthetic retained text', 'marks': []}]},
        ])
        document = module.save_current_document(run_dir, document, expected_revision=0)
        return user, run_dir, payload, document

    def test_failed_legacy_run_rejects_all_direct_word_downloads_without_deleting_files(self):
        web = self.web
        user, run_dir, _payload, _document = self.registered_document()
        for key in ('docx', 'filled_template'):
            with self.subTest(key=key, surface='web'):
                self.assertEqual(web.handle_run_artifact_download(user, run_dir.name, key)[0], 404)
            with self.subTest(key=key, surface='mobile'):
                self.assertEqual(web.handle_mobile_artifact_download(user, run_dir.name, key)[0], 404)
        with self.subTest(surface='canonical'):
            self.assertEqual(web.handle_document_download(user, run_dir.name)[0], 404)
        with self.subTest(surface='legacy-files'):
            request = '/files/' + web.quote(str(run_dir / 'output.docx'), safe='')
            self.assertEqual(web.handle_file_download(request, user=user)[0], 404)
        self.assertEqual((run_dir / 'output.docx').read_bytes(), b'synthetic retained Word artifact')
        self.assertTrue((run_dir / 'filled_template.docx').is_file())
        self.assertTrue((run_dir / 'current_document.json').is_file())

    def test_failed_legacy_mobile_payload_has_no_document_downloads(self):
        user, run_dir, payload, _document = self.registered_document()
        result = self.web.mobile_safe_run_payload(payload, None, run_dir.name)
        self.assertEqual(result['status'], 'error')
        self.assertEqual(result['artifacts'], [])

    def test_failed_legacy_structured_output_cannot_render_a_word_document(self):
        web = self.web
        user, run_dir, _payload, _document = self.registered_document()
        (run_dir / 'structured_output.json').write_text(json.dumps(soap_document()), encoding='utf-8')
        response = web.handle_render_docx({'run_id': run_dir.name, 'user_id': user['id']})
        self.assertEqual(response[0], 404)
        self.assertEqual((run_dir / 'output.docx').read_bytes(), b'synthetic retained Word artifact')

    def test_failed_legacy_structured_output_cannot_fill_a_word_template(self):
        web = self.web
        user, run_dir, _payload, _document = self.registered_document()
        (run_dir / 'structured_output.json').write_text(json.dumps(soap_document()), encoding='utf-8')
        template = web.user_upload_root(user['id']) / 'synthetic-template.docx'
        template.parent.mkdir(parents=True, exist_ok=True)
        template_data = soap_document()
        template_data['title'] = '{{title}}'
        run_agent.render_docx(template_data, template)
        response = web.handle_fill_template({'run_id': run_dir.name, 'user_id': user['id'],
                                             'template_path': str(template)})
        self.assertEqual(response[0], 404)
        self.assertEqual((run_dir / 'filled_template.docx').read_bytes(), b'synthetic retained template')

    def test_failed_legacy_document_cannot_be_saved_or_regenerated_as_success(self):
        web = self.web
        user, run_dir, _payload, document = self.registered_document()
        original = (run_dir / 'current_document.json').read_bytes()
        for action in ('save', 'regenerate'):
            with self.subTest(action=action):
                response = web.handle_documents(user, {'run_id': run_dir.name, 'action': action,
                    'document': document, 'revision': document['revision'], 'confirm_overwrite': True})
                self.assertEqual(response[0], 404)
        self.assertEqual((run_dir / 'current_document.json').read_bytes(), original)
        self.assertEqual((run_dir / 'output.docx').read_bytes(), b'synthetic retained Word artifact')

    def test_successful_legacy_run_keeps_downloads_and_unknown_completeness(self):
        self.assert_downloadable_run('PASS', 'success')

    def test_needs_review_retains_document_downloads_with_review_status(self):
        self.assert_downloadable_run('FAIL', 'needs_review')

    def assert_downloadable_run(self, safety, expected_status):
        web = self.web
        user, run_dir, payload, _document = self.registered_document(structured='PASS', safety=safety)
        result = web.mobile_safe_run_payload(payload, None, run_dir.name)
        self.assertEqual(result['status'], expected_status)
        self.assertIsNone(result['validation']['output_complete'])
        self.assertEqual({item['key'] for item in result['artifacts']}, {'docx', 'filled_template'})
        for key in ('docx', 'filled_template'):
            self.assertEqual(web.handle_run_artifact_download(user, run_dir.name, key)[0], 200)
            self.assertEqual(web.handle_mobile_artifact_download(user, run_dir.name, key)[0], 200)
        self.assertEqual(web.handle_document_download(user, run_dir.name)[0], 200)

    def test_w2_generated_text_keeps_nested_headings_in_canonical_document(self):
        def fill_missing(value):
            if isinstance(value, dict):
                return {key: fill_missing(item) for key, item in value.items()}
            if isinstance(value, list):
                return [fill_missing(item) for item in value] if value else ['合成线索待核实']
            return value

        data = fill_missing(copy.deepcopy(run_agent.STRUCTURED_OUTPUT_CONTRACTS['W2']))
        check = run_agent.validate_structured_output(run_agent.WORKFLOWS['W2'], data)
        self.assertEqual(check['status'], 'PASS')
        run_dir = self.root / 'synthetic-w2'
        run_dir.mkdir()
        (run_dir / 'clean_output.md').write_text(run_agent.render_structured_markdown(data), encoding='utf-8')
        (run_dir / 'metadata.json').write_text('{"status":"success","output_complete":true}', encoding='utf-8')
        document = self.web.load_or_initialize_current_document(self.web.get_document_module(), run_dir, run_dir.name)
        known_facts = [block for block in document['blocks'] if block['type'] == 'heading'
                       and block['runs'][0]['text'] == '已知事实']
        self.assertEqual(len(known_facts), 4)
        self.assertTrue(all(block['level'] in (1, 2, 3) for block in known_facts))
        self.assertFalse(any(block['type'] == 'paragraph' and block['runs'][0]['text'].startswith('#')
                             for block in document['blocks']))


if __name__ == '__main__':
    unittest.main()

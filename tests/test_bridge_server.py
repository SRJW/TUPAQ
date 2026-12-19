"""Unit tests for the local TUPAQ Python HTTP/SSE bridge used by the Electron + React 19 UI."""

import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.request import Request, urlopen

from importios.bridge_server import create_bridge_server
from importios.version import VERSION


class BridgeServerTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix='tupaq-bridge-test-')
        self.server, self.engine, self.token = create_bridge_server(
            port=0,
            data_dir=Path(self._tmp.name),
            auto_poll=False,
            synthetic=True,
        )
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f'http://127.0.0.1:{self.server.server_port}'

    def tearDown(self):
        self.engine.shutdown()
        self.server.shutdown()
        self.server.server_close()
        self._tmp.cleanup()

    def _get(self, path: str):
        req = Request(f'{self.base}{path}', headers={'X-Tupaq-Token': self.token})
        with urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode('utf-8'))

    def _post(self, path: str, body: dict):
        raw = json.dumps(body).encode('utf-8')
        req = Request(
            f'{self.base}{path}',
            data=raw,
            headers={'X-Tupaq-Token': self.token, 'Content-Type': 'application/json'},
            method='POST',
        )
        with urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode('utf-8'))

    def test_synthetic_state_exposes_library_queue_apps_battery_and_logs(self):
        status, snap = self._get('/api/state')
        self.assertEqual(status, 200)
        self.assertEqual(snap['version'], VERSION)
        self.assertTrue(snap['device']['connected'])
        self.assertEqual(snap['device']['details']['battery']['charge_percent'], 86)
        self.assertEqual(len(snap['library']['tracks']), 10)
        self.assertEqual(len(snap['queue']['tracks']), 3)
        self.assertGreaterEqual(len(snap['apps']['entries']), 5)
        self.assertGreaterEqual(len(snap['logs']), 3)

    def test_settings_update_persists_theme_and_liquid_glass_tokens(self):
        status, saved = self._post('/api/settings/save', {
            'theme': 'light',
            'glassMode': 'clear',
            'glassFrost': 12,
            'glassScene': 'ocean',
            'language': 'en',
        })
        self.assertEqual(status, 200)
        self.assertEqual(saved['theme'], 'light')
        self.assertEqual(saved['glassMode'], 'clear')
        self.assertEqual(saved['glassFrost'], 12)
        self.assertEqual(saved['glassScene'], 'ocean')
        self.assertEqual(saved['language'], 'en')

    def test_app_files_mkdir_and_delete_roundtrip(self):
        status, _ = self._post('/api/apps/action', {
            'action': 'mkdir',
            'bundleId': 'org.videolan.vlc-ios',
            'relative': '',
            'payload': {'name': 'CarpetaPrueba'},
        })
        self.assertEqual(status, 200)
        _, snap = self._get('/api/state')
        names = [e['name'] for e in snap['apps']['entries']]
        self.assertIn('CarpetaPrueba', names)

        status, _ = self._post('/api/apps/action', {
            'action': 'delete',
            'bundleId': 'org.videolan.vlc-ios',
            'relative': '',
            'payload': {'paths': ['CarpetaPrueba']},
        })
        self.assertEqual(status, 200)
        _, snap = self._get('/api/state')
        self.assertNotIn('CarpetaPrueba', [e['name'] for e in snap['apps']['entries']])

    def test_app_files_unwraps_real_run_app_action_dict_responses(self):
        from unittest.mock import patch
        self.engine.connection_token = 'real-usb-token'
        with patch('importios.bridge_server.run_app_action') as mock_run:
            mock_run.side_effect = [
                {'action': 'list_apps', 'apps': [{'bundle_id': 'com.vlc.ios', 'name': 'VLC'}]},
                {'action': 'list_folder', 'bundle_id': 'com.vlc.ios', 'relative': '', 'entries': [
                    {'name': 'Tema.mp3', 'relative': 'Tema.mp3', 'kind': 'file', 'size': 1024}
                ]},
            ]
            status, _ = self._post('/api/apps/action', {'action': 'list_apps'})
            self.assertEqual(status, 200)
            _, snap = self._get('/api/state')
            self.assertEqual(snap['apps']['apps'], [{'bundle_id': 'com.vlc.ios', 'name': 'VLC'}])
            self.assertEqual(snap['apps']['currentBundle'], 'com.vlc.ios')
            self.assertEqual([e['name'] for e in snap['apps']['entries']], ['Tema.mp3'])

    def test_player_toggle_uses_is_playing_property(self):
        from unittest.mock import patch
        _, snap = self._get('/api/state')
        qid = snap['queue']['tracks'][0]['id']
        with patch.object(self.engine.player, 'play') as mock_play, \
             patch.object(self.engine.player, 'stop') as mock_stop:
            status, res = self._post('/api/player/toggle', {'source': 'queue', 'trackId': qid})
            self.assertEqual(status, 200)
            self.assertTrue(res['playing'])
            mock_play.assert_called_once()
            mock_stop.assert_called_once()

    def test_refresh_library_excludes_non_local_and_missing_usb_tracks(self):
        from unittest.mock import patch
        import time
        fake_tracks = [
            {'id': '1', 'title': 'Local', 'artist': 'A', 'album': 'B', 'duration': 180, 'is_local': True, 'usb_exists': True, 'afc_path': 'iTunes_Control/Music/F00/L.m4a'},
            {'id': '2', 'title': 'Cloud', 'artist': 'A', 'album': 'B', 'duration': 180, 'is_local': False, 'usb_exists': False, 'afc_path': ''},
            {'id': '3', 'title': 'Purged', 'artist': 'A', 'album': 'B', 'duration': 180, 'is_local': True, 'usb_exists': False, 'afc_path': 'iTunes_Control/Music/F00/P.m4a'},
        ]
        with patch('importios.bridge_server.read_phone_library', return_value=fake_tracks), \
             patch.object(self.engine, '_start_remote_artwork_loader'):
            self.engine.refresh_library()
            for _ in range(30):
                if not self.engine.library_loading:
                    break
                time.sleep(0.05)
        self.assertEqual([t['id'] for t in self.engine.library_tracks], ['1'])

    def test_app_files_operation_reports_progress(self):
        from unittest.mock import patch
        seen_progress = []

        def fake_run_app(action, bundle_id=None, relative='', payload=None, progress=None):
            if action == 'upload':
                self.assertIsNotNone(progress)
                progress(45, 100, 'Copiando 1 de 2: demo.mp3')
                seen_progress.append(dict(self.engine.app_progress))
                return {'uploaded': 1, 'entries': []}
            return {'entries': []}

        orig_token = self.engine.connection_token
        self.engine.connection_token = 'real-device-token'
        try:
            with patch('importios.bridge_server.run_app_action', side_effect=fake_run_app):
                res = self.engine.run_app_files_operation('upload', 'com.vlc.ios', '', {'localPaths': ['/tmp/demo.mp3']})
            self.assertTrue(res['ok'])
            self.assertEqual(seen_progress[0]['value'], 45)
            self.assertEqual(seen_progress[0]['label'], 'Copiando 1 de 2: demo.mp3')
            self.assertFalse(self.engine.app_busy)
        finally:
            self.engine.connection_token = orig_token

    def test_refresh_library_preserves_session_device_token(self):
        from unittest.mock import patch
        import time
        session_tok = 'a' * 64
        orig_conn_tok = self.engine.connection_token
        self.engine.connection_token = 'b' * 64

        def fake_read(diagnostics=None, device_info=None):
            if device_info is not None:
                device_info['name'] = 'iPhone'
                device_info['_device_token'] = session_tok
            return []

        try:
            with patch('importios.bridge_server.read_phone_library', side_effect=fake_read), \
                 patch.object(self.engine, '_start_remote_artwork_loader'):
                self.engine.refresh_library()
                for _ in range(30):
                    if not self.engine.library_loading:
                        break
                    time.sleep(0.05)
            self.assertEqual(self.engine.device_details.get('_device_token'), session_tok)
        finally:
            self.engine.connection_token = orig_conn_tok

    def test_stage_music_reads_staged_key_and_queues_files(self):
        from unittest.mock import patch
        orig_token = self.engine.connection_token
        self.engine.connection_token = 'real-device-token'
        try:
            with patch('importios.bridge_server.run_app_action', return_value={'staged': ['/tmp/track1.m4a'], 'skipped_non_audio': 0, 'skipped_convertible': 0, 'cancelled': False}), \
                 patch.object(self.engine, 'add_local_paths_to_queue') as mock_queue:
                res = self.engine.run_app_files_operation('stage_music', 'com.vlc.ios', '', {'paths': ['track1.m4a']})
            self.assertEqual(res, {'staged': 1})
            mock_queue.assert_called_once_with(['/tmp/track1.m4a'])
        finally:
            self.engine.connection_token = orig_token


if __name__ == '__main__':
    unittest.main()

"""Offline tests. Isolate all writes from user configuration and production events."""
import io
import json
from unittest.mock import patch
import agent_hook
from work_time import WorkTime, clock_text
from dsh_setup import PLUGIN, update_dsh
import os
from pathlib import Path
import tempfile
import time
import unittest

from agent_hook import decode
from agent_panel import configure, CLIENTS, update_config
from agent_sync import LocalSessions, merge
from feeds import _hook_activity, Activity, ACTIVE, atomic_json


class TestSync(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.now = time.time()
        self.logs = LocalSessions([])

    def put(self, file, state, age=0):
        at = self.now - age
        atomic_json(file, dict(state=state, at=at, started=at, last_active=at))
        os.utime(file, (at, at))

    def current(self):
        return merge(_hook_activity(self.now, self.root), self.now, Activity,
                     ACTIVE, self.root, self.logs)

    def test_hook_stdin(self):
        for name, event, expected in [
                ('codex', 'UserPromptSubmit', 'thinking'),
                ('claude', 'PermissionRequest', 'waiting'),
                ('cursor', 'preToolUse', 'working'),
                ('gemini', 'AfterAgent', 'done'),
                ('copilot', 'agentStop', 'done')]:
            data = dict(sessionId='test', prompt='不要记录这段文字')
            if name == 'codex':
                data['hook_event_name'] = event
            raw = json.dumps(data, ensure_ascii=False).encode('utf-8-sig')
            with patch('agent_hook.agent_event') as save, \
                    patch('agent_hook.sys.stdin', io.TextIOWrapper(io.BytesIO(raw))), \
                    patch('agent_hook.sys.stdout', io.StringIO()) as output:
                agent_hook.main([] if name == 'codex' else ['--source', name, event])
                save.assert_called_once()
                self.assertEqual(save.call_args.args[1], expected)
                self.assertNotIn(data['prompt'], str(save.call_args))
                self.assertEqual(output.getvalue().strip(), '' if name == 'codex' else '{}')

    def test_sessions_opt_in_only(self):
        for value in (None, '', '0', 'true', 'yes', '1'):
            with patch('agent_sync.os.getenv', return_value=value):
                reader = LocalSessions([])
            with patch.object(reader, 'folders', return_value=[]) as scan:
                self.assertEqual(list(reader.recent(self.now)), [])
                self.assertEqual(scan.called, value == '1')

    def test_new_session_during_completion(self):
        self.put(self.root / 'finished.json', 'done', 6)
        path = self.root / 'rollout-started.jsonl'
        path.write_bytes(b'{"type":"event_msg","payload":{"type":"task_started"}}\n')
        os.utime(path, (self.now-2, self.now-2))
        self.logs = LocalSessions([('codex', self.root)], enabled=True)
        self.assertEqual(self.current().state, 'thinking')

    def make_profile(self, contents=b'[]\r\n'):
        profile = self.root / '测试 profile'
        profile.mkdir()
        (profile / 'package.json').write_text('{"dsh":{"profile":{"bundles":[]}}}', encoding='utf-8')
        (profile / 'cordis.patch.yml').write_bytes(contents)
        return profile

    def test_dsh_install_remove(self):
        raw = b'\xef\xbb\xbf# user config\r\n- insert:\r\n    - id: existing\r\n      name: other'
        profile = self.make_profile(raw)
        target = profile / 'cordis.patch.yml'
        for _ in range(2):
            update_dsh(profile, self.root / 'events')
        patch_text = target.read_text(encoding='utf-8-sig')
        self.assertEqual(patch_text.count('id: xuner-status'), 1)
        self.assertIn('id: existing', patch_text)
        self.assertEqual(len(list(profile.glob('*.bak'))), 1)
        plugin = next(profile.glob('xuner-status-*/index.mjs'))
        self.assertIn(json.dumps(plugin.resolve().as_posix(), ensure_ascii=False), patch_text)
        self.assertEqual(plugin.read_bytes(), (PLUGIN / 'index.mjs').read_bytes())
        update_dsh(profile, self.root / 'events', remove=True)
        self.assertEqual(target.read_bytes(), raw)

    def test_dsh_empty_list(self):
        profile = self.make_profile()
        target = profile / 'cordis.patch.yml'
        update_dsh(profile, self.root / 'events')
        self.assertNotIn(b'[]', target.read_bytes())
        update_dsh(profile, self.root / 'events', True)
        self.assertEqual(target.read_bytes(), b'[]\r\n')

    def test_dsh_protect_config(self):
        profile = self.make_profile(b'other: true\n')
        target = profile / 'cordis.patch.yml'
        with self.assertRaises(ValueError):
            update_dsh(profile, self.root / 'events')
        self.assertEqual(target.read_bytes(), b'other: true\n')
        target.write_bytes(b'[]\n')
        update_dsh(profile, self.root / 'events')
        changed = target.read_bytes().replace(b'eventsDir:', b'customDir:')
        target.write_bytes(changed)
        with self.assertRaises(ValueError):
            update_dsh(profile, self.root / 'events', True)
        self.assertEqual(target.read_bytes(), changed)

    def test_dsh_timeout_and_end(self):
        path = self.root / 'events' / 'dsh-abc123.json'
        self.put(path, 'waiting', 40)
        self.assertEqual(self.current().state, 'waiting')
        self.assertEqual(self.current().session, 'dsh-abc123')
        self.now += 65
        self.assertEqual(self.current().state, 'idle')
        self.put(path, 'done', 1)
        self.assertEqual(self.current().state, 'done')
        self.now += 9
        self.assertEqual(self.current().state, 'idle')

    def test_integrations(self):
        for client, (_, _, events) in CLIENTS.items():
            for event in events.split():
                with self.subTest(client=client, event=event):
                    self.assertIsNotNone(decode({}, client, event))

    def test_different_sessions(self):
        a = decode({'session_id':'one', 'hook_event_name':'UserPromptSubmit'})
        b = decode({'sessionId':'one'}, 'copilot', 'preToolUse')
        self.assertNotEqual(a[0], b[0])
        self.assertEqual(a[1:], ('thinking', True))
        self.assertEqual(b[1], 'working')
        self.assertEqual(decode({'session_id':'one'}, 'codex', 'Stop')[0], a[0])

    def test_error_and_permission(self):
        self.assertEqual(decode({}, 'claude', 'PermissionRequest')[1], 'waiting')
        self.assertEqual(decode({'status':'error'}, 'cursor', 'stop')[1], 'error')
        self.assertIsNone(decode({}, 'unknown', 'unknown'))

    def test_config(self):
        for name, (_, _, events) in CLIENTS.items():
            key = events.split()[0]
            other = {'command':'unrelated'}
            doc = {'hooks': {key:[other]}, 'unrelated': 42}
            configure(doc, name)
            configure(doc, name)
            self.assertEqual(len(doc['hooks'][key]), 2)
            configure(doc, name, True)
            self.assertEqual(doc['hooks'], {key:[other]})
            self.assertEqual(doc['unrelated'], 42)

    def test_invalid_config(self):
        with self.assertRaises(ValueError):
            configure({'hooks':[]}, 'gemini')

    def test_config_round_trip(self):
        for client in CLIENTS:
            file = self.root / client / 'config.json'
            atomic_json(file, {'other': True})
            with patch('agent_panel.target', return_value=file):
                update_config(client, False)
                update_config(client, False)
                doc = json.loads(file.read_bytes())
                self.assertEqual(set(doc['hooks']), set(CLIENTS[client][2].split()))
                self.assertEqual(len(list(file.parent.glob('*.bak'))), 1)
                update_config(client, True)
                doc = json.loads(file.read_bytes())
                self.assertTrue(doc['other'])
                self.assertEqual(doc['hooks'], {})

    def test_empty(self):
        self.assertEqual(self.current().state, 'idle')

    def test_clock_across_events_and_idle(self):
        path = self.root / 'last_work.json'
        clock = WorkTime(path)
        self.assertEqual(clock.update(Activity(), 50), 0)
        for now, state in ((100, 'thinking'), (106, 'working'), (115, 'waiting'),
                           (136, 'working'), (188, 'done')):
            self.assertEqual(clock.update(Activity(state, now, now, 'A', now), now), now - 100)
        self.assertEqual(clock.update(Activity(), 200), 88)
        self.assertEqual(WorkTime(path).seconds, 88)
        self.assertEqual(clock.update(Activity('thinking', 201, 201, 'A', 201), 201), 0)
        self.assertEqual(clock.update(Activity('error', 205, 201, 'A', 205), 209), 4)
        self.assertEqual(clock.update(Activity(), 215), 4)

    def test_clock_switch_and_format(self):
        clock = WorkTime()
        self.assertEqual(clock.update(Activity('working', 150, 100, 'A', 150), 151), 51)
        self.assertEqual(clock.update(Activity('thinking', 153, 153, 'B', 153), 155), 2)
        self.assertEqual(clock.update(Activity('working', 157, 157, 'A', 157), 158), 58)
        self.assertEqual(clock_text(3690), '01:01:30')
        self.assertEqual(clock_text(59), '00:00:59')
        self.assertEqual(clock_text(360000), '100:00:00')

    def test_display_source(self):
        from agent_panel import activity_source, TEST_SESSION
        from agent_sync import signature
        from feeds import event_id
        def active(session):
            return Activity('working', self.now, self.now, session)

        self.assertEqual(activity_source(Activity()), '')
        test = event_id(signature('selftest', TEST_SESSION))
        self.assertEqual(activity_source(active(test)), '测试显示')
        self.assertEqual(activity_source(active('dsh-fixture')), 'DeepSeek Harness')
        with patch('agent_panel.project_events', return_value=[('working', self.now, 'project')]):
            self.assertEqual(activity_source(active('project')), '项目上报')
            self.assertEqual(activity_source(active(event_id(signature('codex', 'test')))), '本机钩子')

    def test_local_time_link(self):
        from datetime import datetime
        from unittest.mock import Mock
        from choreography import Appearance
        import device
        self.assertEqual(device.local_millis(datetime(2026, 1, 1)), 0)
        last = datetime(2026, 1, 1, 23, 59, 59, 999999)
        self.assertEqual(device.local_millis(last), 86399999)
        for supported in (True, False):
            port, stop = Mock(), Mock()
            port.in_waiting = 256
            port.read.return_value = (b'XUNER4 1 1 0 00000000 0 0 0 3 0\nXUNER_CLOCK\n' +
                                      (b'XUNER_TIME\n' if supported else b''))
            ticks = list(range(100, 131, 2))
            stop.is_set.side_effect = [False] * len(ticks) + [True]
            view = (Appearance('idle', 'idle1', False, 1), None, 3, 0, 195)
            with patch('device.datetime') as dt, patch('device.time.monotonic', side_effect=[100] + ticks):
                dt.now.return_value = last
                device.session(port, lambda: view, lambda _: None, stop, lambda: None)
            writes = [c.args[0] for c in port.write.call_args_list]
            self.assertEqual(writes.count(device.packet(8, (86399999).to_bytes(4, 'little'))), 2 if supported else 0)
            self.assertEqual(writes.count(device.packet(6, (195).to_bytes(4, 'little'))), 1)

    def test_clock_link(self):
        import device
        for supported in (True, False):
            from types import SimpleNamespace
            from unittest.mock import Mock
            serial = Mock()
            serial.in_waiting = 256
            serial.port = 'test'
            serial.read.return_value = ((b'XUNER_CLOCK\n' if supported else b'') +
                                        b'XUNER4 500 1 0 00000000 0 0 0 3 0\n')
            stop = Mock()
            stop.is_set.side_effect = [False, False, True]
            appearance = SimpleNamespace(state='idle', clip=device.CLIPS[0], once=False, token=1)
            device.session(serial, lambda: (appearance, None, 3, 0, 3661), lambda _: None,
                           stop, lambda: None)
            writes = [call.args[0] for call in serial.write.call_args_list]
            self.assertIn(device.packet(4, bytes((0,0,0,1,0,0,0))), writes)
            self.assertEqual(writes.count(device.packet(6, bytes((77,14,0,0)))), int(supported))

    def test_concurrent(self):
        self.put(self.root / 'events' / 'cli.json', 'working', 3)
        self.put(self.root / 'editor.json', 'done', 1)
        self.assertEqual(self.current().state, 'working')
        self.put(self.root / 'editor.json', 'waiting', 1)
        self.assertEqual(self.current().state, 'waiting')

    def test_expired(self):
        self.put(self.root / 'editor.json', 'working', 302)
        self.put(self.root / 'events' / 'cli.json', 'working', 1900)
        self.assertEqual(self.current().state, 'idle')

    def test_bad_input(self):
        (self.root / 'broken.json').write_bytes(b'{"state":')
        self.put(self.root / 'good.json', 'done', 1)
        self.assertEqual(self.current().state, 'done')
        self.now += 9
        self.assertEqual(self.current().state, 'idle')

    def test_local_fallback(self):
        path = self.root / 'rollout-local.jsonl'
        path.write_bytes(b'{"type":"event_msg","payload":{"type":"task_started"}}\n{\n')
        os.utime(path, (self.now-1, self.now-1))
        self.logs = LocalSessions([('codex', self.root)], enabled=True)
        self.assertEqual(self.current().state, 'thinking')
        self.now += 95
        self.assertEqual(self.current().state, 'idle')

    def test_claude_local(self):
        path = self.root / 'active.jsonl'
        path.write_bytes(b'{"type":"assistant","message":{"stop_reason":"end_turn"}}\n')
        self.assertEqual(LocalSessions.tail(path, 'claude'), 'done')


if __name__ == '__main__':
    unittest.main()

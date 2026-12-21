import unittest
from unittest.mock import Mock, patch
from types import SimpleNamespace

from app import server


class OutputCleanupTests(unittest.TestCase):
    def test_held_keyboard_and_mouse_are_released_on_shutdown(self):
        from evdev import ecodes
        keyboard,mouse=Mock(),Mock()
        mouse.device=None
        settings={'keyboard':{'enabled':True,'bindings':{'trigger':['KEY_A']}},
                  'air_mouse':{'enabled':True,'mouse_buttons':{'trigger':'BTN_LEFT'}}}
        snapshot={'packet':{'buttons':['trigger'],'imu':[]}}
        with patch.multiple(server, keyboard_device=None, gyro_device=None,
                            keyboard_active_keys=set(), keyboard_toggled_keys=set(),
                            keyboard_previous_buttons=set(), keyboard_suspended=False,
                            gyro_active_buttons=set()), \
             patch.object(server, 'read_json', return_value=settings), \
             patch.object(server, 'read_cached_json', side_effect=lambda path, default: settings if path == server.SETTINGS else {}), \
             patch('evdev.UInput', side_effect=[keyboard,mouse]):
            try:
                server._keyboard_output_update(snapshot)
                server._gyro_output_update(snapshot)
                server._gyro_output_update(snapshot)
                keyboard.write.assert_any_call(ecodes.EV_KEY,ecodes.KEY_A,1)
                mouse.write.assert_any_call(ecodes.EV_KEY,ecodes.BTN_LEFT,1)
                server.release_virtual_inputs()
                keyboard.write.assert_any_call(ecodes.EV_KEY,ecodes.KEY_A,0)
                mouse.write.assert_any_call(ecodes.EV_KEY,ecodes.BTN_LEFT,0)
                keyboard.close.assert_called_once()
                mouse.close.assert_called_once()
            finally:
                server.release_virtual_inputs()

    def test_reader_disconnect_releases_outputs(self):
        stopped = server.threading.Event()
        def fail_connection(*args, **kwargs):
            stopped.set()
            raise OSError('stream closed')
        with patch.object(server, 'reader_stop', stopped), \
             patch.object(server.urllib.request, 'urlopen', side_effect=fail_connection), \
             patch.object(server, 'release_virtual_inputs') as release:
            server._upstream_reader()
        self.assertTrue(release.called)

    def test_release_closes_both_devices_and_clears_state(self):
        from evdev import ecodes
        keyboard, mouse = Mock(), Mock()
        with patch.multiple(server, keyboard_device=keyboard, gyro_device=mouse,
                            keyboard_active_keys={'KEY_A'}, keyboard_toggled_keys={'KEY_B'},
                            gyro_active_buttons={'BTN_LEFT'}):
            server.release_virtual_inputs()
            keyboard.write.assert_any_call(ecodes.EV_KEY, ecodes.KEY_A, 0)
            keyboard.write.assert_any_call(ecodes.EV_KEY, ecodes.KEY_B, 0)
            mouse.write.assert_called_once_with(ecodes.EV_KEY, ecodes.BTN_LEFT, 0)
            keyboard.close.assert_called_once()
            mouse.close.assert_called_once()
            self.assertFalse(server.keyboard_active_keys)
            self.assertFalse(server.gyro_active_buttons)

    def test_mouse_cleanup_runs_when_keyboard_write_fails(self):
        keyboard, mouse = Mock(), Mock()
        keyboard.write.side_effect = OSError('device gone')
        with patch.multiple(server, keyboard_device=keyboard, gyro_device=mouse,
                            keyboard_active_keys={'KEY_A'}, keyboard_toggled_keys=set(),
                            gyro_active_buttons={'BTN_LEFT'}):
            server.release_virtual_inputs()
            keyboard.close.assert_called_once()
            mouse.close.assert_called_once()


class LifecycleTests(unittest.TestCase):
    def test_startup_failure_reports_current_supervisor_output(self):
        import sys
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as directory, \
             patch.multiple(server, daemon_owner='none', daemon_process=None, daemon_unit=None,
                            DAEMON_LOG=Path(directory)/'daemon.log'), \
             patch.object(server,'existing_service_active',return_value=False), \
             patch.object(server,'daemon_status_available',return_value=False), \
             patch.object(server,'daemon_lock_held',return_value=False), \
             patch.object(server,'run',return_value={'ok':False}), \
             patch.object(server,'daemon_target',return_value=(
                 [sys.executable,'-c',"import sys; print('simulated failure',flush=True); sys.exit(7)"],None)):
            result=server.control_daemon('start')
            self.assertFalse(result['ok'])
            self.assertIn('status 7',result['stderr'])
            self.assertIn('simulated failure',result['stderr'])
            self.assertEqual(server.supervision['state'],'failed')

    def test_failed_systemd_launch_falls_back_to_local_supervisor(self):
        import tempfile
        from pathlib import Path
        first,second=Mock(pid=123),Mock(pid=456)
        first.poll.return_value=1
        second.poll.return_value=None
        with tempfile.TemporaryDirectory() as directory, \
             patch.multiple(server,daemon_owner='none',daemon_process=None,daemon_unit=None,
                            DAEMON_LOG=Path(directory)/'daemon.log'), \
             patch.object(server,'existing_service_active',return_value=False), \
             patch.object(server,'daemon_status_available',return_value=False), \
             patch.object(server,'daemon_lock_held',return_value=False), \
             patch.object(server,'daemon_target',return_value=(['fake'],None)), \
             patch.object(server,'run',return_value={'ok':True}), \
             patch.object(server.shutil,'which',return_value='/usr/bin/systemd-run'), \
             patch.object(server.subprocess,'Popen',side_effect=[first,second]) as spawn, \
             patch.object(server,'wait_for_daemon_ready',side_effect=[False,True]):
            self.assertTrue(server.start_daemon()['ok'])
            self.assertEqual(spawn.call_count,2)
            self.assertIsNone(server.daemon_unit)

    def test_status_reports_ownership_and_recovery(self):
        health=dict(server.supervision,state='recovering',restart_attempts=2,
                    next_retry=15,last_error='Process exited')
        with patch.multiple(server,daemon_owner='dashboard',supervision=health), \
             patch.object(server.time,'monotonic',return_value=10), \
             patch.object(server.urllib.request,'urlopen',side_effect=OSError('offline')):
            result=server.status()
        self.assertEqual(result['owner'],'dashboard')
        self.assertEqual(result['supervision']['retry_in_seconds'],5)
        self.assertFalse(result['daemon_reachable'])

    def test_dashboard_shutdown_releases_outputs_before_stopping(self):
        events=[]
        listener=Mock()
        stop=server.threading.Event()
        listener.server_close.side_effect=lambda: events.append('close')
        with patch.object(server,'reader_stop',stop), \
             patch.object(server,'release_virtual_inputs',side_effect=lambda: events.append('release')), \
             patch.object(server,'stop_daemon',side_effect=lambda: events.append('stop') or {'ok':True}):
            self.assertTrue(server.shutdown_dashboard(listener)['ok'])
        self.assertTrue(stop.is_set())
        self.assertEqual(events,['release','stop','close'])

    def test_instance_lock_blocks_duplicate_start_detection(self):
        import fcntl
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as home, patch.dict('os.environ', {'HOME':home}):
            path=Path(home)/'.cache'/'vrcontroller'/'daemon.lock'
            path.parent.mkdir(parents=True)
            with path.open('w') as lock:
                fcntl.flock(lock.fileno(),fcntl.LOCK_EX)
                self.assertTrue(server.daemon_lock_held())
            self.assertFalse(server.daemon_lock_held())

    def test_supervisor_cleans_up_after_parent_crash(self):
        import os
        import signal
        import subprocess
        import sys
        import tempfile
        import time
        from pathlib import Path
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            child_code = (
                "import signal,time,pathlib,sys; "
                "p=pathlib.Path(sys.argv[1]); "
                "signal.signal(signal.SIGTERM,lambda *_: (p.joinpath('released').touch(),sys.exit(0))); "
                "p.joinpath('ready').touch(); "
                "time.sleep(30)"
            )
            parent_code = """
import os, subprocess, sys, time
from pathlib import Path
root=Path(sys.argv[1])
p=subprocess.Popen([sys.executable,sys.argv[2],sys.executable,'-c',sys.argv[3],str(root)],
                   stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                   start_new_session=True)
(root/'pid').write_text(str(p.pid))
for _ in range(100):
    if (root/'ready').exists(): break
    time.sleep(.05)
os._exit(0)
"""
            subprocess.run([sys.executable,'-c',parent_code,str(root),
                            str(server.ROOT/'app'/'daemon_supervisor.py'),child_code],
                           check=True,timeout=8)
            for _ in range(100):
                if (root/'released').exists(): break
                time.sleep(.05)
            if not (root/'released').exists():
                try: os.killpg(int((root/'pid').read_text()),signal.SIGTERM)
                except ProcessLookupError: pass
            self.assertTrue((root/'released').exists())

    def test_external_reuse_and_shutdown_never_stop_it(self):
        with patch.multiple(server, daemon_owner='none', daemon_process=None, daemon_unit=None), \
             patch.object(server, 'existing_service_active', return_value=False), \
             patch.object(server, 'daemon_status_available', return_value=True), \
             patch.object(server, 'run') as run, patch.object(server.subprocess, 'Popen') as spawn:
            self.assertTrue(server.start_daemon()['ok'])
            self.assertEqual(server.daemon_owner, 'external')
            self.assertFalse(server.stop_daemon()['ok'])
            run.assert_not_called()
            spawn.assert_not_called()

    def test_existing_service_is_never_adopted(self):
        with patch.multiple(server, daemon_owner='none', daemon_process=None, daemon_unit=None), \
             patch.object(server, 'existing_service_active', return_value=True), \
             patch.object(server, 'daemon_status_available', return_value=False), \
             patch.object(server, 'run') as run, patch.object(server.subprocess, 'Popen') as spawn:
            server.start_daemon()
            self.assertEqual(server.daemon_owner, 'external-service')
            server.stop_daemon()
            run.assert_not_called()
            spawn.assert_not_called()

    def test_locked_starting_daemon_is_reused(self):
        with patch.multiple(server, daemon_owner='none', daemon_process=None, daemon_unit=None), \
             patch.object(server, 'existing_service_active', return_value=False), \
             patch.object(server, 'daemon_status_available', return_value=False), \
             patch.object(server, 'daemon_lock_held', return_value=True), \
             patch.object(server.subprocess, 'Popen') as spawn:
            server.start_daemon()
            self.assertEqual(server.daemon_owner, 'external')
            spawn.assert_not_called()

    def test_concurrent_start_spawns_once(self):
        from concurrent.futures import ThreadPoolExecutor
        process = Mock(pid=12345)
        process.poll.return_value = None
        with patch.multiple(server, daemon_owner='none', daemon_process=None, daemon_unit=None), \
             patch.object(server, 'existing_service_active', return_value=False), \
             patch.object(server, 'daemon_status_available', return_value=False), \
             patch.object(server, 'daemon_lock_held', return_value=False), \
             patch.object(server, 'daemon_target', return_value=(['fake'], None)), \
             patch.object(server, 'wait_for_daemon_ready', return_value=True), \
             patch.object(server, 'run', return_value={'ok':False}), \
             patch.object(server.subprocess, 'Popen', return_value=process) as spawn, \
             patch.object(server.time, 'sleep'):
            with ThreadPoolExecutor(max_workers=8) as pool:
                results=list(pool.map(lambda _: server.start_daemon(), range(16)))
            self.assertTrue(all(r['ok'] for r in results))
            spawn.assert_called_once()

    def test_transient_service_has_unique_owned_unit(self):
        import subprocess
        process=Mock(pid=12345)
        process.poll.return_value=None
        process.wait.side_effect=[subprocess.TimeoutExpired('supervisor',7),0]
        with patch.multiple(server, daemon_owner='none', daemon_process=None, daemon_unit=None), \
             patch.object(server, 'existing_service_active', return_value=False), \
             patch.object(server, 'daemon_status_available', return_value=False), \
             patch.object(server, 'daemon_lock_held', return_value=False), \
             patch.object(server, 'daemon_target', return_value=(['fake'], None)), \
             patch.object(server, 'wait_for_daemon_ready', return_value=True), \
             patch.object(server, 'run', return_value={'ok':True}) as run, \
             patch.object(server.shutil, 'which', return_value='/usr/bin/systemd-run'), \
             patch.object(server.subprocess, 'Popen', return_value=process) as spawn, \
             patch.object(server.time, 'sleep'):
            server.start_daemon()
            unit=server.daemon_unit
            self.assertTrue(unit.startswith('gearvr-dashboard-'))
            self.assertIn('--unit='+unit, spawn.call_args.args[0])
            server.stop_daemon()
            self.assertEqual(run.call_args.args[0], ['systemctl','--user','stop',unit])

    def test_temporary_status_failure_recovers_without_external_restart(self):
        health=dict(server.supervision)
        with patch.multiple(server, daemon_owner='external', supervision=health), \
             patch.object(server, 'daemon_status_available', side_effect=[False,False,True]), \
             patch.object(server, 'start_daemon') as start, patch.object(server, 'stop_daemon') as stop:
            server.supervise_daemon_once(1)
            self.assertEqual(health['state'],'checking')
            server.supervise_daemon_once(2)
            server.supervise_daemon_once(3)
            self.assertEqual(health['state'],'running')
            start.assert_not_called()
            stop.assert_not_called()

    def test_owned_crash_retries_and_recovers(self):
        health=dict(server.supervision, state='running', restart_attempts=0)
        process=Mock()
        process.poll.return_value=1
        def stopped():
            server.daemon_owner='none'
            return {'ok':True}
        def started():
            server.daemon_owner='dashboard'
            process.poll.return_value=None
            return {'ok':True}
        with patch.multiple(server, daemon_owner='dashboard', daemon_process=process, supervision=health), \
             patch.object(server, 'stop_daemon', side_effect=stopped), \
             patch.object(server, 'start_daemon', side_effect=started), \
             patch.object(server, 'release_virtual_inputs') as release:
            server.supervise_daemon_once(10)
            self.assertEqual(health['state'],'recovering')
            release.assert_called_once()
            server.supervise_daemon_once(11)
            server.supervise_daemon_once(12)
            self.assertEqual(health['state'],'running')
            self.assertEqual(health['restart_attempts'],1)

    def test_failed_restarts_are_bounded(self):
        health=dict(server.supervision, state='recovering', next_retry=0, restart_attempts=0)
        with patch.multiple(server, daemon_owner='none', supervision=health), \
             patch.object(server, 'start_daemon', return_value={'ok':False,'stderr':'failed'}) as start:
            for now in (0,2,6,20):
                server.supervise_daemon_once(now)
            self.assertEqual(start.call_count,3)
            self.assertEqual(health['state'],'failed')

    def test_start_failure_is_reported(self):
        with patch.multiple(server, daemon_owner='none', daemon_process=None, daemon_unit=None), \
             patch.object(server, 'existing_service_active', return_value=False), \
             patch.object(server, 'daemon_status_available', return_value=False), \
             patch.object(server, 'daemon_lock_held', return_value=False), \
             patch.object(server, 'daemon_target', return_value=(None, None)):
            self.assertFalse(server.start_daemon()['ok'])


class StartupTests(unittest.IsolatedAsyncioTestCase):
    async def test_status_available_before_controller_lookup(self):
        from daemon.vrcontroller import __main__ as entry
        events = []
        listener = Mock()
        async def closed():
            events.append('closed')
        listener.wait_closed = closed
        async def start():
            events.append('listening')
            return listener
        async def controller(args, cfg, status):
            self.assertEqual(status.snapshot()['state'], 'waiting for controller')
            events.append('lookup')
            return 0
        with patch.object(entry, 'StatusServer') as status_server, \
             patch.object(entry, 'run_controller', side_effect=controller):
            status_server.return_value.start = start
            self.assertEqual(await entry.run(SimpleNamespace(status_port=8765), None), 0)
        self.assertEqual(events, ['listening', 'lookup', 'closed'])

    async def test_status_bind_failure_aborts_startup(self):
        from daemon.vrcontroller import __main__ as entry
        async def fail():
            raise OSError('port busy')
        with patch.object(entry, 'StatusServer') as status_server, \
             patch.object(entry, 'run_controller') as controller:
            status_server.return_value.start = fail
            self.assertEqual(await entry.run(SimpleNamespace(status_port=8765), None), 1)
            controller.assert_not_called()

#!/usr/bin/env python3
"""Gear VR Control Center — local UI and Linux integration."""
from __future__ import annotations
import json, math, os, re, shutil, subprocess, sys, threading, time, urllib.request, urllib.error
import fcntl, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

try:
 from .input_state import keyboard_should_remain_suspended
 from .validation import finite_median
except ImportError:  # direct `python app/server.py` launch mode
 from input_state import keyboard_should_remain_suspended
 from validation import finite_median

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / 'web'
CFG = Path.home()/'.config'/'gearvr-control-center'
VR_CFG = Path.home()/'.config'/'vrcontroller'
CFG.mkdir(parents=True, exist_ok=True)
SETTINGS = CFG/'settings.json'
PROFILES = CFG/'profiles.json'
CALIBRATION = CFG/'calibration.json'
CONFIG_TOML = VR_CFG/'config.toml'
lock = threading.Lock()
scan_cache = {'items': [], 'updated': 0, 'scanning': False}
daemon_lock = threading.RLock()
daemon_process = None
daemon_owner = "none"  # none, dashboard, external, external-service
daemon_unit = None
supervision = {'state':'starting','restart_attempts':0,'last_error':None,
               'next_retry':None,'healthy_since':None}
MAX_DAEMON_RESTARTS = 3
DAEMON_LOG = CFG/'vrcontroller.log'

# Read the upstream daemon's existing SSE stream. Never open a second BLE connection.
upstream_lock = threading.RLock()
upstream_cache = {'state':'waiting','address':None,'battery':None,'rate':0,'packet':None,'events':[],'config':{}}
upstream_history = []
upstream_started = False
upstream_last_seen = 0.0
upstream_connected_at = None
upstream_packet_count = 0
upstream_last_raw = None
output_lock = threading.RLock()
reader_stop = threading.Event()
TELEMETRY_TIMEOUT = 5.0
gyro_output_lock = threading.Lock()
gyro_output = {'active':False,'available':None,'error':None,'device':None}
gyro_device = None
gyro_last_timestamp = None
gyro_smooth = [0.0, 0.0]
gyro_remainder = [0.0, 0.0]
gyro_previous_buttons = set()
gyro_active_buttons = set()

# Optional virtual keyboard output. It consumes the existing daemon stream only.
keyboard_lock = threading.Lock()
keyboard_device = None
keyboard_active_keys = set()
keyboard_previous_buttons = set()
keyboard_down_at = {}
keyboard_last_tap = {}
keyboard_long_fired = set()
keyboard_toggled_keys = set()
keyboard_last_repeat = {}
keyboard_suspended = False
KEYBOARD_BUTTONS = ('trigger','click','home','back','vol_up','vol_down')
KEYBOARD_ALLOWED = {
 'KEY_A','KEY_B','KEY_C','KEY_D','KEY_E','KEY_F','KEY_G','KEY_H','KEY_I','KEY_J',
 'KEY_K','KEY_L','KEY_M','KEY_N','KEY_O','KEY_P','KEY_Q','KEY_R','KEY_S','KEY_T',
 'KEY_U','KEY_V','KEY_W','KEY_X','KEY_Y','KEY_Z',
 'KEY_0','KEY_1','KEY_2','KEY_3','KEY_4','KEY_5','KEY_6','KEY_7','KEY_8','KEY_9',
 'KEY_SPACE','KEY_ENTER','KEY_ESC','KEY_TAB','KEY_BACKSPACE','KEY_DELETE','KEY_MINUS','KEY_EQUAL','KEY_LEFTBRACE','KEY_RIGHTBRACE','KEY_BACKSLASH','KEY_SEMICOLON','KEY_APOSTROPHE','KEY_GRAVE','KEY_COMMA','KEY_DOT','KEY_SLASH',
 'KEY_UP','KEY_DOWN','KEY_LEFT','KEY_RIGHT','KEY_HOME','KEY_END','KEY_PAGEUP','KEY_PAGEDOWN',
 'KEY_LEFTCTRL','KEY_RIGHTCTRL','KEY_LEFTALT','KEY_RIGHTALT','KEY_LEFTSHIFT','KEY_RIGHTSHIFT',
 'KEY_LEFTMETA','KEY_RIGHTMETA','KEY_F1','KEY_F2','KEY_F3','KEY_F4','KEY_F5','KEY_F6',
 'KEY_F7','KEY_F8','KEY_F9','KEY_F10','KEY_F11','KEY_F12',
 'KEY_VOLUMEUP','KEY_VOLUMEDOWN','KEY_MUTE','KEY_PLAYPAUSE','KEY_NEXTSONG','KEY_PREVIOUSSONG'
}

def _keyboard_output_update(snapshot):
 """Emit allowlisted keyboard actions from physical controller button edges."""
 global keyboard_device, keyboard_active_keys, keyboard_previous_buttons
 global keyboard_down_at, keyboard_last_tap, keyboard_long_fired
 global keyboard_toggled_keys, keyboard_last_repeat, keyboard_suspended
 settings=read_json(SETTINGS,DEFAULTS)
 config=settings.get('keyboard',{})
 now=time.monotonic()
 with keyboard_lock:
  try:
   from evdev import UInput, ecodes
   buttons=(snapshot.get('packet') or {}).get('buttons') or []
   if not isinstance(buttons,list): buttons=[]
   pressed=set(button for button in buttons if button in KEYBOARD_BUTTONS)
   if not config.get('enabled',False):
    if keyboard_device is not None:
     for code in keyboard_active_keys | keyboard_toggled_keys:
      if hasattr(ecodes,code): keyboard_device.write(ecodes.EV_KEY,getattr(ecodes,code),0)
     keyboard_device.syn(); keyboard_device.close()
    keyboard_device=None; keyboard_active_keys=set(); keyboard_previous_buttons=set()
    keyboard_down_at={}; keyboard_last_tap={}; keyboard_long_fired=set()
    keyboard_toggled_keys=set(); keyboard_last_repeat={}
    keyboard_suspended=keyboard_should_remain_suspended(keyboard_suspended,pressed)
    return
   if keyboard_suspended:
    if not pressed: keyboard_suspended=False
    else:
     if keyboard_device is not None:
      for code in keyboard_active_keys | keyboard_toggled_keys:
       if hasattr(ecodes,code): keyboard_device.write(ecodes.EV_KEY,getattr(ecodes,code),0)
      keyboard_device.syn()
     keyboard_active_keys=set(); keyboard_toggled_keys=set()
     keyboard_previous_buttons=pressed
     return
   bindings=config.get('bindings',{})
   behaviors=config.get('behavior',{})
   def keys_for(button):
    combo=bindings.get(button,[])
    if isinstance(combo,str): combo=[part.strip().upper() for part in combo.split('+')]
    if not isinstance(combo,list): return set()
    return {code for code in combo if isinstance(code,str) and code in KEYBOARD_ALLOWED and hasattr(ecodes,code)}
   if keyboard_device is None:
    codes=[getattr(ecodes,name) for name in sorted(KEYBOARD_ALLOWED) if hasattr(ecodes,name)]
    keyboard_device=UInput({ecodes.EV_KEY:codes},name='Gear VR Keyboard')
   tap_events=[]
   repeat_sent=False
   hold_keys=set()
   for button in KEYBOARD_BUTTONS:
    is_down=button in pressed
    was_down=button in keyboard_previous_buttons
    mode=behaviors.get(button,'hold')
    combo=keys_for(button)
    if is_down and not was_down:
     keyboard_down_at[button]=now
     keyboard_long_fired.discard(button)
     if mode=='tap':
      tap_events.append(combo)
     elif mode=='double':
      previous=keyboard_last_tap.get(button,0)
      if now-previous<=0.45 and previous:
       tap_events.append(combo); keyboard_last_tap.pop(button,None)
      else: keyboard_last_tap[button]=now
     elif mode=='toggle':
      keyboard_toggled_keys.symmetric_difference_update(combo)
    if is_down and mode=='long' and button not in keyboard_long_fired and now-keyboard_down_at.get(button,now)>=0.7:
     tap_events.append(combo); keyboard_long_fired.add(button)
    if is_down and mode in ('hold','repeat'):
     hold_keys.update(combo)
     if mode=='repeat':
      for code in combo:
       last=keyboard_last_repeat.get((button,code),0)
       if now-last>=0.45 and now-keyboard_down_at.get(button,now)>=0.45:
        keyboard_device.write(ecodes.EV_KEY,getattr(ecodes,code),2)
        keyboard_last_repeat[(button,code)]=now
        repeat_sent=True
    if was_down and not is_down:
     keyboard_down_at.pop(button,None); keyboard_long_fired.discard(button)
     for key in list(keyboard_last_repeat):
      if key[0]==button: keyboard_last_repeat.pop(key,None)
   wanted=hold_keys | keyboard_toggled_keys
   for code in sorted(keyboard_active_keys-wanted):
    keyboard_device.write(ecodes.EV_KEY,getattr(ecodes,code),0)
   for code in sorted(wanted-keyboard_active_keys):
    keyboard_device.write(ecodes.EV_KEY,getattr(ecodes,code),1)
   if wanted != keyboard_active_keys or repeat_sent: keyboard_device.syn()
   for combo in tap_events:
    tap_keys=sorted(set(combo)-keyboard_active_keys)
    for code in tap_keys: keyboard_device.write(ecodes.EV_KEY,getattr(ecodes,code),1)
    if tap_keys: keyboard_device.syn()
    for code in tap_keys: keyboard_device.write(ecodes.EV_KEY,getattr(ecodes,code),0)
    if tap_keys: keyboard_device.syn()
   keyboard_active_keys=wanted
   keyboard_previous_buttons=pressed
  except Exception as exc:
   if keyboard_device is not None:
    try: keyboard_device.close()
    except Exception: pass
   keyboard_device=None; keyboard_active_keys=set(); keyboard_previous_buttons=set()

def upstream_normalise(snapshot):
 packet = snapshot.get('packet') or {}
 imu = packet.get('imu') or []
 samples = []
 for sample in imu:
  accel = sample.get('accel') or [0,0,0]
  gyro = sample.get('gyro') or [0,0,0]
  samples.append({'accelerometer_raw':dict(zip(('x','y','z'),accel)),
                  'gyroscope_raw':dict(zip(('x','y','z'),gyro))})
 touch = packet.get('touch')
 buttons_list = packet.get('buttons') or []
 button_names = ('trigger','home','back','click','vol_up','vol_down')
 buttons = {name:(name in buttons_list) for name in button_names}
 touchpad = None if touch is None else {'state_raw':1,'x_raw':touch[0],'y_raw':touch[1]}
 return {'samples':samples,'touchpad':touchpad,'buttons':buttons,
         'magnetometer_raw':dict(zip(('x','y','z'),packet.get('mag') or [0,0,0])),
         'packet_size':60,'battery_raw':snapshot.get('battery'),
         'button_mask':sum(bit for name,bit in zip(button_names,(1,2,4,8,16,32)) if buttons[name]),
         'raw':packet.get('raw'),'battery_percent':snapshot.get('battery') if isinstance(snapshot.get('battery'),int) and 0<=snapshot.get('battery')<=100 else None}

def _gyro_output_update(snapshot):
 """Convert fresh, calibrated upstream IMU samples into relative pointer events."""
 global gyro_device, gyro_last_timestamp, gyro_smooth, gyro_remainder, gyro_previous_buttons, gyro_active_buttons
 settings=read_json(SETTINGS,DEFAULTS).get('air_mouse',{})
 enabled=bool(settings.get('enabled',False))
 with gyro_output_lock:
  if not enabled:
   if gyro_device is not None:
    try: gyro_device.close()
    except Exception: pass
    gyro_device=None
   gyro_last_timestamp=None; gyro_smooth=[0.0,0.0]; gyro_remainder=[0.0,0.0]
   gyro_previous_buttons=set(); gyro_active_buttons=set()
   gyro_output.update(active=False,error=None,device=None)
   return
  try:
   if gyro_device is None:
    from evdev import UInput, ecodes
    gyro_device=UInput({ecodes.EV_KEY:[ecodes.BTN_LEFT,ecodes.BTN_RIGHT,ecodes.BTN_MIDDLE],ecodes.EV_REL:[ecodes.REL_X,ecodes.REL_Y]},name='Gear VR Gyro Air Mouse')
    gyro_output.update(available=True,device=gyro_device.device.path if gyro_device.device else 'uinput',error=None)
   else:
    from evdev import ecodes
   packet=snapshot.get('packet') or {}
   physical=set(packet.get('buttons') or [])
   button_map=settings.get('mouse_buttons',{'trigger':'BTN_LEFT','click':'BTN_RIGHT'})
   allowed_mouse={'BTN_LEFT','BTN_RIGHT','BTN_MIDDLE','DISABLED'}
   wanted_buttons={code for name,code in button_map.items() if name in ('trigger','click','home','back','vol_up','vol_down') and code in allowed_mouse and code!='DISABLED' and name in physical}
   changed=False
   for code in sorted(gyro_active_buttons-wanted_buttons):
    gyro_device.write(ecodes.EV_KEY,getattr(ecodes,code),0); changed=True
   for code in sorted(wanted_buttons-gyro_active_buttons):
    gyro_device.write(ecodes.EV_KEY,getattr(ecodes,code),1); changed=True
   if changed: gyro_device.syn()
   gyro_active_buttons=wanted_buttons
   gyro_previous_buttons=physical
   samples=packet.get('imu') or []
   valid=[s for s in samples if isinstance(s.get('gyro'),list) and len(s['gyro'])==3 and isinstance(s.get('t'),(int,float))]
   if not valid: return
   timestamp=int(valid[-1]['t']) & 0xFFFFFFFF
   if gyro_last_timestamp is None:
    gyro_last_timestamp=timestamp
    gyro_output.update(active=True,error=None)
    return
   # The controller timestamp is a wrapping ~1 MHz counter.
   ticks=(timestamp-gyro_last_timestamp) & 0xFFFFFFFF
   gyro_last_timestamp=timestamp
   dt=ticks/1000000.0
   if dt<0.002 or dt>0.12: return
   avg=[sum(float(s['gyro'][i]) for s in valid)/len(valid) for i in range(3)]
   calibration=read_json(CALIBRATION,{})
   offset=calibration.get('gyroscope_offset') or {}
   tune=settings
   sensitivity=max(0.05,min(10.0,float(tune.get('sensitivity',1.0))))
   smoothing_value=float(tune.get('smoothing',0.15))
   smoothing=0.15 if abs(smoothing_value-0.55)<0.0001 else max(0.0,min(0.95,smoothing_value))
   deadzone_value=float(tune.get('deadzone',4.0))
   deadzone=12.0 if abs(deadzone_value-4.0)<0.0001 or abs(deadzone_value-18.0)<0.0001 else max(0.0,min(80.0,deadzone_value))
   # Yaw (Z) drives horizontal movement; pitch (X) drives vertical.
   axis_names=('x','y','z')
   horizontal=tune.get('horizontal_axis','z'); vertical=tune.get('vertical_axis','x')
   if horizontal not in axis_names: horizontal='z'
   if vertical not in axis_names: vertical='x'
   raw=[avg[axis_names.index(horizontal)]-float(offset.get(horizontal,0)), avg[axis_names.index(vertical)]-float(offset.get(vertical,0))]
   curve=max(0.5,min(2.5,float(tune.get('response_curve',1.0))))
   target=[]
   for value in raw:
    value=max(-2500.0,min(2500.0,value))
    value=0.0 if abs(value)<deadzone else value-(deadzone if value>0 else -deadzone)
    magnitude=abs(value)/2500.0
    target.append((1 if value>=0 else -1)*(magnitude**curve)*2500.0)
   k=1.0-smoothing
   gyro_smooth=[gyro_smooth[i]+k*(target[i]-gyro_smooth[i]) for i in range(2)]
   # Independent axis gain, then cap pointer velocity to avoid sudden jumps.
   x_gain=max(0.05,min(10.0,sensitivity*float(tune.get('x_sensitivity',1.0))))
   y_gain=max(0.05,min(10.0,sensitivity*float(tune.get('y_sensitivity',1.0))))
   dx=gyro_smooth[0]*dt*1.5*x_gain*(-1 if tune.get('invert_x') else 1)
   dy=gyro_smooth[1]*dt*1.5*y_gain*(-1 if tune.get('invert_y') else 1)
   max_speed=max(100.0,min(6000.0,float(tune.get('max_speed',1800.0))))
   dx=max(-max_speed*dt,min(max_speed*dt,dx))
   dy=max(-max_speed*dt,min(max_speed*dt,dy))
   out=[]
   for i,value in enumerate((dx,dy)):
    total=value+gyro_remainder[i]
    whole=int(total)
    gyro_remainder[i]=total-whole
    out.append(whole)
   if out[0] or out[1]:
    gyro_device.write(ecodes.EV_REL,ecodes.REL_X,out[0])
    gyro_device.write(ecodes.EV_REL,ecodes.REL_Y,out[1])
    gyro_device.syn()
   gyro_output.update(active=True,error=None)
  except Exception as exc:
   gyro_output.update(active=False,available=False,error=str(exc))
   if gyro_device is not None:
    try: gyro_device.close()
    except Exception: pass
    gyro_device=None

def release_virtual_inputs():
 """Release dashboard-owned outputs even if one device fails during cleanup."""
 global keyboard_device, keyboard_active_keys, keyboard_toggled_keys, keyboard_previous_buttons
 global keyboard_down_at, keyboard_last_tap, keyboard_long_fired, keyboard_last_repeat
 global gyro_device, gyro_active_buttons, gyro_previous_buttons, gyro_last_timestamp
 global gyro_smooth, gyro_remainder
 with output_lock:
  with keyboard_lock:
   if keyboard_device is not None:
    try:
     from evdev import ecodes
     for code in keyboard_active_keys | keyboard_toggled_keys:
      keyboard_device.write(ecodes.EV_KEY,getattr(ecodes,code),0)
     keyboard_device.syn()
    except Exception as exc: print(f'Keyboard release failed: {exc}',file=sys.stderr)
    finally:
     try: keyboard_device.close()
     except Exception: pass
   keyboard_device=None; keyboard_active_keys=set(); keyboard_toggled_keys=set()
   keyboard_previous_buttons=set(); keyboard_down_at.clear(); keyboard_last_tap.clear()
   keyboard_long_fired.clear(); keyboard_last_repeat.clear()
  with gyro_output_lock:
   if gyro_device is not None:
    try:
     from evdev import ecodes
     for code in gyro_active_buttons:
      gyro_device.write(ecodes.EV_KEY,getattr(ecodes,code),0)
     gyro_device.syn()
    except Exception as exc: print(f'Mouse release failed: {exc}',file=sys.stderr)
    finally:
     try: gyro_device.close()
     except Exception: pass
   gyro_device=None; gyro_active_buttons=set(); gyro_previous_buttons=set()
   gyro_last_timestamp=None; gyro_smooth=[0.0,0.0]; gyro_remainder=[0.0,0.0]
   gyro_output.update(active=False,device=None)

def _upstream_reader():
 global upstream_last_seen, upstream_connected_at, upstream_packet_count, upstream_last_raw
 last_change=0.0
 while not reader_stop.is_set():
  try:
   req=urllib.request.Request('http://127.0.0.1:8765/events',headers={'Accept':'text/event-stream','Cache-Control':'no-cache'})
   with urllib.request.urlopen(req,timeout=10) as response:
    for line in response:
     if not line.startswith(b'data:'): continue
     snap=json.loads(line[5:].strip().decode('utf-8'))
     now=time.time()
     raw=(snap.get('packet') or {}).get('raw')
     if reader_stop.is_set(): break
     if raw and raw!=upstream_last_raw: last_change=time.monotonic()
     with output_lock:
      if reader_stop.is_set(): break
      if snap.get('state')=='connected' and raw and time.monotonic()-last_change<=TELEMETRY_TIMEOUT:
       _gyro_output_update(snap)
       _keyboard_output_update(snap)
      else: release_virtual_inputs()
     with upstream_lock:
      previous_state=upstream_cache.get('state')
      if snap.get('state')=='connected' and previous_state!='connected': upstream_connected_at=now
      if snap.get('state')!='connected': upstream_connected_at=None
      upstream_cache.clear(); upstream_cache.update(snap)
      upstream_last_seen=now
      if raw and raw!=upstream_last_raw:
       upstream_packet_count+=1; upstream_last_raw=raw
       upstream_history.append({'at':now,'telemetry':upstream_normalise(snap)})
       if len(upstream_history)>600: del upstream_history[:-600]
  except Exception:
   release_virtual_inputs()
  finally:
   release_virtual_inputs()
  reader_stop.wait(1)

def ensure_upstream_reader():
 global upstream_started
 with upstream_lock:
  if upstream_started: return
  upstream_started=True
  threading.Thread(target=_upstream_reader,name='vrcontroller-sse',daemon=True).start()

def upstream_status():
 ensure_upstream_reader()
 with upstream_lock:
  snap=dict(upstream_cache)
  age=time.time()-upstream_last_seen if upstream_last_seen else None
  if age is None or age>3:
   snap['state']='unavailable' if age is None else 'stale'
  packet=snap.get('packet') or {}
  return {'state':snap.get('state'),'address':snap.get('address'),'battery':snap.get('battery'),
          'rate':snap.get('rate',0),'packet':packet,'events':snap.get('events',[]),
          'config':snap.get('config',{}),'telemetry':upstream_normalise(snap),
          'packet_count':upstream_packet_count,'packets_per_second':snap.get('rate',0),
          'uptime_seconds':int(time.time()-upstream_connected_at) if upstream_connected_at else 0,
          'last_seen_at':upstream_last_seen or None,'stream_age_seconds':round(age,2) if age is not None else None}

def user_service_exists():
 result = run(['systemctl','--user','show','-p','LoadState','--value','vrcontroller.service'])
 return result['ok'] and result['stdout'].strip() not in ('', 'not-found')

def daemon_target():
 """Prefer the daemon bundled in this repository; retain external fallbacks."""
 bundled = ROOT / 'daemon'
 if (bundled / 'vrcontroller' / '__main__.py').is_file():
  return [sys.executable, '-m', 'vrcontroller', '-v'], str(bundled)
 binary = shutil.which('vrcontroller')
 if binary:
  return [binary, '-v'], None
 configured = os.environ.get('VRCONTROLLER_DIR')
 candidates = [Path(configured).expanduser()] if configured else []
 home = Path.home()
 candidates += [home/'Samsung-VR-Controller', home/'src'/'Samsung-VR-Controller',
                home/'Projects'/'Samsung-VR-Controller', home/'git'/'Samsung-VR-Controller']
 for directory in candidates:
  if not directory.is_dir(): continue
  python = directory/'.venv'/'bin'/'python'
  if python.is_file():
   return [str(python), '-m', 'vrcontroller', '-v'], str(directory)
 return None, None

def daemon_status_available():
 """Return whether a daemon is already serving its local status endpoint."""
 try:
  with urllib.request.urlopen('http://127.0.0.1:8765/',timeout=1) as response:
   return response.status == 200
 except (OSError,urllib.error.URLError):
  return False


def existing_service_active():
 """An existing named service is always owned by its service manager."""
 result=run(['systemctl','--user','show','vrcontroller.service','-p','ActiveState','--value'])
 return result['ok'] and result['stdout'].strip() in ('active','activating','reloading','deactivating')


def daemon_lock_held():
 """Check the bundled daemon's instance lock without changing its contents."""
 try:
  with (Path.home()/'.cache'/'vrcontroller'/'daemon.lock').open('r') as lockfile:
   try: fcntl.flock(lockfile.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
   except BlockingIOError: return True
   fcntl.flock(lockfile.fileno(),fcntl.LOCK_UN)
 except OSError:
  pass
 return False


def start_daemon():
 global daemon_process, daemon_owner, daemon_unit
 with daemon_lock:
  if daemon_owner != 'none':
   return {'ok':True,'stdout':f'Daemon already tracked as {daemon_owner}.','stderr':''}
  if existing_service_active():
   daemon_owner='external-service'
   return {'ok':True,'stdout':'Using existing systemd service.','stderr':''}
  if daemon_status_available() or daemon_lock_held():
   daemon_owner='external'
   return {'ok':True,'stdout':'Using existing external daemon.','stderr':''}
  command,cwd=daemon_target()
  if not command:
   return {'ok':False,'stdout':'','stderr':'No controller daemon executable found.'}
  supervisor=[sys.executable,str(ROOT/'app'/'daemon_supervisor.py'),*command]
  unit=None
  # Use a uniquely named transient service when a user manager is available.
  manager=run(['systemctl','--user','show','-p','Version','--value'])
  if manager['ok'] and shutil.which('systemd-run'):
   unit='gearvr-dashboard-'+uuid.uuid4().hex+'.service'
   supervisor=['systemd-run','--user','--quiet','--wait','--pipe','--collect',
               '--unit='+unit,'--property=KillMode=control-group',
               '--working-directory='+str(cwd or ROOT),*supervisor]
  try:
   DAEMON_LOG.parent.mkdir(parents=True,exist_ok=True)
   with DAEMON_LOG.open('ab') as log:
    process=subprocess.Popen(supervisor,cwd=cwd,stdin=subprocess.PIPE,
                             stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
   daemon_process=process
   daemon_unit=unit
   daemon_owner='dashboard'
   time.sleep(0.35)
   if process.poll() is not None:
    stop_daemon()
    return {'ok':False,'stdout':'','stderr':f'Daemon supervisor exited. Check {DAEMON_LOG}'}
   return {'ok':True,'stdout':f'Started dashboard-owned supervisor (PID {process.pid}).','stderr':''}
  except Exception as exc:
   return {'ok':False,'stdout':'','stderr':str(exc)}


def stop_daemon():
 """Stop only a dashboard-owned supervisor and its daemon."""
 global daemon_process, daemon_owner, daemon_unit
 with daemon_lock:
  if daemon_owner != 'dashboard':
   if daemon_owner != 'none':
    return {'ok':False,'stdout':'','stderr':'External daemon left running. Stop it through its owner.'}
   return {'ok':True,'stdout':'No dashboard-owned daemon is running.','stderr':''}
  process=daemon_process
  unit=daemon_unit
  try:
   if process is not None:
    if process.stdin:
     try: process.stdin.close()
     except OSError: pass
    try: process.wait(timeout=7)
    except subprocess.TimeoutExpired:
     if unit:
      result=run(['systemctl','--user','stop',unit],timeout=10)
      if not result['ok']:
       return result
     else:
      try: os.killpg(process.pid, __import__('signal').SIGTERM)
      except ProcessLookupError: pass
     try: process.wait(timeout=3)
     except subprocess.TimeoutExpired:
      if unit:
       return {'ok':False,'stdout':'','stderr':'Transient service did not stop.'}
      try: os.killpg(process.pid, __import__('signal').SIGKILL)
      except ProcessLookupError: pass
      process.wait(timeout=3)
  except (OSError,subprocess.TimeoutExpired) as exc:
   return {'ok':False,'stdout':'','stderr':str(exc)}
  daemon_process=None
  daemon_unit=None
  daemon_owner='none'
  return {'ok':True,'stdout':'Stopped dashboard-owned daemon.','stderr':''}


def control_daemon(action):
 """Serialize manual controls with the recovery loop."""
 with daemon_lock:
  if action == 'stop':
   result=stop_daemon()
   if result['ok']:
    supervision.update(state='stopped',next_retry=None,healthy_since=None,
                       restart_attempts=0,last_error=None)
   return result
  if action == 'restart':
   stopped=stop_daemon()
   if not stopped['ok']: return stopped
  result=start_daemon()
  if result['ok']:
   supervision.update(state='starting',next_retry=None,healthy_since=None,
                      restart_attempts=0,last_error=None)
  else:
   supervision.update(state='failed',next_retry=None,last_error=result.get('stderr'))
  return result


DEFAULTS = {
 'active_profile':'Default', 'sensitivity':1.0, 'deadzone':0.08, 'invert_x':False,
 'invert_y':False, 'gyro_enabled':False, 'theme':'Violet', 'animations':True,
 'mappings': {'trigger':'BTN_LEFT','touchpad_click':'BTN_RIGHT','home':'KEY_LEFTMETA',
              'back':'KEY_BACK','volume_up':'KEY_VOLUMEUP','volume_down':'KEY_VOLUMEDOWN'},
 'advanced': {'status_port':8765,'autostart':False,'verbose':False},
 'air_mouse': {'enabled':False,'sensitivity':1.0,'x_sensitivity':1.0,'y_sensitivity':1.0,'smoothing':0.15,'deadzone':12.0,'response_curve':1.0,'max_speed':1800.0,'invert_x':False,'invert_y':False},
 'gamepad': {'enabled':False,'deadzone':0.08,'layout':'standard'},
 'keyboard': {'enabled':False,'bindings':{'trigger':['KEY_ENTER'],'click':['KEY_SPACE'],'home':['KEY_LEFTMETA'],'back':['KEY_ESC'],'vol_up':['KEY_VOLUMEUP'],'vol_down':['KEY_VOLUMEDOWN']}},
}

def read_json(path, default):
 try: return json.loads(path.read_text())
 except Exception: return default

def write_json(path, data):
 path.parent.mkdir(parents=True, exist_ok=True)
 tmp=path.with_suffix(path.suffix+'.tmp'); tmp.write_text(json.dumps(data,indent=2)); tmp.replace(path)

def run(args, timeout=8, cwd=None):
 try:
  p=subprocess.run(args, text=True, capture_output=True, timeout=timeout, cwd=cwd)
  return {'ok':p.returncode==0,'code':p.returncode,'stdout':p.stdout[-12000:],'stderr':p.stderr[-4000:]}
 except FileNotFoundError: return {'ok':False,'code':127,'stdout':'','stderr':f'{args[0]} is not installed'}
 except subprocess.TimeoutExpired: return {'ok':False,'code':124,'stdout':'','stderr':'Command timed out'}

def status():
 with daemon_lock:
  owner=daemon_owner
  health=dict(supervision)
  health.pop('healthy_since',None)
  retry=health.pop('next_retry',None)
  health['retry_in_seconds']=max(0,round(retry-time.monotonic(),1)) if retry else None
 svc={'stdout':{'dashboard':'running (dashboard)','external':'external daemon',
                'external-service':'external systemd service','none':'unmanaged'}[owner]}
 try:
  req=urllib.request.Request('http://127.0.0.1:8765/',headers={'User-Agent':'GearVR-Control-Center/1.0'})
  with urllib.request.urlopen(req,timeout=1.5) as r:
   page=r.read(300000).decode('utf-8','replace')
  upstream=upstream_status()
  connected=upstream.get('state')=='connected'
  return {'service':svc['stdout'].strip() or 'unknown','owner':owner,'supervision':health,
          'daemon_reachable':True,'connected_hint':connected,
          'upstream_state':upstream.get('state'),'upstream_address':upstream.get('address'),'upstream_rate':upstream.get('rate',0),
          'status_url':'http://127.0.0.1:8765/','status_excerpt':re.sub(r'<[^>]+>',' ',page)[:5000]}
 except Exception as e:
  return {'service':svc['stdout'].strip() or 'unknown','owner':owner,'supervision':health,
          'daemon_reachable':False,'connected_hint':False,
          'status_url':'http://127.0.0.1:8765/','status_excerpt':str(e)}

def scan_worker():
 with lock: scan_cache['scanning']=True
 items=[]
 scan_mode='bleak'
 try:
  try:
   from .ble import scan_ble_sync
  except ImportError:
   from ble import scan_ble_sync
  items=scan_ble_sync(timeout=7.0)
 except ImportError:
  scan_mode='bluetoothctl fallback (install requirements.txt for BLE metadata)'
  run(['bluetoothctl','scan','on'], timeout=2)
  time.sleep(5)
  res=run(['bluetoothctl','devices'],timeout=5)
  for line in res['stdout'].splitlines():
   m=re.match(r'Device\s+([0-9A-Fa-f:]{17})\s+(.+)',line.strip())
   if m: items.append({'mac':m.group(1),'name':m.group(2),'transport':'Bluetooth'})
  run(['bluetoothctl','scan','off'],timeout=3)
 except Exception as exc:
  scan_mode='BLE scan error: '+str(exc)
  run(['bluetoothctl','scan','on'], timeout=2)
  time.sleep(4)
  res=run(['bluetoothctl','devices'],timeout=5)
  for line in res['stdout'].splitlines():
   m=re.match(r'Device\s+([0-9A-Fa-f:]{17})\s+(.+)',line.strip())
   if m: items.append({'mac':m.group(1),'name':m.group(2),'transport':'Bluetooth'})
  run(['bluetoothctl','scan','off'],timeout=3)
 with lock: scan_cache.update(items=items,updated=int(time.time()),scanning=False,mode=scan_mode)

def ensure_toml(settings):
 if CONFIG_TOML.exists(): return {'ok':True,'message':'Existing vrcontroller config preserved. Edit it from the Config file button.'}
 VR_CFG.mkdir(parents=True,exist_ok=True)
 sample='''# Gear VR Control Center generated starter config
# Upstream daemon defaults are retained. Use its documented config.example.toml
# as the authority for additional options supported by your installed version.

[device]
auto_pair = true
'''
 CONFIG_TOML.write_text(sample)
 return {'ok':True,'message':f'Created {CONFIG_TOML}. Existing daemon defaults remain in effect.'}

class Handler(BaseHTTPRequestHandler):
 def log_message(self,*a): pass
 def send_json(self,obj,code=200):
  raw=json.dumps(obj).encode(); self.send_response(code); self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(raw))); self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff'); self.end_headers(); self.wfile.write(raw)
 def do_GET(self):
  path=urlparse(self.path).path
  if path=='/api/status': self.send_json(status()); return
  if path=='/api/upstream/telemetry': self.send_json(upstream_status()); return
  if path=='/api/keyboard/status':
   cfg=read_json(SETTINGS,DEFAULTS).get('keyboard',{})
   with keyboard_lock:
    self.send_json({'enabled':bool(cfg.get('enabled',False)),'available':keyboard_device is not None,
                    'active_keys':sorted(keyboard_active_keys),'buttons':list(KEYBOARD_BUTTONS),'suspended':keyboard_suspended})
   return
  if path=='/api/airmouse/status':
   with gyro_output_lock: self.send_json(dict(gyro_output))
   return
  if path=='/api/sensors/analysis':
   with upstream_lock: items=list(upstream_history[-180:])
   now=time.time()
   times=[float(item.get('at',0)) for item in items if isinstance(item.get('at'),(int,float)) and float(item.get('at',0))>0]
   last_at=max(times) if times else None
   age=max(0.0,now-last_at) if last_at is not None else None
   recent=sum(1 for stamp in times if now-10<=stamp<=now+1)
   stream_state='no data' if age is None else ('live' if age<=3 else ('delayed' if age<=10 else 'stale'))
   # Estimate stationary gyro bias from the recent raw window. This is a diagnostic
   # only: raw units are not converted and this estimate is not silently applied.
   gyro_axes={axis:[] for axis in ('x','y','z')}
   for item in items:
    sample=((item.get('telemetry') or {}).get('samples') or [{}])[0]
    gyro=sample.get('gyroscope_raw') if isinstance(sample,dict) else None
    if isinstance(gyro,dict):
     for axis in gyro_axes:
      try:
       value=float(gyro.get(axis))
       if math.isfinite(value): gyro_axes[axis].append(value)
      except (TypeError,ValueError): pass
   gyro_bias={}
   for axis,nums in gyro_axes.items():
    if nums:
     mean=sum(nums)/len(nums)
     sigma=math.sqrt(sum((v-mean)**2 for v in nums)/len(nums))
     gyro_bias[axis]={'mean':round(mean,2),'noise_sigma':round(sigma,2),'n':len(nums)}
   bias_values=[v['mean'] for v in gyro_bias.values()]
   bias_magnitude=math.sqrt(sum(v*v for v in bias_values)) if len(bias_values)==3 else None
   gyro_quality='insufficient data' if len(gyro_bias)<3 or min((v['n'] for v in gyro_bias.values()),default=0)<12 else ('quiet' if max(v['noise_sigma'] for v in gyro_bias.values())<8 else 'noisy')
   result={'samples':len(items),'axes':{},'timing':{'interval_ms':None,'jitter_ms':None,'gaps':0},
           'stream':{'state':stream_state,'last_packet_age_s':round(age,2) if age is not None else None,
                     'packets_last_10s':recent,'last_packet_at':last_at},
           'gyro_health':{'quality':gyro_quality,'bias_magnitude_raw':round(bias_magnitude,2) if bias_magnitude is not None else None,
                          'axes':gyro_bias,'window_samples':len(items)},
           'note':'Statistics are descriptive raw-count measurements, not calibrated physical units. Gyro bias is an observed rolling mean, not an automatic correction.'}
   for field in ('gyroscope_raw','accelerometer_raw','magnetometer_raw'):
    values={axis:[] for axis in ('x','y','z')}
    for item in items:
     telemetry=item.get('telemetry') or {}
     sample=(telemetry.get('samples') or [{}])[0] if field!='magnetometer_raw' else telemetry.get(field)
     if isinstance(sample,dict):
      for axis in values:
       try:
        value=float(sample.get(axis))
        if math.isfinite(value): values[axis].append(value)
       except (TypeError,ValueError): pass
    result['axes'][field]={}
    for axis,nums in values.items():
     if nums:
      mean=sum(nums)/len(nums)
      variance=sum((v-mean)**2 for v in nums)/len(nums)
      result['axes'][field][axis]={'n':len(nums),'mean':round(mean,2),'stddev':round(math.sqrt(variance),2),'min':round(min(nums),2),'max':round(max(nums),2)}
   times=[float(item.get('at',0)) for item in items if isinstance(item.get('at'),(int,float))]
   intervals=[(b-a)*1000 for a,b in zip(times,times[1:]) if b>a]
   if intervals:
    avg=sum(intervals)/len(intervals)
    variance=sum((v-avg)**2 for v in intervals)/len(intervals)
    result['timing']={'interval_ms':round(avg,2),'jitter_ms':round(math.sqrt(variance),2),'gaps':sum(1 for v in intervals if v>max(100,avg*2))}
   self.send_json(result); return
  if path=='/api/upstream/history':
   ensure_upstream_reader()
   with upstream_lock: self.send_json({'history':list(upstream_history),'limit':600})
   return
  if path=='/api/history':
   try:
    try: from .ble_session import session
    except ImportError: from ble_session import session
    limit=int(urlparse(self.path).query.split('limit=')[-1].split('&')[0]) if 'limit=' in self.path else 300
    self.send_json({'history':session.history(limit),'limit':max(1,min(limit,600))})
   except Exception as e: self.send_json({'history':[],'error':str(e)},503)
   return
  if path=='/api/export':
   self.send_json({'format':'gearvr-control-center-backup-v1','exported_at':int(time.time()),'settings':read_json(SETTINGS,DEFAULTS),'profiles':read_json(PROFILES,{'Default':DEFAULTS}),'calibration':read_json(CALIBRATION,{}),'daemon_config':CONFIG_TOML.read_text() if CONFIG_TOML.exists() else ''}); return
  if path=='/api/telemetry':
   try:
    try: from .ble_session import session
    except ImportError: from ble_session import session
    self.send_json(session.snapshot())
   except Exception as e: self.send_json({'state':'unavailable','error':str(e)},503)
   return
  if path=='/api/settings': self.send_json(read_json(SETTINGS,DEFAULTS)); return
  if path=='/api/calibration': self.send_json(read_json(CALIBRATION,{'samples':0,'accelerometer_offset':None,'gyroscope_offset':None,'updated':None})); return
  if path=='/api/diagnostics':
   checks={}
   for name,cmd in [('bluetoothctl',['bluetoothctl','--version']),('uinput',['test','-c','/dev/uinput']),('python',['python3','--version']),('systemd-user',['systemctl','--user','--version'])]:
    checks[name]=run(cmd,timeout=3)
   try:
    import bleak
    checks['bleak']={'ok':True,'stdout':getattr(bleak,'__version__','installed'),'stderr':''}
   except Exception as exc: checks['bleak']={'ok':False,'stdout':'','stderr':str(exc)}
   try:
    import evdev
    checks['python-evdev']={'ok':True,'stdout':getattr(evdev,'__version__','importable'),'stderr':''}
   except Exception as exc: checks['python-evdev']={'ok':False,'stdout':'','stderr':str(exc)}
   try:
    st=os.stat('/dev/uinput'); access=os.access('/dev/uinput',os.R_OK|os.W_OK)
    checks['uinput-permissions']={'ok':access,'stdout':f'mode={oct(st.st_mode & 0o777)} uid={st.st_uid} gid={st.st_gid} readable/writable={access}','stderr':''}
   except Exception as exc: checks['uinput-permissions']={'ok':False,'stdout':'','stderr':str(exc)}
   try:
    import grp
    groups=[grp.getgrgid(g).gr_name for g in os.getgroups()]
    checks['input-group']={'ok':'input' in groups,'stdout':', '.join(groups) or 'No supplementary groups','stderr':''}
   except Exception as exc: checks['input-group']={'ok':False,'stdout':'','stderr':str(exc)}
   live=upstream_status()
   checks['controller-stream']={'ok':live.get('state')=='connected' and (live.get('stream_age_seconds') or 99)<3,'stdout':f"state={live.get('state')} packets={live.get('packet_count')} rate={live.get('packets_per_second')}Hz age={live.get('stream_age_seconds')}s",'stderr':''}
   checks['gyro-output']={'ok':bool(gyro_output.get('active')),'stdout':str(gyro_output),'stderr':''}
   with keyboard_lock:
    checks['keyboard-output']={'ok':keyboard_device is not None,'stdout':f"enabled={bool(read_json(SETTINGS,DEFAULTS).get('keyboard',{}).get('enabled'))} active_keys={sorted(keyboard_active_keys)} suspended={keyboard_suspended}",'stderr':''}
   self.send_json({'platform':__import__('platform').platform(),'python':__import__('sys').version.split()[0],'checks':checks,'daemon':status(),'telemetry':{'state':live.get('state'),'packet_count':live.get('packet_count'),'rate':live.get('packets_per_second'),'stream_age_seconds':live.get('stream_age_seconds')}}); return
  if path=='/api/profiles': self.send_json(read_json(PROFILES,{'Default':DEFAULTS})); return
  if path=='/api/devices':
   with lock: self.send_json(scan_cache); return
  if path=='/api/logs':
   r=run(['journalctl','--user','-u','vrcontroller.service','-n','100','--no-pager'],timeout=5)
   if not user_service_exists():
    try: r={'ok':True,'stdout':DAEMON_LOG.read_text(errors='replace')[-20000:] if DAEMON_LOG.exists() else 'No dashboard-managed daemon log yet.','stderr':''}
    except Exception as e: r={'ok':False,'stdout':'','stderr':str(e)}
   self.send_json(r); return
  if path=='/api/config':
   self.send_json({'path':str(CONFIG_TOML),'exists':CONFIG_TOML.exists(),'content':CONFIG_TOML.read_text() if CONFIG_TOML.exists() else ''}); return
  file=WEB/'index.html' if path=='/' else (WEB/path.lstrip('/'))
  if not file.resolve().is_relative_to(WEB.resolve()) or not file.is_file(): self.send_error(404); return
  data=file.read_bytes(); self.send_response(200); mime={'.html':'text/html; charset=utf-8','.js':'application/javascript; charset=utf-8','.css':'text/css; charset=utf-8','.svg':'image/svg+xml'}.get(file.suffix,'text/plain; charset=utf-8'); self.send_header('Content-Type',mime); self.send_header('X-Content-Type-Options','nosniff'); self.send_header('Content-Length',str(len(data))); self.end_headers(); self.wfile.write(data)
 def do_POST(self):
  global keyboard_suspended, keyboard_active_keys, keyboard_toggled_keys, keyboard_previous_buttons
  global keyboard_device, gyro_device, gyro_active_buttons, gyro_last_timestamp, gyro_smooth, gyro_remainder
  path=urlparse(self.path).path
  try:
   length=int(self.headers.get('Content-Length','0'))
   if length<0 or length>65536: self.send_json({'ok':False,'error':'Request body too large'},413); return
   data=json.loads(self.rfile.read(length) or b'{}')
   if not isinstance(data,dict): raise ValueError('JSON body must be an object')
  except Exception: self.send_json({'ok':False,'error':'Invalid JSON'},400); return
  if path=='/api/connect':
   address=str(data.get('address','')).strip()
   if not re.fullmatch(r'[0-9A-Fa-f]{2}(:[0-9A-Fa-f]{2}){5}',address):
    self.send_json({'ok':False,'error':'Invalid Bluetooth MAC address'},400); return
   try:
    try: from .ble_session import session
    except ImportError: from ble_session import session
    self.send_json({'ok':True,'session':session.connect(address)})
   except ImportError:
    self.send_json({'ok':False,'error':'Bleak is not installed. Run the project installer.'},503)
   except Exception as e:
    self.send_json({'ok':False,'error':str(e),'session':session.snapshot()},502)
   return
  if path=='/api/disconnect':
   try:
    try: from .ble_session import session
    except ImportError: from ble_session import session
    self.send_json({'ok':True,'session':session.disconnect()})
   except Exception as e: self.send_json({'ok':False,'error':str(e)},500)
   return
  if path=='/api/scan':
   with lock:
    if not scan_cache['scanning']: threading.Thread(target=scan_worker,daemon=True).start()
   self.send_json({'ok':True,'message':'Bluetooth scan started'}); return
  if path=='/api/action':
   action=data.get('action')
   cmds={'start','stop','restart','enable','disable','pair'}
   if action not in cmds: self.send_json({'ok':False,'error':'Unknown action'},400); return
   if action in ('start','stop','restart'): result=control_daemon(action)
   elif action in ('enable','disable'):
    result=run(['systemctl','--user',action,'vrcontroller.service'],timeout=15) if user_service_exists() else {'ok':False,'stdout':'','stderr':'No vrcontroller systemd user service is installed; direct launch does not need enable/disable.'}
   elif action=='pair':
    command,cwd=daemon_target()
    if command and cwd:
     result=run([command[0],'-m','vrcontroller','pair'],timeout=75,cwd=cwd)
    elif command:
     result=run([command[0],'pair'],timeout=75)
    else:
     result={'ok':False,'stdout':'','stderr':'No bundled or installed vrcontroller daemon was found.'}
   else: self.send_json({'ok':False,'error':'Unknown action'},400); return
   self.send_json(result); return
  if path=='/api/output/emergency-stop':
   settings=read_json(SETTINGS,DEFAULTS)
   settings.setdefault('air_mouse',{})['enabled']=False
   settings.setdefault('keyboard',{})['enabled']=False
   write_json(SETTINGS,settings)
   errors=[]
   with gyro_output_lock:
    try:
     if gyro_device is not None:
      from evdev import ecodes
      for code in gyro_active_buttons:
       if hasattr(ecodes,code): gyro_device.write(ecodes.EV_KEY,getattr(ecodes,code),0)
      gyro_device.syn(); gyro_device.close()
     gyro_device=None; gyro_active_buttons=set(); gyro_last_timestamp=None
     gyro_smooth=[0.0,0.0]; gyro_remainder=[0.0,0.0]
     gyro_output.update(active=False,error=None,device=None)
    except Exception as exc: errors.append('mouse: '+str(exc))
   with keyboard_lock:
    try:
     if keyboard_device is not None:
      from evdev import ecodes
      for code in keyboard_active_keys | keyboard_toggled_keys:
       if hasattr(ecodes,code): keyboard_device.write(ecodes.EV_KEY,getattr(ecodes,code),0)
      keyboard_device.syn(); keyboard_device.close()
     keyboard_device=None; keyboard_active_keys=set(); keyboard_toggled_keys=set()
     keyboard_previous_buttons=set(); keyboard_suspended=True
     keyboard_down_at.clear(); keyboard_last_tap.clear(); keyboard_long_fired.clear(); keyboard_last_repeat.clear()
    except Exception as exc: errors.append('keyboard: '+str(exc))
   self.send_json({'ok':not errors,'mouse_enabled':False,'keyboard_enabled':False,'keyboard_suspended':True,'errors':errors,'message':'Virtual mouse and keyboard disabled; held outputs released. Bluetooth daemon remains running.'},500 if errors else 200)
   return
  if path=='/api/keyboard/release':
   with keyboard_lock:
    try:
     if keyboard_device is not None:
      from evdev import ecodes
      for code in keyboard_active_keys | keyboard_toggled_keys:
       if hasattr(ecodes,code): keyboard_device.write(ecodes.EV_KEY,getattr(ecodes,code),0)
      keyboard_device.syn()
     keyboard_active_keys=set(); keyboard_toggled_keys=set(); keyboard_suspended=True
     self.send_json({'ok':True,'suspended':True,'message':'All virtual keys released. Output resumes after every controller button is released.'})
    except Exception as exc: self.send_json({'ok':False,'error':str(exc)},500)
   return
  if path=='/api/settings':
   old=read_json(SETTINGS,DEFAULTS); old.update(data)
   air=old.get('air_mouse',{})
   if not isinstance(air,dict): self.send_json({'ok':False,'error':'air_mouse must be an object'},400); return
   for key,default_axis in [('horizontal_axis','z'),('vertical_axis','x')]:
    if air.get(key,default_axis) not in ('x','y','z'): self.send_json({'ok':False,'error':f'Invalid {key}'},400); return
    air[key]=air.get(key,default_axis)
   mouse_buttons=air.get('mouse_buttons',{'trigger':'BTN_LEFT','click':'BTN_RIGHT'})
   if not isinstance(mouse_buttons,dict) or any(name not in ('trigger','click','home','back','vol_up','vol_down') or code not in ('BTN_LEFT','BTN_RIGHT','BTN_MIDDLE','DISABLED') for name,code in mouse_buttons.items()):
    self.send_json({'ok':False,'error':'Invalid air-mouse button mapping'},400); return
   air['mouse_buttons']=mouse_buttons

   try:
    air['enabled']=bool(air.get('enabled',False))
    for key,default,low,high in [('sensitivity',1.0,0.05,10.0),('x_sensitivity',air.get('sensitivity',1.0),0.05,10.0),('y_sensitivity',air.get('sensitivity',1.0),0.05,10.0),('smoothing',0.15,0.0,0.95),('deadzone',12.0,0.0,80.0),('response_curve',1.0,0.5,2.5),('max_speed',1800.0,100.0,6000.0)]:
     value=float(air.get(key,default))
     if not math.isfinite(value): raise ValueError(key)
     air[key]=max(low,min(high,value))
    air['invert_x']=bool(air.get('invert_x',False)); air['invert_y']=bool(air.get('invert_y',False))
   except (TypeError,ValueError): self.send_json({'ok':False,'error':'Invalid air-mouse tuning values'},400); return
   old['air_mouse']=air
   keyboard=old.get('keyboard',{})
   if not isinstance(keyboard,dict): self.send_json({'ok':False,'error':'keyboard must be an object'},400); return
   bindings=keyboard.get('bindings',{})
   if not isinstance(bindings,dict) or len(bindings)>len(KEYBOARD_BUTTONS): self.send_json({'ok':False,'error':'Invalid keyboard bindings'},400); return
   clean={}
   for button,combo in bindings.items():
    if button not in KEYBOARD_BUTTONS: self.send_json({'ok':False,'error':f'Unknown controller button: {button}'},400); return
    if isinstance(combo,str): combo=[part.strip().upper() for part in combo.split('+')]
    if not isinstance(combo,list) or len(combo)>4 or any(not isinstance(code,str) or code not in KEYBOARD_ALLOWED for code in combo):
     self.send_json({'ok':False,'error':f'Invalid key combo for {button}'},400); return
    clean[button]=combo
   keyboard['bindings']=clean
   behaviors=keyboard.get('behavior',{})
   allowed_behaviors={'hold','tap','double','long','toggle','repeat'}
   if not isinstance(behaviors,dict) or any(button not in KEYBOARD_BUTTONS or mode not in allowed_behaviors for button,mode in behaviors.items()):
    self.send_json({'ok':False,'error':'Invalid keyboard behavior mode'},400); return
   keyboard['behavior']={button:behaviors.get(button,'hold') for button in KEYBOARD_BUTTONS}
   keyboard['enabled']=bool(keyboard.get('enabled',False))
   old['keyboard']=keyboard
   write_json(SETTINGS,old); self.send_json({'ok':True,'settings':old}); return
  if path=='/api/import':
   if data.get('format')!='gearvr-control-center-backup-v1': self.send_json({'ok':False,'error':'Unsupported backup format'},400); return
   settings=data.get('settings'); profiles=data.get('profiles'); calibration=data.get('calibration')
   if not isinstance(settings,dict) or not isinstance(profiles,dict) or not isinstance(calibration,dict): self.send_json({'ok':False,'error':'Backup is missing valid settings, profiles or calibration objects'},400); return
   if len(profiles)>50 or any(not isinstance(k,str) or not k.strip() or len(k)>48 or not isinstance(v,dict) for k,v in profiles.items()): self.send_json({'ok':False,'error':'Invalid profile collection'},400); return
   write_json(SETTINGS,settings); write_json(PROFILES,profiles); write_json(CALIBRATION,calibration)
   config=data.get('daemon_config','')
   if isinstance(config,str) and len(config)<=50000 and '\x00' not in config and config:
    VR_CFG.mkdir(parents=True,exist_ok=True); CONFIG_TOML.write_text(config)
   self.send_json({'ok':True,'message':'Backup restored. Restart the dashboard to reload any daemon config changes.'}); return
  if path=='/api/calibration':
   samples=data.get('samples')
   if not isinstance(samples,list) or not 3 <= len(samples) <= 500: self.send_json({'ok':False,'error':'Provide 3–500 telemetry samples'},400); return
   fields=('accelerometer_raw','gyroscope_raw')
   result={'samples':len(samples),'updated':int(time.time())}
   try:
    for field in fields:
     axes=('x','y','z'); vals={}
     for axis in axes:
      vals[axis]=finite_median(item[field][axis] for item in samples)
     if any(abs(v)>32768 for v in vals.values()): raise ValueError('Sensor sample outside signed 16-bit range')
     result[field.replace('_raw','_offset')]=vals
   except (KeyError,TypeError,ValueError,ZeroDivisionError) as exc: self.send_json({'ok':False,'error':f'Invalid calibration samples: {exc}'},400); return
   write_json(CALIBRATION,result); self.send_json({'ok':True,'calibration':result}); return
  if path=='/api/profiles':
   profiles=read_json(PROFILES,{'Default':DEFAULTS}); name=str(data.get('name','Default')).strip()[:48]
   if not name: self.send_json({'ok':False,'error':'Profile name cannot be empty'},400); return
   if data.get('delete'):
    if name!='Default': profiles.pop(name,None)
   else:
    if name not in profiles and len(profiles)>=50: self.send_json({'ok':False,'error':'Profile limit reached (50)'},400); return
    profiles[name]=read_json(SETTINGS,DEFAULTS)
   write_json(PROFILES,profiles); self.send_json({'ok':True,'profiles':profiles}); return
  if path=='/api/config':
   content=str(data.get('content',''))
   if len(content)>50000 or '\x00' in content: self.send_json({'ok':False,'error':'Config too large or invalid'},400); return
   VR_CFG.mkdir(parents=True,exist_ok=True); CONFIG_TOML.write_text(content); self.send_json({'ok':True,'path':str(CONFIG_TOML)}); return
  self.send_error(404)

def supervise_daemon_once(now=None):
 """Monitor process ownership and retry dashboard-owned failures with a limit."""
 now=time.monotonic() if now is None else now
 with daemon_lock:
  health=supervision
  if daemon_owner in ('external','external-service'):
   if daemon_status_available():
    health.update(state='running',last_error=None,healthy_since=now)
    health['status_failures']=0
   else:
    failures=health.get('status_failures',0)+1
    health.update(state='unavailable' if failures>=5 else 'checking',
                  status_failures=failures,last_error='External status endpoint unavailable.')
   return
  if daemon_owner == 'dashboard' and daemon_process is not None and daemon_process.poll() is None:
   if health.get('healthy_since') is None:
    health['healthy_since']=now
   elif now-health['healthy_since']>=60:
    health['restart_attempts']=0
   health.update(state='running',next_retry=None)
   return
  if daemon_owner == 'dashboard':
   release_virtual_inputs()
   stopped=stop_daemon()
   health.update(last_error='Dashboard-owned daemon exited.',healthy_since=None)
   if not stopped['ok']:
    health.update(state='failed',next_retry=None,last_error=stopped['stderr'])
    return
   if health['restart_attempts']>=MAX_DAEMON_RESTARTS:
    health.update(state='failed',next_retry=None)
   else:
    health.update(state='recovering',next_retry=now+2**health['restart_attempts'])
   return
  if health['state'] == 'recovering' and now >= health['next_retry']:
   health['restart_attempts']+=1
   started=start_daemon()
   if started['ok']:
    health.update(state='starting',next_retry=None,healthy_since=None,last_error=None)
   else:
    attempts=health['restart_attempts']
    health.update(last_error=started.get('stderr') or 'Daemon startup failed.',
                  state='failed' if attempts>=MAX_DAEMON_RESTARTS else 'recovering',
                  next_retry=None if attempts>=MAX_DAEMON_RESTARTS else now+2**attempts)
  elif daemon_owner == 'none' and health['state'] not in ('recovering','failed'):
   health.update(state='stopped',next_retry=None,healthy_since=None)


def _watch_daemon_lifecycle(server):
 """Keep the dashboard available while supervision reports or recovers failures."""
 while not reader_stop.wait(1):
  supervise_daemon_once()


def _terminate_dashboard(signum, frame):
 raise SystemExit(128 + signum)


def shutdown_dashboard(server):
 """Stop output and owned processes before closing the HTTP listener."""
 reader_stop.set()
 release_virtual_inputs()
 result=stop_daemon()
 server.server_close()
 return result


if __name__=='__main__':
 import signal
 server=ThreadingHTTPServer(('127.0.0.1',8766),Handler)
 print('Gear VR Control Center: http://127.0.0.1:8766')
 signal.signal(signal.SIGTERM,_terminate_dashboard)
 signal.signal(signal.SIGINT,_terminate_dashboard)
 try:
  # Start both halves together. The daemon waits safely if the controller is
  # not paired or powered on yet.
  started=start_daemon()
  if not started['ok']:
   supervision.update(state='failed',last_error=started.get('stderr') or 'Daemon startup failed.')
  ensure_upstream_reader()
  threading.Thread(target=_watch_daemon_lifecycle,args=(server,),
                   name='service-lifecycle',daemon=True).start()
  try:
   import webbrowser
   threading.Timer(.7,lambda:webbrowser.open('http://127.0.0.1:8766')).start()
  except Exception:
   pass
  server.serve_forever()
 except KeyboardInterrupt:
  pass
 finally:
  shutdown_dashboard(server)

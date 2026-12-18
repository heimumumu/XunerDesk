"""Balance settings, Windows credential protection, and agent event state."""
import base64
import ctypes as c
import json
import math
import os
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from choreography import ACTIVE, STATES

DATA = Path(os.environ.get('XUNER_DATA_DIR') or Path(os.environ['LOCALAPPDATA']) / 'XunerDesk')
SETTINGS = DATA / 'settings.json'
DEEPSEEK = 'https://api.deepseek.com/user/balance'


def atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as file:
            json.dump(value, file, ensure_ascii=False)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


class Blob(c.Structure):
    _fields_ = [('size', c.c_uint32), ('data', c.c_void_p)]


def protect(raw, decrypt=False):
    data = c.create_string_buffer(raw)
    source, destination = Blob(len(raw), c.addressof(data)), Blob()
    function = c.windll.crypt32.CryptUnprotectData if decrypt else c.windll.crypt32.CryptProtectData
    if not function(c.byref(source), None, None, None, None, 1, c.byref(destination)):
        raise OSError('Windows 无法读取或保存 API Key')
    try:
        return c.string_at(destination.data, destination.size)
    finally:
        c.windll.kernel32.LocalFree(c.c_void_p(destination.data))


def read_settings():
    if not SETTINGS.exists():
        return {}
    values = json.loads(SETTINGS.read_text(encoding='utf-8'))
    if sealed := values.pop('protected_key', ''):
        values['key'] = protect(base64.b64decode(sealed), decrypt=True).decode('utf-8')
    return values


def save_settings(values):
    clean = dict(values)
    key = clean.pop('key', '')
    if key:
        clean['protected_key'] = base64.b64encode(protect(key.encode())).decode('ascii')
    atomic_json(SETTINGS, clean)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def at_path(obj, path):
    for part in path.split('.'):
        obj = obj[int(part)] if isinstance(obj, list) else obj[part]
    return obj


def query_balance(values):
    if not values.get('key'):
        return '未配置额度'
    provider = values.get('provider', 'DeepSeek')
    url = DEEPSEEK if provider == 'DeepSeek' else values['url']
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or parsed.fragment:
        raise ValueError('余额接口需填写 HTTPS 地址')
    request = urllib.request.Request(url, headers={'Authorization': 'Bearer ' + values['key'], 'Accept': 'application/json'})
    try:
        with urllib.request.build_opener(NoRedirect()).open(request, timeout=8) as response:
            data = response.read(262145)
        if len(data) > 262144:
            raise ValueError('接口返回内容过大')
        document = json.loads(data)
    except urllib.error.HTTPError as error:
        raise ValueError(f'额度查询失败 HTTP {error.code}') from None
    except (urllib.error.URLError, TimeoutError, UnicodeError, json.JSONDecodeError):
        raise ValueError('无法读取额度接口') from None
    try:
        if provider == 'DeepSeek':
            amounts = document['balance_infos']
            return ' / '.join(f"{item['total_balance']} {item['currency']}" for item in amounts) or '无余额信息'
        amount = at_path(document, values['path'])
        if type(amount) not in (int, float, str) or (isinstance(amount, float) and not math.isfinite(amount)):
            raise ValueError
        return f"{amount} {values.get('unit', '')}".strip()[:60]
    except (ValueError, TypeError, KeyError, IndexError):
        raise ValueError('找不到可显示的余额字段') from None


@dataclass(frozen=True)
class Activity:
    state: str = 'idle'
    at: float = 0
    started: float = 0
    session: str = ''
    last_active: float = 0  # wall-clock time of the last non-idle signal


def event_id(session):
    import hashlib
    return hashlib.sha256(session.encode()).hexdigest()[:24]


def agent_event(session, state, new_turn=False):
    """Publish the last event of a single session."""
    if state not in STATES:
        raise ValueError(state)
    name = event_id(session) + '.json'
    path = DATA / 'events' / name
    now = time.time()
    started = now
    last_active = now if state != 'idle' else 0
    try:
        previous = json.loads(path.read_text(encoding='utf-8'))
        if not new_turn and previous['state'] in ACTIVE and 0 <= now - previous['at'] < 6 * 3600:
            started = min(now, previous.get('started', previous['at']))
        if state == 'idle':
            last_active = previous.get('last_active', previous['at'])
    except (OSError, ValueError, TypeError, KeyError):
        pass
    atomic_json(path, {'state': state, 'at': now, 'started': started, 'last_active': last_active})


def agent_activity(now=None):
    """Get the activity selected for both the desktop and the serial display."""
    from agent_sync import merge
    current = time.time() if now is None else now
    return merge(_hook_activity(current), current, Activity, ACTIVE)


def _hook_activity(now=None, data=None):
    now = time.time() if now is None else now
    events = []
    last_active = 0
    for file in ((data or DATA) / 'events').glob('*.json'):
        try:
            event = json.loads(file.read_text(encoding='utf-8'))
            state, age = event['state'], now - event['at']
            at = event['at']
            if age >= 24 * 3600:
                file.unlink(missing_ok=True)
            elif state in STATES and 0 <= age:
                last_active = max(min(at, event.get('last_active', at)), last_active)
            ttl = 100 if file.stem.startswith('dsh-') else 1800
            if (state in ACTIVE and age < ttl) or (state in ('done', 'error') and age < 8):
                    events.append(Activity(state, at, min(at, event.get('started', at)), file.stem))
        except (ValueError, OSError, TypeError, KeyError, AttributeError, OverflowError, RecursionError):
            continue
    active = [event for event in events if event.state in ACTIVE]
    choice = max(active or events, key=lambda event: event.at, default=Activity())
    return Activity(choice.state, choice.at, choice.started, choice.session, last_active)


def cpu_times():
    """Read Windows' aggregate idle, kernel and user counters in 100 ns units."""
    idle, kernel, user = c.c_uint64(), c.c_uint64(), c.c_uint64()
    if not c.windll.kernel32.GetSystemTimes(c.byref(idle), c.byref(kernel), c.byref(user)):
        return None
    return idle.value, kernel.value + user.value


def cpu_percent(before, after):
    if before is None or after is None or after[1] <= before[1]:
        return None
    idle, total = after[0] - before[0], after[1] - before[1]
    return max(0, min(100, round(100 * (total - idle) / total)))

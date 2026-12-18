"""Small local event bridge. Retain status metadata only, never chat payloads."""
import hashlib
import json
import os
from pathlib import Path
import time

ROOT = Path(__file__).resolve().parent
SIGNALS = ROOT / '.xuner-status'
LABELS = frozenset(('idle', 'thinking', 'working', 'waiting', 'done', 'error'))
KINDS = {
    'userpromptsubmit': 'thinking', 'userpromptsubmitted': 'thinking',
    'beforesubmitprompt': 'thinking', 'beforeagent': 'thinking',
    'pretooluse': 'working', 'beforetool': 'working',
    'posttooluse': 'thinking', 'aftertool': 'thinking',
    'posttoolusefailure': 'thinking', 'permissionrequest': 'waiting',
    'stop': 'done', 'agentstop': 'done', 'afteragent': 'done',
    'stopfailure': 'error', 'erroroccurred': 'error',
    'interrupt': 'idle', 'sessionend': 'idle',
}
START = {'userpromptsubmit', 'userpromptsubmitted', 'beforesubmitprompt', 'beforeagent'}


def signature(source, session):
    return hashlib.sha256(f'{source}:{session}'.encode('utf-8')).hexdigest()[:24]


def decode(payload, source='codex', event=None):
    """Some clients only identify the event in the configured command."""
    if not isinstance(payload, dict):
        return None
    name = event or payload.get('hook_event_name') or payload.get('hookEventName') or ''
    name = str(name).replace('_', '').lower()
    state = KINDS.get(name)
    if not state:
        return None
    if name in ('stop', 'agentstop', 'afteragent'):
        if payload.get('status') in ('error', 'failed') or payload.get('error'):
            state = 'error'
        elif payload.get('status') in ('aborted', 'cancelled', 'canceled'):
            state = 'idle'
    session = (payload.get('session_id') or payload.get('sessionId') or
               payload.get('conversation_id') or payload.get('conversationId') or
               payload.get('cwd') or 'default')
    return signature(source, session), state, name in START


def project_events(now, folder=SIGNALS):
    # The directory is project-owned. Do not follow links or remove user files.
    try:
        if folder.is_symlink():
            return
        for file in folder.glob('*.json'):
            try:
                stat = file.stat()
                age = now - stat.st_mtime
                if not 0 <= age < 300 or stat.st_size > 512 or file.is_symlink() or not file.is_file():
                    continue
                with file.open('rb') as stream:
                    item = json.loads(stream.read(513))
                state = item.get('state') if isinstance(item, dict) else None
                if state not in LABELS or state == 'idle':
                    continue
                if state in ('done', 'error') and age >= 8:
                    continue
                yield state, stat.st_mtime, signature('project', file.stem)
            except (OSError, ValueError, TypeError, RecursionError):
                continue
    except OSError:
        return


def log_state(source, row):
    if not isinstance(row, dict):
        return
    kind = row.get('type')
    if source == 'codex':
        p = row.get('payload')
        if not isinstance(p, dict):
            return
        if kind == 'event_msg':
            return {'task_started': 'thinking', 'user_message': 'thinking',
                    'agent_reasoning': 'thinking', 'exec_command_begin': 'working',
                    'exec_command_end': 'thinking', 'task_complete': 'done',
                    'turn_aborted': 'idle', 'turn_cancelled': 'idle'}.get(p.get('type'))
        if kind == 'response_item':
            if p.get('phase') == 'final_answer':
                return 'done'
            return {'function_call': 'working', 'custom_tool_call': 'working',
                    'function_call_output': 'thinking', 'custom_tool_call_output': 'thinking',
                    'reasoning': 'thinking'}.get(p.get('type'))
    elif source == 'claude':
        msg = row.get('message')
        if row.get('isSidechain') or not isinstance(msg, dict):
            return
        if kind == 'user':
            return 'thinking'
        if kind == 'assistant':
            if msg.get('stop_reason') in ('end_turn', 'stop_sequence'):
                return 'done'
            if msg.get('stop_reason') == 'tool_use':
                return 'working'
            if any(isinstance(x, dict) and x.get('type') == 'tool_use'
                   for x in msg.get('content') or []):
                return 'working'
            return 'thinking'


class LocalSessions:
    """Bounded fallback for local Codex and Claude JSONL, even across midnight."""
    def __init__(self, roots=None, *, enabled=None):
        self.roots = roots
        self.enabled = (os.getenv('XUNER_LOCAL_SESSIONS') == '1'
                        if enabled is None else enabled)
        self.next_scan = 0
        self.cache = {}
        self.active_ids = frozenset()

    def folders(self):
        if self.roots is not None:
            yield from self.roots
            return
        home = Path.home()
        codex = Path(os.getenv('CODEX_HOME') or home / '.codex') / 'sessions'
        claude = Path(os.getenv('CLAUDE_CONFIG_DIR') or home / '.claude') / 'projects'
        for source, base, mask in [('codex', codex, '????/??/??'), ('claude', claude, '*')]:
            try:
                folders = [p for p in base.glob(mask) if p.is_dir() and not p.is_symlink()]
                folders.sort(key=lambda p: p.stat().st_mtime, reverse=True)
                for path in folders[:24]:
                    yield source, path
            except OSError:
                continue

    @staticmethod
    def tail(path, source):
        with path.open('rb') as stream:
            size = stream.seek(0, 2)
            stream.seek(max(0, size - 131072))
            lines = stream.read(131072).splitlines()
        for line in reversed(lines[-60:]):
            try:
                event = log_state(source, json.loads(line))
                if event:
                    return event
            except (ValueError, TypeError, RecursionError):
                pass

    def recent(self, now):
        if not self.enabled:
            return
        if now >= self.next_scan or self.next_scan - now > 5:
            self.next_scan = now + 2.5
            fresh = {}
            for source, directory in self.folders():
                try:
                    for path in directory.glob('rollout-*.jsonl' if source == 'codex' else '*.jsonl'):
                        try:
                            st = path.stat()
                            if not 0 <= now - st.st_mtime < 90 or path.is_symlink() or not path.is_file():
                                continue
                            key = (path, st.st_mtime_ns, st.st_size)
                            state = self.cache[key] if key in self.cache else self.tail(path, source)
                            fresh[key] = state
                        except OSError:
                            continue
                except OSError:
                    continue
            self.cache = fresh
        self.active_ids = frozenset(signature('local', key[0]) for key in self.cache)
        for (path, ns, _), state in self.cache.items():
            at = ns / 1e9
            if state and state != 'idle' and 0 <= now - at < (8 if state in ('done','error') else 90):
                yield state, at, signature('local', path)


sessions = LocalSessions()


def merge(hook, now, activity, active, folder=SIGNALS, logs=sessions):
    candidates = [hook] if hook.state != 'idle' else []
    for state, at, session in project_events(now, folder):
        candidates.append(activity(state, at, at, session, at))
    # Don't let an older log undo a terminal event. A new session can still start.
    if not any(c.state in active for c in candidates):
        cutoff = max([hook.last_active] + [c.at for c in candidates])
        for state, at, session in logs.recent(now):
            if at > cutoff:
                candidates.append(activity(state, at, at, session, at))
    if not candidates:
        return hook
    best = max(candidates, key=lambda x: (x.state in active, x.at))
    return activity(best.state, best.at, best.started, best.session,
                    max(best.at, hook.last_active))

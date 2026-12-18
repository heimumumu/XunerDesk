"""Local status hook. No user prompts, tool arguments or responses are stored."""
import json
import sys

from agent_sync import decode, LABELS
from feeds import agent_event


def publish(payload, source='codex', event=None):
    record = decode(payload, source, event)
    if record is None:
        return False
    key, state, new_turn = record
    agent_event(key, state, new_turn=new_turn)
    return True


def main(args):
    # Keep the original manual API for launchers and other clients.
    if args and args[0] in LABELS:
        key = args[1] if len(args) > 1 else 'manual'
        agent_event(key, args[0])
        return
    if args and (args[0] != '--source' or len(args) not in (2, 3)):
        raise SystemExit('Use agent_hook.py <state> [session] or --source <agent> [event]')
    source = args[1] if args else 'codex'
    event = args[2] if len(args) == 3 else None
    try:
        # Binary input avoids Windows console encoding differences.
        raw = sys.stdin.buffer.read()
        payload = json.loads(raw.decode('utf-8-sig', errors='replace')) if raw.strip() else {}
        publish(payload, source, event)
    except (OSError, ValueError, TypeError, RecursionError, KeyError):
        # A display failure must not block an agent or change permission decisions.
        print('Xuner: unable to record status', file=sys.stderr)
    if source != 'codex':
        print('{}')


if __name__ == '__main__':
    main(sys.argv[1:])

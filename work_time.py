"""Per-session work duration, shared by the USB link and the Agent panel."""
from choreography import ACTIVE
import json


class WorkTime:
    def __init__(self, path=None):
        self.seconds = 0
        self.path = path
        if path is not None:
            try:
                self.seconds = max(0, min(3599999, int(json.loads(path.read_bytes())['seconds'])))
            except (OSError, KeyError, ValueError, TypeError, OverflowError):
                pass
        self._starts = {}
        self._finished = None
        self._live = None

    def _save(self):
        if self.path is not None:
            from feeds import atomic_json
            try:
                atomic_json(self.path, {'seconds': self.seconds})
            except OSError:
                pass

    def update(self, activity, now):
        state, key = activity.state, activity.session
        stamp = activity.at or now
        start = min(activity.started or stamp, stamp)
        if state in ACTIVE:
            # File-based reporters only have the last update time. Keep the
            # first observation across refreshes and overlapping sessions.
            old = self._starts.get(key)
            if old and (start == stamp or start == old[0]):
                start = min(start, old[0])
            self._starts[key] = (start, now)
            self._live = key
            self.seconds = max(0, int(now - start))
        elif state in ('done', 'error'):
            marker = key, stamp
            if self._finished != marker:
                old = self._starts.pop(key, None)
                if old and start == stamp:
                    start = old[0]
                if old or start < stamp:
                    self.seconds = max(0, int(stamp - start))
                    self._save()
                self._finished = marker
            self._live = None
        elif self._live is not None:
            self._save()
            self._starts.pop(self._live, None)
            self._live = None
        self._starts = {k: v for k, v in self._starts.items() if now - v[1] < 1800}
        return self.seconds


def clock_text(seconds):
    hours, rest = divmod(max(0, min(int(seconds), 3599999)), 3600)
    return f'{hours:02d}:{rest // 60:02d}:{rest % 60:02d}'

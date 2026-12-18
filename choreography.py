"""Choose complete character clips from Agent activity and local time."""
from dataclasses import dataclass
import random

FPS = 24
STATES = ('idle', 'thinking', 'working', 'waiting', 'done', 'error')
ACTIVE = frozenset(('thinking', 'working', 'waiting'))
IDLES = tuple(f'idle{i}' for i in range(1, 6))
CLIPS = (*IDLES, 'night', 'work_start', 'work', 'work_long', 'cheers',
         'result_short', 'result_long', 'waiting', 'error', 'toast_a', 'toast_b',
         'drink_low', 'drink_high')
LONG_SECONDS = 600
NIGHT_END_HOUR = 6
IDLE_VARIANT_SECONDS = 60
RESULT_HOLD_SECONDS = 1


@dataclass(frozen=True)
class Appearance:
    state: str
    clip: str
    once: bool
    token: int


class Choreography:
    def __init__(self, opened_at, rng=None):
        self.opened_at = opened_at
        self.rng = rng if rng is not None else random.Random()
        self.appearance = None
        self.identity = None
        self.since = 0.0
        self.result = None
        self.low_idle = None
        self.idle_since = 0.0
        self.drink = None
        self.roll = 0

    def start_drink(self, now):
        if self.drink is None:
            self.drink = (self.rng.choice(('toast_a', 'toast_b')), now, None)
            self.roll = 0

    def _show(self, state, clip, once, identity, now):
        if not self.appearance or (clip, once, identity) != (self.appearance.clip, self.appearance.once, self.identity):
            token = (self.appearance.token + 1) % 2**32 if self.appearance else 1
            self.since = now
            self.identity = identity
        else:
            token = self.appearance.token
        self.appearance = Appearance(state, clip, once, token)
        return self.appearance, int(max(0.0, now - self.since) * FPS)

    def select(self, activity, hour, wall_now, now, count, long_seconds=LONG_SECONDS, cpu=None):
        state = activity.state
        once = False
        if self.drink is not None:
            toast, began, rolled_at = self.drink
            self.low_idle = None
            if now - began < count(toast) / FPS:
                return self._show(state, toast, True, ('drink', began), now)
            if rolled_at is None:
                self.roll = self.rng.randint(1, 10)
                rolled_at = now
                self.drink = toast, began, rolled_at
            clip = 'drink_low' if self.roll <= 5 else 'drink_high'
            if now - rolled_at < count(clip) / FPS + RESULT_HOLD_SECONDS:
                return self._show(state, clip, True, ('drink', began), now)
            self.drink = None
            self.roll = 0
        level = 1 + min(3, (cpu or 0) // 25)
        night = (hour >= 23 or hour < NIGHT_END_HOUR) and wall_now - (activity.last_active or self.opened_at) > 600
        if state != 'idle' or night or level != 1:
            self.low_idle = None
        if state == 'done':
            event = activity.session, activity.at
            if self.result is None or self.result[0] != event:
                self.result = event, now
            elapsed = max(0, now - self.result[1])
            clip = 'cheers' if elapsed < count('cheers') / FPS else (
                'result_long' if activity.at - activity.started > long_seconds else 'result_short')
            once = True
        elif state == 'error':
            clip, once = 'error', True
        elif state == 'waiting':
            clip = 'waiting'
        elif state in ACTIVE:
            elapsed = max(0, wall_now - activity.started)
            clip = 'work_long' if elapsed > LONG_SECONDS else 'work' if elapsed >= 5 else 'work_start'
        elif night:
            clip = 'night'
        else:
            if level == 1:
                if self.low_idle is None or now - self.idle_since >= IDLE_VARIANT_SECONDS:
                    self.low_idle = self.rng.choice(('idle1', 'idle5'))
                    self.idle_since = now
                clip = self.low_idle
            else:
                clip = IDLES[level - 1]
        identity = (activity.session, activity.at if state in ('done', 'error') else activity.started) if state != 'idle' else None
        return self._show(state, clip, once, identity, now)

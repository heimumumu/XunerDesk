"""Windows speaker spectrum, media-session labels and transport for the music page.

No microphone, recordings, album downloads or playback history. The serial thread
only sends a tiny meter packet and a separate, infrequent text bitmap.
"""
import asyncio
import ctypes
from datetime import datetime, timezone
from pathlib import Path
from collections import deque
import struct
import sys
import threading
import time
import zlib

from PIL import Image, ImageDraw
from visual import font, fit_text

SILENT = bytes(25)
KEYS = {'play': 0xb3, 'next': 0xb0, 'prev': 0xb1, 'mute': 0xad}


def transport(action):
    key = KEYS[action]
    ctypes.windll.user32.keybd_event(key, 0, 1, 0)
    ctypes.windll.user32.keybd_event(key, 0, 3, 0)


def render_text(title, artist, album):
    """204x100 antialiased, 4 bits per pixel. The board applies the UI palette."""
    def clean(value):
        return ' '.join((value or '')[:180].split())
    title, artist, album = map(clean, (title, artist, album))
    im = Image.new('L', (204, 100))
    pen = ImageDraw.Draw(im)
    face = font(22, True)
    if face.getlength(title) <= 202:
        pen.text((1, 29), title, font=face, fill=255, anchor='lm')
    else:
        face = font(20, True)
        cut = 1
        while cut < len(title) and face.getlength(title[:cut + 1]) <= 202:
            cut += 1
        space = title.rfind(' ', cut // 2, cut + 1)
        if space > 0:
            cut = space
        pen.text((1, 15), title[:cut], font=face, fill=255, anchor='lm')
        pen.text((1, 41), fit_text(title[cut:].strip(), face, 202), font=face, fill=255, anchor='lm')
    for line, y, size in ((artist, 68, 16), (album, 90, 13)):
        face = font(size, y == 68)
        pen.text((1, y), fit_text(line, face, 202), font=face, fill=255, anchor='lm')
    buf = im.tobytes()
    return bytes((a & 240) | (b >> 4) for a, b in zip(buf[::2], buf[1::2]))


class Spectrum:
    """A Hann-window FFT with a bass transient and an adaptive level floor."""
    def __init__(self, rate):
        import numpy as np
        self.np = np
        self.size = 2048
        self.window = np.hanning(self.size)
        bins = np.geomspace(38, min(15000, rate * .47), 25)
        edges = [1]
        for hz in bins[1:]:
            edges.append(max(edges[-1] + 1, round(hz * self.size / rate)))
        self.slices = list(zip(edges, edges[1:]))
        self.reference = .035
        self.bass = 0.
        self.pulse = 0.

    def measure(self, samples):
        np = self.np
        # Use the louder side, so phase-inverted channels do not cancel.
        audio = samples[:, :2]
        waveform = audio[:, np.argmax((audio * audio).mean(axis=0))]
        fft = np.abs(np.fft.rfft(waveform * self.window)) * (4 / self.size)
        peaks = np.array([fft[lo:hi].max() for lo, hi in self.slices])
        self.reference = max(.002, peaks.max(), self.reference * .973)
        bass = float(np.linalg.norm(peaks[:6])) / self.reference
        kick = max(0., bass - self.bass)
        self.bass += .21 * (bass - self.bass)
        strength = min(1., kick * 1.65 + .22 * bass + .16 * peaks.max() / self.reference)
        self.pulse = max(strength, self.pulse * .73)
        levels = np.clip((20 * np.log10(peaks / self.reference + 1e-8) + 39) / 39, 0, 1)
        if peaks.max() < .00003:
            return SILENT
        return bytes([int(self.pulse * 255)]) + (levels * 255).astype('uint8').tobytes()


def capture(link):
    """Only ever open the WASAPI loopback endpoint for the default output."""
    import numpy as np
    import pyaudiowpatch as pa
    with pa.PyAudio() as audio:
        device = audio.get_default_wasapi_loopback()
        if not device['isLoopbackDevice']:
            raise OSError('No speaker loopback endpoint')
        channels = device['maxInputChannels']
        rate = int(device['defaultSampleRate'])
        analyzer = Spectrum(rate)
        pending = np.zeros((analyzer.size, channels), dtype=np.float32)
        stream = audio.open(format=pa.paFloat32, rate=rate, channels=channels, input=True,
                            input_device_index=device['index'], frames_per_buffer=1024)
        link.audio_state = '已连接扬声器'
        revision = link.endpoint_revision
        try:
            while link.active.is_set() and not link.stop.is_set() and revision == link.endpoint_revision:
                if not stream.is_active():
                    raise OSError('Loopback device changed')
                count = stream.get_read_available()
                if count < 1024:
                    time.sleep(.008)
                    continue
                raw = stream.read(min(count, 8192), exception_on_overflow=False)
                frames = np.frombuffer(raw, np.float32).reshape(-1, channels)[-analyzer.size:]
                n = len(frames)
                if n < analyzer.size:
                    pending[:-n] = pending[n:]
                pending[-n:] = frames
                link.spectrum = time.monotonic(), analyzer.measure(pending)
        finally:
            stream.close()


class Session:
    """Read the active Windows session, with the controller project's NetEase fallback."""
    def __init__(self):
        self.manager = None
        self.cloud = None
        self.next_check = 0.
        self.has_cloud = False

    async def read(self):
        from winsdk.windows.media.control import (
            GlobalSystemMediaTransportControlsSessionManager as Manager,
            GlobalSystemMediaTransportControlsSessionPlaybackStatus as Status)
        if self.manager is None:
            self.manager = await Manager.request_async()
        selected = self.manager.get_current_session()
        playing = lambda s: s and s.get_playback_info().playback_status == Status.PLAYING
        if not playing(selected):
            selected = next((s for s in self.manager.get_sessions() if playing(s)), selected)
        if not playing(selected):
            try:
                if time.monotonic() >= self.next_check:
                    import psutil
                    self.next_check = time.monotonic() + 4
                    self.has_cloud = any((p.info['name'] or '').lower() == 'cloudmusic.exe'
                                         for p in psutil.process_iter(['name']))
                if self.has_cloud:
                    from music_cloud import CloudMusicReader
                    if self.cloud is None:
                        self.cloud = CloudMusicReader()
                    info, (active, pos, dur) = self.cloud.read()
                    if info:
                        return (info['title'], info['artist'], '网易云音乐'), (1 if active else 2, pos, dur)
            except Exception:
                self.cloud = None
        if not selected:
            return None, (0, 0, 0)
        props = await selected.try_get_media_properties_async()
        if not props or not props.title:
            return None, (0, 0, 0)
        active = playing(selected)
        timeline = selected.get_timeline_properties()
        pos = (timeline.position - timeline.start_time).total_seconds()
        dur = (timeline.end_time - timeline.start_time).total_seconds()
        if active and dur > 0:
            elapsed = (datetime.now(timezone.utc) - timeline.last_updated_time).total_seconds()
            if 0 < elapsed < dur:
                pos += elapsed
        dur = max(0, min(int(dur), 65535))
        pos = max(0, min(int(pos), dur or 65535))
        return (props.title, props.artist, props.album_title), (1 if active else 2, pos, dur)


class MusicLink:
    def __init__(self, stop):
        self.stop = stop
        self.active = threading.Event()
        self.page = self.request = None
        self.audio_state = ''
        self.spectrum = (0, SILENT)
        self.track = (0, 0, 0)
        self.text = None
        self.volume = 255
        self.endpoint_revision = 0
        self.actions = deque(maxlen=12)
        self.started = False

    def set_page(self, page):
        if self.page == page:
            return
        self.page = page
        if page == 1:
            self.active.set()
            if not self.started:
                self.started = True
                for job in (self._audio, self._media):
                    threading.Thread(target=job, daemon=True, name=job.__name__).start()
        else:
            self.active.clear()
            self.actions.clear()
            self.spectrum = (0, SILENT)
            self.text = None
            self.track = (0, 0, 0)
            self.audio_state = ''
            if page is None:
                self.request = None

    def packet(self):
        at, spectrum = self.spectrum
        if time.monotonic() - at > .18:
            spectrum = SILENT
        status, position, duration = self.track
        if not status and spectrum != SILENT:
            status = 3
        return struct.pack('<BBHH', status, self.volume, position, duration) + spectrum

    def _audio(self):
        while not self.stop.is_set():
            if self.active.wait(.3):
                try:
                    capture(self)
                except Exception:
                    self.audio_state = '扬声器不可用，正在重连'
                    self.stop.wait(2)

    def _media(self):
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            while not self.stop.is_set():
                if not self.active.wait(.3):
                    continue
                try:
                    loop.run_until_complete(self._monitor())
                except Exception:
                    self.stop.wait(1)
        finally:
            loop.close()

    async def _monitor(self):
        session = Session()
        last = None
        speaker = endpoint = None
        poll_track = poll_volume = 0
        while self.active.is_set() and not self.stop.is_set():
            now = time.monotonic()
            while self.actions:
                verb, value = self.actions.popleft()
                if verb == 'volume' and endpoint is not None and 0 <= value <= 100:
                    endpoint.SetMasterVolumeLevelScalar(value / 100, None)
                    endpoint.SetMute(False, None)
                elif verb in KEYS:
                    transport(verb)
                poll_track = poll_volume = 0
            if now >= poll_volume:
                poll_volume = now + .35
                try:
                    from pycaw.pycaw import AudioUtilities
                    device = AudioUtilities.GetSpeakers()
                    if speaker != device.id:
                        if speaker is not None:
                            self.endpoint_revision += 1
                        endpoint = device.EndpointVolume
                        speaker = device.id
                    self.volume = 101 if endpoint.GetMute() else round(endpoint.GetMasterVolumeLevelScalar()*100)
                except Exception:
                    speaker = endpoint = None
                    self.volume = 255
            if now >= poll_track:
                poll_track = now + .6
                try:
                    metadata, track = await asyncio.wait_for(session.read(), 1.6)
                except Exception:
                    session = Session()
                    metadata, track = None, (0, 0, 0)
                if not self.active.is_set():
                    return
                self.track = track
                if metadata != last or (self.text is None and metadata):
                    last = metadata
                    if metadata:
                        tile = render_text(*metadata)
                        self.text = (zlib.crc32(tile), tile)
                    else:
                        self.text = None
            await asyncio.sleep(.045)

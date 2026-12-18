"""Offline music tests. Never open audio hardware or send media keys."""
import struct
from pathlib import Path
import threading
import unittest
import zlib
from unittest.mock import Mock, patch

from choreography import Appearance
from device import packet, session
from music_link import MusicLink, SILENT, Spectrum, render_text


class TestMusic(unittest.TestCase):
    def test_music_art(self):
        art = (Path(__file__).parent / 'firmware/main/music.bin').read_bytes()
        offsets = struct.unpack_from('<15I', art)
        self.assertEqual((offsets[0], offsets[-1]), (60, len(art)))
        parts = [art[a:b] for a, b in zip(offsets, offsets[1:])]
        self.assertEqual(len(parts[0]), 480 * 320 * 2)
        for i in (3, 4):
            self.assertEqual(len(zlib.decompress(parts[i])), 204 * 100 * 2)
        self.assertEqual(len(parts),14)  # interface only

    def test_spectrum(self):
        import numpy as np
        t = np.arange(2048) / 48000
        analyzer = Spectrum(48000)
        self.assertEqual(analyzer.measure(np.zeros((2048,2))), SILENT)
        def tone(hz):
            wave = np.sin(t * 2 * np.pi * hz) * .2
            return analyzer.measure(np.stack((wave,-wave),axis=1))
        low, high = tone(88),tone(6200)
        self.assertEqual(len(low),25)
        self.assertGreater(low[0],high[0])
        self.assertLess(np.argmax(list(low[1:])),6)
        self.assertGreater(np.argmax(list(high[1:])),15)

    def test_text(self):
        for text in ('一首歌','很长的歌曲名称 · Live ' * 40,'Title / 2026'):
            pixels = render_text(text,'歌手','专辑')
            self.assertEqual(len(pixels), 10200)
            self.assertTrue(any(pixels))

    def test_meters_expire(self):
        m = MusicLink(threading.Event())
        m.spectrum = (10, bytes([180])*25)
        m.track = (1, 5, 70)
        with patch('music_link.time.monotonic',return_value=10.02):
            self.assertEqual(m.packet(),struct.pack('<BBHH',1,255,5,70)+bytes([180])*25)
        with patch('music_link.time.monotonic',return_value=11):
            self.assertEqual(m.packet()[6:], SILENT)

    def test_link(self):
        for page in (None, 0, 1):
            stop,port=Mock(),Mock()
            port.in_waiting=256
            port.read.return_value=(b'XUNER4 50 10 0 00000000 0 0 0 4 0\n' +
                                    (b'' if page is None else f'XUNER_MUSIC {page} 00000000\n'.encode()) +
                                    b'XUNER_KEY 9 next 0\n')
            stop.is_set.side_effect=[False, False, False, True]
            m=MusicLink(threading.Event())
            m.started=True  # No real speaker or media thread.
            view=(Appearance('idle','idle1',False,1),None,4,0,9)
            with patch('device.time.monotonic',return_value=100):
                session(port,lambda:view,lambda _:None,stop,lambda:None,m)
            calls=[call.args[0] for call in port.write.call_args_list]
            self.assertEqual(packet(10,m.packet()) in calls,page==1)
            self.assertEqual(list(m.actions),[('next',0)] if page==1 else [])
            m.set_page(None)
            self.assertFalse(m.active.is_set())
            self.assertFalse(m.actions)

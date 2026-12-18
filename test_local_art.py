"""Synthetic local-only samples. No bundled clips, serial port or credentials."""
import struct
import unittest
import zlib
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image
from choreography import Choreography
from local_art import NAMES, SLOTS, sources, portrait_still
from pack_screen import make_pack


def frame(pack, slot):
    start,count=struct.unpack_from('<II',pack,8+SLOTS.index(slot)*8)
    pos=start+512+(count+1)*4
    end=struct.unpack_from('<I',pack,start+516)[0]
    return start,count,zlib.decompress(pack[pos:pos+end])


class LocalMedia(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)

    def test_blank(self):
        self.assertIsNone(portrait_still(self.folder))
        pack=make_pack(self.folder)
        self.assertEqual(pack[:8],b'XUNER06\0')
        for slot in SLOTS:
            _,count,raw=frame(pack,slot)
            self.assertEqual(count,1)
            if slot.startswith('music'):
                self.assertEqual(raw,b'\xff'*212*212)
            else:
                self.assertEqual(len(raw),228*244)

    def test_work_pair(self):
        Image.new('RGB',(64,64),'red').save(self.folder/'工作1.png')
        Image.new('RGBA',(64,64),'blue').save(self.folder/'工作2.png')
        paths,_=sources(self.folder)
        pack=make_pack(self.folder)
        self.assertEqual(frame(pack,'work_long'),frame(pack,'work'))
        self.assertNotEqual(frame(pack,'work_start')[0],frame(pack,'work')[0])
        self.assertEqual(frame(pack,'music1'),frame(pack,'music3'))
        for state in ('thinking','working'):
            c=Choreography(0)
            for t,expected in ((0,1),(4.9,1),(5,2),(600,2),(601,2)):
                activity=SimpleNamespace(state=state,started=0,at=0,session='demo')
                look,_=c.select(activity,12,t,t,lambda _:24)
                self.assertEqual(paths[look.clip].stem,'工作'+str(expected))

    def test_names(self):
        for name in NAMES:
            (self.folder/(name+'.mp4')).touch()
        lookup,_=sources(self.folder)
        self.assertEqual([lookup[s].stem for s in SLOTS],list(NAMES))
        self.assertEqual(len(set(lookup.values())),22)
        Image.new('RGBA',(64,64),'red').save(self.folder/'立绘.png')
        self.assertIsNotNone(portrait_still(self.folder))

    def test_bad_and_oversize(self):
        (self.folder/'工作1.png').write_bytes(b'broken')
        with self.assertRaisesRegex(ValueError,'工作1'):
            make_pack(self.folder)
        with patch('pack_screen.MAX_SIZE',100):
            with self.assertRaisesRegex(ValueError,'空间'):
                make_pack(None)

    def test_different_durations(self):
        a,b=[Image.new('RGB',(48,48),color) for color in ('red','blue')]
        a.save(self.folder/'举杯1.gif',save_all=True,append_images=[b],duration=250)
        pack=make_pack(self.folder)
        self.assertEqual(frame(pack,'toast_a')[1],12)
        self.assertEqual(frame(pack,'toast_b'),frame(pack,'toast_a'))

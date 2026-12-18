"""Run with the packaged interpreter. This test never opens real serial hardware."""
from pathlib import Path
import tempfile
from types import SimpleNamespace
from unittest.mock import patch
import screen_setup as s

mac='123456789abc'
dev=('COM99',mac)
parts=s.images()
assert s.plan(b'\xff'*s.SIZE, parts)==[(i,parts[i]) for i in (s.ART,s.APP,s.TABLE,0)]
class Tool:
    CHIP_NAME='ESP32-S3'
    secure_download_mode=False
    def __init__(self):
        self.flash=bytearray(b'\xff'*s.SIZE)
        self.writes=[]
        self.resets=0
        self.checks=0
        self.size='16MB'
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def detect_chip(self,*args,**kwargs):return self
    def get_secure_boot_enabled(self):return False
    def get_flash_encryption_enabled(self):return False
    def read_mac(self):return bytes.fromhex(mac)
    def run_stub(self,c):return c
    def change_baud(self,b):pass
    def attach_flash(self,c):pass
    def detect_flash_size(self,c):return self.size
    def read_flash(self,c,a,n,output,no_progress):
        Path(output).write_bytes(self.flash[a:a+n])
    def verify_flash(self,c,images):
        for a,data in images:assert data==self.flash[a:a+len(data)]
        self.checks+=1
    def write_flash(self,c,images):
        assert self.checks
        for a,data in images:
            self.flash[a:a+len(data)]=data
            self.writes.append(a)
    def reset_chip(self,c):self.resets+=1

def run(tool,yes=True):
    with tempfile.TemporaryDirectory() as tmp,patch.object(s,'target',return_value=dev):
        return s.program(dev,lambda x:None,lambda *args:yes,tool,Path(tmp),directory=None)
def refuse(fn):
    try:fn()
    except s.SetupError:return
    raise AssertionError('should refuse')
port=SimpleNamespace(vid=0x303a,pid=0x1001,device='COM99',serial_number=mac)
for ports in ([],[port,port]):
    with patch.object(s,'comports',return_value=ports):refuse(s.target)
with patch.object(s,'comports',return_value=[port]):assert s.target()==dev
for attr,val in [('CHIP_NAME','ESP32'),('secure_download_mode',True),('size','8MB'),
                 ('get_secure_boot_enabled',lambda:True),('get_flash_encryption_enabled',lambda:True),
                 ('read_mac',lambda:bytes(6))]:
    tool=Tool()
    setattr(tool,attr,val)
    refuse(lambda:run(tool))
    assert not tool.writes and tool.resets==1
tool=Tool()
with patch.object(tool,'verify_flash',side_effect=s.SetupError('bad backup')):
    refuse(lambda:run(tool))
assert not tool.writes
assert '取消' in run(tool,False) and not tool.writes
assert '校验' in run(tool) and tool.writes==[0,s.TABLE,s.APP,s.ART]
tool.writes.clear()
assert '无需写入' in run(tool) and not tool.writes
tool.flash[s.APP+16]^=1
assert '校验' in run(tool) and tool.writes==[s.APP]
print('PASS: backup, no write on cancel/error, new board, unchanged, application only')


# Changing a local file must update only ART and must not mutate the public pack.
from PIL import Image
with tempfile.TemporaryDirectory() as tmp, patch.object(s,'target',return_value=dev):
    folder=Path(tmp)/'clips'
    folder.mkdir()
    def apply():
        return s.program(dev,lambda _:None,lambda *_:True,tool,Path(tmp),folder)
    Image.new('RGBA',(48,48),'red').save(folder/'工作1.png')
    Image.new('RGBA',(48,48),'blue').save(folder/'工作2.png')
    tool.writes.clear()
    assert '校验' in apply() and tool.writes==[s.ART]
    tool.writes.clear()
    assert '无需写入' in apply() and not tool.writes
    (folder/'工作2.png').write_bytes(b'invalid')
    refuse(apply)
    assert not tool.writes and s.images()==parts
print('PASS: local art update only, repeat, invalid input and no changes to distribution')

"""No board, saved password or real WLAN is necessary for these transport tests."""
import hmac
import socket
import struct
import unittest
from unittest.mock import Mock,patch

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

import device
import wireless as w


class Endpoint:
    def __init__(self):
        self.hello=b'XUW1'+bytes(range(16))
        self.pending=bytearray(self.hello)
        self.closed=False
        self.key=bytes(range(32))
        self.aes=None
        self.out=[]
    def settimeout(self,value):pass
    def setsockopt(self,*args):pass
    def close(self):self.closed=True
    def recv(self,n):
        n=min(7,n)
        if not self.pending:raise socket.timeout()
        data=bytes(self.pending[:n])
        del self.pending[:n]
        return data
    def notify(self,text,index):
        prefix=struct.pack('<H',len(text))
        self.pending.extend(prefix+self.aes.encrypt(b'XS2B'+index.to_bytes(8,'little'),text,prefix))
    def sendall(self,buf):
        if self.aes is None:
            self.aes=AESGCM(hmac.digest(self.key,self.hello+buf,'sha256'))
            self.notify(w.PROOF,0)
        else:
            self.out.append(self.aes.decrypt(b'XS2P'+len(self.out).to_bytes(8,'little'),buf[2:],buf[:2]))


class WiFiTests(unittest.TestCase):
    def setUp(self):
        self.peer=Endpoint()
        p=patch('wireless.socket.create_connection',return_value=self.peer)
        p.start()
        self.addCleanup(p.stop)

    def open(self):
        return w.WirelessPort('192.168.1.20',self.peer.key)

    def test_encrypted_frames(self):
        with self.open() as conn:
            self.peer.notify(b'XUNER_CLOCK\n',1)
            self.assertEqual(conn.read(256),b'XUNER_CLOCK\n')
            data=bytes(192*61*2)
            device.send_tile(conn,3,data)
            device.send_tile(conn,11,bytes(10200))
            conn.write(device.packet(6,struct.pack('<I',195)))
            self.assertEqual(self.peer.out,[device.packet(3,data),device.packet(11,bytes(10200)),
                                             device.packet(6,struct.pack('<I',195))])
        self.assertTrue(self.peer.closed)

    def test_wrong_pairing(self):
        with self.assertRaises(OSError):w.WirelessPort('192.168.1.20',bytes(32))
        self.assertTrue(self.peer.closed)
        self.assertFalse(self.peer.out)

    def test_replay(self):
        with self.open() as conn:
            self.peer.notify(b'XUNER_TAP 2\n',1)
            replay=bytes(self.peer.pending)
            conn.read(256)
            self.peer.pending.extend(replay)
            with self.assertRaises(OSError):conn.read(256)

    def test_tampered_record(self):
        with self.open() as conn:
            self.peer.notify(b'XUNER_KEY 5 next 0\n',1)
            self.peer.pending[-1]^=1
            with self.assertRaises(OSError):conn.read(256)

    def test_utf8_pairing_limits(self):
        raw=w.credentials('小屏','12345678',bytes(32))
        self.assertEqual(raw[:2],bytes((6,8)))
        for ssid,pw in [('', '12345678'),('长'*11,'12345678'),('a','short'),('a','a'*64)]:
            with self.assertRaises(ValueError):w.credentials(ssid,pw,bytes(32))

    def test_no_password_sent_to_legacy(self):
        serial=Mock()
        with patch('wireless.time.monotonic',side_effect=[0,3]):
            with self.assertRaises(OSError):w.provision(serial,'name','12345678')
        serial.write.assert_called_once_with(device.packet(14))

    def test_discovery_replaces_stale_ip(self):
        with patch('wireless.WirelessPort',side_effect=[OSError(),self.peer]), \
             patch('wireless.discover',return_value=['192.168.1.21']),patch('wireless.remember') as save:
            self.assertIs(w.connect((self.peer.key,'192.168.1.20')),self.peer)
            save.assert_called_once_with(self.peer.key,'192.168.1.21')

    def test_usb_fallback(self):
        import threading
        stop=threading.Event()
        port=Mock()
        with patch('wireless.pairing',return_value=(self.peer.key,'')), \
             patch('wireless.connect',side_effect=OSError()), \
             patch('device.device_ports',return_value=['COM99']), \
             patch('device.open_port') as p,patch('device.session',side_effect=lambda *args:stop.set()):
            p.return_value.__enter__.return_value=port
            device.run_link(lambda:None,lambda x:None,stop)
            p.assert_called_once_with('COM99')

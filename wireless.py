"""USB-only pairing and authenticated, encrypted local TCP transport for XUNER4."""
import base64
import hashlib
import hmac
import ipaddress
import json
import os
import re
import socket
import struct
import time

from feeds import DATA, atomic_json, protect

PAIRING = DATA / 'wireless.json'
PORT = 38471
STATUS = re.compile(rb'XUNER_NET ([0-3]) ([0-9.]+) (\d+) ([01])')
PROOF = b'XUNER_SECURE\n'


def pairing():
    try:
        info = json.loads(PAIRING.read_bytes())
        key = protect(base64.b64decode(info['sealed']), decrypt=True)
        if len(key) == 32:
            return key, info.get('address', '')
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return None


def remember(key, address):
    atomic_json(PAIRING, dict(sealed=base64.b64encode(protect(key)).decode('ascii'), address=address))


def credentials(ssid, password, key):
    a, b = ssid.encode('utf8'), password.encode('utf8')
    if not 1 <= len(a) <= 32 or b'\0' in a:
        raise ValueError('Wi-Fi 名称长度需为 1 至 32 字节。')
    if not 8 <= len(b) <= 63 or b'\0' in b:
        raise ValueError('请使用 8 至 63 字节的 WPA2 个人网络密码。')
    if len(key) != 32:
        raise ValueError('配对密钥无效。')
    return bytes([len(a), len(b)]) + key + a + b


def control(port, kind=14, payload=b'', wait=1.2):
    from device import packet
    port.write(packet(kind, payload))
    until = time.monotonic() + wait
    while time.monotonic() < until:
        match = STATUS.fullmatch(port.readline().strip())
        if match:
            return int(match[1]), match[2].decode('ascii'), int(match[3]), bool(int(match[4]))
    raise OSError('未收到无线功能应答，请确认已通过 USB 接入并更新小屏固件。')


def provision(port, ssid, password, update=lambda text: None):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    key = AESGCM.generate_key(bit_length=256)
    payload = credentials(ssid, password, key)
    port.reset_input_buffer()
    control(port)  # Never transmit credentials to a legacy serial device.
    state, ip, reason, _ = control(port, 15, payload, 5)
    if state not in (1, 2):
        raise OSError('小屏无法保存网络，请检查设备后重试。')
    remember(key, '')
    update('已写入小屏，正在连接 2.4 GHz Wi-Fi…')
    until = time.monotonic() + 24
    while time.monotonic() < until:
        if state == 2:
            remember(key, ip)
            update('小屏已接入网络，正在验证加密连接…')
            with WirelessPort(ip, key, timeout=2):
                return ip
        time.sleep(.6)
        state, ip, reason, _ = control(port)
    issue = {201: '未发现这个 2.4 GHz 网络', 202: '认证失败，请核对密码',
             204: '连接握手超时，请核对密码', 15: '认证超时，请核对密码'}
    raise OSError(issue.get(reason, f'小屏尚未连上路由器（{reason}），请核对网络和密码。'))


def forget(port):
    if control(port, 16, wait=3)[0] != 0:
        raise OSError('小屏未确认清除配对。')
    PAIRING.unlink(missing_ok=True)


def networks():
    import psutil
    for addresses in psutil.net_if_addrs().values():
        for item in addresses:
            if item.family == socket.AF_INET and item.netmask:
                try:
                    addr = ipaddress.ip_interface(f'{item.address}/{item.netmask}')
                    if addr.ip.is_private and not addr.ip.is_loopback and not addr.ip.is_link_local:
                        yield addr
                except ValueError:
                    continue


def discover(wait=.45):
    nonce = os.urandom(16)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
        udp.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        nets = set(a.network for a in networks() if a.network.prefixlen < 31)
        for net in nets:
            try:
                udp.sendto(b'XUD1'+nonce, (str(net.broadcast_address), PORT))
            except OSError:
                continue
        end = time.monotonic()+wait
        found = set()
        while (left := end-time.monotonic()) > 0:
            udp.settimeout(left)
            try:
                reply, (ip, port) = udp.recvfrom(128)
            except OSError:
                break
            if (reply == b'XUA1'+nonce and port == PORT and ip not in found
                    and any(ipaddress.ip_address(ip) in net for net in nets)):
                found.add(ip)
                yield ip
                if len(found) >= 4:
                    break


class WirelessPort:
    port = 'Wi-Fi'
    timeout = .09
    wireless = True

    def __init__(self, address, key, timeout=1.1):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        self.address = str(ipaddress.IPv4Address(address))
        self.tx = self.rx = 0
        self.buf = bytearray()
        self.output = bytearray()
        self.sock = socket.create_connection((self.address, PORT), timeout=timeout)
        try:
            self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            end = time.monotonic()+timeout
            self._fill(20, end)
            hello = bytes(self.buf[:20])
            del self.buf[:20]
            if hello[:4] != b'XUW1':
                raise OSError('小屏身份不符')
            random = os.urandom(16)
            self.aes = AESGCM(hmac.digest(key, hello+random, hashlib.sha256))
            self.sock.sendall(random)
            if self._record(end) != PROOF:
                raise OSError('小屏配对验证失败')
        except BaseException:
            self.sock.close()
            raise

    def _fill(self, length, end):
        while len(self.buf) < length:
            left = end-time.monotonic()
            if left <= 0:
                raise TimeoutError('无线响应超时')
            self.sock.settimeout(left)
            data = self.sock.recv(4096)
            if not data:
                raise ConnectionError('无线已断开')
            self.buf.extend(data)

    def _record(self, end):
        from cryptography.exceptions import InvalidTag
        self._fill(2, end)
        size = int.from_bytes(self.buf[:2], 'little')
        if size > 192:
            raise OSError('无线数据长度异常')
        self._fill(size+18, end)
        try:
            plain = self.aes.decrypt(b'XS2B'+struct.pack('<Q',self.rx),
                                     bytes(self.buf[2:size+18]), bytes(self.buf[:2]))
        except InvalidTag:
            raise OSError('无线配对验证失败，请通过 USB 重新配对。') from None
        self.rx += 1
        del self.buf[:size+18]
        return plain

    @property
    def in_waiting(self):
        return len(self.output) or 256

    def read(self, count):
        if not self.output:
            try:
                self.output.extend(self._record(time.monotonic()+self.timeout))
            except TimeoutError:
                return b''
        data = bytes(self.output[:count])
        del self.output[:count]
        return data

    def write(self, packet):
        header = struct.pack('<H',len(packet))
        msg = self.aes.encrypt(b'XS2P'+struct.pack('<Q',self.tx),packet,header)
        self.tx += 1
        self.sock.settimeout(1.2)
        self.sock.sendall(header+msg)
        return len(packet)

    def __enter__(self):
        return self

    def __exit__(self,*args):
        self.sock.close()


def connect(pair):
    key, last = pair
    if last:
        try:
            return WirelessPort(last, key)
        except (ValueError, OSError):
            pass
    for address in discover():
        try:
            port = WirelessPort(address, key)
        except (OSError, ValueError):
            continue
        try:
            remember(key,address)
        except OSError:
            pass
        return port
    return None

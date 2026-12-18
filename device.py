"""XUNER4 over USB or a paired local Wi-Fi connection. Animations stay on board."""
import re
import struct
import time
import zlib
from datetime import datetime

import serial
from serial.tools.list_ports import comports

from choreography import CLIPS, STATES
from screen_art import panel_pixels, quota_tile

REPLY = re.compile(rb'XUNER([234]) (\d+) (\d+) ([0-5]) ([0-9a-f]{8})(?: (\d+) (\d+))?(?: (\d+) (\d+) (\d+))?\r?$')
TAP = re.compile(rb'XUNER_TAP (\d+)\r?$')
PAGE = re.compile(rb'XUNER_MUSIC ([01]) ([0-9a-f]{8})\r?$')
MEDIA_KEY = re.compile(rb'XUNER_KEY (\d{1,10}) (play|prev|next|volume|mute) (\d{1,3})\r?$')


def packet(kind, payload=b''):
    return struct.pack('<4sBHI', b'XS2!', kind, len(payload), zlib.crc32(payload)) + payload


def local_millis(local):
    """Milliseconds since local midnight, independent of the board's timezone."""
    return ((local.hour * 60 + local.minute) * 60 + local.second) * 1000 + local.microsecond // 1000


def device_ports(configured=''):
    if configured:
        return [configured]
    return [port.device for port in comports() if (port.vid, port.pid) == (0x303a, 0x1001)]


def open_port(name):
    port = serial.Serial(baudrate=115200, timeout=.09, write_timeout=.8)
    port.dtr = False
    port.rts = False
    port.port = name
    port.open()
    return port


def send_quota(port, bitmap):
    send_tile(port, 3, bitmap)


def send_tile(port, kind, bitmap):
    data = packet(kind, bitmap)
    if getattr(port, "wireless", False):
        port.write(data)
        return
    # The ESP32 consumes USB RX between LCD DMA submissions. Leave room in its
    # input ring while a portrait is being drawn.
    for offset in range(0, len(data), 768):
        part = data[offset:offset + 768]
        if port.write(part) != len(part):
            raise serial.SerialTimeoutException('Incomplete bitmap transfer')
        if offset + len(part) < len(data):
            time.sleep(.009)


def session(port, get_state, announce, stop, on_drink, music=None, upgrade=None, counts=None):
    incoming = bytearray()
    ready = False
    sent = (None, None, None, None)
    last_ping = 0
    last_seen = time.monotonic()
    next_upgrade = last_seen + 12
    last_stats = None
    version = 2
    last_touch = None
    clock_supported = False
    last_clock = None
    time_supported = False
    next_sync = 0
    last_command = None
    tile_crc = 0
    next_meter = next_tile = 0

    while not stop.is_set():
        now = time.monotonic()
        if upgrade and now >= next_upgrade:
            next_upgrade = now + 15
            candidate = upgrade()
            if candidate is not None:
                return candidate
        if now - last_seen > (5 if ready else 1.5):
            return
        if now - last_ping >= (1.5 if ready else .25):
            port.write(packet(1))
            last_ping = now
        incoming.extend(port.read(min(256, max(port.in_waiting, 1))))
        while b'\n' in incoming:
            line, _, rest = incoming.partition(b'\n')
            incoming[:] = rest
            if counts is not None and line.startswith(b'XUNER_LENGTHS '):
                fields = line.split()[1:]
                if len(fields)==5 and all(v.isdigit() and len(v)<=3 and 1<=int(v)<=144 for v in fields):
                    counts.update(zip(('cheers','toast_a','toast_b','drink_low','drink_high'),map(int,fields)))
                continue
            if line.strip() == b'XUNER_CLOCK':
                clock_supported = True
                continue
            if line.strip() == b'XUNER_TIME':
                time_supported = True
                continue
            if music is not None and (page := PAGE.fullmatch(line)):
                number = int(page[1])
                if number != music.page:
                    next_tile = now + .15
                    port.timeout = .012 if number else .09
                    music.set_page(number)
                tile_crc = int(page[2], 16)
                continue
            if music is not None and (key := MEDIA_KEY.fullmatch(line)):
                if ready and music.page == 1 and last_command != key[1]:
                    last_command = key[1]
                    music.actions.append((key[2].decode('ascii'), int(key[3])))
                continue
            if touch := TAP.fullmatch(line):
                number = int(touch[1])
                if number != last_touch:
                    last_touch = number
                    on_drink()
                continue
            match = REPLY.fullmatch(line)
            if not match:
                continue
            version, count = int(match[1]), int(match[2])
            if last_stats and count < last_stats[1]:
                sent = (None, None, None, None)
                last_touch = None
                next_sync = 0
                last_command = None
            if match[8] is not None:
                number = int(match[8])
                if last_touch is not None and number != last_touch:
                    on_drink()
                last_touch = number
            if last_stats and count > last_stats[1]:
                measured = (count - last_stats[1]) / max(.01, now - last_stats[0])
                announce(f'{port.port} · 板载播放 {round(measured)} 帧/秒')
            else:
                announce(f'{port.port} · 醺儿状态屏已连接')
            last_stats = now, count
            ready = True
            last_seen = now
        if len(incoming) > 256:
            incoming.clear()
        if not ready or (view := get_state()) is None:
            continue
        if time_supported and now >= next_sync:
            port.write(packet(8, struct.pack('<I', local_millis(datetime.now()))))
            next_sync = now + 30
        if music is not None and music.page is not None:
            if music.request is not None:
                target, music.request = music.request, None
                port.write(packet(12, bytes([target])))
            if music.page == 1:
                if now >= next_meter:
                    port.write(packet(10, music.packet()))
                    next_meter = now + .032
                checksum, bitmap = music.text or (0, b'')
                if now >= next_tile and checksum != tile_crc:
                    send_tile(port, 11, bitmap)
                    next_tile = now + 1
        appearance, balance, cpu, roll = view[:4]
        seconds = view[4] if len(view) > 4 else 0
        if version >= 3 and appearance != sent[0]:
            clip = CLIPS.index(appearance.clip)
            if version == 3 and clip >= 14:
                clip = 9
            payload = struct.pack('<BBBI', STATES.index(appearance.state), clip, appearance.once, appearance.token)
            port.write(packet(4, payload))
        elif version == 2 and (sent[0] is None or appearance.state != sent[0].state):
            port.write(packet(2, bytes((STATES.index(appearance.state),))))
        if balance != sent[1]:
            send_quota(port, panel_pixels(quota_tile(balance)))
        if version >= 4 and (sent[0] is None or (cpu, roll) != sent[2:4]):
            port.write(packet(5, bytes((255 if cpu is None else cpu, roll))))
        if clock_supported and (sent[0] is None or last_clock != seconds):
            port.write(packet(6, struct.pack('<I', min(3599999, max(0, seconds)))))
            last_clock = seconds
        sent = view


def run_link(get_state, announce, stop, configured_port='', on_drink=lambda: None, music=None, counts=None):
    import wireless
    def try_wifi():
        if configured_port or stop.is_set():
            return None
        pair = wireless.pairing()
        if pair:
            try:
                return wireless.connect(pair)
            except (ImportError, OSError, ValueError):
                pass
        return None

    candidate = None
    while not stop.is_set():
        if candidate is None:
            announce('等待连接醺儿状态屏')
            candidate = try_wifi()
        if candidate is not None:
            try:
                with candidate as port:
                    session(port, get_state, announce, stop, on_drink, music, counts=counts)
            except (OSError, ValueError):
                pass
            finally:
                candidate = None
                if music is not None:
                    music.set_page(None)
            if stop.is_set():
                return
        for name in device_ports(configured_port):
            if stop.is_set():
                return
            try:
                with open_port(name) as port:
                    candidate = session(port, get_state, announce, stop, on_drink, music,
                                        try_wifi if not configured_port and wireless.PAIRING.exists() else None, counts)
                    if candidate is not None:
                        break
            except (OSError, ValueError, serial.SerialException) as error:
                if configured_port:
                    announce(f'{name} · {error}')
            finally:
                if music is not None:
                    music.set_page(None)
        if candidate is None:
            stop.wait(1.5)
    if candidate is not None:
        candidate.sock.close()

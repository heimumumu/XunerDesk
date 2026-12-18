"""Validate local build outputs before staging. No serial devices are accessed."""
import json
from pathlib import Path
import struct


def require(ok, message):
    if not ok:
        raise ValueError(message)


def inspect_build(build: Path, assets: Path, root: Path) -> Path:
    meta = json.loads((build / 'flasher_args.json').read_bytes())
    require(meta['extra_esptool_args']['chip'] == 'esp32s3' and
            meta['flash_settings']['flash_size'] == '16MB', 'Expected ESP32-S3 with 16 MB flash')
    files = {int(k, 0): (build / v).resolve() for k, v in meta['flash_files'].items()}
    require(all(f.is_relative_to(build) for f in files.values()), 'Build path outside output directory')
    require(files[0] == build / 'bootloader/bootloader.bin' and
            files[0x8000] == build / 'partition_table/partition-table.bin' and
            files[0x10000] == (build / meta['app']['file']).resolve(), 'Unexpected flash layout')
    table = files[0x8000].read_bytes()
    require(len(table) == 0xc00, 'Invalid partition table')
    actual = []
    for row in struct.iter_unpack('<HBBII16sI', table):
        magic, kind, subtype, start, size, name, flags = row
        if magic != 0x50aa:
            break
        actual.append((name.rstrip(b'\0'), kind, subtype, start, size, flags))
    require(actual == [
        (b'nvs', 1, 2, 0x9000, 0x6000, 0),
        (b'phy_init', 1, 1, 0xf000, 0x1000, 0),
        (b'factory', 0, 0, 0x10000, 0x200000, 0),
        (b'screen', 1, 0x40, 0x210000, 0xdf0000, 0),
    ], 'Unexpected partitions. Check firmware/partitions.csv')
    boot = files[0].read_bytes()
    app = files[0x10000].read_bytes()
    for data, limit in [(boot, 0x8000), (app, 0x200000)]:
        require(data[:1] == b'\xe9' and data[12:14] == b'\x09\x00' and len(data) <= limit,
                'Invalid or oversized ESP32-S3 binary')
    require(b'XUNER_CLOCK\nXUNER_TIME\n' in app and b'XUNER_MUSIC ' in app,
            'Missing music or clock capabilities')
    art = (root / 'firmware/main/music.bin').read_bytes()
    require(b'XUNER06' in app and b'XUNER_LENGTHS' in app and art in app,
            'Rebuild with the current interface and external animation slots')
    offsets = struct.unpack_from('<15I', art)
    require(offsets[0]==60 and offsets[-1]==len(art) and
            all(a<b for a,b in zip(offsets,offsets[1:])), 'Unexpected embedded music interface')
    # Recreate the blank partition instead of trusting a user-supplied hash.
    from pack_screen import make_pack
    require(assets.read_bytes()==make_pack(None),
            'Release images must be empty. Run pack_screen.py --empty before staging.')
    return files[0x10000]

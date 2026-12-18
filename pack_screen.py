"""Encode the work and music slots in the local XUNER06 partition."""
import argparse
import struct
import zlib
from pathlib import Path
from PIL import Image, ImageChops, ImageOps
from choreography import CLIPS, FPS
from local_art import FOLDER, SLOTS, NAMES, decode, sources
from screen_art import (STATES, PORTRAIT, background, link_tile, meter_tile,
                        panel_pixels, portrait, quota_tile, roll_tile, status_tile)
from visual import Visual

MAGIC = b'XUNER06\0'
MAX_SIZE = 0xDF0000


def encode(clip, seq, music):
    """A 256-entry RGB565 palette followed by frame offsets and zlib data."""
    w,h = (212,212) if music else PORTRAIT[2:]
    sheet = Image.new('RGB', (w,h*len(seq)))
    masks = []
    visual = Visual({clip:seq})
    for i,frame in enumerate(seq):
        if music:
            tile = ImageOps.pad(frame, (w,h), color=(0,0,0,0), centering=(.5,1))
            masks.append(tile.getchannel('A').point(lambda a:255 if a<125 else 0))
        else:
            tile = portrait(visual,clip,i)
        sheet.paste(tile.convert('RGB'),(0,h*i))
    quant = sheet.quantize(255 if music else 256, method=Image.Quantize.MEDIANCUT,
                           dither=Image.Dither.NONE)
    colors = Image.new('P',(256,1))
    colors.putpalette(quant.getpalette())
    colors.putdata(range(256))
    offsets = [0]
    data = bytearray()
    last = None
    for i in range(len(seq)):
        frame = quant.crop((0,i*h,w,(i+1)*h))
        if music:
            frame.paste(255,mask=masks[i])
            current = Image.frombytes('L',frame.size,frame.tobytes())
            frame = current if last is None else ImageChops.subtract_modulo(current,last)
            last = current
        data.extend(zlib.compress(frame.tobytes(),6))
        offsets.append(len(data))
    return panel_pixels(colors) + struct.pack(f'<{len(offsets)}I',*offsets) + data


def make_pack(directory=FOLDER, report=lambda msg:None):
    art,_ = sources(directory)
    pictures = [background(), quota_tile('未配置额度'), quota_tile('电脑离线'), link_tile(False), link_tile(True)]
    pictures.extend(status_tile(state) for state in STATES)
    pictures.extend(meter_tile(percent) for percent in (*range(101), None))
    pictures.extend(roll_tile(roll) for roll in range(11))
    static = b''.join(panel_pixels(item) for item in pictures)
    packed = bytearray(MAGIC + bytes(len(SLOTS)*8) + static)
    seen = {}
    for i,slot in enumerate(SLOTS):
        path = art[slot]
        music = i>=len(CLIPS)
        key = music,path
        if key not in seen:
            if path:
                report(f'正在生成{NAMES[i]} · {path.name}')
            seq = decode(path)
            seen[key] = len(packed), len(seq)
            packed.extend(encode(slot,seq,music))
            if len(packed)>MAX_SIZE:
                raise ValueError('动画超过小屏的可用空间，请缩短视频或减少动作后再试。')
            del seq
        struct.pack_into('<II',packed,len(MAGIC)+8*i,*seen[key])
    return bytes(packed)


def build(output, clips=FOLDER):
    output.mkdir(parents=True,exist_ok=True)
    data = make_pack(clips, print)
    (output/'screen_assets.bin').write_bytes(data)
    print(f'Asset partition: {len(data):,} bytes, {FPS} FPS')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',type=Path,default=Path('firmware/generated'))
    parser.add_argument('--clips',type=Path,default=FOLDER)
    parser.add_argument('--empty',action='store_true',help='Build the public pack without reading local media')
    args=parser.parse_args()
    build(args.output, None if args.empty else args.clips)

"""Character animation and rendering for the PC and handheld display."""
import os
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageChops, ImageFont

from choreography import FPS

LABEL = {'idle': '待机', 'thinking': '正在思考', 'working': '正在工作', 'waiting': '等待确认',
         'done': '任务完成', 'error': '任务出错'}


@lru_cache(maxsize=20)
def font(size, bold=False):
    root = Path(os.environ['WINDIR']) / 'Fonts'
    file = root / ('msyhbd.ttc' if bold else 'msyh.ttc')
    return ImageFont.truetype(str(file), size) if file.exists() else ImageFont.load_default(size)


def keyed(image):
    image.thumbnail((384, 256), Image.Resampling.LANCZOS)
    r, g, b = image.split()
    dominance = ImageChops.subtract(g, ImageChops.lighter(r, b))
    mask = dominance.point(lambda value: 255 - max(0, min(255, (value - 20) * 4)))
    image = Image.merge('RGBA', (r, ImageChops.darker(g, ImageChops.add(ImageChops.lighter(r, b), Image.new('L', g.size, 18))), b, mask))
    return image


def fit_text(text, face, width):
    if face.getlength(text) <= width:
        return text
    while text and face.getlength(text + '…') > width:
        text = text[:-1]
    return text + '…'


class Visual:
    def __init__(self, animations):
        self.animations = animations

    def count(self, clip):
        return len(self.animations.get(clip, ())) or FPS

    def frame(self, clip, tick, once=False):
        if animation := self.animations.get(clip):
            return animation[min(tick, len(animation) - 1) if once else tick % len(animation)]

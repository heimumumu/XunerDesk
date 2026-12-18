"""Shared artwork for the 480×320 board and the host preview."""
from functools import lru_cache
from math import exp, sin, tau
import operator
from random import Random

from PIL import Image, ImageDraw, ImageOps

from choreography import STATES
from visual import LABEL, fit_text, font

SIZE = (480, 320)
PORTRAIT = (18, 56, 228, 244)
BUTTON = (308, 12, 145, 33)
METER = (25, 277, 166, 22)
ROLL_TILE = (159, 280, 28, 16)
STATUS = (263, 95, 192, 61)
QUOTA = (263, 198, 192, 61)
LINK = (263, 273, 192, 18)
BG = '#130e12'
INK = '#fff0d5'
MUTED = '#c4a99d'
GOLD = '#e2b682'
ACCENTS = ('#c99e83', '#ffb472', '#ff9362', '#f8c67c', '#ffda92', '#ff8276')
GLOW = {'work_start': 5, 'work': 7, 'work_long': 9, 'night': 1, 'cheers': 10,
        'result_short': 8, 'result_long': 9, 'waiting': 5, 'error': 7,
        'toast_a': 10, 'toast_b': 10, 'drink_low': 7, 'drink_high': 10}
RED = bytes(value & 0xF8 for value in range(256))
GREEN_HIGH = bytes(value >> 5 for value in range(256))
GREEN_LOW = bytes((value & 0x1C) << 3 for value in range(256))
BLUE = bytes(value >> 3 for value in range(256))


def panel_pixels(image):
    """ST7796 expects RGB565 in high-byte-first order."""
    r, g, b = (channel.tobytes() for channel in image.convert('RGB').split())
    out = bytearray(len(r) * 2)
    out[::2] = bytes(map(operator.or_, r.translate(RED), g.translate(GREEN_HIGH)))
    out[1::2] = bytes(map(operator.or_, g.translate(GREEN_LOW), b.translate(BLUE)))
    return bytes(out)


def paste(image, tile, bounds):
    image.paste(tile, bounds[:2])


@lru_cache(maxsize=1)
def background():
    image = Image.new('RGB', SIZE)
    width, height = SIZE
    image.putdata([(int(12 + 20 * heat), int(9 + 5 * heat), int(13 + 3 * heat))
                   for y in range(height) for x in range(width)
                   for heat in (exp(-((x - 135) / 207) ** 2 - ((y - 224) / 157) ** 2),)])
    draw = ImageDraw.Draw(image)
    draw.polygon([(252, 57), (465, 50), (474, 311), (250, 311)], fill=BG)
    draw.line([(250, 62), (250, 297)], fill='#5b3b35', width=2)
    draw.line([(255, 63), (255, 296)], fill='#2a1b22')
    for left, top, right, bottom, color in ((5, 5, 474, 314, '#4b3233'), (9, 9, 470, 310, '#2d2026')):
        outline = [(left + 18, top), (right - 18, top), (right, top + 14), (right, bottom - 14),
                   (right - 18, bottom), (left + 18, bottom), (left, bottom - 14), (left, top + 14)]
        draw.line(outline + [outline[0]], fill=color)
    for x in (17, 462):
        for y in (23, 296):
            draw.polygon([(x, y - 5), (x + 4, y), (x, y + 5), (x - 4, y)], fill='#89533c')
    draw.line((18, 49, 461, 49), fill='#63382e')
    draw.text((31, 14), '醺儿', font=font(22, True), fill=INK)
    x, y, w, h = BUTTON
    draw.rounded_rectangle((x, y, x + w - 1, y + h - 1), radius=8, fill='#603021', outline='#c4834e')
    draw.rounded_rectangle((x + 3, y + 3, x + w - 4, y + h - 4), radius=5, outline='#995b3e')
    draw.text((x + w // 2, y + h // 2), '和醺儿喝一杯', font=font(17, True), fill=INK, anchor='mm')
    draw.text((264, 69), 'AGENT 状态', font=font(15, True), fill=GOLD)
    draw.text((264, 172), 'API 额度', font=font(15, True), fill=GOLD)
    return image


def plaque(size):
    w, h = size
    image = Image.new('RGB', size, BG)
    draw = ImageDraw.Draw(image)
    edge = [(0, 8), (11, 0), (w - 12, 0), (w - 1, 8), (w - 1, h - 9), (w - 12, h - 1), (11, h - 1), (0, h - 9)]
    draw.polygon(edge, fill='#382322', outline='#946440')
    draw.polygon([(5, 10), (15, 5), (w - 16, 5), (w - 6, 10), (w - 6, h - 11),
                  (w - 16, h - 6), (15, h - 6), (5, h - 11)], fill='#201419', outline='#64412f')
    for x in (11, w - 12):
        draw.ellipse((x - 1, h // 2 - 1, x + 1, h // 2 + 1), fill='#a87852')
    return image


def status_tile(state):
    w, h = STATUS[2:]
    image = plaque((w, h))
    draw = ImageDraw.Draw(image)
    accent = ACCENTS[STATES.index(state)]
    draw.polygon([(26, 21), (32, 30), (26, 39), (20, 30)], fill='#70402d', outline=accent)
    draw.polygon([(26, 25), (29, 30), (26, 35), (23, 30)], fill=accent)
    draw.text((44, 30), LABEL[state], font=font(23, True), fill=INK, anchor='lm')
    return image


def quota_tile(text):
    w, h = QUOTA[2:]
    image = plaque((w, h))
    draw = ImageDraw.Draw(image)
    face = font(23 if len(text) < 17 else 16, True)
    draw.text((18, h // 2), fit_text(text, face, w - 36), font=face, fill=INK, anchor='lm')
    return image


def link_tile(online):
    image = Image.new('RGB', LINK[2:], BG)
    ImageDraw.Draw(image).text((1, 8), '电脑已连接' if online else '等待电脑连接', fill=MUTED, font=font(12), anchor='lm')
    return image


@lru_cache(maxsize=102)
def meter_tile(cpu):
    w, h = METER[2:]
    image = Image.new('RGB', (w, h), '#211519')
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((0, 0, w - 1, h - 1), radius=6, outline='#8b563b', fill='#26181b')
    draw.text((6, h // 2), '醉酒值', fill=GOLD, font=font(12, True), anchor='lm')
    draw.text((84, h // 2), '—%' if cpu is None else f'{cpu}%', fill=INK, font=font(13, True), anchor='rm')
    draw.rounded_rectangle((90, 7, 131, 14), radius=3, fill='#130e12', outline='#654137')
    steps = ((cpu or 0) * 38 + 99) // 100
    if steps:
        color = '#ed9f5e' if cpu < 50 else '#ed7750' if cpu < 75 else '#ee5346'
        draw.rectangle((92, 9, 91 + steps, 12), fill=color)
    return image


@lru_cache(maxsize=11)
def roll_tile(roll):
    x = ROLL_TILE[0] - METER[0]
    y = ROLL_TILE[1] - METER[1]
    w, h = ROLL_TILE[2:]
    image = meter_tile(None).crop((x, y, x + w, y + h))
    if roll:
        ImageDraw.Draw(image).text((w // 2, h // 2), f'{roll}/10', fill='#ffcb85', font=font(10, True), anchor='mm')
    return image


@lru_cache(maxsize=1)
def portal_shape():
    return ([(21, 228), (23, 91), (36, 59), (62, 33), (94, 16), (114, 2), (134, 16),
             (166, 33), (192, 59), (205, 91), (207, 228)],
            [(41, 226), (43, 95), (54, 70), (76, 48), (103, 32), (114, 24), (125, 32),
             (152, 48), (174, 70), (185, 95), (187, 226)])


@lru_cache(maxsize=12)
def portal(light):
    w, h = PORTRAIT[2:]
    outer, inner = portal_shape()
    wall = Image.new('RGB', (w, h), '#1d1017')
    draw = ImageDraw.Draw(wall)
    draw.polygon(outer + [(13, 239), (3, 239), (13, 95), (25, 64), (54, 32), (91, 13), (114, 0),
                          (137, 13), (174, 32), (203, 64), (215, 95), (225, 239), (214, 239)], fill='#1d1116')
    draw.polygon(outer, fill='#39272b', outline='#9a5c43', width=2)
    draw.line([(x, y + 2) for x, y in outer], fill='#594039', width=2)
    palette = ('#463136', '#3a292e', '#503538', '#38262d', '#422c30')
    for i in range(len(outer) - 1):
        draw.polygon([outer[i], outer[i + 1], inner[i + 1], inner[i]], fill=palette[i % len(palette)], outline='#21161c')
        draw.line((outer[i][0] + 2, outer[i][1] + 2, outer[i + 1][0] + 2, outer[i + 1][1] + 2), fill='#ac6849')
    for x, direction in ((23, 1), (205, -1)):
        for i, y in enumerate((112, 142, 171, 199, 220)):
            draw.line((x, y, x + direction * 18, y - (i % 3) + 1), fill='#1a1016', width=2)
            draw.line((x, y + 2, x + direction * 18, y + 1), fill='#614035')
            draw.line((x + direction * (7 + i % 3), y - 9, x + direction * 11, y - 3, x + direction * 7, y - 1), fill='#28171b')
    field = Image.new('RGB', (w, h))
    field.putdata([(int(26 + (31 + 13 * light) * heat), int(7 + (4 + 3 * light) * heat), int(17 + 10 * heat))
                   for y in range(h) for x in range(w)
                   for heat in (exp(-((x - 114) / 62) ** 2 - ((y - 198) / 104) ** 2),)])
    mask = Image.new('L', (w, h))
    ImageDraw.Draw(mask).polygon(inner, fill=255)
    wall.paste(field, mask=mask)
    draw.line(inner, fill=(99 + 12 * light, 39 + 4 * light, 31), width=2)
    draw.polygon([(9, 232), (218, 232), (227, 243), (0, 243)], fill='#2e1a21', outline='#745044')
    draw.line((5, 237, 223, 237), fill='#573730')
    draw.polygon([(103, 16), (114, 8), (125, 16), (114, 25)], fill='#9b6545', outline='#231419')
    draw.polygon([(111, 16), (114, 12), (117, 16), (114, 20)], fill='#f28651')
    return wall


_rng = Random(181)
_embers = tuple((_rng.randrange(50, 180), _rng.randrange(100), _rng.randrange(2, 8), _rng.randrange(2)) for _ in range(24))


def portrait(visual, clip, tick, once=False):
    light = GLOW.get(clip, 3)
    pulse = sin(tau * tick / max(1, visual.count(clip)))
    light = max(0, light + round(pulse + (2 if clip == 'cheers' and tick < 6 else 0)))
    image = portal(light).copy()
    draw = ImageDraw.Draw(image)
    for i, (x, y, speed, big) in enumerate(_embers[:9 + light]):
        rise = 222 - (y + tick * speed) % 100
        dx = round(3 * sin((tick + i) * .22))
        color = (233, 105 + 6 * light, 60) if big else (158 + 5 * light, 63, 43)
        draw.line((x + dx, rise, x + dx + big, rise + 1), fill=color)
    frame = visual.frame(clip, tick, once)
    if frame is not None:
        frame = ImageOps.contain(frame,(image.width,205), Image.Resampling.LANCZOS)
        image.paste(frame, ((image.width-frame.width)//2, 229-frame.height), frame)
    return image


def preview(visual, appearance, tick, balance, connected, cpu=None, roll=0):
    image = background().copy()
    paste(image, portrait(visual, appearance.clip, tick, appearance.once), PORTRAIT)
    paste(image, status_tile(appearance.state), STATUS)
    paste(image, quota_tile(balance), QUOTA)
    paste(image, link_tile(connected), LINK)
    paste(image, meter_tile(cpu), METER)
    paste(image, roll_tile(roll), ROLL_TILE)
    return image

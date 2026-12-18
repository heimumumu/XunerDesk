"""Local-only asset names and decoding. Never search outside the chosen folder."""
from contextlib import closing
from pathlib import Path

from PIL import Image, ImageOps
from choreography import CLIPS, FPS
from visual import keyed
from winmedia import frames

FOLDER = Path(__file__).resolve().parent / '动画'
NAMES = (
    '待机1', '待机2', '待机3', '待机4', '待机5', '夜间待机',
    '工作1', '工作2', '工作3', '完成1', '完成2', '完成3', '等待', '失败',
    '举杯1', '举杯2', '喝酒1', '喝酒2',
    '音乐待机', '音乐1', '音乐2', '音乐3',
)
SLOTS = (*CLIPS, 'music_idle', 'music1', 'music2', 'music3')
assert len(SLOTS) == len(NAMES) == 22
LIMIT = FPS * 6


def sources(directory=FOLDER):
    # The 18 board slots have fixed numeric IDs. Only the files behind them vary.
    directory = Path(directory) if directory is not None else None
    files = {p.name.casefold(): p for p in directory.iterdir() if p.is_file()} if directory and directory.is_dir() else {}
    art = {}
    for slot, name in zip(SLOTS, NAMES):
        stems = (name, name+'1', slot) if name in ('等待','失败','夜间待机','音乐待机') else (name, slot)
        art[slot] = next((files[stem+ext] for stem in stems for ext in ('.mp4','.gif','.png')
                          if stem+ext in files), None)
    still = files.get('立绘.png')
    default = next((art[s] for s in CLIPS[:5] if art[s]), still)
    def fill(group, fallback):
        available = [s for s in group if art[s]]
        last = art[available[0]] if available else fallback
        for s in group:
            last = art[s] or last
            art[s] = last
    fill(CLIPS[:4], default)
    art['idle5'] = art['idle5'] or default
    fill(CLIPS[6:9], default)
    fill(CLIPS[9:12], default)
    fill(CLIPS[14:16], default)
    fill(CLIPS[16:18], default)
    for key in ('night','waiting','error','music_idle'):
        art[key] = art[key] or default
    if any(art[s] for s in SLOTS[19:]):
        fill(SLOTS[19:], default)
    else:
        art['music1'] = art['work']
        art['music2'] = art['work_start']
        art['music3'] = art['result_short'] if art['result_short'] != default else art['work_long']
    return art, still


def decode(path, limit=LIMIT):
    """Sample one file at 24 fps. A missing slot is a transparent, static frame."""
    if path is None:
        return (Image.new('RGBA', (1,1)),)
    try:
        if path.suffix.lower() == '.mp4':
            with closing(frames(path.resolve(), fps=FPS, limit=limit)) as stream:
                seq = tuple(keyed(frame) for frame in stream)
        else:
            seq = []
            elapsed = 0
            with Image.open(path) as image:
                for i in range(limit * 5):
                    try:
                        image.seek(i)
                    except EOFError:
                        break
                    elapsed += max(10, int(image.info.get('duration', 40)))
                    frame = ImageOps.contain(image.convert('RGBA'), (384,256))
                    while len(seq) < limit and len(seq)*1000 < elapsed*FPS:
                        seq.append(frame)
                    if len(seq) >= limit or not getattr(image, 'is_animated', False):
                        break
            seq = tuple(seq)
        if not seq:
            raise ValueError('empty')
        return seq
    except Exception as exc:
        raise ValueError(f'无法读取 {path.name}，请检查文件或改用 H.264 MP4、GIF、PNG。') from exc


def portrait_still(directory=FOLDER):
    art, still = sources(directory)
    path = still or art['idle1']
    return decode(path, 1)[0] if path else None

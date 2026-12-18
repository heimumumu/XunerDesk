"""Build only the music interface; all user content lives in the data partition."""
import math
import struct
import zlib
from pathlib import Path
from PIL import Image, ImageDraw

from screen_art import panel_pixels
from visual import font

ROOT = Path(__file__).resolve().parent
BG, GOLD, MILK, ROSE = '#190f18', '#ecb77a', '#fff0d6', '#ff7786'


def text(draw, xy, value, size, color=MILK, anchor='mm', bold=True):
    draw.text(xy, value, fill=color, font=font(size, bold), anchor=anchor)


def gem(d, x, y, r, color):
    d.polygon([(x, y-r), (x+2, y-1), (x+r, y), (x+2, y+1),
               (x, y+r), (x-2, y+1), (x-r, y), (x-2, y-1)], fill=color)


def frame(d, box, edge, fill=None, cut=10):
    x,y,r,b = box
    d.polygon([(x+cut,y),(r-cut,y),(r,y+cut),(r,b-cut),(r-cut,b),
               (x+cut,b),(x,b-cut),(x,y+cut)], fill=fill, outline=edge)


def background():
    im = Image.new('RGB',(480,320),BG)
    d = ImageDraw.Draw(im)
    for y in range(45,307):
        for x in range(14,250):
            r=math.hypot(x-132,y-167)
            k=max(0,1-(r/146)**1.7)
            d.point((x,y), (25+int(111*k),15+int(18*k),24+int(34*k)))
    for r,c in [(113,'#633143'),(108,'#95524e'),(106,'#572733'),(94,'#532037'),
                (91,'#4e2034'),(79,'#a44250'),(72,'#9b3a53')]:
        d.ellipse((132-r,167-r,132+r,167+r),outline=c)
    for a in range(0,360,6):
        ca,sa=math.cos(math.radians(a)),math.sin(math.radians(a))
        d.line((132+103*ca,167+103*sa,132+(98 if a%30==0 else 101)*ca,
                167+(98 if a%30==0 else 101)*sa),fill='#ce855a' if a%30==0 else '#823941')
    for x,y,r in [(55,76,5),(210,78,3),(230,112,6),(29,140,3),(63,257,4),
                  (222,234,4),(200,266,3),(82,57,3),(184,60,4),(35,219,2)]:
        gem(d,x,y,r,GOLD)
    d.ellipse((33,259,231,301),fill='#361524',outline='#65303f')
    d.ellipse((41,265,223,297),fill='#200f1c',outline='#ad6150')
    for inset,c in ((5,'#865147'),(9,'#4c2a36')):
        frame(d,(inset,inset,479-inset,319-inset),c,cut=13)
    for x,h in enumerate((4,8,11,6,3)):
        d.rounded_rectangle((25+5*x,27-h,27+5*x,27+h),radius=1,fill=ROSE if x%2 else GOLD)
    # Leave the 120 x 28 clock tile at (54, 13) clear.
    d.line((174,27,355,27),fill='#6e3940')
    gem(d,251,27,5,GOLD)
    text(d,(455,26),'长按切页',14,GOLD,'rm',False)
    d.line((255,46,459,46),fill='#77413d')
    d.line((255,275,459,275),fill='#543039')
    text(d,(357,290),'双指上下切歌  ·  左右调音量',14,GOLD,bold=False)
    return im


def selector(selected):
    im=Image.new('RGB',(372,154),'#150d15')
    d=ImageDraw.Draw(im)
    frame(d,(0,0,371,153),'#d89d69','#24141e')
    frame(d,(4,4,367,149),'#683b3f','#24141e')
    for x in (105,267): gem(d,x,24,5,GOLD)
    text(d,(186,23),'切换页面',18)
    for i,name in enumerate(('工作状态','音乐律动')):
        x=21+170*i
        active=i==selected
        frame(d,(x,46,x+159,108),GOLD if active else '#835048','#833043' if active else '#351f2b')
        c=MILK if active else '#d7b599'
        if i:
            for j,h in enumerate([4,9,14,7,4]):
                d.line((x+21+5*j,77-h,x+21+5*j,77+h),fill=c,width=3)
        else:
            d.rounded_rectangle((x+16,66,x+43,84),radius=3,outline=c,width=2)
            d.line((x+30,84,x+30,89),fill=c,width=2)
            d.line((x+22,89,x+38,89),fill=c,width=2)
        text(d,(x+98,76),name,20,c)
    text(d,(186,127),'点选页面，或按住左右滑动后松开',14,GOLD,bold=False)
    return im


def badge(name, color):
    im=Image.new('RGB',(118,26),BG)
    d=ImageDraw.Draw(im)
    d.ellipse((2,10,8,16),fill=color)
    text(d,(16,12),name,14,color,'lm')
    return im


def controls(playing):
    s=3
    im=Image.new('RGB',(204*s,54*s),BG)
    d=ImageDraw.Draw(im)
    def polygon(coords,c):
        d.polygon([(x*s,y*s) for x,y in coords],fill=c)
    for x,direction in ((40,-1),(164,1)):
        polygon([(x+direction*7,27),(x-direction*6,18),(x-direction*6,36)],MILK)
        d.line(((x+direction*9)*s,18*s,(x+direction*9)*s,36*s),fill=GOLD,width=3*s)
    d.ellipse((78*s,3*s,126*s,51*s),fill='#9d3348',outline=GOLD,width=s)
    if playing:
        for x in (94,105):
            d.rounded_rectangle((x*s,18*s,(x+5)*s,36*s),radius=s,fill=MILK)
    else:
        polygon([(96,16),(96,38),(112,27)],MILK)
    return im.resize((204,54), Image.Resampling.LANCZOS)


def empty(offline):
    im=Image.new('RGB',(204,100),BG)
    d=ImageDraw.Draw(im)
    text(d,(0,29),'等待电脑连接' if offline else '等待播放音乐',21,anchor='lm')
    text(d,(1,64),'请打开醺儿桌面程序' if offline else '在电脑上播放一首歌',15,GOLD,'lm',False)
    return im


def build():
    images=[background(),selector(0),selector(1),empty(False),empty(True),
            controls(False),controls(True)]
    images.extend(badge(name,c) for name,c in [('电脑离线',GOLD),('等待播放',GOLD),
        ('正在播放','#ff8d92'),('已暂停',GOLD),('系统声音',ROSE),('上一首',MILK),('下一首',MILK)])
    chunks=[panel_pixels(im) for im in images]
    # Empty-state tiles fit the existing decode scratch space, unlike the full page.
    for i in (3, 4):
        chunks[i] = zlib.compress(chunks[i], 9)
    buf=bytearray((len(chunks)+1)*4)
    for i,chunk in enumerate(chunks):
        struct.pack_into('<I',buf,i*4,len(buf))
        buf.extend(chunk)
    struct.pack_into('<I',buf,len(chunks)*4,len(buf))
    assert len(chunks)==14
    (ROOT/'firmware/main/music.bin').write_bytes(buf)
    print('Music interface (no sprites):',len(buf))


if __name__=='__main__':
    build()


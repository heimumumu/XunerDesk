"""Compact Windows controls for the Xuner display."""
from pathlib import Path
import tkinter as tk
from tkinter import messagebox

from PIL import Image, ImageDraw, ImageOps, ImageTk

from choreography import FPS, LONG_SECONDS
from local_art import portrait_still

PAPER = '#191217'
INK = '#fff0d6'
SECONDARY = '#e2c3a1'
LINE = '#523239'
GOLD = '#d8a66d'
WINE = '#e37a84'
GREEN = '#92cc9d'
FACE = 'Microsoft YaHei UI'
BANNER = (384, 166)


def label(parent, text, size=14, color=INK, bold=False, **options):
    return tk.Label(parent, text=text, fg=color, bg=PAPER, borderwidth=0, padx=0, pady=0,
                    font=(FACE, -size, 'bold' if bold else 'normal'), **options)


def divider(parent):
    return tk.Frame(parent, height=1, bg=LINE)


def banner_art(still):
    """Compose the static character header once, independent of the USB refresh."""
    w, h = BANNER
    image = Image.new('RGB', BANNER, '#24131c')
    glow = ImageOps.colorize(Image.radial_gradient('L'), '#93273e', '#24131c')
    image.paste(glow.resize((326, 304)), (107, -53))
    draw = ImageDraw.Draw(image)
    for radius, color in ((99, '#74404a'), (95, '#b16b54'), (85, '#764050')):
        draw.ellipse((270 - radius, 111 - radius, 270 + radius, 111 + radius), outline=color)
    for x, y, size in ((159, 41, 3), (183, 68, 5), (193, 27, 2), (350, 39, 4),
                       (367, 64, 2), (170, 137, 3), (354, 128, 3), (203, 52, 2)):
        draw.polygon([(x, y - size * 2), (x + 1, y - 1), (x + size, y),
                      (x + 1, y + 1), (x, y + size * 2), (x - 1, y + 1),
                      (x - size, y), (x - 1, y - 1)], fill=GOLD)
    if still is not None:
        figure = ImageOps.contain(still,(208,160),Image.Resampling.LANCZOS)
        image.paste(figure,(270-figure.width//2,163-figure.height),figure)
    draw.line((28, 83, 137, 83), fill='#98604a')
    draw.polygon([(28, 80), (31, 83), (28, 86), (25, 83)], fill=GOLD)
    draw.polygon([(137, 80), (140, 83), (137, 86), (134, 83)], fill=GOLD)
    draw.line((0, h - 2, w, h - 2), fill='#b37154')
    draw.line((0, h - 1, w, h - 1), fill='#47272b')
    return image


class Button(tk.Canvas):
    """Keyboard-accessible control styled like the game menu."""

    def __init__(self, parent, text, command, width, primary=False):
        height = 44
        super().__init__(parent, width=width, height=height, bg=PAPER, highlightthickness=0,
                         borderwidth=0, takefocus=True, cursor='hand2')
        self.command = command
        self.enabled = True
        self.primary = primary
        self.hover = False
        self.pressed = False
        self.caption = self.create_text(width / 2, height / 2, text=text,
                                        font=(FACE, -15 if primary else -14, 'bold' if primary else 'normal'))
        self.surface = self.create_image(0, 0, anchor='nw')
        self.tag_lower(self.surface)
        self.bind('<Enter>', self._hover)
        self.bind('<Leave>', self._leave)
        self.bind('<FocusIn>', self._draw)
        self.bind('<FocusOut>', self._draw)
        self.bind('<ButtonPress-1>', self._down)
        self.bind('<ButtonRelease-1>', self._up)
        self.bind('<Return>', self._activate)
        self.bind('<space>', self._activate)
        self._draw()

    def _hover(self, event):
        self.hover = True
        self._draw()

    def _leave(self, event):
        self.hover = self.pressed = False
        self._draw()

    def _down(self, event):
        if self.enabled:
            self.pressed = True
            self._draw()

    def _up(self, event):
        fire = self.pressed and 0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height()
        self.pressed = False
        self._draw()
        if fire:
            self._activate(event)

    def _activate(self, event):
        if self.enabled:
            self.command()
        return 'break'

    def set_state(self, text, enabled):
        self.itemconfigure(self.caption, text=text)
        self.enabled = enabled
        self.configure(cursor='hand2' if enabled else 'arrow', takefocus=enabled)
        self._draw()

    def _draw(self, event=None):
        width, height = int(self['width']), int(self['height'])
        if self.primary:
            fill = '#642131' if self.pressed else '#ab4052' if self.hover else '#8d2d41'
            border, color = GOLD, INK
        else:
            fill = '#29171c' if self.pressed else '#442730' if self.hover else '#281b21'
            border, color = '#8e5f49', SECONDARY
        if not self.enabled:
            fill, border, color = '#302127', '#62413c', '#c9a99d'
        if self.focus_get() == self and self.enabled:
            border = INK
        image = Image.new('RGB', (width * 3, height * 3), PAPER)
        draw = ImageDraw.Draw(image)
        for inset, edge in ((1, border), (4, '#b85b56' if self.primary and self.enabled else fill)):
            left = top = inset * 3
            right, bottom = width * 3 - left - 1, height * 3 - top - 1
            cut = (9 - inset) * 3
            outline = [(left + cut, top), (right - cut, top), (right, top + cut),
                       (right, bottom - cut), (right - cut, bottom), (left + cut, bottom),
                       (left, bottom - cut), (left, top + cut)]
            draw.polygon(outline, fill=fill, outline=edge, width=3)
        if self.primary and width > 180:
            for x in (54, width * 3 - 54):
                y = height * 3 // 2
                draw.polygon([(x - 7, y), (x, y - 11), (x + 7, y), (x, y + 11)], fill=border)
        self.image = ImageTk.PhotoImage(image.resize((width, height), Image.Resampling.LANCZOS))
        self.itemconfigure(self.surface, image=self.image)
        self.itemconfigure(self.caption, fill=color)


class Dashboard:
    def __init__(self, root, edit_settings, drink, guide):
        self.previous = None
        self.last_action = None
        root.configure(bg=PAPER)
        self.header = tk.Canvas(root, width=BANNER[0], height=BANNER[1], bg=PAPER,
                                highlightthickness=0, borderwidth=0)
        self.header.pack()
        self.art = ImageTk.PhotoImage(banner_art(None))
        self.background = self.header.create_image(0, 0, anchor='nw', image=self.art)
        self.header.create_text(26, 49, anchor='w', text='醺儿', fill=INK, font=('SimSun', -37, 'bold'))
        self.indicator = self.header.create_oval(29, 104, 37, 112, outline='')
        self.link = self.header.create_text(45, 107, anchor='w', fill=INK, font=(FACE, -14, 'bold'))
        self.details = self.header.create_text(28, 133, anchor='w', fill=SECONDARY, font=(FACE, -13))

        body = tk.Frame(root, bg=PAPER, padx=24, pady=14)
        body.pack(fill='x')
        self.state = self._row(body, 'Agent 状态')
        divider(body).pack(fill='x')
        self.balance = self._row(body, 'API 余额')
        divider(body).pack(fill='x')
        self.cpu = self._row(body, '醉酒值（CPU）')
        self.cpu.configure(width=5)
        self.gauge = tk.Canvas(self.cpu.master, width=100, height=10, highlightthickness=0, bg=PAPER)
        self.gauge.pack(side='right', padx=(0, 7))
        self.gauge.create_line(3, 5, 97, 5, width=5, capstyle='round', fill='#52343a')
        self.level = self.gauge.create_line(3, 5, 3, 5, width=5, capstyle='round', fill=WINE)
        self.note = label(body, '', 12, WINE, wraplength=332, justify='left')
        self.actions = tk.Frame(body, bg=PAPER)
        self.actions.pack(fill='x', pady=(14, 6))
        self.drink = Button(self.actions, '和醺儿喝一杯', drink, 166, primary=True)
        self.drink.pack(side='left')
        Button(self.actions, '使用引导', guide, 86).pack(side='left', padx=10)
        Button(self.actions, '设置', edit_settings, 64).pack(side='right')

    def show_portrait(self, still):
        self.art = ImageTk.PhotoImage(banner_art(still))
        self.header.itemconfigure(self.background, image=self.art)
    @staticmethod
    def _row(body, title):
        row = tk.Frame(body, bg=PAPER)
        row.pack(fill='x', pady=11)
        label(row, title, 14, SECONDARY).pack(side='left')
        value = label(row, '', 15, INK, True, anchor='e', wraplength=225, justify='right')
        value.pack(side='right')
        return value

    def update(self, usb, preview, state, balance, cpu, drinking, roll, error):
        snapshot = (usb, preview, state, balance, cpu, drinking, roll, error)
        if snapshot == self.previous:
            return
        self.previous = snapshot
        port, _, report = usb.partition(' · ')
        online = '已连接' in report or '板载播放' in report
        details = ''
        if online:
            details = port
            if '板载播放' in report:
                details += '   ·   ' + report.removeprefix('板载播放 ')
        elif report:
            error = error or usb
        self.header.itemconfigure(self.indicator, fill=GREEN if online else '#ae9570')
        self.header.itemconfigure(self.link, text='已连接' if online else '本地预览' if preview else '等待连接小屏')
        self.header.itemconfigure(self.details, text=details)
        self.state.configure(text=state)
        self.balance.configure(text='未配置' if balance == '未配置额度' else balance)
        self.cpu.configure(text='—' if cpu is None else f'{cpu}%')
        self.gauge.coords(self.level, 3, 5, 3 + (cpu or 0) * .94, 5)
        self.gauge.itemconfigure(self.level, state='normal' if cpu else 'hidden')
        if error:
            self.note.configure(text=error[:140])
            self.note.pack(before=self.actions, anchor='w', pady=(7, 0))
        else:
            self.note.pack_forget()
        caption = '和醺儿喝一杯'
        if drinking:
            caption = f'骰点  {roll} / 10' if roll else '举杯中…'
        action = (caption, (online or preview) and not drinking)
        if self.last_action != action:
            self.drink.set_state(*action)
            self.last_action = action


def agent_dialog(window, read_agent, work_time):
    from agent_panel import open_panel
    panel = open_panel(window, read_agent, work_time)
    panel.transient(window)
    panel.bind('<Escape>', lambda _: panel.destroy())
    if not panel.winfo_viewable():
        panel.wait_visibility()
    panel.grab_set()
    panel.focus_set()
    window.wait_window(panel)
    if window.winfo_exists():
        window.grab_set()
        window.focus_set()


def settings_dialog(root, settings, save_settings, read_agent, work_time, wireless_setup=None):
    window = tk.Toplevel(root)
    window.withdraw()
    window.title('醺儿 · 设置')
    window.configure(bg=PAPER, padx=24, pady=22)
    window.transient(root)
    window.resizable(False, False)
    window.bind('<Escape>', lambda _: window.destroy())
    label(window, '设置', 21, INK, True).pack(anchor='w', pady=(0, 14))
    form = tk.Frame(window, bg=PAPER)
    form.pack(fill='x')
    form.columnconfigure(1, weight=1)
    provider = tk.StringVar(window, value=settings.get('provider', 'DeepSeek'))
    label(form, '额度服务', color=SECONDARY).grid(row=0, column=0, sticky='w', pady=9)
    choice = tk.OptionMenu(form, provider, 'DeepSeek', '自定义')
    choice.configure(bg='#34242b', fg=INK, activebackground='#482932', activeforeground=INK,
                     width=18, font=(FACE, -14), anchor='w', relief='flat', highlightthickness=0)
    choice['menu'].configure(bg='#34242b', fg=INK, activebackground='#8d2d41', activeforeground=INK,
                             font=(FACE, -14), relief='flat', borderwidth=0)
    choice.grid(row=0, column=1, sticky='ew')
    fields = {}
    extra = []
    for row, (key, title) in enumerate((('key', 'API Key'), ('url', '余额接口'), ('path', 'JSON 余额字段'),
                                        ('unit', '单位'), ('long_seconds', '长任务阈值（秒）')), 1):
        name = label(form, title, color=SECONDARY)
        name.grid(row=row, column=0, sticky='w', padx=(0, 16), pady=11)
        entry = tk.Entry(form, font=(FACE, -14), bg='#34242b', fg=INK, relief='flat', borderwidth=4,
                         highlightthickness=1, highlightbackground=LINE, highlightcolor=WINE,
                         insertbackground=INK, show='●' if key == 'key' else '')
        entry.grid(row=row, column=1, sticky='ew')
        entry.insert(0, settings.get(key, LONG_SECONDS if key == 'long_seconds' else ''))
        fields[key] = entry
        if key in ('url', 'path', 'unit'):
            extra.extend((name, entry))

    def sync(*_):
        for widget in extra:
            if provider.get() == '自定义':
                widget.grid()
            else:
                widget.grid_remove()

    result = None

    def save():
        nonlocal result
        updated = dict(settings)
        updated.update({key: entry.get().strip() for key, entry in fields.items()})
        updated['provider'] = provider.get()
        try:
            updated['long_seconds'] = int(updated['long_seconds'])
            if not 1 <= updated['long_seconds'] <= 21600:
                raise ValueError
        except ValueError:
            messagebox.showerror('设置', '长任务阈值请输入 1 到 21600 之间的整数。', parent=window)
            fields['long_seconds'].focus_set()
            return
        if updated['key'] and updated['provider'] == '自定义' and not (updated['url'] and updated['path']):
            messagebox.showerror('设置', '请填写余额接口地址和 JSON 余额字段。', parent=window)
            return
        try:
            save_settings(updated)
        except OSError as error:
            messagebox.showerror('设置', str(error), parent=window)
            return
        result = updated
        window.destroy()

    provider.trace_add('write', sync)
    sync()
    divider(window).pack(fill='x', pady=(15, 14))
    actions = tk.Frame(window, bg=PAPER)
    actions.pack(fill='x')
    def agents():
        agent_dialog(window, read_agent, work_time)

    Button(actions, 'Agent 接入', agents, 104).pack(side='left', padx=(0, 12))
    if wireless_setup:
        Button(actions, '无线连接', lambda: wireless_setup(window), 98).pack(side='left')
    Button(actions, '保存并刷新', save, 124, primary=True).pack(side='right')
    Button(actions, '取消', window.destroy, 65).pack(side='right', padx=10)
    window.update_idletasks()
    left = root.winfo_rootx() + (root.winfo_width() - window.winfo_reqwidth()) // 2
    top = root.winfo_rooty() + 12
    window.geometry(f'+{max(left, 0)}+{max(top, 0)}')
    window.deiconify()
    window.grab_set()
    window.wait_window()
    return result

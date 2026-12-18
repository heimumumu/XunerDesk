"""醺儿桌面状态屏。"""
import argparse
import threading
import time
from datetime import datetime
import tkinter as tk
from pathlib import Path
from work_time import WorkTime
from feeds import DATA

from choreography import Choreography, FPS, LONG_SECONDS
from device import run_link
from music_link import MusicLink
from desktop_ui import Dashboard, portrait_still, settings_dialog
from feeds import Activity, agent_activity, cpu_percent, cpu_times, query_balance, read_settings, save_settings
from visual import LABEL

ROOT = Path(__file__).resolve().parent
# Frame counts of the timed sequences for older boards until a custom pack reports its durations.
# The controller only needs durations; the board decodes the artwork.
TIMED_CLIPS = {'cheers': 31, 'toast_a': 24, 'toast_b': 31, 'drink_low': 79, 'drink_high': 86}


class App:
    def __init__(self, root, args):
        self.root = root
        self.work_time = WorkTime(DATA / 'last_work.json')
        self.stop = threading.Event()
        self.music = MusicLink(self.stop)
        self.clip_counts = TIMED_CLIPS.copy()
        self.view = None
        self.agent = Activity()
        self.cpu = None
        self.drink_requested = threading.Event()
        self.choreography = Choreography(time.time())
        self.balance = ('未配置额度', '')
        self.usb = '等待连接 ESP32' if not args.preview else '仅预览'
        self.asset_issue = ''
        self.generation = 0
        self.preview = args.preview
        self.port = args.port
        self.link_stop = threading.Event()
        self.link = None
        try:
            self.settings = read_settings()
        except (OSError, ValueError) as error:
            self.settings = {}
            self.balance = ('设置读取失败', str(error))
        root.title('醺儿桌面状态屏')
        root.resizable(False, False)
        root.protocol('WM_DELETE_WINDOW', self.close)
        self.dashboard = Dashboard(root, self.edit_settings, self.drink_requested.set, self.show_guide)
        self.portrait = None
        self.start(self.load_portrait)
        self.start(self.watch_agent)
        self.start(self.watch_cpu)
        if not args.preview:
            self.connect_screen()
        self.refresh_balance()
        self.paint()

    @staticmethod
    def start(target, *args):
        threading.Thread(target=target, args=args, daemon=True).start()

    def load_portrait(self):
        try:
            self.portrait = portrait_still()
            self.asset_issue = ''
        except ValueError as exc:
            self.asset_issue = str(exc)

    def watch_agent(self):
        while not self.stop.is_set():
            self.agent = agent_activity()
            self.stop.wait(.45)

    def report_usb(self, status):
        self.usb = status

    def watch_cpu(self):
        before = cpu_times()
        while not self.stop.wait(1):
            after = cpu_times()
            self.cpu = cpu_percent(before, after)
            before = after

    def clip_count(self, clip):
        return self.clip_counts.get(clip, FPS)

    def paint(self):
        now = time.monotonic()
        if self.portrait is not None:
            self.dashboard.show_portrait(self.portrait)
            self.portrait = None
        if self.drink_requested.is_set():
            self.drink_requested.clear()
            self.choreography.start_drink(now)
        local = datetime.now().astimezone()
        long_seconds = self.settings.get('long_seconds', LONG_SECONDS)
        if not isinstance(long_seconds, int) or not 1 <= long_seconds <= 21600:
            long_seconds = LONG_SECONDS
        cpu = self.cpu
        agent = self.agent
        appearance, _ = self.choreography.select(agent, local.hour, local.timestamp(), now,
                                                 self.clip_count, long_seconds, cpu)
        balance, error = self.balance
        elapsed = self.work_time.update(agent, local.timestamp())
        self.view = appearance, balance, cpu, self.choreography.roll, elapsed
        self.dashboard.update(self.usb, self.preview, LABEL[appearance.state], balance, cpu,
                              self.choreography.drink is not None, self.choreography.roll,
                              error or self.asset_issue)
        remaining = max(1, round((1 / FPS - (time.monotonic() - now)) * 1000))
        self.root.after(remaining, self.paint)

    def refresh_balance(self):
        self.generation += 1
        self.start(self.balance_worker, self.generation, dict(self.settings))

    def balance_worker(self, generation, values):
        last_valid = None
        while not self.stop.is_set() and generation == self.generation:
            try:
                result = query_balance(values)
                last_valid, error = result, ''
            except (OSError, ValueError) as exc:
                result, error = (f'{last_valid}（旧）' if last_valid else '额度不可用'), str(exc)
            if generation != self.generation or self.stop.is_set():
                return
            self.balance = (result, error)
            for _ in range(60):
                if self.stop.wait(1) or generation != self.generation:
                    return

    def connect_screen(self):
        self.link_stop = threading.Event()
        self.link = threading.Thread(target=run_link, daemon=True, args=(
            lambda: self.view, self.report_usb, self.link_stop, self.port,
            self.drink_requested.set, self.music, self.clip_counts))
        self.link.start()

    def setup_screen(self, parent):
        from screen_setup import show_setup
        from tkinter import messagebox
        self.link_stop.set()
        if self.link:
            self.link.join(timeout=3)
            if self.link.is_alive():
                messagebox.showerror('小屏连接', '串口仍在使用，请关闭程序后重试。', parent=parent)
                self.root.after(500, self.retry_link)
                return
        self.usb = '小屏安装向导已打开'
        try:
            show_setup(parent)
            self.dashboard.show_portrait(None)
            self.start(self.load_portrait)
        finally:
            if not self.stop.is_set() and not self.preview:
                self.connect_screen()

    def retry_link(self):
        if not self.stop.is_set() and self.link_stop.is_set():
            if self.link.is_alive():
                self.root.after(500, self.retry_link)
            else:
                self.connect_screen()

    def show_guide(self):
        from usage_guide import show_guide
        setup = self.setup_screen if (ROOT / 'screen_setup.py').is_file() and not self.preview else None
        show_guide(self.root, lambda: self.usb, lambda: self.agent, self.work_time, self.edit_settings, self.music, setup)

    def wireless_setup(self, parent):
        from wireless_ui import show_wireless
        show_wireless(parent, self)

    def edit_settings(self, parent=None):
        updated = settings_dialog(parent or self.root, self.settings, save_settings,
                                  lambda: self.agent, self.work_time, None if self.preview else self.wireless_setup)
        if updated is not None:
            self.settings = updated
            self.balance = ('正在查询…' if updated['key'] else '未配置额度', '')
            self.refresh_balance()



    def close(self):
        self.link_stop.set()
        self.stop.set()
        self.root.destroy()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--preview', action='store_true')
    parser.add_argument('--port', default='')
    args = parser.parse_args()
    root = tk.Tk()
    icon = ROOT / 'assets' / 'xuner.ico'
    if icon.is_file():
        root.iconbitmap(default=str(icon))
    App(root, args)
    root.mainloop()

"""USB-only network setup. Keep router credentials out of desktop settings."""
import queue
import threading
import tkinter as tk
from tkinter import messagebox

import wireless
from device import device_ports, open_port
from desktop_ui import Button, FACE, GOLD, INK, LINE, PAPER, SECONDARY, WINE, label


def show_wireless(parent, app):
    win = tk.Toplevel(parent)
    win.title('醺儿 · 无线连接')
    win.transient(parent)
    win.configure(bg=PAPER, padx=22, pady=18)
    win.resizable(False, False)
    label(win, '无线连接', 20, INK, True).pack(anchor='w')
    label(win, '第一次配网或更换网络时，请用 USB 连接小屏。\n选择 2.4 GHz WPA2 网络，电脑可在同一路由器下使用网线或 5 GHz。',
          13, SECONDARY, justify='left').pack(anchor='w', pady=(8, 12))
    form = tk.Frame(win, bg=PAPER)
    form.pack(fill='x')
    form.columnconfigure(1, weight=1)
    entries = []
    for index, name in enumerate(('Wi-Fi 名称', 'Wi-Fi 密码')):
        label(form, name, color=SECONDARY).grid(row=index, column=0, sticky='w', padx=(0,14))
        entry = tk.Entry(form, bg='#34242b', fg=INK, insertbackground=INK, relief='flat',
                         font=(FACE,-14), highlightthickness=1, highlightbackground=LINE,
                         highlightcolor=WINE, borderwidth=5, show='●' if index else '')
        entry.grid(row=index, column=1, sticky='ew', pady=6)
        entries.append(entry)
    pair = wireless.pairing()
    status = label(win, '', 13, GOLD, wraplength=410, justify='left')
    status.pack(anchor='w', pady=(12, 12))
    if app.usb.startswith('Wi-Fi · '):
        status.config(text='正在通过 Wi-Fi 同步，可以拔下数据线。')
    elif pair:
        status.config(text='已配对，会优先连接 Wi-Fi。暂时连不上时自动使用 USB。')
    else:
        status.config(text='密码只通过 USB 发给小屏，电脑端只保存受保护的配对密钥和地址。')
    actions = tk.Frame(win, bg=PAPER)
    actions.pack(fill='x')
    events = queue.Queue()
    busy = False

    def close():
        if not busy:
            win.destroy()

    def submit(clear=False):
        nonlocal busy
        if busy:
            return
        if clear and not messagebox.askyesno('解除配对', '清除小屏保存的 Wi-Fi，并恢复 USB 同步？', parent=win):
            return
        name, password = [e.get() for e in entries]
        if not clear:
            try:
                wireless.credentials(name,password,bytes(32))
            except ValueError as exc:
                status.config(text=str(exc))
                return
        ports = device_ports(app.port)
        if len(ports) != 1:
            status.config(text='请只连接一块醺儿小屏，并使用支持数据传输的 USB 线。')
            return
        busy = True
        for b, title in controls:
            b.set_state(title, False)
        entries[1].delete(0, 'end')
        status.config(text='正在通过 USB 连接小屏…')
        app.link_stop.set()

        def run():
            try:
                if app.link:
                    app.link.join(timeout=7)
                    if app.link.is_alive():
                        raise OSError('连接正忙，请稍候再试。')
                with open_port(ports[0]) as usb:
                    if clear:
                        wireless.forget(usb)
                        text = '配对已清除，已切回 USB。'
                    else:
                        wireless.provision(usb, name, password, lambda msg: events.put((False,msg)))
                        text = '配对成功。主界面显示 Wi-Fi 后即可拔线。'
            except ImportError:
                text = '缺少加密组件，请更新电脑端依赖。'
            except OSError as exc:
                text = '请检查电脑与小屏能否在同一局域网互通。' if exc.errno or isinstance(exc, TimeoutError) else str(exc)
            except Exception:
                text = '配网未完成，请检查小屏和网络后重试。'
            events.put((True,text))

        threading.Thread(target=run, daemon=True).start()
        win.after(100, poll)

    def poll():
        nonlocal busy
        while not events.empty():
            done,text = events.get()
            status.config(text=text)
            if done:
                busy = False
                for b, title in controls:
                    b.set_state(title, True)
                app.retry_link()
                return
        win.after(100, poll)

    controls = []
    for title, callback, width, primary in [('配对并连接', submit, 128, True),
            ('解除配对', lambda: submit(True), 110, False), ('关闭', close, 78, False)]:
        btn = Button(actions, title, callback, width, primary=primary)
        btn.pack(side='left', padx=(0,10))
        controls.append((btn,title))
    win.protocol('WM_DELETE_WINDOW',close)
    win.bind('<Escape>',lambda _: close())
    win.update_idletasks()
    x = max(0, parent.winfo_rootx()+(parent.winfo_width()-win.winfo_reqwidth())//2)
    win.geometry(f'+{x}+{max(0,parent.winfo_rooty()+18)}')
    win.grab_set()
    entries[0].focus_set()
    parent.wait_window(win)
    if parent.winfo_exists():
        parent.grab_set()

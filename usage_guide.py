"""In-app help. Navigation only observes the same activity as the dashboard."""
import tkinter as tk

from agent_panel import activity_source
from desktop_ui import (Button, FACE, GOLD, GREEN, INK, LINE, PAPER, SECONDARY,
                        agent_dialog, divider, label)
from visual import LABEL
from work_time import clock_text


PAGES = (
    ('连接小屏', '先让醺儿连上电脑', (
        ('接好 USB 数据线', '用支持数据传输的线连接小屏，保持桌面程序运行。\n首次配网请打开「设置 → 无线连接」，选择 2.4 GHz Wi-Fi。'),
        ('看连接状态', '看到绿色圆点和「已连接」后，小屏会同步电脑时间。\n显示 Wi-Fi 后可拔线使用电池，电脑程序需保持运行。'),
        ('如果一直在等待连接', '关闭串口监视器和重复打开的醺儿窗口，再插拔数据线。\n小屏离线时也能播放动画，请以连接状态为准。'),
    )),
    ('Agent 接入', '让任务自动触发状态', (
        ('选择你用的 Agent', '点下方「Agent 接入」，在客户端旁点「接入」。\n核对路径后确认。已接入的用户可直接检查授权。'),
        ('Codex 还要信任钩子', '打开 Codex 的「设置 → Hooks」，命令行输入 /hooks。\n逐项核对指向本项目 agent_hook.py 的命令。\n确认无误后选择信任，再新建会话。'),
        ('如果你用的是 DeepSeek Harness 桌面版', '接入时选择用户目录下的 .dsh/profiles/desktop。\n确认加载插件后，重启 DeepSeek Harness。'),
    )),
    ('验证同步', '发一条真实任务试试', (
        ('观察上方的实时状态', '在客户端发一句“请阅读项目说明，归纳三个要点”。\n留意上方状态和计时。任务结束时会显示「任务完成」。'),
        ('确认事件来自哪里', '「本机钩子」表示收到了客户端的自动通知。\n「项目上报」来自项目状态文件。\n「测试显示」只验证显示功能，无法确认自动同步。'),
        ('如果始终显示待机', '检查客户端是否已启用并信任钩子，再新建会话。\n若电脑状态已变化但小屏没变，请检查 Wi-Fi 或 USB 连接。'),
    )),
    ('音乐律动', '长按半秒，切换到音乐律动', (
        ('切换页面', '长按小屏后点选页面，或按住左右滑动后松开。\n工作计时会在后台继续。切回工作页即可查看。'),
        ('控制电脑上的播放器', '单击播放或暂停，双指上滑上一首、下滑下一首。\n双指左右滑调节音量，双指连点两次切换静音。\n也可以直接点右侧的上一首、播放和下一首图标。'),
        ('让醺儿跟着节拍动起来', '音乐页分析电脑默认输出的声音，不使用麦克风。\n播放器支持系统媒体信息时，会显示曲名、歌手和进度。'),
    )),
    ('日常使用', '读懂小屏上的数字', (
        ('时钟和工作计时', '左侧显示本地时间，右侧「工作」从新任务开始计时。\n等待确认也计时。完成或出错后，待机会保留本次时长。'),
        ('醉酒值和举杯', '醉酒值跟随电脑 CPU 使用率。点「和醺儿喝一杯」，\n掷出 1 到 10 点，看看醺儿的反应。'),
        ('按需设置 API 余额', '在「设置」选择额度服务并填写 API Key，\n点「保存并刷新」。不需要余额时可留空。'),
    )),
)


def show_guide(root, read_usb, read_agent, work_time, edit_settings, music=None, setup_screen=None):
    win = tk.Toplevel(root)
    win.withdraw()
    win.title('醺儿 · 使用引导')
    win.transient(root)
    win.resizable(False, False)
    win.configure(bg=PAPER, padx=22, pady=18)
    header = tk.Frame(win, bg=PAPER)
    header.pack(fill='x')
    label(header, '使用引导', 21, INK, True).pack(side='left')
    connection = label(header, '', 13, SECONDARY)
    connection.pack(side='right')
    live = label(win, '', 13, SECONDARY)
    live.pack(anchor='w', pady=(6, 16))

    def update_shortcut():
        if index == 0 and setup_screen:
            shortcut.set_state('安装小屏固件', True)
        elif PAGES[index][0] == '音乐律动':
            page = music.page if music else None
            shortcut.set_state('切回工作页' if page else '切到音乐页', page is not None)
        else:
            shortcut.set_state('打开设置' if index == len(PAGES) - 1 else 'Agent 接入', True)

    def refresh():
        usb = read_usb()
        port, _, report = usb.partition(' · ')
        online = '已连接' in report or '板载播放' in report
        offline = '本地预览' if usb == '仅预览' else '等待连接小屏'
        connection.config(text=f'●  已连接  ·  {port}' if online else offline,
                          fg=GREEN if online else GOLD)
        agent = read_agent()
        source = activity_source(agent) or '暂无活动事件'
        live.config(text=f'{LABEL[agent.state]}   ·   {source}   ·   工作 {clock_text(work_time.seconds)}')
        if PAGES[index][0] == '音乐律动':
            update_shortcut()
            if music and music.page == 1:
                live.config(text='音乐律动   ·   ' + (music.audio_state or '正在连接扬声器'))
        win.after(500, refresh)

    tabs = tk.Frame(win, bg=LINE)
    tabs.pack(fill='x')
    content = tk.Frame(win, bg=PAPER)
    content.pack(fill='x', pady=(18, 4))
    content.columnconfigure(0, weight=1)
    panels, buttons = [], []
    index = 0

    def select(n):
        nonlocal index
        index = max(0, min(n, len(PAGES) - 1))
        panels[index].tkraise()
        for i, tab in enumerate(buttons):
            tab.configure(bg='#642131' if i == index else '#281b21',
                          fg=INK if i == index else SECONDARY)
            tab.grid_configure(pady=(0, 0 if i == index else 2))
        back.set_state('上一步', index > 0)
        forward.set_state('完成' if index == len(PAGES) - 1 else '下一步', True)
        update_shortcut()

    for i, (title, headline, items) in enumerate(PAGES):
        tabs.columnconfigure(i, weight=1, uniform='steps', minsize=88)
        tab = tk.Button(tabs, text=title, command=lambda i=i: select(i), font=(FACE, -14, 'bold'),
                        bd=0, relief='flat', activebackground='#8d2d41', activeforeground=INK,
                        cursor='hand2', pady=8, takefocus=True)
        tab.grid(row=0, column=i, sticky='nsew', padx=(0, 1 if i < len(PAGES) - 1 else 0))
        tab.bind('<Return>', lambda _, i=i: select(i))
        buttons.append(tab)
        panel = tk.Frame(content, bg=PAPER)
        panels.append(panel)
        panel.grid(row=0, column=0, sticky='nsew')
        label(panel, headline, 18, INK, True).pack(anchor='w', pady=(0, 14))
        for number, (name, detail) in enumerate(items, 1):
            if i == 0 and number == 3 and setup_screen:
                name = '安装固件或更换动画'
                detail = '点「安装小屏固件 → 打开动画目录」，按说明放入文件。\n再按提示备份并刷写。空目录只显示界面和背景。'
            row = tk.Frame(panel, bg=PAPER)
            row.pack(fill='x', pady=(0, 14))
            label(row, f'{number:02}', 14, GOLD, True).grid(row=0, column=0, padx=(0, 12))
            label(row, name, 14, INK, True).grid(row=0, column=1, sticky='w')
            label(row, detail, 14, SECONDARY, justify='left', wraplength=395).grid(
                row=1, column=1, sticky='w', pady=(4, 0))

    def open_shortcut():
        if index == 0 and setup_screen:
            setup_screen(win)
            win.grab_set()
            win.focus_set()
        elif PAGES[index][0] == '音乐律动':
            if music and music.page is not None:
                music.request = 1 - music.page
        elif index == len(PAGES) - 1:
            edit_settings(win)
            if win.winfo_exists():
                win.grab_set()
                win.focus_set()
        else:
            agent_dialog(win, read_agent, work_time)

    def advance():
        if index == len(PAGES) - 1:
            win.destroy()
        else:
            select(index + 1)

    divider(win).pack(fill='x', pady=(0, 12))
    actions = tk.Frame(win, bg=PAPER)
    actions.pack(fill='x')
    shortcut = Button(actions, 'Agent 接入', open_shortcut, 110)
    shortcut.pack(side='left')
    forward = Button(actions, '下一步', advance, 112, primary=True)
    forward.pack(side='right')
    back = Button(actions, '上一步', lambda: select(index - 1), 86)
    back.pack(side='right', padx=10)
    select(0)
    refresh()
    win.bind('<Escape>', lambda _: win.destroy())
    win.bind('<Left>', lambda _: select(index - 1))
    win.bind('<Right>', lambda _: select(index + 1))
    win.update_idletasks()
    w, h = win.winfo_reqwidth(), win.winfo_reqheight()
    x = root.winfo_rootx() + (root.winfo_width() - w) // 2
    y = root.winfo_rooty() + (root.winfo_height() - h) // 2
    win.geometry(f'+{max(0, min(x, win.winfo_screenwidth() - w - 12))}'
                 f'+{max(0, min(y, win.winfo_screenheight() - h - 60))}')
    win.deiconify()
    win.grab_set()
    forward.focus_set()
    root.wait_window(win)

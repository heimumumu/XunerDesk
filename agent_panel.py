"""Per-client, opt-in hook setup and local diagnostics."""
import json
import os
from pathlib import Path
import shutil
import sys
import time
import tkinter as tk
from tkinter import filedialog, messagebox
from datetime import datetime

from agent_sync import ROOT, project_events, sessions, signature
from feeds import DATA, atomic_json, event_id
from dsh_setup import profiles, update_dsh
from agent_hook import publish

CLIENTS = {
    'claude': ('Claude Code', '.claude/settings.json',
               'UserPromptSubmit PreToolUse PermissionRequest PostToolUse Stop StopFailure SessionEnd'),
    'gemini': ('Gemini CLI', '.gemini/settings.json',
               'BeforeAgent BeforeTool AfterTool AfterAgent SessionEnd'),
    'cursor': ('Cursor', '.cursor/hooks.json',
               'beforeSubmitPrompt preToolUse postToolUse stop sessionEnd'),
    'copilot': ('VS Code / Copilot', '.copilot/hooks/xuner.json',
                'userPromptSubmitted preToolUse postToolUse agentStop sessionEnd'),
    'codex': ('Codex', '.codex/hooks.json',
              'UserPromptSubmit PreToolUse PermissionRequest PostToolUse Stop SessionEnd'),
}

TEST_SESSION = 'panel-test'


def activity_source(activity):
    if not activity.at:
        return ''
    if activity.session == event_id(signature('selftest', TEST_SESSION)):
        return '测试显示'
    if (activity.session or '').startswith('dsh-'):
        return 'DeepSeek Harness'
    if activity.session in sessions.active_ids:
        return '本地会话'
    if any(sid == activity.session for _, _, sid in project_events(time.time())):
        return '项目上报'
    return '本机钩子'


def target(client):
    folder, file = CLIENTS[client][1].split('/', 1)
    env = {'codex': 'CODEX_HOME', 'claude': 'CLAUDE_CONFIG_DIR', 'copilot': 'COPILOT_HOME'}
    base = os.getenv(env[client]) if client in env else None
    return Path(base or Path.home() / folder) / file


def hook_command(client, event):
    exe = Path(sys.executable)
    if exe.name.lower() == 'pythonw.exe':
        exe = exe.with_name('python.exe')
    script = ROOT / 'agent_hook.py'
    if not exe.is_file() or not script.is_file():
        raise ValueError('找不到 Python 或 agent_hook.py')
    if any(ch in str(p) for p in (exe, script) for ch in '"$%\x60!&|<>^'):
        raise ValueError('路径含命令行特殊字符，请改用手动接入。')
    def quote(path):
        s = path.as_posix()
        return f'"{s}"' if ' ' in s else s
    prefix = '& ' if client in ('cursor', 'copilot') and ' ' in str(exe) else ''
    flags = ' -B' if (ROOT / 'runtime' / 'python311._pth').is_file() else ''
    return f'{prefix}{quote(exe)}{flags} {quote(script)} --source {client} {event}'


def configure(config, client, remove=False):
    """Edit only this installation's commands. Do not alter trust settings."""
    if not isinstance(config, dict):
        raise ValueError('配置根节点不是对象')
    flat = client in ('cursor', 'copilot')
    if flat and not remove and config.setdefault('version', 1) != 1:
        raise ValueError('不支持此版本的钩子文件')
    hooks = config.setdefault('hooks', {})
    if not isinstance(hooks, dict):
        raise ValueError('hooks 不是对象')
    for name in CLIENTS[client][2].split():
        command = hook_command(client, name)
        rows = hooks.get(name, [])
        if not isinstance(rows, list):
            raise ValueError(f'{name} 格式不兼容')
        def ours(row):
            if not isinstance(row, dict):
                return False
            if not flat:
                inner = row.get('hooks')
                if not isinstance(inner, list) or len(inner) != 1:
                    return False
                row = inner[0]
            if not isinstance(row, dict):
                return False
            value = str(row.get('command', '')).replace('\\', '/')
            return value == command or (client == 'codex' and value == command.split(' --source ')[0])
        rest = [row for row in rows if not ours(row)]
        if not remove:
            entry = {'command': command}
            if client != 'cursor':
                entry['type'] = 'command'
            if not flat:
                entry['timeout'] = 3000 if client == 'gemini' else 3
                entry = {'hooks': [entry]}
            rest.append(entry)
        if rest:
            hooks[name] = rest
        elif rows:
            hooks.pop(name, None)
    return config


def update_config(client, remove):
    path = target(client)
    if path.is_symlink():
        raise ValueError('请手动检查符号链接配置。')
    raw = path.read_bytes() if path.exists() else None
    if raw is None and remove:
        return '没有找到配置'
    config = json.loads(raw.decode('utf-8-sig')) if raw is not None else {}
    before = json.dumps(config, sort_keys=True)
    configure(config, client, remove)
    if before == json.dumps(config, sort_keys=True):
        return '配置无需变更'
    if raw is not None:
        backup = path.with_name(path.name + f'.xuner-{time.time_ns()}.bak')
        shutil.copy2(path, backup)
    if (path.read_bytes() if path.exists() else None) != raw:
        raise ValueError('配置同时被修改，请重试')
    atomic_json(path, config)
    return '已移除醺儿钩子' if remove else '已写入，请在客户端核对授权并新建会话'


def open_panel(root, read, work_time):
    from work_time import clock_text
    win = getattr(root, '_agent_panel', None)
    if win is not None and win.winfo_exists():
        win.lift()
        win.focus_set()
        return win
    win = root._agent_panel = tk.Toplevel(root)
    win.title('醺儿 · Agent 接入')
    bg, fg, gold, faint = '#160f14', '#fff1dd', '#e8b783', '#c8aea3'
    win.configure(bg=bg, padx=22, pady=16)
    win.resizable(False, False)

    def label(text, row, color=fg, size=10, span=3):
        widget = tk.Label(win, text=text, font=('Microsoft YaHei UI', size),
                          anchor='w', bg=bg, fg=color, justify='left')
        widget.grid(row=row, column=0, columnspan=span, sticky='ew', pady=3)
        return widget

    def button(text, row, col, action):
        tk.Button(win, text=text, command=action, relief='flat', bd=0,
                  font=('Microsoft YaHei UI', 10), bg='#41262a', fg=fg,
                  activebackground='#693a33', activeforeground=fg, padx=10, pady=4
                  ).grid(row=row, column=col, sticky='ew', padx=3, pady=4)

    live = label('等待状态', 0, gold, 14)
    info = label('本地状态', 1, faint)
    label('会话日志解析    ' + ('已开启' if sessions.enabled else '已关闭'), 2)
    label('写入前会展示路径，已有文件会在原目录备份。', 3, faint)

    def setup(client, remove):
        verb = '移除' if remove else '接入'
        details = ('只移除本项目对应的事件。' if remove else
                   '匹配事件时运行本项目的 agent_hook.py。\n仅记录状态、时间和会话摘要，不保留对话。')
        if messagebox.askokcancel(verb + ' ' + CLIENTS[client][0],
                                  f'{target(client)}\n\n{details}', parent=win):
            try:
                messagebox.showinfo('醺儿', update_config(client, remove), parent=win)
            except (ValueError, TypeError, OSError, RecursionError) as exc:
                messagebox.showerror('无法更新', str(exc), parent=win)

    for row, (key, spec) in enumerate(CLIENTS.items(), 4):
        label(spec[0], row, size=11, span=1)
        button('接入', row, 1, lambda key=key: setup(key, False))
        button('移除', row, 2, lambda key=key: setup(key, True))

    def harness(remove):
        base = profiles()
        directory = filedialog.askdirectory(
            parent=win, mustexist=True, initialdir=str(base if base.is_dir() else Path.home()),
            title='选择 DeepSeek Harness 的配置目录，如 .dsh/profiles/web')
        if not directory:
            return
        profile = Path(directory)
        verb = '移除' if remove else '接入'
        detail = ('取消加载醺儿插件，保留备份及对应插件副本。' if remove else
                  '将在这个配置下加载醺儿本地插件，仅保存实时状态和时间。\n'
                  '不读取聊天记录，不使用 API Key。')
        if not messagebox.askokcancel(verb + ' DeepSeek Harness',
                                      f"{profile / 'cordis.patch.yml'}\n\n{detail}", parent=win):
            return
        try:
            messagebox.showinfo('醺儿', update_dsh(profile, DATA / 'events', remove), parent=win)
        except (ValueError, TypeError, OSError, RecursionError) as exc:
            messagebox.showerror('无法更新', str(exc), parent=win)

    label('DeepSeek Harness', 9, size=11, span=1)
    button('接入', 9, 1, lambda: harness(False))
    button('移除', 9, 2, lambda: harness(True))

    def test():
        import io
        import unittest
        import test_agent_sync
        stream = io.StringIO()
        suite = unittest.defaultTestLoader.loadTestsFromModule(test_agent_sync)
        result = unittest.TextTestRunner(stream=stream).run(suite)
        if result.wasSuccessful():
            messagebox.showinfo('状态自检', f'{result.testsRun} 项本地检查通过', parent=win)
        else:
            messagebox.showerror('状态自检', stream.getvalue()[-1300:], parent=win)

    label('测试显示会发送一条本机状态事件，约 4 秒后结束。', 10, faint)
    def emit():
        def event(name):
            publish({'session_id': TEST_SESSION, 'hook_event_name': name}, 'selftest')
        event('PreToolUse')
        root.master.after(4000, lambda: event('Stop'))

    button('运行自检', 11, 0, test)
    button('测试显示', 11, 1, emit)
    button('关闭', 11, 2, win.destroy)
    names = dict(idle='待机', working='正在工作', thinking='正在思考',
                 done='任务完成', error='任务出错', waiting='等待确认')
    def poll():
        if not win.winfo_exists():
            return
        a = read()
        live.config(text=names.get(a.state, '未知') + '    ·    工作时间  ' + clock_text(work_time.seconds))
        stamp = datetime.fromtimestamp(a.at).strftime('%H:%M:%S') if a.at else '暂无有效事件'
        channel = activity_source(a)
        info.config(text='最近状态    ' + stamp + ('    /    ' + channel if a.at else ''))
        win.after(600, poll)
    poll()
    return win

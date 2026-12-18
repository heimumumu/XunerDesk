"""Windowed entry point for the offline installation."""
import ctypes
from pathlib import Path
import sys
import tkinter as tk
from tkinter import messagebox
from types import SimpleNamespace


def main():
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.CreateMutexW.restype=ctypes.c_void_p
    handle=kernel.CreateMutexW(None,False,'Local\\XunerDeskOffline')
    if handle and ctypes.get_last_error()==183:
        user=ctypes.windll.user32
        window=user.FindWindowW(None,'醺儿桌面状态屏')
        if window:
            user.ShowWindow(window,9)
            user.SetForegroundWindow(window)
        else:
            messagebox.showinfo('醺儿','程序已经打开，请稍候。')
        return
    from xuner import App, DATA
    root=tk.Tk()
    root.iconbitmap(default=str(Path(__file__).with_name('xuner.ico')))
    app=App(root,SimpleNamespace(preview='--preview' in sys.argv, port=''))
    first=DATA/'guide-v1.seen'
    if not first.exists() or '--guide' in sys.argv:
        def guide():
            app.show_guide()
            first.parent.mkdir(parents=True,exist_ok=True)
            first.touch()
        root.after(500,guide)
    root.mainloop()


if __name__=='__main__':
    try:
        main()
    except Exception as exc:
        messagebox.showerror('醺儿启动失败', '请关闭重复打开的窗口，再重新安装桌面程序。\n错误类型：'+type(exc).__name__)


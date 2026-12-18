"""Optional, explicit provisioning of one Waveshare ESP32-S3-Touch-LCD-3.5."""
import hashlib
import json
import os
from pathlib import Path
import queue
import re
import shutil
import sys
import threading
import tempfile
import time
import tkinter as tk
from tkinter import messagebox, ttk
from serial.tools.list_ports import comports

from desktop_ui import PAPER, INK, GOLD, GREEN, WINE, SECONDARY, FACE, Button, label
from feeds import DATA
from local_art import FOLDER, sources
from pack_screen import MAGIC, make_pack

MODEL = 'Waveshare ESP32-S3-Touch-LCD-3.5'
FIRMWARE = Path(__file__).resolve().parent / 'firmware'
BACKUPS = DATA / 'screen-backups'
SIZE, APP, TABLE, ART = 0x1000000, 0x10000, 0x8000, 0x210000
SLOTS = {0:'bootloader.bin', TABLE:'partition-table.bin', APP:'app.bin', ART:'screen_assets.bin'}


class SetupError(Exception):
    pass


def require(check, why):
    if not check:
        raise SetupError(why)


def serial_id(s):
    return re.sub('[:-]', '', s or '').lower()


def target():
    ports=[p for p in comports() if (p.vid,p.pid)==(0x303a,0x1001)]
    require(ports,'没找到小屏。请用 USB 数据线直连电脑，再点「重新检测」。')
    require(len(ports)==1,'发现多块开发板。请只连接要安装的这一块，再重新检测。')
    port=ports[0]
    mac=serial_id(port.serial_number)
    require(re.fullmatch('[0-9a-f]{12}',mac),'无法核对设备编号，请换用小屏的原生 USB 数据口。')
    return port.device,mac


def images(folder=FIRMWARE):
    checks=json.loads((folder/'checksums.json').read_bytes())
    parts={address:(folder/name).read_bytes() for address,name in SLOTS.items()}
    for (address,name),limit in zip(SLOTS.items(),(TABLE,0x9000,ART,SIZE)):
        data=parts[address]
        require(data and address+len(data)<=limit and hashlib.sha256(data).hexdigest()==checks[name],
                '固件校验未通过，请重新安装醺儿桌面程序。')
    require(parts[0][0]==0xe9 and parts[APP][:1]==b'\xe9' and parts[APP][12:14]==b'\x09\x00'
            and b'XUNER_MUSIC ' in parts[APP] and MAGIC in parts[APP] and parts[ART].startswith(MAGIC)
            and len(parts[TABLE])==0xc00,'固件与小屏不匹配。')
    return parts


def plan(old, parts):
    require(len(old)==SIZE,'未能完整读取 16 MB 备份。')
    def same(addr):
        return old[addr:addr+len(parts[addr])]==parts[addr]
    if same(TABLE) and same(ART) and old[0]==0xe9:
        if same(APP):
            return []
        if b'XUNER4 ' in old[APP:ART]:
            return [(APP,parts[APP])]
    # No full-chip erase. Keep existing data outside these four firmware regions.
    return [(a,parts[a]) for a in (ART,APP,TABLE,0) if not same(a)]


def program(expected, report, confirm, tool, backup_dir=BACKUPS, directory=FOLDER):
    parts=images()
    # Resolve and decode local inputs before opening the serial port.
    try:
        art,_ = sources(directory)
        if any(art.values()):
            parts[ART] = make_pack(directory,report)
        elif directory and Path(directory).is_dir() and any(
                p.suffix.lower() in ('.mp4','.gif','.png','.mov','.webm','.avi','.jpg','.jpeg')
                for p in Path(directory).iterdir()):
            raise ValueError('没有识别到动画，请按文件夹里的说明命名，例如 工作1.mp4。')
    except (OSError, ValueError) as exc:
        raise SetupError(str(exc)) from exc
    backup_dir.mkdir(parents=True,exist_ok=True)
    require(shutil.disk_usage(backup_dir).free>SIZE*2,'请先为小屏备份腾出至少 32 MB 磁盘空间。')
    require(target()==expected,'设备已变化，请重新检测。')
    port,mac=expected
    report('正在核对芯片、设备编号和闪存容量…')
    with tool.detect_chip(port,connect_attempts=4) as chip:
        esp=chip
        try:
            require(chip.CHIP_NAME=='ESP32-S3' and not chip.secure_download_mode,
                    '芯片型号不匹配或设备不支持普通下载，已停止。')
            require(bytes(chip.read_mac()).hex()==mac,'设备编号不符，已停止。')
            require(not chip.get_secure_boot_enabled() and not chip.get_flash_encryption_enabled(),
                    '这块板已开启安全启动或闪存加密，不能安装。')
            esp=tool.run_stub(chip)
            esp.change_baud(921600)
            tool.attach_flash(esp)
            require(tool.detect_flash_size(esp)=='16MB','需要 16 MB 闪存的小屏，未写入。')
            prefix=time.strftime('%Y%m%d-%H%M%S')+'-'+mac[-6:]+'-'
            folder=Path(tempfile.mkdtemp(prefix=prefix,dir=backup_dir))
            path=folder/'before.bin'
            report('正在备份完整的 16 MB 闪存，约需 2～4 分钟。请保持连接。')
            tool.read_flash(esp,0,SIZE,output=str(path),no_progress=True)
            old=path.read_bytes()
            require(len(old)==SIZE,'备份不完整，未写入。')
            report('正在对照设备校验备份…')
            tool.verify_flash(esp,[(0,old)])
            (folder/'before.sha256').write_text(hashlib.sha256(old).hexdigest()+'  before.bin\n',encoding='ascii')
            changes=plan(old,parts)
            if not changes:
                return '设备已是当前版本，无需写入。'
            app_only=[a for a,_ in changes]==[APP]
            if not confirm(app_only,folder):
                return '已取消安装，原有固件没有改动。'
            require(bytes(esp.read_mac()).hex()==mac,'设备编号不符，已停止。')
            report('正在更新应用，请勿断电…' if app_only else '正在安装小屏程序和动画，约需几分钟。请勿断电。')
            tool.write_flash(esp,sorted(changes))
            report('正在校验写入结果，请保持连接…')
            tool.verify_flash(esp,sorted(parts.items()) if not app_only else
                              [(0,old[:APP]),(APP,parts[APP]),(ART,old[ART:])])
            return '固件已写入并校验。如仍黑屏，请短按一次 RESET。'
        finally:
            try:
                tool.reset_chip(esp)
            except Exception:
                report('请在操作结束后轻按一次 RESET。')


def show_setup(parent):
    win=tk.Toplevel(parent)
    win.title('醺儿 · 安装小屏固件')
    win.configure(bg=PAPER,padx=24,pady=20)
    win.transient(parent)
    win.resizable(False,False)
    label(win,'安装小屏固件',20,INK,True).pack(anchor='w')
    label(win,MODEL+'  ·  16 MB',14,GOLD,True).pack(anchor='w',pady=(6,16))
    label(win,'默认不含角色。放入自己的动画后，再点「备份并检查」。\n修改动画需要重新写入小屏，无需重新编译。',14,
          SECONDARY,justify='left').pack(anchor='w')
    def open_art():
        FOLDER.mkdir(parents=True,exist_ok=True)
        os.startfile(FOLDER)
    Button(win,'打开动画目录',open_art,150).pack(anchor='w',pady=(8,0))
    status=label(win,'',14,INK,justify='left',anchor='w',width=50,wraplength=400,height=4)
    status.pack(fill='x')
    bar=ttk.Progressbar(win,mode='indeterminate')
    bar.pack(fill='x',pady=(0,10))
    checked=tk.BooleanVar(value=False)
    check=tk.Checkbutton(win,text='我已核对型号，只连接了要安装的这块小屏',variable=checked,
                         font=(FACE,-14),bg=PAPER,fg=INK,activebackground=PAPER,
                         activeforeground=GOLD,selectcolor='#592735',bd=0)
    check.pack(anchor='w')
    row=tk.Frame(win,bg=PAPER)
    row.pack(fill='x',pady=(14,0))
    events=queue.Queue()
    busy=False
    board=None
    def refresh():
        nonlocal board
        checked.set(False)
        try:
            board=target()
            status.config(text=f'发现设备  ·  {board[0]}    编号尾号 {board[1][-6:].upper()}\n先备份，再由你确认是否写入。',fg=GREEN)
        except SetupError as exc:
            board=None
            status.config(text=str(exc),fg=GOLD)
        launch.set_state('备份并检查',bool(board))
    def close():
        if not busy:
            win.destroy()
    def ask(app_only,folder):
        reply=queue.Queue()
        events.put(('ask',(app_only,folder,reply)))
        return reply.get()
    def worker():
        # pythonw has no console streams. esptool expects file-like objects.
        previous=sys.stdout,sys.stderr
        def report(text):
            events.put(('notice',text))
        try:
            with open(os.devnull,'w',encoding='utf-8') as sink:
                try:
                    if sys.stdout is None: sys.stdout=sink
                    if sys.stderr is None: sys.stderr=sink
                    import esptool
                    result=program(board,report,ask,esptool)
                finally:
                    sys.stdout,sys.stderr=previous
            events.put(('done',result))
        except SetupError as exc:
            events.put(('error',str(exc)))
        except Exception as exc:
            events.put(('error','操作未完成。请检查 USB 和可用空间，关闭串口工具后重试。\n'
                       '若连接失败，按住 BOOT，轻按 RESET，松开 BOOT。\n'+type(exc).__name__))
    def poll():
        nonlocal busy
        while not events.empty():
            kind,value=events.get_nowait()
            if kind=='ask':
                app_only,folder,reply=value
                msg=('只更新醺儿程序，保留板载动画。' if app_only else
                     '将写入固件和本地动画。空目录会移除小屏原有角色显示，原设备数据可能无法继续使用。')
                answer=messagebox.askyesno('确认写入小屏',f'{MODEL}\n{board[0]}  ·  尾号 {board[1][-6:]}\n\n{msg}\n\n已完整备份至\n{folder}\n\n确认现在写入吗？',
                                           icon='warning',default='no',parent=win)
                reply.put(answer)
            elif kind=='notice':
                status.config(text=value,fg=GOLD)
            else:
                busy=False
                bar.stop()
                status.config(text=value,fg=GREEN if kind=='done' else WINE)
                check.config(state='normal')
                detect.set_state('重新检测',True)
                launch.set_state('关闭并连接',True)
                launch.command=close
                return
        win.after(150,poll)
    def run():
        nonlocal busy
        if busy or not board: return
        if not checked.get():
            messagebox.showinfo('请核对型号','请先核对小屏背面的完整型号，并勾选确认。',parent=win)
            return
        art,_ = sources(FOLDER)
        if not any(art.values()) and not messagebox.askyesno(
                '没有检测到动画','将安装不含角色的默认界面，原有动画将不再显示。继续吗？',
                parent=win,default='no'):
            return
        busy=True
        check.config(state='disabled')
        bar.start(12)
        launch.set_state('请稍候',False)
        detect.set_state('重新检测',False)
        threading.Thread(target=worker,daemon=True).start()
        win.after(150,poll)
    def redetect():
        launch.command=run
        refresh()
    detect=Button(row,'重新检测',redetect,105)
    detect.pack(side='left')
    def backups():
        BACKUPS.mkdir(exist_ok=True,parents=True)
        os.startfile(BACKUPS)
    Button(row,'查看备份',backups,105).pack(side='left',padx=9)
    launch=Button(row,'备份并检查',run,144,primary=True)
    launch.pack(side='right')
    win.protocol('WM_DELETE_WINDOW',close)
    win.bind('<Escape>',lambda _:close())
    refresh()
    win.update_idletasks()
    x=parent.winfo_rootx()+(parent.winfo_width()-win.winfo_width())//2
    y=parent.winfo_rooty()+(parent.winfo_height()-win.winfo_height())//2
    win.geometry(f'+{max(x,0)}+{max(y,0)}')
    win.grab_set()
    parent.wait_window(win)


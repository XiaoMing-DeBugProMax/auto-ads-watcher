# -*- coding: utf-8 -*-
"""一键环境诊断：只读不点，把「为什么跑不起来」需要的信息全打包成一个 zip。

设计原则：
  * 绝不动鼠标键盘、绝不点游戏（只截图 + 做一次识别）
  * 任何一步失败都不中断，失败原因本身写进报告（往往就是病根）
  * 生成的 zip 直接发给开发者即可，不需要用户描述现象

用法：
    runtime\\python.exe collect_diag.py [--out 目录]
"""
import ctypes
import ctypes.wintypes as wt
import hashlib
import io
import os
import platform
import subprocess
import sys
import time
import traceback
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
TITLE_KEY = "亡灵天灾"
MAX_LOG_LINES = 300
MAX_SHOT = 6

u32 = ctypes.WinDLL("user32", use_last_error=True)
k32 = ctypes.WinDLL("kernel32", use_last_error=True)


# ---------------------------------------------------------------- 基础工具
def set_dpi_aware():
    try:
        u32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            try:
                u32.SetProcessDPIAware()
            except Exception:
                pass


def is_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def sha256_of(path):
    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for b in iter(lambda: f.read(65536), b""):
                h.update(b)
        return h.hexdigest()[:16]
    except Exception as e:
        return f"<读取失败 {e}>"


def run(cmd, timeout=25):
    """跑一条命令，返回 (ok, 文本)。不抛异常。"""
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=timeout,
                           creationflags=0x08000000)  # CREATE_NO_WINDOW
        out = (p.stdout or b"") + (p.stderr or b"")
        for enc in ("utf-8", "gbk", "mbcs"):
            try:
                return True, out.decode(enc)
            except Exception:
                continue
        return True, out.decode("utf-8", "replace")
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"


# ---------------------------------------------------------------- 窗口枚举
class WND:
    __slots__ = ("hwnd", "title", "cls", "rect", "pid", "minimized", "visible")

    def __init__(self, hwnd, title, cls, rect, pid, minimized, visible):
        self.hwnd = hwnd
        self.title = title
        self.cls = cls
        self.rect = rect
        self.pid = pid
        self.minimized = minimized
        self.visible = visible

    @property
    def area(self):
        x0, y0, x1, y1 = self.rect
        return max(0, x1 - x0) * max(0, y1 - y0)


def enum_windows():
    out = []
    EnumProc = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

    def cb(h, l):
        try:
            n = u32.GetWindowTextLengthW(h)
            title = ""
            if n:
                buf = ctypes.create_unicode_buffer(n + 1)
                u32.GetWindowTextW(h, buf, n + 1)
                title = buf.value
            cbuf = ctypes.create_unicode_buffer(256)
            u32.GetClassNameW(h, cbuf, 256)
            r = wt.RECT()
            u32.GetWindowRect(h, ctypes.byref(r))
            pid = wt.DWORD()
            u32.GetWindowThreadProcessId(h, ctypes.byref(pid))
            out.append(WND(h, title, cbuf.value,
                           (r.left, r.top, r.right, r.bottom), pid.value,
                           bool(u32.IsIconic(h)), bool(u32.IsWindowVisible(h))))
        except Exception:
            pass
        return True

    u32.EnumWindows(EnumProc(cb), 0)
    return out


def client_size(hwnd):
    r = wt.RECT()
    u32.GetClientRect(hwnd, ctypes.byref(r))
    return r.right - r.left, r.bottom - r.top


def proc_names(pids):
    """pid -> exe 名（一次性 tasklist 更省事）。"""
    ok, txt = run(["tasklist", "/fo", "csv", "/nh"])
    m = {}
    if not ok:
        return m
    for line in txt.splitlines():
        parts = [p.strip('"') for p in line.split('","')]
        if len(parts) >= 2:
            try:
                m[int(parts[1])] = parts[0]
            except Exception:
                pass
    return m


# ---------------------------------------------------------------- 主流程
def main():
    set_dpi_aware()
    out_arg = None
    for i, a in enumerate(sys.argv):
        if a == "--out" and i + 1 < len(sys.argv):
            out_arg = sys.argv[i + 1]

    ts = time.strftime("%Y%m%d_%H%M%S")
    outdir = out_arg or os.path.join(HERE, "诊断_" + ts)
    os.makedirs(outdir, exist_ok=True)

    L = []          # 报告行
    issues = []     # 明确的问题清单

    def w(s=""):
        L.append(s)
        print(s)

    def sec(t):
        w("")
        w("=" * 58)
        w(t)
        w("=" * 58)

    # ---------- 0. 头部 ----------
    sec("自动看广告 · 环境诊断报告")
    w(f"生成时间   : {time.strftime('%Y-%m-%d %H:%M:%S')}")
    w(f"程序目录   : {HERE}")
    w(f"路径含中文 : {'是（一般无影响）' if any(ord(c) > 127 for c in HERE) else '否'}")
    w(f"Python     : {sys.version.split()[0]}  ({sys.executable})")
    w(f"命令行     : {' '.join(sys.argv)}")

    # 版本指纹：对得上才知道对方跑的是哪份代码
    w("")
    w("代码指纹（发给开发者便于确认版本）：")
    for fn in ("auto_ads.py", "game.py", "gcap.py"):
        p = os.path.join(HERE, fn)
        if os.path.isfile(p):
            st = os.stat(p)
            w(f"  {fn:14s} sha256={sha256_of(p)}  "
              f"大小={st.st_size}  改动={time.strftime('%Y-%m-%d %H:%M', time.localtime(st.st_mtime))}")
        else:
            w(f"  {fn:14s} 缺失！")
            issues.append(f"缺少文件 {fn}")

    try:
        free = ctypes.c_ulonglong()
        k32.GetDiskFreeSpaceExW(ctypes.c_wchar_p(HERE), None, None, ctypes.byref(free))
        w(f"剩余磁盘   : {free.value / 1024 ** 3:.1f} GB")
    except Exception:
        pass

    # ---------- 1. 系统 ----------
    sec("[1] 系统 / 显示")
    w(f"Windows    : {platform.platform()}")
    w(f"系统版本   : {platform.win32_ver()}")
    w(f"64 位      : {platform.machine()}")
    adm = is_admin()
    w(f"管理员权限 : {'是' if adm else '否  ← 必须管理员，否则点不动游戏'}")
    if not adm:
        issues.append("没有管理员权限：游戏是提权进程，普通权限点不动（启动器会自提权，但可能被 UAC/杀软挡了）")

    # 锁屏 / 远程会话
    try:
        hdesk = u32.OpenInputDesktop(0, False, 0x0100)
        locked = hdesk == 0
        if hdesk:
            u32.CloseDesktop(hdesk)
        w(f"当前桌面   : {'锁屏/未登录/UAC 界面（抓不到游戏画面）' if locked else '正常交互桌面'}")
        if locked:
            issues.append("当前不在正常交互桌面（锁屏或 UAC 弹窗），此状态下无法抓帧")
    except Exception as e:
        w(f"当前桌面   : 检测失败 {e}")

    remote = u32.GetSystemMetrics(0x1000)  # SM_REMOTESESSION
    w(f"远程桌面   : {'是（WGC 可能抓不到画面）' if remote else '否'}")
    if remote:
        issues.append("正在远程桌面会话中，抓帧容易失败")

    mon = u32.GetSystemMetrics(80)   # SM_CMONITORS
    sw, sh = u32.GetSystemMetrics(0), u32.GetSystemMetrics(1)
    w(f"显示器数量 : {mon}")
    w(f"主屏分辨率 : {sw} x {sh}（含缩放前的物理像素判定见下）")
    try:
        dpi = u32.GetDpiForSystem()
        w(f"系统 DPI   : {dpi} ({dpi / 96:.0%} 缩放)")
    except Exception:
        try:
            hdc = u32.GetDC(0)
            dpi = ctypes.windll.gdi32.GetDeviceCaps(hdc, 88)
            u32.ReleaseDC(0, hdc)
            w(f"系统 DPI   : {dpi} ({dpi / 96:.0%} 缩放)")
        except Exception:
            pass
    if sw < 1000:
        issues.append(f"屏幕宽度只有 {sw}，脚本要求窗口宽度 >= 1000")

    # ---------- 2. 依赖 ----------
    sec("[2] 运行依赖")
    # 先单独看真实 cv2（cv2shim 一被导入就会往 sys.modules 里塞个假 cv2，之后再看就不准了）
    try:
        import cv2 as _cv2
        w(f"  {'cv2(真)':16s} 存在  {getattr(_cv2, '__file__', '?')}")
    except Exception:
        w(f"  {'cv2(真)':16s} 未安装（正常，由 cv2shim 顶替）")
    for mod in ("numpy", "PIL", "cv2shim", "windows_capture"):
        try:
            m = __import__(mod)
            v = getattr(m, "__version__", "") or ""
            w(f"  {mod:16s} OK  {v}")
        except Exception as e:
            w(f"  {mod:16s} 失败: {type(e).__name__}: {e}")
            issues.append(f"依赖 {mod} 导入失败：{e}")

    # ---------- 3. 游戏窗口 ----------
    sec("[3] 游戏窗口")
    wins = enum_windows()
    pmap = proc_names([x.pid for x in wins])
    hit = [x for x in wins if x.title and TITLE_KEY in x.title]
    gw = None
    if hit:
        hit.sort(key=lambda x: -x.area)
        gw = hit[0]
        w(f"找到窗口   : hwnd=0x{gw.hwnd:X}  \"{gw.title}\"")
        w(f"进程       : {pmap.get(gw.pid, '?')} (pid {gw.pid})")
        w(f"窗口类名   : {gw.cls}")
        w(f"窗口矩形   : {gw.rect}  面积={gw.area}")
        cw, ch = client_size(gw.hwnd)
        w(f"客户区尺寸 : {cw} x {ch}  ({cw / max(ch, 1):.3f}:1)")
        w(f"是否最小化 : {'是  ← 最小化不渲染，必须还原' if gw.minimized else '否'}")
        w(f"是否可见   : {'是' if gw.visible else '否  ← 被隐藏了'}")
        w(f"是否前台   : {'是' if u32.GetForegroundWindow() == gw.hwnd else '否（后台模式可正常跑）'}")
        if gw.minimized:
            issues.append("游戏窗口处于最小化状态：最小化后不渲染，抓不到画面（还原即可）")
        if not gw.visible:
            issues.append("游戏窗口不可见（被隐藏）")
        if cw < 1000:
            issues.append(f"游戏窗口宽度只有 {cw}px，脚本建议 >= 1000（把窗口拉宽）")
        if ch > cw:
            issues.append("游戏窗口是竖长比例（高>宽），脚本不支持")
    else:
        w("找到窗口   : 没有  ← 找不到标题含「亡灵天灾」的可见窗口")
        issues.append("找不到游戏窗口：可能游戏没启动 / 还没登录 / 渠道服标题不同（见下方窗口清单）")

    w("")
    w("当前所有带标题的可见窗口（按面积排序，最多 40 条）：")
    shown = 0
    for x in sorted([y for y in wins if y.title and y.visible], key=lambda y: -y.area):
        if shown >= 40:
            break
        w(f"  pid {x.pid:>6}  {x.rect[2] - x.rect[0]:>4}x{x.rect[3] - x.rect[1]:<4}  "
          f"{pmap.get(x.pid, '?'):<24s} {x.title[:60]}")
        shown += 1

    # ---------- 4. 抓帧 + 识别 ----------
    sec("[4] 抓帧与识别自检（不点击，仅截图判断状态）")
    frame_path = None
    if gw is None:
        w("跳过：没有游戏窗口，无法试抓")
    elif gw.minimized:
        # 最小化后 DWM 不再呈现，WGC 一定收不到帧 —— 别白等 5 秒，也别把
        # 「启动后未收到帧」当成显卡/系统问题写进结论
        w("跳过：游戏窗口已最小化（最小化不渲染，抓不到任何画面）")
        w("      把窗口还原后再点一次「收集诊断信息.bat」，才能拿到识别结果")
    else:
        try:
            import cv2shim  # noqa: F401
            from gcap import WgcCapture
            cap = WgcCapture(gw.hwnd, fps_limit_ms=200)
            t0 = time.time()
            ok = cap.start(wait=5.0)
            w(f"WGC 启动   : {'成功' if ok else '失败'}  耗时 {time.time() - t0:.1f}s"
              + ("" if ok else f"  原因: {cap.err}"))
            if ok:
                img = cap.grab(timeout=3.0)
                if img is None:
                    w("取帧       : 失败（启动成功但迟迟没有帧）")
                    issues.append("WGC 启动成功但取不到帧：显示器可能已关闭 / 休眠 / 会话被断开")
                else:
                    w(f"取帧       : 成功  {img.size[0]}x{img.size[1]}  "
                      f"(WGC 累计 {cap.frames} 帧)")
                    frame_path = os.path.join(outdir, "游戏当前画面.jpg")
                    try:
                        img.convert("RGB").save(frame_path, quality=82)
                    except Exception:
                        frame_path = None
                    # 只识别，不动作
                    try:
                        from auto_ads import Detector
                        r = Detector().analyze(img)
                        w(f"识别结果   : state={r.get('state')}")
                        for k in ("left_mean", "rs", "cs", "ms", "ls", "cta", "diff"):
                            if k in r:
                                v = r[k]
                                w(f"    {k:10s} = {v:.3f}" if isinstance(v, float) else f"    {k:10s} = {v}")
                        w(f"    btn        = {r.get('btn')}")
                        if r.get("state") == "OTHER":
                            issues.append("识别结果是 OTHER：游戏不在商店页（先去商店页再跑），或界面和脚本预期不一致")
                        elif r.get("state") == "COVERED":
                            issues.append("识别成 COVERED：游戏窗口被别的窗口盖住了（后台模式可跑，但请确认捕获正常）")
                    except Exception as e:
                        w(f"识别失败   : {type(e).__name__}: {e}")
                        w(traceback.format_exc())
                        issues.append(f"识别代码抛异常：{e}")
            else:
                issues.append(f"WGC 抓帧启动失败：{cap.err}（窗口最小化 / 显卡驱动 / 系统版本不支持）")
            cap.stop()
        except Exception as e:
            w(f"抓帧异常   : {type(e).__name__}: {e}")
            w(traceback.format_exc())
            issues.append(f"抓帧代码抛异常：{e}")

    # ---------- 5. 进程 ----------
    sec("[5] 相关进程（TapTap / 游戏）")
    ok, txt = run(["tasklist", "/fo", "csv", "/nh"])
    keys = ("tap", "亡灵", "召唤", "tianzai", "adt")
    found = 0
    if ok:
        for line in txt.splitlines():
            low = line.lower()
            if any(k.lower() in low for k in keys):
                parts = [p.strip().strip('"') for p in line.split('","')]
                w("  " + "  ".join(parts))
                found += 1
    if not found:
        w("  没找到 TapTap / 游戏进程 —— 游戏可能没启动")

    # ---------- 6. 日志 ----------
    sec("[6] 运行日志（logs/，每份取最后 %d 行）" % MAX_LOG_LINES)
    logdir = os.path.join(HERE, "logs")
    logs_kept = []
    if not os.path.isdir(logdir):
        w("没有 logs 目录（脚本还没在这里运行过，或运行的不是这个文件夹里的启动器）")
    else:
        files = sorted((os.path.join(logdir, f) for f in os.listdir(logdir)
                        if f.lower().endswith(".log")), key=os.path.getmtime, reverse=True)
        if not files:
            w("logs 目录里没有 .log 文件")
        for p in files[:5]:
            try:
                raw = open(p, "rb").read()
                txt2 = raw.decode("utf-8", "replace")
                lines = txt2.splitlines()[-MAX_LOG_LINES:]
                dst = os.path.join(outdir, "log_" + os.path.basename(p))
                with open(dst, "w", encoding="utf-8-sig") as f:
                    f.write("\n".join(lines))
                logs_kept.append(dst)
                w(f"  {os.path.basename(p)}  共 {len(txt2.splitlines())} 行，"
                  f"大小 {len(raw) / 1024:.1f}KB，已取最后 {len(lines)} 行")
                w("  ---- 末尾 15 行 ----")
                for ln in lines[-15:]:
                    w("  | " + ln)
                w("  ----")
            except Exception as e:
                w(f"  {os.path.basename(p)} 读取失败: {e}")

    # ---------- 7. 截图 ----------
    sec("[7] 历史截图（最多 %d 张，缩小后打包）" % MAX_SHOT)
    shots_dir = os.path.join(HERE, "shots")
    shots_kept = []
    if os.path.isdir(shots_dir):
        runs = sorted((os.path.join(shots_dir, d) for d in os.listdir(shots_dir)
                       if os.path.isdir(os.path.join(shots_dir, d))),
                      key=os.path.getmtime, reverse=True)[:2]
        for d in runs:
            imgs = sorted((os.path.join(d, f) for f in os.listdir(d)
                           if f.lower().endswith((".png", ".jpg"))),
                          key=os.path.getmtime, reverse=True)[:3]
            for p in imgs:
                if len(shots_kept) >= MAX_SHOT:
                    break
                try:
                    from PIL import Image
                    im = Image.open(p).convert("RGB")
                    if im.width > 1000:
                        im = im.resize((1000, int(im.height * 1000 / im.width)))
                    dst = os.path.join(outdir, "shot_%02d_" % len(shots_kept)
                                       + os.path.basename(p).replace(".png", ".jpg"))
                    im.save(dst, quality=80)
                    shots_kept.append(dst)
                except Exception as e:
                    w(f"  {os.path.basename(p)} 处理失败: {e}")
        w(f"  打包了 {len(shots_kept)} 张")
    else:
        w("  没有 shots 目录")

    # ---------- 8. 汇总 ----------
    sec("[8] 结论：发现的问题")
    if issues:
        for i, s in enumerate(issues, 1):
            w(f"  {i}. {s}")
    else:
        w("  未发现明显问题。如果脚本仍然不能正常跑，请把这个 zip 发给开发者，")
        w("  并说明「在第几轮 / 什么界面上」出的问题。")

    w("")
    w("报告结束。")

    report = os.path.join(outdir, "报告.txt")
    with open(report, "w", encoding="utf-8-sig") as f:
        f.write("\r\n".join(L))

    # ---------- 打包 ----------
    zpath = os.path.join(HERE, "诊断报告_" + ts + ".zip")
    try:
        with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
            for root, _, files in os.walk(outdir):
                for fn in files:
                    p = os.path.join(root, fn)
                    z.write(p, os.path.relpath(p, outdir))
        zsize = os.path.getsize(zpath) / 1024
        print()
        print("=" * 58)
        print(f"已生成诊断包：{zpath}")
        print(f"大小：约 {zsize:.0f} KB")
        print("请把这个 zip 文件发给开发者。")
        print("=" * 58)
    except Exception as e:
        print(f"打包失败：{e}（请直接发送整个文件夹 {outdir}）")

    try:
        subprocess.Popen(["explorer", "/select,", os.path.normpath(zpath)])
    except Exception:
        pass

    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        print("诊断脚本自身出错了：")
        traceback.print_exc()
        input("按回车关闭...")
        sys.exit(1)

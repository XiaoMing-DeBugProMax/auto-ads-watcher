# -*- coding: utf-8 -*-
"""探测游戏窗口：进程、窗口矩形、DPI、子窗口结构。纯 ctypes 实现。"""
import ctypes, ctypes.wintypes as wt, sys

u32 = ctypes.WinDLL("user32", use_last_error=True)

def find_windows_by_pid(pid):
    res = []
    EnumProc = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def cb(h, l):
        p = wt.DWORD()
        u32.GetWindowThreadProcessId(h, ctypes.byref(p))
        if p.value == pid:
            res.append(h)
        return True
    u32.EnumWindows(EnumProc(cb), 0)
    return res

def info(h):
    r = wt.RECT()
    u32.GetWindowRect(h, ctypes.byref(r))
    cls = ctypes.create_unicode_buffer(256)
    u32.GetClassNameW(h, cls, 256)
    txt = ctypes.create_unicode_buffer(512)
    u32.GetWindowTextW(h, txt, 512)
    # 客户区
    cr = wt.RECT()
    pt = wt.POINT(0, 0)
    u32.ClientToScreen(h, ctypes.byref(pt))
    u32.GetClientRect(h, ctypes.byref(cr))
    try:
        dpi = u32.GetDpiForWindow(h)
    except Exception:
        dpi = 0
    return dict(hwnd=h, cls=cls.value, text=txt.value,
                rect=(r.left, r.top, r.right, r.bottom),
                client_origin=(pt.x, pt.y),
                client_size=(cr.right - cr.left, cr.bottom - cr.top),
                dpi=dpi,
                visible=bool(u32.IsWindowVisible(h)))

def children(h, depth=0, maxdepth=3):
    out = []
    EnumProc = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def cb(ch, l):
        i = info(ch)
        i["depth"] = depth
        out.append(i)
        if depth < maxdepth:
            out.extend(children(ch, depth + 1, maxdepth))
        return True
    u32.EnumChildWindows(h, EnumProc(cb), 0)
    return out

if __name__ == "__main__":
    pid = int(sys.argv[1]) if len(sys.argv) > 1 else 27888
    hs = find_windows_by_pid(pid)
    print(f"PID {pid} 共 {len(hs)} 个顶层窗口")
    for h in hs:
        i = info(h)
        print(f"\n[HWND {h}] cls={i['cls']!r} visible={i['visible']}")
        print(f"  text={i['text']!r}")
        print(f"  rect={i['rect']}  size={i['rect'][2]-i['rect'][0]}x{i['rect'][3]-i['rect'][1]}")
        print(f"  client_origin={i['client_origin']} client_size={i['client_size']} dpi={i['dpi']}")
        ch = children(h)
        if ch:
            print(f"  子窗口 {len(ch)} 个:")
            for c in ch:
                print(f"    {'  '*c['depth']}[{c['hwnd']}] cls={c['cls']!r} size={c['client_size']} text={c['text'][:40]!r}")

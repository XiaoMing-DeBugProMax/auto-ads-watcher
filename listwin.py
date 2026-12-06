# -*- coding: utf-8 -*-
"""列出所有可见顶层窗口，带 PID / 标题 / 类名 / 物理矩形。"""
import ctypes, ctypes.wintypes as wt
import game  # 触发 DPI 感知

u32 = ctypes.WinDLL("user32", use_last_error=True)

def list_windows():
    rows = []
    EnumProc = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def cb(h, l):
        if not u32.IsWindowVisible(h):
            return True
        r = wt.RECT(); u32.GetWindowRect(h, ctypes.byref(r))
        w, hh = r.right - r.left, r.bottom - r.top
        if w <= 0 or hh <= 0:
            return True
        n = u32.GetWindowTextLengthW(h)
        buf = ctypes.create_unicode_buffer(n + 1)
        u32.GetWindowTextW(h, buf, n + 1)
        if not buf.value.strip():
            return True
        cls = ctypes.create_unicode_buffer(256)
        u32.GetClassNameW(h, cls, 256)
        p = wt.DWORD(); u32.GetWindowThreadProcessId(h, ctypes.byref(p))
        pt = wt.POINT(0, 0); u32.ClientToScreen(h, ctypes.byref(pt))
        cr = wt.RECT(); u32.GetClientRect(h, ctypes.byref(cr))
        rows.append((p.value, h, buf.value, cls.value, (r.left, r.top, w, hh),
                     (pt.x, pt.y, cr.right - cr.left, cr.bottom - cr.top)))
        return True
    u32.EnumWindows(EnumProc(cb), 0)
    return rows

if __name__ == "__main__":
    import subprocess
    print(f"{'PID':<8}{'HWND':<10}{'CLASS':<22}{'WINDOW RECT':<26}{'CLIENT':<24}TITLE")
    for pid, h, t, c, r, cl in sorted(list_windows()):
        print(f"{pid:<8}{h:<10}{c[:20]:<22}{str(r):<26}{str(cl):<24}{t[:44]}")

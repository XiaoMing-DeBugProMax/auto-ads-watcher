# -*- coding: utf-8 -*-
"""只读探针：查清「后台点击」为什么点不动，不点任何按钮。

输出：
  1. 游戏窗口 / 子窗口树（类名 + 位置 + 是否是 Chromium 渲染窗口）
  2. 我们和游戏的完整性级别（UIPI 会不会挡）
  3. 向各候选窗口投递 WM_NULL / WM_MOUSEMOVE 的返回值与错误码
"""
import ctypes
import ctypes.wintypes as wt

u32 = ctypes.WinDLL("user32", use_last_error=True)
k32 = ctypes.WinDLL("kernel32", use_last_error=True)
adv = ctypes.WinDLL("advapi32", use_last_error=True)

u32.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
u32.PostMessageW.restype = wt.BOOL
u32.SendMessageTimeoutW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM,
                                    wt.UINT, wt.UINT, ctypes.POINTER(ctypes.c_size_t)]
u32.SendMessageTimeoutW.restype = wt.LPARAM


def find_window(key="亡灵天灾"):
    hits = []
    CB = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

    def cb(h, l):
        if not u32.IsWindowVisible(h):
            return True
        n = u32.GetWindowTextLengthW(h)
        if n:
            buf = ctypes.create_unicode_buffer(n + 1)
            u32.GetWindowTextW(h, buf, n + 1)
            if key in buf.value:
                hits.append((h, buf.value))
        return True

    u32.EnumWindows(CB(cb), 0)
    return hits


def cls(h):
    b = ctypes.create_unicode_buffer(256)
    u32.GetClassNameW(h, b, 256)
    return b.value


def wrect(h):
    r = wt.RECT()
    u32.GetWindowRect(h, ctypes.byref(r))
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def crect(h):
    r = wt.RECT()
    u32.GetClientRect(h, ctypes.byref(r))
    return r.right - r.left, r.bottom - r.top


def pid_of(h):
    p = wt.DWORD()
    u32.GetWindowThreadProcessId(h, ctypes.byref(p))
    return p.value


def integrity(pid):
    """返回进程完整性级别 SID 的 RID（0x2000 中 / 0x3000 高 / 0x4000 系统）"""
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    h = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return f"打不开进程 (err={ctypes.get_last_error()})"
    try:
        tok = wt.HANDLE()
        if not adv.OpenProcessToken(h, 0x0008, ctypes.byref(tok)):   # TOKEN_QUERY
            return f"打不开令牌 (err={ctypes.get_last_error()})"
        try:
            size = wt.DWORD(0)
            adv.GetTokenInformation(tok, 25, None, 0, ctypes.byref(size))  # TokenIntegrityLevel
            buf = ctypes.create_string_buffer(size.value)
            if not adv.GetTokenInformation(tok, 25, buf, size, ctypes.byref(size)):
                return f"读不到级别 (err={ctypes.get_last_error()})"
            # TOKEN_MANDATORY_LABEL: SID_AND_ATTRIBUTES{sid, attrs}
            sid = ctypes.cast(buf, ctypes.POINTER(ctypes.c_void_p))[0]
            cnt = ctypes.cast(sid, ctypes.POINTER(ctypes.c_ubyte))[1]
            rid = ctypes.cast(sid + 8 * (cnt - 1),
                              ctypes.POINTER(ctypes.c_uint32))[0]
            return {0x1000: "低", 0x2000: "中", 0x3000: "高", 0x4000: "系统"}.get(
                rid, hex(rid))
        finally:
            k32.CloseHandle(tok)
    finally:
        k32.CloseHandle(h)


def walk(h, depth=0, maxd=3, out=None):
    out = [] if out is None else out
    CB = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    kids = []

    def cb(c, l):
        kids.append(c)
        return True

    u32.EnumChildWindows(h, CB(cb), 0)
    for c in kids:
        x, y, w, hh = wrect(c)
        cw, ch = crect(c)
        out.append((depth, c, cls(c), (x, y, w, hh), (cw, ch),
                    bool(u32.IsWindowVisible(c))))
        if depth + 1 < maxd:
            walk(c, depth + 1, maxd, out)
    return out


def probe(h, tag):
    ctypes.set_last_error(0)
    r1 = u32.SendMessageTimeoutW(h, 0x0000, 0, 0, 0x0002, 1000, None)  # WM_NULL
    e1 = ctypes.get_last_error()
    ctypes.set_last_error(0)
    r2 = u32.PostMessageW(h, 0x0000, 0, 0)                             # WM_NULL
    e2 = ctypes.get_last_error()
    ctypes.set_last_error(0)
    r3 = u32.PostMessageW(h, 0x0200, 0, (300 << 16) | 300)             # WM_MOUSEMOVE
    e3 = ctypes.get_last_error()
    print(f"  {tag}: SendMessageTimeout(WM_NULL)={r1} err={e1} | "
          f"PostMessage(WM_NULL)={r2} err={e2} | PostMessage(WM_MOUSEMOVE)={r3} err={e3}")


if __name__ == "__main__":
    print("本进程管理员:", bool(ctypes.windll.shell32.IsUserAnAdmin()),
          " 完整性:", integrity(k32.GetCurrentProcessId()))
    hits = find_window()
    if not hits:
        print("没找到游戏窗口")
        raise SystemExit
    for h, title in hits:
        print(f"\n窗口 {h} 《{title}》 class={cls(h)} rect={wrect(h)} "
              f"client={crect(h)} pid={pid_of(h)} 完整性={integrity(pid_of(h))}")
        probe(h, "顶层")
        for depth, c, cn, r, cr, vis in walk(h):
            mark = " <= Chromium 渲染窗口" if cn.startswith("Chrome_RenderWidgetHost") else ""
            print(f"  {'  ' * depth}[{c}] {cn}  rect={r} client={cr} "
                  f"visible={vis}{mark}")
            if cn.startswith("Chrome_RenderWidgetHost") or "Intermediate" in cn:
                probe(c, cn[:24])

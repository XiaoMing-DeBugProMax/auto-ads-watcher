# -*- coding: utf-8 -*-
"""游戏窗口基础操作库：DPI 感知、找窗、截客户区、模拟点击。纯 ctypes。"""
import ctypes, ctypes.wintypes as wt, time, os
from PIL import ImageGrab, Image

# ---------- DPI 感知（必须在任何坐标读取前调用） ----------
def set_dpi_aware():
    try:
        # PER_MONITOR_AWARE_V2 = -4
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()

set_dpi_aware()

u32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

TITLE_KEY = "亡灵天灾"

def find_game_window(title_key=TITLE_KEY):
    """按标题关键字找可见顶层窗口，返回 hwnd（取面积最大的）。"""
    hits = []
    EnumProc = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def cb(h, l):
        if not u32.IsWindowVisible(h):
            return True
        n = u32.GetWindowTextLengthW(h)
        if n == 0:
            return True
        buf = ctypes.create_unicode_buffer(n + 1)
        u32.GetWindowTextW(h, buf, n + 1)
        if title_key in buf.value:
            r = wt.RECT(); u32.GetWindowRect(h, ctypes.byref(r))
            hits.append((h, (r.right - r.left) * (r.bottom - r.top), buf.value))
        return True
    u32.EnumWindows(EnumProc(cb), 0)
    if not hits:
        return None
    hits.sort(key=lambda x: -x[1])
    return hits[0][0]

class GameWindow:
    def __init__(self, hwnd=None, title_key=TITLE_KEY):
        self.hwnd = hwnd or find_game_window(title_key)
        if not self.hwnd:
            raise RuntimeError("找不到游戏窗口")

    # 客户区在屏幕上的物理像素原点 + 尺寸
    def client_rect(self):
        pt = wt.POINT(0, 0)
        u32.ClientToScreen(self.hwnd, ctypes.byref(pt))
        cr = wt.RECT(); u32.GetClientRect(self.hwnd, ctypes.byref(cr))
        return (pt.x, pt.y, cr.right - cr.left, cr.bottom - cr.top)

    @property
    def bbox(self):
        x, y, w, h = self.client_rect()
        return (x, y, x + w, y + h)

    @property
    def size(self):
        _, _, w, h = self.client_rect()
        return (w, h)

    def is_foreground(self):
        return u32.GetForegroundWindow() == self.hwnd

    def activate(self, wait=0.35):
        if self.is_foreground():
            return True
        # 先最小化再恢复，绕过前台锁
        u32.ShowWindow(self.hwnd, 9)  # SW_RESTORE
        u32.SetForegroundWindow(self.hwnd)
        u32.BringWindowToTop(self.hwnd)
        time.sleep(wait)
        return self.is_foreground()

    # ---------- 截图 ----------
    def grab(self, path=None):
        """截取客户区，返回 PIL.Image。"""
        img = ImageGrab.grab(bbox=self.bbox, all_screens=True)
        if path:
            img.save(path)
        return img

    def grab_printwindow(self, path=None):
        """PrintWindow 方式（可截被遮挡窗口），返回 PIL.Image。"""
        x, y, w, h = self.client_rect()
        hdc = u32.GetDC(self.hwnd)
        mem = gdi32.CreateCompatibleDC(hdc)
        bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
        gdi32.SelectObject(mem, bmp)
        u32.PrintWindow(self.hwnd, mem, 2)  # PW_RENDERFULLCONTENT
        class BITMAPINFOHEADER(ctypes.Structure):
            _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG),
                        ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
                        ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", wt.LONG),
                        ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD), ("biClrImportant", wt.DWORD)]
        bi = BITMAPINFOHEADER()
        bi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bi.biWidth = w; bi.biHeight = -h; bi.biPlanes = 1; bi.biBitCount = 32; bi.biCompression = 0
        buf = ctypes.create_string_buffer(w * h * 4)
        gdi32.GetDIBits(mem, bmp, 0, h, buf, ctypes.byref(bi), 0)
        img = Image.frombuffer("RGBA", (w, h), buf, "raw", "BGRA", 0, 1).convert("RGB")
        gdi32.DeleteObject(bmp); gdi32.DeleteDC(mem); u32.ReleaseDC(self.hwnd, hdc)
        if path:
            img.save(path)
        return img

    # ---------- 鼠标 ----------
    def click_client(self, cx, cy, jitter=0, double=False):
        """在客户区相对坐标 (cx, cy) 点击。"""
        import random
        x0, y0, _, _ = self.client_rect()
        x = x0 + cx + (random.randint(-jitter, jitter) if jitter else 0)
        y = y0 + cy + (random.randint(-jitter, jitter) if jitter else 0)
        self.click_screen(x, y, double)
        return (x, y)

    def click_screen(self, x, y, double=False):
        u32.SetCursorPos(int(x), int(y))
        time.sleep(0.05)
        u32.mouse_event(0x0002, 0, 0, 0, 0)  # LEFTDOWN
        time.sleep(0.05)
        u32.mouse_event(0x0004, 0, 0, 0, 0)  # LEFTUP
        if double:
            time.sleep(0.08)
            u32.mouse_event(0x0002, 0, 0, 0, 0)
            time.sleep(0.05)
            u32.mouse_event(0x0004, 0, 0, 0, 0)


if __name__ == "__main__":
    gw = GameWindow()
    print("hwnd =", gw.hwnd)
    print("client_rect(x,y,w,h) =", gw.client_rect())
    print("size =", gw.size, " foreground =", gw.is_foreground())
    os.makedirs("shots", exist_ok=True)
    gw.activate()
    im = gw.grab("shots/screen.png")
    print("grab size =", im.size)
    im = gw.grab_printwindow("shots/printwindow.png")
    print("printwindow size =", im.size)

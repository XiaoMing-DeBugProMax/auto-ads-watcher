"""遮挡实验：用一个置顶无边框窗口把游戏完全盖住，验证 WGC 是否还能抓到真实画面。
同时记录帧间差异，用于判断"被遮挡时画面是否还在更新"（即渲染/视频是否被节流）。
"""
import ctypes
import ctypes.wintypes as wt
import threading
import time

import cv2shim  # noqa: F401
import numpy as np
from PIL import Image

from wgc_test import grab

u32 = ctypes.WinDLL("user32", use_last_error=True)
k32 = ctypes.WinDLL("kernel32", use_last_error=True)
gdi = ctypes.WinDLL("gdi32", use_last_error=True)
HWND = 1638516

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)


class WNDCLASS(ctypes.Structure):
    _fields_ = [
        ("style", wt.UINT), ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
        ("hInstance", wt.HINSTANCE), ("hIcon", wt.HICON),
        ("hCursor", wt.HANDLE), ("hbrBackground", wt.HBRUSH),
        ("lpszMenuName", wt.LPCWSTR), ("lpszClassName", wt.LPCWSTR),
    ]


def _wndproc(hwnd, msg, wp, lp):
    return u32.DefWindowProcW(hwnd, msg, wp, lp)


u32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
u32.DefWindowProcW.restype = LRESULT
_WNDPROC_REF = WNDPROC(_wndproc)      # 必须保留引用，否则被 GC 回收后窗口回调崩溃


def make_cover(x, y, w, h):
    """在子线程创建置顶无边框窗口，返回其 hwnd。"""
    box = {}

    def run():
        hinst = k32.GetModuleHandleW(None)
        wc = WNDCLASS()
        wc.style = 0
        wc.lpfnWndProc = _WNDPROC_REF
        wc.hInstance = hinst
        wc.hbrBackground = gdi.GetStockObject(4)      # BLACK_BRUSH
        wc.lpszClassName = "CoverTestWnd"
        u32.RegisterClassW(ctypes.byref(wc))

        WS_POPUP, WS_VISIBLE = 0x80000000, 0x10000000
        hwnd = u32.CreateWindowExW(0x00000008, "CoverTestWnd", "cover",
                                   WS_POPUP | WS_VISIBLE, x, y, w, h,
                                   None, None, hinst, None)
        box["hwnd"] = hwnd
        u32.SetWindowPos(hwnd, -1, x, y, w, h, 0x0040)   # HWND_TOPMOST, SWP_SHOWWINDOW
        msg = wt.MSG()
        while u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            u32.TranslateMessage(ctypes.byref(msg))
            u32.DispatchMessageW(ctypes.byref(msg))

    threading.Thread(target=run, daemon=True).start()
    for _ in range(100):
        if box.get("hwnd"):
            return box["hwnd"]
        time.sleep(0.05)
    return None


def main():
    r = wt.RECT()
    u32.GetWindowRect(HWND, ctypes.byref(r))
    x, y, w, h = r.left, r.top, r.right - r.left, r.bottom - r.top
    print(f"游戏窗口 rect=({x},{y}) {w}x{h}")

    print("遮挡前抓一帧：")
    a0, info = grab(HWND)
    if a0 is None:
        print("  失败", info)
        return
    print(f"  尺寸={info} 亮度={a0[:, :, :3].mean():.1f}")

    cover = make_cover(x, y, w, h)
    if not cover:
        print("创建遮挡窗口失败")
        return
    time.sleep(0.8)
    print(f"遮挡窗口 hwnd={cover}")

    pt = wt.POINT(x + w // 2, y + h // 2)
    top = u32.WindowFromPoint(pt)
    cls = ctypes.create_unicode_buffer(256)
    u32.GetClassNameW(top, cls, 256)
    print(f"  游戏中心点命中窗口 = {top} ({cls.value})"
          f"  {'已盖住' if top != HWND else '未盖住'}")

    print("遮挡中连续抓 8 帧：")
    prev, diffs = None, []
    for i in range(8):
        a, info = grab(HWND, wait=2.0)
        if a is None:
            print(f"  帧{i} 失败: {info}")
            continue
        g = a[:, :, :3].astype(np.int16)
        d = float(np.abs(g - prev).mean()) if prev is not None else None
        if d is not None:
            diffs.append(d)
        print(f"  帧{i} {info} 亮度={g.mean():.1f} 差异={'-' if d is None else round(d, 2)}")
        prev = g
        time.sleep(0.35)

    if prev is not None:
        Image.fromarray(prev.astype(np.uint8)[:, :, [2, 1, 0]]).save("shots/wgc_covered.png")
        m = sum(diffs) / len(diffs) if diffs else 0
        print(f"  平均帧间差异 = {m:.2f}  -> {'画面仍在更新' if m > 1 else '画面静止'}")
        print("  已保存 shots/wgc_covered.png")

    u32.PostMessageW(cover, 0x0010, 0, 0)   # WM_CLOSE
    time.sleep(0.3)
    print("遮挡窗口已关闭")


if __name__ == "__main__":
    main()

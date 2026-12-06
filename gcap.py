"""WGC（Windows Graphics Capture）后台抓帧。

与屏幕取像的区别：直接向 DWM 要目标窗口的内容，
所以窗口被别的窗口盖住时仍然能拿到真实画面（已实测）。

用法：
    cap = WgcCapture(hwnd)
    cap.start()                  # 后台线程持续抓帧
    img = cap.grab()             # 取最新一帧（PIL，已裁成客户区）
    cap.stop()
"""
import ctypes
import ctypes.wintypes as wt
import threading
import time

import cv2shim  # noqa: F401  必须在 windows_capture 之前导入（它依赖 cv2）
import numpy as np
from PIL import Image

from windows_capture import WindowsCapture

u32 = ctypes.WinDLL("user32", use_last_error=True)


def _client_size(hwnd):
    """客户区的物理像素尺寸（调用方需已设置 DPI 感知）。"""
    r = wt.RECT()
    u32.GetClientRect(hwnd, ctypes.byref(r))
    return r.right - r.left, r.bottom - r.top


class WgcCapture:
    """对某个窗口持续抓帧，暴露 grab() 取最新一帧。"""

    def __init__(self, hwnd, fps_limit_ms=200):
        """fps_limit_ms：向系统请求的最小出帧间隔。识别只需 2~5fps，
        设太小只是白白消耗 CPU 和内存拷贝（2040x1080 每帧 8MB）。"""
        self.hwnd = hwnd
        self.fps_limit_ms = fps_limit_ms
        self._frame = None          # 最新一帧（BGRA ndarray，整窗）
        self._size = None
        self._lock = threading.Lock()
        self._ctrl = None
        self._thread = None
        self._n = 0
        self._last_ts = 0.0         # 最近一次真正收到新帧的时刻
        self.err = None

    # ---------- 回调（名字必须是 on_frame_arrived / on_closed） ----------
    def _make_handlers(self):
        def on_frame_arrived(frame, ctrl):
            with self._lock:
                self._frame = frame.frame_buffer.copy()
                self._size = (frame.width, frame.height)
                self._n += 1
                self._last_ts = time.time()

        def on_closed():
            self.err = "捕获已关闭（窗口可能已销毁）"

        return on_frame_arrived, on_closed

    # ---------- 生命周期 ----------
    def start(self, wait=3.0):
        """启动后台抓帧线程，最多等 wait 秒直到拿到第一帧。"""
        on_frame, on_closed = self._make_handlers()
        cap = WindowsCapture(
            window_hwnd=self.hwnd,
            cursor_capture=False,
            draw_border=False,
            minimum_update_interval=self.fps_limit_ms,
        )
        cap.event(on_frame)
        cap.event(on_closed)
        try:
            self._ctrl = cap.start_free_threaded()
        except Exception as e:
            self.err = f"{type(e).__name__}: {e}"
            return False

        t0 = time.time()
        while time.time() - t0 < wait:
            with self._lock:
                if self._frame is not None:
                    return True
            if self.err:
                return False
            time.sleep(0.03)
        self.err = self.err or "启动后未收到帧"
        return False

    def stop(self):
        if self._ctrl is not None:
            try:
                self._ctrl.stop()
            except Exception:
                pass
            self._ctrl = None
        time.sleep(0.1)

    @property
    def frames(self):
        with self._lock:
            return self._n

    def stall(self):
        """已经多少秒没收到新帧了（0 表示新鲜）。

        静止画面 WGC 也会持续出帧（实测 5fps），所以这里长时间不动
        基本只有两种可能：显示器/显卡停止呈现（合盖、关屏、休眠），
        或者捕获会话被系统悄悄断掉了。两种情况都需要重建捕获。
        """
        with self._lock:
            ts, has = self._last_ts, self._frame is not None
        if not has:
            return 99.0
        return max(0.0, time.time() - ts)

    # ---------- 取帧 ----------
    def grab(self, crop_client=True, timeout=1.5):
        """返回最新一帧的 PIL.Image（默认裁掉标题栏和边框，只留客户区）。"""
        t0 = time.time()
        while time.time() - t0 < timeout:
            with self._lock:
                arr = self._frame
                size = self._size
            if arr is not None:
                break
            if self.err:
                return None
            time.sleep(0.02)
        else:
            return None

        img = Image.fromarray(arr[:, :, [2, 1, 0]])          # BGRA -> RGB
        if not crop_client:
            return img

        # 整窗尺寸 = 客户区 + 左右各 b + (标题栏 t + 下边框 b)
        w, h = size
        cw, ch = _client_size(self.hwnd)
        if cw <= 0 or ch <= 0 or cw > w or ch > h:
            return img
        b = (w - cw) // 2
        oy = h - ch - b
        if oy < 0:
            return img
        return img.crop((b, oy, b + cw, oy + ch))

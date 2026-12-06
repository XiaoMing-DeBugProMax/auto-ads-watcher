"""测试 WGC（Windows Graphics Capture）能否抓到 TapTap 游戏窗口。
分三种场景：前台可见 / 被别的窗口完全遮挡 / 最小化。
"""
import sys
import time

import cv2shim  # noqa: F401  必须在 windows_capture 之前
import numpy as np
from PIL import Image

from windows_capture import WindowsCapture


def grab(hwnd, wait=3.0, min_interval=None):
    """抓一帧，返回 BGRA numpy 数组；超时返回 None。"""
    box = {}
    done = [False]

    # 注意：windows_capture 靠函数名识别回调，必须叫 on_frame_arrived / on_closed
    def on_frame_arrived(frame, ctrl):
        if not done[0]:
            box["a"] = frame.frame_buffer.copy()
            box["size"] = (frame.width, frame.height)
            done[0] = True
        ctrl.stop()

    def on_closed():
        box["closed"] = True

    cap = WindowsCapture(
        window_hwnd=hwnd,
        cursor_capture=False,
        draw_border=False,
        minimum_update_interval=min_interval,
    )
    cap.event(on_frame_arrived)
    cap.event(on_closed)

    try:
        ctrl = cap.start_free_threaded()
    except Exception as e:
        return None, f"启动失败: {type(e).__name__}: {e}"

    t0 = time.time()
    while time.time() - t0 < wait and not done[0]:
        time.sleep(0.05)
    try:
        ctrl.stop()
    except Exception:
        pass
    time.sleep(0.15)

    if not done[0]:
        return None, "超时未收到帧" + ("(已关闭)" if box.get("closed") else "")
    return box["a"], f"{box['size'][0]}x{box['size'][1]}"


def stats(a):
    """返回亮度均值、非黑像素占比，判断是不是真画面。"""
    if a is None:
        return None
    g = a[:, :, :3].mean(axis=2)
    return {"mean": round(float(g.mean()), 1),
            "nonzero": round(float((g > 12).mean()) * 100, 1),
            "std": round(float(g.std()), 1)}


def main():
    hwnd = int(sys.argv[1]) if len(sys.argv) > 1 else 1638516
    print(f"目标窗口 hwnd={hwnd}")
    a, info = grab(hwnd)
    print("结果:", info)
    if a is None:
        return
    print("统计:", stats(a))
    Image.fromarray(a[:, :, [2, 1, 0]]).save("shots/wgc_test.png")
    print("已保存 shots/wgc_test.png")


if __name__ == "__main__":
    main()

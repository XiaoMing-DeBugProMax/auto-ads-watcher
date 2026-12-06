# -*- coding: utf-8 -*-
"""端到端验证：主脚本的「静默点击」路径（silent）。

做两件事，全部零风险（只切换商店页的标签）：
  1. 遮挡场景：让别的窗口盖住游戏，点「罪证兑换」——应能点动，且前台窗口不变
  2. 还原检查：EXSTYLE 是否恢复、光标是否回原位

跑完自动切回「黑货」。
"""
import ctypes
import os
import sys
import time

import numpy as np

import auto_ads
from auto_ads import Detector, GameWindow, u32, wt, GWL_EXSTYLE, WS_EX_NOACTIVATE

TAB_HEIHUO = (90, 112)
TAB_ZUIZHENG = (265, 112)


class _Tee:
    def __init__(self, path):
        self.f = open(path, "w", encoding="utf-8", buffering=1)
        self.out = sys.stdout

    def write(self, s):
        self.out.write(s)
        self.f.write(s)
        self.f.flush()

    def flush(self):
        self.out.flush()
        self.f.flush()


def diff(a, b):
    A = np.asarray(a.convert("RGB")).astype(np.int16)
    B = np.asarray(b.convert("RGB")).astype(np.int16)
    return float(np.abs(A - B).mean())


def main():
    os.makedirs("shots", exist_ok=True)
    sys.stdout = _Tee("shots/_e2e_log.txt")
    gw = GameWindow()
    gw.enable_bg("silent")
    det = Detector()
    print(f"窗口 hwnd={gw.hwnd}  管理员={auto_ads.is_admin()}")
    gw._bg_selftest()

    r = det.analyze(gw.grab())
    print(f"当前状态：{r['state']}")
    if r["state"] not in ("SHOP", "SHOP_EMPTY"):
        print("请先停在商店页再运行。")
        gw.close_bg()
        return

    pt0 = wt.POINT()
    u32.GetCursorPos(ctypes.byref(pt0))
    fg0 = u32.GetForegroundWindow()
    ex0 = u32.GetWindowLongW(gw.hwnd, GWL_EXSTYLE)
    print(f"基线：前台={fg0}  EXSTYLE=0x{ex0 & 0xFFFFFFFF:08X}  光标=({pt0.x},{pt0.y})")

    # 制造遮挡：把当前前台窗口再激活一次，确保游戏不在最上
    u32.SetForegroundWindow(fg0)
    time.sleep(0.3)
    sx, sy, cw, ch = gw.client_rect()
    hit = u32.WindowFromPoint(wt.POINT(sx + TAB_ZUIZHENG[0], sy + TAB_ZUIZHENG[1]))
    print(f"点击点当前归属窗口={hit}（游戏={gw.hwnd} 遮挡?{hit != gw.hwnd}）")

    base = gw.grab()
    base.save("shots/_e2e_before.png")
    t0 = time.time()
    gw._bg_click(*TAB_ZUIZHENG)
    cost = time.time() - t0
    time.sleep(1.0)
    after = gw.grab()
    after.save("shots/_e2e_after.png")
    d = diff(base, after)
    print(f"点击「罪证兑换」耗时 {cost*1000:.0f}ms  画面变化 {d:.2f}")

    fg1 = u32.GetForegroundWindow()
    ex1 = u32.GetWindowLongW(gw.hwnd, GWL_EXSTYLE)
    pt1 = wt.POINT()
    u32.GetCursorPos(ctypes.byref(pt1))
    print(f"点后：前台={fg1}（未变?{fg1 == fg0}）"
          f"  EXSTYLE=0x{ex1 & 0xFFFFFFFF:08X}（已还原?{ex1 == ex0}）"
          f"  光标=({pt1.x},{pt1.y})（回原位?{(pt1.x, pt1.y) == (pt0.x, pt0.y)}）")

    ok = d >= 3.0
    if ok:
        print("  => 点击成功")
        base = gw.grab()
        gw._bg_click(*TAB_HEIHUO)
        time.sleep(1.0)
        print(f"  切回「黑货」：画面变化 {diff(base, gw.grab()):.2f}")
    else:
        print("  => 点击没生效")

    print("\n================ 结论 ================")
    print(f"能点动: {ok}   前台未被打断: {fg1 == fg0}   样式已还原: {ex1 == ex0}")
    if ok and fg1 == fg0 and ex1 == ex0:
        print("完美：silent 模式可用，点击不抢焦点。")
    else:
        print("有项目没达标，请看上面的逐项数值。")
    r2 = det.analyze(gw.grab())
    print(f"当前状态：{r2['state']}（应为 SHOP）")
    gw.close_bg()


if __name__ == "__main__":
    main()

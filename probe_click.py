# -*- coding: utf-8 -*-
"""后台点击验证（零风险版）。

思路：商店页顶部有三个标签页「黑货 / 罪证兑换 / 深渊货架」。
点另一个标签只是切换商品列表，不动任何游戏状态、不消耗看广告次数。

  1. 用「投递消息」点「罪证兑换」
  2. 画面明显变了 -> 投递有效，后台点击可用（不用抢前台）
  3. 没变 -> 再用真实鼠标点一次作对照，验证坐标没错、只是投递被忽略
  4. 无论结果，最后都把标签点回「黑货」，保持原样
"""
import ctypes
import os
import sys
import time

import numpy as np

import auto_ads
from auto_ads import Detector, GameWindow, u32


class _Tee:
    """把输出同时写到控制台和日志文件（提权窗口里我们读不到 stdout）。"""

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

TAB_HEIHUO = (90, 112)      # 「黑货」当前标签
TAB_ZUIZHENG = (265, 112)   # 「罪证兑换」目标标签


def full_diff(a, b):
    A = np.asarray(a.convert("RGB")).astype(np.int16)
    B = np.asarray(b.convert("RGB")).astype(np.int16)
    return float(np.abs(A - B).mean())


def try_click(gw, det, xy, mode, tag):
    """点一下并判断画面有没有明显变化。返回 (变化量, 结果说明)。"""
    x, y = xy
    base = gw.grab()
    base.save(f"shots/_c_{tag}_before.png")
    was_fg = gw.is_foreground()
    sx, sy, cw, ch = gw.client_rect()
    px, py = sx + x, sy + y
    hit = u32.WindowFromPoint(auto_ads.wt.POINT(px, py))
    if mode == "post":
        ok = gw._post_click(gw.hwnd, x, y, wake=False)
        how = f"投递消息(ok={ok})"
    else:
        gw._flash_click(x, y)
        how = "真实鼠标"
    print(f"  点前：前台={was_fg}  屏幕点=({px},{py})  该点命中窗口={hit}"
          f"（游戏={gw.hwnd} 命中?{hit == gw.hwnd}）")
    time.sleep(1.1)
    after = gw.grab()
    after.save(f"shots/_c_{tag}_after.png")
    d = full_diff(base, after)
    print(f"  [{mode}] {how} 点击 ({x},{y}) -> 画面变化 {d:.2f}")
    return d, how


def main():
    os.makedirs("shots", exist_ok=True)
    sys.stdout = _Tee("shots/_probe_click_log.txt")
    gw = GameWindow()
    gw.enable_bg("auto")
    det = Detector()
    print(f"窗口 hwnd={gw.hwnd}  客户区={gw.size}  管理员={auto_ads.is_admin()}")

    r = det.analyze(gw.grab())
    print(f"当前画面状态：{r['state']}")
    if r["state"] not in ("SHOP", "SHOP_EMPTY"):
        print("请先手动停在商店页（黑货那个标签页）再运行。")
        gw.close_bg()
        return

    prev_fg = u32.GetForegroundWindow()
    verdict = None

    # ---- 1) 投递点击「罪证兑换」----
    print("\n[1] 投递消息点「罪证兑换」标签")
    d1, _ = try_click(gw, det, TAB_ZUIZHENG, "post", "post")
    if d1 >= 3.0:
        verdict = "post"
        print("  => 画面变了：投递点击**有效**，后台点击不需要抢前台！")
        # 点回黑货
        try_click(gw, det, TAB_HEIHUO, "post", "post_back")
    else:
        # ---- 2) 对照：真实鼠标 ----
        print("\n[2] 投递没反应，用真实鼠标点同一个位置作对照")
        d2, _ = try_click(gw, det, TAB_ZUIZHENG, "flash", "flash")
        if d2 >= 3.0:
            verdict = "flash"
            print("  => 真实鼠标能点动，说明投递被游戏忽略了。")
            try_click(gw, det, TAB_HEIHUO, "flash", "flash_back")
        else:
            verdict = "fail"
            print("  => 两种都没反应：可能坐标不对，或标签在别的位置。")

    # 还原前台窗口
    if prev_fg and prev_fg != gw.hwnd and u32.IsWindow(prev_fg):
        u32.SetForegroundWindow(prev_fg)

    print("\n================ 结论 ================")
    if verdict == "post":
        print("投递有效 -> 主脚本可以完全后台点击，游戏不会跳到前台。")
    elif verdict == "flash":
        print("投递无效 -> 只能「短暂置前」点击。")
        print("（已改成不抢键盘焦点、点完窗口回到原来那层、光标也挪回原处）")
    else:
        print("无法判定，请把 shots/_c_*_before.png / _after.png 发我看。")

    r2 = det.analyze(gw.grab())
    print(f"\n跑完当前状态：{r2['state']}（应为 SHOP）")
    gw.close_bg()


if __name__ == "__main__":
    main()

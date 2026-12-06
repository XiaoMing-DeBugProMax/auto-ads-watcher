# -*- coding: utf-8 -*-
"""手动造问题、脚本只负责看：一次鼠标都不动，只抓帧识别。

用途：想验证「立即开玩」落地态到底认不认得出来，但让脚本自己点又不放心
（或者它点早了、造不出来）。那就你用鼠标手动点，这个脚本在旁边盯着画面，
把每一次状态变化、以及关键判据的数值全打出来：

    AD_CTA 出现时 -> 打 cta/left 数值 + 它会把「关闭」按钮定位到哪
    MODAL 出现时 -> 打 ms 分数 + 「继续观看」「放弃奖励」各自定位到哪

这样「识别对不对」和「按钮找得准不准」两件事一次验完，而且不会有任何误点。

用法：
    python watch_cta.py           盯 180 秒（默认）
    python watch_cta.py 300       盯 300 秒
    python watch_cta.py 0         一直盯到按 Ctrl+C / F8

建议的配合动作（在脚本运行期间用鼠标手动做）：
    1) 点「看广告领取」，等广告播起来
    2) 点一下视频 -> 弹出「立即开玩」  <- 脚本应当报 AD_CTA
    3) 点右上「关闭」 -> 弹出「暂未获得奖励」  <- 脚本应当报 MODAL
    4) 点「继续观看」 -> 视频接着播  <- 脚本应当回到 AD
"""
import os
import sys
import time

import numpy as np

import auto_ads as A

OUT = os.path.join("shots", "cta_watch")


def fdiff(a, b):
    if a is None or b is None or a.size != b.size:
        return 0.0
    return float(np.abs(np.asarray(a, dtype=np.int16) -
                        np.asarray(b, dtype=np.int16)).mean())


def shot(img, tag, seq):
    os.makedirs(OUT, exist_ok=True)
    p = os.path.join(OUT, f"{seq:04d}_{tag}.png")
    try:
        img.save(p)
        return p
    except Exception:
        return ""


def stamp():
    return time.strftime("%H:%M:%S")


def main():
    dur = 180.0
    for a in sys.argv[1:]:
        try:
            dur = float(a)
        except ValueError:
            pass

    gw = A.GameWindow()
    gw.enable_bg("silent")
    det = A.Detector()
    x, y, w, h = gw.client_rect()
    os.makedirs(OUT, exist_ok=True)
    print(f"客户区 {w}x{h}  管理员={'是' if A.is_admin() else '否'}"
          f"  抓帧={'后台WGC' if gw.bg else '前台截图'}")
    print(f"盯 {('一直' if dur <= 0 else f'{dur:.0f}')} 秒，"
          f"这期间你手动在游戏里点，脚本只识别、不点击。")
    print("  F8 / Ctrl+C 结束\n")

    seq = 0
    prev_img = None
    last = None
    t0 = time.time()
    n = {k: 0 for k in ("AD", "AD_LOADING", "AD_FAIL", "AD_CTA", "MODAL",
                        "REWARD", "SHOP", "SHOP_EMPTY", "OTHER", "COVERED")}
    cta_frames, cta_first = 0, None
    modal_first = None
    while dur <= 0 or time.time() - t0 < dur:
        if A.key_down(A.VK_F8):
            print("\n按了 F8，结束")
            break
        img = gw.grab()
        r = det.analyze(img)
        st = r["state"]
        d = fdiff(prev_img, img)
        prev_img = img
        n[st] = n.get(st, 0) + 1

        if st != last:
            seq += 1
            print(f"[{stamp()}] 状态 {last or '—'} -> {st}"
                  f"   帧差 {d:5.2f}  左亮度 {r['left_mean']:5.1f}"
                  f"  cta {r.get('cta', 0):.3f}  ms {r.get('ms', 0):.2f}")
            shot(img, st, seq)
            last = st                     # ← 少了这句就会每帧都打一遍
            if st == "AD_CTA":
                cta_first = cta_first or stamp()
                cp, cs = det.find_close(img)
                print(f"           -> 认成「立即开玩」落地态（cta={r.get('cta',0):.3f}"
                      f" >= {A.CTA_TEAL_MIN}：右侧那颗青色大按钮是实心宽扁块）")
                print(f"           -> 它会点这里退出：右上「关闭」={cp} 匹配={cs:.2f}")
            elif st == "MODAL":
                modal_first = modal_first or stamp()
                mb, gv = r.get("modal_btn"), r.get("modal_giveup")
                print(f"           -> 认成「暂未获得奖励」弹窗（ms={r.get('ms',0):.2f}）")
                print(f"           -> 它会点「继续观看」={mb}  「放弃奖励」={gv}")

        if st == "AD_CTA":
            cta_frames += 1
        time.sleep(0.35)

    print("\n" + "=" * 58)
    print("本次看到的状态分布：")
    for k, v in n.items():
        if v:
            print(f"  {k:11s} {v:4d} 帧  ≈ {v * 0.35:5.1f}s")
    print(f"\nAD_CTA（立即开玩落地态）：{'没有出现过' if not cta_frames else f'出现 {cta_frames} 帧，首次 {cta_first}'}")
    print(f"MODAL（暂未获得奖励）：{'没有出现过' if not modal_first else f'首次 {modal_first}'}")
    if not cta_frames:
        print("\n如果这期间你确实手动点出了「立即开玩」，那就是判据没认出来 ——")
        print("把 shots/cta_watch 里最近那几张图发我，我按实际像素调阈值。")
    print(f"截图都在 {os.path.abspath(OUT)}")
    return 0


if __name__ == "__main__":
    try:
        rc = main()
    except KeyboardInterrupt:
        print("\n已中断")
        rc = 0
    except Exception:
        import traceback
        traceback.print_exc()
        rc = 1
    try:
        if sys.stdin and sys.stdin.isatty():
            print("\n按回车关闭…")
            input()
    except Exception:
        pass
    sys.exit(rc)

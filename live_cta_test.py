# -*- coding: utf-8 -*-
"""实机测试：广告「立即开玩」落地态怎么退出去（一次性全自动跑一轮）。

流程：
  0) 等你把游戏窗口切到**最前面**（脚本被 WorkBuddy / 别的窗口盖住时，
     点击会落在别的窗口上 —— 脚本按设计拒绝盲点，所以必须等）
  1) 如果当前停在广告尾页（「奖励已获得」）-> 点「关闭」收下这轮奖励
  2) 回商店页 -> 点「看广告领取」
  3) 等广告真的播起来（画面在动）
  4) **故意点一下视频**，把「立即开玩」落地态点出来
  5) 点右上「关闭」退出 —— 没看完会弹「暂未获得奖励」，点「继续观看」接着播
     （跟 auto_ads._dismiss_cta + rescue_modal 是同一套动作，这里只是看得见地跑一遍）
  6) 等广告播完 -> 点「关闭」收奖励 -> 回到商店页（不把游戏留在奇怪的状态）

用法：
    python live_cta_test.py --dry      只做第 0 步并报当前状态（不点任何东西）
    python live_cta_test.py            真跑一轮（会消耗 1 次今日广告机会）
"""
import ctypes
import os
import sys
import time

import numpy as np

import auto_ads as A
from auto_ads import u32
from ctypes import wintypes as wt

OUT = os.path.join("shots", "cta_test")
LOG = os.path.join("logs", "live_cta_test.log")


def say(msg):
    line = f"[{time.strftime('%H:%M:%S')}] {msg}"
    print(line, flush=True)
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def shot(img, tag):
    os.makedirs(OUT, exist_ok=True)
    p = os.path.join(OUT, f"{time.strftime('%H%M%S')}_{tag}.png")
    try:
        img.save(p)
    except Exception:
        pass
    return p


def fdiff(a, b):
    """两帧平均差。**没有前一帧时返回 0.0**（不是 99）。

    2026-12-05 15:07 的坑：原来返回 99，第一帧必然满足 "d > 0.6"，于是刚点完
    按钮那一秒就判定"广告已经在播"，紧接着点视频 —— 视频还在卡顿，点了白点。
    15:42 又踩一次：首帧 99 让脚本打出"画面在动"，其实一动都没动。
    """
    if a is None or b is None:
        return 0.0
    if a.size != b.size:
        return 99.0
    return float(np.abs(np.asarray(a, dtype=np.int16) -
                        np.asarray(b, dtype=np.int16)).mean())


def bring_front(gw):
    """把游戏窗口激活并顶到最前。

    非管理员时 SetWindowPos(TOPMOST) 会 err=5，但「激活」不需要管理员：
    借 AttachThreadInput 挂到当前前台线程上再 SetForegroundWindow，
    激活本身就会把窗口提到 Z 序最上。这是实机测试唯一能把点击送进去的路。
    """
    k32 = ctypes.WinDLL("kernel32")
    me = k32.GetCurrentThreadId()
    fg = u32.GetForegroundWindow()
    if fg == gw.hwnd:
        return True
    t_fg = u32.GetWindowThreadProcessId(fg, None)
    att = u32.AttachThreadInput(me, t_fg, True) if t_fg and t_fg != me else False
    try:
        u32.ShowWindow(gw.hwnd, 9)
        ok = u32.SetForegroundWindow(gw.hwnd)
        u32.BringWindowToTop(gw.hwnd)
    finally:
        if att:
            u32.AttachThreadInput(me, t_fg, False)
    time.sleep(0.3)
    return gw.is_foreground()


def clickable(gw, pts):
    """这些点当前命中的都是游戏窗口吗？"""
    x, y, w, h = gw.client_rect()
    for fx, fy in pts:
        hit = u32.WindowFromPoint(wt.POINT(int(x + w * fx), int(y + h * fy)))
        if not gw._belongs(hit):
            return False, gw._who(hit)
    return True, ""


def wait_clickable(gw, pts, limit=240.0):
    t0 = time.time()
    while time.time() - t0 < limit:
        bring_front(gw)                 # 先把游戏顶到最前（激活就行，不用管理员）
        ok, who = clickable(gw, pts)
        if ok:
            say(f"游戏窗口已经在最前面了（等了 {time.time()-t0:.0f}s），开始")
            return True
        if int(time.time() - t0) % 10 == 0:
            say(f"  还不能点：那个位置现在被 {who} 盖着 —— "
                f"请把游戏窗口点一下切到最前面（不要最小化）… 已等 {time.time()-t0:.0f}s")
        time.sleep(1.0)
    say("等了 4 分钟还是被盖着，放弃（游戏窗口没切到前面？）")
    return False


def main():
    dry = "--dry" in sys.argv
    gw = A.GameWindow()
    gw.enable_bg("silent")
    # 这是"实机演示"，要一直让游戏待在最前面：默认的 _fg_restore 每次点完都会
    # 把前台还给 WorkBuddy，游戏立刻又被盖住，后面几下就点不到了。
    gw._fg_restore = lambda *a, **k: None
    A.USER_IDLE_SEC = 0.4        # 别因为你自己动了下鼠标就卡住测试
    A.USER_WAIT_MAX = 5.0
    # 每次点击前都先确认游戏在前台（点击一激活，WorkBuddy 就跑到后面去了）
    _raw_click = gw.click_client

    def _click(cx, cy):
        if not gw.is_foreground():
            bring_front(gw)
        return _raw_click(cx, cy)

    gw.click_client = _click
    det = A.Detector()
    x, y, w, h = gw.client_rect()
    say(f"游戏客户区 {w}x{h}，管理员={'是' if A.is_admin() else '否'}")

    img = gw.grab()
    r = det.analyze(img)
    say(f"当前状态 {r['state']}  cta={r.get('cta', 0):.3f}  left={r['left_mean']:.1f}")
    shot(img, "live_start")

    if dry:
        ok, who = clickable(gw, ((0.933, 0.072), (0.48, 0.45), (0.5, 0.55)))
        say(f"可点击={ok}" + (f"（被 {who} 盖着）" if not ok else ""))
        return 0

    # ---- 0) 等游戏窗口到最前 ----
    if not wait_clickable(gw, ((0.933, 0.072), (0.48, 0.45))):
        return 2

    # ---- 1) 先把已经播完的这轮奖励收掉 ----
    if r["state"] == "REWARD":
        say("停在广告尾页 -> 点「关闭」收下这轮奖励")
        gw.click_client(int(w * 0.933), int(h * 0.072))
        time.sleep(1.5)

    # ---- 2) 商店页：点「看广告领取」 ----
    st, btn = None, None
    t0 = time.time()
    while time.time() - t0 < 20:
        img = gw.grab()
        r = det.analyze(img)
        st = r["state"]
        if st == "SHOP" and r.get("btn"):
            btn = r["btn"]
            break
        time.sleep(0.6)
    if not btn:
        say(f"没能站到商店页（当前 {st}），放弃")
        shot(img, "live_noshop")
        return 3
    bx, by = int(btn[4]), int(btn[5])
    ok, who = clickable(gw, ((bx / float(w), by / float(h)),))
    if not ok:
        say(f"「看广告领取」({bx},{by}) 那个点被 {who} 盖着 —— 先把它让开再跑")
        return 3
    say(f"商店页 -> 点「看广告领取」({bx},{by})")
    gw.click_client(bx, by)

    # ---- 3) 等广告播起来（画面在动）----
    # ※ 帧差必须"有前一帧"才算数：fdiff(None, img) 返回 99，第一帧会直接
    #   把"还没起播"骗成"已经在播"，紧接着那一秒就点下去 —— 实测点太早
    #   视频还在卡顿，根本不会弹「立即开玩」。所以要求**连续 2 帧**都在动。
    say("等广告起播（最多 60s）…")
    t0 = time.time()
    prev, moving, st, d, hits = None, False, "?", 0.0, 0
    shop_since = None
    cta_hits = 0
    while time.time() - t0 < 60:
        time.sleep(0.7)
        img = gw.grab()
        r = det.analyze(img)
        st = r["state"]
        d = fdiff(prev, img) if prev is not None else 0.0
        prev = img
        if st in ("AD", "OTHER") and d > A.CTA_MOVE_DIFF:
            hits += 1
            if hits >= 2:                 # 连续两帧都在动 -> 真的播起来了
                moving = True
                break
            say(f"  画面在动（帧差 {d:.2f}），再确认一帧…")
        elif st in ("AD", "OTHER"):
            hits = 0
        # 真落地态（视频暂停）= 连续两帧都是 AD_CTA 且**画面不动**。
        # 只有一帧、且帧差很大（刚起播素材里正好有青色块）不算 —— 那会误判。
        cta_hits = cta_hits + 1 if (st == "AD_CTA" and d < A.CTA_MOVE_DIFF) else 0
        if cta_hits >= 2:
            break
        # 广告加载本来就要 3~8 秒（实测有 44s 才起播的），别看到一帧商店页就判失败
        if st in ("SHOP", "SHOP_EMPTY"):
            if shop_since is None:
                shop_since = time.time()
            elif time.time() - shop_since > 15:
                say(f"  点了 15s 还停在商店页（{st}）-> 这一下没点到")
                shot(img, "live_fail")
                return 4
        else:
            shop_since = None
        if st == "AD_FAIL":
            say("  广告层报「广告没加载出来」")
            shot(img, "live_fail")
            return 4
    if not moving and st != "AD_CTA":
        say(f"广告没动起来（{st}），放弃")
        shot(img, "live_static")
        return 4
    if st == "AD_CTA":
        say(f"广告一进来就停在「立即开玩」落地态（帧差 {d:.2f}）"
            f"—— 没人点视频也会自己弹，不用再点视频了")
    else:
        say(f"广告在播（状态 {st}，帧差 {d:.2f}）")

    # ---- 3.5) 等视频稳下来再动手 ----
    # 刚起播那两三秒还会卡顿/换素材，这时候点视频不会弹「立即开玩」
    # （用户实测：15:07:24 那一跑就是点太快，点了等于什么都没做）。
    if st != "AD_CTA":
        say("等视频稳定播放（刚起播会卡顿，点早了不弹落地态）…")
        still = img
        beat = 0
        for _ in range(8):
            time.sleep(0.5)
            im2 = gw.grab()
            if fdiff(still, im2) > A.CTA_MOVE_DIFF:
                beat += 1
            still = im2
        r2 = det.analyze(still)
        say(f"  最近 4s：{beat}/8 帧在动，当前状态 {r2['state']}")
        if r2["state"] == "AD_CTA":
            st = "AD_CTA"

    # ---- 4) 故意点视频，把落地态点出来 ----
    if st != "AD_CTA":
        vx, vy = int(w * 0.48), int(h * 0.45)
        say(f"故意点一下视频 ({vx},{vy}) 造出「立即开玩」落地态…")
        gw.click_client(vx, vy)
        t0 = time.time()
        got = False
        while time.time() - t0 < 8:
            time.sleep(0.6)
            img = gw.grab()
            r = det.analyze(img)
            if r["state"] == "AD_CTA":
                got = True
                break
        shot(img, "live_cta")
        if not got:
            say(f"没弹出落地态（当前 {r['state']}，cta={r.get('cta',0):.3f}，"
                f"left={r['left_mean']:.1f}）")
            say("  —— 可能是静态视频（本来就不会弹），也可能又点早了；"
                "收尾接着等广告播完")
            return finish(gw, det, w, h)

    # ---- 5) 点右上「关闭」退出落地态 ----
    # 为什么不点视频里：误触点可能在视频任何位置，药丸位置不固定；
    # 而「关闭」位置固定，且没看完就关 -> 弹「暂未获得奖励」->「继续观看」接着播。
    say("落地态已出现 -> 点右上「关闭」退出（auto_ads 现在就是这么做的）")
    close_pt = (int(w * 0.933), int(h * 0.072))
    say(f"  点「关闭」({close_pt[0]},{close_pt[1]})")
    gw.click_client(*close_pt)
    time.sleep(A.CTA_CLOSE_WAIT)

    img = gw.grab()
    r = det.analyze(img)
    st2 = r["state"]
    shot(img, "live_after_close")
    say(f"  关闭后状态 {st2}（cta={r.get('cta', 0):.3f}）")

    if st2 == "MODAL":
        mb = r.get("modal_btn") or (int(w * 0.50), int(h * 0.63))
        say(f"  弹出「暂未获得奖励」-> 点「继续观看」({mb[0]},{mb[1]})"
            f"（老逻辑，说明点关闭是能被救回来的）")
        gw.click_client(int(mb[0]), int(mb[1]))
        time.sleep(1.5)
        img = gw.grab()
        st2 = det.analyze(img)["state"]
        shot(img, "live_after_resume")
        say(f"  继续观看后状态 {st2}")

    # 观察 10 秒，用**正式脚本同一套判据**（AutoAd.cta_playing）看这段画面对不对。
    # ※ 别再用"单帧帧差"下结论：2026-12-05 15:42 那次就是被首帧假信号
    #   fdiff(None, img) 骗成"画面在动"，其实一动都没动，结论完全是错的。
    say("  观察 10s（用正式判据看画面动没动）…")
    probe = A.AutoAd.__new__(A.AutoAd)      # 只为调 cta_playing，不初始化真窗口
    t0 = time.time()
    st3, moved, prev = "?", False, None
    while time.time() - t0 < 10:
        time.sleep(0.7)
        prev = gw.grab()
        st3 = det.analyze(prev)["state"]
        if probe.cta_playing(prev) and probe.cta_last_diff > A.CTA_MOVE_DIFF:
            moved = True
    shot(prev, "live_after_dismiss")
    say(f"  状态 {st3}  最近帧差 {probe.cta_last_diff:.2f}  这 10s 里动过={moved}")
    if st3 == "AD_CTA" and moved:
        say("  √ 状态还在 AD_CTA，但画面这 10s 一直在变 -> 视频/倒计时在走，"
            "正式脚本不会再点关闭（15:42 那轮打转 4 次就是因为这里判错了）")
    elif st3 == "AD_CTA":
        say(f"  ！10s 一点没动 -> 真冻住了，正式脚本要等满 "
            f"{A.CTA_FROZEN_SEC:.0f}s 才会点关闭")
    elif st3 in ("AD", "OTHER"):
        say("  √ 已经离开落地态，视频退回去了")
    else:
        say(f"  √ 已经离开落地态（状态 {st3}）")

    return finish(gw, det, w, h)


def finish(gw, det, w, h):
    """收尾：等广告自然播完 -> 点关闭 -> 回商店页。不把游戏留在奇怪状态。

    ※ 落地态（AD_CTA）在这里**默认什么都不做**，只等：
      卡片上写着"跳转后，广告继续计时"，倒计时是**照走的**（实测 15:42:35
      还有 25s，15:43:14 就自然出奖励），所以干等就能拿到奖励。
      只有连续 CTA_FROZEN_SEC 秒画面零变化（连倒计时数字都不动）才认定真冻住，
      这时才点「关闭」，没看完会弹「暂未获得奖励」-> 点「继续观看」。
    """
    say("收尾：等这轮广告播完（最多 150s）…")
    t0 = time.time()
    last = None
    probe = A.AutoAd.__new__(A.AutoAd)
    closes, said_live = 0, False
    while time.time() - t0 < 150:
        time.sleep(0.8)
        img = gw.grab()
        r = det.analyze(img)
        st = r["state"]
        if st != last:
            say(f"  状态 {st}")
            last = st
            # 状态一变就重开冻结窗口（_cta_prev / cta_moved_at 由 cta_playing 自己管）
            if st != "AD_CTA":
                probe._cta_prev = None
        if st == "AD_CTA":
            alive = probe.cta_playing(img)
            if alive:
                if not said_live and probe.cta_last_diff > A.CTA_MOVE_DIFF:
                    said_live = True
                    say(f"  落地态但画面在动（帧差 {probe.cta_last_diff:.2f}）"
                        f"-> 倒计时/视频在走，不打断它")
            elif closes < A.CTA_CLOSE_TRIES:
                closes += 1
                say(f"  落地态真冻住了（最近帧差 {probe.cta_last_diff:.2f}）"
                    f"-> 点关闭（第 {closes}/{A.CTA_CLOSE_TRIES} 次）")
                gw.click_client(int(w * 0.933), int(h * 0.072))
                time.sleep(A.CTA_CLOSE_WAIT)
                probe._cta_prev = None
            continue
        if st == "MODAL":
            mb = r.get("modal_btn")
            if mb:
                say(f"  弹了「暂未获得奖励」-> 点「继续观看」({mb[0]},{mb[1]})")
                gw.click_client(int(mb[0]), int(mb[1]))
                time.sleep(1.5)
            continue
        if st == "REWARD":
            say("  播完了 -> 点「关闭」")
            gw.click_client(int(w * 0.933), int(h * 0.072))
            time.sleep(2.0)
            img = gw.grab()
            say(f"  收尾后状态 {det.analyze(img)['state']}")
            shot(img, "live_end")
            return 0
        if st in ("SHOP", "SHOP_EMPTY") and time.time() - t0 > 8:
            say("  已经回到商店页，结束")
            shot(img, "live_end")
            return 0
    say("  收尾超时，当前状态 " + str(det.analyze(gw.grab())["state"]))
    shot(gw.grab(), "live_end_timeout")
    return 0


if __name__ == "__main__":
    try:
        rc = main()
    except Exception:
        import traceback
        traceback.print_exc()
        rc = 1
    print("\n按回车关闭…")
    try:
        input()
    except Exception:
        time.sleep(3)
    sys.exit(rc)

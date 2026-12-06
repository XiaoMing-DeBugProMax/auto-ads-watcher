# -*- coding: utf-8 -*-
"""离线回放测试：不碰鼠标、不需要游戏窗口，验证状态机对
「青色误判」和「暂未获得奖励弹窗」的处理。用法： python mock_modal_test.py
"""
import time as real_time

import auto_ads
from auto_ads import AutoAd, Detector


# ---- 假时钟：把 0.5s 一次的轮询瞬间跑完 ----
class Clock:
    def __init__(self):
        self.t = 1000.0

    def time(self):
        return self.t

    def sleep(self, s):
        self.t += s

    def strftime(self, fmt):
        return "00:00:00"


def frame(state, rs=0.0, left=10.0, diff=5.0, modal_btn=(1022, 683), giveup=(917, 766),
          btn=None, btn_n=None):
    return {"state": state, "btn": btn, "btn_n": btn_n, "left_mean": left, "diff": diff,
            "rs": rs, "cs": 0.0, "rs_xy": (195, 66) if rs > 0 else None,
            "rw_src": "文字" if rs >= 0.55 else ("青色兜底" if rs > 0 else ""),
            "ms": 1.0 if state == "MODAL" else 0.0,
            "modal_btn": modal_btn if state == "MODAL" else None,
            "modal_giveup": giveup if state == "MODAL" else None}


class PlayStub:
    """watch_ad 里"视频在不在播"的替身：永远没有变化信号。"""
    MOVE = auto_ads.CTA_MOVE_DIFF
    TICK_PIX = 12
    move = 0.0
    tick = 0
    state = ""

    def alive(self, window):
        return False

    def describe(self):
        return ""


class Mock(AutoAd):
    """把真实窗口换成脚本化的一串状态。"""

    def __init__(self, script):
        self.gw = type("G", (), {"bg": False, "hwnd": 0, "size": (2040, 1080),
                                 "grab": lambda s: None, "fg": lambda s: 1,
                                 "activate": lambda s, wait=0.2: True,
                                 "is_foreground": lambda s: True,
                                 "click_client": lambda s, x, y: None})()
        self.det = Detector()
        self.script = list(script)
        self.clicks = []
        self.dry = False
        self.gap = 0.0
        self.done = self.fail = self.n = 0
        self.modal_fix = 0
        self.cta_fix = 0
        self.load_fail = 0
        self.close_score, self.close_src = 1.0, "文字模板"
        self.last_r = {}
        self.play = auto_ads.PlayWatch()
        self._fed_img = None
        # 刚点下去那个「看广告领取」按钮的位置（真实流程里由 run() 记下）
        self.shop_anchor = (352 / 2040.0, 527 / 1080.0)
        self.round_tries = 0
        self.outdir = "shots/_mock"
        self.max_rounds = 1
        import os
        os.makedirs(self.outdir, exist_ok=True)

    def frame(self):
        from PIL import Image
        return Image.new("RGB", (2040, 1080), (20, 20, 20))

    def snap(self, tag, img=None):
        return "<mock>"

    def close_xy(self, img=None):
        return 1885, 65

    def _analyze(self, img):
        r = self.script.pop(0) if len(self.script) > 1 else self.script[0]
        self._cur_diff = r.get("diff", 0.0)
        return r

    def feed_frame(self, img, st=None):
        """Mock 里不做像素分析（纯色图），只给一个"没有变化信号"的替身。"""
        return PlayStub()

    def cta_playing(self, img):
        """脚本帧自带 diff：> CTA_MOVE_DIFF 就算"这一帧有变化"，按时钟累计冻结时长。

        正式脚本是拿真像素比；Mock 的图是纯色，所以直接用脚本里写的 diff 模拟。
        """
        now = auto_ads.time.time()
        gap = now - getattr(self, "_cta_call_at", 0.0)
        self._cta_call_at = now
        if gap > 5.0 or not getattr(self, "_cta_prev", None):
            self.cta_moved_at = now        # 刚进落地态（或中间断开）-> 重开窗口
        self._cta_prev = 1
        d = getattr(self, "_cur_diff", 0.0)
        self.cta_last_diff = d
        if d > auto_ads.CTA_MOVE_DIFF:
            self.cta_moved_at = now
            return True
        return (now - self.cta_moved_at) < auto_ads.CTA_FROZEN_SEC

    def click(self, cx, cy, why=""):
        self.clicks.append((cx, cy))
        return cx, cy


def run(name, script, expect, steps=400):
    clock = Clock()
    old = auto_ads.time
    auto_ads.time = clock
    try:
        m = Mock(script)
        m.det.analyze = m._analyze
        res = m.watch_ad(clock.time())
    finally:
        auto_ads.time = old
    ok = res == expect
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: 返回 {res}（期望 {expect}）"
          f"  点击 {m.clicks}")
    return ok


AD = frame("AD", left=5.0)
NOISE = frame("REWARD", rs=0.30, left=26.0, diff=0.0)     # 旧版会当"看完"去点关闭
REAL = frame("REWARD", rs=0.95, left=24.0, diff=0.0)
MODAL = frame("MODAL", left=11.0, diff=0.0)
# 真商店页：analyze 认到「看广告领取」按钮才会返回 SHOP，所以必须带 btn
# —— watch_ad 要用它的位置判断"这是商店页还是广告素材里的橙色块"。
SHOP = frame("SHOP", left=51.0, btn=(202, 467, 502, 587, 352, 527),
             btn_n=(352 / 2040.0, 527 / 1080.0))

tests = []
# A 广告素材里的青色块（状态 REWARD 但文字分 0.30）绝不能被当成看完
tests.append(("青色误判不点关闭", [AD] * 6 + [NOISE] * 20 + [REAL] * 4,
              "REWARD"))
# B 弹窗 -> 点「继续观看」-> 广告接着放 -> 正常收奖励
tests.append(("弹窗救回继续观看", [AD] * 4 + [MODAL] * 3 + [AD] * 6 + [REAL] * 4,
              "REWARD"))
# C 连点两次「继续观看」还弹 -> 改点「放弃奖励」退出
tests.append(("弹窗反复则放弃奖励", [AD] * 3 + ([MODAL] * 6 + [AD] * 2) * 3,
              "GAVE_UP"))
# D 广告途中自己回到商店页
tests.append(("广告中途回商店", [AD] * 4 + [SHOP] * 3, "SHOP_BACK"))
# D2 广告素材里的橙色宽条被认成「看广告领取」（state 也是 SHOP，但位置
#    对不上真按钮）—— 旧代码单帧就判"广告结束了"，整轮白跑（2026-12-05 实测）
FAKE_SHOP = frame("SHOP", left=48.0, btn=(1400, 300, 1700, 420, 1550, 360),
                  btn_n=(1550 / 2040.0, 360 / 1080.0))
tests.append(("橙色块误认商店页不算结束",
              [AD] * 4 + [FAKE_SHOP] * 8 + [REAL] * 4, "REWARD"))
# E 画面卡死 -> 点关闭 -> 弹窗 -> 继续观看 -> 广告接着放完
tests.append(("卡死后靠弹窗救回",
              [frame("AD", left=5.0, diff=0.0)] * 45 + [MODAL] * 3 + [AD] * 6 + [REAL] * 4,
              "REWARD"))
# F 一直静止且弹窗也救不回来 -> 硬超时退出（点过关闭，不会无限等）
tests.append(("静止广告硬超时",
              [frame("AD", left=5.0, diff=0.0)] * 260, "TIMEOUT"))
# G 广告层自己报「广告没加载出来」-> 交给主循环点「重试」
tests.append(("加载失败交给主循环重试",
              [AD] * 3 + [frame("AD_FAIL", left=2.0)], "LOAD_FAIL"))

def test_full_loop():
    """整轮跑通：模拟"30 帧后广告播完"的世界，验证主循环不会提前点关闭、
    中途冒弹窗能救回、并且能连续跑完 3 轮。"""
    clock = Clock()
    old_time, old_ratio = auto_ads.time, auto_ads.btn_orange_ratio
    auto_ads.time = clock
    auto_ads.btn_orange_ratio = lambda img, box: 1.0
    try:
        m = Mock([frame("SHOP", left=51.0)])
        m.max_rounds = 3
        m.gw.grab = lambda: None
        world = {"state": "SHOP", "left": 18, "ad_left": 18, "bad_close": 0,
                 "clicks": []}

        def tick():
            if world["state"] == "AD":
                world["ad_left"] -= 1
                if world["ad_left"] <= 0:
                    world["state"] = "REWARD"

        def analyze(img):
            tick()
            st = world["state"]
            if st == "SHOP":
                return dict(frame("SHOP", left=51.0), btn=(0, 500, 700, 560, 350, 530))
            if st == "AD":
                return frame("AD", left=6.0)
            if st == "MODAL":
                return frame("MODAL", left=11.0)
            return frame("REWARD", rs=0.98, left=24.0)

        def click(x, y, why=""):
            world["clicks"].append((x, y))
            if world["state"] == "SHOP":
                world["state"], world["ad_left"] = "AD", 18
            elif world["state"] == "AD":
                if y < 120:            # 点右上关闭 = 广告没看完就关
                    world["bad_close"] += 1
                    world["state"] = "MODAL"
            elif world["state"] == "MODAL":
                if abs(y - 683) < 60:
                    world["state"] = "AD"        # 继续观看
                elif abs(y - 766) < 40:
                    world["state"] = "SHOP"      # 放弃奖励
            elif world["state"] == "REWARD":
                if y < 120:
                    world["state"] = "SHOP"
            return x, y

        m.det.analyze = analyze
        m.click = click
        m.frame = lambda: None
        m.run()
        # 每轮只允许点一次「看广告领取」。以前主循环和 click_ad_and_confirm
        # 各点一下，等于连点两下：第二下会落在已经打开的广告页面上
        # （广告视频可点 -> 弹出「立即开玩」、「暂未获得奖励」）。
        btn = [c for c in world["clicks"] if abs(c[1] - 530) < 40]
        ok = m.done == 3 and world["bad_close"] == 0 and len(btn) == 3
        print(f"[{'PASS' if ok else 'FAIL'}] 整轮连跑：完成 {m.done} 轮，"
              f"失败 {m.fail}，误点关闭 {world['bad_close']} 次，"
              f"点「看广告领取」{len(btn)} 次（应为 3，每轮 1 次）")
        return ok
    finally:
        auto_ads.time, auto_ads.btn_orange_ratio = old_time, old_ratio


def test_click_confirm():
    """验证「点击没反应就当场补点」：第 1 次生效不加点、第 2 次生效补 1 次、
    一直无效则点满 3 次后放弃（不再干等 17 秒）。"""
    import numpy as np
    from PIL import Image

    class FakeGW:
        bg = False
        hwnd = 0
        size = (2040, 1080)
        _last_hit_ok = True
        _last_hit = 0

    class FakeDet:
        def analyze(self, img):
            on = int(np.asarray(img)[0, 0, 0]) > 100
            return {"state": "AD" if on else "SHOP", "btn": None, "left_mean": 50.0,
                    "diff": 0.0, "rs": 0.0, "cs": 0.0, "rs_xy": None, "ms": 0.0,
                    "modal_btn": None, "modal_giveup": None}

    class Fake(AutoAd):
        def __init__(self, accept_at):
            self.gw = FakeGW()
            self.det = FakeDet()
            self.accept_at = accept_at
            self.clicked = []
            self.dry = False
            self.last_r = {}

        def click(self, x, y, why=""):
            self.clicked.append((x, y))
            return (x, y)

        def frame(self):
            on = len(self.clicked) >= self.accept_at
            return Image.new("RGB", (120, 70), (220, 150, 40) if on else (12, 12, 12))

    old = auto_ads.CLICK_CONFIRM_SEC
    auto_ads.CLICK_CONFIRM_SEC = 0.12
    try:
        base = Image.new("RGB", (120, 70), (12, 12, 12))
        ok = True
        for accept_at, want_ok, want_n in ((1, True, 1), (2, True, 2), (99, False, 2)):
            f = Fake(accept_at)
            got_ok, _st, _img = f.click_ad_and_confirm(350, 530, base)
            good = got_ok == want_ok and len(f.clicked) == want_n
            ok = ok and good
            print(f"[{'PASS' if good else 'FAIL'}] 第 {accept_at} 次点击才生效 -> "
                  f"接受={got_ok}（期望 {want_ok}） 点了 {len(f.clicked)} 次（期望 {want_n}）")
        return ok
    finally:
        auto_ads.CLICK_CONFIRM_SEC = old


def test_loading_state():
    """点完出现「广告播放中…」时：必须判为"点击已生效"，不补点、不判失败。"""
    from PIL import Image

    class FakeGW:
        bg = False
        hwnd = 0
        size = (2040, 1080)
        _last_hit_ok = True
        _last_hit = 0

    class FakeDet:
        def __init__(self):
            self.seq = ["AD_LOADING", "AD_LOADING", "AD"]

        def analyze(self, img):
            st = self.seq.pop(0) if self.seq else "AD"
            return {"state": st, "btn": None, "left_mean": 40.0, "diff": 0.0,
                    "rs": 0.0, "cs": 0.0, "rs_xy": None, "ms": 0.0, "ls": 1.0,
                    "modal_btn": None, "modal_giveup": None}

    class Fake(AutoAd):
        def __init__(self):
            self.gw = FakeGW()
            self.det = FakeDet()
            self.clicked = []
            self.dry = False
            self.last_r = {}

        def click(self, x, y, why=""):
            self.clicked.append((x, y))
            return (x, y)

        def frame(self):
            return Image.new("RGB", (60, 40), (40, 40, 40))

    f = Fake()
    ok, st, _img = f.click_ad_and_confirm(
        350, 530, Image.new("RGB", (60, 40), (12, 12, 12)))
    good = ok and st == "AD_LOADING" and len(f.clicked) == 1
    print(f"[{'PASS' if good else 'FAIL'}] 出现「广告播放中…」-> 接受={ok} "
          f"状态={st} 点击 {len(f.clicked)} 次（期望 1 次，不能补点）")
    return good


def test_cta_dismiss():
    """「立即开玩」落地态：**真冻住**了才点右上「关闭」退出这个页面。

    没看完就关，游戏会弹「暂未获得奖励」-> 点「继续观看」接着播（老逻辑）。
    这条路径比"去视频里找药丸旁边的空白"稳：误触点可能在任何位置，
    药丸位置不固定；而「关闭」位置固定。
    ※ 要点满 CTA_FROZEN_SEC 才动手：这一款广告的落地态里倒计时**照走**
      （"跳转后，广告继续计时"），干等就能出奖励，乱点关闭反而是打断它。"""
    CTA = frame("AD_CTA", left=2.0, diff=0.0)
    # 静止帧给够：要连续 CTA_FROZEN_SEC(8s) 零变化才认"真冻住"，0.5s 一帧 -> 20 帧
    script = ([frame("AD", left=6.0, diff=9.0)] * 3 + [CTA] * 20 + [MODAL] * 4 +
              [frame("AD", left=6.0, diff=9.0)] * 6 + [REAL] * 4)
    clock = Clock()
    old = auto_ads.time
    auto_ads.time = clock
    try:
        m = Mock(script)
        m.det.analyze = m._analyze
        res = m.watch_ad(clock.time())
    finally:
        auto_ads.time = old
    close_clicks = [c for c in m.clicks if c == (1885, 65)]
    cont = [c for c in m.clicks if c == (1022, 683)]
    # 右侧 TapTap 卡片（点了真会跳走）绝对不能碰
    card = [c for c in m.clicks if c[0] > 0.63 * 2040 and c[1] > 0.6 * 1080]
    ok = (res == "REWARD" and len(close_clicks) == 1 and len(cont) == 1
          and not card and m.modal_fix == 0)
    print(f"[{'PASS' if ok else 'FAIL'}] 落地态点关闭再继续观看：返回 {res}"
          f"（期望 REWARD） 点关闭 {len(close_clicks)} 次（期望 1）"
          f"  点「继续观看」{len(cont)} 次（期望 1）  误点 TapTap 卡片 {len(card)} 次")
    return ok


def test_cta_close_dead():
    """连点 3 次「关闭」都退不出落地态 -> 停手继续等，绝不点 TapTap 卡片。"""
    CTA = frame("AD_CTA", left=2.0, diff=0.0)
    clock = Clock()
    old = auto_ads.time
    auto_ads.time = clock
    try:
        m = Mock([CTA])
        m.det.analyze = m._analyze
        res = m.watch_ad(clock.time(), budget=30.0)
    finally:
        auto_ads.time = old
    card = [c for c in m.clicks if c[0] > 0.63 * 2040 and c[1] > 0.6 * 1080]
    close_clicks = [c for c in m.clicks if c == (1885, 65)]
    ok = (len(close_clicks) == auto_ads.CTA_CLOSE_TRIES + 1 and not card)
    print(f"[{'PASS' if ok else 'FAIL'}] 落地态关不掉也不乱点：返回 {res}"
          f"  点关闭 {len(close_clicks)} 次（期望 {auto_ads.CTA_CLOSE_TRIES}"
          f"+1 次超时兜底）  误点 TapTap 卡片 {len(card)} 次")
    return ok


def test_cta_playing():
    """落地态里「画面在动」就不许点关闭 —— 这是 2026-12-05 15:20 实跑暴露的两个坑：

    ① 点「关闭」->「继续观看」之后视频其实已经在接着播，但 TapTap 卡片还挂着，
       状态仍报 AD_CTA。老逻辑看到 AD_CTA 就再点关闭，一路「关->继续观看->又是
       AD_CTA」打转 8 轮才播完（多花 40 秒、多点 12 下）。
    ② 广告**刚起播**一两秒，素材里正好有青色实心块 + 两侧黑边，会被判成 AD_CTA
       （日志 15:20:10，点按钮 1 秒后，帧差 41.6）—— 点关闭就把刚起播的广告关了。
    两条都是靠"画面有变化 = 在播，绝不点"来解决；15:42 又补一刀：这一款广告
    动得极轻（整帧差 0.72），所以阈值降到 CTA_MOVE_DIFF=0.15，并且改成
    8 秒冻结窗口（见下面用例③）。
    """
    ok = True

    # ① 打转：静止落地态点 1 次关闭 -> 弹窗 -> 继续观看 -> 状态还是 AD_CTA 但画面在动
    still = frame("AD_CTA", left=2.0, diff=0.0)
    playing = frame("AD_CTA", left=2.0, diff=6.0)
    script = ([frame("AD", left=6.0, diff=9.0)] * 3 + [still] * 20 + [MODAL] * 5 +
              [playing] * 8 + [REAL] * 4)
    clock = Clock()
    old = auto_ads.time
    auto_ads.time = clock
    try:
        m = Mock(script)
        m.det.analyze = m._analyze
        res = m.watch_ad(clock.time())
    finally:
        auto_ads.time = old
    close_clicks = [c for c in m.clicks if c == (1885, 65)]
    cont = [c for c in m.clicks if c == (1022, 683)]
    good = (res == "REWARD" and len(close_clicks) == 1 and len(cont) == 1)
    ok = ok and good
    print(f"[{'PASS' if good else 'FAIL'}] 落地态视频在播就不打断：返回 {res}"
          f"（期望 REWARD） 点关闭 {len(close_clicks)} 次（期望 1，不能反复关）"
          f"  点「继续观看」{len(cont)} 次（期望 1）")

    # ② 刚起播被误判成落地态（帧差 41.6）-> 一下都不许点，等它播完
    boot = frame("AD_CTA", left=2.0, diff=41.6)
    script = [boot] * 4 + [frame("AD", left=6.0, diff=9.0)] * 8 + [REAL] * 4
    clock = Clock()
    auto_ads.time = clock
    try:
        m2 = Mock(script)
        m2.det.analyze = m2._analyze
        res2 = m2.watch_ad(clock.time())
    finally:
        auto_ads.time = old
    good2 = (res2 == "REWARD" and not m2.clicks)
    ok = ok and good2
    print(f"[{'PASS' if good2 else 'FAIL'}] 起播瞬间误判成落地态：返回 {res2}"
          f"（期望 REWARD） 点击 {len(m2.clicks)} 次（期望 0 —— 不能把刚起播的广告关掉）")

    # ③ 慢速在播：15:42 那轮的真身 —— 落地态里视频动得极轻，整帧差只有
    #    0.63~1.06（旧阈值 0.6 正是卡在中间，于是"在播/静止"来回翻，4 次白点关闭）。
    #    新判据（0.15 + 8s 冻结窗口）下：一次都不许点，一直等到奖励页。
    slow = [frame("AD_CTA", left=2.0, diff=d) for d in (0.72, 1.06, 0.63, 0.51, 0.88)]
    script = [slow[i % len(slow)] for i in range(40)] + [REAL] * 4
    clock = Clock()
    auto_ads.time = clock
    try:
        m3 = Mock(script)
        m3.det.analyze = m3._analyze
        res3 = m3.watch_ad(clock.time())
    finally:
        auto_ads.time = old
    good3 = (res3 == "REWARD" and not m3.clicks)
    ok = ok and good3
    print(f"[{'PASS' if good3 else 'FAIL'}] 慢速在播（帧差 0.5~1.1，15:42 实测值）："
          f"返回 {res3}（期望 REWARD） 点击 {len(m3.clicks)} 次（期望 0）")
    return ok


def test_load_fail_stop():
    """「广告没加载出来，请稍后再试」：点「重试」；连续 3 次就停手，
    让主循环去提示「重启游戏 / 检查网络」。"""
    clock = Clock()
    old = auto_ads.time
    auto_ads.time = clock
    try:
        m = Mock([frame("AD_FAIL", left=2.0)])
        m.det.analyze = lambda img: {"state": "AD_LOADING"}
        rc = [m._on_load_fail(None, retry_xy=(614, 50)) for _ in range(3)]
        ok = rc == [True, True, False] and (614, 50) in m.clicks
        print(f"[{'PASS' if ok else 'FAIL'}] 加载失败重试：返回 {rc}"
              f"（期望 [True, True, False]）点「重试」={m.clicks}")
    finally:
        auto_ads.time = old
    return ok


def test_pill_classifier():
    """顶部紫色胶囊三级状态：在**真实商店页**上合成三种胶囊，验证
    基准差法能把「没提示 / 加载中 / 加载失败(橙色重试)」分开。"""
    import os
    from PIL import Image, ImageDraw
    src = os.path.join("shots", "_e2e_before.png")
    if not os.path.exists(src):
        print("[SKIP] 胶囊识别：找不到 shots/_e2e_before.png（真实商店页基准）")
        return True
    base = Image.open(src).convert("RGB")
    W, H = base.size

    def make(kind):
        im = base.copy()
        d = ImageDraw.Draw(im)
        x0, y0, x1, y1 = int(W * .28), int(H * .012), int(W * .72), int(H * .088)
        d.rounded_rectangle([x0, y0, x1, y1], radius=(y1 - y0) // 2,
                            fill=(48, 30, 72), outline=(150, 100, 220), width=3)
        d.text((x0 + 40, y0 + 16),
               "广告没加载出来，请稍后再试" if kind == "fail" else "广告播放中...",
               fill=(255, 255, 255))
        bx1 = x1 - 12
        if kind == "fail":
            d.rounded_rectangle([bx1 - 140, y0 + 8, bx1, y1 - 8], radius=10,
                                fill=(255, 148, 26), outline=(255, 200, 120), width=2)
            d.text((bx1 - 110, y0 + 18), "重试", fill=(255, 255, 255))
        else:
            d.rounded_rectangle([bx1 - 120, y0 + 8, bx1, y1 - 8], radius=10,
                                fill=(128, 108, 168), outline=(180, 160, 220), width=2)
            d.text((bx1 - 92, y0 + 18), "取消", fill=(235, 235, 245))
        return im

    class F(AutoAd):
        def __init__(self):
            self._base = None

    f = F()
    f.set_base(base)
    got = [f.pill_status(base), f.pill_status(make("loading")),
           f.pill_status(make("fail"))]
    ok = (got[0] == (None, None) and got[1] == ("loading", None)
          and got[2][0] == "fail" and got[2][1] is not None)
    print(f"[{'PASS' if ok else 'FAIL'}] 胶囊三级状态：商店页={got[0]}  "
          f"加载中={got[1]}  失败={got[2]}（重试按钮应在胶囊右端）")
    return ok


def test_real_frames():
    """真实截图回归：用户在真机上造出来的落地态 / 弹窗，以及正常播放帧。

    `_user_cta_crop.png` 是 2026-12-05 15:29 那次**漏判**的原图（视频铺满全屏、
    左侧不黑 left=12.3、卡片贴右下），是"两种落地态布局都要能认"的硬证据。
    这几张都是判据在真机上成不成立的唯一依据，别删。"""
    import os
    from PIL import Image
    cases = [("shots/_real_cta.png", "AD_CTA"),            # 竖版视频居中、两侧黑边
             ("shots/_user_cta_crop.png", "AD_CTA"),       # 视频铺满、卡片贴右下
             ("shots/_real_modal.png", "MODAL"),
             ("shots/_cta_a.png", "AD_CTA"),
             ("shots/_e2e_before.png", "SHOP"),
             ("shots/cta_watch/0199_AD.png", "AD"),        # 正常播放，绝不能认成落地态
             ("shots/cta_watch/0266_REWARD.png", "REWARD")]
    det = Detector()
    ok, rows = True, []
    for p, want in cases:
        if not os.path.exists(p):
            rows.append(f"{os.path.basename(p)}=缺")
            continue
        im = Image.open(p).convert("RGB")
        r = det.analyze(im)
        good = r["state"] == want
        ok = ok and good
        rows.append(f"{os.path.basename(p)}->{r['state']}"
                    f"(cta={r.get('cta', 0):.3f},ms={r.get('ms', 0):.2f},"
                    f"left={r['left_mean']:.1f})")
    print(f"[{'PASS' if ok else 'FAIL'}] 真实截图分类：{'  '.join(rows)}")
    return ok


def test_real_cta_close_btn():
    """落地态那张真图上，「关闭」必须定位到右上角 (0.924, 0.060) —— 
    这一下要是点到视频上，就白退出了。"""
    import os
    from PIL import Image
    p = "shots/_real_cta.png"
    if not os.path.exists(p):
        print("[SKIP] 关闭按钮定位：缺 shots/_real_cta.png")
        return True
    im = Image.open(p).convert("RGB")
    det = Detector()
    xy, score = det.find_close(im)
    w, h = im.size
    fx, fy = xy[0] / w, xy[1] / h
    ok = score >= det.t_close.th and fx > 0.90 and fy < 0.10
    print(f"[{'PASS' if ok else 'FAIL'}] 落地态关闭按钮定位：{xy} "
          f"归一化 ({fx:.3f},{fy:.3f}) 匹配 {score:.2f}（期望 x>0.90, y<0.10）")
    return ok


if __name__ == "__main__":
    ok = all([run(n, s, e) for n, s, e in tests])
    ok = test_full_loop() and ok
    ok = test_click_confirm() and ok
    ok = test_loading_state() and ok
    ok = test_cta_dismiss() and ok
    ok = test_cta_close_dead() and ok
    ok = test_cta_playing() and ok
    ok = test_load_fail_stop() and ok
    ok = test_pill_classifier() and ok
    ok = test_real_frames() and ok
    ok = test_real_cta_close_btn() and ok
    print("\n全部通过" if ok else "\n有失败项")

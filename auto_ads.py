# -*- coding: utf-8 -*-
"""
亡灵天灾：召唤无尽军团 —— 自动看广告领取

═══ 为什么这么设计（均为本机实测结论）═══
  * 游戏是 SDL 画布 + TapTap CEF 容器；PrintWindow 截出来全黑 -> 只能屏幕取像
  * SDL 窗口无无障碍树、CEF 未开 accessibility、无 DevTools 调试端口 -> 拿不到程序内事件
  * TapADN 的「看完」是 服务端->游戏服务器 的 S2S 回调，本机抓包拿不到语义
  => 只能在「屏幕像素」层做状态机，但必须多重信号交叉，而不是计时器。

「广告是否结束」判据：
  1. 权威（唯一允许触发点「关闭」的判据）：左上角出现「奖励已获得」五个字
     文字模板 ZNCC>=0.55，并且要连续两帧都对上才动手（防单帧误判）
     广告播放时同一位置是「N 秒后可获得奖励」，字更多更宽，得分只有 0.18~0.30
  2. 兜底：中下方青色「立即开玩」+ 文字得分>=0.45（模板万一失效时救一手）
     —— 只影响状态显示，永远不足以触发点「关闭」
     旧版这个兜底只要求 0.30，而广告素材里的青色大字实测能顶到 0.30，
     于是"没看完就点关闭" -> 弹出「暂未获得奖励」-> 卡死在广告层
  3. 卡死：左侧区域像素连续 20s 不变 -> 判卡死
  4. 强退：广告总时长超过 120s -> 强制点关闭退出

「暂未获得奖励」弹窗（提前点关闭的直接后果）：
  卡片正中一行白字 + 青色「继续观看」/「放弃奖励」/「换个广告」，并把背景整体压暗。
  旧版认不出来：压暗后左亮度掉到 ~11 -> 被当成 AD 状态在播放，于是一直干等到超时。
  现在单独识别成 MODAL：点「继续观看」接着播，播完照常收奖励；
  连点两次还弹才点「放弃奖励」退出广告层（宁可少一次奖励，也不把整轮拖死）。

「是不是商店页」：
  1. 橙色「看广告领取」按钮（按色相判定，不认绝对 RGB）
  2. 兜底：认「免广告卡」标题文字 —— 按钮变灰（今日次数用完）时也能确认页面没跑偏，
     此时报 SHOP_EMPTY 并停手，而不是干等 90 秒

「广告没打开」四类失败出口：
  A 点了没反应（画面既不换页也没出现加载提示）-> 换点击方式补点，连续 3 次停手报警
  B 黑屏卡加载 / 播放卡死（20s 无变化）-> 点关闭 + 重试
  C 广告中途弹回商店 -> 计失败并重试
  D 完全不认识的界面（40s）-> 存图 + 蜂鸣 + 停手，绝不盲点
  E 冒出「暂未获得奖励」弹窗 -> 不算失败：点「继续观看」接着播（见上）
  F 广告层自己报「广告没加载出来，请稍后再试」-> 点「重试」；连续 3 次停手（见下）

「广告播放中…」加载提示（这轮修复的重点）：
  点完「看广告领取」后，游戏会在商店页顶部弹一个紫色胶囊（转圈 +「广告播放中…」+「取消」），
  背景仍是商店页。视频缓冲常要 10~40 秒，期间画面几乎不动。
  旧版认不出它 -> 判成"还在商店页、按钮没反应" -> 补点/判失败/换点击方式，
  于是出现"第一次点不到，第二次才好"（第二次其实点到了正在加载的那一次）。
  现在单独识别成 AD_LOADING：看到它就当"点击已生效"，安心等视频起播（最多 60s），
  期间不算卡死、不补点、不判失败。

顶部紫色胶囊的三级状态（2026-12-05 加）：
  同一颗亮紫边框胶囊，文案依次是
    「正在加载广告」->「广告播放中…」->「广告没加载出来，请稍后再试」
  前两个右端是淡紫「取消」，第三个变成橙色「重试」+ 右侧灰「×」。
  怎么认：文字模板在窄窗口下 ZNCC 只有 0.73~0.87，飘得厉害，所以不用模板，
  改**基准差法** —— 商店页本身完全静止（帧间差 0.00~0.05），点之前先记下
  顶部那条窄带（0.24~0.76W, 0~0.135H），之后每帧跟它比：
    * 平均差 < 0.8            -> 什么都没弹（还是干净的商店页）
    * >= 0.8 且新增橙像素 < 0.8% -> AD_LOADING（加载中 / 播放中）
    * >= 0.8 且新增橙像素 >= 0.8% -> AD_FAIL（那是「重试」按钮）
  "新增"是关键：`orange_mask(当前) & ~orange_mask(基准)` 把商店页本来就有的
  金色标题、橙色分割线全扣掉，实测失败帧新增橙 2.6%、加载帧 0%。
  AD_LOADING 出现即视为"点击已生效"，不再补点；
  AD_FAIL 走下面的重试/停手逻辑。

「广告没加载出来，请稍后再试」（2026-12-05 加）：
  看到这颗橙色「重试」胶囊就点它再来一次，间隔 1.2s，点完最多等 5s 看它消失。
  连续 3 次（LOAD_FAIL_MAX）还是这句 -> 判定是网络断了/游戏卡住了，**强制停脚本**
  并提示「请重启游戏或检查网络连接后再运行脚本」+ 存图 + 蜂鸣 4 声。
  不这么做的话，它会一直"点了重试->又失败"地空转，把今日次数白耗掉。

「立即开玩」落地态（2026-12-05 加）：
  看广告时不小心点到广告视频就会弹出来 —— 竖版视频被挤到中间、**变成一张静态
  商店截图**、中间浮一颗青色药丸「立即开玩 >」，右侧是 TapTap 卡片 + 大青色
  按钮「立即开玩（跳转后，广告继续计时）」。注意它**不会**直接跳进广告游戏，
  只是问你要不要玩；这时视频**暂停**、倒计时卡住。
  怎么认：有一段广告是竖版视频居中、两侧黑边；另一段视频是**铺满全屏**的
  （左侧一点都不黑，left_mean 12.3）。所以判据只看右侧：在 x 0.58~1.00 /
  y 0.50~1.00 里按行带找"又宽又扁的青色实心块"（宽>=0.18W、高 0.04~0.12H、
  填充率>=0.85、右边缘>=0.88W），占比 >= CTA_TEAL_MIN(0.03) 就算落地态。
  这次广告素材里的散落青色、正常播放、商店页、奖励页都 <= 0.016，分得开。
  怎么退：**先看广告还在不在推进**（2026-12-05 15:20 首次发现，15:42 修阈值，
        16:40 加上倒计时信号）。
        · 画面有动静 = 视频其实在接着播（TapTap 卡片只是还挂着）-> **绝不点关闭**
          （点了就是每隔几秒把广告打断一次，实测打转 8 轮才播完）。
          注意这一款广告动得极轻：相邻两帧整帧差只有 0.72（视频主区 1.06、
          倒计时区 0.63），而真冻住是 0.005~0.043。所以阈值用 CTA_MOVE_DIFF
          = 0.15，并且不做"单帧判定"，改成**冻结计时窗口**：连续
          CTA_FROZEN_SEC(8s) 一帧变化都没有才算真冻住。
        · **静态素材**（第四轮实测）：整段广告就是一张不动的图，整帧差 0.00x，
          跟真冻住一模一样 —— 但左上角「N 秒后可获得奖励」的秒数在跳，说明
          时间在走、奖励到点自然会来。所以倒计时那一块有变化也算"活着"
          （见 PlayWatch），只有画面和秒数**都不动**才点关闭。
          旧版只看画面，8 秒就判"冻住"点了关闭，白弹一次「暂未获得奖励」、
          白点一次「继续观看」，白等一轮。
        · 真冻住 = 视频真暂停了 -> 点右上角「关闭」。没看完就关，游戏会弹
          「暂未获得奖励」，点「继续观看」就接着播 —— 这条路径就是 rescue_modal。
  误触点可能落在视频里任何位置，青色药丸（「立即开玩>」）也就跟着乱跑，所以
  "去点药丸旁边的视频空白"这招不可靠；而「关闭」位置固定，走弹窗后路最稳。
  连点 CTA_CLOSE_TRIES 次关闭都退不掉就继续等，让硬超时兜底 —— 绝不点
  「放弃奖励」、也绝不点右侧 TapTap 卡片（那个真的会跳走）。
  注意静态视频（画面本来就不动）不会有这个效果，只有动态视频才会 ——
  所以判据里必须带上"右侧青色卡片"，不能只看"画面静"。
  ※ 落地态也可能**没人点视频就自己出现**（广告层自己弹的，15:42:30 实测），
    所以它不一定意味着"我们误点了一下"，别去追查是谁点的。

安全：
  * 点击前二次校验目标必须是橙色按钮（按色相比例判定，不认绝对 RGB），
    防止误点同一行的绿色「购买」白花 90 罪证
  * F8 / ESC 随时停止

窗口位置与大小：
  * 移动窗口：无影响，坐标每帧按客户区实时换算（ClientToScreen + GetClientRect）
  * 缩放窗口：无影响，所有判据都用比例或现场找图；实测 816x459 ~ 2560x1080 全部正常
  * 非 16:9 加黑边：正常（奖励页判据已前置到广告判据之前）
  * 移动窗口时脚本会自动跟上，日志会记录「窗口尺寸变了」
  * 竖长窗口（高>宽）不支持；宽度建议 >= 1000，启动时会自检并提示

后台模式（--bg）：
  * 截图走 WGC（Windows Graphics Capture），向 DWM 直接要窗口内容，
    所以窗口被别的窗口完全盖住时仍能拿到真实画面（已实测像素级一致）
  * 实测被遮挡时广告视频照常播放、倒计时照常走（Chromium 的遮挡节流未生效）
  * 点击默认用 silent（静默点击）：真实鼠标点击，但先给窗口临时加
    WS_EX_NOACTIVATE，让它「被点也不变成前台窗口」。实测点得动，而且
    多数时候前台窗口 ID 前后完全一致。
    （实测这个游戏完全无视 PostMessage：返回成功但画面一动不动，所以
      "投递消息"那条路走不通，只能真实点击。）
    只用 silent 还不够时按 auto -> top2 -> silent -> flash 逐级降级，
    flash 是最后手段：短暂置前并会抢一下焦点。
  * **用户避让（2026-12-03 加）**：真实鼠标事件是全局的（SendInput 没有
    "只发给某个窗口"的版本），WS_EX_NOACTIVATE 只能挡"系统因这一下而激活
    窗口"，挡不住 SDL / Chromium 在鼠标按下时自己调 SetFocus/SetForegroundWindow。
    所以加了三条：
      1) 点之前先看键鼠是否闲置（GetLastInputInfo）。你 1.2s 内动过键鼠就
         等你闲下来再点（最多等 20s），按下前再确认一次；
      2) 点完只在"前台确实被游戏抢走"时才还原，并且用 AttachThreadInput
         把**焦点控件**也还回去 —— 旧代码是无条件 SetForegroundWindow(fg0)，
         你要是这期间自己切了窗口，会被硬拽回去，正在打的字当场作废；
      3) 遮挡点击点的是脚本自己的控制台窗口时，把它沉到最底层再点
         （以前直接放弃那一下，日志里「被 ConsoleWindowClass 挡着」就是它）。
    关掉避让：--no-avoid；调阈值：--user-idle / --user-wait。
  * **别每轮点两下（2026-12-05 修）**：以前每轮开头主循环先 self.click 一下，
    click_ad_and_confirm 里面又点一次 —— 等于连点两下。第一下把广告拉起来，
    第二下（被避让闸门推后 1.5s）正好落在**已经打开的广告页面上**，压在广告
    视频里：视频可点 -> 弹出「立即开玩>」，游戏还会判「没看完就关了」->
    「暂未获得奖励」弹窗。日志里每轮开头那句「你 0.1s 前刚动过键鼠」也是
    同一个根因：**SendInput 注入的鼠标事件同样会刷新 GetLastInputInfo**，
    脚本把自己的点击当成"用户刚动过鼠标"，白等 1.2s、把第二下推得更晚。
    现在 input_idle() 会把自己注入的那一下摘掉；每轮只点一次；补点前先用
    新帧确认还停在商店页（否则直接当"第一下已生效"）。
  * 最小化不支持（窗口不渲染，WGC 也拿不到帧）
  * 想彻底"零打扰"只有两条路：注入游戏进程（大漠 dx 模式那种，要写
    DLL 进游戏，风险高）或把游戏放进独立桌面/会话（WGC 抓不到别的桌面）。
    当前方案是用户级 API 里最干净的做法。
"""
import os
import io
import time
import base64
import ctypes
import ctypes.wintypes as wt
import argparse
import threading

try:
    import numpy as np
    from PIL import Image, ImageGrab
except ModuleNotFoundError as e:                    # 依赖没装：给人话，别甩堆栈
    import sys as _sys
    _sys.stderr.write(
        f"\n[缺少依赖] 找不到 {e.name}\n"
        f"  最省事：直接双击 run_bg_ads.bat —— 它会自动用项目内的 .venv 并把依赖装好。\n"
        f"  手动装：.venv\\Scripts\\python.exe -m pip install -r requirements.txt\n"
        f"  注意：别用 WorkBuddy 自带的 python 跑（它随软件升级会整个换掉，装的包全没了）。\n\n")
    raise SystemExit(2)

# 后台截图（WGC）。没装 windows-capture 时不影响前台模式。
try:
    from gcap import WgcCapture
except Exception:                                   # noqa: BLE001
    WgcCapture = None

# ============================ 参数 ============================
# 「看广告领取」按钮：按"色相比例"判定，不写死 RGB。
# 实测同一条按钮在不同截取路径下填充色是 (204,136,36) 和 (236,164,52)，
# 亮度差一大截，但色相都是 ~36°（(G-B)/(R-B) ≈ 0.60）。
# 所以只有用比例判据，才能同时扛住窗口缩放和色彩配置差异。
BTN_HUE_LO, BTN_HUE_HI = 0.40, 0.85   # (G-B)/(R-B) 的取值范围（橙=0.5~0.75）
BTN_SAT_MIN = 0.42                    # 饱和度过低的（白字/灰底）排除
BTN_VAL_MIN = 110
AD_DARK_MEAN = 18.0               # 广告态：左侧条带平均亮度上限
CLOSE_REL = (0.905, 0.0575)       # 兜底：右上角「关闭」胶囊中心（比例）
CLOSE_ROI = (0.80, 0.02, 0.985, 0.13)  # 关闭按钮搜索区 (x0,y0,x1,y1) 比例

GW_CHILD, GW_HWNDNEXT = 5, 2      # 枚举子窗口 / 同级下一个

# ---- 「暂未获得奖励」弹窗（广告没看完就点了关闭才会出现）----
# 实测 2040x1080：标题中心 (1022,576)，青色「继续观看」中心 (1022,684)，
# 「放弃奖励」中心 (918,766)。后两个都由标题位置实时推算，所以窗口缩放也不怕。
MODAL_BTN_DY = 0.100              # 「继续观看」中心 = 标题中心 下移 0.100*H
MODAL_GIVEUP_DX = -0.051          # 「放弃奖励」中心 = 标题中心 (-0.051*W, +0.176*H)
MODAL_GIVEUP_DY = 0.176
MODAL_MAX_RESUME = 2              # 「继续观看」最多点几次，之后改点「放弃奖励」
TEAL_RS_MIN = 0.45                # 青色兜底要求的最低文字得分（广告素材实测最高 0.30）
REWARD_CONFIRM = 2                # 「奖励已获得」要连续认到几帧才允许点关闭

# ---- 文字模板：直接从 2040x1080 的真实截图裁下字形，base64 内嵌（不会丢文件）----
# 「奖励已获得」：广告播放时这个位置是「N 秒后可获得奖励」，字更多更宽，
#   归一化互相关（ZNCC）只有 0.18；真正播完才变成这 5 个字（实测 1.00 / 0.76）。
#   这是判断"广告是否看完"的权威依据，与下面那个「立即开玩」按钮无关。
# 「免广告卡」：商店页那个固定不变的商品栏标题，用来确认"确实在商店页"，
#   即使免广告按钮变成灰色（今日次数用完）也认得出来。
_TPL_REWARD_B64 = (
    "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"
)

_TPL_CARD_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAJIAAAApCAAAAAD7HS/kAAADrElEQVR42u1YvW/TQBT/PX8kaQjEqEJVUaumUNoFtUsXhFTUPwABlUAgMSCBkF"
    "hBDCywVN06MHUBwd8AO6gRAwND3S2oKJQiENAKh9Kmju07hiS2z7Edp4SPSn2T73fvzk/v+x6N4X8jCfsitSfF/ap9tEFKpj/hwVUTUDEsYOy9"
    "DahUAACULUCVhmKu+PHNIZK1w3vJcHZB1x9Z1aQHzUVdtywRc3K6/sqq1ReWri9aZtwV1Yv60s3WP3qGs9IAuFXy9khFgQTusgXuW3K43KRQf4"
    "ZxEfR9U9DIAGoAwGt7x735etXJAZPLwuapbSYLgKULSz/39TdmBgAO+kDN9z3RsUibdsgm5zwAxF21/gX5XSjFLHm2H1A9kVj6LnKGwKqF38Ar"
    "4bjdbcMx5TJWpiKt4qPKVChMqbSpwxgXLjCm/KESSrdued/ny7arpbIVpfJ3YbESURbfAiCMNpelON4I4mIS+H3agAHq8Ex125fW6qcVL5BGWk"
    "z1urNYmQbASyLmW0opeaDlzNMFb19NKwm1xBNKpFrxrJyFwulCqHsboDyczaYr5lFpXp5PbglrMYjki4JdZyh5xKXPIF9EeaaB9b7E2WZCKGrJ"
    "/aKFlQTEAVZrYJF5CYCUwqCkAMAQTAMAaBQAqlsAUEgHXKEbxNo4AXeoqxGnTsT7EqmS+UJAMsC1SwJyoeJIgkiNcOkFgPcdizQM9qEWJRWlMQ"
    "S87Q3iPT0iW5fzEsB2tRXZL2G46In63I24TiRyDjyL3DsTYtsr97CwINpWlZsiSQTIvvjIB5SZVElafHYTK9NaXSlkS7J0JBumpX9FDJz5ldcQ"
    "Sf7pqnQZG9MoahhvU8MjaPN0CBiX3Zzb53B/0TwQFEk6FlKU6lX8c5XKGakP7NNOQju2VP/47JbVoPJ1g/ozSQ23Yzda9BrDX35aRpH9GJU7Eu"
    "BknwAzYEqXXxDy3Cyfn3d794BIO5/rDzPyRyqbxAbjAKMRYAWDA9RlkQr1tMy/fqejaouWOIAVGHENSvYPhh61ask8+RCYgpLd+rtpIPNgls/N"
    "4+qa5Wpp1WyoYVADCMcbIVISphJ0KGna7Lh96HP4WkZrqkdJWH9Y4uZyF0RKS8S5/eDSuJcZi8GW0RhPkjZzxRCwfaXsucFJVlXPl5rJNUfqcD"
    "Md+hMuEdcAohNtxjAU7CRjK2UKAFEKANAfPabg3XgY/KYZx/wzGqkxhXP93e0HWduZWmMKF9XChQxzIqZwtD/R3Zsi/QLPSSPbTfHn5AAAAABJ"
    "RU5ErkJggg=="
)

_TPL_CLOSE_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAEIAAAAlCAAAAADTzmDWAAADIklEQVR42q1Wb0hTURT/vb03h9vQpcYYU0QxCIlyjkAx09USrTAI"
    "w4xIECQlFUyzEaYREShDJWdJlB8KalBZWkilfrBAU7OWSH8whLbMXAYZucj5fH14+/Pec3Mbdb68c+6593fP+Z1z77tEEoIQRmAT"
    "3HEqGATPEp8SHMS60KIQFjCMzwyp0PZkBGkRTMiJEP+dC4AQcBEbwTG2co3MLf5RuBC77/dqvHBtQwap2zjSYdIEVVRNhMJUNeEy"
    "auKg9XiiKbWpagKndPzFjy8BABnlHRmVb5Pr31sBADkVpLXkh9szFp4qT3/ztTAtmidf+oVR0E0oVrTUDgGQGcR/OuxeV2tYsbq5"
    "aMTJpSAjykdF6CZl3ug4APJiHNPVzffkDCyYzQDiU34NAoC0T8jF3goAwGziXQCiBDj0ene6OW1E4WSNZpydmHX286BvOmM28amS"
    "sfaU214ZD1iR6R63pkxbHXR4iAzcXR6IkRG3dixttXNS2ISkTuZSE0AeAPDNEmKDM5J6tcdQGQFYiteH8HGaln6zXzIM9DKApQDH"
    "bM3FQDj2sYrkpgZzOgCQCiDCqjd6pishKnN4O8Jk42CSzRp/dFJ5am7j7fHqK7dsHE91LvNyu5+KuFMFEA42WxcEzZldXiKyPPMD"
    "4U4VQPwDORYLbL4oKq8Uvz2Ru959wcpxObMSZfBRIrK2UmwttSMghDYPM0+hO7SmRJSxVGwtsq8tvBBCclq+esc4L67TChzqe/tF"
    "0xwEb+EFEJLLGliu21qcis5MnuPgw2Rm7LDdV/vxIVTXdsJaCXR3rSqulHE9iTK6t/QnAKiEUfC6M7sxFrO1dgCtynzJyewLU95r"
    "K+LdbXaXHXD6vX5VDbtEmK6bAgDaMF8i1pqfnF90RU03ADjaCJoEPvqpSIKxXy+iewpcG9PG2gVI8kfNRZyo550ggQ/nAADJG5jv"
    "3CgyDJsBzDS+8IL3vT6jk5Da1Jh2z1B/MlKkw8h6JLKDiqOWh7kQn2TA/I2rvADnKhPr08nOdh79FgCviMhIAMzAczbJJIQqDBGo"
    "wYP7u3PeGtS/vG9Y+QvY5eWQvbFyzAAAAABJRU5ErkJggg=="
)

# 「暂未获得奖励」：提前点关闭才会弹出来的二次确认弹窗。
#   卡片正中那行白字，字比「奖励已获得」更大更粗；实测弹窗帧 1.00、
#   其余真实帧最高 0.26，是区分「它」和「奖励页」唯一可靠的信号。
_TPL_MODAL_B64 = (
    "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"
)

# 「广告播放中…」加载提示（商店页顶部居中的紫色胶囊，带转圈和「取消」）。
# 关键：它是浮在商店页**上面**的，背景还是商店页 —— 所以不单独认出来，
# 就会被判成"还在商店页、按钮没反应"，然后去补点/判失败。
# 实测：有提示的帧 1.00，其余真实帧最高 0.18。
_TPL_LOADING_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAJwAAAAlCAAAAACSFt8sAAAFB0lEQVR42s2YT28bVRTFf/fNTBJTiu0ZEquyWFRqIRYVapEKiBSp"
    "EkhsaBZUqtgh2LBoWbCgbNiVDe0CvgAF8QEqxJYN0FIVsaBCjZyIVRFRGyf2OEmbpp7xXBYz/hePE9dqGp5kPc9745nzzjv33Pss"
    "BUTYm6ZqZ+BBCJjUG2zQvQIHGoKxIUyftjM82CtoQvQAMuOwPgCcDVHfr3aLS0XTJ9IhmPRn7JrKhl9GrLlM30wj2jUZ9r/MYiAE"
    "G+wtDC+R67qsR3kBqJHvRdw7EK4B4AL1yG0t38ftD0DuUDD9o70tYGAMP7Hd2751MN+Jn/vQu80UDoCzn3p0K3941SGgQqnq0Kan"
    "xiLHKnnZaABE4cwVAIqYaC5X0CkB9d1Fin3c3eE2R/2CGQ5cEsdhsuhHXHWUQpWLMkC164RAM2KgfyTNJMyZhIl2q8TdjdNOQ5W/"
    "k9Fya7qIqwHQaNxrfn4mxvVniUgEiHjFzFOqOmQBGtQATC7uEzUFm3clZiMvO2xrNLq4on35JAqrKIID+I/PpQ/F9NZZ5NV6zzIk"
    "XDV3KVVj21lmuppMO+D9BcDJMtH5T7/5bPby9dnSVX8au2sDjiwVbrW++y/IUur7j1W24c6G/QD3gNWa6TFgM6RXdq4esz3KoU4M"
    "lWoHbJqb7TeIyhgVzRnwWWS65lmd/aTMzMqFt+Cpic2NsafDNSurPi+R42r+RQTlintm2UQocw9f1hUqnPAFUOaYqbe+Hak8aw1h"
    "JSDYNphuwhaB1ZYn6lprOC9VoF7NuAATE2C7IC7KsioVBMWdNEsSk1tBBFaqkpBdrZph3LBVr0Rp3qkUElMIgRx2i9RIHAD54utA"
    "P/zgylcnL9z8+OD3q+8AjoJojk39KXv/lPUzG5BECuKaeK3IAYv7651k0zLP3t4mLplSI9bv9hdudMs4EUOzoSvUy4fZKEOzzDii"
    "oNwHzje8yxRBiD8IxuraI2uoDDFqCvsu+OSfc29fP33XGJB/3534kfdQYAYblZuh9EaMtvdGiaL2VGyxxUREnd5NSbk9Tl+kkVYk"
    "OgTAccbDg69d+1VUgXtXvddpYoAfADi6ZkEI0s4WutaW74oQBsPn1gEtb3QrtBoqHuBrxh1nwjO6H8dDciTg5oHphBnreVloxNVr"
    "LNoQyDImNJu9ZYizpd8RnIluuH2DxcSETyx9ewrOnQM4Pt9V0b4BLNNUQLO/MIUj2iPa3x+tKtERTwHD3WVJuL14Apy+vgOuORjd"
    "odUuDOrNE1CIpqgg5qPg0vsXL8Ls5euz4C20+Fanu7RTskAxVluSCVu5yHHMTsxFethaIBwp++wrwDM4BXoK6Edq7oA+BrcW/ZYv"
    "qG2nrkJksj2ufsxJbMKMIZw9C3B8LuWHwSQr/iRjPW+sASLP2ayb4TSnAGLJjmV3tKM4e4zNw697rA2uPYcBFyighQEHRV3tivg4"
    "/jVoi/3Slz2aC1QSI9DIucWkN88UvsmNCk5xEWSQreTtdk5Fm7kYr9c57HmwD8dLNOciIC6QD5O1etijcWcnKbRUzQy65Y+UpOvN"
    "tXcx8bmF5LJMqYpXBq7x5pQ9tj5FBfwjo3C3K0fDVP2NWKYbaqhkJfWPknoUbn2ug6s+AQ552dhsRj1TAHn8OP1I1gJqBGJ3MVdD"
    "rQNm6GgFwezdP2HbM/eEW0TG3u7cKnHFrDb/16ZDlEy71wbaQ7MRKyyzh+B2fLX9H2WL3e75zS1tAAAAAElFTkSuQmCC"
)

TEMPLATES = {
    "AD_LOADING": {           # 商店页顶部「广告播放中…」+「取消」胶囊
        "b64": _TPL_LOADING_B64,
        "pos": (0.44510, 0.02500),
        "size": (0.07647, 0.03426),
        "rad": 10,
        # 实测：有提示的帧 1.00，其余真实帧最高 0.18
        "th": 0.60,
    },
    "MODAL_TITLE": {          # 弹窗正中「暂未获得奖励」
        "b64": _TPL_MODAL_B64,
        "pos": (0.45343, 0.51667),
        "size": (0.09559, 0.03333),
        "rad": 10,
        # 实测：弹窗帧 1.00；420 张真实帧里其余最高只有 0.26（奖励页/商店页/广告页）
        "th": 0.60,
    },
    "REWARD_TEXT": {          # 左上角「奖励已获得」
        "b64": _TPL_REWARD_B64,
        "pos": (0.06176, 0.04630),
        "size": (0.07206, 0.03148),
        "rad": 8,             # 位置微调半径（像素）
        "th": 0.55,
    },
    "SHOP_CARD": {            # 商店页「免广告卡」标题
        "b64": _TPL_CARD_B64,
        "pos": (0.13627, 0.32222),
        "size": (0.07157, 0.03796),
        "rad": 8,
        "th": 0.55,
    },
    "CLOSE_TEXT": {           # 右上角「关闭」两个字（喇叭图标右侧）
        "b64": _TPL_CLOSE_B64,
        "pos": (0.90784, 0.04352),   # 注意：这里填的是模板「左上角」，不是中心
        "size": (0.03235, 0.03426),
        "rad": 12,
        # 广告播放时这个按钮也在（实测同为 1.00），所以它只用来定位、
        # 不能当判据；商店页没有它（0.40），正好能验证"现在确实在广告层"。
        "th": 0.60,
    },
}

POLL = 0.5
ENTER_AD_TIMEOUT = 9.0       # 点击后观察这么久，用来判断"按钮有没有反应"
ENTER_AD_GRACE = 8.0         # 仍停在商店页时再宽限这么久（实测有 13 秒才起播的）
AD_LOAD_TIMEOUT = 60.0       # 已确认点击生效、视频正在加载时，最多再等这么久
                             # （实测有过点完 44s 才起播的；看到「广告播放中…」
                             #   说明请求已经发出去了，耐心等就是）
AD_STUCK_TIMEOUT = 20.0      # 仅对 AD 状态生效（含"青色兜底认出来的奖励页"）：静止这么久判卡死
AD_HARD_TIMEOUT = 150.0      # 从点击算起的总上限（含视频加载 + 30s 播放）

# ---- 「广告没加载出来，请稍后再试」 ----
LOAD_FAIL_MAX = 3            # 连续这么多次加载失败就停手（提示重启游戏 / 检查网络）
LOAD_FAIL_RETRY_GAP = 1.2    # 点「重试」之前稍等一下，让界面的按钮状态稳定
# 顶部窄带（胶囊提示会出现的地方）：跟"点击前的商店页"比，平均差超过这个
# 就认为浮层出现了（商店页本身是静止的，实测帧间差 0.00~0.05）
PILL_STRIP_DIFF = 0.8
# 新出现的橙色像素占窄带面积超过这个比例 -> 那是「重试」按钮（加载失败）；
# 否则是「取消」+ 转圈（只是还在加载）。实测：失败 ~2.6%，加载中 0%
PILL_RETRY_RATIO = 0.008

# ---- 广告视频被点开后的「立即开玩」落地态 ----
# 那时右侧出现 TapTap 大卡片（一颗巨大的青色「立即开玩」按钮）。
# ※ 2026-12-05 15:29 修正：这一款广告是**视频铺满全屏**的，左侧一点都不黑
#   （left_mean 12.3），卡片贴右下（按钮 y 0.835~0.906）。原来那套
#   `left_mean < 6` + 固定 ROI(y .64~.84) 直接漏判，日志报 cta=0.000。
#   现在改成「右侧按行带找大青色实心块」，两种布局都覆盖（见 cta_ratio）。
# 实测占比：落地态 0.074 / 0.089；商店页 0.002；奖励页 0.016；正常播放 0.000。
CTA_TEAL_MIN = 0.03
# 退出方式（2026-12-05 按实际观察改掉）：**直接点右上角「关闭」**。
# 误触点可能在视频里任何位置，青色药丸「立即开玩>」也就跟着乱跑，去找
# "药丸旁边的空白"不可靠（实测点视频里某些位置反而会再弹一次「立即开玩」）。
# 而「关闭」位置固定，且这条路径游戏自己留了后路：
#   没看完就关闭 -> 弹「暂未获得奖励」-> 点「继续观看」-> 接着播、倒计时照走
# 那个弹窗就是 rescue_modal 一直在处理的（比本功能早就有）。
CTA_CLOSE_TRIES = 5          # 关闭最多点这么多次，还退不掉就先不管它，等硬超时
# ※ 2026-12-05 15:20 实跑发现的大坑：点「关闭」-> 弹「暂未获得奖励」->
#   点「继续观看」之后，状态**仍然是 AD_CTA**（TapTap 那张卡片还挂着），但
#   视频其实**已经在接着播了**。原来的逻辑看到 AD_CTA 就再去点关闭，等于
#   把正在播的广告每隔 6 秒打断一次，一路「关->继续观看->又是 AD_CTA」原地
#   打转 8 轮才播完（日志 15:20:18~15:21:11），白白多花 40 秒、多点 12 下。
#   修法：进 AD_CTA 先看**画面动没动**。
# ※ 2026-12-05 15:42 又踩一次，这次是阈值错了：这一款广告的落地态里视频
#   动得极轻 —— 实测相邻两帧整帧差只有 **0.72**（视频主区 1.06、倒计时区
#   0.63），而旧阈值正好是 0.6，于是"在播"和"静止"来回翻：判一次静止就点
#   一次关闭，15:42:38~15:43:08 白打了 4 次、白弹 4 次「暂未获得奖励」。
#   真冻住的帧差是 0.005~0.043，跟 0.5 差一个数量级。
#   现在不再用"单帧阈值 + 连续几帧"，改成**冻结计时窗口**：
#   只要 CTA_FROZEN_SEC 秒内有过一次变化（> CTA_MOVE_DIFF）就当"还活着"，
#   一次变化都没有才认定真冻住、才去点关闭。
# ※ 2026-12-05 16:40 再补一刀：静态素材的整帧差也是 0.00x，光看画面分不开
#   "静态广告" 和 "真冻住"。但静态广告的秒数在跳（左上角「N 秒后可获得奖励」），
#   所以把"倒计时那一块有变化"也算活着（PlayWatch）。两个都不动才算冻住。
CTA_MOVE_DIFF = 0.15         # 超过它 = 这一帧有变化（真静止实测 0.005~0.043）
CTA_FROZEN_SEC = 8.0         # 连续这么久一点变化都没 -> 认定冻住，才点关闭
CTA_CLOSE_WAIT = 2.4         # 点完关闭等这么久，看落到的下一个状态
REWARD_LEAVE_TIMEOUT = 9.0
MAX_CONSEC_FAIL = 3
UNKNOWN_STUCK = 40.0
SHOP_WAIT = 90.0

# watch_ad 的返回值 -> 给用户看的说法（日志里不再直接甩英文枚举）
AD_RESULT_DESC = {
    "SHOP_BACK": "广告中途退回了商店页",
    "TIMEOUT": "广告超时还没结束",
    "GAVE_UP": "弹窗反复出现，看不下去了",
    "UNKNOWN": "卡在了认不出的界面",
    "LOAD_FAIL": "广告没加载出来",
}

# 点击后"这一下到底有没有按到"的确认参数。
# 商店页是完全静止的（实测帧间差 0.00），但**广告请求+加载本来就要 3~8 秒**
# 画面才有反应（实测有 44s 才起播的），所以确认窗口不能太短，
# 否则会把"正在加载"误判成"没点到"，然后在几秒内连点好几次。
CLICK_CONFIRM_SEC = 4.0      # 每一下点击后观察这么久
# 商店页点一下按钮，画面会有约 1.0 的 hover/按下反馈（按钮变亮），
# 但**广告并不会因此起播**。所以阈值必须高于这个"假变化"：
# 真实的换页/广告层拉起是 18~25，按钮反馈只有 ~1。
CLICK_NO_RESP_DIFF = 5.0
CLICK_TRIES = 2              # 第 2 次会自动换一种点击方式（silent -> flash）
CAP_STALL_SEC = 4.0          # WGC 多久没出新帧就判"抓帧冻结"并重建捕获

# ---- 用户避让（本轮新增，解决"后台跑着但我打字被打断"）----
# 真实鼠标事件是**全局**的：SendInput 没有"只发给某个窗口"的版本，
# 系统输入队列就一条，谁的窗口在光标下面谁收（MSDN / GitHub 上那些
# 注入工具都写明这一点）。WS_EX_NOACTIVATE 只能挡住"系统因为这一下
# 而激活窗口"，挡不住程序自己在按下鼠标时调 SetFocus/SetForegroundWindow
# —— SDL、Chromium(CEF) 恰好都会这么干。
# 所以真正可靠的办法不是"点了不抢焦点"，而是**别在你正用电脑的时候点**。
AVOID_USER = True            # False = 不管用户在不在都照点（--no-avoid）
USER_IDLE_SEC = 1.2          # 键鼠静止这么久才算"你在闲着"
USER_WAIT_MAX = 20.0         # 最多等你闲下来这么久；超时仍然点（并记日志）

VK_F8, VK_ESC = 0x77, 0x1B
u32 = ctypes.WinDLL("user32", use_last_error=True)

# 让窗口「被点击也不变前台」的扩展样式（见 GameWindow._silent_click）
GWL_EXSTYLE = -20
WS_EX_NOACTIVATE = 0x08000000

# ---- 关键 API 原型 ----
# 64 位下必须声明 HWND 参数：否则 SetWindowPos 的第 2 个参数（HWND_TOPMOST=-1）
# 会按 32 位 int 传进去，被零扩展成 0x00000000FFFFFFFF（不是合法的 -1 句柄），
# 于是「置顶」这个调用一直静默失败 —— activate() 因为后面还有
# SetForegroundWindow 兜底所以看不出问题，而只靠它的路径就彻底失效。
u32.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int,
                             ctypes.c_int, ctypes.c_int, ctypes.c_uint]
u32.SetWindowPos.restype = wt.BOOL
u32.GetForegroundWindow.restype = wt.HWND
u32.SetForegroundWindow.argtypes = [wt.HWND]
u32.SetForegroundWindow.restype = wt.BOOL
u32.BringWindowToTop.argtypes = [wt.HWND]
u32.BringWindowToTop.restype = wt.BOOL
u32.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
u32.PostMessageW.restype = wt.BOOL
u32.IsWindow.argtypes = [wt.HWND]
u32.IsWindow.restype = wt.BOOL
u32.IsIconic.argtypes = [wt.HWND]
u32.IsWindowVisible.argtypes = [wt.HWND]
u32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
u32.GetWindow.argtypes = [wt.HWND, wt.UINT]
u32.GetWindow.restype = wt.HWND
u32.GetParent.argtypes = [wt.HWND]
u32.GetParent.restype = wt.HWND
u32.IsChild.argtypes = [wt.HWND, wt.HWND]
u32.IsChild.restype = wt.BOOL
u32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
u32.SetCursorPos.restype = wt.BOOL
u32.GetCursorPos.argtypes = [ctypes.POINTER(wt.POINT)]
u32.GetCursorPos.restype = wt.BOOL
u32.WindowFromPoint.argtypes = [wt.POINT]
u32.WindowFromPoint.restype = wt.HWND
u32.GetWindowLongW.argtypes = [wt.HWND, ctypes.c_int]
u32.GetWindowLongW.restype = ctypes.c_long
u32.SetWindowLongW.argtypes = [wt.HWND, ctypes.c_int, ctypes.c_long]
u32.SetWindowLongW.restype = ctypes.c_long
u32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
u32.GetWindowThreadProcessId.restype = wt.DWORD
u32.AttachThreadInput.argtypes = [wt.DWORD, wt.DWORD, wt.BOOL]
u32.AttachThreadInput.restype = wt.BOOL
u32.SetFocus.argtypes = [wt.HWND]
u32.SetFocus.restype = wt.HWND
u32.GetLastInputInfo.argtypes = [ctypes.c_void_p]
u32.GetLastInputInfo.restype = wt.BOOL
k32 = ctypes.WinDLL("kernel32", use_last_error=True)
k32.GetTickCount.restype = wt.DWORD
k32.GetCurrentThreadId.restype = wt.DWORD
k32.GetConsoleWindow.restype = wt.HWND

# HWND 的兄弟常量（-1/-2 必须按 HWND 传，见上面的注释）
HWND_BOTTOM, HWND_NOTOPMOST, HWND_TOP, HWND_TOPMOST = 1, -2, 0, -1
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x0001, 0x0002, 0x0010


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.UINT), ("dwTime", wt.DWORD)]


class GUITHREADINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("flags", wt.DWORD),
                ("hwndActive", wt.HWND), ("hwndFocus", wt.HWND),
                ("hwndCapture", wt.HWND), ("hwndMenuOwner", wt.HWND),
                ("hwndMoveSize", wt.HWND), ("hwndCaret", wt.HWND),
                ("rcCaret", wt.RECT)]


u32.GetGUIThreadInfo.argtypes = [wt.DWORD, ctypes.POINTER(GUITHREADINFO)]
u32.GetGUIThreadInfo.restype = wt.BOOL


# ---- 把自己注入的鼠标事件从「用户活动」里摘出去 ----
# 实测（2026-12-05）：往系统里注入一个 dx=dy=0 的鼠标移动，GetLastInputInfo
# 立刻从 60s 跳回 0.05s —— **SendInput 注入的事件也算"最后输入"**。
# 后果有两层：
#   1) 每轮点完，脚本立刻"看见"自己刚动过鼠标，避让闸门白等 1.2s
#      （日志里每轮开头那句「你 0.1s 前刚动过键鼠」就是这么来的）；
#   2) 这一等会把"补点"推到 1.5 秒之后，那时广告页面已经打开了 ——
#      鼠标停在「看广告领取」那个坐标上，正好落在广告视频里（视频可点，
#      会弹出「立即开玩」），游戏还会判「没看完就关了」→「暂未获得奖励」。
# 修法：注入前记下当时的**真实**空闲秒数，注入后照那个值继续往下算。
_INJ_T0 = 0                  # 本次注入开始（GetTickCount 毫秒）
_INJ_T1 = 0                  # 本次注入结束
_INJ_IDLE0 = 0.0             # 注入前的真实空闲秒数
_INJ_SLACK_MS = 80           # 允许的误差（SendInput 前后各留一点）


def _tick():
    return k32.GetTickCount() & 0xFFFFFFFF


def _raw_idle():
    """(原始空闲秒数, 最后一次输入发生的 tick)。"""
    li = LASTINPUTINFO()
    li.cbSize = ctypes.sizeof(li)
    if not u32.GetLastInputInfo(ctypes.byref(li)):
        return 999.0, 0
    lt = li.dwTime & 0xFFFFFFFF
    d = (_tick() - lt) & 0xFFFFFFFF
    if d > 0x7FFFFFFF:            # 计数刚绕回（49.7 天一次），当作刚动过
        return 0.0, lt
    return d / 1000.0, lt


def input_idle():
    """整机键鼠闲置了多少秒（GetLastInputInfo，全系统共享的那一份）。

    用来回答一个问题：**现在能不能安全地注入真实鼠标事件**。
    用户正在打字时点一下，轻则输入法候选被打断、正在输入的拼音作废，
    重则焦点被抢走、后面几个字全落到游戏里。所以「闲着才点」。

    注意：脚本自己注入的点击会刷新这个计数，必须先摘掉（见上面的注释），
    否则"没人动鼠标"时也会报「你 0.1s 前刚动过键鼠」。
    """
    idle, lt = _raw_idle()
    if _INJ_T1:
        span = (((_INJ_T1 - _INJ_T0) & 0xFFFFFFFF) + _INJ_SLACK_MS)
        if ((lt - _INJ_T0) & 0xFFFFFFFF) <= span:
            # 最后一次输入就是脚本自己注入的那一下 -> 接着注入前的空闲值算
            return _INJ_IDLE0 + (((_tick() - _INJ_T0) & 0xFFFFFFFF) / 1000.0)
    return idle


def _inject_begin():
    global _INJ_T0, _INJ_IDLE0
    _INJ_IDLE0 = input_idle()        # 已经排除掉上一次注入的影响
    _INJ_T0 = _tick()


def _inject_end():
    global _INJ_T1
    _INJ_T1 = _tick()


def gui_focus(fg=None):
    """前台窗口及其所在线程的**键盘焦点控件**。

    前台窗口 != 焦点控件：你在浏览器里打字时，前台是浏览器窗口，
    焦点是里面的输入框。要还焦点就还到这个控件上，输入法的
    候选框（那个跟着光标走的浮窗）才会跟着回来。
    """
    fg = fg if fg is not None else u32.GetForegroundWindow()
    if not fg:
        return 0, 0
    tid = u32.GetWindowThreadProcessId(fg, None)
    gi = GUITHREADINFO()
    gi.cbSize = ctypes.sizeof(gi)
    if tid and u32.GetGUIThreadInfo(tid, ctypes.byref(gi)):
        return (gi.hwndActive or fg), gi.hwndFocus
    return fg, 0
# =============================================================


def set_dpi_aware():
    try:
        u32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            u32.SetProcessDPIAware()


set_dpi_aware()

# ---------------- 控制台：能框选复制，但不会把输出卡死 ----------------
# 为什么要有这一套：脚本用鼠标真实点击，万一某一下落到自己的控制台窗口上，
# 「快速编辑」会进入"选择文本"状态，之后**任何 print 都被 conhost 挂起**
# —— 表现就是脚本彻底卡死、日志停在半截。所以以前的版本干脆把快速编辑关掉，
# 但代价是用户既框选不了、滚轮也不能滚（复制只能右键菜单进"标记"模式，
# 而标记模式下滚轮本来就不响应）。现在两头都要：
#   * 开着快速编辑 -> 拖选即复制、滚轮正常；
#   * log() 写控制台前先看是不是在选择中，是就**只写文件、跳过控制台**
#     （主循环不会卡在 print 上）；
#   * 看门狗盯着，选择状态超过 15 秒（多半是误点后没人管）自动发 ESC 取消。
class _COORD(ctypes.Structure):
    _fields_ = [("X", ctypes.c_short), ("Y", ctypes.c_short)]


class _SMALL_RECT(ctypes.Structure):
    _fields_ = [("Left", ctypes.c_short), ("Top", ctypes.c_short),
                ("Right", ctypes.c_short), ("Bottom", ctypes.c_short)]


class _BUFINFO(ctypes.Structure):
    _fields_ = [("dwSize", _COORD), ("dwCursorPosition", _COORD),
                ("wAttributes", wt.WORD), ("srWindow", _SMALL_RECT),
                ("dwMaximumWindowSize", _COORD)]


class _SELECTION_INFO(ctypes.Structure):
    _fields_ = [("dwFlags", wt.DWORD), ("dwSelectionAnchor", _COORD),
                ("srSelection", _SMALL_RECT)]


CONSOLE_SELECTION_IN_PROGRESS = 0x0001


def _console_selection():
    """返回 (是否在选择中, 选区字符数)。拿不到控制台信息时 (False, 0)。

    选区大小用来区分"用户在拖选"和"单击误触"：前者选区很快就是成百上千个
    字符，后者永远只有一两个字 —— 后者不该让窗口卡一分钟不刷新。
    """
    try:
        info = _SELECTION_INFO()
        if not ctypes.windll.kernel32.GetConsoleSelectionInfo(ctypes.byref(info)):
            return False, 0
        if not (info.dwFlags & CONSOLE_SELECTION_IN_PROGRESS):
            return False, 0
        w = abs(info.srSelection.Right - info.srSelection.Left) + 1
        h = abs(info.srSelection.Bottom - info.srSelection.Top) + 1
        return True, w * h
    except Exception:
        return False, 0


def _console_selecting():
    """控制台是不是正处在「选择文本」状态？在的话写控制台会阻塞。"""
    return _console_selection()[0]


def _console_cancel_selection():
    """塞一个 ESC 进控制台输入队列 -> conhost 退出"选择文本"，输出恢复。

    选择状态没有对应的 API 可以取消，只能这么模拟。脚本自己不读 stdin，
    所以塞进去的按键不会被我们吃掉。
    """
    try:
        k32 = ctypes.windll.kernel32
        h = k32.GetStdHandle(-10)

        class KEY_EVENT(ctypes.Structure):
            _fields_ = [("bKeyDown", ctypes.c_int),
                        ("wRepeatCount", wt.WORD),
                        ("wVirtualKeyCode", wt.WORD),
                        ("wVirtualScanCode", wt.WORD),
                        ("UnicodeChar", ctypes.c_wchar),
                        ("dwControlKeyState", wt.DWORD)]

        class _EV(ctypes.Union):
            _fields_ = [("KeyEvent", KEY_EVENT), ("_pad", ctypes.c_byte * 16)]

        class INPUT_RECORD(ctypes.Structure):
            _fields_ = [("EventType", wt.WORD), ("Event", _EV)]

        recs = (INPUT_RECORD * 2)()
        for i, down in enumerate((1, 0)):
            recs[i].EventType = 0x0001          # KEY_EVENT
            recs[i].Event.KeyEvent.bKeyDown = down
            recs[i].Event.KeyEvent.wRepeatCount = 1
            recs[i].Event.KeyEvent.wVirtualKeyCode = 0x1B     # VK_ESCAPE
            recs[i].Event.KeyEvent.wVirtualScanCode = 0x01
            recs[i].Event.KeyEvent.UnicodeChar = "\x1b"
        n = wt.DWORD()
        k32.WriteConsoleInputW(h, recs, 2, ctypes.byref(n))
        return bool(n.value)
    except Exception:
        return False


def _selection_watchdog(limit=60.0, tap=2.5):
    """选择状态自愈。两种：
      * 单击误触（选区只有一两个字）持续 tap 秒 -> 立刻取消，别让窗口干等着不刷新
      * 正常拖选、拖完不管（选区一大片）-> 最多留 limit 秒再取消
    主循环本身不会被卡住（log() 在选择期间不写控制台），这里纯粹是恢复显示。
    """
    since = 0.0
    while True:
        time.sleep(0.5)
        try:
            on, size = _console_selection()
            if not on:
                since = 0.0
                continue
            if since == 0.0:
                since = time.time()
            waited = time.time() - since
            small = size <= 2
            if (small and waited > tap) or waited > limit:
                if _console_cancel_selection():
                    why = "像是误点了一下窗口" if small else "选完一直没处理"
                    log(f"控制台的「选择文本」已经 {waited:.0f}s（{why}），"
                        f"已自动按 ESC 取消，窗口恢复刷新")
                since = 0.0
        except Exception:
            pass


LOG = None
_LOG_FH = None


def log(msg):
    """控制台 + 文件双写。

    带毫秒：排查「日志里出现几十秒空档」时必须看清到底是代码卡住
    还是系统被冻结（休眠/合盖/Modern Standby 恢复后时间会跳）。
    文件句柄常开 + 立即 flush：进程被强杀时日志也不会丢最后几行。
    """
    global _LOG_FH
    stamp = time.strftime("%H:%M:%S") + f".{int(time.time() * 1000) % 1000:03d}"
    line = f"[{stamp}] {msg}"
    try:
        # 选择文本时写控制台会被 conhost 挂起，整个主循环就卡在 print 上了。
        # 这时候只写文件：用户正在挑文字，本来也不想看它滚。
        if not _console_selecting():
            print(line, flush=True)
    except UnicodeEncodeError:
        # 有人把输出重定向到文件时，控制台会用 GBK 编码，
        # 「▶」「✓」这类符号编不进去 —— 换成 ?，别让日志把主流程搞崩。
        try:
            enc = getattr(sys.stdout, "encoding", None) or "gbk"
            print(line.encode(enc, "replace").decode(enc), flush=True)
        except Exception:
            pass
    if LOG:
        try:
            if _LOG_FH is None:
                _LOG_FH = open(LOG, "a", encoding="utf-8")
            _LOG_FH.write(line + "\n")
            _LOG_FH.flush()
        except Exception:
            pass


def beep(n=2):
    for _ in range(n):
        ctypes.windll.kernel32.Beep(880, 200)
        time.sleep(0.1)


def init_console():
    """让这个 cmd 窗口「能框选复制、能滚轮翻页」。

    用户实测反馈：双击 bat 拉起来的窗口，鼠标拖不出选区，滚轮也不动，只能拖
    右边滚动条。原因是 conhost 的**快速编辑模式**是关的 —— 这时想复制只能
    右键菜单 -> 标记，而"标记"模式下滚轮本来就不响应（只能方向键）。两个
    抱怨其实是同一个开关。

    控制台模式是 **per-console** 的，程序里改一次整个窗口立刻生效，不必动
    注册表（改 HKCU\\Console 会把用户所有 cmd 窗口一起改掉，太粗暴）。

    顺带把屏幕缓冲区加到 3000 行：有些机器默认只有窗口那么高，输出一多就
    只剩最后几屏，滚轮也没多少历史可翻。

    开了快速编辑的副作用（点一下窗口会进入"选择"、conhost 暂停输出）由
    `log()` 里的跳过 + `_selection_watchdog` 兜住：选择期间日志照常落盘、
    主循环不会被 print 卡住，60 秒还没结束就自动 ESC 解除。
    所以现在可以放心开着 —— 拖选复制、滚轮翻页都正常。
    """
    if os.name != "nt":
        return
    try:
        k32 = ctypes.windll.kernel32

        class COORD(ctypes.Structure):
            _fields_ = [("X", ctypes.c_short), ("Y", ctypes.c_short)]

        class SMALL_RECT(ctypes.Structure):
            _fields_ = [("Left", ctypes.c_short), ("Top", ctypes.c_short),
                        ("Right", ctypes.c_short), ("Bottom", ctypes.c_short)]

        class BUFINFO(ctypes.Structure):
            _fields_ = [("dwSize", COORD), ("dwCursorPosition", COORD),
                        ("wAttributes", ctypes.c_ushort),
                        ("srWindow", SMALL_RECT),
                        ("dwMaximumWindowSize", COORD)]

        # 1) 快速编辑：鼠标拖选即选中，右键复制、右键/回车粘贴
        h_in = k32.GetStdHandle(-10)              # STD_INPUT_HANDLE
        mode = ctypes.c_uint32()
        if h_in and k32.GetConsoleMode(h_in, ctypes.byref(mode)):
            QUICK_EDIT, EXTENDED = 0x0040, 0x0080
            # 扩展标志必须一起置位，否则单独设 QUICK_EDIT 在很多系统上不生效
            want = mode.value | QUICK_EDIT | EXTENDED
            if want != mode.value:
                k32.SetConsoleMode(h_in, want)

        # 2) 缓冲区加高（只加不减，不动窗口大小）
        h_out = k32.GetStdHandle(-11)             # STD_OUTPUT_HANDLE
        info = BUFINFO()
        if h_out and k32.GetConsoleScreenBufferInfo(h_out, ctypes.byref(info)):
            win_h = info.srWindow.Bottom - info.srWindow.Top + 1
            target = max(3000, win_h)
            if target > info.dwSize.Y:
                k32.SetConsoleScreenBufferSize(
                    h_out, COORD(info.dwSize.X, ctypes.c_short(target)))
        # 3) 看门狗：选择期间 log() 已经不写控制台了，主循环不会被卡住；
        #    这里只是别让窗口一直"不刷新"（用户可能以为脚本死了）。
        #    给足 60 秒，正常人复制文本不会被打断。
        if not getattr(init_console, "_watch", False):
            init_console._watch = True
            threading.Thread(target=_selection_watchdog, daemon=True).start()
    except Exception:
        pass          # 没有控制台（输出被重定向/无窗口）就算了，不影响主流程


# ---------------------------------------------------------------- 日志分级
# 默认只打「你会想知道的事」：每一轮、每次真实动作、每次失败。
# 电机式的细节（状态轮播、焦点归还、落地态误判自愈）默认不打印，
# 加 --verbose 才出 —— 排障时用，正常跑起来一天能少几万行。
VERBOSE = False


def dbg(msg):
    if VERBOSE:
        log(msg)


class _StateLog:
    """状态行限流（全局共用一份，不跟着函数走）。

    以前每个等待循环各留一个 last，一跨函数就重来：一轮结束打一条 SHOP，
    下一轮开始又打一条一模一样的；点完按钮等视频的那一两秒，界面还在
    OTHER / SHOP / AD_CTA 之间抖，抖一下就是一行。现在两道闸：
      * 新状态要连续稳定 STABLE 秒才认 -> 滤掉过渡期的抖动；
      * 只在**状态真的变了**时打一行，同状态一直持续就不再打
        （所以 30 秒的广告只有一条，不是每 8 秒一条）。
    真正重要的事件（奖励已获得、弹窗、加载失败、点了什么）本来就有
    各自的专门日志，不经过这里，所以不会因为限流而漏掉。
    """
    STABLE = 0.9

    def __init__(self):
        self.last, self.last_at = None, 0.0
        self.cand, self.cand_at = None, 0.0

    def assume(self, st):
        """已知当前状态（例如刚从奖励页回来），别把它当新状态再打一遍。"""
        now = time.time()
        self.last, self.last_at = st, now
        self.cand, self.cand_at = st, now

    def note(self, st, r, rwd_th=0.55):
        now = time.time()
        if st != self.cand:
            self.cand, self.cand_at = st, now
            return
        if now - self.cand_at < self.STABLE:
            return
        if st == self.last:
            return
        self.last, self.last_at = st, now
        # 商店页是"正常待着"的状态，本身不含信息量（每轮开头都会经过它）；
        # 真卡在商店页时「[失败A] 画面一直停在商店页」会单独报出来。
        if st in ("SHOP", "SHOP_EMPTY") and not VERBOSE:
            return
        # 位置只在得分过阈值时才有意义，否则是模板在错误位置的凑数结果
        where = ""
        if r.get("rs", 0) >= rwd_th and r.get("rs_xy"):
            where = f" 位置={r['rs_xy']}"
        if r.get("ms", 0) >= 0.30:
            where += f" 弹窗={r['ms']:.2f}"
        log(f"   状态 {st} (亮度={r.get('left_mean', 0):.1f} "
            f"奖励={r.get('rs', 0):.2f}{where})")


STATE_LOG = _StateLog()


class PlayWatch:
    """广告到底还在不在播？两个信号，任一成立就算"在播"。

    为什么要两个（2026-12-05 实测，第四轮翻车就在这里）：
      * 普通视频：画面一直在动，整帧差 1~20 —— 看画面就够了。
      * **静态素材**：整段广告就是一张不动的图，只有左上角「N 秒后可获得奖励」
        的秒数在跳。整帧差只有 0.00x，跟"真卡死"一模一样 —— 只看画面必然
        判成冻住，然后去点关闭，白弹一次「暂未获得奖励」。
      * 真卡死：画面不动，秒数也不跳。这才是该去点关闭的那种。
    所以"画面在动" 或 "倒计时那一块有变化" 都算活着，两个都不动才算冻住。

    倒计时用**变化的像素个数**而不是平均差：秒数只占那一小块的一小部分，
    平均差会被大片黑底稀释。实测（shots/ 里上百张静止帧互相比对）：
    静止时这一块里"变化超过 40 灰阶"的像素是 **0 个**；换一个数字是
    一百多个（一个字符的墨水量约 250 px）。中间隔着两个数量级，
    所以判据取">= TICK_PIX 个像素变了"，不会误报也不会漏报。
    """
    MOVE = CTA_MOVE_DIFF        # 整帧 ::4 平均差（静态实测 0.00~0.043）
    TICK_PIX = 12               # 倒计时块里变化像素个数（静止实测 0）
    TICK_DELTA = 40             # 单像素差多少才算"明显"，躲开 ±1 的抖动

    def __init__(self):
        self.reset()

    def reset(self):
        self._prev = None       # 上一帧整帧（::4 降采样）
        self._prev_cd = None    # 上一帧倒计时块
        self._prev_st = None    # 上一帧的状态（换页那一帧不算"秒数在跳"）
        self._at = 0.0
        self.move = 0.0         # 最近一帧整帧差
        self.tick = 0           # 最近一帧倒计时块里"变了"的像素个数
        self.alive_at = 0.0     # 最近一次"有变化"的时刻
        self.state = ""         # "video" / "static" / ""

    def feed(self, img, now=None, st=None):
        now = time.time() if now is None else now
        try:
            a = np.asarray(img.convert("RGB")).astype(np.int16)
        except Exception:
            return self
        h, w, _ = a.shape
        full = a[::4, ::4]
        cd = a[int(h * .025):int(h * .095),
               int(w * .025):int(w * .215)]
        move, tick = 0.0, 0
        if self._prev is not None and self._prev.shape == full.shape:
            move = float(np.abs(full - self._prev).mean())
        # 只在"上一帧也已经在广告里"时才认倒计时：从商店页切进黑屏那一帧，
        # 整个左上角都变了，会被误当成"秒数在跳"。
        same = st is not None and st == self._prev_st and st in ("AD", "AD_CTA")
        if same and self._prev_cd is not None and self._prev_cd.shape == cd.shape:
            tick = int(np.count_nonzero(
                np.abs(cd - self._prev_cd).max(axis=2) > self.TICK_DELTA))
        self._prev, self._prev_cd, self._prev_st = full, cd, st
        self.move, self.tick = move, tick
        gap = now - self._at
        self._at = now
        if gap > 5.0 or self.alive_at == 0.0:
            # 隔了很久（刚进广告层 / 刚切状态）：这一帧只当基准，
            # 但先算"活着"，别让调用方误判成卡死
            self.alive_at = now
            self.state = ""
            return self
        if move > self.MOVE:
            self.alive_at, self.state = now, "video"
        elif tick >= self.TICK_PIX:
            self.state = "static"
            self.alive_at = now
        return self

    def alive(self, window):
        return (time.time() - self.alive_at) < window

    def describe(self):
        """给日志用的一句话；没有变化信号时返回空串。"""
        if self.move > self.MOVE:
            return f"视频正在播放（画面在动，帧差 {self.move:.2f}）"
        if self.tick >= self.TICK_PIX:
            return "视频正在播放（静态素材：画面不动，倒计时在走）"
        return ""


# 点击方式只在切换时标一次（每轮都挂个「方式=silent」是纯噪声）
_click_mode_last = [None]


def log_click(px, py, mode, need_top=False):
    extra = ""
    if _click_mode_last[0] != mode:
        _click_mode_last[0] = mode
        extra = f"  方式={mode}"
    if need_top:
        extra += " 置顶"
    log(f"  [点击] 真实点击 ({px},{py}){extra}")


def key_down(vk):
    return bool(u32.GetAsyncKeyState(vk) & 0x8000)


def is_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


# 注意：这里原来有个 no_quick_edit()，为了"误点控制台不会挂起进程"而把快速
# 编辑整个关掉了 —— 代价是用户既框选不了也滚不动（复制只能走右键菜单的"标记"，
# 而标记模式下滚轮不响应）。现在改成 init_console() 打开 + log() 跳过 +
# 看门狗兜底，功能和安全都不丢。别再往回加。


# ---------------------------- 窗口 ----------------------------
class FgWatcher:
    """每 5ms 记一次「当前前台窗口」，用来回答一个问题：
    **点那一下到底有没有把游戏顶到前台？**

    事后比较点击前后的 GetForegroundWindow 是看不出来的 —— 就算中途
    闪了一下游戏、又被脚本还原，前后值也完全相等（之前就是被这个
    现象骗了，以为"绝对不抢焦点"）。挂个采样线程才能看到中间那一刻。
    """

    def __init__(self):
        self.events = []          # [(时间, 前台 hwnd)]
        self._dead = False
        self._th = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self._th.start()
        return self

    def stop(self):
        self._dead = True

    def _run(self):
        last = 0
        while not self._dead:
            h = u32.GetForegroundWindow()
            if h != last:
                last = h
                self.events.append((time.time(), h))
                if len(self.events) > 4000:
                    del self.events[:2000]
            time.sleep(0.005)

    def since(self, t0):
        return [h for t, h in self.events if t >= t0]


class GameWindow:
    TITLE_KEY = "亡灵天灾"

    def __init__(self):
        self.hwnd = self._find()
        if not self.hwnd:
            raise RuntimeError("找不到游戏窗口「亡灵天灾：召唤无尽军团」，请先启动游戏")
        self.bg = False            # 是否后台模式（WGC 抓帧）
        self._cap = None
        self._cef = 0              # Chromium 渲染子窗口（多数时候没有）
        self._click_mode = "flash"
        self._last_target = 0      # 上一次投递成功的窗口（用于降级判断）
        self._last_hit = 0         # 上次点击时那个像素实际命中的窗口
        self._last_hit_ok = True   # 命中游戏窗口才算"这一下真的按在游戏上"
        self._click_skipped = False  # 被别的窗口挡着，主动放弃的这一下
        self._click_deferred = False # 为了不打断你，主动让过、稍后再点
        self.fg_steals = 0          # 点击真的把前台抢过来的次数（诊断用）
        self._fgw = None            # 前台窗口采样（诊断"到底有没有抢焦点"）

    def _find(self):
        hits = []
        CB = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

        def cb(h, l):
            if not u32.IsWindowVisible(h):
                return True
            n = u32.GetWindowTextLengthW(h)
            if n == 0:
                return True
            buf = ctypes.create_unicode_buffer(n + 1)
            u32.GetWindowTextW(h, buf, n + 1)
            if self.TITLE_KEY in buf.value:
                r = wt.RECT()
                u32.GetWindowRect(h, ctypes.byref(r))
                hits.append((h, (r.right - r.left) * (r.bottom - r.top)))
            return True

        u32.EnumWindows(CB(cb), 0)
        if not hits:
            return None
        hits.sort(key=lambda x: -x[1])
        return hits[0][0]

    def client_rect(self):
        for _ in range(3):
            pt = wt.POINT(0, 0)
            u32.ClientToScreen(self.hwnd, ctypes.byref(pt))
            cr = wt.RECT()
            u32.GetClientRect(self.hwnd, ctypes.byref(cr))
            w, h = cr.right - cr.left, cr.bottom - cr.top
            if w > 50 and h > 50:
                return pt.x, pt.y, w, h
            # 窗口被最小化 / 尺寸为 0 -> 尝试还原
            u32.ShowWindow(self.hwnd, 9)
            time.sleep(0.4)
        return pt.x, pt.y, max(w, 0), max(h, 0)

    @property
    def size(self):
        _, _, w, h = self.client_rect()
        return w, h

    def fg(self):
        return u32.GetForegroundWindow()

    def is_foreground(self):
        return self.fg() == self.hwnd

    def activate(self, wait=0.2):
        if self.is_foreground():
            return True
        u32.ShowWindow(self.hwnd, 9)
        ok1 = u32.SetWindowPos(self.hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002)
        u32.SetForegroundWindow(self.hwnd)
        u32.BringWindowToTop(self.hwnd)
        time.sleep(wait)
        if not self.is_foreground():
            now = time.time()
            if now - getattr(self, "_warn_at", 0) > 10:
                self._warn_at = now
                log(f"  [警告] 游戏窗口无法置前 (SetWindowPos={ok1}, err={ctypes.get_last_error()})，"
                    f"请以管理员身份运行")
            return False
        return True

    # ---------------------- 后台模式 ----------------------
    def enable_bg(self, click_mode="auto"):
        """切后台：截图用 WGC（被遮挡也能拿到画面），点击先试投递消息。"""
        if WgcCapture is None:
            raise RuntimeError(
                "后台模式需要 windows-capture（WGC）。安装：\n"
                "  pip install windows-capture\n"
                "（另需 cv2 或本目录的 cv2shim，脚本已自带 shim）")
        self._cap = WgcCapture(self.hwnd)
        if not self._cap.start():
            raise RuntimeError(f"WGC 启动失败：{self._cap.err}")
        self.bg = True
        self._click_mode = click_mode
        self._cef = self._find_cef()
        self._fgw = FgWatcher().start()   # 采样前台，事后能说清有没有被抢
        return True

    def _find_cef(self):
        """找 Chromium 的渲染子窗口。
        注意：这游戏多数时候**没有**这个子窗口（windowless CEF，网页直接用
        共享纹理画进 SDL 客户区），此时返回 0，点击要投给顶层窗口。"""
        found = []

        def walk(h, depth):
            c = u32.GetWindow(h, GW_CHILD)
            while c:
                n = ctypes.create_unicode_buffer(128)
                u32.GetClassNameW(c, n, 128)
                if (n.value.startswith("Chrome_RenderWidgetHost")
                        or n.value.startswith("Chrome_WidgetWin")):
                    found.append(c)
                if depth < 3:
                    walk(c, depth + 1)
                c = u32.GetWindow(c, GW_HWNDNEXT)

        walk(self.hwnd, 0)
        return found[0] if found else 0

    def _tname(self, h):
        return "顶层窗口" if h == self.hwnd else f"CEF 子窗口 {h}"

    def _who(self, h):
        """给个窗口报一个人类能看懂的名字（用于「点空了，落到了谁身上」）。"""
        if not h:
            return "空"
        if h == self.hwnd:
            return "游戏窗口"
        cls = ctypes.create_unicode_buffer(128)
        u32.GetClassNameW(h, cls, 128)
        n = u32.GetWindowTextLengthW(h)
        t = ctypes.create_unicode_buffer(n + 1)
        u32.GetWindowTextW(h, t, n + 1)
        name = t.value.strip()
        if len(name) > 24:
            name = name[:24] + "…"
        return f"[{h}] {cls.value}《{name}》" if name else f"[{h}] {cls.value}"

    def _belongs(self, h):
        """h 是不是游戏窗口本身、或它的子孙窗口。

        必须判断：WindowFromPoint 有时返回的是游戏自己的 CEF 子窗口
        （Chrome_RenderWidgetHostHWND），它明明是游戏的，却 != 顶层 hwnd，
        按原来的写法会误报「这一下可能点空」。
        """
        p = h
        for _ in range(8):
            if not p:
                return False
            if p == self.hwnd or u32.IsChild(self.hwnd, p):
                return True
            p = u32.GetParent(p)
        return False

    def _client_offset(self, h):
        """子窗口客户区原点相对游戏客户区原点的偏移（投递坐标要扣掉它）。"""
        a, b = wt.POINT(0, 0), wt.POINT(0, 0)
        u32.ClientToScreen(self.hwnd, ctypes.byref(a))
        u32.ClientToScreen(h, ctypes.byref(b))
        return b.x - a.x, b.y - a.y

    def _click_targets(self):
        """投递目标，按优先级：Chromium 子窗口 -> 顶层窗口。
        顶层窗口一定要兜住：没有 CEF 子窗口时，网页 UI 就是画在它客户区里的。"""
        out = []
        cef = self._find_cef()
        if cef:
            out.append((cef,) + self._client_offset(cef))
        out.append((self.hwnd, 0, 0))
        return out

    def close_bg(self):
        if self._cap is not None:
            self._cap.stop()
            self._cap = None

    def grab(self):
        if self.bg and self._cap is not None:
            img = self._cap.grab()
            if img is not None:
                self._heal_capture(img)
                return img
            # 抓不到（最小化 / 窗口销毁）时才退回屏幕取像
            now = time.time()
            if now - getattr(self, "_bgwarn", 0) > 10:
                self._bgwarn = now
                log("  [后台] WGC 抓帧失败（窗口可能已最小化），临时改用屏幕取像")
        for _ in range(3):
            x, y, w, h = self.client_rect()
            if w > 50 and h > 50:
                return ImageGrab.grab(bbox=(x, y, x + w, y + h), all_screens=True)
            time.sleep(0.3)
        raise RuntimeError("游戏窗口尺寸为 0（可能被最小化），请先恢复窗口")

    def _heal_capture(self, img):
        """WGC 长时间不出新帧时自动重建捕获。

        背景：显示器关闭 / 合盖 / 显卡休眠会让 DWM 停止呈现，
        WGC 就不再回调新帧，而 grab() 会一直返回**那张冻结的旧图**。
        表现就是「脚本认为画面一直停在商店页，其实广告早就播完了」。
        这里用"多久没收到新帧"当判据，超过 4s 重建一次（限流 20s 一次）。
        """
        cap = self._cap
        if cap is None:
            return
        st = cap.stall()
        now = time.time()
        if st < CAP_STALL_SEC:
            return
        if now - getattr(self, "_heal_at", 0) < 20:
            return
        self._heal_at = now
        log(f"  [后台] 抓帧已停更 {st:.0f}s（多半是屏幕关闭/合盖/显卡休眠），重建捕获")
        try:
            self.close_bg()
            self._cap = WgcCapture(self.hwnd)
            if not self._cap.start():
                log(f"  [后台] 重建失败：{self._cap.err}")
                self._cap = None
            else:
                log("  [后台] 捕获已重建")
        except Exception as e:
            log(f"  [后台] 重建异常：{e}")
            self._cap = None

    def click_client(self, cx, cy):
        if self.bg:
            return self._bg_click(cx, cy)
        return self._screen_click(cx, cy)

    def _screen_click(self, cx, cy):
        """真实光标 + 鼠标事件，要求窗口在前台。"""
        x, y, w, h = self.client_rect()
        sx, sy = int(x + cx), int(y + cy)
        u32.SetCursorPos(sx, sy)
        time.sleep(0.04)
        _mouse(0x0002)
        time.sleep(0.05)
        _mouse(0x0004)
        return sx, sy

    def _bg_click(self, cx, cy):
        mode = self._click_mode
        if mode in ("auto", "post", "top", "top2"):
            targets = self._click_targets()
            if mode in ("top", "top2"):
                targets = [t for t in targets if t[0] == self.hwnd]
            wake = mode == "top2"
            for h, dx, dy in targets:
                if self._post_click(h, cx - dx, cy - dy, wake=wake):
                    if self._last_target != h:
                        self._last_target = h
                        log(f"  [后台] 投递点击 -> {self._tname(h)}（不抢前台）")
                    return cx, cy
            if mode != "post":
                log("  [后台] 投递被系统拒绝（多半是没管理员权限，UIPI 会挡），"
                    "改用「静默点击」")
                self._click_mode = "silent"
        if self._click_mode == "silent":
            return self._silent_click(cx, cy)
        return self._flash_click(cx, cy)

    def _avoid_wait(self, reason):
        """你正在用键鼠时先别点。返回 False 表示"这一下放弃"。

        为什么要等：SendInput 送的是**系统级**鼠标事件，没有"只给这个窗口"
        的版本；WS_EX_NOACTIVATE 只能让系统"不因这一下而激活窗口"，挡不住
        程序自己在鼠标按下时调 SetFocus / SetForegroundWindow —— SDL 和
        Chromium(CEF) 都会。你正在打拼音时被点一下，候选框和组合串就没了。
        与其事后补救，不如等人闲下来。
        """
        if not AVOID_USER or USER_IDLE_SEC <= 0:
            return True
        idle = input_idle()
        if idle >= USER_IDLE_SEC:
            return True
        dbg(f"  [避让] 你 {idle:.1f}s 前刚动过键鼠（{reason}），先等你闲下来"
            f"（{USER_IDLE_SEC:.1f}s 无输入，最多等 {USER_WAIT_MAX:.0f}s）")
        t0 = time.time()
        while True:
            if key_down(VK_F8) or key_down(VK_ESC):
                log("  [避让] 收到停止键，这次点击不做了")
                return False
            if input_idle() >= USER_IDLE_SEC:
                # 「先等你闲下来」+「你闲下来了」两句合并：真正等过才打一行
                if time.time() - t0 >= 0.6:
                    log(f"  [避让] 你在用电脑，等了 {time.time() - t0:.1f}s 才点")
                return True
            if time.time() - t0 >= USER_WAIT_MAX:
                log(f"  [避让] 等了 {USER_WAIT_MAX:.0f}s 你一直在用电脑，仍然点了"
                    f" —— 若正好在打字，这一下可能打断你")
                return True
            time.sleep(0.12)

    def _fg_restore(self, fg0, focus0=0):
        """把前台/键盘焦点还给用户 —— 但**只在确实是这一下点击抢走时才还**。

        旧写法是 `if GetForegroundWindow() != fg0: SetForegroundWindow(fg0)`，
        危险在于：如果这 0.1 秒里你自己切到了别的窗口，脚本会把你硬拽回
        **原来那个**窗口，正在打的字当场作废、后面几个字落进别的输入框。
        这就是"光标没动但字要重打"的直接来源。
        现在：当前前台不是游戏窗口就一概不插手；是游戏才还原，并且把
        焦点**控件**（输入法候选框的锚点）一起还回去。
        """
        cur = u32.GetForegroundWindow()
        if not fg0 or cur == fg0:
            return
        if cur != self.hwnd:
            return                                  # 用户自己换了窗口，别插手
        tid_cur = u32.GetWindowThreadProcessId(cur, None)
        tid_want = u32.GetWindowThreadProcessId(fg0, None)
        me = k32.GetCurrentThreadId()
        attached = []
        for t in (tid_cur, tid_want):
            if t and t != me and u32.AttachThreadInput(me, t, True):
                attached.append(t)
        try:
            u32.SetForegroundWindow(fg0)
            if focus0 and u32.IsWindow(focus0):
                u32.SetFocus(focus0)                # 焦点控件（含 IME 锚点）
        except Exception:
            pass
        finally:
            for t in attached:
                u32.AttachThreadInput(me, t, False)
        if u32.GetForegroundWindow() == fg0:
            self.fg_steals += 1
            dbg("  [焦点] 这一下把游戏激活了（SDL/CEF 自己抢的，NOACTIVATE 挡不住）"
                " -> 已把前台和输入焦点还回去")
        else:
            log("  [警告] 这一下把游戏激活了，还原前台**失败**（系统的前台锁定策略挡的）"
                " -> 这段时间你打的字可能会进游戏")

    def _sink_own_console(self, blocker):
        """挡住点击点的是脚本自己的控制台时，把它沉到 Z 序最底层。

        run_bg_ads.bat 开着的那个黑窗口就压在游戏上，正好盖住"看广告领取"，
        而且它自己是前台、又是同权限，置顶经常顶不过它 —— 日志里那些
        「那个点被 ConsoleWindowClass 挡着 -> 这一下不按了」就是它造成的。
        沉到底不影响它继续刷日志（你点它一下又能翻回前面看）。
        """
        try:
            con = k32.GetConsoleWindow()
        except Exception:
            con = 0
        if not con or not blocker or blocker != con:
            return False
        u32.SetWindowPos(con, HWND_NOTOPMOST, 0, 0, 0, 0,
                         SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE)
        u32.SetWindowPos(con, HWND_BOTTOM, 0, 0, 0, 0,
                         SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE)
        return True

    def _fg_trace(self, t0):
        """点击期间前台换过几次？只在真的换过时记一行。"""
        w = self._fgw
        if w is None:
            return
        seq = []
        for h in w.since(t0):
            name = "游戏" if self._belongs(h) else self._who(h)
            if not seq or seq[-1] != name:
                seq.append(name)
        if len(seq) > 1:
            dbg("  [焦点] 点击期间前台确实变过：" + " -> ".join(seq)
                + "（说明 NOACTIVATE 没挡住，程序自己抢的）")

    def _silent_click(self, cx, cy):
        """真实点击，但尽量让窗口「被点也不变前台」。

        加 WS_EX_NOACTIVATE 能挡掉**系统**层面的激活（实测前台 ID 不变），
        但挡不住 SDL/CEF 在鼠标按下时自己调 SetFocus —— 所以真正的保险是
        `_avoid_wait()`（你闲着我再点）+ `_fg_restore()`（真被抢了就还回去）。

        只在必要时才把窗口提到 Z 序最上：那个点当前命中的就是游戏（或它的
        CEF 子窗口）时，连提都不用提，完全无感。
        """
        h = self.hwnd
        x, y, w, hh = self.client_rect()
        px, py = int(x + cx), int(y + cy)
        if not self._avoid_wait("点「看广告/关闭」之前"):
            self._click_deferred = True
            return px, py
        pt = wt.POINT()
        u32.GetCursorPos(ctypes.byref(pt))
        fg0 = u32.GetForegroundWindow()
        _, focus0 = gui_focus(fg0)
        ex0 = u32.GetWindowLongW(h, GWL_EXSTYLE)

        # 那个像素现在归谁？是游戏（含 CEF 子窗口）就不用动 Z 序
        hit = u32.WindowFromPoint(wt.POINT(px, py))
        need_top = not self._belongs(hit)
        t_clk = time.time()

        try:
            u32.SetWindowLongW(h, GWL_EXSTYLE, ex0 | WS_EX_NOACTIVATE)
            if not (u32.GetWindowLongW(h, GWL_EXSTYLE) & WS_EX_NOACTIVATE):
                log("  [警告] 设置「点击不激活」失败，这次点击可能会抢一下前台")
            if need_top:
                ctypes.set_last_error(0)
                ok = u32.SetWindowPos(h, HWND_TOPMOST, 0, 0, 0, 0,
                                      SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE)
                if not ok:
                    log(f"  [警告] 置顶失败 ok={ok} err={ctypes.get_last_error()}"
                        f"（请确认是用管理员运行的）")
                # 30ms 常常不够 DWM 完成重新合成 —— 这一下就会点在被遮挡的
                # 那个窗口上（游戏完全收不到），表现正是「点了一次没反应，第二次才好」。
                # 所以必须**等到那个像素真的归游戏窗口**再按下去。
                def _raise_and_wait():
                    hit2 = hit
                    for _ in range(2):
                        t0 = time.time()
                        while time.time() - t0 < 0.45:
                            time.sleep(0.04)
                            hit2 = u32.WindowFromPoint(wt.POINT(px, py))
                            if self._belongs(hit2):
                                return hit2
                        # 还是被挡：再强制提一次 Z 序（有些窗口自己也是 TOPMOST，
                        # 需要后置顶的那一个才在最上面）
                        u32.SetWindowPos(h, HWND_TOPMOST, 0, 0, 0, 0,
                                         SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE)
                    return hit2

                hit2 = _raise_and_wait()
                # 常见坑：脚本自己的控制台就压在按钮上，置顶也顶不过它。
                # 那就把它沉到底（不影响它继续打印日志）。
                if not self._belongs(hit2) and self._sink_own_console(hit2):
                    log("  [点击] 挡住点击点的是脚本自己的控制台窗口 -> 已把它沉到最底层重试")
                    time.sleep(0.25)
                    u32.SetWindowPos(h, HWND_TOPMOST, 0, 0, 0, 0,
                                     SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE)
                    hit2 = _raise_and_wait()
                self._last_hit, self._last_hit_ok = hit2, self._belongs(hit2)
                if not self._last_hit_ok:
                    # 关键：**宁可不点，也不能盲点**。盲点极可能落在控制台上，
                    # 一旦触发控制台的「快速编辑」选择模式，整个脚本会被系统挂起。
                    log(f"  [点击] 那个点被 {self._who(hit2)} 挡着，"
                        f"置顶两次都没顶开 -> 这一下不按了（避免误点别的窗口）")
                    self._click_skipped = True
                    return px, py
            self._click_skipped = False
            self._click_deferred = False
            # 按下前的最后一道闸：等空闲 + 提 Z 序可能花了近 1 秒，
            # 这期间你要是又开始打字，就放弃这一下（下次再点，不抢你的输入）。
            if AVOID_USER and USER_IDLE_SEC > 0 and input_idle() < 0.35:
                log("  [避让] 就在按下前你动了键鼠，这一下取消（不打断你）")
                self._click_deferred = True
                return px, py
            log_click(px, py, "silent", need_top)
            pos = self._screen_click(cx, cy)
            time.sleep(0.06)
        finally:
            # 还原一定要做，否则游戏窗口会一直「点不动」。
            # 用"当前样式"去掉我们加的那一位，别把游戏自己改的样式整份覆盖回去。
            cur_ex = u32.GetWindowLongW(h, GWL_EXSTYLE)
            u32.SetWindowLongW(h, GWL_EXSTYLE,
                               (cur_ex & ~WS_EX_NOACTIVATE) | (ex0 & WS_EX_NOACTIVATE))
            if need_top:
                u32.SetWindowPos(h, HWND_NOTOPMOST, 0, 0, 0, 0,
                                 SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE)
                if fg0 and fg0 != h and u32.IsWindow(fg0):
                    u32.SetWindowPos(h, fg0, 0, 0, 0, 0,
                                     SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE)
            if (pt.x, pt.y) != (px, py):
                u32.SetCursorPos(pt.x, pt.y)
            self._fg_restore(fg0, focus0)
            self._fg_trace(t_clk)
        return pos

    def _post_click(self, h, cx, cy, wake=False):
        """向目标窗口投递鼠标消息，不动真实光标、不抢前台。
        被 UIPI 拒绝（err=5）或窗口无效时返回 False。
        wake=True 时先伪造「窗口被激活 / 拿到焦点」，因为 SDL 只处理
        有鼠标焦点的窗口的按键（但它只是内部状态，真实焦点不会变）。"""
        if not h or not u32.IsWindow(h):
            return False
        if wake:
            u32.PostMessageW(h, 0x0006, 1, 0)            # WM_ACTIVATE (WA_ACTIVE)
            u32.PostMessageW(h, 0x0007, 0, 0)            # WM_SETFOCUS
            time.sleep(0.02)
        lp = ((int(cy) & 0xFFFF) << 16) | (int(cx) & 0xFFFF)
        ctypes.set_last_error(0)
        u32.PostMessageW(h, 0x0200, 0, lp)               # WM_MOUSEMOVE（先给鼠标焦点）
        time.sleep(0.02)
        r1 = u32.PostMessageW(h, 0x0201, 0x0001, lp)     # WM_LBUTTONDOWN
        time.sleep(0.06)
        r2 = u32.PostMessageW(h, 0x0202, 0, lp)          # WM_LBUTTONUP
        err = ctypes.get_last_error()
        if wake:
            # 把伪造的激活状态还回去，别让游戏一直以为自己是前台
            time.sleep(0.05)
            u32.PostMessageW(h, 0x0008, 0, 0)            # WM_KILLFOCUS
            u32.PostMessageW(h, 0x0006, 0, 0)            # WM_ACTIVATE (WA_INACTIVE)
        return bool(r1 and r2) and err != 5

    def _bg_selftest(self):
        """启动时自检：清掉可能残留的样式，说明这次用哪种点击方式。"""
        ex = u32.GetWindowLongW(self.hwnd, GWL_EXSTYLE)
        if ex & WS_EX_NOACTIVATE:
            # 上次被强行中断（关窗口/断电）会留下这个样式，表现是「游戏点不动」
            u32.SetWindowLongW(self.hwnd, GWL_EXSTYLE, ex & ~WS_EX_NOACTIVATE)
            u32.SetWindowPos(self.hwnd, 0, 0, 0, 0, 0,
                             0x0001 | 0x0002 | 0x0010 | 0x0020)
            log("  [后台] 清掉上次残留的「点击不激活」样式（否则手点游戏会没反应）")

        log(f"  [后台] 点击方式 = {self._click_mode}")
        if AVOID_USER and USER_IDLE_SEC > 0:
            log(f"  [后台] 避让策略：你 1 秒内动过键鼠就不点，等你闲下来"
                f"（{USER_IDLE_SEC:.1f}s 无输入，最多等 {USER_WAIT_MAX:.0f}s）")
        else:
            log("  [后台] 避让策略：已关闭（--no-avoid），打字时也可能被打断")
        if self._click_mode == "silent":
            log("  [后台] 真实点击 + 临时禁止抢前台：可以边用别的窗口边跑")
            return
        if self._click_mode == "flash":
            log("  [后台] 真实点击 + 短暂置前（会抢一下焦点）")
            return
        ts = self._click_targets()
        log("  [后台] 点击目标：" + "、".join(self._tname(h) for h, _, _ in ts))
        for h, dx, dy in ts:
            ctypes.set_last_error(0)
            ok = u32.PostMessageW(h, 0x0200, 0, 0)        # WM_MOUSEMOVE @(0,0)
            err = ctypes.get_last_error()
            if ok:
                log(f"  [后台] {self._tname(h)} 可以投递（不抢前台）")
            else:
                log(f"  [后台] {self._tname(h)} 投递被拒 ret={ok} err={err}"
                    + ("（不是管理员：UIPI 会挡同权限以上的窗口）" if err == 5 else ""))

    def _flash_click(self, cx, cy):
        """把窗口短暂提到 Z 序最上层点一下，然后立刻还原。

        改进：不再调 SetForegroundWindow 去抢键盘焦点（那会打断你正在用的窗口），
        只用 HWND_TOPMOST + SWP_NOACTIVATE 把窗口顶到最上 —— 真实鼠标点击
        唯一的要求是「窗口在该点上是最上层」，并不要求它持有焦点。
        点完撤销置顶、把光标挪回原处、再把前台窗口还回去。"""
        prev = u32.GetForegroundWindow()
        pt = wt.POINT()
        u32.GetCursorPos(ctypes.byref(pt))
        x, y, w, hh = self.client_rect()
        px, py = int(x + cx), int(y + cy)
        if not self._avoid_wait("点「看广告/关闭」之前"):
            self._click_deferred = True
            return px, py
        _, focus0 = gui_focus(prev)
        # 只有那个像素当前**被别人盖着**时才需要提 Z 序。
        # 以前用「窗口不是前台」当条件，结果窗口明明露在屏幕上，
        # 一点它也会浮到最前面 —— 这就是"点击时游戏跳到前台"的观感来源。
        need_top = not self._belongs(u32.WindowFromPoint(wt.POINT(px, py)))
        t_clk = time.time()
        if need_top:
            for _ in range(2):
                ctypes.set_last_error(0)
                ok_top = u32.SetWindowPos(self.hwnd, -1, 0, 0, 0, 0,
                                          0x0001 | 0x0002 | 0x0010)  # TOPMOST|NOMOVE|NOSIZE|NOACTIVATE
                if not ok_top:
                    log(f"  [警告] 置顶失败 ok={ok_top} err={ctypes.get_last_error()}"
                        f"（游戏进程比脚本权限高时会发生，请用管理员运行）")
                t0 = time.time()
                while time.time() - t0 < 0.35:
                    time.sleep(0.04)
                    if self._belongs(u32.WindowFromPoint(wt.POINT(px, py))):
                        break
                else:
                    continue
                break
            hit = u32.WindowFromPoint(wt.POINT(px, py))
            if not self._belongs(hit):
                log(f"  [点击] 那个点被 {self._who(hit)} 挡着，"
                    f"置顶两次都没顶开 -> 这一下不按了（避免误点别的窗口）")
                self._last_hit, self._last_hit_ok = hit, False
                self._click_skipped = True
                return px, py
        self._click_skipped = False
        self._click_deferred = False
        self._last_hit, self._last_hit_ok = self.hwnd, True
        log_click(px, py, "flash", need_top)
        pos = self._screen_click(cx, cy)
        time.sleep(0.08)
        if need_top:
            u32.SetWindowPos(self.hwnd, -2, 0, 0, 0, 0,
                             0x0001 | 0x0002 | 0x0010)   # NOTOPMOST
            # 再把它插回原来那个前台窗口的后面，恢复「被盖住」的层次，
            # 否则它会留在所有普通窗口的最前面。
            if prev and prev != self.hwnd and u32.IsWindow(prev):
                u32.SetWindowPos(self.hwnd, prev, 0, 0, 0, 0,
                                 0x0001 | 0x0002 | 0x0010)
        if (pt.x, pt.y) != pos:
            u32.SetCursorPos(pt.x, pt.y)
        # 只在"当前前台就是游戏"（= 这一下把游戏激活了）时才还原，
        # 否则会把你刚切过去的窗口硬拽回来（打字就断在这里）。
        self._fg_restore(prev, focus0)
        self._fg_trace(t_clk)
        return pos

    def switch_click(self, mode):
        """点不动时降级：post -> top -> flash。"""
        if mode == self._click_mode:
            return
        self._click_mode = mode
        log(f"  [后台] 点击方式已切换为 {mode}")

    def escalate_click(self):
        """点完没反应时的升级路线（每失败一轮升一级，全部记日志）：
        auto(投递) -> top2(顶层+伪造激活) -> silent(静默点击) -> flash(置前+抢焦点)。"""
        nxt = {"auto": "top2", "post": "top", "top": "top2",
               "top2": "silent", "silent": "flash"}
        self.switch_click(nxt.get(self._click_mode, "flash"))


def _mouse(flags):
    class MI(ctypes.Structure):
        _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD),
                    ("dwFlags", wt.DWORD), ("time", wt.DWORD),
                    ("dwExtraInfo", ctypes.POINTER(wt.ULONG))]

    class INP(ctypes.Structure):
        class U(ctypes.Union):
            _fields_ = [("mi", MI)]
        _anonymous_ = ("u",)
        _fields_ = [("type", wt.DWORD), ("u", U)]

    i = INP(type=0)
    i.mi.dwFlags = flags
    # 注入前后各记一次 tick：注入的鼠标事件同样会刷新系统「最后输入时间」，
    # 不标记的话脚本会把自己的点击当成"用户刚动过鼠标"（见 input_idle 注释）。
    _inject_begin()
    try:
        u32.SendInput(1, ctypes.byref(i), ctypes.sizeof(INP))
    finally:
        _inject_end()


# ---------------------------- 识别 ----------------------------
def orange_mask(a):
    """橙色填充掩码：只比色相比例和饱和度，与亮度/缩放/色彩配置无关。"""
    R = a[..., 0].astype(np.int32)
    G = a[..., 1].astype(np.int32)
    B = a[..., 2].astype(np.int32)
    mx = np.maximum(np.maximum(R, G), B)
    mn = np.minimum(np.minimum(R, G), B)
    sat = (mx - mn) / np.maximum(mx, 1)
    rng = np.maximum(R - B, 1)          # R 最大时，R-B 就是色相的分母
    hue = (G - B) / rng
    return ((R > 110) & (mx > BTN_VAL_MIN) & (sat > BTN_SAT_MIN) &
            ((R - B) > 45) & ((G - B) > 10) &
            (hue > BTN_HUE_LO) & (hue < BTN_HUE_HI))


def longest_run(idx, gap=3):
    """把索引数组切成连续段，返回最长的一段。"""
    if len(idx) == 0:
        return idx
    parts = np.split(idx, np.nonzero(np.diff(idx) > gap)[0] + 1)
    return max(parts, key=len)


def btn_orange_ratio(img, box):
    """按钮内部橙色像素占比。用来确认"这块真是橙色按钮，不是绿色购买键"。"""
    xa, ya, xb, yb = box[:4]
    pad_x = max(2, (xb - xa) // 12)
    pad_y = max(1, (yb - ya) // 6)
    sub = np.asarray(img.convert("RGB").crop(
        (xa + pad_x, ya + pad_y, xb - pad_x, yb - pad_y))).astype(np.int16)
    if sub.size == 0:
        return 0.0
    return float(orange_mask(sub).mean())


# 商店页顶部那条胶囊提示（紫色圆角长条，浮在商店页上面）会出现的窄带
PILL_STRIP = (0.24, 0.000, 0.76, 0.135)


def pill_strip(a):
    """裁出「顶部胶囊提示」会出现的那条窄带（用客户区比例，跟窗口大小无关）。"""
    h, w, _ = a.shape
    return a[int(h * PILL_STRIP[1]):int(h * PILL_STRIP[3]),
             int(w * PILL_STRIP[0]):int(w * PILL_STRIP[2])]


def cta_ratio(a, w, h):
    """右下角 TapTap 卡片上那颗**大青色按钮**的占比（落地态判据）。

    实测是两种完全不同的布局（都是 2040x1080、同一款游戏）：
      A 竖版视频居中、两侧黑边：按钮 x 0.682~0.948W, y 0.631~0.703H
      B 视频铺满全屏（2026-12-05 15:29 那次）：按钮 x 0.749~0.975W,
        y 0.835~0.906H，而且**左侧不黑**（left_mean 12.3，旧判据直接失效）
    共同点：都在右侧、宽 >= 0.22W、高 ~0.07H、实心度 >= 0.95、右边缘贴到
    >= 0.94W。商店页 / 奖励页 / 正常播放里的青色块最大只有 0.075W、
    实心度 0.24，一条都过不了。

    ※ 必须"按行带分块"单独量：卡片上方还有一颗 TapTap 图标（也是青的），
      跟按钮连成一块量的话 bbox 高 0.145H、实心度 0.20，真按钮就被埋掉了。
    """
    x0, x1 = int(w * .58), int(w * 1.0)
    y0, y1 = int(h * .50), int(h * 1.0)
    s = a[y0:y1, x0:x1]
    R, G, B = s[:, :, 0], s[:, :, 1], s[:, :, 2]
    t = (G > 150) & (B > 135) & (R < 115) & ((G - R) > 70)
    if not t.any():
        return 0.0
    best = 0.0
    on = t.sum(1) > t.shape[1] * 0.02      # 这一行至少 2% 宽是青的才算"有一块"
    i = 0
    while i < len(on):
        if not on[i]:
            i += 1
            continue
        j = i
        while j + 1 < len(on) and on[j + 1]:
            j += 1
        band = t[i:j + 1]
        n = int(band.sum())
        ys, xs = np.nonzero(band)
        bw = int(xs.max() - xs.min()) + 1
        bh = int(ys.max() - ys.min()) + 1
        xr = (x0 + int(xs.max())) / float(w)
        solid = n / float(bw * bh)
        if (bw >= w * .18 and h * .04 <= bh <= h * .12
                and solid >= 0.85 and xr >= 0.88):
            best = max(best, n / float(t.size))
        i = j + 1
    return best


class TextMatcher:
    """按窗口缩放自适应地做归一化互相关（ZNCC），判断某处是不是特定文字。
    模板从 2040x1080 截图裁下，运行时按当前客户区等比缩放再比对。"""

    def __init__(self, spec):
        self.pos = spec["pos"]
        self.size = spec["size"]
        self.rad = spec.get("rad", 8)
        self.th = spec["th"]
        self._base = Image.open(io.BytesIO(base64.b64decode(spec["b64"]))).convert("L")
        self._cache = {}

    def _tpl(self, w, h):
        key = (w, h)
        t = self._cache.get(key)
        if t is None:
            tw = max(8, round(self.size[0] * w))
            th = max(6, round(self.size[1] * h))
            arr = np.asarray(self._base.resize((tw, th), Image.LANCZOS)).astype(np.float32)
            arr = arr - arr.mean()
            n = float(np.linalg.norm(arr)) or 1.0
            if len(self._cache) > 8:
                self._cache.clear()
            t = self._cache[key] = arr / n
        return t

    def find(self, gray, w, h):
        """在模板预期位置附近滑动比对，返回 (最高得分, 模板中心x, 模板中心y)。
        位置按当前客户区尺寸等比换算过，所以窗口缩放后仍然是画面内的相对点。"""
        tpl = self._tpl(w, h)
        th, tw = tpl.shape
        if th > h or tw > w:
            return -1.0, None, None
        cx, cy = int(self.pos[0] * w), int(self.pos[1] * h)
        best, bp = -1.0, None
        for dy in range(-self.rad, self.rad + 1):
            y = cy + dy
            if y < 0 or y + th > h:
                continue
            for dx in range(-self.rad, self.rad + 1):
                x = cx + dx
                if x < 0 or x + tw > w:
                    continue
                p = gray[y:y + th, x:x + tw]
                p = p - p.mean()
                n = float(np.linalg.norm(p))
                if n < 1e-6:
                    continue
                s = float((p * tpl).sum() / n)
                if s > best:
                    best, bp = s, (x + tw // 2, y + th // 2)
        return best, (bp[0] if bp else None), (bp[1] if bp else None)

    def score(self, gray, w, h):
        return self.find(gray, w, h)[0]

    def hit(self, gray, w, h):
        return self.score(gray, w, h) >= self.th


class Detector:
    def __init__(self):
        self._prev = None
        self.t_rwd = TextMatcher(TEMPLATES["REWARD_TEXT"])
        self.t_card = TextMatcher(TEMPLATES["SHOP_CARD"])
        self.t_close = TextMatcher(TEMPLATES["CLOSE_TEXT"])
        self.t_modal = TextMatcher(TEMPLATES["MODAL_TITLE"])
        self.t_load = TextMatcher(TEMPLATES["AD_LOADING"])

    def analyze(self, img):
        a = np.asarray(img.convert("RGB")).astype(np.int16)
        h, w, _ = a.shape
        out = {"state": "OTHER", "btn": None, "btn_n": None, "left_mean": 0.0,
               "diff": 0.0, "rs": 0.0, "cs": 0.0, "rs_xy": None, "rw_src": "",
               "ms": 0.0, "modal_btn": None, "modal_giveup": None, "ls": 0.0,
               "retry_xy": None, "cta": 0.0}

        R, G, B = a[:, :, 0], a[:, :, 1], a[:, :, 2]

        # 左侧条带亮度：广告/黑屏≈0；商店页紫底≈40+；被白色窗口盖住≈200+
        out["left_mean"] = float(a[int(h * .15):int(h * .85),
                                   int(w * .005):int(w * .08)].mean())
        if out["left_mean"] > 150:
            out["state"] = "COVERED"      # 游戏窗口被别的窗口盖住了
            return out

        gray = np.asarray(img.convert("L")).astype(np.float32)

        # 0.4) 商店页顶部那条紫色胶囊提示（「正在加载广告…」「广告播放中…」
        #      「广告没加载出来，请稍后再试」）**不在这里认**：
        #      它只出现在"刚点完按钮"的那几秒，所以放到 AUTOMATION.pill_status()
        #      里跟"点击前的商店页"逐像素比 -> 顶部一变就知道胶囊出现了，
        #      再按"有没有新出现的橙色「重试」"区分加载中/加载失败。
        #      放在 analyze 里没有基准帧，只能靠颜色硬猜，容易把金色标题、
        #      广告素材里的橙色当成按钮。

        # 0.5) 「广告播放中…」加载提示（文字模板，位置固定、作为上面的补充）
        out["ls"], lx, ly = self.t_load.find(gray, w, h)
        if out["ls"] >= self.t_load.th:
            out["state"] = "AD_LOADING"
            return out

        # 1) 橙色「看广告领取」：色相找块 + 最宽行定左右边界
        #    （不能用 min/max 取列，按钮中间的白色文字会把列切成几段）
        m = orange_mask(a)
        y0, y1, x1 = int(h * .38), int(h * .60), int(w * .52)
        band = m[y0:y1, :x1]
        if band.any():
            cand = np.nonzero(band.sum(axis=1) > max(w * .18, 40))[0]
            if len(cand) >= 3:
                seg = longest_run(cand)
                ya, yb = int(seg[0]) + y0, int(seg[-1]) + y0
                sub = band[seg[0]:seg[-1] + 1]
                widest = int(np.argmax(sub.sum(axis=1)))   # 无文字的那一行最完整
                col = longest_run(np.nonzero(sub[widest])[0])
                if len(col) >= 4:
                    xa, xb = int(col[0]), int(col[-1])
                    bw, bh = xb - xa, yb - ya
                    if bw > w * .18 and .02 * h < bh < .10 * h:
                        out["btn"] = (xa, ya, xb, yb,
                                      (xa + xb) // 2, (ya + yb) // 2)
                        # 归一化中心：窗口被缩放/DPI 改了也能跟"刚才点的是哪个按钮"
                        # 对上。广告素材里也会有橙色宽条被认成这个按钮，位置一比对
                        # 就露馅了（见 watch_ad 里 SHOP_BACK 那段）。
                        out["btn_n"] = ((xa + xb) / 2.0 / w, (ya + yb) / 2.0 / h)
        if out["btn"]:
            out["state"] = "SHOP"
            return out

        # 2) 奖励页 —— 权威判据：左上角「奖励已获得」这五个字
        #    广告播放时同一位置显示的是「N 秒后可获得奖励」，字更多更宽，
        #    ZNCC 只有 0.18 左右；只有真的播完才变成这五个字（实测 1.00 / 0.76）。
        #    这就是判断"广告看完没有"的唯一标准，不依赖下面那个「立即开玩」按钮。
        out["rs"], rx, ry = self.t_rwd.find(gray, w, h)
        out["rs_xy"] = (rx, ry) if rx is not None else None
        if out["rs"] >= self.t_rwd.th:
            out["state"] = "REWARD"
            out["rw_src"] = "文字"
            return out

        # 2.5) 「暂未获得奖励」弹窗：广告没看完点了关闭才会弹出来。
        #      它比奖励页更像"广告还在放"——背景被整体压暗（左亮度 ~11），
        #      不单独认出来就会一直当 AD 等到超时（这正是之前卡死的原因）。
        out["ms"], mx, my = self.t_modal.find(gray, w, h)
        if out["ms"] >= self.t_modal.th:
            out["state"] = "MODAL"
            out["modal_btn"] = self._modal_btn(a, w, h, mx, my)
            out["modal_giveup"] = (int(mx + w * MODAL_GIVEUP_DX),
                                   int(my + h * MODAL_GIVEUP_DY))
            return out

        # 2.8) 广告视频被点开后的落地态（右侧挂了张 TapTap 大卡片 + 青色大按钮）。
        #      这时**视频是暂停的**（倒计时卡住不动），画面几乎静止 ->
        #      不单独认出来，就会被"卡死"逻辑当成坏广告去点关闭（那一下必弹
        #      「暂未获得奖励」）。点一下视频里、避开那颗「立即开玩>」的位置就能
        #      退回播放（详见 AUTOMATION._dismiss_cta）。
        out["cta"] = cta_ratio(a, w, h)
        if out["cta"] >= CTA_TEAL_MIN:
            out["state"] = "AD_CTA"
            out["diff"] = self._diff(a)
            return out

        # 3) 广告播放：左侧全黑（放在文字判据之后，避免黑边把奖励页带偏）
        if out["left_mean"] < AD_DARK_MEAN:
            out["state"] = "AD"
            out["diff"] = self._diff(a)
            return out

        # 4) 青色「立即开玩」只作兜底：万一哪天模板失效还能救一手。
        #    门槛必须高：广告素材里的青色大字实测能把文字分顶到 0.30，
        #    旧版阈值就是 0.30 -> 会被当成"广告已看完"提前点关闭。
        #    现在要求 >= TEAL_RS_MIN(0.45)，而且这个状态不足以触发点关闭。
        teal = (G > 165) & (B > 145) & (R < 95) & (G - R > 90)
        b2 = teal[int(h * .52):int(h * .82), int(w * .28):int(w * .72)]
        if b2.any():
            ys, xs = np.nonzero(b2)
            bw = int(xs.max() - xs.min())
            bh = int(ys.max() - ys.min())
            cx = (xs.min() + xs.max()) / 2.0 / b2.shape[1]
            if (bw > w * .14 and bh > h * .03 and .25 < cx < .75
                    and out["rs"] >= TEAL_RS_MIN):
                out["state"] = "REWARD"
                out["rw_src"] = "青色兜底"
                # 也算一下帧差：万一是广告素材里的青色块，画面还在动就不能判卡死
                out["diff"] = self._diff(a)
                return out

        # 5) 商店页在、但「看广告领取」不是橙色 -> 大概率今日次数已用完
        out["cs"] = self.t_card.score(gray, w, h)
        if out["cs"] >= self.t_card.th:
            out["state"] = "SHOP_EMPTY"
            return out

        out["diff"] = self._diff(a)
        return out

    def _modal_btn(self, a, w, h, mx, my):
        """在弹窗标题正下方那颗青色「继续观看」按钮上取中心点。

        先只在标题正下方那一窄条里找（弹窗自己的按钮就在那儿），找不到再
        放宽一点。要额外卡"宽度/水平位置"：广告素材里也有青色块和青色按钮，
        放宽条件就可能在弹窗消失后把广告里的东西认成弹窗按钮。
        实在找不到（比如窗口被压得很扁）才按固定比例从标题中心推算。
        """
        R, G, B = a[:, :, 0], a[:, :, 1], a[:, :, 2]
        teal = (G > 150) & (B > 130) & (R < 110) & (G - R > 60)
        for yr0, yr1, xtol in ((.02, .13, .16), (.00, .20, .20)):
            y0, y1 = max(0, int(my + h * yr0)), min(h, int(my + h * yr1))
            x0, x1 = int(w * .18), int(w * .82)
            sub = teal[y0:y1, x0:x1]
            if not sub.any():
                continue
            ys, xs = np.nonzero(sub)
            # 只取最靠上的那一簇：真正按钮在标题下面第一排，广告里的青色在更下面
            ytop = ys.min()
            keep = ys <= ytop + h * .06
            ys, xs = ys[keep], xs[keep]
            bw = int(xs.max() - xs.min()) + 1
            bh = int(ys.max() - ys.min()) + 1
            cxb = x0 + (int(xs.min()) + int(xs.max())) // 2
            if (bw > w * .12 and h * .025 < bh < h * .10
                    and abs(cxb - mx) < w * xtol):
                return cxb, y0 + (int(ys.min()) + int(ys.max())) // 2
        return int(mx), int(my + h * MODAL_BTN_DY)

    def find_close(self, img):
        """定位右上角「关闭」两个字，返回 ((中心x, 中心y), 匹配得分)。

        主判据是文字模板：实测奖励页、广告播放页都得 1.00，商店页只有 0.40。
        对不上时退回到「右上角找最亮块」这种粗办法，最后还有固定比例兜底。
        """
        gray = np.asarray(img.convert("L")).astype(np.float32)
        h, w = gray.shape
        s, cx, cy = self.t_close.find(gray, w, h)
        if s >= self.t_close.th and cx is not None:
            return (cx, cy), s

        a = np.asarray(img.convert("RGB")).astype(np.int16)
        x0, y0, x1, y1 = CLOSE_ROI
        ix0, iy0 = int(w * x0), int(h * y0)
        sub = a[iy0:int(h * y1), ix0:int(w * x1)]
        if sub.size:
            ys, xs = np.nonzero(sub.max(axis=2) > 150)
            if len(xs) >= 20:
                return (ix0 + (int(xs.min()) + int(xs.max())) // 2,
                        iy0 + (int(ys.min()) + int(ys.max())) // 2), s
        return None, s

    def _diff(self, a):
        h, w, _ = a.shape
        roi = a[int(h * .025):int(h * .095), int(w * .025):int(w * .215)][::2, ::2]
        d = 0.0
        if self._prev is not None and self._prev.shape == roi.shape:
            d = float(np.abs(roi - self._prev).mean())
        self._prev = roi
        return d


# ---------------------------- 主流程 ----------------------------
class AutoAd:
    def __init__(self, rounds=999, dry=False, gap=1.0, bg_click=None):
        global LOG
        self.gw = GameWindow()
        if bg_click:
            self.gw.enable_bg(bg_click)
        self.det = Detector()
        self.max_rounds = rounds
        self.dry = dry
        self.gap = gap
        self.close_score, self.close_src = 0.0, "—"
        self.last_r = {}
        self.outdir = os.path.join("shots", "run_" + time.strftime("%m%d_%H%M%S"))
        os.makedirs(self.outdir, exist_ok=True)
        os.makedirs("logs", exist_ok=True)
        LOG = os.path.join("logs", "auto_ads_" + time.strftime("%Y%m%d") + ".log")
        self.done = 0
        self.fail = 0
        self.n = 0
        self.modal_fix = 0        # 本轮已经点了几次「继续观看」
        self.load_fail = 0        # 连续几次「广告没加载出来」
        self.cta_fix = 0          # 本轮点了几次「关闭」想退出「立即开玩」落地态
        self.cta_credit = 0       # 其中有几次弹窗是「我自己点关闭引出来的」
        self.cta_moved_at = 0.0   # 落地态里「最近一次画面真的有变化」的时刻
        self.cta_last_diff = 0.0  # 最近一次整帧差（诊断用）
        self.cta_last_tick = 0.0  # 最近一次倒计时块变化占比（诊断用）
        self.play = PlayWatch()   # 这一轮"广告在不在播"的探针（画面 + 倒计时）
        self._fed_img = None      # 已经喂过的帧（同一帧别喂两次，否则差恒为 0）
        self.shop_anchor = None   # 刚点下去的那个「看广告领取」按钮的位置（归一化）
        self.round_tries = 0      # 这一轮已经点了几次（失败重试时累加，成功才清零）

    def feed_frame(self, img, st=None):
        """把这一帧喂给 PlayWatch。同一帧重复调用只算一次（幂等）。"""
        watch = getattr(self, "play", None)
        if watch is None or img is None or img is getattr(self, "_fed_img", None):
            return watch
        self._fed_img = img
        return watch.feed(img, st=st)

    def snap(self, tag, img=None):
        img = img if img is not None else self.gw.grab()
        self.n += 1
        p = os.path.join(self.outdir, f"{self.n:04d}_{tag}.png")
        try:
            img.save(p)
        except Exception:
            return ""
        return p

    def close_xy(self, img=None):
        """优先在画面上现找「关闭」两个字；找不到才退回固定比例。
        得分与方法记在 self.close_score / self.close_src，供日志核对。"""
        self.close_score, self.close_src = 0.0, "比例兜底"
        if img is not None:
            p, s = self.det.find_close(img)
            self.close_score = s
            if p:
                self.close_src = "文字模板" if s >= self.det.t_close.th else "亮块兜底"
                return p
        w, h = self.gw.size
        return int(w * CLOSE_REL[0]), int(h * CLOSE_REL[1])

    def set_base(self, img):
        """记下「点击前的商店页顶部」，用来判断点完之后顶部有没有冒出胶囊提示。

        商店页是完全静止的（实测帧间差 0.00），所以"这条窄带变了"基本就等于
        "有浮层出现了"。再用「**新增**的橙色像素」区分两种胶囊：
          有新增橙色 = 「广告没加载出来，请稍后再试」+【重试】-> AD_FAIL
          没有新增橙色 = 「正在加载广告…／广告播放中…」+【取消】-> 正在加载
        商店页本来就有的金色标题、橙色分割线在基准帧里已经扣掉，不会误判。
        """
        try:
            a = np.asarray(img.convert("RGB")).astype(np.int16)
        except Exception:
            self._base = None
            return
        strip = pill_strip(a)
        self._base = (strip.shape, strip, orange_mask(strip))

    def pill_status(self, img):
        """顶部胶囊提示：("fail", 重试按钮中心) / ("loading", None) / (None, None)。"""
        b = getattr(self, "_base", None)
        if not b:
            return None, None
        a = np.asarray(img.convert("RGB")).astype(np.int16)
        strip = pill_strip(a)
        if strip.shape != b[0]:
            self._base = None                     # 窗口尺寸变了，基准作废
            return None, None
        if float(np.abs(strip - b[1]).mean()) < PILL_STRIP_DIFF:
            return None, None                     # 顶部没变 -> 没有胶囊提示
        new_org = orange_mask(strip) & ~b[2]
        n = int(new_org.sum())
        if n >= PILL_RETRY_RATIO * new_org.size:
            h, w, _ = a.shape
            ys, xs = np.nonzero(new_org)
            return "fail", (int(w * PILL_STRIP[0] + xs.mean()),
                            int(h * PILL_STRIP[1] + ys.mean()))
        return "loading", None

    def click(self, cx, cy, why=""):
        """所有点击都走这里，保证 dry-run 绝不碰鼠标。"""
        if self.dry:
            log(f"  [dry-run] 本应点击{('「' + why + '」') if why else ''} ({cx},{cy})，已跳过")
            return cx, cy
        return self.gw.click_client(cx, cy)

    @staticmethod
    def _frame_diff(a, b):
        if a is None or b is None:
            return 99.0
        if a.size != b.size:
            return 99.0
        A = np.asarray(a, dtype=np.int16)
        B = np.asarray(b, dtype=np.int16)
        return float(np.abs(A - B).mean())

    def click_ad_and_confirm(self, bx, by, base):
        """点「看广告领取」，并确认这一下到底有没有被游戏接受。

        为什么要单独确认：商店页是**完全静止**的（实测帧间差 0.00），
        所以「点完 4 秒画面一个像素都没动」基本就等于没按到。
        旧逻辑要等 9+8=17 秒才判失败，期间一次都不补点 ——
        表现就是「第一次点不到，第二次才好」。

        但确认窗口不能短：广告请求+加载本身就要 3~8 秒。短了会把
        "正在加载"误判成"没点到"，然后在几秒内连点好几次（反而更糟）。

        第 2 次会换一种点击方式重试（silent 点不动时多半是窗口没拿到
        输入焦点，flash 会短暂置前一下，代价是抢一次焦点）。

        返回 (是否被接受, 当前状态, 图)。
        """
        st, img = "SHOP", base
        self.deferred_out = False       # 这次"没点成"是不是因为你在用电脑

        def stalled():
            cap = getattr(self.gw, "_cap", None)
            return bool(self.gw.bg and cap is not None and cap.stall() > CAP_STALL_SEC)

        attempt, defer_left = 0, 6      # "你在忙"让过的最多次数（不占 CLICK_TRIES）
        deferred_prev = False
        while attempt < CLICK_TRIES:
            attempt += 1
            if attempt > 1:
                if self.gw.bg and not deferred_prev:
                    before = self.gw._click_mode
                    self.gw.escalate_click()
                    if self.gw._click_mode != before:
                        log(f"  点击方式换了：{before} -> {self.gw._click_mode}")
                log("  补点一次")
                time.sleep(0.4)
                # 补点前必须先用**新抓的一帧**确认还停在商店页。
                # 广告请求慢的时候，第一次点击其实已经生效了，只是画面还没变
                # （4 秒确认窗口看不到），这时补点会按在**广告页面**上 ——
                # 那个坐标正好压在广告视频里，视频可点 -> 弹出「立即开玩」，
                # 游戏还会判「广告没看完就关了」->「暂未获得奖励」。
                img2 = self.frame()
                r2 = self.det.analyze(img2)
                if r2["state"] not in ("SHOP", "SHOP_EMPTY"):
                    log(f"  补点前画面已经离开商店页（{r2['state']}）-> 说明第一下生效了，"
                        f"不再补点")
                    return True, r2["state"], img2
            deferred_prev = False
            self.click(bx, by)
            self.last_click_at = time.time()
            if self.dry:
                return True, st, base
            if getattr(self.gw, "_click_deferred", False):
                # 你在打字/动鼠标 -> 主动让过了。**不能算"点不动"**，
                # 更不能因此升档到 flash（那才真会抢焦点）。
                attempt -= 1
                defer_left -= 1
                deferred_prev = True
                if defer_left <= 0:
                    log("  你一直在用电脑，这次先不点了（等你不用了再点，不算失败）")
                    self.deferred_out = True
                    return False, st, base
                log(f"  这一下为了不打断你，先让过了，等会儿再点（还能让 {defer_left} 次）")
                time.sleep(2.0)
                continue
            if getattr(self.gw, "_click_skipped", False):
                log("  这一下被别的窗口挡住、没有按下去")
                if attempt < CLICK_TRIES:
                    continue
                return False, st, base
            hit_ok = getattr(self.gw, "_last_hit_ok", True)
            t0 = time.time()
            while time.time() - t0 < CLICK_CONFIRM_SEC:
                time.sleep(0.33)
                img = self.frame()
                r = self.det.analyze(img)
                st = r["state"]
                self.last_r = r
                d = self._frame_diff(base, img)
                # 顶部冒出了胶囊提示（正在加载广告 / 广告没加载出来）：
                # 这才是"点到了但还没播"的主要信号 —— 广告请求 3~8 秒起步，
                # 光看"画面有没有换"会误判成没点到，然后补点打到广告页面上。
                ps, rxy = self.pill_status(img)
                if ps == "fail":
                    log("  顶部弹出「广告没加载出来，请稍后再试」-> 这一下没拿到广告")
                    r["retry_xy"] = rxy
                    self.last_r = r
                    return True, "AD_FAIL", img
                if ps == "loading" and st in ("SHOP", "SHOP_EMPTY"):
                    # 主循环紧接着还会打一行「点击已生效…」，这里只留细节
                    dbg("  顶部出现胶囊提示（广告正在加载）-> 点击已生效，不再补点")
                    return True, "AD_LOADING", img
                if st not in ("SHOP", "SHOP_EMPTY") or d >= CLICK_NO_RESP_DIFF:
                    if attempt > 1:
                        log(f"  补点被接受了（{st}，画面变化 {d:.1f}）")
                    return True, st, img
                if stalled():
                    log("  [警告] 抓帧已停更，看不到画面变化，不再盲补点，按原逻辑继续等")
                    return True, st, img

            # 这一轮确认下来，画面一个像素都没动
            if attempt < CLICK_TRIES:
                if not hit_ok:
                    log(f"  这一下按在了 {self.gw._who(self.gw._last_hit)} 上"
                        f"（游戏被窗口挡着，置顶没赶上）-> 换方式补点")
                else:
                    log(f"  点击后 {CLICK_CONFIRM_SEC:.0f}s 画面只有按钮反馈、没有真换页"
                        f"（广告没起来）-> 换方式补点")
        return False, st, img

    def frame(self):
        if not self.gw.bg and not self.gw.is_foreground():
            self.gw.activate()
        t0 = time.time()
        img = self.gw.grab()
        dt = time.time() - t0
        if dt > 2.0:
            # 正常 15ms；超过 2s 只可能是显示器/显卡停止呈现或系统被冻结，
            # 后面所有基于"时间差"的判断都会失真，必须留痕。
            log(f"  [警告] 这次抓帧耗时 {dt:.1f}s（正常 0.02s），画面可能已冻结")
        sz = img.size
        if sz != getattr(self, "_last_size", None):
            if getattr(self, "_sized_once", False):
                log(f"  窗口尺寸变了 -> {sz[0]}x{sz[1]}，已按新尺寸重新适配")
            self._last_size, self._sized_once = sz, True
        return img

    def rescue_modal(self, img, r):
        """处理「暂未获得奖励」弹窗，返回 True 表示还有得救（调用方继续轮询）。

        这个弹窗只在「广告没看完就点了关闭」时出现。它挡住整个广告层，
        点右上角关闭是没用的 —— 只有「继续观看」（接着播完拿奖励）
        或「放弃奖励」（直接退广告层）能走出去。

        **动手前必须用新抓的一帧再确认弹窗还在**：调用方手里那帧可能已经
        过了半秒，弹窗一旦消失，屏幕正中就是广告视频 —— 那一下会点在广告
        素材上（弹出「立即开玩」），等于又一次误触。
        """
        fresh = self.frame()
        r2 = self.det.analyze(fresh)
        if r2["state"] != "MODAL":
            log(f"   弹窗已经消失（当前 {r2['state']}）-> 这一下不点了")
            return True
        img, r = fresh, r2

        if self.modal_fix < MODAL_MAX_RESUME:
            bx, by = r.get("modal_btn") or self.close_xy(img)
            credit = getattr(self, "cta_credit", 0)
            if credit > 0:
                # 这个弹窗是我们为退出「立即开玩」主动点关闭引出来的，
                # 不占「继续观看」的重试额度（否则误触几次就轮到「放弃奖励」）
                self.cta_credit = credit - 1
                log(f"   弹窗「暂未获得奖励」（刚才点关闭引出来的）-> "
                    f"点「继续观看」({bx},{by})")
            else:
                self.modal_fix += 1
                log(f"   弹窗「暂未获得奖励」（关闭点早了）-> 点「继续观看」({bx},{by})"
                    f" 第 {self.modal_fix}/{MODAL_MAX_RESUME} 次")
            self.snap(f"modal{self.modal_fix}", img)
            self.click(bx, by)
            # 弹窗要点 0.3~1s 才会消失，等它真的没了再回到主循环；
            # 否则下一帧还认成弹窗，会把"已生效"错记成"又失败一次"。
            for _ in range(6):
                time.sleep(0.5)
                if self.det.analyze(self.frame())["state"] != "MODAL":
                    return True
            return True
        gx, gy = r.get("modal_giveup") or self.close_xy(img)
        log(f"   「继续观看」点了 {MODAL_MAX_RESUME} 次还是弹窗 -> 点「放弃奖励」"
            f"({gx},{gy})，这轮奖励不要了，先退出广告层")
        self.snap("modal_giveup", img)
        self.click(gx, gy)
        time.sleep(1.2)
        return False

    def cta_playing(self, img):
        """落地态（AD_CTA）里，广告还在不在推进？还活着就**绝不点关闭**。

        为什么不能只看单帧帧差（2026-12-05 15:42 实跑暴露）：
          点「关闭」->「继续观看」之后，视频其实已经在接着播了，只是 TapTap
          卡片还挂着，状态依然是 AD_CTA。这种画面里视频动得**很轻** ——
          实测 154235 vs 154237（相隔 2s）：整帧差 0.72、视频主区 1.06、
          倒计时区 0.63。旧阈值 0.6 正好卡在中间，于是"在播/静止"来回翻，
          每翻到一次静止就点一次关闭：15:42:38~15:43:08 白点 4 次「关闭」、
          白弹 4 次「暂未获得奖励」，多花 26 秒。

        现在用 PlayWatch 的两个信号（任一成立就算活着）：
          * 画面在动      -> 视频在播
          * 倒计时在跳    -> 静态素材也在推进（第四轮就是这么被误判的：
            整段广告是一张不动的图，只有左上角「N 秒后可获得奖励」在减，
            整帧差 0.00x 跟真冻住一样，于是 8 秒就被判"冻住"点了关闭，
            白弹一次「暂未获得奖励」再多点一次「继续观看」）
        两个都不动、连续 CTA_FROZEN_SEC 秒 -> 才算真冻住 -> 才点关闭。
        """
        p = self.feed_frame(img, "AD_CTA")
        self.cta_last_diff = p.move
        self.cta_last_tick = p.tick
        return p.alive(CTA_FROZEN_SEC)

    def _dismiss_cta(self, img, r=None):
        """广告视频被点开后的落地态（「立即开玩」）：直接点右上「关闭」退出。

        为什么点关闭、而不是去视频里点一下：
          * 误触点可能在视频**任何**位置，青色药丸「立即开玩>」也跟着乱跑，
            "避开药丸点旁边的空白"没法给出固定坐标；实测在落地态里点视频，
            有的位置反而再弹一次「立即开玩」。
          * 「关闭」位置是固定的（右上角），而且游戏自己留了后路：没看完就关
            -> 弹「暂未获得奖励」-> 点「继续观看」-> 接着播、倒计时照走。
            那个弹窗就是 rescue_modal 在处理的，比本功能早就有。

        返回 True = 已经点过（或还在等下一个状态），调用方继续轮询；
        返回 False = 试满 CTA_CLOSE_TRIES 次还没退掉，先别管它。
        """
        if self.cta_fix >= CTA_CLOSE_TRIES:
            return False
        self.cta_fix += 1
        cx, cy = self.close_xy(img)
        log(f"   [落地] 真冻住了（连续 {CTA_FROZEN_SEC:.0f}s 画面零变化、"
            f"倒计时也不动，最近帧差 {self.cta_last_diff:.2f}）"
            f"-> 点右上「关闭」({cx},{cy}) 退出"
            f"（第 {self.cta_fix}/{CTA_CLOSE_TRIES} 次，匹配={self.close_score:.2f}"
            f"({self.close_src})）")
        self.snap(f"cta{self.cta_fix}", img)
        self.click(cx, cy)
        # 关掉之后的下场只有三种，等 2.4s 看清是哪一种：
        #   MODAL  = 没看完，游戏弹「暂未获得奖励」-> 下一帧走 rescue_modal 点「继续观看」
        #   AD     = 视频接着播了
        #   SHOP / REWARD = 广告层已经退出
        t0 = time.time()
        while time.time() - t0 < CTA_CLOSE_WAIT:
            time.sleep(0.4)
            st = self.det.analyze(self.frame())["state"]
            if st in ("MODAL", "AD", "SHOP", "SHOP_EMPTY", "REWARD"):
                if st == "MODAL":
                    # 这个弹窗是**我们自己**点关闭引出来的（不是点早了误判），
                    # 记一笔额度给 rescue_modal 抵掉 —— 否则一轮里误触几次
                    # 「立即开玩」，到第 3 次就会去点「放弃奖励」，白丢奖励。
                    self.cta_credit = getattr(self, "cta_credit", 0) + 1
                    # rescue_modal 下一帧会打带坐标的那一行，这里只说结论
                    dbg("   「立即开玩」页面已退出（弹出「暂未获得奖励」）"
                        "-> 点「继续观看」接着播")
                else:
                    log(f"   「立即开玩」页面已退出（当前 {st}）")
                return True
        log("   点了「关闭」但这个页面还在，下一轮再试"
            + ("（这次是最后一次）" if self.cta_fix >= CTA_CLOSE_TRIES else ""))
        return True

    def _on_load_fail(self, img, retry_xy=None):
        """「广告没加载出来，请稍后再试」：点「重试」再来一次。

        返回 False 表示连续失败到上限，调用方应当停手。
        连续 3 次都是这个提示，基本就是网络断了 / 游戏卡住了，
        再点也是白点，所以直接停下并让用户去重启游戏、查网络。
        """
        self.load_fail += 1
        self.snap(f"loadfail{self.load_fail}", img)
        if self.load_fail >= LOAD_FAIL_MAX:
            log(f"  [失败F] 广告已经连续 {self.load_fail} 次没加载出来"
                f"（每次都是「广告没加载出来，请稍后再试」）")
            return False
        if retry_xy:
            log(f"   广告没加载出来（第 {self.load_fail}/{LOAD_FAIL_MAX} 次）-> "
                f"点「重试」({retry_xy[0]},{retry_xy[1]}) 再来一次")
            time.sleep(LOAD_FAIL_RETRY_GAP)
            self.click(*retry_xy)
            # 等界面有点反应（重试按钮消失 / 开始转圈），别把"刚点完"当成"又失败"
            t0 = time.time()
            while time.time() - t0 < 5.0:
                time.sleep(0.4)
                st = self.det.analyze(self.frame())["state"]
                if st != "AD_FAIL":
                    log(f"   重试已生效（当前 {st}）")
                    break
            return True
        log(f"   广告没加载出来（第 {self.load_fail}/{LOAD_FAIL_MAX} 次）-> "
            f"重新点一次「看广告领取」")
        time.sleep(LOAD_FAIL_RETRY_GAP)
        return True

    def wait(self, states, timeout, last=None, close_reward=False):
        """轮询直到出现 states 中的任一状态。
        last 传已知的当前状态，避免第一帧把刚记录过的状态重复打一遍；
        close_reward=True 时，途中冒出的奖励页会被顺手点掉，不会干等着卡住。"""
        if isinstance(states, str):
            states = (states,)
        t0 = time.time()
        st, img = None, None
        covered_at = None
        reward_fix = 0
        if last:
            STATE_LOG.assume(last)      # 已知状态，别当新状态再打一遍
        while time.time() - t0 < timeout:
            if key_down(VK_F8) or key_down(VK_ESC):
                return "STOP", None
            img = self.frame()
            r = self.det.analyze(img)
            self.last_r = r
            self.feed_frame(img, r["state"])
            st = r["state"]
            STATE_LOG.note(st, r, self.det.t_rwd.th)

            # 等商店页的路上遇到奖励页：那是上一轮的广告终于播完了，顺手关掉
            # （只认「奖励已获得」五个字，青色兜底分不算数）
            if (close_reward and st == "REWARD" and "REWARD" not in states
                    and r.get("rs", 0) >= self.det.t_rwd.th):
                reward_fix += 1
                if reward_fix > 3:
                    log("   ！奖励页反复出现，点不掉，停手")
                    return "REWARD", img
                cx, cy = self.close_xy(img)
                log(f"   途中遇到奖励页（多半是上一轮广告晚到），点「关闭」({cx},{cy})")
                self.snap("side_reward", img)
                self.click(cx, cy)
                time.sleep(1.5)
                continue

            # 路上遇到「暂未获得奖励」弹窗：先救一把（点继续观看），别干等
            if st == "MODAL" and "MODAL" not in states:
                self.rescue_modal(img, r)
                continue

            # 广告视频被点开（视频暂停）-> 点关闭退出，否则会一直静止到超时。
            # 但如果画面在动，说明视频其实在接着播（卡片只是还挂着），别打断它。
            if st == "AD_CTA" and "AD_CTA" not in states and not self.cta_playing(img):
                if self._dismiss_cta(img, r):
                    continue

            # 「广告没加载出来，请稍后再试」-> 交给主循环重新点，别在这儿干等
            if st == "AD_FAIL" and "AD_FAIL" not in states:
                return "AD_FAIL", img

            if st == "COVERED" and not self.gw.bg:
                if covered_at is None:
                    covered_at = time.time()
                elif time.time() - covered_at > 3:
                    log("   !! 游戏窗口被别的窗口挡住了，正在重新置前")
                    self.gw.activate()
                    covered_at = time.time()
            if st in states:
                return st, img
            time.sleep(POLL)
        return st, img

    def wait_ad_start(self, timeout):
        """点击后等广告起播，返回 (结果, 最后状态, 图)。

        结果取值：
          "AD" / "REWARD"  —— 已经起播（或直接到了奖励页）
          "LOADING"        —— 已经离开商店页，但还没进入播放（多半在网络加载）
          "NO_RESPONSE"    —— 全程停在商店页，按钮确实没反应
          "STOP"           —— 用户按了停止键

        关键：判断"点击有没有生效"要看**有没有离开过商店页**，
        而不是看 9 秒后那一瞬间是什么状态。网络慢时画面会先进 OTHER（灰屏加载），
        这本身就证明点击生效了，不能再判成失败。"""
        t0 = time.time()
        st, img, left_shop = "SHOP", None, False
        while time.time() - t0 < timeout:
            if key_down(VK_F8) or key_down(VK_ESC):
                return "STOP", "STOP", None
            img = self.frame()
            r = self.det.analyze(img)
            self.last_r = r
            self.feed_frame(img, r["state"])
            st = r["state"]
            STATE_LOG.note(st, r, self.det.t_rwd.th)
            if st in ("AD", "REWARD"):
                return st, st, img
            # 顶部胶囊提示（跟点击前的商店页逐像素比出来的）：
            #   有新的橙色「重试」= 广告没加载出来 -> 回主循环重点一次
            #   只有「取消」+ 转圈   = 还在加载     -> 算点击生效，安心等
            if st in ("SHOP", "SHOP_EMPTY"):
                ps, rxy = self.pill_status(img)
                if ps == "fail":
                    log("  顶部弹出「广告没加载出来，请稍后再试」")
                    r["retry_xy"] = rxy
                    return "FAIL", "AD_FAIL", img
                if ps == "loading":
                    log("  顶部出现「正在加载广告…」胶囊：点击已生效，视频正在加载")
                    return "LOADING", "AD_LOADING", img
            # 看到「广告播放中…」就说明点击**已经被接受**了，只是视频还在加载。
            # 立刻返回，别在这里空耗 9 秒 —— 加载经常要 10~40 秒。
            if st == "AD_LOADING":
                log("  出现「广告播放中…」提示：点击已生效，视频正在加载")
                return "LOADING", st, img
            # 「广告没加载出来，请稍后再试」-> 这一下不算"点到了"，要回去重点
            if st == "AD_FAIL":
                log("  弹出「广告没加载出来，请稍后再试」：这一下没拿到广告")
                return "FAIL", st, img
            # 广告已经被点开（视频暂停在落地态）-> 点关闭退出，没看完的话
            # 会弹「暂未获得奖励」，下一帧由下面的 MODAL 分支点「继续观看」。
            # 画面在动就别打断（那是"继续观看"之后其实已经在播了）。
            if st == "AD_CTA":
                if not self.cta_playing(img) and self._dismiss_cta(img, r):
                    left_shop = True
                    continue
            # 「暂未获得奖励」（多半是刚从落地态点关闭出来）-> 点「继续观看」接着播
            if st == "MODAL":
                if self.rescue_modal(img, r):
                    continue
            if st not in ("SHOP", "SHOP_EMPTY"):
                left_shop = True
            time.sleep(POLL)
        return ("LOADING" if left_shop else "NO_RESPONSE"), st, img

    # ---------------- 广告看护 ----------------
    def watch_ad(self, t_click, budget=AD_HARD_TIMEOUT):
        gw = self.gw
        last_move = time.time()
        rescued = False
        cta_gave_up = False
        cta_playing_logged = False   # 「落地态其实在播」这句只打一次
        play_logged = False          # 「视频正在播放」这句每轮只打一次
        play_since = 0.0             # 进入广告层的第一帧（▶ 的观察窗口从这里起算）
        shop_hits = 0                # 连续几帧确认"真的回到商店页了"
        shop_prev = None             # 上一帧那个按钮的归一化中心（看它挪不挪位）
        load_noted = 0.0             # 上次打「仍在缓冲」的时刻（限流用）
        hits = 0                 # 「奖励已获得」连续认到的帧数
        fg0 = gw.fg()
        while True:
            if key_down(VK_F8) or key_down(VK_ESC):
                return "STOP"
            img = self.frame()
            r = self.det.analyze(img)
            st, now = r["state"], time.time()
            self.last_r = r          # 供主流程日志引用（否则会拿到进入广告时那一帧）
            pw = self.feed_frame(img, st)

            # 第一次确认"视频真的动起来了"就打一句（每轮一次）。
            # 为什么放在这里而不是点完按钮那里：视频有可能秒开（那时根本没有
            # 「正在缓冲」那一行），也可能缓冲十几秒才动；靠"画面在动/秒数在跳"
            # 判断，比依赖某个界面元素稳。这样每一轮的日志形状也就一致了。
            # ※ AD_LOADING 也算：这一款广告开头会挂着「广告播放中…」胶囊，
            #   实测能挂十几秒（第 1 轮 19s），期间画面其实已经在播了。
            #   describe() 只认"画面在动 / 秒数在跳"，真缓冲时打不出来。
            # ※ 不能用"连续两帧都在动"（旧写法）：动得轻的素材帧差会在 0.15
            #   上下抖，一帧掉下去计数就归零、再也攒不满 —— 于是"有的轮有、
            #   有的轮没有"（2026-12-05 19:01 第 4 轮整轮漏打）。改成：
            #   进来满 2s + 最近 1.6s 内确实有过变化。切页那一帧（帧差 47）
            #   之后再没有变化的话，1.6s 窗口早就过期了，不会误报。
            if (pw is not None and not play_logged
                    and st in ("AD", "AD_CTA", "AD_LOADING")):
                if play_since == 0.0:
                    play_since = now
                if now - play_since >= 2.0 and pw.alive(1.6) and pw.describe():
                    play_logged = True
                    log("  ▶ " + pw.describe())

            # 弹窗：广告没看完就被关了（本脚本点得太早，或广告自己出的）。
            # 它把背景压暗，绝不能当成"广告还在放"—— 那份"静止"会一直耗到硬超时。
            if st == "MODAL":
                if self.rescue_modal(img, r):
                    hits = 0
                    last_move = time.time()
                    continue
                return "GAVE_UP"

            # 加载提示还在转圈：视频没起来，画面当然不动，绝不能算卡死。
            if st == "AD_LOADING":
                last_move = now
                if now - t_click > AD_HARD_TIMEOUT:
                    log(f"  [失败C] 视频加载 {now - t_click:.0f}s 仍未起播，放弃这轮")
                    self.snap("fail_loading", img)
                    return "TIMEOUT"
                # 缓冲久了一句话都不出，用户会以为脚本卡住了 —— 每 20s 报一次
                if now - t_click > 20 and now - load_noted > 20:
                    load_noted = now
                    log(f"   仍在缓冲（已 {now - t_click:.0f}s，画面还没动），"
                        f"最多等 {AD_HARD_TIMEOUT:.0f}s")
                time.sleep(POLL)
                continue

            # 「广告没加载出来，请稍后再试」-> 交给主循环点「重试」
            if st == "AD_FAIL":
                log("  [失败F] 广告没加载出来（广告层自己出的提示）")
                return "LOAD_FAIL"

            # 广告视频被点开后的落地态（「立即开玩」）。
            # 先分清两种情况（实测 15:20 打转 8 轮的教训）：
            #   a) 画面在动 = 视频其实在接着播，只是 TapTap 卡片还挂着
            #      -> **绝对不要点关闭**，那等于每 6 秒把广告打断一次；
            #   b) 画面真静止 = 视频暂停了 -> 点关闭退出，没看完会弹
            #      「暂未获得奖励」，下一帧 MODAL 分支点「继续观看」接着播。
            # ※ 这里**不能 continue**：AD_CTA 也刷新 last_move（防误判卡死），
            #   要是再直接 continue，下面的硬超时永远走不到 —— 关不掉就死循环。
            if st == "AD_CTA":
                last_move = now            # 别让"静止"计时跑起来
                if self.cta_playing(img):
                    # 还没到"真冻住"：要么视频在播（含动得极轻的那种），
                    # 要么是静态素材、只有秒数在跳，要么只是刚进落地态、
                    # 8 秒冻结窗口还没走完 —— 都别点。
                    if not cta_playing_logged:
                        why = self.play.describe()
                        if why:
                            cta_playing_logged = True
                            # 每一轮广告都可能命中（广告素材里常有青色块），
                            # 但结论都是"什么也没做"，正常跑没必要刷这一行
                            dbg(f"   [落地] 这个页面还在，但{why} -> 不打断它")
                    hits = 0
                elif self._dismiss_cta(img, r):
                    hits = 0
                elif not cta_gave_up:
                    cta_gave_up = True
                    log(f"  [落地] 点了 {CTA_CLOSE_TRIES} 次「关闭」这个页面还在，"
                        f"先继续等（不点 TapTap 卡片、不点「放弃奖励」）")

            # 只有「奖励已获得」这五个字连续两帧都对上，才允许去点「关闭」。
            # 广告素材里的青色块能把状态顶到 REWARD，但文字分上不去，卡在这里。
            if st == "REWARD" and r.get("rs", 0) >= self.det.t_rwd.th:
                hits += 1
                if hits >= REWARD_CONFIRM:
                    return "REWARD"
            else:
                hits = 0

            # 真的回到商店页了？**不能单帧判**。
            # 2026-12-05 19:02 连报三轮「[失败] 广告未正常结束（SHOP_BACK）」，
            # 而日志里紧跟着又是 AD_CTA / OTHER，广告明明还在播 —— 原因是
            # analyze 认商店页的唯一依据是"画面中部有一块橙色宽条"，而游戏
            # 广告素材里几乎必然有橙色按钮/标语条，一帧命中就被判成"播完了"。
            # 真商店页有两个死特征，三个条件都满足、并连续 3 帧才算：
            #   1) 这一帧**没有**播放信号（画面不动、秒数也不跳）—— 广告是动的
            #   2) 按钮位置和刚才点下去的那个按钮对得上（差 < 5% 屏宽）
            #      —— 广告里的橙色块会跟着画面跑，对不上
            #   3) 连续 3 帧（约 1.5s）都这样 —— 商店页是死页面，多等这 1.5s
            #      没有任何代价；真正的结束路径是先出奖励页，走不到这里
            if st == "SHOP":
                b = r.get("btn")
                quiet = pw is None or not pw.alive(1.6)
                c = None
                if b:
                    c = (b[4] / max(img.width, 1), b[5] / max(img.height, 1))
                anchor = getattr(self, "shop_anchor", None)
                if anchor and c:
                    ok_pos = (abs(c[0] - anchor[0])
                              + abs(c[1] - anchor[1])) < 0.05
                elif c and shop_prev:
                    # 没有锚点（从广告层里补看护进来的）：退一步只要求它别动 ——
                    # 商店页是死页面，广告素材里的橙色块会跟着画面跑。
                    ok_pos = (abs(c[0] - shop_prev[0])
                              + abs(c[1] - shop_prev[1])) < 0.01
                else:
                    ok_pos = c is not None    # 第一帧先收下，下一帧再比
                shop_prev = c
                if b and quiet and ok_pos:
                    shop_hits += 1
                    if shop_hits >= 3:
                        return "SHOP_BACK"
                else:
                    if shop_hits:
                        dbg(f"   [商店页?] 数到 {shop_hits} 帧又断了："
                            f"画面{'还在动' if not quiet else '不动'}"
                            f"、按钮位置{'对得上' if ok_pos else '对不上'}"
                            f" -> 那是广告素材里的橙色块，继续看广告")
                    shop_hits = 0

            # 画面在动、或左上角秒数在跳 -> 广告还在正常推进。
            # ※ 不能只用像素：静态素材整段不动，只有秒数在减，光看画面
            #   20 秒后就会误判成「卡死」去点关闭（第四轮实测）。
            if pw is not None and pw.alive(1.5):
                last_move = now

            idle = now - last_move
            total = now - t_click

            # 只在真正播放中判卡死：OTHER 是加载/过渡画面，静止是正常的，
            # 对它用 AD_STUCK_TIMEOUT 会把"网络慢"误杀成"卡死"。
            # 「青色兜底认出来的奖励页」也算进来：真静止 20s 说明它确实是结束页。
            frozen = st == "AD" or (st == "REWARD" and r.get("rs", 0) < self.det.t_rwd.th)
            if frozen and idle > AD_STUCK_TIMEOUT and not rescued:
                log(f"  [失败B] 画面和倒计时都已 {idle:.0f}s 没变化，判为卡死，"
                    f"点关闭退出")
                self.snap("fail_stuck", img)
                self.click(*self.close_xy())
                rescued = True
                last_move = time.time()

            if total > budget:
                log(f"  [失败C] 广告已 {total:.0f}s 仍未结束，强制退出")
                self.snap("fail_timeout", img)
                self.click(*self.close_xy())
                time.sleep(1.2)
                return "TIMEOUT"

            if st == "OTHER" and idle > UNKNOWN_STUCK:
                p = self.snap("unknown", img)
                log(f"  [失败D] 未知界面停留 {idle:.0f}s，停手。截图 {p}")
                beep(3)
                return "UNKNOWN"

            time.sleep(POLL)

    def leave_reward(self, img=None):
        """奖励页 -> 点右上「关闭」-> 等回商店页。
        返回 "SHOP" / "FAIL" / "STOP" / "BACK_TO_AD"（关闭后弹出了「暂未获得奖励」，
        说明刚才那帧奖励页是假象，广告其实还没看完，得回去接着看）。"""
        gw = self.gw
        img = img if img is not None else gw.grab()
        cx, cy = self.close_xy(img)
        rw = getattr(self, "last_r", {}) or {}
        log(f"  广告完成：「奖励已获得」{rw.get('rs', 0):.2f} @ {rw.get('rs_xy')}"
            f"  ->  点「关闭」({cx},{cy}) 匹配={self.close_score:.2f}({self.close_src})")
        self.snap("reward", img)
        self.click(cx, cy)
        st3, _ = self.wait(("SHOP", "MODAL"), REWARD_LEAVE_TIMEOUT, last="REWARD")
        if st3 == "STOP":
            return "STOP"
        if st3 == "MODAL":
            return "BACK_TO_AD"
        if st3 != "SHOP":
            log(f"  点关闭后未回商店（{st3}），补点一次")
            self.click(cx, cy)
            st3, _ = self.wait(("SHOP", "MODAL"), 8)
            if st3 == "STOP":
                return "STOP"
            if st3 == "MODAL":
                return "BACK_TO_AD"
        if st3 != "SHOP":
            self.snap("fail_leave", gw.grab())
            return "FAIL"
        return "SHOP"

    # ---------------- 主循环 ----------------
    def check_shop_at_start(self):
        """开跑前先看一眼：现在到底在不在「看广告」商店页。

        为什么要有这一句：以前是按 90s 超时后含糊地报「未能进入商店页」，
        然后去点界面上的「关闭」位置 —— 在主城/战斗界面里那就是在乱点。
        现在开跑就把话说明白，而且**只有确认在广告层里**才动手；
        别的界面一律等用户自己切过去，不碰鼠标。
        """
        try:
            r = self.det.analyze(self.frame())
        except Exception as e:
            dbg(f"开跑自检抓帧失败：{type(e).__name__}: {e}")
            return None
        self.last_r = r
        st = r["state"]
        if st in ("SHOP", "SHOP_EMPTY"):
            return st

        hint = {
            "OTHER": "画面不是商店页（多半在主城 / 战斗 / 其他界面）",
            "COVERED": "游戏窗口被别的窗口挡住了",
            "AD": "正在放广告",
            "AD_CTA": "停在广告的「立即开玩」落地页",
            "REWARD": "停在广告奖励页",
            "MODAL": "有个「暂未获得奖励」弹窗",
            "AD_LOADING": "广告正在加载",
            "AD_FAIL": "广告没加载出来",
        }.get(st, f"当前界面是 {st}")
        log(f"!! 开跑时不在「看广告」商店页：{hint}"
            f"（state={st} 左亮度={r['left_mean']:.1f}）")

        if st not in ("OTHER", "COVERED"):
            log("   这一轮广告脚本会先处理完，之后回商店页正常开始")
            return st

        log("   脚本不会去点界面（避免误触），请手动切到能看见「看广告领取」"
            "按钮的那一页；切过去就自动开始")
        t0, noted = time.time(), 0.0
        while time.time() - t0 < 180:
            if key_down(VK_F8) or key_down(VK_ESC):
                return "STOP"
            time.sleep(1.0)
            st = self.det.analyze(self.frame())["state"]
            if st in ("SHOP", "SHOP_EMPTY"):
                log(f"   到商店页了（等了 {time.time() - t0:.0f}s），开始")
                return st
            if st not in ("OTHER", "COVERED"):
                log(f"   画面变成了 {st}，交给主流程")
                return st
            waited = time.time() - t0
            if waited - noted >= 30:
                noted = waited
                log(f"   还在等商店页…（已等 {waited:.0f}s，按 F8/ESC 可退出）")
        log("   等了 180s 还是没看到商店页，先按原流程跑 —— 注意它可能会去点界面")
        return None

    def run(self):
        gw = self.gw
        if gw.bg:
            log(f"模式 后台（WGC 抓帧）  点击方式={gw._click_mode}")
            gw._bg_selftest()
            if u32.IsIconic(gw.hwnd):
                log("!! 窗口是最小化状态：最小化时窗口不再渲染，后台也抓不到画面，"
                    "请先把它还原（遮住没关系，压扁到任务栏不行）")
        else:
            gw.activate()
        w, h = gw.size
        log(f"窗口 hwnd={gw.hwnd} 客户区={w}x{h}  管理员={'是' if is_admin() else '否'}")
        log(f"归档 {self.outdir}   停止键 F8 / ESC")
        log(f"日志 {os.path.abspath(LOG) if LOG else '（未启用）'}")
        log("看/复制：鼠标拖选即可，右键复制；选中期间本窗口会暂停输出，按 ESC 恢复")

        ar = w / max(h, 1)
        if w < 800 or h < 450:
            log(f"!! 窗口偏小（{w}x{h}）：界面元素会挤在一起，建议拉到 1000x560 以上")
        elif abs(ar - 16 / 9) > 0.28:
            log(f"!! 长宽比 {ar:.2f} 与 16:9 差得多，游戏两侧/上下可能有黑边，识别按比例自适应但会慢一点")

        if not is_admin():
            log("!! 非管理员运行：点击大概会被系统拦截，建议用「以管理员身份运行」启动")

        if self.check_shop_at_start() == "STOP":
            log("收到停止键")
            return

        while self.done < self.max_rounds:
            if key_down(VK_F8) or key_down(VK_ESC):
                log("收到停止键")
                break
            self.modal_fix = 0
            self.cta_fix = 0
            self.cta_credit = 0
            self.cta_moved_at = 0.0
            self.cta_last_diff = 0.0
            self.cta_last_tick = 0.0
            self.play.reset()
            self._fed_img = None

            # 1. 等商店页（SHOP_EMPTY = 页面在、但「看广告领取」已不是橙色）
            #    close_reward：路上如果冒出奖励页（上一轮广告晚播完了），顺手关掉
            st, img = self.wait(("SHOP", "SHOP_EMPTY"), SHOP_WAIT,
                                close_reward=True)
            if st == "STOP":
                break
            if st == "AD_FAIL":
                # 「广告没加载出来，请稍后再试」：点「重试」再来一次；
                # 连续 3 次都这样就是网络/游戏的问题了，停手并提示。
                if not self._on_load_fail(img, self.last_r.get("retry_xy")):
                    log("  请**重启游戏**或**检查网络连接**后再运行脚本。")
                    self.snap("load_fail_stop", img)
                    beep(4)
                    break
                time.sleep(1.0)
                continue
            if st == "SHOP_EMPTY":
                still = 0
                for _ in range(3):
                    time.sleep(0.5)
                    if self.det.analyze(gw.grab())["state"] == "SHOP_EMPTY":
                        still += 1
                if still >= 3:
                    self.snap("shop_empty", gw.grab())
                    log("商店页还在（「免广告卡」认到了），但「看广告领取」已经不是橙色 ——")
                    log("今日次数大概率已用完，停手。")
                    beep(3)
                    break
                continue
            if st != "SHOP":
                # 没回商店。分两种情况，别一上来就点关闭：
                #   1) 广告层还活着（在播 / 弹窗挡着）-> 看护到「奖励已获得」再关，
                #      盲目点关闭正是「暂未获得奖励」弹窗的成因
                #   2) 别的界面（黑屏/灰屏/被盖住）-> 才按老办法点关闭退出
                log(f"未能进入商店页（当前 {st}）")
                self.snap("not_shop", img)
                if st in ("AD", "MODAL", "REWARD", "AD_CTA"):
                    log("  画面还在广告层里，先看护到「奖励已获得」（弹窗会自动点继续观看）")
                    rz = self.watch_ad(time.time(), budget=90)
                    if rz == "SHOP_BACK":
                        log("  已自行回到商店页")
                        continue
                    if rz == "STOP":
                        break
                    if rz == "REWARD":
                        lv = self.leave_reward()
                        if lv == "STOP":
                            break
                        if lv == "BACK_TO_AD":
                            # 又弹窗了（奖励页是假象）：回主循环开头，那边会接着救
                            continue
                        if lv == "SHOP":
                            self.done += 1
                            self.fail = 0
                            self.load_fail = 0
                            self.round_tries = 0
                            log(f"  ✓ 第 {self.done} 轮完成（补收的一次广告）")
                            time.sleep(max(self.gap, 1.5))
                            continue
                log("  尝试点「关闭」退出广告层")
                if self.det.analyze(gw.grab())["state"] == "SHOP":
                    log("  画面已经是商店页了，不用再点")
                    continue
                self.click(*self.close_xy())
                time.sleep(2)
                st, img = self.wait(("SHOP", "SHOP_EMPTY"), 10, close_reward=True)
                if st == "STOP":
                    break
                if st != "SHOP":
                    self.fail += 1
                    log(f"仍不在商店页，失败 {self.fail}/{MAX_CONSEC_FAIL}")
                    if self.fail >= MAX_CONSEC_FAIL:
                        log("连续失败过多，停止（检查游戏是否在跑 / 今日次数是否用完）")
                        beep(3)
                        break
                    continue

            # 2. 定位按钮 + 二次校验
            r = self.det.analyze(img)
            bx, by = r["btn"][4], r["btn"][5]
            # 不能只看中心一个点：按钮中心正好是「看广告领取」白字，
            # 改成看整块填充里橙色像素的占比，稳定得多。
            ratio = btn_orange_ratio(img, r["btn"])
            if ratio < 0.30:
                log(f"按钮区域内橙色占比只有 {ratio:.0%}，不像「看广告领取」，跳过（防止误点「购买」）")
                time.sleep(1)
                continue

            if self.dry:
                self.snap("shop_dry", img)
                log(f"dry-run 识别成功：按钮 ({bx},{by})，不点击")
                break

            # 失败后会回到这里重试，done 没变 -> 以前会出现连着好几个"第 5 轮"，
            # 看着像计数坏了。把"第几次尝试"也带上就清楚了。
            self.round_tries += 1
            _try_n = ("" if self.round_tries == 1
                      else f"（第 {self.round_tries} 次尝试）")
            log(f"—— 第 {self.done + 1} 轮{_try_n}：点击「看广告领取」({bx},{by})")
            self.snap("shop", img)
            # 记下这个按钮的位置：广告播到一半，素材里的橙色宽条会被认成
            # 同一个按钮；拿位置一对就知道那是广告画面，不是商店页回来了。
            self.shop_anchor = r.get("btn_n")
            t0_round = time.time()
            self.set_base(img)      # 记下点击前的商店页顶部（用来发现胶囊提示）
            # ※ 这里**绝不能再自己 click 一下**：click_ad_and_confirm 的第一次
            #   尝试就是这一下点击。以前两处都写着 self.click(bx,by)，等于每轮
            #   点两下 —— 第一下把广告拉起来，第二下（被避让闸门推后 1.5s 之后）
            #   落在已经打开的**广告页面**上，正好压在广告视频里：
            #   视频被点会弹出「立即开玩」，游戏还会判「没看完就关了」，
            #   于是出现「暂未获得奖励」弹窗。两条 bug 其实是同一个根因。
            t_click = time.time()
            ok, st3, img = self.click_ad_and_confirm(bx, by, img)
            # 用"真正按下去的那一刻"计时（避让等待可能让上面那句早了 1 秒）
            t_click = getattr(self, "last_click_at", t_click)

            # 3. 这一下到底按到没有？按不到就当场补点（最大 2 次），
            #    别像以前那样干等 9+8 秒才发现「按钮没反应」。
            if not ok:
                if getattr(self, "deferred_out", False):
                    # 因为你在用电脑而没点成 —— 不该算"连点无效"，
                    # 否则你打个几分钟字，脚本就自己判定"没广告库存"停了。
                    log("  这一轮先不点了（你在用电脑），3s 后再看")
                    time.sleep(max(self.gap, 3))
                    continue
                self.fail += 1
                log(f"  [失败A] 换了 {CLICK_TRIES} 种方式点，画面始终没动，"
                    f"失败 {self.fail}/{MAX_CONSEC_FAIL}")
                self.snap("fail_no_ad", img)
                if self.gw.bg:
                    self.gw.escalate_click()
                if self.fail >= MAX_CONSEC_FAIL:
                    log("  连点无效：可能今日次数用完 / 无广告库存 / 窗口被挡住，停止")
                    beep(3)
                    break
                time.sleep(max(self.gap, 3))
                continue

            # 4. 广告是否真的打开
            #    判据是"有没有离开过商店页"，不是"9 秒那一帧是什么状态"。
            #    网络慢时画面会先进 OTHER（灰屏加载），那已经证明点击生效了。
            res2, st2 = ("AD", "AD")
            retried = False
            if st3 == "AD_FAIL":
                res2, st2 = "FAIL", st3
            elif st3 == "AD_LOADING":
                res2, st2 = "LOADING", st3
            elif st3 in ("AD", "REWARD"):
                res2, st2 = st3, st3
            else:
                res2, st2, img = self.wait_ad_start(ENTER_AD_TIMEOUT)
            if res2 == "STOP":
                break
            if res2 == "FAIL":
                # 「广告没加载出来，请稍后再试」-> 点重试；连续 3 次就停手
                if not self._on_load_fail(img, self.last_r.get("retry_xy")):
                    log("  请**重启游戏**或**检查网络连接**后再运行脚本。")
                    self.snap("load_fail_stop", img)
                    beep(4)
                    break
                res2, st2, retried = "LOADING", "AD_LOADING", True
            if res2 == "NO_RESPONSE":
                # 实测有过点完 13 秒才起播的，9 秒一刀切会误杀，再宽限一段
                log(f"  点击后 {ENTER_AD_TIMEOUT:.0f}s 画面仍在商店页，"
                    f"再观察 {ENTER_AD_GRACE:.0f}s 看广告是否迟到")
                res2, st2, img = self.wait_ad_start(ENTER_AD_GRACE)
                if res2 == "STOP":
                    break
            if res2 == "NO_RESPONSE":
                self.fail += 1
                log(f"  [失败A] 点击后 {time.time()-t_click:.0f}s 画面一直停在商店页，"
                    f"按钮没响应，失败 {self.fail}/{MAX_CONSEC_FAIL}")
                self.snap("fail_no_ad", img)
                # 后台模式下"投递消息"可能被目标窗口吞掉：按 cef -> 顶层 -> 置前 升级
                if self.gw.bg and self.gw._last_target:
                    self.gw.escalate_click()
                if self.fail >= MAX_CONSEC_FAIL:
                    log("  连点无效：可能今日次数用完 / 无广告库存，停止")
                    beep(3)
                    break
                time.sleep(max(self.gap, 3))
                continue
            if res2 == "LOADING":
                if retried:
                    log(f"  已点「重试」，继续等这轮广告起播（最多 {AD_LOAD_TIMEOUT:.0f}s）")
                elif st2 == "AD_LOADING":
                    log(f"  点击已生效：出现「广告播放中…」，视频正在缓冲"
                        f"（最多等 {AD_LOAD_TIMEOUT:.0f}s）")
                else:
                    log(f"  已离开商店页（{st2}）但广告还没起播，继续等加载"
                        f"（最多 {AD_LOAD_TIMEOUT:.0f}s）")
                st2, img = self.wait(("AD", "REWARD"), AD_LOAD_TIMEOUT)
                if st2 == "STOP":
                    break
                if st2 == "AD_FAIL":
                    if not self._on_load_fail(img, self.last_r.get("retry_xy")):
                        log("  请**重启游戏**或**检查网络连接**后再运行脚本。")
                        self.snap("load_fail_stop", img)
                        beep(4)
                        break
                    time.sleep(1.0)
                    continue
                if st2 in ("AD", "REWARD"):
                    self.load_fail = 0      # 真的播起来了 -> 连续失败计数清零
                if st2 not in ("AD", "REWARD"):
                    self.fail += 1
                    log(f"  [失败A] 加载 {AD_LOAD_TIMEOUT:.0f}s 仍未起播（{st2}），"
                        f"按「关闭」退出，失败 {self.fail}/{MAX_CONSEC_FAIL}")
                    self.snap("fail_load", img)
                    self.click(*self.close_xy(img))
                    if self.fail >= MAX_CONSEC_FAIL:
                        log("  连续失败过多，停止")
                        beep(3)
                        break
                    time.sleep(max(self.gap, 3))
                    continue

            # 4. 看护直到奖励页
            res = self.watch_ad(t_click)
            if res == "STOP":
                break
            if res == "LOAD_FAIL":
                # 广告层自己弹了「广告没加载出来」-> 点重试；3 次就停手
                if not self._on_load_fail(img, self.last_r.get("retry_xy")):
                    log("  请**重启游戏**或**检查网络连接**后再运行脚本。")
                    self.snap("load_fail_stop", img)
                    beep(4)
                    break
                time.sleep(1.0)
                continue
            if res != "REWARD":
                self.fail += 1
                log(f"  [失败] 广告未正常结束（{AD_RESULT_DESC.get(res, res)}），"
                    f"失败 {self.fail}/{MAX_CONSEC_FAIL}")
                if self.fail >= MAX_CONSEC_FAIL:
                    log("  连续失败过多，停止")
                    beep(3)
                    break
                time.sleep(self.gap)
                continue

            # 5. 奖励页 -> 点关闭 -> 回商店
            #    BACK_TO_AD = 点完关闭反而弹出「暂未获得奖励」：那帧奖励页是假象，
            #    广告其实没放完。回去接着看（弹窗会被自动点「继续观看」），别在这里空转。
            lv = "FAIL"
            for _try in range(2):
                lv = self.leave_reward()
                if lv != "BACK_TO_AD":
                    break
                log("  关闭后弹出「暂未获得奖励」：奖励页是假象，广告还没放完，回去接着看")
                rz = self.watch_ad(time.time(), budget=90)
                if rz == "STOP":
                    lv = "STOP"
                    break
                if rz != "REWARD":
                    lv = "FAIL"
                    break
            if lv == "STOP":
                break
            if lv != "SHOP":
                self.fail += 1
                log(f"  [失败] 无法返回商店（{lv}），失败 {self.fail}/{MAX_CONSEC_FAIL}")
                if self.fail >= MAX_CONSEC_FAIL:
                    log("  连续失败过多，停止")
                    beep(3)
                    break
                continue

            self.done += 1
            self.fail = 0
            self.load_fail = 0
            self.round_tries = 0
            log(f"  ✓ 第 {self.done} 轮完成（本轮 {time.time() - t0_round:.0f}s）")
            time.sleep(max(self.gap, 1.5))

        log(f"结束：成功 {self.done} 轮")
        try:
            u32.SetWindowPos(gw.hwnd, -2, 0, 0, 0, 0, 0x0001 | 0x0002)
        except Exception:
            pass


if __name__ == "__main__":
    init_console()      # 先让窗口变得能框选、能滚轮，再开始打印
    ap = argparse.ArgumentParser()
    ap.add_argument("-n", "--rounds", type=int, default=999)
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--gap", type=float, default=1.0)
    ap.add_argument("--bg", action="store_true",
                    help="后台模式：窗口被别的窗口盖住也能跑（WGC 抓帧）")
    ap.add_argument("--bg-click", choices=["silent", "auto", "post", "top", "top2", "flash"],
                    default="silent",
                    help="后台点击方式：silent=静默点击(真实点击但不抢前台，推荐) / "
                         "auto=先投递消息不行再静默 / post=只投递 / top=只投顶层窗口 / "
                         "top2=顶层+伪造激活 / flash=短暂置前并抢焦点")
    ap.add_argument("--user-idle", type=float, default=USER_IDLE_SEC,
                    help="键鼠静止多少秒才算你「没在用电脑」（默认 1.2；0=不检查）")
    ap.add_argument("--user-wait", type=float, default=USER_WAIT_MAX,
                    help="最多等你闲下来多久，超时仍然点（默认 20s）")
    ap.add_argument("--no-avoid", action="store_true",
                    help="不避让你：你在打字/用鼠标时也照点（可能打断输入法）")
    ap.add_argument("-v", "--verbose", action="store_true",
                    help="打印每一步细节（状态轮播/焦点归还/落地态自愈等）。"
                         "默认只打每轮结果和真实动作，排障时再加这个")
    a = ap.parse_args()
    AVOID_USER = not a.no_avoid
    USER_IDLE_SEC = a.user_idle
    USER_WAIT_MAX = a.user_wait
    VERBOSE = a.verbose
    try:
        AutoAd(a.rounds, a.dry, a.gap,
               bg_click=(a.bg_click if a.bg else None)).run()
    except KeyboardInterrupt:
        log("已手动中断")
    except Exception as e:
        # 落盘完整堆栈：合盖/挂机跑的时候没人看控制台，出问题全靠日志。
        import traceback
        log(f"异常退出：{type(e).__name__}: {e}")
        for ln in traceback.format_exc().rstrip().splitlines():
            log("  " + ln)
        beep(3)
        raise

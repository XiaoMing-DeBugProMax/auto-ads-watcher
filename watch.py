# -*- coding: utf-8 -*-
"""连续抓帧：观察状态变化。用法: python watch.py 帧数 间隔秒"""
import sys, os, time
import game

n = int(sys.argv[1]) if len(sys.argv) > 1 else 40
iv = float(sys.argv[2]) if len(sys.argv) > 2 else 1.0
outdir = sys.argv[3] if len(sys.argv) > 3 else "shots/seq"
os.makedirs(outdir, exist_ok=True)
gw = game.GameWindow()
print("fg:", gw.is_foreground(), "size:", gw.size)
for i in range(n):
    t0 = time.time()
    im = gw.grab()
    im.save(os.path.join(outdir, f"{i:03d}.png"))
    im.resize((1020, 540)).save(os.path.join(outdir, f"{i:03d}_s.png"))
    print(i, time.strftime("%H:%M:%S"), flush=True)
    dt = iv - (time.time() - t0)
    if dt > 0:
        time.sleep(dt)

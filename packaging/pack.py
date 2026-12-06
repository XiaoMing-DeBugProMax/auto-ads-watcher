# -*- coding: utf-8 -*-
"""打包「免安装版」发布包。

做四件事：
  1. 下载 / 复用 Python 3.12 embeddable
  2. 从本机 .venv 里考出必要依赖（故意不带 127MB 的 opencv，由 cv2shim 顶替）
  3. 拷贝运行脚本 + 启动器 + 诊断工具，并把 .bat/.txt 转成 GBK/CRLF（cmd 才不会乱码）
  4. 自检 import，然后压成 zip

用法：python packaging/pack.py
产物：dist/自动看广告_免安装版/ 与 dist/自动看广告_免安装版_vYYYYmmdd.zip
"""
import os
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PKGDIR = os.path.join(ROOT, "packaging")
BUILD = os.path.join(ROOT, "build")
DIST = os.path.join(ROOT, "dist")
NAME = "自动看广告_免安装版"
OUT = os.path.join(DIST, NAME)
PYVER = "3.12.10"
PYZIP = os.path.join(BUILD, "py.zip")
MIRRORS = [
    f"https://registry.npmmirror.com/-/binary/python/{PYVER}/python-{PYVER}-embed-amd64.zip",
    f"https://mirrors.huaweicloud.com/python/{PYVER}/python-{PYVER}-embed-amd64.zip",
    f"https://www.python.org/ftp/python/{PYVER}/python-{PYVER}-embed-amd64.zip",
]

# 运行必需（其余都是开发/诊断脚本，不随包发）
RUNTIME_PY = ["auto_ads.py", "game.py", "gcap.py", "cv2shim.py", "requirements.txt"]
# 包内附加文件
EXTRA = ["启动.bat", "详细日志.bat", "收集诊断信息.bat", "collect_diag.py", "使用说明.txt"]
# 从 .venv 里带的依赖；不带 cv2/pip（省 140MB）
SITEPKG = ["numpy", "numpy.libs", "PIL", "windows_capture"]
# 这些后缀要以 GBK 落盘
GBK_EXT = (".bat", ".txt")


def log(s):
    print(s, flush=True)


def ensure_pyzip():
    if os.path.isfile(PYZIP) and os.path.getsize(PYZIP) > 1_000_000:
        log(f"[1/6] 复用已下载的 embeddable: {PYZIP} "
            f"({os.path.getsize(PYZIP) / 1024 / 1024:.1f} MB)")
        return
    os.makedirs(BUILD, exist_ok=True)
    last = None
    for u in MIRRORS:
        try:
            log(f"[1/6] 下载 {u}")
            urllib.request.urlretrieve(u, PYZIP)
            log(f"      完成 {os.path.getsize(PYZIP) / 1024 / 1024:.1f} MB")
            return
        except Exception as e:
            last = e
            log(f"      失败：{e}")
    raise SystemExit(f"下载 Python embeddable 失败：{last}")


def build():
    ensure_pyzip()

    if os.path.isdir(OUT):
        shutil.rmtree(OUT)
    os.makedirs(OUT)
    rt = os.path.join(OUT, "runtime")

    log("[2/6] 解压 embeddable")
    with zipfile.ZipFile(PYZIP) as z:
        z.extractall(rt)

    log("[3/6] 拷贝依赖（不带 opencv / pip）")
    sp_src = os.path.join(ROOT, ".venv", "Lib", "site-packages")
    sp_dst = os.path.join(rt, "Lib", "site-packages")
    os.makedirs(sp_dst)
    for name in SITEPKG:
        s = os.path.join(sp_src, name)
        if not os.path.isdir(s):
            raise SystemExit(f".venv 里缺少 {name}，先在本机装好依赖")
        shutil.copytree(s, os.path.join(sp_dst, name),
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "tests"))
        log(f"      {name}")

    # _pth：把 site-packages 和包根（..）加进去；不加 .. 的话脚本自己 import 不到同目录模块
    pth = os.path.join(rt, "python312._pth")
    with open(pth, "w", encoding="utf-8", newline="") as f:
        f.write("python312.zip\n.\nLib\\site-packages\n..\n")
    log("      已写 python312._pth")

    log("[4/6] 拷贝脚本")
    for fn in RUNTIME_PY:
        shutil.copy2(os.path.join(ROOT, fn), os.path.join(OUT, fn))
        log(f"      {fn}")
    for fn in EXTRA:
        src = os.path.join(PKGDIR, fn)
        dst = os.path.join(OUT, fn)
        if fn.lower().endswith(GBK_EXT):
            text = open(src, encoding="utf-8").read()
            try:
                with open(dst, "w", encoding="gbk", newline="\r\n") as f:
                    f.write(text)
            except UnicodeEncodeError as e:
                raise SystemExit(f"{fn} 含 GBK 无法表示的字符：{e}")
            log(f"      {fn}  (转 GBK)")
        else:
            shutil.copy2(src, dst)
            log(f"      {fn}")

    with open(os.path.join(OUT, "版本.txt"), "w", encoding="utf-8") as f:
        f.write(f"打包时间: {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write(f"Python  : {PYVER} embeddable (自带)\n")
        f.write("依赖    : numpy / pillow / windows-capture（不含 opencv）\n")

    log("[5/6] 自检")
    py = os.path.join(rt, "python.exe")
    code = ("import gcap, game, auto_ads, json;"
            "print('imports OK');"
            "print('TITLE_KEY =', game.TITLE_KEY)")
    p = subprocess.run([py, "-c", code], cwd=OUT, capture_output=True,
                       creationflags=0x08000000)
    out = (p.stdout + p.stderr).decode("utf-8", "replace").strip()
    log("      " + out.replace("\n", "\n      "))
    if p.returncode != 0:
        raise SystemExit("自检失败，包不可用")

    # 顺手把 __pycache__ 清掉
    for root, dirs, _ in os.walk(OUT):
        for d in list(dirs):
            if d == "__pycache__":
                shutil.rmtree(os.path.join(root, d), ignore_errors=True)
                dirs.remove(d)

    log("[6/6] 压缩")
    os.makedirs(DIST, exist_ok=True)
    zpath = os.path.join(DIST, f"{NAME}_v{time.strftime('%Y%m%d')}.zip")
    total = 0
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for root, _, files in os.walk(OUT):
            for fn in files:
                p = os.path.join(root, fn)
                total += os.path.getsize(p)
                z.write(p, os.path.join(NAME, os.path.relpath(p, OUT)))

    def mb(n):
        return f"{n / 1024 / 1024:.1f} MB"

    log("")
    log("=" * 56)
    log(f"目录 : {OUT}   解压后 {mb(total)}")
    log(f"压缩包: {zpath}   {mb(os.path.getsize(zpath))}")
    log("=" * 56)


if __name__ == "__main__":
    build()

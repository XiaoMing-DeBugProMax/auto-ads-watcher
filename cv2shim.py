"""极简 cv2 替身：windows_capture 只在保存图片时用到 cv2。

两种情形：
  * 机器上真装了 opencv-python —— 直接用它（功能齐全，别去顶替它）；
  * 没装 —— 装一个只支持 imwrite 的假 cv2，省掉 48MB 的依赖。

用法：在 import windows_capture 之前 `import cv2shim`。
"""
import sys
import types

try:                                    # 真装了 cv2 就用真的
    import cv2 as _real_cv2  # noqa: F401
    _HAVE_REAL_CV2 = True
except Exception:                       # noqa: BLE001
    _HAVE_REAL_CV2 = False

if not _HAVE_REAL_CV2 and "cv2" not in sys.modules:
    m = types.ModuleType("cv2")

    def imwrite(path, img, *a, **k):
        from PIL import Image
        import numpy as np
        arr = np.asarray(img)
        if arr.ndim == 3 and arr.shape[2] == 4:      # BGRA
            arr = arr[:, :, [2, 1, 0]]
        elif arr.ndim == 3 and arr.shape[2] == 3:    # BGR
            arr = arr[:, :, ::-1]
        Image.fromarray(arr).save(path)
        return True

    m.imwrite = imwrite
    m.IMWRITE_PNG_COMPRESSION = 16
    sys.modules["cv2"] = m

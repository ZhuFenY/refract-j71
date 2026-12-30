"""AppleMobileDispH9P personality 补 TimingElements / ColorElements（macOS 数字输出模式表）。

J71 原生 personality AppleADBE0-8970X（IOClass AppleMobileADBE0）不发布这两个数组
（kernelcache prelink xml 实测 TimingElements/ColorElements 均 0 命中），macOS
IOMobileFramebufferGetSupportedDigitalOutModes 取不到模式表，CA 当前模式为哨兵值。
注入的元素 ID 由 refract 自定（xnu_sites DIGITAL_COLOR_ID/DIGITAL_TIMING_ID），
与 hooks.S hk_adbe_getblock（块 0x3f 返回当前 ID）/ hk_adbe_setmode（同组 ID 空操作
成功）共用同一常量，保证自洽；不是硬件固有 ID。

数值：iPad 6 面板原生 1536x2048、60 Hz；PreciseSyncRate/SyncRate 为 16.16 定点
（垂直 Hz、水平 kHz）；color 为 RGB 8bit（PixelEncoding 0、Depth 8、Colorimetry 16）。
放两个参数相同的 color 满足 CA 建表条件（color 数 > 1 或 timing 数 >= 2），
Score 高者（C1）稳定胜出。原始时序/EDID 未验证，属模式表声明而非面板时序编程，
实机显示异常时先核这里。
"""

from core.patch import Patch
from patches.device.t8010.macos12.impl.kc.xnu_sites import DIGITAL_COLOR_ID, DIGITAL_TIMING_ID
from patches.lib.kernel import Kernel

BUNDLE = b"<string>com.apple.driver.AppleMobileDispH9P</string><key>IOKitPersonalities</key><dict><key>AppleADBE0-8970X</key><dict>"
WIDTH, HEIGHT, HZ = 1536, 2048, 60


def _i(key, value):
    return f"<key>{key}</key><integer>{value}</integer>"


def _b(key, value):
    return f"<key>{key}</key><{str(value).lower()}/>"


def _color(ident, score):
    return ("<dict>" + _i("ID", ident) + _i("ElementType", 1) + _i("PixelEncoding", 0) + _i("Depth", 8)
            + _i("Colorimetry", 16) + _i("EOTF", 0) + _i("DynamicRange", 0) + _b("IsVirtual", False)
            + _i("Score", score) + "</dict>")


def elements():
    v_rate = HZ << 16
    h_rate = round(HEIGHT * HZ / 1000 * 65536)
    horizontal = ("<dict>" + _i("Active", WIDTH) + _i("PreciseSyncRate", h_rate) + _i("SyncRate", h_rate)
                  + _i("PixelRepetition", 0) + "</dict>")
    vertical = ("<dict>" + _i("Active", HEIGHT) + _i("PreciseSyncRate", v_rate) + _i("SyncRate", v_rate)
                + _i("PixelRepetition", 0) + "</dict>")
    timing = ("<dict>" + _i("ID", DIGITAL_TIMING_ID) + _i("ElementType", 0)
              + "<key>HorizontalAttributes</key>" + horizontal
              + "<key>VerticalAttributes</key>" + vertical + _b("IsVirtual", False)
              + _b("IsPreferred", True) + _b("IsOverscanned", False) + _i("Score", 1000) + "</dict>")
    colors = _color(DIGITAL_COLOR_ID, 2) + _color(DIGITAL_COLOR_ID + 1, 1)
    return f"<key>TimingElements</key><array>{timing}</array><key>ColorElements</key><array>{colors}</array>".encode()


class AdbeDigitalModes(Patch):
    id = "kc.adbe_digital_modes"
    layer = "kc"
    feature = "macos"
    requires = ("kc.macos_host_clean",)
    note = "AppleMobileDispH9P personality 加 TimingElements/ColorElements（CA 当前显示模式）"

    def apply(self, ctx, art):
        kernel = Kernel(art)
        xml = kernel.xml
        if xml.count(BUNDLE) != 1:
            raise ValueError("AppleMobileDispH9P personality 结构变化")
        at = xml.index(BUNDLE) + len(BUNDLE)
        xml = xml[:at] + elements() + xml[at:]
        seg = next(s for s in kernel.segs if s["name"] == "__PRELINK_INFO")
        if len(xml) > seg["fs"]:
            raise ValueError("prelink plist 超出段")
        data = bytearray(kernel.data)
        data[seg["fo"]:seg["fo"] + seg["fs"]] = xml.ljust(seg["fs"], b"\0")
        out = ctx.wk("kc.adbe-digital-modes.raw")
        with open(out, "wb") as f:
            f.write(data)
        return out

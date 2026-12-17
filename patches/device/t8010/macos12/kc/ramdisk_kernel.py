"""T8010 ramdisk 内核适配入口。

真正的 rootless/APFS 站点必须以 J71 原生 ramdisk 内核的原始指令为准。
在站点完成前显式失败，不能悄悄复用 T7001 地址。
"""


def patch(path):
    raise RuntimeError("J71/T8010 ramdisk kernel sites 尚未完成，拒绝复用 T7001 补丁")

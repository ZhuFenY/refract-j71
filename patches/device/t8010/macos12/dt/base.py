"""J71 原生 DeviceTree 基底。"""
from core.patch import Patch


class DeviceTree(Patch):
    id = "dt.base"
    layer = "dt"
    role = "base"
    note = "J71 原生 iPadOS DeviceTree"

    def apply(self, ctx, art=None):
        source = ctx.derived("j71_dt")
        output = ctx.wk("DeviceTree.raw")
        ctx.tools.img4_extract(source, output)
        return output

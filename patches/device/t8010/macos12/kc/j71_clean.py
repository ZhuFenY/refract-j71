"""J71 原生 T8010 内核基底。

macOS 共用补丁使用 kc.macos_host_clean 作为宿主基底 ID。实际输入来自
j71_kernel，防止共用层误拿 J81 文件。
"""
from core.patch import Patch


class Clean(Patch):
    id = "kc.macos_host_clean"
    layer = "kc"
    role = "base"
    note = "J71 原生 T8010 内核与 KPloosh 启动补丁"

    def apply(self, ctx, art=None):
        source = ctx.derived("j71_kernel")
        raw = ctx.wk("kc.j71.raw")
        output = ctx.wk("kc.j71.clean.raw")
        ctx.tools.img4_extract(source, raw)
        ctx.tools.kplooshfinder(raw, output)
        return output

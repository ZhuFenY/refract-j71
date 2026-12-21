"""J71 原生 T8010 内核基底。

macOS 共用补丁使用 kc.macos_host_clean 作为宿主基底 ID。实际输入来自
j71_kernel，防止共用层误拿 J81 文件。
"""
import struct
from pathlib import Path

from core.host import FAT_MAGIC
from core.patch import Patch

ARM64_CPU = 0x0100000C


def _thin_arm64(source, output):
    """把 J71 内核的 fat Mach-O 切成 arm64 薄 Mach-O。

    iOS 17.7.11 的 kernelcache.im4p 解出的是只含一个 arm64 切片的 fat
    Mach-O；后续 Kernel 解析和 KPlooshFinder 都按薄文件处理。
    """
    data = Path(source).read_bytes()
    magic = data[:4]
    if magic not in FAT_MAGIC:
        Path(output).write_bytes(data)
        return
    endian, stride = FAT_MAGIC[magic]
    count = struct.unpack_from(endian + "I", data, 4)[0]
    for index in range(count):
        entry = 8 + index * stride
        cpu = struct.unpack_from(endian + "I", data, entry)[0]
        if cpu != ARM64_CPU:
            continue
        offset, size = struct.unpack_from(endian + "II", data, entry + 8)
        if offset + size > len(data):
            raise ValueError("kernelcache fat Mach-O 的 arm64 切片越界")
        Path(output).write_bytes(data[offset:offset + size])
        return
    raise ValueError("kernelcache fat Mach-O 里没有 arm64 切片")


class Clean(Patch):
    id = "kc.macos_host_clean"
    layer = "kc"
    role = "base"
    note = "J71 原生 T8010 内核与 KPloosh 启动补丁"

    def apply(self, ctx, art=None):
        source = ctx.derived("j71_kernel")
        raw = ctx.wk("kc.j71.raw")
        thin = ctx.wk("kc.j71.arm64.raw")
        output = ctx.wk("kc.j71.clean.raw")
        ctx.tools.img4_extract(source, raw)
        _thin_arm64(raw, thin)
        ctx.tools.kplooshfinder(thin, output)
        return output

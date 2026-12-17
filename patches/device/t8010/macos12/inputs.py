"""J71/T8010 macOS 12 输入提取器。

设备层只负责从目标设备的原生 IPSW 提取宿主 kernel 与 DeviceTree，
再从 macOS 12 IPSW 提取 macOS kernelcache 作为 kextport 的符号来源。
具体 IPSW 文件名、DeviceClass 和输出路径由 ports/<device>.py 声明。

这个模块刻意不复用 t7001/macos12/inputs.py。J71 的原生系统、DeviceTree
和宿主内核都不同，误用 J81 产物会在后续的 site 校验前污染构建目录。
"""
import plistlib
import shutil
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

from core.tools import run
from ports.j71 import PORTS


def _component_path(ctx, component):
    """按目标 DeviceClass 从原生 IPSW 的 BuildManifest 取组件路径。"""
    with zipfile.ZipFile(ctx.ipsw_input(ctx.native)) as archive:
        manifest = plistlib.loads(archive.read("BuildManifest.plist"))
    model = ctx.t["device"]["model"]
    identities = [
        item for item in manifest["BuildIdentities"]
        if item["Info"].get("DeviceClass") == model
    ]
    if not identities:
        raise ValueError(
            f"{ctx.native} IPSW 中 DeviceClass={model!r} 的 BuildIdentity 数量为 "
            f"{len(identities)}，无法安全选择 {component}"
        )
    # A restore IPSW has separate erase and upgrade identities. Prefer the
    # erase identity deterministically because it creates a clean donor system.
    identities.sort(key=lambda item: 0 if "Erase" in item["Info"].get("Variant", "") else 1)
    try:
        return identities[0]["Manifest"][component]["Info"]["Path"]
    except KeyError as exc:
        raise ValueError(f"原生 IPSW 缺少 {component}：{exc.args[0]}") from exc


def _extract_native(ctx, component, output):
    output = Path(output)
    if output.exists():
        return str(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    member = _component_path(ctx, component)
    with TemporaryDirectory(dir=output.parent) as temp:
        pending = Path(temp) / output.name
        with zipfile.ZipFile(ctx.ipsw_input(ctx.native)) as archive, \
                archive.open(member) as source, pending.open("wb") as dest:
            shutil.copyfileobj(source, dest, 8 << 20)
        pending.replace(output)
    return str(output)


def _extract_mac_kernel(ctx, output):
    output = Path(output)
    if output.exists():
        return str(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    try:
        member = ctx.t["mac_kernel_member"]
    except KeyError as exc:
        raise ValueError("J71 macOS port 未声明 mac_kernel_member") from exc
    img4 = ctx.tool("img4")
    with TemporaryDirectory(dir=output.parent) as temp:
        raw = Path(temp) / "kernelcache.im4p"
        pending = Path(temp) / output.name
        with zipfile.ZipFile(ctx.ipsw_input("mac")) as archive, \
                archive.open(member) as source, raw.open("wb") as dest:
            shutil.copyfileobj(source, dest, 8 << 20)
        run([img4, "-i", str(raw), "-o", str(pending)])
        pending.replace(output)
    return str(output)


def generate_for(ctx):
    """生成 J71 目标声明的全部派生输入。"""
    derived = ctx.t["derived"]
    _extract_native(ctx, "KernelCache", Path(ctx.derived_root) / derived["j71_kernel"])
    _extract_native(ctx, "DeviceTree", Path(ctx.derived_root) / derived["j71_dt"])
    _extract_mac_kernel(ctx, Path(ctx.derived_root) / derived["mac_kernel"])


# 与 generate_for 使用同一份端口配置，避免缓存检查和实际输出路径漂移。
OUTPUTS = tuple(
    PORTS["macos12"]["derived"][key]
    for key in ("j71_kernel", "j71_dt", "mac_kernel")
)

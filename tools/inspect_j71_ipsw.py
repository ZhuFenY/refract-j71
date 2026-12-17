#!/usr/bin/env python3
"""Check the firmware inputs for the iPad 6 Wi-Fi macOS 12 port offline."""
import argparse
import hashlib
import json
import plistlib
import sys
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from devices.j71 import DEVICE
from ports.j71 import PORTS


COMPONENTS = ("KernelCache", "DeviceTree", "RestoreRamDisk", "iBEC", "iBSS", "OS")
MACOS = PORTS["macos12"]
MAC_ROOTFS_SHA256 = "18fca5e720635aa70112a39da3c1185e77af9ee332c18c2178c3069856a9d1b4"


def _read_manifest(path):
    try:
        with zipfile.ZipFile(path) as archive:
            return plistlib.loads(archive.read("BuildManifest.plist"))
    except (OSError, zipfile.BadZipFile, KeyError, plistlib.InvalidFileException) as exc:
        raise ValueError(f"无法读取 IPSW BuildManifest.plist：{exc}") from exc


def _identities(manifest):
    rows = []
    for identity in manifest.get("BuildIdentities", []):
        info = identity.get("Info", {})
        device_class = info.get("DeviceClass")
        if device_class and device_class.lower() == DEVICE["model"]:
            components = {}
            for name in COMPONENTS:
                item = identity.get("Manifest", {}).get(name, {})
                path = item.get("Info", {}).get("Path")
                if path:
                    components[name] = path
            rows.append({
                "device_class": device_class,
                "build": info.get("BuildVersion") or manifest.get("ProductBuildVersion"),
                "product_version": info.get("ProductVersion") or manifest.get("ProductVersion"),
                "variant": info.get("Variant"),
                "components": components,
                "rootfs_entry": identity.get("Manifest", {}).get("OS", {}).get("Info", {}).get("Path"),
            })
    return rows


def inspect(path):
    manifest = _read_manifest(path)
    rows = _identities(manifest)
    if not rows:
        classes = sorted({i.get("Info", {}).get("DeviceClass") or "未知"
                          for i in manifest.get("BuildIdentities", [])})
        raise ValueError(
            f"没有找到 {DEVICE['model']}。IPSW 中的 DeviceClass 为 {', '.join(classes)}"
        )
    # Prefer the erase/install identity over upgrade/install when both exist.
    rows.sort(key=lambda row: 0 if "Erase" in (row.get("variant") or "") else 1)
    return {
        "device": DEVICE["product"],
        "board": "J71bAP",
        "soc": "t8010",
        "ipsw": str(Path(path).resolve()),
        "manifest_build": manifest.get("ProductBuildVersion"),
        "identities": rows,
    }


def _member_size(archive, name):
    size = archive.getinfo(name).file_size
    if not size:
        raise ValueError(f"IPSW 条目为空：{name}")
    return size


def preflight(native_path, mac_path, dmg_path=None):
    native = inspect(native_path)
    expected = DEVICE["native"]
    if native["manifest_build"] != expected["build"]:
        raise ValueError(f"iPadOS build 为 {native['manifest_build']}，需要 {expected['build']}")
    identity = native["identities"][0]
    if identity["rootfs_entry"] != expected["rootfs_entry"]:
        raise ValueError("iPadOS 系统镜像路径与设备配置不匹配")
    with zipfile.ZipFile(native_path) as archive:
        native["component_bytes"] = {
            key: _member_size(archive, identity["components"][key]) for key in COMPONENTS
        }

    profile = MACOS["source_profiles"]["mac"]
    with zipfile.ZipFile(mac_path) as archive:
        build = plistlib.loads(archive.read("Restore.plist")).get("ProductBuildVersion")
        if build != profile["build"]:
            raise ValueError(f"macOS build 为 {build}，需要 {profile['build']}")
        dmg_entry = profile["rootfs_entry"]
        dmg_size = _member_size(archive, dmg_entry)
        kernel_entry = MACOS["mac_kernel_member"]
        mac = {
            "ipsw": str(mac_path.resolve()),
            "build": build,
            "rootfs_entry": dmg_entry,
            "rootfs_bytes": dmg_size,
            "kernel_member": kernel_entry,
            "kernel_bytes": _member_size(archive, kernel_entry),
        }
    if dmg_path is not None:
        if dmg_path.stat().st_size != dmg_size:
            raise ValueError("本地 DMG 字节数与 IPSW 条目不匹配")
        digest = hashlib.sha256()
        with dmg_path.open("rb") as stream:
            for block in iter(lambda: stream.read(8 << 20), b""):
                digest.update(block)
        if digest.hexdigest() != MAC_ROOTFS_SHA256:
            raise ValueError("本地 DMG 的 SHA-256 与已验证的 21G115 镜像不匹配")
        mac["local_dmg"] = str(dmg_path.resolve())
        mac["local_dmg_sha256"] = digest.hexdigest()
    return {
        "firmware_preflight": "passed",
        "boot_readiness": "not_ready",
        "ipados": native,
        "macos": mac,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ipsw", type=Path, help="iPad7,5 的原生 IPSW")
    parser.add_argument("--mac", type=Path, help="同时验证 macOS 12.6 IPSW")
    parser.add_argument("--dmg", type=Path, help="核对已落盘的 macOS 系统镜像（需 --mac）")
    parser.add_argument("--json", type=Path, help="将结果写入 JSON 文件")
    args = parser.parse_args(argv)
    if args.dmg and not args.mac:
        parser.error("--dmg 需要 --mac")
    try:
        result = preflight(args.ipsw, args.mac, args.dmg) if args.mac else inspect(args.ipsw)
    except (ValueError, OSError, zipfile.BadZipFile, KeyError, plistlib.InvalidFileException) as exc:
        parser.error(str(exc))
    output = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(output)
    print(output, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())

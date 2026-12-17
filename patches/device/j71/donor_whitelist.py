"""J71 原生 System 覆盖前的 donor 快照清单。

具体 SEP、Wi-Fi、蓝牙和触摸固件路径需从 J71 原生 IPSW/设备快照确认，
因此当前只保留系统版本和通用启动材料，避免误复制 J81 的固件目录。
"""

WHITELIST = {
    "macos12": (
        "System/Library/CoreServices/SystemVersion.plist",
        "usr/standalone/firmware/sep-firmware.img4",
    ),
}


def union():
    return tuple(dict.fromkeys(item for values in WHITELIST.values() for item in values))


def covers(path):
    return any(path == item or path.startswith(item.rstrip("/") + "/") for item in union())

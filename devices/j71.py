"""iPad 6 Wi-Fi（iPad7,5 / J71bAP / T8010）。

这是 J71 macOS 12 适配的设备描述。硬件字符串和 IPSW 派生路径以原生
iPadOS IPSW 的 DeviceTree/BuildManifest 为准，未确认的硬件能力不在这里
伪造，避免把 J81 的 A8X 参数带进 T8010 目标。
"""

DEVICE = {
    "id": "j71",
    "name": "iPad 6 Wi-Fi",
    "soc": "t8010",
    "model": "j71bap",
    "product": "iPad7,5",

    # 这些字段等提取 J71 DeviceTree 后再填入。相关硬件补丁目前不会选择。
    "pmu": "d2365",
    "touch": "multi-touch,j71b",
    "codec": "cs42l83",
    "charger": "k48",
    "memory": {"base": 0x800000000, "size": 0x80000000},

    "native": {
        "version": "17",
        "profile": "j71",
        "build": "21H461",
        "ipsw": "iPad_64bit_TouchID_ASTC_17.7.11_21H461_Restore.ipsw",
        "rootfs_entry": "044-75473-038.dmg",
        "ibss": "extracted/j71ap_ios17/iBSS.j71.patched",
        "ibec": "extracted/j71ap_ios17/iBEC.j71.dec",
    },
    "slices": {"system": 1, "data": 2, "hardware": 3, "preboot": 4, "update": 5},
    "donor_whitelist": "patches.device.j71.donor_whitelist",
    "ramdisk": {
        "version": "17.7.11",
        "password": "alpine",
        "port": 2223,
        "kernel_patch": "patches.device.t8010.macos12.kc.ramdisk_kernel",
    },
}

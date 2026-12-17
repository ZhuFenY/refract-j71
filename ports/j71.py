"""J71/T8010 上的 macOS 12 目标。"""

PORTS = {
    "macos12": {
        "patch_groups": ["shared", "system/macos12", "device/j71", "device/t8010/macos12"],
        "userland": "mac",
        "kernel_family": "ios17",
        "input_builder": "patches.device.t8010.macos12.inputs",
        "derived": {
            "j71_kernel": "extracted/j71ap_ios17/kernelcache.raw",
            "j71_dt": "extracted/j71ap_ios17/DeviceTree.im4p",
            "mac_kernel": "extracted/mac_21G115/kernelcache.raw",
        },
        "kernel_ref": "j71_kernel",
        "mac_kernel_member": "kernelcache.release.mac13g",
        "source_profiles": {
            "mac": {
                "build": "21G115",
                "rootfs_entry": "078-70950-018.dmg",
                "ipsw": "UniversalMac_12.6_21G115_Restore.ipsw",
            },
        },
        # 这是 T8010 专用表的入口。构建前必须完成实际内核分析。
        "xnu_sites": "patches.device.t8010.macos12.impl.kc.xnu_sites",
        # kc.macos_host_clean 是共用 macOS 补丁历史上的宿主基底 ID，实际实现位于 t8010 目录。
        "bases": {"dt": "dt.base", "kc": "kc.macos_host_clean"},
        "patches": ["rootfs.set_roles"],
        "exclude": ["kc.macos_pfz"],
        "features": ["macos"],
    },
}

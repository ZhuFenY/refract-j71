# Refract-J71 · iPad 6 Wi‑Fi (T8010) macOS 12.6 移植

> 基于 [CelestialSayuki/refract](https://github.com/CelestialSayuki/refract) 的独立设备适配分支，由 ZhuFenY 维护。
> 本项目遵循 **GPL-3.0** 许可，上游版权归原作者 CelestialSayuki 所有。

目标：将 **macOS 12.6（Monterey，21G115）** 移植到 **iPad 6 Wi‑Fi（A1893 / iPad7,5 / J71bAP / T8010）**，并最终完成实机启动。

当前状态：

- `firmware_preflight: passed`
- `boot_readiness: not_ready`

尚无完整可启动镜像，也没有实机 framebuffer 内核日志。

---

## 当前进度

### 已验证（离线证据）

| 项目 | 结果 |
| --- | --- |
| 设备标识 | `iPad7,5` / `J71bAP` / `T8010` |
| 原机固件 | iPadOS 17.7.11（21H461），BuildManifest DeviceClass `j71bap` |
| 目标固件 | macOS 12.6（21G115），`kernelcache.release.mac13g` |
| 系统镜像 | `078-70950-018.dmg`，12,513,842,166 字节，已落盘并校验 SHA-256 |
| 固件预检 | `tools/inspect_j71_ipsw.py` 通过，`firmware_preflight: passed` |
| 内核格式 | `MH_EXECUTE`（filetype=2），包含 `__PRELINK_INFO`，不是 `MH_FILESET` |
| 内核版本串 | `xnu-10063.142.1.703.8~1/RELEASE_ARM64_T8010`，匹配 |
| 配置回归 | `core/test_j71_target.py` 通过 |

### 未完成 / 已知阻塞

- 构建链槽位/分区尚未打通，尚未生成完整 Kernel Collection / DeviceTree / TrustCache / 启动镜像。
- `patches/device/t8010/macos12/impl/kc/xnu_sites.py` 仍为空表；18 个 SYMBOLS 目前仅由 `nm` 找到 2 个导出符号，其余需从 `__PRELINK_INFO`、kext 符号表、字符串引用或反汇编进一步确认。
- 21 个 SITES 的字符串定位未完成，未将 T7001 地址带入 J71。
- P1 最小内核补丁、P2 重补丁、P5 启动链均未开始。
- 无实机加载、无 framebuffer 日志、无桌面运行结果。

---

## 与上游 Refract 的关系

- 上游项目：[CelestialSayuki/refract](https://github.com/CelestialSayuki/refract)
- 上游 J81（iPad Air 2 / A8X）的 macOS 12.6 已实机跑通，是 J71 的主要参考实现。
- 本仓库专注 **J71 / T8010 / iPadOS 17.7.11** 的设备描述、端口配置、内核补丁与启动链适配。
- 上游共用框架和 `shared` / `system/macos12` 补丁保留；J71 专属改动位于：
  - `devices/j71.py`
  - `ports/j71.py`
  - `patches/device/j71/`
  - `patches/device/t8010/`
  - `docs/j71/`
  - `tools/inspect_j71_ipsw.py`
  - `core/test_j71_target.py`

上游更新可择机同步，但不会自动覆盖 J71 分支的本地适配。

---

## 本地离线验证

使用 Python 3.10+，在仓库根目录运行：

```sh
python3 tools/inspect_j71_ipsw.py \
  /path/to/iPad_64bit_TouchID_ASTC_17.7.11_21H461_Restore.ipsw \
  --mac /path/to/UniversalMac_12.6_21G115_Restore.ipsw \
  --json work/j71-preflight.json
```


## 许可与归属
本项目基于 Refract，遵循 GPL-3.0。

上游版权与原作者：CelestialSayuki。

J71 / T8010 适配分支由 ZhuFenY 维护。

仓库不包含 Apple 固件；IPSW 不在 GPL 授权范围内。

本项目与 Apple 无关，按现状提供，风险由使用者自行承担。

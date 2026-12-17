# iPad 6 Wi‑Fi 的 macOS 12 离线测试

目标设备为 iPad 6 Wi‑Fi（A1893、`iPad7,5`、`J71bAP`、T8010）。当前版本可做宿主侧固件预检。实机启动就绪状态为 `not_ready`。

## 在朋友的电脑上运行

使用 Python 3.10 或更高版本。在仓库根目录运行下列命令，把两个路径换成朋友电脑上的实际位置。脚本只依赖 Python 标准库，可以直接读取 Downloads 中的文件。

```sh
python3 tools/inspect_j71_ipsw.py \
  /path/to/iPad_64bit_TouchID_ASTC_17.7.11_21H461_Restore.ipsw \
  --mac /path/to/UniversalMac_12.6_21G115_Restore.ipsw \
  --json work/j71-preflight.json
```

如果电脑上已提取完整的 `078-70950-018.dmg`，可在同一条命令末尾加上 `--dmg /path/to/078-70950-018.dmg`，校验它的大小和 SHA-256。完整 DMG 约占 11.65 GiB。

退出码为 0 且报告显示 `firmware_preflight: passed` 时，两个 IPSW 的版本、J71 板型和所需 ZIP 条目均通过检查。仅指定两份 IPSW 时，检查范围为清单与条目元数据。加上 `--dmg` 时会读取并校验已落盘的完整镜像。设备可以保持断开。

## 已验证的输入

| 输入 | 验证结果 |
| --- | --- |
| iPadOS 17.7.11（21H461） | `j71bap`，内核为 Darwin 23.6.0 / `RELEASE_ARM64_T8010` |
| 原生设备树 | PMU `d2365`、触控 `multi-touch,j71b`、音频编解码器 `cs42l83`、充电 `k48`、Wi‑Fi `4355` |
| macOS 12.6（21G115） | `kernelcache.release.mac13g` 可解析，`078-70950-018.dmg` 已在 Mac 上只读挂载 |

回传 `work/j71-preflight.json` 即可复核朋友电脑上的输入。JSON 含固件的本地路径，公开分享前可以删掉路径字段。

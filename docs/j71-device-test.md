# J71 实机测试说明（朋友运行版）

> **状态：`boot_readiness: not_ready`。** 这是首次实机启动尝试，大概率 panic 或黑屏，
> 目标只是收集日志，不是装一个能用的系统。**不要在主力设备上试**，数据请先备份；
> 全程不写 NAND 分区表以外的持久改动前，先确认每一步在做什么。

## 需要什么

- iPad 6 Wi-Fi（A1893 / `iPad7,5` / J71bAP / T8010），系统 iPadOS **17.7.11（21H461）**
- 一台 Mac（构建与 DFU 发送都在 Mac 上跑；Linux 路径未在 J71 验证）
- Lightning 数据线（原装或 MFi，DFU 传输对线材敏感）
- 两个 IPSW（仓库不含 Apple 固件，需自行下载）：
  - `iPad_64bit_TouchID_ASTC_17.7.11_21H461_Restore.ipsw`
  - `UniversalMac_12.6_21G115_Restore.ipsw`（约 14 GB；构建实际只用其中的
    `078-70950-018.dmg` 与 `Firmware/078-70950-018.dmg.trustcache`，
    可只提取这两项放进 `ipsw/cache/`，见下）

## 1. 拉仓库与预检

```sh
git clone <仓库地址> refract-j71
cd refract-j71
git checkout j71-macos12
python3 tools/inspect_j71_ipsw.py \
  /path/to/iPad_64bit_TouchID_ASTC_17.7.11_21H461_Restore.ipsw \
  --mac /path/to/UniversalMac_12.6_21G115_Restore.ipsw \
  --json work/j71-preflight.json
```

退出码 0 且报告 `firmware_preflight: passed` 再继续。把 `work/j71-preflight.json`
回传给 Ethan（公开分享前删掉里面的本地路径字段）。

## 2. 准备构建输入

把 IPSW 放进仓库 `ipsw/` 目录（不进 git）。磁盘紧张时可只保留 cache 输入：

- `ipsw/cache/078-70950-018.dmg`（从 UniversalMac IPSW 提取，约 12.5 GB）
- `ipsw/cache/078-70950-018.dmg.trustcache`（同 IPSW 的
  `Firmware/078-70950-018.dmg.trustcache` 条目，约 344 KB；
  构建会优先读 cache 里的这份，不必保留完整 14 GB IPSW）

### IM4M 换机重提（朋友设备必做）

启动包里每个 img4 都内嵌 IM4M，它绑定提取它的那台设备的 ECID。
Ethan Mac 上现有产物内嵌的是他那台测试机的 IM4M，**不能直接发到朋友的
iPad 上**；朋友必须在自己设备上重提并重新 build。仓库已有现成脚本，
只读提取、不写分区：

前置：17.7.11 IPSW 放在 `ipsw/iPad_64bit_TouchID_ASTC_17.7.11_21H461_Restore.ipsw`
（生成 SSH ramdisk 需要），`.venv` 已建，设备手动进 DFU（见第 4 节）。

```sh
tools/extract_j71_im4m.sh            # 交互确认后提取；--yes 跳过确认
# 或提取后顺带本地构建：
tools/extract_j71_im4m.sh --build
```

脚本内部实际执行 `.venv/bin/python refract.py --device j71 extract-im4m`
（经 SSH ramdisk 只读 LLB 位置的 ticket），并做设备型号/CPID 校验
（j71bap / iPad7,5 / 0x8010，不符拒绝）。成功后 IM4M 落在
`state/j71/IM4M.bin`（或分代目录 `state/j71/<ECID>/.../IM4M.bin`），
脚本会打印大小与 SHA-256，日志在 `work/j71-extract-im4m-*.log`。
之后重新跑第 3 节 build，产物即绑定本机。

注意：脚本依赖仓库内 `tools/SSHRD_Script/Darwin/{gaster,irecovery,sshpass}`、
`tools/img4lib/img4` 与预编译 `tools/refract-llb`，均已在仓库中；
缺任一项脚本会直接报错停下。IM4M 是设备票据，**不要把 IM4M.bin
回传或公开分享**，回传日志前删掉 ECID 行。

## 3. 构建启动包

```sh
.venv/bin/python refract.py --device j71 build --system macos12-1
```

（`.venv` 不存在时先按仓库现有方式建虚拟环境并装 `requirements.txt`。）
成功后产物在 `build/systems/macos12-1/`：`boot_iBSS.img4`、`boot_iBEC.img4`、
`boot_DT.img4`、`boot_TC.img4`、`boot_KC.img4`、`boot_logo.img4`。
构建日志完整保存一份，失败时把最后 50 行回传。

## 4. DFU 加载与启动

仓库的启动入口是（`refract.py` 阶段说明原文）：

```sh
.venv/bin/python refract.py --device j71 boot --system macos12-1
```

它经 DFU 发送启动链（iBSS → iBEC → DeviceTree/TrustCache/KernelCache），
缺启动包时先 build。设备需手动进 DFU：关机后按住 Home + 电源，
屏幕保持全黑、电脑识别到 DFU 设备即成功（出现 Apple logo 是进错了恢复模式）。

注意：`boot` 只发送启动链；系统卷/Data 卷的安装（`install` 阶段，需要 root）
是否已在该设备上做过，决定内核起来后能不能挂载 rootfs。首次测试若只想看
framebuffer 内核日志，`boot` 即可；要进系统需先完成 `install`，该流程尚未在
J71 实机验证。分区方案选项与风险见 `docs/j71-install-options.md`，
**由 Ethan 拍板后再执行，不要自行尝试**。特别注意：当前 macos12 系统定义
（`systems/macos12.py`）的 `data_protection_modes` 只有 `encrypted`，
与项目既定的「未加密 Data + 软件 SecureToken」路线不一致，拍板前需先解决。

## 5. 收集日志（最重要的产出）

无论成功失败，都请收集并回传：

1. **framebuffer 照片/视频**：从发送启动链开始录屏或连拍，屏幕上出现的
   任何文字（panic 信息、内核日志、Apple logo、黑屏时长）都拍下来。
2. **构建与发送日志**：`build` 与 `boot` 命令的完整终端输出存成文本文件。
3. **panic 日志**：若设备重启回 iPadOS，设置 → 隐私与安全性 → 分析与改进 →
   分析数据里找 `panic-full-*.ips`，导出回传。
4. **串口日志**：TODO——J71 无现成串口线方案时跳过，以 framebuffer 为准。
5. **SSH**：若内核起来且 ramdisk/系统 SSH 可达，记录 `dmesg` 尾部与
   `/var/log` 相关文件；连不上也记录现象（USB 枚举、网络可见性）。

回传方式：把日志文件与照片打包发给 Ethan，并注明：设备型号、iPadOS 版本、
用的 commit hash（`git rev-parse HEAD`）、在哪一步停住、屏幕最后画面。


## 构建输入 cache 清单（朋友自备）

仓库不含 Apple 固件。构建需要的自备输入：

| 输入 | 位置 | 大小（参考） | 来源 |
| --- | --- | --- | --- |
| iPadOS 17.7.11 IPSW | `ipsw/iPad_64bit_TouchID_ASTC_17.7.11_21H461_Restore.ipsw` | 数 GB | Apple 官方固件自行下载；extract-im4m 生成 ramdisk 需要 |
| macOS 系统 DMG | `ipsw/cache/078-70950-018.dmg` | 约 12.5 GB（11.65 GiB） | 从 UniversalMac_12.6_21G115_Restore.ipsw 提取 |
| macOS trustcache | `ipsw/cache/078-70950-018.dmg.trustcache` | 约 340 KB | 同 IPSW 的 `Firmware/` 条目 |
| 本机 IM4M | `state/j71/IM4M.bin` | 约 6.8 KB | 上面 extract 流程在本机提取，不可借用 |

`ipsw/cache/derived/`（约 104 MB）是构建自动派生的中间输入，朋友机器上
首次 build/init 会自行生成，不需要从 Ethan 处拷贝；拷贝反而可能带入
他那台设备的绑定信息。

## 预检清单（动手前逐项确认）

- [ ] 设备是 iPad 6 Wi-Fi（A1893 / iPad7,5 / J71bAP），不是 iPad 7（J171）
- [ ] 系统版本 iPadOS 17.7.11（21H461）
- [ ] 已完整备份（Finder/iCloud），知道怎么恢复固件
- [ ] 不是主力设备；能接受 panic/黑屏/需恢复
- [ ] `inspect_j71_ipsw.py` 预检 `firmware_preflight: passed`
- [ ] IM4M 已在本机重提，build 产物是本机绑定
- [ ] 线材可靠，Mac 电量/供电充足，构建与发送期间不休眠

## 失败回滚

- DFU 发送失败/黑屏：长按 Power + Home 约 10 秒到 Apple logo 出现，
  设备回原系统；`boot` 本身不写 NAND，重启即回滚。
- 设备停在 DFU/恢复模式：Finder 或 Apple Configurator 识别后选「更新」
  优先（保留数据），不行再「恢复」（清数据，靠备份还原）。
- 若已执行过 install 写盘：原机系统可能已被覆盖，只能靠 IPSW 恢复 +
  备份还原；这正是 install 方案需 Ethan 先拍板的原因。
- 任何一步报错先停下保存完整终端输出，不要反复重试写盘类命令。

## 安全提醒

- `boot_readiness` 仍为 `not_ready`，首次启动大概率 panic，这不是操作失误。
- 不要在主力设备上试；测试前备份，确认能用 Finder/Apple Configurator 恢复。
- 不要用 J171（iPad 7）的成品镜像或地址冒充 J71；两机基线不同
  （J171 是 iPadOS 15.7，J71 是 17.7.11）。

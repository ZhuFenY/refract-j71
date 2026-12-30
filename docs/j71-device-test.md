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

TODO：J71 的 iBSS/iBEC 解密派生输入（`ipsw/cache/derived/`）目前是在 Ethan 的
Mac 上用他的设备 IM4M 生成的；朋友的设备 ECID 不同，IM4M 不通用。
首次在朋友设备上跑之前，需要按仓库 `extract-im4m` 流程在该设备上重提 IM4M，
具体命令以 `python3 refract.py --help` 与 `tools/j71_readonly_guide.sh` 为准，
此处不写未经验证的命令。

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
J71 实机验证，TODO：由 Ethan 确认分区方案（未加密 Data + 软件 SecureToken）
后再执行，不要自行尝试。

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

## 安全提醒

- `boot_readiness` 仍为 `not_ready`，首次启动大概率 panic，这不是操作失误。
- 不要在主力设备上试；测试前备份，确认能用 Finder/Apple Configurator 恢复。
- 不要用 J171（iPad 7）的成品镜像或地址冒充 J71；两机基线不同
  （J171 是 iPadOS 15.7，J71 是 17.7.11）。

# J71 install 分区方案选项（待 Ethan 拍板）

> 状态：`boot_readiness: not_ready`。本文只整理选项与风险，不选定方案。
> 首次实机目标只是 framebuffer 内核日志，`boot` 阶段不写 NAND 即可完成；
> install 是进系统才需要的写盘步骤，未在 J71 实机验证。

## 前置事实

- 启动包已生成：iBSS/iBEC/DT/TC/KC/logo 全 J71 自有载荷，内嵌 IM4M
  绑定提取设备，换机必须重提 IM4M 并重新 build（见 device-test 文档）。
- `boot.json` 当前 bootargs 含 `rd=disk1s1`，即内核预期从 disk1s1 挂 root；
  没做 install 时该卷不存在或不是 macOS 系统卷，预期 panic/挂载失败，
  但 framebuffer 日志仍可收集——这正是首次测试的意义。
- **冲突项**：`systems/macos12.py` 的 `data_protection_modes` 只有
  `encrypted`，而项目既定路线是未加密 Data + 软件 SecureToken
  （不碰 SEP 加密；朋友 J171 曾卡在加密 Data + SEP 指纹）。
  拍板 install 前必须先决定：改系统定义支持 none 并验证，
  还是接受 encrypted 并承担 SEP 相关风险。

## 选项 A：只 boot，不 install（首次测试推荐路径）

- 做法：DFU 发送启动链，看 framebuffer/串口日志。
- 风险：最低。不写 NAND，重启回原系统。
- 产出：内核日志、panic 点、显示链（ADBE/CLCD/IOGPU）是否出图。
- 限制：进不了系统，rootfs 挂载必然失败，属预期。

## 选项 B：覆盖 s1s2 安装（仓库默认）

- 做法：`sudo refract.py --device j71 install --system macos12-1`
  （volumes + rootfs + patch-rootfs，需要 root 与 ramdisk）。
  默认覆盖原机 System/Data（s1/s2），见 `docs/volumes.md` 分区规则。
- 风险：**破坏性**。原机 iPadOS 与数据作废，靠 IPSW 恢复 + 备份还原；
  首次写盘会先抓 donor 快照，s1 已非原机系统且无快照时拒绝。
- 前置：备份完成、IM4M 本机绑定、data_protection 路线已拍板、
  分区识别（`refract.py slots identify`）结果确认。

## 选项 C：新分区安装（--slices 指定空闲分区）

- 做法：`install --slices N/M` 在容器空闲分区建 System/Data，
  与原机系统并存（仓库支持，见 volumes.md）。
- 风险：中。仍写容器分区表，操作失误可能影响原机卷；
  J71 容器剩余空间是否够放 macOS 系统卷+Data 未实测。
- 前置：同 B，外加 slots identify 确认空闲分区与空间。

## 选项 D：ramdisk 临时 root（未实现，仅记录）

- 想法：把最小 rootfs 放进 ramdisk 临时启动，不写 NAND。
- 现状：仓库无现成 J71 ramdisk-root 启动路径，macOS userland 体量
  （build 产物 macos-userland 已生成）塞 ramdisk 的可行性未评估。
- 结论：不作为近期选项，除非 Ethan 明确要投入。

## 需要 Ethan 拍板的问题

1. data_protection：改 macos12 定义支持 none（未加密路线）还是接受 encrypted？
2. 首次进系统用 B（覆盖）还是 C（新分区）？设备可用空间多少？
3. install 前是否先只做 A 收集一轮日志再决定？（本文建议是）

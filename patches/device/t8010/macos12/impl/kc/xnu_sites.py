"""J71（iPad 6 Wi-Fi，iPad7,5 / J71bAP / T8010）iPadOS 17.7.11 21H461 内核上 xnu 移植的挂钩点与内部函数。

内核：KernelCache（IM4P -> LZFSE -> FAT -> thin MH_EXECUTE，含 __PRELINK_INFO），
xnu-10063.142.1.703.8~1/RELEASE_ARM64_T8010。地址都是未滑动 VA，全部从 J71 内核重新分析得到，
不沿用 T7001/15.8.8 的地址。分析过程与证据见 work/j71-xnu-progress.md。

FINGERPRINTS：每个已填地址的原指令（及用于确认语义的邻近指令），verify() 逐字核对，不符 raise ValueError。
PENDING：尚未在 J71 内核里确认的项及缺少的证据；非空时 xnu/build.py 拒绝构建。
注意：分析基于未打补丁的原生内核；构建时输入是 kc.macos_host_clean（KPlooshFinder 之后）及前序补丁的输出，
若这些补丁改到了下列地址，verify() 会报错而不是静默打错。
"""

KERNEL_VERSION = b"root:xnu-10063.142.1.703.8~1/RELEASE_ARM64_T8010"
TARGET_DEVICE = "iPad7,5 / J71bAP / T8010"
TARGET_FIRMWARE = "iPadOS 17.7.11 / 21H461"

# 挂钩点：site 起始地址、原指令、被替换条数（mid 点不重放；entry/replay 点在跳板里重放第一条）
SITES = {
    # ipc_kobject_register_startup 入口：sub sp, sp, #0x30。唯一引用 "trying to register kobject(%d) twice"
    # （文件串 ipc_kobject.c）的函数；体内 ipc_kobject_ops_array[type]（0xfffffff007104308，每项 0x20）非零即 panic，否则 32 字节拷入
    "kobj": dict(site=0xfffffff0078a8a84, words=(0xd100c3ff,), replay=True),
    # proc_exit（0xfffffff0076222a8，kern_exit.c，含 "parent child linkage broken"）：
    # 入口 mov x20, x0（p）；add x24, x0, #0x458；x20 在体内从未被重写（callee-saved 跨 bl 保持）。
    # 0xfffffff007622620 是 bl throttle_lowpri_io（uu_lowpri_window 之后）；挂钩点在其后：
    # ldr w8, [x24]（p->p_flag），后接 tbz w8, #31 -> mov x0, x20; bl ...（pthread 回调）。
    # 与 T7001 的原指令相同但进程寄存器不同：T8010 是 x20（T7001 是 x19），由 DEFINES 的 SEMEXIT_PROC 参数化。
    "semexit": dict(site=0xfffffff007622624, words=(0xb9400308,), replay=True),
    # exec_mach_imgact（0xfffffff007615b28，调用者 0xfffffff00761c578）：aio_exit/aio_exec 调用之后，
    # ldrh w8, [x20, #0x614]（p_acflag），后接 and #0xfffe; strh（&= ~AFORK）。
    # CFG 可达性（0x615b28 -> 0x6164f4，441 条指令）上 x20 的定义只有三处、全部得到 proc：
    #   0x615b7c mov x20, x0（bl 0x727ac18 returns task->bsd_info; arg from thread ptr at imgp+0x2a8）、
    #   0x615b88 ldr x20, [x0, #0x18]（bl 0x727ad30 = current_task，同 _current_proc 0xfffffff00774a148）、
    #   0x615f80 ldr x20, [x8, #0xbe8]（kernproc fallback，与 _current_proc 同一全局）。
    # 0x6161a0 的 mov x20, x0（x20=task）不在到 0x6164f4 的可达子图里。
    "shmexec": dict(site=0xfffffff0076164f4, words=(0x794c2a88,), replay=True),
    # AGXG9P/RAGXSharedUserClient::externalMethod：J71 先处理 selector < 0x10 的旧字段，
    # 统一出口在 0x602d410 的 cmp w1,#0x10；与 T7001 契约相同，挂钩点重放该比较。
    "iogpu_shared": dict(site=0xfffffff00602d410, words=(0x7100403f,), replay=True),
    # AGXAcceleratorG9P_A0 的 5 参数 newUserClient（vtable 0x6e1c868+0x468，+0x460 仍是通用
    # IOService::newUserClient）：x0=this，x1=task，x2=security，w3=type，x4=handler。
    # low16 type 只接受 1（AGXDeviceUserClient）或 0x21（全局 IOGPUDeviceUserClient 类），
    # 其余返回 0xe00002be；类型检查原字 0x12003c68/0x7100851f/0x7100051f 已由 FINGERPRINTS 核对。
    "iogpu_newuc": dict(site=0xfffffff005fe17d0, words=(0xa9bc5ff8,), replay=True),
    # AGXDeviceUserClient::externalMethod 入口（vtable 0x6e18968+0x540）：x0=this，w1=selector，x2=args。
    # 必须挂入口、0x107/0x108 dispatch 特判（cmp w1,#0x107 / cmp w1,#0x108）之前翻译 w1；
    # AGX 16 项私有方法三代序号对齐仅基址不同（mac 0x29..0x33 / J171 0x25..0x2f / J71 0x100..0x10f），
    # IOGPU selector 走 iogpu_v3_device_map。DEFINES 的 IOGPU_FAMILY_V2 切换 hooks.S/iogpu_compat.c 形态。
    "iogpu_dev": dict(site=0xfffffff00600cf54, words=(0xb0007068,), replay=True),
    # reap_child_locked（0xfffffff0076236fc，kern_exit.c，含 "Bad link elm" @line 2809/2811）：
    # 入口 mov x19, x2（flags）、mov x20, x1（child）、mov x22, x0（parent）。
    # 与源码顺序一致：bl 0xfffffff007635d0c（proc_knote_drain 候选，遍历 child 0x5f0 的 knote 链）
    # → str wzr, [x20, #0x478]（child 字段清零）→ mov x0, x20（persona_proc_drop 参数，挂钩点）
    # → bl 0xfffffff00762c660（persona_proc_drop：proc_lock / p->p_persona[0xa8] 原子锁 /
    # LIST_REMOVE panic 于 kern_persona.c 0x252、0x257）→ chgproccnt → os_reason_free。
    # 4 个调用者与源码吻合：proc_exit×2、wait4_nocancel、waitid_nocancel。T7001 是 x19，T8010 是 x20。
    "reap": dict(site=0xfffffff007623c70, words=(0xaa1403e0,), replay=True),
    # forkproc（0xfffffff007627c0c，fork1 0xfffffff007627a00 唯一调用）：入口 mov x19, x0（0x7627c30，父进程）、
    # 分配后 mov x20, x0（0x7627c68，子进程）；0x7627c0c..0x7628290 扫描到写 x19/x20 仅这两处。
    # 挂钩点指令 add x0, x20, #0xd0（0x91034280，fdt_fork 参数 &child->p_fd；0x76282a0 bl 0xfffffff0075fcaf0）。
    # 与 T7001 契约一致（T7001 site 0xfffffff00757d188：add x0, x20, #0xd8、replay=True；
    # FORK_CHILD=x20、FORK_PARENT=x19），仅字段偏移不同（0xd8→0xd0）。
    "procnew": dict(site=0xfffffff007628290, words=(0x91034280,), replay=True),
    # forkproc_free（与 T7001 同契约：函数入口 stp x24, x23, [sp, #-0x40]!、replay=True）。
    # J71 0xfffffff007628740 紧跟 0x76286e0 起的 panic 块；入口 mov x19, x0（0x7628754）即 p，
    # 随后 bl persona_proc_drop（0x7628758）。两个调用者都是失败路径传子进程：
    # fork1 0x7627b4c mov x0, x19 → 0x7627b50 bl；forkproc 0x76282a8 mov x0, x20 → 0x76282ac bl
    # （0x76282a4 cbz w0 成功跳过、失败进入）。与 kern_fork.c forkproc_free 的失败清理语义吻合。
    "forkfree": dict(site=0xfffffff007628740, words=(0xa9bc5ff8,), replay=True),
    # J71 kauth cred free：引用计数归零后调度 SMR 删除，x0=cred，入口首条 replay=True
    "cred_free": dict(site=0xfffffff0075f8d30, words=(0xa9bc5ff8,), replay=True),
    # AppleMobileDispH9P / AppleMobileADBE0 getBlock：x0=self，x1=BlockType；入口 mov x8,x0（replay=True）
    # 0x3f 在块分发表（0xfffffff005456cc7）对应 byte 0x27，跳到 0xfffffff005cf4dc0 的专用路径。
    "adbe_getblock": dict(site=0xfffffff005cf4d00, words=(0xaa0003e8,), replay=True),
    # AppleMobileDispH9P / AppleMobileADBE0 set_digital_out_mode_gated(uint32_t,uint32_t)：x0=self，x1/x2=两项模式 ID
    # 入口 stp x22, x21, [sp, #-0x30]!；下一函数 0xfffffff005d0deb0 为 set_displayport_mode_gated（指针参数）。
    "adbe_setmode": dict(site=0xfffffff005d0de18, words=(0xa9bd57f6,), replay=True),
    # J71 verifyPermission common exit：x22=变量名、x20=表项；hk_nvram_perm 重放 ldr x25,[x20,#8]
    "nvram_perm": dict(site=0xfffffff00781604c, words=(0xf9400699,), replay=True),
    # IOMobileFramebufferUserClient swap 提交包装入口：x0=this，x1=record，w2=size，只收 0x508
    # （0x5cb9250 subs x8,x8,#0x508）；成功调 provider(this+0xd8) vtable[0x590]
    # swap_submit(provider, record, this, 0)，mismatch 且 size>=0x9c 调 vtable[0x6c8](provider, record[0x98])。
    # macOS 0x320 记录由 CLCD_SWAP_V2 的 refract_clcd_swap 转换后直调 provider（映射见 iogpu_compat.c）。
    "clcd_swap": dict(site=0xfffffff005cb922c, words=(0xd10103ff,), replay=True),
}

# 按字改：(地址, 原指令, 新指令)
WORDS = {
    # mount_common（唯一含 mov w9,#0x8; movk w9,#0x400,lsl#16 = MNT_NOSUID|MNT_MULTILABEL 的函数，入口 0xfffffff007380314）：
    # SECURE_KERNEL 强制 mnt_flag |= MNT_NOSUID（orr w9, w8, #0x8 -> mov w9, w8），随后 str w9, [x19, #0x70]
    "mount_nosuid": (0xfffffff0073808b8, 0x321d0109, 0x2a0803e9),
    # 同处 tbz w25, #26（MNT_MULTILABEL）分支里合并进来的 NOSUID（mov w9, #0x8 -> #0，后接 movk #0x400 lsl 16）
    "mount_nosuid_ml": (0xfffffff0073808cc, 0x52800109, 0x52800009),
}

# posix_spawn 端口动作循环（exec_handle_port_actions 内联在 posix_spawn 0xfffffff0076197c0 中）。
# 第一遍预校验表 0xfffffff00761ba80（基址 = 0xfffffff00761b22c 的 adr x15）：type 2（AU_SESSION）原落
# default 0xfffffff00761b26c（mov w19,#0x16 EINVAL；构建时改成 type 0 SPECIAL 的项 = 继续下一项）。
# 第二遍分发表 0xfffffff00761ba98（基址 0xfffffff00761b3c4）：type 2 原落 default 0xfffffff00761b61c
# （release port + EINVAL），构建时改成 hk_spawn。
# 成功回循环继续 0xfffffff00761b358；失败按 default 错误路径恢复 w27/x28/x23，错误码放 w19（不是 T7001 的 w26），
# 再回 0xfffffff007619d68（0xfffffff007619d8c cbz w19 判定）。SPAWN_RESTORE 的三条即 0xfffffff00761b628 起原指令。
SPAWN = dict(next=0xfffffff00761b358, next_word=0x910006d6,
             done=0xfffffff007619d68, done_word=0xaa1a03e0,
             restore=0xfffffff00761b628, restore_word=0xb94077fb,   # ldr w27, [sp, #0x74]
             restore2=0xfffffff00761b62c, restore2_word=0xaa1803fc,  # mov x28, x24
             restore3=0xfffffff00761b630, restore3_word=0xf94033f7,  # ldr x23, [sp, #0x60]
             precheck_table=0xfffffff00761ba80, precheck_base=0xfffffff00761b22c,
             precheck_default=0xfffffff00761b26c,
             precheck_continue=0xfffffff00761b214)

DIGITAL_COLOR_ID = 1
DIGITAL_TIMING_ID = 1

DEFINES = {
    "SEMEXIT_PROC": "x20",         # proc_exit 入口 mov x20, x0；到 0xfffffff007622624 前未重写
    "EXEC_PROC": "x20",            # exec_mach_imgact：到 0xfffffff0076164f4 前 x20 = proc（CFG 核对）
    "REAP_CHILD": "x20",           # reap_child_locked 入口 mov x20, x1（child）；到 0xfffffff007623c70 前未重写
    "FORK_CHILD": "x20",           # forkproc：mov x20, x0（0x7627c68）；到 0x7628290 前未重写
    "FORK_PARENT": "x19",          # forkproc：入口 mov x19, x0（0x7627c30）；到 0x7628290 前未重写
    "SPAWN_TASK": "0x90",          # 0xfffffff00761b3dc ldr x0, [sp, #0x90] 传给 task_set_special_port（= task）
    "SPAWN_PORT": "-0xd0",         # 0xfffffff00761b3d8 ldur x2, [x29, #-0xd0]（已 copyin 的端口）
    "SPAWN_RESTORE": "ldr w27, [sp, #0x74]; mov x28, x24; ldr x23, [sp, #0x60]",   # 同 default 0xfffffff00761b628 起
    "SPAWN_RET": "w19",            # 0xfffffff007619d8c cbz w19 判错；J71 是 w19（T7001 是 w26）
    "NVRAM_PERM_J71": "1",          # hooks.S 选择 x22/x20/x25 的 J71 查表出口跳板
    "PROC_TASK_FN": "proc_task_kernel",  # audit_session.c：J71 通过 _proc_task(proc) 获取 task_t
    "PORT_KOBJECT": "0x48",         # J71 ipc_port 的 ip_kobject：多处内核访问器均以 [port,#0x48] 读写
    "IPC_PORT_LOCK_TYPE": "0",      # J71 ipc_object_lock(object,w1=type)：port 调用者传 w1=0；T7001 不定义此宏
    "IOGPU_NEWUC_V2": "1",          # J71 newUserClient 只收 low16 type 1/0x21：5->1，其余保持；T7001 不定义
    "IOGPU_FAMILY_V2": "1",         # J71 iogpu_dev 挂 AGX externalMethod 入口翻译 w1（V3 map）；T7001 不定义
    "NO_CRED_HOOKS": "1",           # J71 无 T7001 式 cred_create/dup 挂钩点；守卫 hooks.S 的 cred 段/释放审计引用
    "NO_SUGID_HOOKS": "1",          # J71 无 exec_handle_sugid/handle_mac_transition 挂钩点；守卫 hooks.S 与 setuid.c
    "AUDIT_DEFAULT_NULL": "1",      # J71 无可引用的 audit_default_se；audit_session.c 以 NULL 代替默认会话
    "CLCD_SWAP_V2": "1",            # J71 swap 记录 0x508：hooks.S/iogpu_compat.c 走 C 转换形态；T7001 不定义
    # uu_flag 在 thread（tpidr_el1）+0x5d0：__pthread_testcancel(1) 内联多处实证，如
    # 0xfffffff007624c80 mrs x8,tpidr_el1; ldr w9,[x8,#0x5d0]; and w10,w9,#0xfffffffb（清 UT_NOTCANCELPT）;
    # str w10,[x8,#0x5d0]; and w8,w9,#0x38; cmp w8,#8（UT_CANCEL|CANCELED|DISABLE 仅 CANCEL 时 EINTR）。
    # 同形态见 0x76254e4、0x7603180、0x75ff814。T7001 为 0x5f8，不照搬。
    "UTHREAD_UU_FLAG": "0x5d0",
    # ADBE 数字输出模式 ID 由 refract 注入 personality 时自定（J71 原生 personality
    # AppleADBE0-8970X 无 TimingElements/ColorElements，kernelcache xml 实测 0 命中）；
    # kc/adbe_digital_modes.py 注入的元素 ID 与 hooks.S getBlock/setmode 必须一致，
    # 故两处共用 DIGITAL_* 常量。值 1 是自选标识，不是硬件 ID，未照搬 T7001 证据。
    "ADBE_COLOR_ID": str(DIGITAL_COLOR_ID),
    "ADBE_TIMING_ID": str(DIGITAL_TIMING_ID),
}

# 宿主内部函数/数据。导出的也列在这里以便 FINGERPRINTS 核对。
SYMBOLS = {
    "enodev": 0xfffffff00766976c,          # 导出符号 _enodev：mov w0, #ENODEV(19); ret
    "enodev_strat": 0xfffffff007669774,    # 导出符号 _enodev_strat：ret
    "ipc_kobject_register_startup": 0xfffffff0078a8a84,   # 同 SITES kobj
    "proc_task_kernel": 0xfffffff00762fee8,       # _proc_task：proc + proc_struct_size，P_LHASTASK 置位才返回
    # IONVRAM gVariablePermissions：每项 0x18 字节 {name, perm(+8), 0}，表头 0xfffffff00716e7d0（"aapl,pci"）
    "nvram_perm_kernel_only": 0xfffffff00716e998,   # {"com.apple.System.sep.art", KernelOnly=0x4}
    "nvram_perm_default": 0xfffffff00716ea88,       # 表尾 {NULL, FullAccess=0x40}
    # sysent[412].sy_call：取 fd/iovp/iovcnt 后直接 b 共享 writev 实现（sysent[121] writev 先做取消点检查再进同一实现）
    "writev_nocancel": 0xfffffff00766af30,
    # unix_syscall_return(error)：紧跟 unix_syscall 返回值处理 helper 0x7749000 之后；
    # 36 处 mov w0,#EINTR; bl 此处（取消点返回）；内部以 error 调 helper 写 rval、
    # 清 uu_flag(+0x5d0) UT_NOTCANCELPT、尾调 thread_exception_return 0x733b004 不返回。
    "unix_syscall_return": 0xfffffff007749168,
    # ipc_object_copyin：posix_spawn AU_SESSION 路径调用，入口/参数表/返回语义见 FINGERPRINTS
    "ipc_object_copyin": 0xfffffff0071ea194,
    # ipc_object_copyout：紧邻 copyin 的 J71 xnu-10063 实现，参数/输出槽/返回见 FINGERPRINTS
    "ipc_object_copyout": 0xfffffff0071eb140,
    # kauth_cred_update（J71 xnu-10063 中对应 kauth_cred_derive）：x0=parent cred，x1=derive block，返回新/原 cred
    "kauth_cred_update": 0xfffffff0075f93c8,
    # kauth_cred_proc_update：x0=proc，w1=proc_settoken action，x2=derive block，返回 bool changed
    "kauth_cred_proc_update": 0xfffffff0075f9510,
    # set_security_token：x0=proc，x1=cred，构造并写入安全 token，返回 int/bool 状态
    "set_security_token": 0xfffffff007638900,
    # ipc_object_lock：J71 xnu-10063 的 kobject/port 锁入口（x0=object，w1=对象类型选择，port 传 0）
    "ipc_port_lock": 0xfffffff0071e9dc4,
    # ipc_kobject_make_send_lazy_alloc_port：x0=port_store，x1=kobject，w2=type，w3=opts，返回 bool
    "ipc_kobject_make_send_lazy_alloc_port": 0xfffffff00720d00c,
    # ipc_kobject_dealloc_port_and_unlock：x0=port（已锁且 active），w1=mscount，w2=type，返回旧 kobject
    "ipc_kobject_dealloc_port_and_unlock": 0xfffffff00720c510,
    # kauth_cred_setresgid（J71 xnu-10063 中对应 model_setresgid）：x0=cred，w1/w2/w3=rgid/egid/svgid，返回 bool changed
    "kauth_cred_setresgid": 0xfffffff0075f9c3c,
}

FINGERPRINTS = {
    # mount_common
    0xfffffff0073808b4: 0x2a090108,        # orr w8, w8, w9
    0xfffffff0073808b8: 0x321d0109,        # orr w9, w8, #0x8                （WORDS mount_nosuid）
    0xfffffff0073808bc: 0xb9007269,        # str w9, [x19, #0x70]            mnt_flag
    0xfffffff0073808c0: 0x36d000f9,        # tbz w25, #26, ...               MNT_MULTILABEL
    0xfffffff0073808cc: 0x52800109,        # mov w9, #0x8                    （WORDS mount_nosuid_ml）
    0xfffffff0073808d0: 0x72a08009,        # movk w9, #0x400, lsl #16
    0xfffffff0073808d4: 0x2a090108,        # orr w8, w8, w9
    0xfffffff0073808d8: 0xb9007268,        # str w8, [x19, #0x70]
    # ipc_kobject_register_startup
    0xfffffff0078a8a84: 0xd100c3ff,        # sub sp, sp, #0x30                （SITES kobj）
    0xfffffff0078a8a94: 0x90ffc2e9,        # adrp x9, ipc_kobject_ops_array@PAGE
    0xfffffff0078a8a98: 0x910c2129,        # add x9, x9, #0x308
    0xfffffff0078a8a9c: 0x8b081528,        # add x8, x9, x8, lsl #5           每项 0x20（struct ikops 大小）
    0xfffffff0078a8aa4: 0x350000c9,        # cbnz w9, panic
    0xfffffff0078a8ad4: 0x90ffbcc0,        # adrp x0, "trying to register kobject(%d) twice"
    0xfffffff0078a8ad8: 0x910e5000,        # add x0, x0, #0x394
    # _proc_task（PROC_TASK_FN）：proc + proc_struct_size；P_LHASTASK(bit1) 未置位返回 NULL
    0xfffffff00762fee8: 0xd0001528,        # adrp x8, proc_struct_size@PAGE
    0xfffffff00762feec: 0xf9414108,        # ldr x8, [x8, #0x280]
    0xfffffff00762fef0: 0x8b000108,        # add x8, x8, x0
    0xfffffff00762fef4: 0x39516009,        # ldrb w9, [x0, #0x458]
    0xfffffff00762fef8: 0x721f013f,        # tst w9, #2
    0xfffffff00762fefc: 0x9a8803e0,        # csel x0, xzr, x8, eq
    0xfffffff00762ff00: 0xd65f03c0,        # ret
    # NVRAM 权限表（数据字）
    0xfffffff00716e998: 0x07097bad,        # name 低 32 位 -> "com.apple.System.sep.art"
    0xfffffff00716e99c: 0xfffffff0,
    0xfffffff00716e9a0: 0x00000004,        # KernelOnly
    0xfffffff00716ea88: 0x00000000,        # name = NULL（默认项）
    0xfffffff00716ea8c: 0x00000000,
    0xfffffff00716ea90: 0x00000040,        # FullAccess
    # 查表循环（verifyPermission，函数 0xfffffff007815f34）：用于确认表头与步长
    0xfffffff00716e7d0: 0x07097a53,        # gVariablePermissions 表头 name ptr（aapl,pci）
    0xfffffff00716e7d4: 0xfffffff0,
    0xfffffff00716e7d8: 0x00000002,
    0xfffffff007815f98: 0xb0ffcad4,        # adrp x20, gVariablePermissions@PAGE（循环初始表头）
    0xfffffff007815f9c: 0x9115a294,        # add x20, x20, #0x568
    0xfffffff007815fb0: 0xaa1603e1,        # mov x1, x22（变量名）
    0xfffffff007815fb4: 0x97ebd77c,        # bl strcmp
    0xfffffff007815fbc: 0xf85f0281,        # ldur x1, [x20, #-0x10]
    0xfffffff007815fc8: 0x97ebd76b,        # bl memcmp
    0xfffffff007815fdc: 0xf9400294,        # ldr x20, [x20, #0x0]（匹配链）
    0xfffffff007816028: 0x90ffcad4,        # adrp x20, gVariablePermissions@PAGE
    0xfffffff00781602c: 0x911f4294,        # add x20, x20, #0x7d0
    0xfffffff007816038: 0xaa1603e1,        # mov x1, x22（默认表查找）
    0xfffffff00781603c: 0x97ebd75a,        # bl strcmp
    0xfffffff007816040: 0x34000060,        # cbz w0, common exit
    0xfffffff007816044: 0xf8418e80,        # ldr x0, [x20, #24]!
    0xfffffff007816048: 0xb5ffff80,        # cbnz x0, 循环
    0xfffffff00781604c: 0xf9400699,        # ldr x25, [x20, #8]               perm
    # writev_nocancel（sysent[412]）
    0xfffffff00766af30: 0xaa0203e7,        # mov x7, x2
    0xfffffff00766af34: 0xb9400028,        # ldr w8, [x1]                     fd
    0xfffffff00766af38: 0xf9400422,        # ldr x2, [x1, #8]                 iovp
    0xfffffff00766af3c: 0xb9401023,        # ldr w3, [x1, #16]                iovcnt
    0xfffffff00766af50: 0x17ffff9d,        # b 共享 writev 实现
    # enodev / enodev_strat
    0xfffffff00766976c: 0x52800260,        # mov w0, #0x13
    0xfffffff007669770: 0xd65f03c0,        # ret
    0xfffffff007669774: 0xd65f03c0,        # ret
    # proc_exit（semexit 挂钩点 0xfffffff007622624，原指令 ldr w8, [x24]）
    0xfffffff0076222a8: 0xd10443ff,        # sub sp, sp, #0x110               proc_exit 入口
    0xfffffff0076222c8: 0xaa0003f4,        # mov x20, x0                      p
    0xfffffff0076222d8: 0x91116018,        # add x24, x0, #0x458              p->p_flag
    0xfffffff007622614: 0x39590668,        # ldrb w8, [x19, #0x641]           uu_lowpri_window
    0xfffffff007622618: 0x34000068,        # cbz w8, 0xfffffff007622624
    0xfffffff007622620: 0x97f633b2,        # bl throttle_lowpri_io
    0xfffffff007622624: 0xb9400308,        # ldr w8, [x24]                    （SITES semexit）
    0xfffffff007622628: 0x36f80068,        # tbz w8, #31, ...
    0xfffffff00762262c: 0xaa1403e0,        # mov x0, x20
    # exec_mach_imgact（shmexec 挂钩点 0xfffffff0076164f4，原指令 ldrh w8, [x20, #0x614]）
    0xfffffff007615b28: 0xd10683ff,        # sub sp, sp, #0x1a0             入口
    0xfffffff007615b48: 0xaa0003f3,        # mov x19, x0                    imgp
    0xfffffff007615b7c: 0xaa0003f4,        # mov x20, x0                    线程路径 -> proc
    0xfffffff007615b88: 0xf9400c14,        # ldr x20, [x0, #0x18]           current task -> bsd_info
    0xfffffff007615f80: 0xf945f514,        # ldr x20, [x8, #0xbe8]          kernproc 回退
    0xfffffff0076164e0: 0xaa1403e0,        # mov x0, x20
    0xfffffff0076164ec: 0xaa1403e0,        # mov x0, x20
    0xfffffff0076164f0: 0x97ff797f,        # bl aio_exit/aio_exec
    0xfffffff0076164f4: 0x794c2a88,        # ldrh w8, [x20, #0x614]         （SITES shmexec）
    0xfffffff0076164f8: 0x121f3908,        # and w8, w8, #0xfffe
    0xfffffff0076164fc: 0x790c2a88,        # strh w8, [x20, #0x614]
    # AGXG9P/RAGXSharedUserClient::externalMethod（__TEXT_EXEC 0x5fec000..0x605285c）
    0xfffffff00602d3f8: 0x71003c3f,        # cmp w1, #0xf
    0xfffffff00602d3fc: 0x540000a8,        # b.hi 0x602d410（selector >= 0x10 共用出口）
    0xfffffff00602d400: 0x12003c48,        # and w8, w2, #0xffff
    0xfffffff00602d404: 0xf9415809,        # ldr x9, [x0, #0x2b0]
    0xfffffff00602d408: 0x8b214929,        # add x9, x9, w1, uxtw #2
    0xfffffff00602d40c: 0xb900cd28,        # str w8, [x9, #0xcc]
    0xfffffff00602d410: 0x7100403f,        # cmp w1, #0x10（SITES iogpu_shared）
    0xfffffff00602d414: 0x1a9f27e0,        # cset w0, lo
    0xfffffff00602d418: 0xd65f03c0,        # ret
    # AGXAcceleratorG9P_A0::newUserClient（SITES iogpu_newuc）
    0xfffffff005fe17d0: 0xa9bc5ff8,        # stp x24, x23, [sp, #-0x40]!
    0xfffffff005fe180c: 0x12003c68,        # and w8, w3, #0xffff（只取 low16 type）
    0xfffffff005fe1810: 0x7100851f,        # cmp w8, #0x21
    0xfffffff005fe1818: 0x7100051f,        # cmp w8, #1
    # AGXDeviceUserClient::externalMethod（SITES iogpu_dev）：入口后特判 0x107/0x108 dispatch，其余尾调 IOGPU
    0xfffffff00600cf54: 0xb0007068,        # adrp x8, ...（SITES iogpu_dev 入口）
    0xfffffff00600cf5c: 0x71041c3f,        # cmp w1, #0x107（s_set_qos_notification_port 特判）
    0xfffffff00600cf70: 0x7104203f,        # cmp w1, #0x108（s_set_command_queue_config 特判）
    0xfffffff00600cf88: 0xd61f00c0,        # br x6（尾调选定的 externalMethod 实现）
    0xfffffff00600cf8c: 0xf9000020,        # str x0, [x1]（getTargetAndMethodForIndex：*target=this）
    # reap_child_locked（reap 挂钩点 0xfffffff007623c70，原指令 mov x0, x20）
    0xfffffff0076236fc: 0xd10203ff,        # sub sp, sp, #0x80              函数入口
    0xfffffff00762371c: 0xaa0203f3,        # mov x19, x2                    flags
    0xfffffff007623720: 0xaa0103f4,        # mov x20, x1                    child
    0xfffffff007623724: 0xaa0003f6,        # mov x22, x0                    parent
    0xfffffff007623c64: 0xaa1403e0,        # mov x0, x20
    0xfffffff007623c68: 0x94004829,        # bl 0xfffffff007635d0c（proc_knote_drain 候选）
    0xfffffff007623c6c: 0xb9047a9f,        # str wzr, [x20, #0x478]         child 字段清零
    0xfffffff007623c70: 0xaa1403e0,        # mov x0, x20                    （SITES reap）
    0xfffffff007623c74: 0x9400227b,        # bl 0xfffffff00762c660（persona_proc_drop）
    0xfffffff007623c78: 0xaa1403e0,        # mov x0, x20
    0xfffffff007623c7c: 0x940030a2,        # bl 0xfffffff00762ff04（proc_ucred_unsafe）
    0xfffffff007623c8c: 0xf9439a80,        # ldr x0, [x20, #0x730]          p_exit_reason
    0xfffffff007623c90: 0x94027bc0,        # bl 0xfffffff0076c2b90（os_reason_free）
    # posix_spawn 端口动作：第一遍预校验（表 0xfffffff00761ba80，基址 0xfffffff00761b22c）+ 第二遍分发表
    0xfffffff00761b1f8: 0x1000444d,        # adr x13, #0xfffffff00761ba80   （预校验表）
    0xfffffff00761b210: 0x540002e8,        # b.hi 0xfffffff00761b26c
    0xfffffff00761b214: 0x9100616b,        # add x11, x11, #0x18            （预校验继续）
    0xfffffff00761b21c: 0x54000320,        # b.eq 0xfffffff00761b280
    0xfffffff00761b224: 0x710015df,        # cmp w14, #5
    0xfffffff00761b228: 0x54000228,        # b.hi 0xfffffff00761b26c        （预校验 default）
    0xfffffff00761b22c: 0x1000000f,        # adr x15, #0xfffffff00761b22c   （precheck_base）
    0xfffffff00761b230: 0xb8ae79b0,        # ldrsw x16, [x13, x14, lsl #2]
    0xfffffff00761b234: 0x8b1001ef,        # add x15, x15, x16
    0xfffffff00761b238: 0xd61f01e0,        # br x15
    0xfffffff00761b26c: 0x2914a7f6,        # stp w22, w9, [sp, #0xa4]        （预校验 default：EINVAL 收口）
    0xfffffff00761b270: 0x528002d3,        # mov w19, #0x16
    0xfffffff00761b3b4: 0x7100151f,        # cmp w8, #5
    0xfffffff00761b3bc: 0x100036eb,        # adr x11, #0xfffffff00761ba98   （第二遍分发表）
    0xfffffff00761b3c4: 0x10000009,        # adr x9, #0xfffffff00761b3c4    （switch base）
    0xfffffff00761b3c8: 0xb8a8796a,        # ldrsw x10, [x11, x8, lsl #2]
    0xfffffff00761b3cc: 0x8b0a0129,        # add x9, x9, x10
    0xfffffff00761b3d0: 0xd61f0120,        # br x9
    0xfffffff00761b3dc: 0xf9404be0,        # ldr x0, [sp, #0x90]            （SPAWN_TASK：task）
    0xfffffff00761b3e0: 0x97efda39,        # bl 0xfffffff007211cc4（task_set_special_port）
    0xfffffff00761b3e4: 0x34fffba0,        # cbz w0, 0xfffffff00761b358
    0xfffffff00761b358: 0x910006d6,        # add x22, x22, #1               （SPAWN next）
    0xfffffff00761b35c: 0xb98006a8,        # ldrsw x8, [x21, #4]
    0xfffffff00761b360: 0x910062f7,        # add x23, x23, #0x18
    0xfffffff00761b368: 0x540005ea,        # b.ge 0xfffffff00761b424
    0xfffffff00761b61c: 0xf85303a0,        # ldur x0, [x29, #-0xd0]         （default：release port）
    0xfffffff00761b624: 0x528002d3,        # mov w19, #0x16
    0xfffffff00761b628: 0xb94077fb,        # ldr w27, [sp, #0x74]           （SPAWN restore）
    0xfffffff00761b62c: 0xaa1803fc,        # mov x28, x24                   （restore2）
    0xfffffff00761b630: 0xf94033f7,        # ldr x23, [sp, #0x60]           （restore3）
    0xfffffff00761b634: 0x17fff9cd,        # b 0xfffffff007619d68           （done）
    0xfffffff007619d68: 0xaa1a03e0,        # mov x0, x26                    （SPAWN done）
    0xfffffff007619d8c: 0x340002d3,        # cbz w19, 0xfffffff007619de4    （w19 是错误码）
    # forkproc / procnew（挂钩点 0xfffffff007628290，原指令 add x0, x20, #0xd0）
    0xfffffff007627a70: 0x94000067,        # bl forkproc（fork1 唯一调用）
    0xfffffff007627c0c: 0xd10503ff,        # sub sp, sp, #0x140             forkproc 入口
    0xfffffff007627c2c: 0xaa0103f5,        # mov x21, x1
    0xfffffff007627c30: 0xaa0003f3,        # mov x19, x0                    parent
    0xfffffff007627c68: 0xaa0003f4,        # mov x20, x0                    child
    0xfffffff007628280: 0xb9402008,        # ldr w8, [x0, #0x20]
    0xfffffff007628284: 0xb9003e88,        # str w8, [x20, #0x3c]
    0xfffffff007628288: 0xb9406c08,        # ldr w8, [x0, #0x6c]
    0xfffffff00762828c: 0xb9004288,        # str w8, [x20, #0x40]
    0xfffffff007628290: 0x91034280,        # add x0, x20, #0xd0             （SITES procnew）
    0xfffffff007628294: 0xf94342c2,        # ldr x2, [x22, #0x680]
    0xfffffff007628298: 0xaa1303e1,        # mov x1, x19                    parent
    0xfffffff00762829c: 0xaa1903e3,        # mov x3, x25
    0xfffffff0076282a0: 0x97ff5214,        # bl 0xfffffff0075fcaf0（fdt_fork）
    # forkproc_free（挂钩点 0xfffffff007628740，原指令 stp x24, x23, [sp, #-0x40]!）
    0xfffffff007627b4c: 0xaa1303e0,        # mov x0, x19（fork1 失败路径）
    0xfffffff007627b50: 0x940002fc,        # bl 0xfffffff007628740（forkproc_free）
    0xfffffff0076282a8: 0xaa1403e0,        # mov x0, x20（forkproc 失败路径，子进程）
    0xfffffff0076282ac: 0x94000125,        # bl 0xfffffff007628740（forkproc_free）
    0xfffffff007628754: 0xaa0003f3,        # mov x19, x0                    p
    0xfffffff007628758: 0x94000fc2,        # bl 0xfffffff00762c660（persona_proc_drop）
    # AppleMobileDispH9P / AppleMobileADBE0 getBlock（x0=self，x1=BlockType）
    0xfffffff005cf4d00: 0xaa0003e8,        # mov x8, x0
    0xfffffff005cf4d04: 0x52800020,        # mov w0, #1
    0xfffffff005cf4d08: 0x2a0103e9,        # mov w9, w1
    0xfffffff005cf4d0c: 0xd0ffbb0a,        # adrp x10, 0xfffffff005456000（BlockType 分发表；见 PRELINK_ADRP）
    0xfffffff005cf4d10: 0x91331d4a,        # add x10, x10, #0xcc7
    0xfffffff005cf4d14: 0x1000008b,        # adr x11, 0xfffffff005cf4d24
    0xfffffff005cf4d18: 0x3869694c,        # ldrb w12, [x10, x9]
    0xfffffff005cf4d1c: 0x8b0c096b,        # add x11, x11, x12, lsl #2
    0xfffffff005cf4d20: 0xd61f0160,        # br x11
    0xfffffff005cf4d24: 0xf94d3900,        # ldr x0, [x8, #0x1a70]
    0xfffffff005cf4dc0: 0xaa1603e0,        # block 0x3f dispatch target: mov x0, x22
    0xfffffff005cf4dc4: 0x9400c053,        # bl 0xfffffff005d24f10
    0xfffffff005cf4dc8: 0xaa0003e1,        # mov x1, x0
    0xfffffff005cf4dcc: 0xf94d3a60,        # ldr x0, [x19, #0x1a70]
    0xfffffff005cf4dd4: 0x7100083f,        # cmp w1, #2
    # AppleMobileDispH9P / AppleMobileADBE0 set_digital_out_mode_gated
    0xfffffff005d0de18: 0xa9bd57f6,        # stp x22, x21, [sp, #-0x30]!
    0xfffffff005d0de1c: 0xa9014ff4,        # stp x20, x19, [sp, #0x10]
    0xfffffff005d0de20: 0xa9027bfd,        # stp x29, x30, [sp, #0x20]
    0xfffffff005d0de24: 0x910083fd,        # add x29, sp, #0x20
    0xfffffff005d0de28: 0xaa0203f3,        # mov x19, x2
    0xfffffff005d0de2c: 0xaa0103f4,        # mov x20, x1
    0xfffffff005d0de30: 0xaa0003f5,        # mov x21, x0
    0xfffffff005d0de34: 0x5282f108,        # mov w8, #0x1788
    0xfffffff005d0de38: 0x38686808,        # ldrb w8, [x0, x8]
    0xfffffff005d0de3c: 0x34000268,        # cbz w8, 0xfffffff005d0de88
    0xfffffff005d0de40: 0xf94d62a0,        # ldr x0, [x21, #0x1ac0]
    0xfffffff005d0de44: 0x9400180c,        # bl 0xfffffff005d13e74
    0xfffffff005d0de48: 0x37000060,        # tbnz w0, #0, 0xfffffff005d0de54
    0xfffffff005d0de54: 0xf94b06a0,        # ldr x0, [x21, #0x1608]
    0xfffffff005d0de58: 0x2a1403e2,        # mov w2, w20
    0xfffffff005d0de5c: 0x2a1303e3,        # mov w3, w19
    0xfffffff005d0de60: 0xf9400008,        # ldr x8, [x0]
    0xfffffff005d0de64: 0xf9407506,        # ldr x6, [x8, #0xe8]
    0xfffffff005d0de70: 0xd2800004,        # mov x4, #0
    0xfffffff005d0de74: 0xd2800005,        # mov x5, #0
    0xfffffff005d0de84: 0xd61f00c0,        # br x6
    0xfffffff005d0de88: 0xd0008268,        # adrp x8, 0xfffffff006d5b000
    0xfffffff005d0de8c: 0xf947e908,        # ldr x8, [x8, #0xfd0]
    0xfffffff005d0de90: 0xf942ed03,        # ldr x3, [x8, #0x5d8]
    0xfffffff005d0de94: 0xaa1503e0,        # mov x0, x21
    0xfffffff005d0de98: 0xaa1403e1,        # mov x1, x20
    0xfffffff005d0de9c: 0xaa1303e2,        # mov x2, x19
    0xfffffff005d0dea8: 0xa8c357f6,        # ldp x22, x21, [sp], #0x30
    # J71 cred_free / SMR callback
    0xfffffff0075f8934: 0x940000ff,        # bl 0xfffffff0075f8d30（引用计数归零）
    0xfffffff0075f8d30: 0xa9bc5ff8,        # stp x24, x23, [sp, #-0x40]!
    0xfffffff0075f8d44: 0xaa0003f3,        # mov x19, x0（cred）
    0xfffffff0075f8d48: 0xd538d097,        # mrs x23, tpidr_el1（SMR 线程状态）
    0xfffffff0075f8d7c: 0x91004014,        # add x20, x0, #0x10
    0xfffffff0075f8d90: 0xaa1503e0,        # mov x0, x21
    0xfffffff0075f8d9c: 0x97f11199,        # bl 0xfffffff00723d400
    0xfffffff0075f8dbc: 0x97f111e3,        # bl 0xfffffff00723d548
    0xfffffff0075f8df4: 0x91006261,        # add x1, x19, #0x18
    0xfffffff0075f8dfc: 0x913c0000,        # add x0, x0, #0xf00
    0xfffffff0075f8e00: 0x10000163,        # adr x3, 0xfffffff0075f8e2c（SMR callback）
    0xfffffff0075f8e08: 0x52801b02,        # mov w2, #0xd8
    0xfffffff0075f8e1c: 0x17f10d58,        # b 0xfffffff00723c37c（smr_call）
    0xfffffff0075f8e2c: 0xd10143ff,        # callback sub sp, sp, #0x50
    0xfffffff0075f8e40: 0xf85f0013,        # ldur x19, [x0, #-0x10]
    0xfffffff0075f8e98: 0x71001d1f,        # cmp w8, #7
    0xfffffff0075f8ef4: 0x528000e0,        # mov w0, #7（zfree_ro zone）
    0xfffffff0075f8f04: 0x97f4d549,        # bl 0xfffffff00732e428
    0xfffffff0075f8f18: 0xa9447bfd,        # ldp x29, x30, [sp, #0x40]
    # kauth_cred_update / kauth_cred_derive：x0=parent cred，x1=derive block，返回 kauth_cred_t
    0xfffffff0075f93c8: 0xd102c3ff,        # sub sp, sp, #0xb0
    0xfffffff0075f93d8: 0xaa0003f3,        # mov x19, x0（保存 parent cred）
    0xfffffff0075f93e4: 0x3cc38000,        # ldur q0, [x0, #0x38]（复制 cred model）
    0xfffffff0075f9414: 0xf9403c08,        # ldr x8, [x0, #0x78]（复制 cr_label）
    0xfffffff0075f9424: 0xf9400828,        # ldr x8, [x1, #0x10]（derive block invoke）
    0xfffffff0075f9428: 0x910003e2,        # mov x2, sp（model 输出）
    0xfffffff0075f942c: 0xaa0103e0,        # mov x0, x1（block 作为 x0）
    0xfffffff0075f9430: 0xaa1303e1,        # mov x1, x19（parent cred 作为回调 x1）
    0xfffffff0075f9434: 0xd63f0100,        # blr x8（derive callback）
    0xfffffff0075f9438: 0x340000c0,        # cbz w0, unchanged/ref path
    0xfffffff0075f9444: 0x97fffa4f,        # bl 0xfffffff0075f7d80（kauth_cred_alloc）
    0xfffffff0075f94e0: 0xaa1303e0,        # mov x0, x19（返回 cred）
    0xfffffff0075f94f0: 0xd65f03c0,        # ret
    0xfffffff0075f9504: 0x528000e0,        # mov w0, #7（alloc 失败释放 zone）
    0xfffffff007637ff8: 0xa901abe9,        # caller builds derive block
    0xfffffff007638008: 0x97ff04f0,        # bl 0xfffffff0075f93c8
    0xfffffff007638184: 0x97ff0491,        # second caller bl 0xfffffff0075f93c8
    # kauth_cred_proc_update：proc credential replacement loop
    0xfffffff0075f9510: 0xd10443ff,        # sub sp, sp, #0x110
    0xfffffff0075f9530: 0xaa0203f9,        # mov x25, x2（derive block）
    0xfffffff0075f9534: 0xb90017e1,        # str w1, [sp, #0x14]（action）
    0xfffffff0075f9538: 0xaa0003f4,        # mov x20, x0（proc）
    0xfffffff0075f953c: 0x97fffd03,        # bl 0xfffffff0075f8948（kauth_cred_proc_ref）
    0xfffffff0075f9540: 0xaa0003f3,        # mov x19, x0（current cred）
    0xfffffff0075f9550: 0x9103229b,        # add x27, x20, #0xc8（proc cred lock/state）
    0xfffffff0075f9554: 0x9103029c,        # add x28, x20, #0xc0（proc cred lock/state）
    0xfffffff0075f9598: 0xf9400b28,        # ldr x8, [x25, #0x10]（derive block invoke）
    0xfffffff0075f959c: 0x910063e2,        # add x2, sp, #0x18（model 输出）
    0xfffffff0075f95a0: 0xaa1903e0,        # mov x0, x25（block）
    0xfffffff0075f95a4: 0xaa1303e1,        # mov x1, x19（parent cred）
    0xfffffff0075f95a8: 0xd63f0100,        # blr x8（derive callback）
    0xfffffff0075f95ac: 0x36001c00,        # tbz w0, #0（无变更路径）
    0xfffffff0075f95b8: 0x97fff9f2,        # bl 0xfffffff0075f7d80（kauth_cred_alloc）
    0xfffffff0075f97f4: 0x36001928,        # tbz w8, #0（proc 锁更新失败重试）
    0xfffffff0075f9900: 0x52800020,        # mov w0, #1（凭据已替换）
    0xfffffff0075f9ac4: 0x52800000,        # mov w0, #0（无变更）
    0xfffffff0075f9928: 0xd65f03c0,        # ret
    0xfffffff00761772c: 0x52800001,        # caller action=PROC_SETTOKEN_NONE
    0xfffffff007617730: 0x97ff8778,        # bl 0xfffffff0075f9510
    0xfffffff007617820: 0x52800041,        # caller action=2
    0xfffffff007617824: 0x97ff873b,        # bl 0xfffffff0075f9510
    0xfffffff00761b44c: 0x52800001,        # caller action=PROC_SETTOKEN_NONE
    0xfffffff00761b450: 0x97ff7830,        # bl 0xfffffff0075f9510
    0xfffffff00762c0a8: 0xaa1603e0,        # caller x0=proc
    0xfffffff00762c0ac: 0x52800061,        # caller action=3
    0xfffffff00762c0b0: 0xaa1703e2,        # caller x2=derive block
    0xfffffff00762c0b4: 0x97ff3517,        # bl 0xfffffff0075f9510
    # set_security_token：proc + cred -> audit/security token update
    0xfffffff007638900: 0xd10243ff,        # sub sp, sp, #0x90
    0xfffffff007638920: 0xaa0103f5,        # mov x21, x1（cred）
    0xfffffff007638924: 0xaa0003f3,        # mov x19, x0（proc）
    0xfffffff00763892c: 0xf9404028,        # ldr x8, [x1, #0x80]（cred audit）
    0xfffffff007638958: 0xb940010a,        # ldr w10, [x8]
    0xfffffff00763895c: 0xb9402aa9,        # ldr w9, [x21, #0x28]
    0xfffffff007638974: 0xaa1303e0,        # mov x0, x19
    0xfffffff007638978: 0x97ffd722,        # bl 0xfffffff00762e600（proc token context）
    0xfffffff00763897c: 0xaa0003f6,        # mov x22, x0
    0xfffffff0076389dc: 0x910043e2,        # add x2, sp, #0x10（token payload）
    0xfffffff0076389e0: 0xaa1403e1,        # mov x1, x20（token context）
    0xfffffff0076389e4: 0x97f04b33,        # bl 0xfffffff00724b6b0（security token sink）
    0xfffffff0076389e8: 0x7100001f,        # cmp w0, #0
    0xfffffff0076389ec: 0x1a9f07e0,        # cset w0, ne（返回状态）
    0xfffffff007638a0c: 0xd65f03c0,        # ret
    0xfffffff0075f9824: 0x9400fc37,        # kauth_cred_proc_update action=3 调用
    0xfffffff0075f99d8: 0x9400fbca,        # kauth_cred_proc_update action=2 调用
    0xfffffff00761e098: 0x94006a1a,        # exec/credential 调用
    0xfffffff0076278c8: 0x9400440e,        # fork credential 调用
    0xfffffff00762790c: 0x940043fd,        # fork credential 调用
    # kauth_cred_setresgid / model_setresgid：更新 egid、rgid、svgid 并返回 changed
    0xfffffff0075f9c3c: 0x3101945f,        # cmn w2, #0x65（egid == KAUTH_GID_NONE）
    0xfffffff0075f9c44: 0xb9402808,        # ldr w8, [x0, #0x28]（cr_groups[0]/egid）
    0xfffffff0075f9c60: 0x7940480a,        # ldrh w10, [x0, #0x24]（group count）
    0xfffffff0075f9c6c: 0x9100b009,        # add x9, x0, #0x2c（groups[]）
    0xfffffff0075f9c74: 0xb940012b,        # ldr w11, [x9]（查找 egid）
    0xfffffff0075f9c8c: 0xb9002802,        # str w2, [x0, #0x28]（写 egid）
    0xfffffff0075f9c90: 0xb9407408,        # ldr w8, [x0, #0x74]（cr_flags）
    0xfffffff0075f9c98: 0x12800c89,        # mov w9, #-0x65（KAUTH_UID_NONE）
    0xfffffff0075f9c9c: 0x290e2009,        # stp w9, w8, [x0, #0x70]（gmuid/flags）
    0xfffffff0075f9cb8: 0xb9406809,        # ldr w9, [x0, #0x68]（cr_rgid）
    0xfffffff0075f9cc4: 0xb9006801,        # str w1, [x0, #0x68]（写 rgid）
    0xfffffff0075f9cd4: 0xb9406c09,        # ldr w9, [x0, #0x6c]（cr_svgid）
    0xfffffff0075f9ce0: 0xb9006c03,        # str w3, [x0, #0x6c]（写 svgid）
    0xfffffff0075f9ce8: 0xaa0803e0,        # mov x0, x8（返回 changed）
    0xfffffff0075f9cec: 0xd65f03c0,        # ret
    0xfffffff00761d780: 0xb9400ec1,        # caller loads GID update value
    0xfffffff00761d784: 0xaa1303e0,        # caller x0=cred model
    0xfffffff00761d788: 0xaa0103e2,        # caller w1 -> x2 (egid)
    0xfffffff00761d78c: 0xaa0103e3,        # caller w1 -> x3 (svgid)
    0xfffffff00761d790: 0x97ff712b,        # bl 0xfffffff0075f9c3c
    0xfffffff00761d794: 0x2a000294,        # orr w20, w20, w0（合并 changed）
    # ipc_object_copyin（xnu-10063）：入口保存 x0..x6，返回 x0=kern_return_t
    0xfffffff0071ea194: 0xd10343ff,        # sub sp, sp, #0xd0
    0xfffffff0071ea198: 0xa9076ffc,        # stp x28, x27, [sp, #0x70]
    0xfffffff0071ea1b4: 0xaa0503fb,        # mov x27, x5
    0xfffffff0071ea1b8: 0xaa0403fa,        # mov x26, x4
    0xfffffff0071ea1bc: 0xaa0303f7,        # mov x23, x3
    0xfffffff0071ea1c0: 0xaa0203f6,        # mov x22, x2
    0xfffffff0071ea1c4: 0xaa0103f3,        # mov x19, x1
    0xfffffff0071ea1c8: 0xaa0003f8,        # mov x24, x0
    0xfffffff0071ea220: 0x9100e3e2,        # add x2, sp, #0x38（lookup 输出）
    0xfffffff0071ea224: 0xaa1803e0,        # mov x0, x24（space）
    0xfffffff0071ea228: 0xaa1303e1,        # mov x1, x19（name）
    0xfffffff0071ea22c: 0x940019d8,        # bl 0xfffffff0071f098c
    0xfffffff0071ea254: 0xaa1803e0,        # mov x0, x24（space）
    0xfffffff0071ea258: 0xaa1303e1,        # mov x1, x19（name）
    0xfffffff0071ea25c: 0xaa1603e3,        # mov x3, x22（disposition）
    0xfffffff0071ea260: 0xaa1903e4,        # mov x4, x25（option flags）
    0xfffffff0071ea264: 0xaa1703e5,        # mov x5, x23（object/output arg）
    0xfffffff0071ea268: 0x940021ff,        # bl 0xfffffff0071f2a64
    0xfffffff0071ea340: 0xaa1403e0,        # mov x0, x20（kern_return_t）
    # xnu-10063 posix_spawn 调用者：current_task->itk_space +0x300，name，disp=0x13，out=&sp-0xd0，flags=1
    0xfffffff00761b390: 0xf9418300,        # ldr x0, [x24, #0x300]
    0xfffffff00761b394: 0xd10343a3,        # sub x3, x29, #0xd0
    0xfffffff00761b398: 0x52800262,        # mov w2, #0x13
    0xfffffff00761b39c: 0xd2800004,        # mov x4, #0
    0xfffffff00761b3a0: 0xd2800005,        # mov x5, #0
    0xfffffff00761b3a4: 0x52800026,        # mov w6, #1
    0xfffffff00761b3a8: 0x97ef3b7b,        # bl 0xfffffff0071ea194
    0xfffffff00761b3ac: 0x350013c0,        # cbnz w0, error path
    # ipc_object_copyout：x0=space，x1=object，w2=disposition，x3=name/output pointer；返回 kern_return_t
    0xfffffff0071eb140: 0xd10143ff,        # sub sp, sp, #0x50
    0xfffffff0071eb144: 0xa9015ff8,        # stp x24, x23, [sp, #0x10]
    0xfffffff0071eb148: 0xa90257f6,        # stp x22, x21, [sp, #0x20]
    0xfffffff0071eb14c: 0xa9034ff4,        # stp x20, x19, [sp, #0x30]
    0xfffffff0071eb150: 0xa9047bfd,        # stp x29, x30, [sp, #0x40]
    0xfffffff0071eb154: 0x910103fd,        # add x29, sp, #0x40
    0xfffffff0071eb158: 0xaa0303f3,        # mov x19, x3（name/output）
    0xfffffff0071eb15c: 0xaa0103f4,        # mov x20, x1（object）
    0xfffffff0071eb160: 0x7100485f,        # cmp w2, #0x12
    0xfffffff0071eb164: 0x540001e0,        # b.eq type 0x12 path
    0xfffffff0071eb168: 0x7100445f,        # cmp w2, #0x11
    0xfffffff0071eb170: 0xb9400288,        # ldr w8, [x20]
    0xfffffff0071eb178: 0x52800017,        # mov w23, #0（成功输出状态初始化）
    0xfffffff0071eb1a8: 0xaa1403e0,        # mov x0, x20（object 操作）
    0xfffffff0071eb1b0: 0x52800017,        # mov w23, #0（另一成功路径）
    0xfffffff0071eb274: 0xb9000277,        # str w23, [x19]（写回 name/output）
    0xfffffff0071eb288: 0x910143ff,        # add sp, sp, #0x50
    # ipc_port_lock（J71 ipc_object_lock）：x0=object，w1=对象类型选择，port 调用传 0；返回时持 x0+0xc 锁
    0xfffffff0071e9dc4: 0xa9bf7bfd,        # stp x29, x30, [sp, #-0x10]!
    0xfffffff0071e9de0: 0x7100043f,        # cmp w1, #1
    0xfffffff0071e9de8: 0x9100c10b,        # add x11, x8, #0x30
    0xfffffff0071e9e5c: 0x91003100,        # add x0, x8, #0xc（锁字）
    0xfffffff0071e9e70: 0x52a02009,        # mov w9, #0x1000000
    # ipc_kobject_make_send_lazy_alloc_port：x0=port_store，x1=kobject，w2=type，w3=opts
    0xfffffff00720d00c: 0xa9bc5ff8,        # stp x24, x23, [sp, #-0x40]!
    0xfffffff00720d028: 0xf9400015,        # ldr x21, [x0]（原 port）
    0xfffffff00720d03c: 0x32000462,        # orr w2, w3, #3
    0xfffffff00720d048: 0x97ffff58,        # bl ipc_kobject_alloc_port
    0xfffffff00720d050: 0xc85f7ef5,        # ldxr x21, [x23]
    0xfffffff00720d058: 0xc808fef6,        # stlxr w8, x22, [x23]
    0xfffffff00720d094: 0x97ff734c,        # bl ipc_port_lock (w1=0 回滚路径)
    0xfffffff00720d0a4: 0x97fffd1b,        # bl ipc_kobject_dealloc_port_and_unlock
    0xfffffff00720d0b4: 0x94000010,        # bl ipc_kobject_make_send_nsrequest
    # ipc_kobject_dealloc_port_and_unlock：x0=port（已锁且 active），w1=mscount，w2=type
    0xfffffff00720c510: 0xd10103ff,        # sub sp, sp, #0x40
    0xfffffff00720c520: 0x7100d85f,        # cmp w2, #0x36
    0xfffffff00720c538: 0x6b02011f,        # cmp w8, w2（类型校验）
    0xfffffff00720c560: 0x8b08152a,        # add x10, x9, x8, lsl #5（ops 表项）
    0xfffffff00720c578: 0xf9400d08,        # ldr x8, [x8, #0x18]（destroy 回调）
    0xfffffff00720c588: 0xf9402413,        # ldr x19, [x0, #0x48]（返回旧 kobject）
    0xfffffff00720c5b4: 0x97ff81d7,        # bl ipc_port_dealloc_special_and_unlock
    # clcd_swap 包装入口（IOMobileFramebufferUserClient）：x0=this，x1=record，w2=size
    0xfffffff005cb922c: 0xd10103ff,        # sub sp, sp, #0x40                （SITES clcd_swap）
    0xfffffff005cb9250: 0xf1142108,        # subs x8, x8, #0x508             只收 0x508
    0xfffffff005cb92d8: 0xf9406c40,        # ldr x0, [x2, #0xd8]             provider = this+0xd8
    0xfffffff005cb92e4: 0xf942c908,        # ldr x8, [x8, #0x590]            swap_submit 槽
    0xfffffff005cb92e8: 0xd2800003,        # mov x3, #0
}

# 已确认不存在/不适用：名字 -> 依据。这些不是“还没查”，不在 PENDING 中，也不生成挂钩点。
# 仍不能确认的项才留在下面的 PENDING。
UNAVAILABLE = {
    "cred_create": ("J71 kauth_cred_create 0xfffffff0075f9330 直接从模型 cred +0x80 取 16 字节 audit 模板填栈模型，"
                    "再调用 kauth_cred_alloc 0xfffffff0075f7d80；没有 T7001 式内联 alloc/写 audit_default_se 的指令序列，"
                    "旧挂钩点不存在。"),
    "cred_dup1": ("J71 kauth_cred_update 0xfffffff0075f93c8 使用 derive block（x0=parent cred，x1=block，"
                  "block+0x10 为 invoke），分配由 kauth_cred_alloc 完成并整体比较/复制 +0x18/+0x80；"
                  "没有可单独挂钩的 T7001 式 dup 写 cr_audit 序列，旧挂钩点不存在。"),
    "cred_dup2": ("J71 未定位 T7001 的 kauth_cred_copy_real 式 dup 挂钩点；凭据分配统一由 kauth_cred_alloc "
                  "0xfffffff0075f7d80 的 SMR 哈希去重/分配处理（audit 在 +0x80 比较并复制），旧挂钩点不存在。"),
    "iogpu_queue": ("J71 的 AGXCommandQueue 是内部队列类（分配器 0xfffffff00600cb70，实例 vtable 0xfffffff006e18648，"
                    "对象大小 0x8d8），不是 IOUserClient；无 AGXCommandQueueUserClient/CommandQueueUserClient 字符串，"
                    "也无 externalMethod 入口。J171 iPadOS 15.7 V2 分支同样不挂 queue。"),
    "sugid_uid": ("J71 kernelcache 无 exec_handle_sugid/handle_mac_transition/leave_sugid_clear 字符串或符号；"
                  "exec_mach_imgact 0xfffffff007615b28 的 CFG 片段 0x7615b28..0x76164f4 内 T7001 契约原字 "
                  "0x52800017/0x52800037 均 0 命中，旧 sugid 入口不存在。"),
    "sugid_gid": "同 sugid_uid：J71 的 exec 路径无 handle_mac_transition 三条入口。",
    "sugid_mac": "同 sugid_uid：J71 的 exec 路径无 handle_mac_transition 三条入口。",
    "SUGID_PROC": "随 sugid_* 挂钩点不存在而不适用：J71 exec 路径没有可确认的 SUGID proc 寄存器契约。",
    "SUGID_VATTR": "随 sugid_* 挂钩点不存在而不适用：J71 exec 路径没有可确认的 vattr 读取入口/偏移。",
    "audit_default_se": ("J71 无 audit_default_se 导出/字符串；kauth_cred_create/update 从模型 +0x80 继承 audit，"
                         "不写该全局。hooks.S 的默认会话改为 NULL 分支（AUDIT_DEFAULT_NULL），不再引用该符号。"),
    "kauth_cred_setresuid": ("J71 无独立 5 参数 out-of-line 入口；UID 更新内联在 kauth_cred_proc_update 回调 "
                             "0xfffffff007637308/0xfffffff0076377fc/0xfffffff007637df0（写 model cred "
                             "+0x18/+0x1c/+0x20/+0x70/+0x74），且 proc_update ABI 为 bool invoke(block,old,model)。"
                             "旧 setuid.c 的 setresuid 路径不存在，已由 NO_SUGID_HOOKS 关闭。"),
}

# 仍待验证：名字 -> 缺少的证据
PENDING = {}


# T7001 表里有、但共用源文件（xnu/*.c、hooks.S）不引用的符号：grep 无引用，链接不需要，不填
UNUSED = set()  # unix_syscall_return 已确认并入 SYMBOLS（sysv_msg 取消点引用）


# 指向 __PRELINK_TEXT 的 adrp 指纹：va -> 原生内核的目标页。kc.macos_kextport 的
# kc_expand 把 __PRELINK_TEXT 整体下移 N 并合法重写 kext 代码里指向该段的 adrp
# （配对 add 的页内偏移不变），构建时 verify 面对的是扩容后的内核，这条指令的
# 编码随移位量变化（实测 N=0x2fc000 时 0xd0ffbb0a -> 0xd0ffa32a，分发表内容
# 在新地址逐字节一致）。verify 按段头里 __PRELINK_TEXT 的实际起点重算期望编码，
# 未扩容（原生内核/check_sites）时移位为 0、期望即原字；其余指纹仍逐字核对。
PRELINK_ADRP = {0xfffffff005cf4d0c: 0xfffffff005456000}
_ORIG_PRELINK_TEXT = 0xfffffff005364000


def _prelink_text_shift(data):
    """__PRELINK_TEXT 相对原生起点的下移量（未扩容为 0）；解析 Mach-O 段命令。"""
    import struct
    ncmds = struct.unpack_from("<I", data, 16)[0]
    off = 32
    for _ in range(ncmds):
        cmd, length = struct.unpack_from("<II", data, off)
        if cmd == 0x19 and data[off + 8:off + 24].rstrip(bytes([0])) == b"__PRELINK_TEXT":
            vmaddr = struct.unpack_from("<Q", data, off + 24)[0]
            return _ORIG_PRELINK_TEXT - vmaddr
        off += length
    raise ValueError("T8010 xnu_sites：找不到 __PRELINK_TEXT 段")


def _adrp_word(va, rd, target_page):
    imm = (target_page - (va & ~0xFFF)) >> 12
    return 0x90000000 | ((imm & 3) << 29) | (((imm >> 2) & 0x7FFFF) << 5) | rd


def verify(data, word):
    """逐字核对 FINGERPRINTS 与 SITES/WORDS 原指令；data 为内核字节，word(va) 读一条指令。"""
    if KERNEL_VERSION not in data:
        raise ValueError("T8010 xnu_sites：宿主内核版本串不符")
    shift = None
    for va, expect in FINGERPRINTS.items():
        if va in PRELINK_ADRP:
            if shift is None:
                shift = _prelink_text_shift(data)
            expect = _adrp_word(va, expect & 0x1F, PRELINK_ADRP[va] - shift)
        got = word(va)
        if got != expect:
            raise ValueError(f"T8010 xnu_sites：FINGERPRINT @ {va:#x} 期望 {expect:#010x}，实际 {got:#010x}")
    for name, s in SITES.items():
        for i, expect in enumerate(s["words"]):
            if word(s["site"] + 4 * i) != expect:
                raise ValueError(f"T8010 xnu_sites：挂钩点 {name} @ {s['site'] + 4 * i:#x} 原指令不符")
    for name, (va, old, _) in WORDS.items():
        if word(va) != old:
            raise ValueError(f"T8010 xnu_sites：{name} @ {va:#x} 原指令不符")

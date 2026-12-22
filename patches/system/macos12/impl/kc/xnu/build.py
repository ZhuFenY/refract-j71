"""把 iOS 内核裁掉的 xnu 功能编回宿主：审计会话（audit_session.c）、setuid 可执行文件（setuid.c）、
csrctl（csr.c）、
identitysvc（identitysvc.c）、
macOS 有而 iOS 没编的 sysctl 节点（sysctl_compat.c）、sendfile（sendfile.c）、
SysV IPC 信号量/消息队列/共享内存（sysv_*.c）、GPU 加速器 macOS→iOS 协议翻译（iogpu_compat.c）、IOMFB swap 记录 0x320→0x318（hooks.S hk_clcd_swap）、
ADBE0 当前数字输出模式：getBlock 块 0x3f 读、setDigitalOutMode 设（hooks.S hk_adbe_getblock/setmode）。

代码放 __PLK_TEXT_EXEC 空闲区，可变状态放 __DATA 段尾（__bss 之后到段末的空闲页内空间）。
宿主相关的挂钩点、寄存器、内部函数由设备层的 sites 模块给出（见 patches/device/<设备>/macos12）；
sysent 与 posix_spawn 端口动作跳转表按特征定位（syscalls.py）。
"""
import hashlib
import json
import struct
from datetime import datetime, timezone
from pathlib import Path

from patches.lib import kcc
from patches.lib.cave import allocate_prelink, allocate_section_padding
from patches.lib.kernel import Kernel
from patches.system.macos12.impl.kc.syscalls import ENTRY, spawn_port_actions, sysent

HERE = Path(__file__).parent
NOP = 0xd503201f
SYSCALLS = {351: "refract_audit_auditon", 353: "refract_audit_getauid", 354: "refract_audit_setauid",
            357: "refract_audit_getaudit_addr", 358: "refract_audit_setaudit_addr",
            428: "refract_audit_session_self", 429: "refract_audit_session_join",
            432: "refract_audit_session_port", 483: "refract_csrctl", 293: "refract_identitysvc",
            337: "refract_sendfile",
            251: "refract_semsys", 254: "refract_semctl", 255: "refract_semget", 256: "refract_semop",
            252: "refract_msgsys", 258: "refract_msgctl", 259: "refract_msgget", 260: "refract_msgsnd",
            261: "refract_msgrcv", 418: "refract_msgsnd_nocancel", 419: "refract_msgrcv_nocancel",
            253: "refract_shmsys", 262: "refract_shmat", 263: "refract_shmctl", 264: "refract_shmdt",
            265: "refract_shmget"}
ARGS = {483: (3, 12), 293: (2, 8), 337: (6, 28),
        251: (5, 20), 252: (5, 20), 254: (4, 16), 255: (3, 12), 256: (3, 12), 258: (3, 12),
        259: (2, 8), 260: (4, 16), 261: (5, 20), 418: (4, 16), 419: (5, 20),
        253: (4, 16), 262: (3, 12), 263: (3, 12), 264: (1, 4), 265: (3, 12)}
RETTYPE = {261: 6, 419: 6, 262: 4}                 # sy_return_type（表项 +16）：SSIZE_T=6，ADDR_T=4；桩是 INT                       # iOS 表项是 ENOSYS 桩，参数个数/字节为 0：(sy_narg, sy_arg_bytes)
PSPA_AU_SESSION = 2
BUILD_MODES = ("normal", "experimental-incomplete")

# PENDING entries that are safe to leave out of this experimental link only:
# they are optional hook sites and have no source-level/link-level dependency.
# Everything else is deliberately a hard blocker until its address/contract is
# confirmed or the source is explicitly redesigned.
EXPERIMENTAL_OPTIONAL_PENDING = frozenset({
    "iogpu_newuc", "iogpu_dev", "iogpu_queue", "clcd_swap",
})
EXPERIMENTAL_REQUIRED_REASONS = {
    "cred_create": "hooks.S requires CREATE_MODEL/CREATE_NEW and the cred-create hook contract",
    "cred_dup1": "hooks.S requires DUP1_MODEL/DUP1_NEW and the cred-dup contract",
    "cred_dup2": "hooks.S requires DUP2_MODEL/DUP2_NEW and the cred-copy contract",
    "sugid_uid": "hooks.S/setuid.c require a confirmed sugid hook and kauth_cred_setresuid contract",
    "sugid_gid": "hooks.S requires a confirmed sugid hook and SUGID register contract",
    "sugid_mac": "hooks.S requires a confirmed sugid hook and MAC-transition contract",
    "SUGID_PROC": "hooks.S requires SUGID_PROC for sugid hooks",
    "SUGID_VATTR": "hooks.S requires SUGID_VATTR for sugid hooks",
    "audit_default_se": "audit_session.c/hooks.S reference the missing audit_default_se symbol",
    "ipc_kobject_make_send_lazy_alloc_port": "audit_session.c links this IPC helper",
    "ipc_port_lock": "audit_session.c links this IPC lock helper",
    "ipc_kobject_dealloc_port_and_unlock": "audit_session.c links this IPC deallocation helper",
    "kauth_cred_setresuid": "setuid.c links this credential helper",
}


def _b(pc, target):
    delta = target - pc
    if delta % 4 or not -(1 << 27) <= delta < (1 << 27):
        raise ValueError(f"branch out of range: {pc:#x}->{target:#x}")
    return 0x14000000 | ((delta >> 2) & 0x3ffffff)


def _word(kernel, va):
    return struct.unpack_from("<I", kernel.data, kernel.offset(va, 4))[0]


def data_slack(kernel):
    seg = next(s for s in kernel.segs if s["name"] == "__DATA")
    start = (max(s["addr"] + s["size"] for s in seg["sections"]) + 15) & ~15
    return start, seg["vm"] + seg["vs"] - start


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _manifest(work, sites, mode, *, status, input_path, fingerprints, skipped, required,
              output_path=None, error=None):
    output_sha = _sha256(output_path) if output_path and Path(output_path).is_file() else None
    manifest = {
        "target_device": getattr(sites, "TARGET_DEVICE", "unknown"),
        "firmware": getattr(sites, "TARGET_FIRMWARE", "unknown"),
        "kernel_version": sites.KERNEL_VERSION.decode(errors="replace"),
        "build_mode": mode,
        "status": status,
        "build_time_utc": datetime.now(timezone.utc).isoformat(),
        "input_kernel": str(input_path),
        "input_sha256": _sha256(input_path),
        "applied_sites": {k: {"site": hex(v["site"]), "words": [hex(x) for x in v["words"]]}
                          for k, v in sites.SITES.items()},
        "applied_words": {k: {"address": hex(v[0]), "old": hex(v[1]), "new": hex(v[2])}
                          for k, v in sites.WORDS.items()},
        "applied_symbols": {k: hex(v) for k, v in sites.SYMBOLS.items()},
        "fingerprints": {"result": fingerprints, "count": len(sites.FINGERPRINTS)},
        "skipped_pending": sorted(skipped),
        "required_pending": {k: EXPERIMENTAL_REQUIRED_REASONS.get(k, "not allowlisted")
                              for k in sorted(required)},
        "output_kernel": str(output_path) if output_path else None,
        "output_sha256": output_sha,
        "boot_test_eligible": False,
        "boot_readiness": "not_ready",
    }
    if error:
        manifest["error"] = error
    path = Path(work) / "experimental-incomplete-manifest.json"
    path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    return path


def _validate_known(kernel, sites):
    """Validate every already-known fingerprint/site/word/spawn contract."""
    if hasattr(sites, "verify"):
        sites.verify(kernel.data, lambda va: _word(kernel, va))
    if not (sites.SITES and sites.WORDS and sites.SPAWN and sites.SYMBOLS):
        raise ValueError("xnu 挂钩表未完成：设备层 xnu_sites 的 SITES/WORDS/SPAWN/SYMBOLS 必须全部填写，拒绝复用其他设备的地址")
    for name, s in sites.SITES.items():
        got = tuple(_word(kernel, s["site"] + 4 * i) for i in range(len(s["words"])))
        if got != s["words"]:
            raise ValueError(f"挂钩点 {name} @ {s['site']:#x} 原指令不符")
    for name, (va, old, _) in sites.WORDS.items():
        if _word(kernel, va) != old:
            raise ValueError(f"挂钩点 {name} @ {va:#x} 原指令不符")
    sp = sites.SPAWN
    for key in ("next", "done"):
        if _word(kernel, sp[key]) != sp[f"{key}_word"]:
            raise ValueError(f"posix_spawn {key} 原指令不符")


def build(input_path, output_dir, sites, mode="normal"):
    if mode not in BUILD_MODES:
        raise ValueError(f"未知 xnu 构建模式: {mode!r}（可选: {', '.join(BUILD_MODES)}）")
    work = Path(output_dir)
    work.mkdir(parents=True, exist_ok=True)
    kernel = Kernel(input_path)
    if sites.KERNEL_VERSION not in kernel.data:
        raise ValueError("宿主内核版本与挂钩点表不符")
    pending = set(getattr(sites, "PENDING", {}))
    if mode == "normal" and pending:
        raise ValueError(f"xnu 挂钩表仍有 {len(sites.PENDING)} 项待验证（{', '.join(sorted(sites.PENDING))}），拒绝构建")
    if mode == "experimental-incomplete":
        # Experimental mode still runs every existing fingerprint/site/word check.
        try:
            _validate_known(kernel, sites)
        except Exception as exc:
            _manifest(work, sites, mode, status="refused", input_path=input_path,
                      fingerprints="failed", skipped=(), required=pending,
                      error=str(exc))
            raise
        required = pending - EXPERIMENTAL_OPTIONAL_PENDING
        skipped = pending & EXPERIMENTAL_OPTIONAL_PENDING
        if required:
            _manifest(work, sites, mode, status="refused", input_path=input_path,
                      fingerprints="passed", skipped=skipped, required=required,
                      error="required PENDING entries block experimental build")
            details = "; ".join(f"{k}: {EXPERIMENTAL_REQUIRED_REASONS.get(k, 'not allowlisted')}"
                                for k in sorted(required))
            raise ValueError(f"experimental-incomplete 拒绝：仍有构建必需 PENDING（{details}）")
    else:
        skipped = set()
        required = pending
    if mode == "normal":
        _validate_known(kernel, sites)
    sp = sites.SPAWN

    symbols = {k.lstrip("_"): v for k, v in kernel.symbols().items()}
    symbols.update(sites.SYMBOLS)
    objs = kcc.compile_sources([HERE / "audit_session.c", HERE / "setuid.c", HERE / "csr.c", HERE / "identitysvc.c", HERE / "sysctl_compat.c", HERE / "bootstate.c",
                                 HERE / "sendfile.c", HERE / "sysv_ipc.c", HERE / "sysv_sem.c", HERE / "sysv_msg.c",
                                 HERE / "sysv_shm.c", HERE / "iogpu_compat.c", HERE / "hooks.S"], work, defines=sites.DEFINES)
    data_base, room = data_slack(kernel)
    code, data_size, _ = kcc.link(objs, 0xfffffff000000000, data_base, symbols)
    if data_size > room:
        raise ValueError(f"可写状态 {data_size:#x} 字节放不进 __DATA 段尾（{room:#x}）")
    try:
        base = allocate_prelink(kernel, len(code))
    except ValueError:                      # __PLK_TEXT_EXEC 空隙不够：__hib_text 与 __text 之间的填充
        base = allocate_section_padding(kernel, len(code))
    code, data_size, labels = kcc.link(objs, base, data_base, symbols)
    labels = {k.lstrip("_"): v for k, v in labels.items()}

    def put(label, word):
        at = labels[label] - base
        if struct.unpack_from("<I", code, at)[0] != NOP:
            raise ValueError(f"占位 {label} 不是 NOP")
        struct.pack_into("<I", code, at, word)

    data = bytearray(kernel.data)
    report = dict(cave=hex(base), code_size=len(code), data=hex(data_base), data_size=data_size, sites={})
    for name, s in sites.SITES.items():
        stub, site = labels[f"hk_{name}"], s["site"]
        if s["replay"]:
            put(f"hk_{name}_orig", s["words"][0])
            put(f"hk_{name}_back", _b(labels[f"hk_{name}_back"], site + 4))
        else:
            put(f"hk_{name}_back", _b(labels[f"hk_{name}_back"], site + 4 * len(s["words"])))
        struct.pack_into("<I", data, kernel.offset(site, 4), _b(site, stub))
        report["sites"][name] = hex(site)

    for name, (va, _, new) in sites.WORDS.items():
        struct.pack_into("<I", data, kernel.offset(va, 4), new)
    report["words"] = {name: hex(va) for name, (va, _, _) in sites.WORDS.items()}

    put("hk_spawn_next", _b(labels["hk_spawn_next"], sp["next"]))
    put("hk_spawn_done", _b(labels["hk_spawn_done"], sp["done"]))
    table, call = sysent(kernel)
    switch = spawn_port_actions(kernel, call)
    if _word(kernel, sp["restore"]) != sp["restore_word"]:
        raise ValueError("posix_spawn 出错路径的恢复指令不符")
    for extra in ("restore2", "restore3"):
        if extra in sp and _word(kernel, sp[extra]) != sp[f"{extra}_word"]:
            raise ValueError(f"posix_spawn 出错路径的恢复指令 {extra} 不符")
    rel = labels["hk_spawn"] - switch["base"]
    struct.pack_into("<i", data, kernel.offset(switch["table"] + 4 * PSPA_AU_SESSION, 4), rel)
    # 第一遍预校验表：type 2 原本落进 default（EINVAL），先于上面的分发表，不改的话 hk_spawn 根本走不到
    pre = lambda i: struct.unpack_from("<i", kernel.data, kernel.offset(sp["precheck_table"] + 4 * i, 4))[0]
    if "precheck_default" in sp:
        # T8010：type 0/1 不共用表项（0 是继续、1 是异常端口计数），改为核对 type 2 落 default 且继续项明确
        ok = sp["precheck_base"] + pre(PSPA_AU_SESSION) == sp["precheck_default"]
        ok = ok and pre(PSPA_AU_SESSION) != pre(0)
        if "precheck_continue" in sp:
            ok = ok and sp["precheck_base"] + pre(0) == sp["precheck_continue"]
    else:
        ok = pre(0) == pre(1) and sp["precheck_base"] + pre(PSPA_AU_SESSION) == sp["done"]
    if not ok:
        raise ValueError("posix_spawn 端口动作预校验表与预期不符")
    struct.pack_into("<i", data, kernel.offset(sp["precheck_table"] + 4 * PSPA_AU_SESSION, 4), pre(0))
    report["spawn"] = dict(table=hex(switch["table"]), stub=hex(labels["hk_spawn"]), precheck=hex(sp["precheck_table"]))

    for nr, label in SYSCALLS.items():
        struct.pack_into("<Q", data, kernel.offset(table + nr * ENTRY, 8), labels[label])
        if nr in ARGS:
            struct.pack_into("<hH", data, kernel.offset(table + nr * ENTRY + 20, 4), *ARGS[nr])
        if nr in RETTYPE:
            struct.pack_into("<i", data, kernel.offset(table + nr * ENTRY + 16, 4), RETTYPE[nr])
    report["sysent"] = {nr: hex(labels[label]) for nr, label in SYSCALLS.items()}

    off = kernel.offset(base, len(code))
    data[off:off + len(code)] = code
    out = work / ("kc.xnu.experimental-incomplete.raw" if mode == "experimental-incomplete" else "kc.xnu.raw")
    out.write_bytes(data)
    report["output_kernel"] = str(out)
    report["mode"] = mode
    if mode == "experimental-incomplete":
        manifest = _manifest(work, sites, mode, status="built", input_path=input_path,
                             fingerprints="passed", skipped=skipped, required=required,
                             output_path=out)
        report["experimental_manifest"] = str(manifest)
    (work / ("xnu.experimental-incomplete.json" if mode == "experimental-incomplete" else "xnu.json")).write_text(json.dumps(report, indent=2) + "\n")
    return report

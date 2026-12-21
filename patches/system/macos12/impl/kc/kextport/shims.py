"""iOS 内核（xnu-8020 embedded 配置）没有、macOS kext 要用的接口：小段桩函数，接在移植 kext 的代码后。

每项是指令序列：int 为指令字，("bl"/"b", 内核符号) 为到 iOS 内核的调用。语义对齐 macOS：
- csr_check：与内核 csrctl（kc/xnu/csr.c）同一活动配置 0xfff（全开，含 APPLE_INTERNAL），
  不含的位返回 EPERM；两边不一致时 launchd 会把所有系统服务当成非系统服务。
- _MALLOC/_FREE（macOS 老接口，embedded 已删）：kalloc_data / kfree_data_addr（按地址释放，不需要大小）；
  M_NOWAIT=1、M_ZERO=4 与 Z_NOWAIT/Z_ZERO 同值。
- csproc_disable_enforcement / csfg_get_supplement_*：embedded 没有补充签名，返回空。
- AMFI 的 proc 版接口（iOS AMFI 没导出）：用内核的 task 级 entitlement 接口实现；isHardeningEnabled /
  isCodeDirectoryHashInJitCache 恒 false。
"""
import struct

RET = 0xd65f03c0
PROLOGUE = [0xa9be7bfd, 0x910003fd, 0xa90153f3]          # stp x29,x30,[sp,#-32]!; mov x29,sp; stp x19,x20,[sp,#16]
EPILOGUE = [0xa94153f3, 0xa8c27bfd, RET]                 # ldp x19,x20,[sp,#16]; ldp x29,x30,[sp],#32; ret

SHIMS = {
    "_csr_check": [0x5281ffe1, 0x6a210001, 0x52800020, 0x1a8003e0, RET],   # mov w1,#0xfff; bics w1,w0,w1; mov w0,#1; csel w0,wzr,w0,eq
    "__MALLOC": [0x528000a1, 0x0a010041, ("b", "_kalloc_data_external")],           # mov w1,#5; and w1,w2,w1
    "__FREE": [("b", "_kfree_data_addr_external")],
    # macOS 老接口 kalloc(size)/kfree(addr, size)：embedded 17 不再导出，按 __MALLOC/__FREE 同义转发
    "_kalloc": [0x52800001, ("b", "_kalloc_data_external")],                # mov w1,#0 (Z_WAITOK)
    "_kfree": [("b", "_kfree_data_addr_external")],
    # IORPCMessageFromMach(msg, reply)：17 内核内联后无导出；按 macOS 12 指令语义复刻（坏 id 返回 NULL）
    "_IORPCMessageFromMach": [
        0x5296d189, 0x72a9b449, 0x3200012a, 0x7100003f, 0x1a891149, 0xb9401c0b, 0x6b09017f, 0x54000241,
        0xaa0003e8, 0xb9402009, 0x91009000, 0x34000169, 0xb940050a, 0x8b080148, 0xeb08001f, 0x54000102,
        0x39402c0a, 0x7100055f, 0x540000a8, 0x91004000, 0x71000529, 0x54fffe1b, 0xd65f03c0, 0xd2800000,
        0xd65f03c0, 0xd2800000, 0xd65f03c0,
    ],
    "_csproc_disable_enforcement": [RET],
    "_csfg_get_supplement_cdhash": [0xd2800000, RET],                                # mov x0,#0
    "_csfg_get_supplement_platform_binary": [0x52800000, RET],
    # AMFIEntitlementGetBool(proc, key, bool *out) → IOReturn：*out = IOTaskHasEntitlement(proc_task(proc), key)
    "__ZN24AppleMobileFileIntegrity22AMFIEntitlementGetBoolEP4procPKcPb":
        PROLOGUE + [0xaa0103f3, 0xaa0203f4, ("bl", "_proc_task"), 0xaa1303e1,       # mov x19,x1; mov x20,x2; …; mov x1,x19
                    ("bl", "_IOTaskHasEntitlement"), 0x39000280, 0x52800000] + EPILOGUE,   # strb w0,[x20]; mov w0,#0
    # copyEntitlement(proc, key) → 带引用的 OSObject
    "__ZN24AppleMobileFileIntegrity15copyEntitlementEP4procPKc":
        PROLOGUE + [0xaa0103f3, ("bl", "_proc_task"), 0xaa1303e1,
                    ("bl", "__ZN12IOUserClient21copyClientEntitlementEP4taskPKc")] + EPILOGUE,
    "__ZN24AppleMobileFileIntegrity18isHardeningEnabledEv": [0x52800000, RET],
    "__ZN24AppleMobileFileIntegrity29isCodeDirectoryHashInJitCacheEP4procPKh": [0x52800000, RET],
}


def assemble(name, at, ksyms):
    out = b""
    for item in SHIMS[name]:
        pc = at + len(out)
        if isinstance(item, int):
            out += struct.pack("<I", item)
            continue
        op, sym = item
        d = (ksyms[sym] - pc) >> 2
        if not -(1 << 25) <= d < (1 << 25):
            raise ValueError(f"桩 {name} 到 {sym} 超出 ±128MB")
        out += struct.pack("<I", (0x94000000 if op == "bl" else 0x14000000) | (d & 0x3ffffff))
    return out

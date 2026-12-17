"""T8010/J71 macOS xnu 挂钩表占位。

所有地址必须从 J71 原生宿主 kernelcache 重新分析后填写。构建入口会
先检查 KERNEL_VERSION，防止将 J81/T7001 的地址写入 T8010 内核。
"""

KERNEL_VERSION = b"root:xnu-10063.142.1.703.8~1/RELEASE_ARM64_T8010"
SITES = {}
WORDS = {}
SPAWN = {}
SYMBOLS = {}
DEFINES = {}

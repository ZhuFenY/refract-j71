#!/bin/bash
# 从测试 iPad 6（iPad7,5 / J71bAP / T8010，当前 iPadOS 17.7.11）提取本机 IM4M/APTicket。
# 只读 LLB 位置的 ticket：临时引导 SSH ramdisk 读取，不安装/恢复/更新/写分区。
#
# 用法：tools/extract_j71_im4m.sh [--build] [--yes]
#   --yes    跳过确认（仍需先手动把设备放进 DFU）
#   --build  提取成功后继续本地构建（不接触设备）
#   DFU_WAIT=<秒> 控制等待设备进入 DFU 的时长，默认 180。
#
# 这一步只用 SSH（不依赖尚未完成的 T8010 ramdisk 内核补丁）。IM4M 只接受这台
# 测试设备当前系统读出的 ticket；不会借用其他设备或其他系统版本的 IM4M。

set -u -o pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LOG="$ROOT/work/j71-extract-im4m-$(date +%Y%m%d-%H%M%S).log"
mkdir -p "$ROOT/work"
exec > >(tee "$LOG") 2>&1

say(){ printf '\n== %s ==\n' "$1"; }
fail(){ echo "错误：$1"; echo "日志：$LOG"; exit 1; }

BUILD=0
ASSUME_YES=0
for arg in "$@"; do
  case "$arg" in
    --build) BUILD=1 ;;
    --yes) ASSUME_YES=1 ;;
    -h|--help) sed -n '1,14p' "$0"; exit 0 ;;
    *) fail "未知参数：${arg}（见 --help）" ;;
  esac
done

say "安全边界"
echo "本脚本只从连接的测试 iPad 6 读取本机 IM4M/APTicket。"
echo "不会安装/恢复/更新/写分区；不会运行 all/install/boot 子命令。"
if [ "$ASSUME_YES" != 1 ]; then
  read -r -p "确认这是测试 iPad 6（iPadOS 17.7.11 / iPad7,5 / j71bap）？(yes/no): " answer
  [ "$answer" = yes ] || fail "已停止。"
fi

say "仓库与工具"
cd "$ROOT" || fail "无法进入仓库根目录 ${ROOT}。"
[ -x .venv/bin/python ] || fail "缺少 .venv/bin/python。"
[ -x tools/SSHRD_Script/Darwin/gaster ] || fail "缺少 Darwin gaster。"
[ -x tools/SSHRD_Script/Darwin/irecovery ] || fail "缺少 Darwin irecovery。"
[ -x tools/SSHRD_Script/Darwin/sshpass ] || fail "缺少 Darwin sshpass。"
[ -x tools/img4lib/img4 ] || fail "缺少 tools/img4lib/img4。"
[ -f devices/j71.py ] || fail "当前仓库不是 refract-j71。"
[ -f ipsw/iPad_64bit_TouchID_ASTC_17.7.11_21H461_Restore.ipsw ] \
  || fail "缺少 17.7.11 IPSW（生成 SSH ramdisk 需要）。"
# 设备端 LLB 读取器用仓库内预编译的 tools/refract-llb（core/llb.py 优先使用），
# 因此这一步不再需要 Xcode / iPhoneOS SDK。

IRECOVERY="$ROOT/tools/SSHRD_Script/Darwin/irecovery"
query(){ "$IRECOVERY" -q 2>&1 || true; }

say "设备检查（只读）"
Q="$(query)"
printf '%s\n' "$Q"
if printf '%s' "$Q" | grep -q 'MODEL:' && ! printf '%s' "$Q" | grep -qE 'MODEL: (j71bap|iPad7,5)'; then
  fail "连接的设备不是 j71bap / iPad7,5。"
fi
if printf '%s' "$Q" | grep -q 'PRODUCT:' && ! printf '%s' "$Q" | grep -q 'PRODUCT: iPad7,5'; then
  fail "连接的设备 PRODUCT 不是 iPad7,5。"
fi
if printf '%s' "$Q" | grep -q 'CPID:' && ! printf '%s' "$Q" | grep -qE 'CPID: (0x)?8010'; then
  fail "连接的设备 CPID 不是 T8010 (0x8010)。"
fi

WAIT="${DFU_WAIT:-180}"
if ! printf '%s' "$Q" | grep -q 'MODE: DFU'; then
  echo "当前不在 DFU。请：关机；按住 Home + 电源约 10 秒；松开电源后继续按住 Home，"
  echo "直到电脑检测到 DFU。等待设备进入 DFU（最多 ${WAIT}s）…"
fi
start="$(date +%s)"
while ! printf '%s' "$Q" | grep -q 'MODE: DFU'; do
  elapsed=$(( $(date +%s) - start ))
  if [ "$elapsed" -ge "$WAIT" ]; then
    echo "未检测到 DFU 模式设备（等待 ${WAIT}s）。"
    echo "设备进 DFU 后重新运行本脚本。"
    exit 2
  fi
  sleep 2
  Q="$(query)"
done
printf '%s\n' "$Q" | grep -E 'MODEL:|PRODUCT:|CPID:|ECID:|MODE:' || true
if printf '%s' "$Q" | grep -q 'MODEL:' && ! printf '%s' "$Q" | grep -qE 'MODEL: (j71bap|iPad7,5)'; then
  fail "连接的设备不是 j71bap / iPad7,5。"
fi
if printf '%s' "$Q" | grep -q 'PRODUCT:' && ! printf '%s' "$Q" | grep -q 'PRODUCT: iPad7,5'; then
  fail "连接的设备 PRODUCT 不是 iPad7,5。"
fi
if printf '%s' "$Q" | grep -q 'CPID:' && ! printf '%s' "$Q" | grep -qE 'CPID: (0x)?8010'; then
  fail "连接的设备 CPID 不是 T8010 (0x8010)。"
fi

say "进入 SSH ramdisk 并提取 IM4M"
echo "命令：.venv/bin/python refract.py --device j71 extract-im4m"
.venv/bin/python refract.py --device j71 extract-im4m
rc=$?
echo "extract-im4m 退出码：$rc"

IM4M="$ROOT/state/j71/IM4M.bin"
# 分代后 IM4M 落在 state/j71/<ECID>/<标记>/IM4M.bin；优先问仓库自己的 generation_dir()
GEN_IM4M="$(.venv/bin/python -c 'from core import target; print(target.generation_dir("j71"))' 2>/dev/null || true)"
if [ -n "$GEN_IM4M" ] && [ -f "$GEN_IM4M/IM4M.bin" ]; then
  IM4M="$GEN_IM4M/IM4M.bin"
fi
if [ ! -s "$IM4M" ]; then
  echo "未生成非空的 IM4M.bin（退出码 ${rc}）。"
  echo "设备若停在 DFU，长按 Power + Home 到 Apple logo 出现可退出 DFU 回到原系统。"
  exit "${rc:-1}"
fi
if ! LC_ALL=C grep -a -q 'IM4M' "$IM4M"; then
  fail "IM4M.bin 不含 IM4M 标记，拒绝继续。"
fi

say "记录提取结果"
BYTES="$(stat -f%z "$IM4M")"
SHA="$(shasum -a 256 "$IM4M" | awk '{print $1}')"
echo "文件：$IM4M"
echo "大小：$BYTES 字节"
echo "SHA-256：$SHA"

if [ "$BUILD" = 1 ]; then
  say "继续本地构建（不接触设备）"
  .venv/bin/python refract.py --device j71 build --system macos12-1
  build_rc=$?
  echo "build 退出码：$build_rc"
  [ "$build_rc" -eq 0 ] || fail "构建失败，请查看上面的输出。"
fi

say "完成"
if [ "$BUILD" != 1 ]; then
  echo "下一步：.venv/bin/python refract.py --device j71 build --system macos12-1"
fi
echo "未运行 all/install；只引导过临时 SSH ramdisk 读取 LLB。boot_readiness 保持 not_ready，直到实机 framebuffer 出现内核日志。"
echo "日志：$LOG"

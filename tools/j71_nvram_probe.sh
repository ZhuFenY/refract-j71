#!/bin/bash
# J71 NVRAM 标记诊断：默认只读；--write-test 会写一个临时变量 refract-probe 并读回验证。
# 用法：tools/j71_nvram_probe.sh [--write-test]
# 前提：设备已进 DFU，流程已发送 iBSS/iBEC 并停在 Recovery（iBEC 已就绪）。
#
# 注意：macOS 自带 bash 3.2 在 set -u 下，$var 后紧跟中文等多字节字符会被并进变量名
# （报 `rc?: unbound variable` 这类错），所以变量一律写成 ${var} 再跟标点。
set -u

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
IRE=""
for rel in \
  tools/SSHRD_Script/Darwin/irecovery \
  tools/SSHRD_Script/Linux/irecovery \
  tools/dualra1n/binaries/Linux/irecovery; do
  if [ -x "$ROOT/$rel" ]; then
    IRE="$ROOT/$rel"
    break
  fi
done
if [ -z "$IRE" ]; then
  echo "找不到 irecovery（tools/SSHRD_Script/...）" >&2
  exit 2
fi

getenv_script() { printf 'getenv %s\n/exit\n' "$1"; }

snapshot() {
  local label="$1" script="$2"
  echo
  echo "===== ${label} ====="
  printf '%s' "$script" | "$IRE" -s 2>&1 | od -An -c
}

# 每次只读一个变量，并且用新的 irecovery -s 进程：变量不存在时 iBoot 沿用同一 shell 里
# 上一次的返回，单独读才能区分“读到了值”和“没读到”。
read_one() {
  local label="$1" name="$2"
  snapshot "${label}" "$(getenv_script "$name")"
}

q="$("$IRE" -q 2>&1 || true)"
echo "===== irecovery -q ====="
printf '%s\n' "$q"
case "$q" in
  *Recovery*) ;;
  *)
    echo "设备当前不在 Recovery/iBEC 模式（-q 输出里没有 Recovery）。" >&2
    echo "先让流程把 iBSS/iBEC 发进去，再跑本脚本。" >&2
    exit 1
    ;;
esac

read_one "当前 build-version" "build-version"
read_one "当前 auto-boot" "auto-boot"
read_one "当前 refract-id" "refract-id"
read_one "当前 boot-args" "boot-args"

if [ "${1:-}" = "--write-test" ]; then
  val="probe-$(date +%Y%m%d-%H%M%S)"
  val2="shell-$(date +%Y%m%d-%H%M%S)"
  echo
  echo "===== 写入测试变量 refract-probe=${val}（irecovery -c 路径） ====="
  "$IRE" -c "setenv refract-probe ${val}"
  "$IRE" -c "saveenv"
  sleep 2
  read_one "重连后读取 refract-probe（-c 写入）" "refract-probe"
  echo
  echo "===== 写入测试变量 refract-probe=${val2}（irecovery -s shell 路径） ====="
  snapshot "shell 内 setenv/saveenv" "$(printf 'setenv refract-probe %s\nsaveenv\n/exit\n' "${val2}")"
  sleep 2
  read_one "重连后读取 refract-probe（-s 写入）" "refract-probe"
fi

echo
echo "od -An -c 显示原始字节（\\r 会原样显示）。本脚本不写任何 state 文件。"

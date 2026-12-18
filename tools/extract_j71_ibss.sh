#!/bin/bash
# J71 read-only iBSS/iBEC extraction guide.
# Never runs install/restore/boot or writes APFS/system partitions.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LOG="$ROOT/work/j71-readonly-guide-$(date +%Y%m%d-%H%M%S).log"
mkdir -p "$ROOT/work"
exec > >(tee "$LOG") 2>&1

fail(){ echo "ERROR: $1"; echo "Log: $LOG"; exit 1; }
say(){ printf '\n== %s ==\n' "$1"; }
confirm(){ local a; read -r -p "$1 (yes/no): " a; [ "$a" = yes ]; }

say "Safety boundary"
echo "This script only checks the host, queries device mode, and optionally extracts iBSS/iBEC locally."
echo "It never runs install, restore, update, irecovery -f, ramdisk, bootx, or any partition write."
confirm "Confirm the owner has a current encrypted backup and accepts temporary DFU/pwn state" || fail "Stopped without device work."

say "Host and repository"
cd "$ROOT"
[ -x .venv/bin/python ] || fail "Missing .venv/bin/python."
.venv/bin/python --version
GASTER="$ROOT/tools/SSHRD_Script/Darwin/gaster"
IRECOVERY="$ROOT/tools/SSHRD_Script/Darwin/irecovery"
[ -x "$GASTER" ] || fail "Missing Darwin gaster."
[ -x "$IRECOVERY" ] || fail "Missing Darwin irecovery."
file "$GASTER" "$IRECOVERY"

say "IPSW files"
NATIVE="$ROOT/ipsw/iPad_64bit_TouchID_ASTC_17.7.11_21H461_Restore.ipsw"
MAC="$ROOT/ipsw/UniversalMac_12.6_21G115_Restore.ipsw"
for f in "$NATIVE" "$MAC"; do
  [ -f "$f" ] || fail "Missing $f"
  [ ! -L "$f" ] || fail "$f is a symlink; use a regular local file."
  file "$f"
done

say "Offline preflight"
.venv/bin/python tools/inspect_j71_ipsw.py "$NATIVE" --mac "$MAC" --json work/j71-guide-preflight.json || fail "IPSW preflight failed."

say "Existing outputs"
OUTDIR="$ROOT/ipsw/cache/derived/extracted/j71ap_ios17"
mkdir -p "$OUTDIR"
for f in "$OUTDIR/iBSS.j71.patched" "$OUTDIR/iBEC.j71.dec"; do
  if [ -f "$f" ]; then shasum -a 256 "$f"; fi
done

say "Device connection check (read-only)"
Q="$("$IRECOVERY" -q 2>&1 || true)"
printf '%s\n' "$Q"
if ! printf '%s' "$Q" | grep -qE 'MODE: (DFU|Recovery)'; then
  echo "No DFU/Recovery device detected. Connect the test iPad by USB, keep it unlocked/normal for now, then rerun."
  echo "No device command that changes state was run."
  exit 2
fi
printf '%s' "$Q" | grep -E 'MODEL:|PRODUCT:|CPID:|ECID:|MODE:' || true
if ! printf '%s' "$Q" | grep -q 'MODEL: j71bap'; then
  echo "WARNING: MODEL is not j71bap; extraction will not continue."
  exit 3
fi

say "Manual DFU guidance"
echo "If MODE is not DFU, do this manually: power off; hold Home + Power; release Power while holding Home; wait for black screen; then query again."
Q="$("$IRECOVERY" -q 2>&1 || true)"; printf '%s\n' "$Q"
printf '%s' "$Q" | grep -q 'MODE: DFU' || fail "Device is not in DFU. No automatic DFU entry was attempted."

say "Read-only extraction authorization"
echo "The next step uses gaster pwn/decrypt only to obtain local iBSS/iBEC files."
echo "It does not send iBSS/iBEC, install a ramdisk, write partitions, restore, update, or boot."
confirm "Proceed with local iBSS/iBEC decryption now" || fail "Stopped before gaster."

say "Extracting locally"
.venv/bin/python - "$NATIVE" "$GASTER" "$OUTDIR/iBSS.j71.patched" "$OUTDIR/iBEC.j71.dec" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, 'tools')
import extract_ipsw
ipsw,gaster,ibss,ibec=sys.argv[1:]
extract_ipsw.decrypt_iboot(ipsw,gaster,'tools/SSHRD_Script/Darwin/iBoot64Patcher','j71bap',ibss,ibec)
for p in (ibss,ibec):
    if not Path(p).is_file() or Path(p).stat().st_size == 0:
        raise SystemExit(f'missing or empty output: {p}')
PY

say "Saved outputs and SHA-256"
for f in "$OUTDIR/iBSS.j71.patched" "$OUTDIR/iBEC.j71.dec"; do
  file "$f"
  shasum -a 256 "$f"
done

echo "Completed host-side iBSS/iBEC extraction only. No install, restore, update, partition write, or boot was performed."
echo "If the device remains in DFU, hold Power + Home until the Apple logo appears. Do not click Restore in Finder/iTunes; this script will not reset, restore, or update it."
echo "log: $LOG"

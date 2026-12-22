#!/usr/bin/env python3
"""Explicit J71 xnu builder entrypoint.

Normal mode is the default and refuses any PENDING entry.  The only alternate
mode is ``experimental-incomplete``; it still verifies every existing
FINGERPRINT/SITE/WORD and emits an experimental manifest before refusing on
any PENDING item classified as build-required.
"""
import argparse
import importlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from patches.system.macos12.impl.kc.xnu import build


def main():
    p = argparse.ArgumentParser(prog="build_xnu.py")
    p.add_argument("input", help="input kernelcache / current KC artifact")
    p.add_argument("output", help="xnu work/output directory")
    p.add_argument("--mode", choices=build.BUILD_MODES, default="normal")
    p.add_argument("--sites", default="patches.device.t8010.macos12.impl.kc.xnu_sites")
    args = p.parse_args()
    sites = importlib.import_module(args.sites)
    report = build.build(args.input, args.output, sites, mode=args.mode)
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()

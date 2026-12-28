#!/usr/bin/env python3
"""Grader entrypoint: copy PREDICTED.json to /output (or $MAKEFUN_OUTPUT_DIR)."""
import os, shutil, sys

def main():
    src = os.path.join(os.path.dirname(os.path.abspath(__file__)), "PREDICTED.json")
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    if os.path.exists(src):
        shutil.copyfile(src, os.path.join(out_dir, "PREDICTED.json"))
        print("PREDICTED.json copied to", out_dir)
    else:
        print("PREDICTED.json not present yet (bind step pending)", file=sys.stderr)
    return 0

if __name__ == "__main__":
    sys.exit(main())

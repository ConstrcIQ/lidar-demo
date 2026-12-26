"""The ARM build must reach the same decisions as the PC build, at the same
moment, from the same serial bytes."""
import pathlib
import re
import shutil
import subprocess

import pytest

FW = pathlib.Path(__file__).resolve().parent.parent / "firmware"
needs = pytest.mark.skipif(not (shutil.which("arm-none-eabi-gcc") and shutil.which("qemu-system-arm")),
                           reason="needs gcc-arm-none-eabi and qemu-system-arm")


@needs
def test_arm_build_agrees_with_pc_build():
    out = subprocess.run(["make", "-s", "-C", FW, "qemu"], capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stdout + out.stderr
    arm = [x for x in out.stdout.splitlines() if x.startswith("t=")]
    pc = re.findall(r"/\* pc: (.*) \*/", (FW / "build" / "replay.c").read_text())
    assert arm == pc and any("LOCKED footsteps" in x for x in arm)
    assert "bad_crc=0" in out.stdout

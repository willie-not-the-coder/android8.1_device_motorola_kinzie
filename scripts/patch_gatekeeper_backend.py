#!/usr/bin/env python3
"""
Apply the Kinzie 64-bit Gatekeeper transformation.

The resulting complete file must match the December 30 Golden SHA-256.
Unknown, altered, or unexpected inputs are rejected before any write.
"""

import hashlib
import os
import shutil
import stat
import struct
import sys
import tempfile
from pathlib import Path

EXPECTED_GOLDEN_SHA256 = (
    "3658aa2c10d4282802e116d13b13c425"
    "eafad8684b1816cdbbdf6284d8b92131"
)

OLD = b"keymaster"
NEW = b"kmota\x00\x00\x00\x00"
EXPECTED_OLD_COUNT = 3


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def reject(message):
    print("ERROR:", message, file=sys.stderr)
    raise SystemExit(1)


def main():
    if len(sys.argv) != 2:
        reject("Usage: patch_gatekeeper_backend.py <gatekeeper.msm8994.so>")

    path = Path(sys.argv[1])

    if path.is_symlink():
        reject(f"Refusing symbolic-link input: {path}")

    if not path.is_file():
        reject(f"Gatekeeper input does not exist: {path}")

    try:
        original = path.read_bytes()
        metadata = path.stat()
    except OSError as exc:
        reject(f"Cannot read Gatekeeper input: {exc}")

    # Verify ELF64, little-endian, AArch64.
    if (
        len(original) < 20
        or original[:4] != b"\x7fELF"
        or original[4] != 2
        or original[5] != 1
        or struct.unpack("<H", original[18:20])[0] != 183
    ):
        reject("Input is not the expected ELF64 AArch64 binary.")

    current_hash = sha256(original)
    old_count = original.count(OLD)
    new_count = original.count(NEW)

    print("Gatekeeper:", path)
    print("Current SHA256:", current_hash)
    print("keymaster count:", old_count)
    print("kmota-NUL count:", new_count)

    # Accept an already-transformed file only on its complete Golden hash.
    if current_hash == EXPECTED_GOLDEN_SHA256:
        if old_count != 0 or new_count != EXPECTED_OLD_COUNT:
            reject("Golden hash matched but signature counts are inconsistent.")

        print("Already exact Golden output; no change required.")
        return 0

    if old_count != EXPECTED_OLD_COUNT or new_count != 0:
        reject("Unexpected original signatures; refusing modification.")

    prospective = original.replace(OLD, NEW)

    if prospective.count(OLD) != 0:
        reject("Old signature remains after prospective transformation.")

    if prospective.count(NEW) != EXPECTED_OLD_COUNT:
        reject("Unexpected transformed signature count.")

    prospective_hash = sha256(prospective)
    print("Prospective output SHA256:", prospective_hash)

    if prospective_hash != EXPECTED_GOLDEN_SHA256:
        reject(
            "Prospective output does not match exact Golden SHA256. "
            "Original file was not modified."
        )

    fd = None
    temporary = None

    try:
        fd, temporary = tempfile.mkstemp(
            prefix="." + path.name + ".",
            suffix=".tmp",
            dir=str(path.parent),
        )

        with os.fdopen(fd, "wb") as stream:
            fd = None
            stream.write(prospective)
            stream.flush()
            os.fsync(stream.fileno())

        # Preserve mode, timestamps, and supported extended attributes.
        shutil.copystat(path, temporary)

        # Preserve ownership when running with sufficient permission.
        if os.geteuid() == 0:
            os.chown(temporary, metadata.st_uid, metadata.st_gid)

        os.replace(temporary, path)
        temporary = None

        final_hash = sha256(path.read_bytes())

        if final_hash != EXPECTED_GOLDEN_SHA256:
            reject(f"Post-write verification failed: {final_hash}")

        print("Final SHA256:", final_hash)
        print("PASS: exact Golden Gatekeeper transformation")

    except Exception:
        if temporary is not None:
            try:
                os.unlink(temporary)
            except OSError:
                pass
        raise

    finally:
        if fd is not None:
            os.close(fd)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

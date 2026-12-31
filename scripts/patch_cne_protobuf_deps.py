#!/usr/bin/env python3

import hashlib
import os
import stat
import sys
import tempfile
from pathlib import Path


TARGETS = [
    {
        "rel": "bin/cnd",
        "size": 18696,
        "june": "11a59a8bd304e51da18e805ec53841da5a05d06fdced93f8d67b18723c052f91",
        "gold": "bba26a13ca1dfb11fd0a53a267c92c7b9b259f120b894e0db0e6a692dcb3b472",
        "offset": 0x0d03,
    },
    {
        "rel": "vendor/lib64/libcne.so",
        "size": 542992,
        "june": "31d7e1297493e9afa18ba4366d004a6a665cd2e5427c88d999264ebd86575fc4",
        "gold": "3cb82a84f5b6f249b07cc8b64a9a30602cc50eec5121b3e5722ccba596a10e9d",
        "offset": 0x1dc15,
    },
    {
        "rel": "vendor/lib64/libcneapiclient.so",
        "size": 366800,
        "june": "c6574ceccad4a0ce89010e787f42896fe215ed0aef2cda32b986c42a5b8d1641",
        "gold": "65c9eb6c119265e8409ee9e8ab8e4a1d6b2bd11acd17688607a368a0030a5cf3",
        "offset": 0x18934,
    },
]

OLD_BYTES = b"ite"
NEW_BYTES = b"pro"


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def make_temp(path, data, original_stat):
    fd, name = tempfile.mkstemp(
        prefix=".kinzie-cne-",
        dir=str(path.parent),
    )
    temp_path = Path(name)

    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())

        os.chmod(temp_path, stat.S_IMODE(original_stat.st_mode))

        try:
            os.chown(
                temp_path,
                original_stat.st_uid,
                original_stat.st_gid,
            )
        except PermissionError:
            current = temp_path.stat()
            if (
                current.st_uid != original_stat.st_uid
                or current.st_gid != original_stat.st_gid
            ):
                raise RuntimeError(
                    "Cannot preserve owner/group for " + str(path)
                )

        os.utime(
            temp_path,
            ns=(
                original_stat.st_atime_ns,
                original_stat.st_mtime_ns,
            ),
        )
        return temp_path

    except BaseException:
        try:
            temp_path.unlink()
        except FileNotFoundError:
            pass
        raise


def main():
    if len(sys.argv) != 2:
        print(
            "Usage: patch_cne_protobuf_deps.py "
            "<proprietary-output-directory>",
            file=sys.stderr,
        )
        return 2

    root = Path(sys.argv[1])

    if not root.is_dir():
        print("ERROR: proprietary directory not found:", root, file=sys.stderr)
        return 2

    print("===== KINZIE CNE PROTOBUF TRANSFORM =====")
    print("Proprietary root:", root)

    plans = []

    # Preflight every file before writing any file.
    for target in TARGETS:
        path = root / target["rel"]
        print()
        print("---", target["rel"], "---")

        try:
            original_stat = path.lstat()
        except FileNotFoundError:
            print("ERROR: required extracted file is missing:", path,
                  file=sys.stderr)
            return 1

        if not stat.S_ISREG(original_stat.st_mode):
            print("ERROR: target is not a regular file:", path,
                  file=sys.stderr)
            return 1

        original = path.read_bytes()

        if len(original) != target["size"]:
            print("ERROR: unexpected file size:", len(original),
                  file=sys.stderr)
            return 1

        actual_hash = sha256(original)
        print("Current SHA256:", actual_hash)

        if actual_hash == target["gold"]:
            print("Already golden; no change required.")
            continue

        if actual_hash != target["june"]:
            print("ERROR: unexpected input SHA256; refusing modification.",
                  file=sys.stderr)
            return 1

        offset = target["offset"]

        if original[offset:offset + 3] != OLD_BYTES:
            print(
                "ERROR: expected original bytes 'ite' not found at "
                + hex(offset),
                file=sys.stderr,
            )
            return 1

        candidate = (
            original[:offset]
            + NEW_BYTES
            + original[offset + 3:]
        )

        candidate_hash = sha256(candidate)

        if candidate_hash != target["gold"]:
            print(
                "ERROR: generated candidate does not match golden SHA256.",
                file=sys.stderr,
            )
            return 1

        print("Input is exact June binary.")
        print("Verified patch offset:", hex(offset))
        print("Verified replacement: lite -> lpro")
        print("Expected output SHA256:", candidate_hash)

        plans.append({
            "path": path,
            "original": original,
            "candidate": candidate,
            "stat": original_stat,
            "gold": target["gold"],
        })

    if not plans:
        print()
        print("All CNE targets are already golden. No files changed.")
        return 0

    # Prepare every temporary file before replacing any target.
    prepared = []

    try:
        for plan in plans:
            temp_path = make_temp(
                plan["path"],
                plan["candidate"],
                plan["stat"],
            )
            prepared.append((plan, temp_path))

    except Exception as exc:
        for plan, temp_path in prepared:
            try:
                temp_path.unlink()
            except FileNotFoundError:
                pass

        print("ERROR preparing transformed files:", exc, file=sys.stderr)
        return 1

    committed = []

    try:
        for plan, temp_path in prepared:
            os.replace(temp_path, plan["path"])
            committed.append(plan)

        # Verify final bytes after replacement.
        for plan in plans:
            final_hash = sha256(plan["path"].read_bytes())
            print()
            print("FINAL:", plan["path"])
            print("SHA256:", final_hash)

            if final_hash != plan["gold"]:
                raise RuntimeError(
                    "Final hash mismatch: " + str(plan["path"])
                )

    except BaseException as exc:
        print()
        print("ERROR during commit; restoring original input files:",
              exc, file=sys.stderr)

        rollback_failed = False

        for plan in reversed(committed):
            try:
                temp_path = make_temp(
                    plan["path"],
                    plan["original"],
                    plan["stat"],
                )
                os.replace(temp_path, plan["path"])
                if sha256(plan["path"].read_bytes()) != sha256(
                    plan["original"]
                ):
                    raise RuntimeError("Rollback hash mismatch")

                print("Restored:", plan["path"])

            except Exception as rollback_exc:
                rollback_failed = True
                print(
                    "ROLLBACK FAILURE:",
                    plan["path"],
                    rollback_exc,
                    file=sys.stderr,
                )

        if rollback_failed:
            print(
                "CRITICAL: inspect all three CNE files before continuing.",
                file=sys.stderr,
            )

        return 1

    finally:
        for plan, temp_path in prepared:
            try:
                temp_path.unlink()
            except FileNotFoundError:
                pass

    print()
    print("PASS: all transformed CNE binaries match golden SHA256.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

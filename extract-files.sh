#!/bin/bash
#
# Copyright (C) 2016 The CyanogenMod Project
# Copyright (C) 2017 The LineageOS Project
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#

set -e

DEVICE=kinzie
VENDOR=motorola

# Load extract_utils and do some sanity checks
MY_DIR="${BASH_SOURCE%/*}"
if [[ ! -d "$MY_DIR" ]]; then MY_DIR="$PWD"; fi

LINEAGE_ROOT="$MY_DIR"/../../..

HELPER="$LINEAGE_ROOT"/vendor/lineage/build/tools/extract_utils.sh
if [ ! -f "$HELPER" ]; then
    echo "Unable to find helper script at $HELPER"
    exit 1
fi
. "$HELPER"

# Default to sanitizing the vendor folder before extraction
CLEAN_VENDOR=true

while [ "$1" != "" ]; do
    case $1 in
        -n | --no-cleanup )     CLEAN_VENDOR=false
                                ;;
        -s | --section )        shift
                                SECTION=$1
                                CLEAN_VENDOR=false
                                ;;
        * )                     SRC=$1
                                ;;
    esac
    shift
done
if [ -z "$SRC" ]; then
    SRC=adb
fi

# Initialize the helper
setup_vendor "$DEVICE" "$VENDOR" "$LINEAGE_ROOT" false "$CLEAN_VENDOR"

extract "$MY_DIR"/proprietary-files.txt "$SRC" "$SECTION"
# Run post-extraction transforms only for their own section.
SECTION_UPPER=$(printf '%s' "${SECTION:-}" | tr '[:lower:]' '[:upper:]')

case "$SECTION_UPPER" in
    ""|CNE)
        # KINZIE_CNE_PROTOBUF_TRANSFORM
        # Reproduce the Golden Qualcomm CNE protobuf dependency rename.
        CNE_PROPRIETARY="$LINEAGE_ROOT/$OUTDIR/proprietary"
        if ! python3 "$MY_DIR/scripts/patch_cne_protobuf_deps.py" "$CNE_PROPRIETARY"; then
            echo "ERROR: Kinzie CNE protobuf transformation failed." >&2
            exit 1
        fi
        ;;
esac

case "$SECTION_UPPER" in
    ""|GATEKEEPER)
        # Apply the exact Golden-verified 64-bit Gatekeeper transformation.
        GATEKEEPER64="$LINEAGE_ROOT/$OUTDIR/proprietary/vendor/lib64/hw/gatekeeper.msm8994.so"

        if ! python3 "$MY_DIR/scripts/patch_gatekeeper_backend.py" "$GATEKEEPER64"; then
            echo "ERROR: Gatekeeper exact-output verification failed." >&2
            exit 1
        fi
        ;;
esac


"$MY_DIR"/setup-makefiles.sh

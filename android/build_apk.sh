#!/usr/bin/env bash
set -euo pipefail
umask 077

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
source_dir="$root/android"
build_dir="${PACE_ANDROID_BUILD_DIR:-$source_dir/build}"
sdk_root="${ANDROID_SDK_ROOT:-${ANDROID_HOME:-}}"
tools="${PACE_ANDROID_BUILD_TOOLS:-$sdk_root/build-tools/35.0.0}"
platform="${PACE_ANDROID_PLATFORM_JAR:-$sdk_root/platforms/android-35/android.jar}"
python_bin="${PACE_ANDROID_PYTHON:-$root/.venv/bin/python}"
key_store="${PACE_ANDROID_KEYSTORE:-$build_dir/pace-debug.keystore}"

mkdir -p "$build_dir"
build_dir=$(cd -- "$build_dir" && pwd)
if [[ ! -f "$platform" || ! -x "$tools/aapt2" || ! -x "$tools/d8" || ! -x "$tools/apksigner" ]]; then
    echo "Install Android SDK platform 35 and build-tools 35.0.0, then set ANDROID_SDK_ROOT." >&2
    exit 2
fi
if [[ ! -x "$python_bin" ]]; then
    echo "Set PACE_ANDROID_PYTHON to a Python with the Pace server dependencies installed." >&2
    exit 2
fi

staging=$(mktemp -d "$build_dir/work.XXXXXX")
trap 'rm -rf -- "$staging"' EXIT
mkdir -p "$staging/classes" "$staging/dex" "$staging/generated/app/pace/runner"
"$python_bin" "$source_dir/export_demo.py" "$staging/assets"
"$python_bin" - "$staging/generated/app/pace/runner/BuildConfig.java" <<'PY'
import json
import os
from pathlib import Path
import sys
from urllib.parse import urlsplit

url = os.environ.get("PACE_ANDROID_PREVIEW_URL", "")
if url:
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password or parts.query or parts.fragment:
        raise SystemExit("PACE_ANDROID_PREVIEW_URL must be a public HTTPS URL without credentials or parameters.")
Path(sys.argv[1]).write_text(
    "package app.pace.runner;\nfinal class BuildConfig { static final String PREVIEW_URL = "
    + json.dumps(url) + "; }\n", encoding="utf-8",
)
PY

"$tools/aapt2" compile --dir "$source_dir/res" -o "$staging/resources.zip"
"$tools/aapt2" link -I "$platform" --manifest "$source_dir/AndroidManifest.xml" \
    --java "$staging/generated" -A "$staging/assets" -o "$staging/unsigned.apk" "$staging/resources.zip"

mapfile -t sources < <(find "$source_dir/src" "$staging/generated" -name '*.java' -type f -print)
compiler=(javac)
if [[ -n "${PACE_ANDROID_ECJ:-}" ]]; then
    compiler=(java -jar "$PACE_ANDROID_ECJ")
fi
"${compiler[@]}" -source 8 -target 8 -encoding UTF-8 \
    -bootclasspath "$platform:$tools/core-lambda-stubs.jar" -d "$staging/classes" "${sources[@]}"
mapfile -t classes < <(find "$staging/classes" -name '*.class' -type f -print)
"$tools/d8" --lib "$platform" --min-api 26 --output "$staging/dex" "${classes[@]}"
"$python_bin" - "$staging/unsigned.apk" "$staging/dex" <<'PY'
from pathlib import Path
import sys
from zipfile import ZIP_DEFLATED, ZipFile
with ZipFile(sys.argv[1], "a", compression=ZIP_DEFLATED) as apk:
    for dex in Path(sys.argv[2]).glob("*.dex"):
        apk.write(dex, dex.name)
PY
"$tools/zipalign" -f 4 "$staging/unsigned.apk" "$staging/aligned.apk"

# This task produces an internal testing APK. Keep the test signing identity outside Git.
if [[ ! -f "$key_store" ]]; then
    keytool -genkeypair -keystore "$key_store" -storepass android -keypass android -alias pace-test \
        -dname "CN=Pace Local Test" -keyalg RSA -keysize 2048 -validity 3650 >/dev/null 2>&1
fi
"$tools/apksigner" sign --ks "$key_store" --ks-key-alias pace-test --ks-pass pass:android \
    --key-pass pass:android --out "$build_dir/Pace-Android-test.apk" "$staging/aligned.apk"
"$tools/apksigner" verify "$build_dir/Pace-Android-test.apk"
printf '%s\n' "$build_dir/Pace-Android-test.apk"

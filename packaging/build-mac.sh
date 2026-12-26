#!/usr/bin/env bash
# Build one Mac package of a release on a Mac of our own, for when GitHub has none free.
# It makes the same files as release.yml, for the kind of Mac it runs on, from a clean copy of a pushed commit.
#
#   packaging/build-mac.sh COMMIT
#
# Needs Homebrew and Xcode's command line tools. With `gh` signed in it also uploads the files to the release's draft.
# NO_UPLOAD=1 leaves them on the Mac.
set -euo pipefail

REPO=KrisEnigma/CouchDoom
commit="${1:?usage: build-mac.sh COMMIT}"
fail() { echo "ERROR: $*" >&2; exit 1; }

[ "$(uname -s)" = Darwin ] || fail "this only works on a Mac"
case "$(uname -m)" in
  arm64) target=macos-arm64; export MACOSX_DEPLOYMENT_TARGET=11.0 ;;
  *) [ "$(sysctl -n hw.optional.arm64 2>/dev/null || echo 0)" = 1 ] && fail "this terminal runs under Rosetta; open one that doesn't"
     target=macos-x64; export MACOSX_DEPLOYMENT_TARGET=10.15 ;;
esac
xcode-select -p >/dev/null 2>&1 || fail "install Xcode's command line tools first: xcode-select --install"
command -v brew >/dev/null || fail "install Homebrew first: https://brew.sh"
for tool in uv create-dmg; do command -v "$tool" >/dev/null || brew install "$tool"; done

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
echo "--- Getting $commit"
git clone -q "https://github.com/$REPO.git" "$work/src"
cd "$work/src"
git checkout -q "$commit"
version="v$(sed -n 's/^__version__ = "\(.*\)".*/\1/p' src/couch_doom/__init__.py)"
name="CouchDoom-$version-$target"

echo "--- Building $name"
# uv's Python runs on old versions of macOS. Homebrew's only runs on the version it was installed on, and so would the app.
uv venv -q --python 3.14 --managed-python --seed "$work/venv"
# shellcheck disable=SC1091
source "$work/venv/bin/activate"
python -m pip install --quiet -r requirements.txt pyinstaller pillow
python packaging/install_tinysoundfont.py
python -m PyInstaller --noconfirm --clean --log-level WARN --distpath dist --workpath build packaging/CouchDoom.spec

echo "--- Checking the app"
app=dist/CouchDoom.app
codesign --verify --deep --strict "$app"
[ "$(/usr/libexec/PlistBuddy -c 'Print CFBundleShortVersionString' "$app/Contents/Info.plist")" = "${version#v}" ] || fail "the app has another version"
find "$app" -name '*tinysoundfont*' | grep -q . || fail "the app has no title music"
python - "$app" "$MACOSX_DEPLOYMENT_TARGET" "$(uname -m)" <<'PY'
import re, subprocess, sys
from pathlib import Path

app, limit, arch = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
number = lambda text: tuple(int(n) for n in (text + ".0").split(".")[:2])
magic = {b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe"}
bad, count = [], 0
for path in app.rglob("*"):
    if path.is_symlink() or not path.is_file() or path.open("rb").read(4) not in magic:
        continue
    count += 1
    if arch not in subprocess.run(["lipo", "-archs", path], capture_output=True, text=True).stdout.split():
        bad.append(f"{path}: not for {arch}")
        continue
    out = subprocess.run(["otool", "-arch", arch, "-l", path], capture_output=True, text=True).stdout
    needs = re.findall(r"cmd LC_BUILD_VERSION.*?minos ([\d.]+)|cmd LC_VERSION_MIN_MACOSX.*?version ([\d.]+)", out, re.S)
    bad += [f"{path}: needs macOS {a or b}" for a, b in needs if number(a or b) > number(limit)]
print(f"{count} programs and libraries, all for {arch}, macOS {limit} or newer" if count and not bad else "\n".join(bad) or "nothing found")
sys.exit(bool(bad) or not count)
PY

echo "--- Packaging"
mkdir -p stage/CouchDoom stage-dmg
python packaging/make_changelog_txt.py CHANGELOG.md stage/CouchDoom/CHANGELOG.txt
cp -R "$app" stage/CouchDoom/
cp "packaging/How to use.txt" LICENSE stage/CouchDoom/
ditto -c -k --keepParent stage/CouchDoom "$name.zip"  # keeps the bundle's links and signature, which zip breaks
python -m pip install --quiet numpy  # after the build, so it can't end up in the app
python packaging/make_dmg_background.py
cp -R "$app" stage-dmg/
create-dmg --volname CouchDoom --background "$PWD/packaging/dmg-background.png" --window-size 640 360 --icon-size 72 \
  --text-size 11 --icon CouchDoom.app 160 198 --hide-extension CouchDoom.app --app-drop-link 480 198 \
  --no-internet-enable "$name.dmg" stage-dmg >/dev/null
for file in "$name.zip" "$name.dmg"; do shasum -a 256 "$file" > "$file.sha256"; done

out="$HOME/Downloads/$name"
mkdir -p "$out"
cp "$name".zip "$name".dmg "$name".zip.sha256 "$name".dmg.sha256 "$out/"
echo "--- Ready in $out"
ls -lh "$out"
[ -z "${NO_UPLOAD:-}" ] || exit 0
if command -v gh >/dev/null && gh auth status >/dev/null 2>&1; then
  gh release upload "$version" "$out"/* --clobber -R "$REPO"
  echo "Uploaded to the $version draft."
else
  open "$out"
  open "https://github.com/$REPO/releases"
  echo "gh isn't signed in. Edit the $version draft in the browser, drop the four files there and choose Save draft."
fi

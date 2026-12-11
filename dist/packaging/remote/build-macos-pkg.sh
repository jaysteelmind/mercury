#!/bin/bash
set -euo pipefail

fail() { printf '%s\n' "$*" >&2; exit 1; }

usage() {
  cat <<'EOF'
Usage: bash build-macos-pkg.sh [--unsigned] [output-directory]

Builds a universal macOS installer. The default distribution build uses:
  MERCURY_APP_SIGN_IDENTITY  Developer ID Application identity in the keychain
  MERCURY_PKG_SIGN_IDENTITY  Developer ID Installer identity in the keychain
  MERCURY_NOTARY_PROFILE     Keychain profile created with xcrun notarytool

Use --unsigned to build a locally testable package without Apple credentials.
EOF
}

unsigned=false
case "${1:-}" in
  --help|-h) usage; exit 0 ;;
  --unsigned) unsigned=true; shift ;;
  -*) usage >&2; exit 2 ;;
esac
[[ $# -le 1 ]] || { usage >&2; exit 2; }
[[ "$(uname -s)" == Darwin ]] || fail "Build the installer on macOS with Xcode 16 or newer."

if ! "$unsigned"; then
  [[ "${MERCURY_APP_SIGN_IDENTITY:-}" == "Developer ID Application: "* ]] ||
    fail "Set MERCURY_APP_SIGN_IDENTITY to the Developer ID Application identity."
  [[ "${MERCURY_PKG_SIGN_IDENTITY:-}" == "Developer ID Installer: "* ]] ||
    fail "Set MERCURY_PKG_SIGN_IDENTITY to the Developer ID Installer identity."
  [[ -n "${MERCURY_NOTARY_PROFILE:-}" ]] ||
    fail "Set MERCURY_NOTARY_PROFILE to the notarytool keychain profile."
fi

source_dir="$(cd -- "$(dirname -- "$0")" && pwd -P)"
mkdir -p -- "${1:-.}"
output_dir="$(cd -- "${1:-.}" && pwd -P)"
work="$(mktemp -d "${TMPDIR:-/tmp}/mercury-pkg.XXXXXXXX")"
trap 'rm -rf -- "$work"' EXIT

# Build outside the verified distribution so Xcode can write its user files.
ditto "$source_dir/apple" "$work/project"
xcodebuild -quiet -project "$work/project/MercuryRemote.xcodeproj" -scheme 'Mercury Remote' \
  -configuration Release -destination 'generic/platform=macOS' -derivedDataPath "$work/build" \
  CODE_SIGNING_ALLOWED=NO 'ARCHS=arm64 x86_64' ONLY_ACTIVE_ARCH=NO build

payload="$work/payload"
mkdir "$payload"
app="$payload/Mercury Remote.app"
ditto "$work/build/Build/Products/Release/Mercury Remote.app" "$app"
info="$app/Contents/Info.plist"
plist=/usr/libexec/PlistBuddy
version="$("$plist" -c 'Print :CFBundleShortVersionString' "$info")"
build="$("$plist" -c 'Print :CFBundleVersion' "$info")"
bundle_id="$("$plist" -c 'Print :CFBundleIdentifier' "$info")"
executable="$("$plist" -c 'Print :CFBundleExecutable' "$info")"
[[ "$version" =~ ^[0-9]+(\.[0-9]+)*$ && "$build" =~ ^[0-9]+(\.[0-9]+)*$ ]] ||
  fail "The Xcode build returned an invalid app version."
xcrun lipo "$app/Contents/MacOS/$executable" -verify_arch arm64 x86_64
test -f "$app/Contents/Resources/Web/index.html"

suffix=""
pkg_signature=()
if "$unsigned"; then
  suffix="-unsigned"
  codesign --force --sign - "$app"
else
  codesign --force --options runtime --timestamp --sign "$MERCURY_APP_SIGN_IDENTITY" "$app"
  pkg_signature=(--sign "$MERCURY_PKG_SIGN_IDENTITY")
fi
codesign --verify --deep --strict "$app"

components="$work/components.plist"
pkgbuild --analyze --root "$payload" "$components"
# Always install into /Applications, even if Xcode built a copy elsewhere.
"$plist" -c 'Set :0:BundleIsRelocatable false' "$components"
pkg="$work/MercuryRemote-$version$suffix.pkg"
pkgbuild --root "$payload" --component-plist "$components" --install-location /Applications \
  --identifier "$bundle_id.pkg" --version "$version.$build" ${pkg_signature[@]+"${pkg_signature[@]}"} "$pkg"

if ! "$unsigned"; then
  pkgutil --check-signature "$pkg"
  if ! xcrun notarytool submit "$pkg" --keychain-profile "$MERCURY_NOTARY_PROFILE" --wait --output-format json \
    > "$work/notarization.json"; then
    [[ -s "$work/notarization.json" ]] || fail "The submission to Apple's notarization service failed."
  fi
  status="$(plutil -extract status raw -o - "$work/notarization.json")"
  if [[ "$status" != Accepted ]]; then
    submission="$(plutil -extract id raw -o - "$work/notarization.json")"
    fail "Notarization status: $status. Check submission $submission with xcrun notarytool log."
  fi
  xcrun stapler staple "$pkg"
  xcrun stapler validate "$pkg"
fi

destination="$output_dir/$(basename -- "$pkg")"
install -m 644 "$pkg" "$destination"
printf 'Installer: %s\n' "$destination"

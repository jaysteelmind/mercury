# Installer-only OS dependency preparation. No shell profile or sudoers changes.
mercury_tool_ready() {
  command -v "$1" >/dev/null 2>&1 || return 1
  [ "$1" != perl ] || perl -MJSON::PP -MDigest::SHA -MFile::Temp -MCwd -MFcntl -e 1 >/dev/null 2>&1
}
mercury_setup_tools() {
  local dep missing=() command=() elevated=()
  for dep in "$@"; do mercury_tool_ready "$dep" || missing+=("$dep"); done
  [ "${#missing[@]}" -gt 0 ] || return 0
  printf 'Mercury setup: installing required OS tools: %s\n' "${missing[*]}" >&2
  if [ "$(uname -s)" != Linux ]; then
    printf 'Mercury setup: required system tools unavailable on this OS: %s\n' "${missing[*]}" >&2; return 1
  fi
  if [ "$(id -u)" != 0 ]; then
    command -v sudo >/dev/null 2>&1 || { printf 'Mercury setup: administrator authorization requires sudo\n' >&2; return 1; }
    elevated=(sudo)
  fi
  if command -v apt-get >/dev/null 2>&1; then
    "${elevated[@]}" apt-get update || return
    command=(apt-get install -y)
  elif command -v dnf >/dev/null 2>&1; then command=(dnf install -y)
  elif command -v yum >/dev/null 2>&1; then command=(yum install -y)
  elif command -v pacman >/dev/null 2>&1; then command=(pacman -S --needed --noconfirm)
  elif command -v zypper >/dev/null 2>&1; then command=(zypper --non-interactive install)
  else printf 'Mercury setup: no supported OS package manager found\n' >&2; return 1
  fi
  "${elevated[@]}" "${command[@]}" "${missing[@]}" || return
  for dep in "${missing[@]}"; do mercury_tool_ready "$dep" || return 1; done
}

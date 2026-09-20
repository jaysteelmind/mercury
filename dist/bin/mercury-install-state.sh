#!/usr/bin/env bash
# codex — 2026-09-09T18:40:00-05:00 — protocol_version: 1
# Revised by codex at 2026-09-09T19:30:55-05:00; protocol_version: 1
# Filesystem transaction primitives shared by install and registration. No effects when sourced.
mercury_atomic_rename() {
  perl -e 'rename($ARGV[0],$ARGV[1]) or die "mercury: rename: $!\n"' "$1" "$2"
}

mercury_atomic_link() {
  local target="$1" dest="$2" stage
  stage="$(mktemp -d "$(dirname "$dest")/.mercury-link.XXXXXX")" || return 1
  if ! ln -s "$target" "$stage/link" || ! mercury_atomic_rename "$stage/link" "$dest"; then
    rm -f "$stage/link"; rmdir "$stage"; return 1
  fi
  rmdir "$stage"
}

# Hold a kernel lock across exec. The kernel releases it even after SIGKILL; no PID-age-based
# deletion or competing stale-lock reclaimers are needed. Never unlink this lock file.
# Existing Perl supplies portable flock/fcntl on supported Linux/macOS hosts.
mercury_lock_enter() {
  local path="$1" fd="${MERCURY_TRANSACTION_FD:-}"
  shift
  case "$fd" in ''|*[!0-9]*) ;; *)
    if [ "${MERCURY_TRANSACTION_OWNER:-}" = "$$" ] && perl -MFcntl=:flock -e '
      open my $f, "+<&", $ARGV[0] or exit 1;
      my @a=stat($f); my @b=lstat($ARGV[1]);
      exit 1 unless @a && @b && -f $f && !-l $ARGV[1] && $a[0]==$b[0] && $a[1]==$b[1];
      flock($f, LOCK_EX|LOCK_NB) or exit 1;
    ' "$fd" "$path" 2>/dev/null; then return 0; fi
  esac
  exec perl -MFcntl=:flock,F_SETFD,O_CREAT,O_RDWR,O_NOFOLLOW -e '
    my $path=shift; sysopen(my $f,$path,O_CREAT|O_RDWR|O_NOFOLLOW,0600)
      or die "mercury: cannot open transaction lock $path: $!\n";
    my @s=stat($f); die "mercury: unsafe lock $path\n" unless -f $f && $s[3]==1 && $s[4]==$<;
    # S4: a caller may wait a bounded time for a short transaction (registration, repair) instead of refusing at
    # once; the default (no wait) keeps every other transaction non-queuing.
    my $w = $ENV{MERCURY_TRANSACTION_WAIT_SECONDS} // 0; $w = 0 unless $w =~ /^[0-9]+$/;
    if (!flock($f,LOCK_EX|LOCK_NB)) {
      die "mercury: another operation holds $path\n" unless $w > 0;
      local $SIG{ALRM} = sub { die "mercury: another operation holds $path (waited ${w}s)\n" };
      alarm $w; flock($f,LOCK_EX) or die "mercury: another operation holds $path\n"; alarm 0;
    }
    fcntl($f,F_SETFD,0) or die "mercury: cannot inherit lock: $!\n";
    $ENV{MERCURY_TRANSACTION_FD}=fileno($f);
    $ENV{MERCURY_TRANSACTION_OWNER}=$$;
    exec @ARGV; die "mercury: cannot execute transaction: $!\n";
  ' "$path" "$@"
}

# Tool children must neither enter the transaction nor extend its kernel-lock lifetime.
# Only the intentional same-process lock reexec keeps the descriptor. Validate digits before eval;
# command arguments stay in the original positional array and are never evaluated as shell text.
mercury_without_lock() (
  local fd="${MERCURY_TRANSACTION_FD:-}"
  unset MERCURY_TRANSACTION_FD MERCURY_TRANSACTION_OWNER MERCURY_TRANSACTION_WAIT_SECONDS
  if [ -n "$fd" ]; then
    case "$fd" in *[!0-9]*) printf 'mercury: invalid transaction descriptor\n' >&2; return 1 ;; esac
    [ "$fd" -gt 2 ] || { printf 'mercury: invalid transaction descriptor\n' >&2; return 1; }
    eval "exec ${fd}>&-"
  fi
  exec "$@"
)

mercury_physical_path() {
  local p="$1" probe suffix leaf parent phys out rest comp
  case "$p" in /*) ;; *) p="$PWD/$p" ;; esac
  while [ "$p" != / ] && [ "${p%/}" != "$p" ]; do p="${p%/}"; done
  if [ -d "$p" ] && phys="$(cd "$p" 2>/dev/null && pwd -P)"; then printf '%s\n' "$phys"; return; fi
  probe="$p"; suffix=""
  while [ "$probe" != / ] && [ ! -d "$probe" ]; do
    leaf="${probe##*/}"; suffix="/$leaf$suffix"; parent="${probe%/*}"
    [ "$parent" != "$probe" ] || parent=.; probe="$parent"
  done
  phys="$(cd "$probe" 2>/dev/null && pwd -P)" || return 1
  out="$phys"; rest="${suffix#/}"
  while [ -n "$rest" ]; do
    comp="${rest%%/*}"
    case "$rest" in */*) rest="${rest#*/}" ;; *) rest="" ;; esac
    case "$comp" in
      ''|.) ;;
      ..) out="${out%/*}"; [ -n "$out" ] || out=/ ;;
      *) if [ "$out" = / ]; then out="/$comp"; else out="$out/$comp"; fi ;;
    esac
  done
  printf '%s\n' "$out"
}

mercury_paths_overlap() {
  local a="$1" b="$2"
  [ "$a" = "$b" ] || [ "$a" = / ] || [ "$b" = / ] && return 0
  case "$a/" in "$b/"*) return 0 ;; esac
  case "$b/" in "$a/"*) return 0 ;; esac
  return 1
}

mercury_journal_set() {
  local dir="$1" key="$2" value="$3" tmp
  tmp="$(mktemp "$dir/.write.XXXXXX")" || return 1
  printf '%s\n' "$value" > "$tmp" && mercury_atomic_rename "$tmp" "$dir/$key"
}

mercury_journal_get() {
  [ -f "$1/$2" ] && [ ! -L "$1/$2" ] || return 1
  cat "$1/$2"
}

# codex — 2026-09-09T19:03:27-05:00 — protocol_version: 1
# Write-ahead undo journal. Only exact device/inode identities created by this transaction may
# be removed. Paths are data, never sourced shell. Caller holds the kernel lock throughout.
mercury_file_identity() {
  perl -e 'my @s=lstat($ARGV[0]); exit 1 unless @s; print "$s[0]:$s[1]\n"' "$1"
}

mercury_tx_begin() {
  local journal="$1" stage
  [ ! -e "$journal" ] && [ ! -L "$journal" ] || return 1
  stage="$(mktemp -d "$(dirname "$journal")/.mercury-journal.XXXXXX")" || return 1
  mkdir "$stage/owned" "$stage/ops" || return 1
  printf 'mercury-transaction-v1\n' > "$stage/format" || return 1
  mercury_atomic_rename "$stage" "$journal"
}

# Reserve a same-filesystem stage. An interruption between mktemp and recording ownership can
# leave an empty, unreferenced stage; it is deliberately retained, never guessed at by a glob.
mercury_tx_stage() {
  local journal="$1" parent="$2" stage entry
  stage="$(mktemp -d "$parent/.mercury-stage.XXXXXX")" || return 1
  entry="$(mktemp -d "$journal/owned/item.XXXXXX")" || return 1
  mercury_journal_set "$entry" path "$stage" || return 1
  mercury_journal_set "$entry" identity "$(mercury_file_identity "$stage")" || return 1
  printf '%s\n' "$stage"
}

# Replace a file/symlink or publish an absent directory. Old regular files and links are saved
# before publication. A directory may only be published to an absent path.
mercury_tx_publish() {
  local journal="$1" source="$2" dest="$3" op count
  count="$(find "$journal/ops" -mindepth 1 -maxdepth 1 -type d | wc -l | tr -d ' ')"
  op="$journal/ops/$(printf '%06d' "$count")"
  mkdir "$op" || return 1
  mercury_journal_set "$op" dest "$dest" || return 1
  mercury_journal_set "$op" identity "$(mercury_file_identity "$source")" || return 1
  if [ -e "$dest" ] || [ -L "$dest" ]; then
    [ ! -d "$dest" ] || [ -L "$dest" ] || return 1
    cp -pP "$dest" "$op/old" || return 1
  fi
  mercury_journal_set "$op" ready yes || return 1
  if [ "${4:-}" = commit ]; then mercury_journal_set "$journal" commit_op "$op" || return 1; fi
  mercury_atomic_rename "$source" "$dest"
}

mercury_tx_recover() {
  local journal="$1" op dest expected actual entry path restore
  [ -e "$journal" ] || [ -L "$journal" ] || return 0
  if [ ! -d "$journal" ] || [ -L "$journal" ] || \
    [ "$(mercury_journal_get "$journal" format)" != mercury-transaction-v1 ] || \
    [ ! -d "$journal/ops" ] || [ -L "$journal/ops" ] || \
    [ ! -d "$journal/owned" ] || [ -L "$journal/owned" ]; then
    printf 'mercury: refusing unrecognized transaction journal: %s\n' "$journal" >&2
    return 1
  fi
  if [ -f "$journal/commit_op" ]; then
    op="$(mercury_journal_get "$journal" commit_op)" || return 1
    dest="$(mercury_journal_get "$op" dest)" || return 1
    expected="$(mercury_journal_get "$op" identity)" || return 1
    actual="$(mercury_file_identity "$dest" 2>/dev/null)" || actual=""
    if [ "$actual" = "$expected" ]; then mercury_journal_set "$journal" committed yes || return 1; fi
  fi
  if [ ! -f "$journal/committed" ]; then
    # Reverse publication order; leave the journal intact if an external change conflicts.
    while IFS= read -r op; do
      [ -f "$op/ready" ] || continue
      dest="$(mercury_journal_get "$op" dest)" || return 1
      expected="$(mercury_journal_get "$op" identity)" || return 1
      actual="$(mercury_file_identity "$dest" 2>/dev/null)" || actual=""
      if [ "$actual" = "$expected" ]; then
        if [ -e "$op/old" ] || [ -L "$op/old" ]; then
          restore="$(mktemp -d "$(dirname "$dest")/.mercury-restore.XXXXXX")" || return 1
          cp -pP "$op/old" "$restore/value" || return 1
          mercury_atomic_rename "$restore/value" "$dest" || return 1
          rmdir "$restore" || return 1
        else
          rm -rf -- "$dest" || return 1
        fi
      elif [ -e "$op/old" ] || [ -L "$op/old" ]; then
        # Either publish never occurred or a previous recovery restored this backup. Compare
        # bytes/link targets; refuse to discard evidence if somebody changed the destination.
        if [ -L "$op/old" ]; then
          [ -L "$dest" ] && [ "$(readlink "$dest")" = "$(readlink "$op/old")" ] || return 1
        else
          [ -f "$dest" ] && [ ! -L "$dest" ] && cmp -s "$op/old" "$dest" || return 1
        fi
      elif [ -n "$actual" ]; then
        printf 'mercury: recovery conflict at %s; retaining %s\n' "$dest" "$journal" >&2
        return 1
      fi
    done < <(find "$journal/ops" -mindepth 1 -maxdepth 1 -type d 2>/dev/null | LC_ALL=C sort -r)
  fi
  for entry in "$journal"/owned/*; do
    [ -d "$entry" ] || continue
    path="$(mercury_journal_get "$entry" path)" || continue
    expected="$(mercury_journal_get "$entry" identity)" || continue
    actual="$(mercury_file_identity "$path" 2>/dev/null)" || actual=""
    [ "$actual" != "$expected" ] || rm -rf -- "$path" || return 1
  done
  rm -rf -- "$journal"
}

mercury_tx_commit() {
  mercury_journal_set "$1" committed yes && mercury_tx_recover "$1"
}

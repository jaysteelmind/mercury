# Mercury cloud archive

The cloud worker backs up explicitly enrolled audit and legacy telemetry stores over HTTPS.
An administrator authorizes each machine with a distinct enrollment grant, existing device
configuration, or a reusable profile in a private managed lab release. Successful install/update starts enrollment and uploading automatically when
that authorization is present. A generic package contains no fleet credential and does not turn
collection on. The destination, enrollment and progress are visible through
`mercury cloud status`; ordinary enrollments support persistent pause/resume. Managed lab
policy locks ordinary disable/pause commands, with administrator recovery described below.
The account's local-only control overrides cloud uploading while leaving collection active:
select the dashboard CHECKS row (normally row 6) and press lowercase `d`. Only its dot
turns red. This choice survives restarts and install/update; `mercury cloud status` reports
`local-only`. Select CHECKS again and press `y` to re-enable uploads; the dot returns to
its normal checks color only after successful service preparation. Other rows and an
already enabled CHECKS row do not trigger cloud setup. A failed or timed-out attempt leaves
uploads disabled and displays an error; use `mercury --cloud` in a terminal if setup needs
more time or OS authorization. `mercury --cloud` explicitly enables uploads again after successful service
preparation. Failed preparation leaves uploads off. Ordinary `resume`, `complete-setup`
and install/update do not undo this choice. No records, credentials or upload checkpoints
are removed; re-enabling continues the retained backlog. Requests already in flight when
disabled may finish, but subsequent enrollment and upload requests are stopped.
The choice is account-wide in the cloud state directory (`LOCAL_ONLY`, with `PAUSED` for
compatibility with an older running worker); preserve these files with the rest of that state.
It applies to this account's default state pair, not independently configured `--state` workers.
The archive can contain full conversations, project paths and raw captured output. Give archive
read access only to the administrators authorized to access those records.

## Automatic operation

For a private managed release containing a lab profile, run the normal `./install.sh`
or `mercury --update`. That flow prepares cloud dependencies and account supervision,
activates the declared capture policy, and starts enrollment/upload. No separate
provisioning script or Azure login is needed. See “Reusable lab enrollment” below.
Administrator authorization, when required, is shown in the foreground terminal after
the application update. An unavailable or declined authorization leaves cloud setup
incomplete and preserves the installed app and project data. `mercury cloud status`
reports `setup-pending` separately from network enrollment retries.

When upgrading from v4.5 or an older updater, that older process cannot show the new
foreground continuation. It may install the new release and still report an install
failure when administrator authorization is required. After confirming the log says
the new app was installed, run `mercury cloud complete-setup` directly in a terminal.
This is a one-time migration step; subsequent updates use the foreground continuation.
The following manual service commands remain available for ordinary grant enrollment.

Run `mercury cloud install-service` after enrollment. On Linux with a systemd user manager,
it installs `mercury-cloud.service` separately from Mercury sessions. An administrator can enable
`loginctl enable-linger USER` for unattended operation after logout. The worker uses Python 3
and its standard library; client machines need neither Azure CLI nor an Azure login.

On managed macOS accounts, the same command installs a system LaunchDaemon that runs as the
current non-root account, including before login and after logout. This requires existing
noninteractive administrator access through `sudo -n`; it never prompts or changes sudo policy.
The account-specific definition is `/Library/LaunchDaemons/org.mercury.cloud.uidUID.plist`,
owned by root, mode0644. Only this service is refreshed. A foreign definition is refused;
a failed replacement attempts to restore the previous definition and running service.
The runtime and credentials remain private to the account. Background scheduling and low-priority
I/O reduce interference; the Linux CPU/memory quotas below do not apply to macOS. Worker status
and errors remain available through `mercury cloud status`. Other platforms can run
`mercury cloud run` under their own supervisor.

The installer installs or refreshes the service after successful activation when
`$XDG_CONFIG_HOME/mercury/cloud.json` or `cloud-bootstrap.json` exists
(default directory `~/.config/mercury`). A pending grant needs no network during installation;
the service retries enrollment with bounded backoff as connectivity returns.
Staged or failed updates do not refresh it. Service refresh failure is reported without rolling
back the Mercury application. The worker has its own versioned runtime under its state directory,
so retiring an old Mercury installation does not break an enrolled worker.

Configuration and state directories must be owned by the account, mode 0700; credential and state
files must be 0600. State defaults to `$XDG_DATA_HOME/mercury/cloud` (normally
`~/.local/share/mercury/cloud`). Preserve that directory during upgrades and migrations.
Managed install/update prepares an existing account-owned configuration directory or cloud state
root by tightening that directory to 0700. Existing registry files, credentials and upload
checkpoints keep their contents and ownership; this is not a recursive permissions change.
Linked or foreign-owned directories are refused. Source stores and credential files retain their
strict validation, with the failing path, owner and mode included in permission errors.
Empty XDG path settings use the normal home-directory defaults. Initial enrollment honors
`MERCURY_AUDIT_STORE` and `MERCURY_TELEMETRY_DIR`, including paths with spaces; both supervisors
preserve those overrides for detached enrollment. Enrolled source paths remain fixed across
later environment changes. Invalid relative capture paths are rejected before a network claim.
An owned macOS service can be refreshed after Python changes or the account moves from a
one-time bootstrap to its lab profile. Its account, config/state paths and service protections
must still match; unrelated definitions are refused.
`--config PATH --state PATH` before a command selects an independent enrollment/state pair.
`--bootstrap PATH` selects a grant file; its default is `cloud-lab.json` when present,
otherwise `cloud-bootstrap.json` beside the config.

Defaults: 256 MiB staging per source, eight completed captures/records per batch, four concurrent
object requests sharing a 2 MiB/s upload
rate, five-second interval while progressing, sixty-second idle polling, retry with jitter up to
fifteen minutes. Config fields `staging_bytes`, `max_records`, `rate_bytes_per_second`, and
`poll_seconds` adjust these limits. A Linux service additionally has a 20% CPU quota, 256 MiB
memory limit and low scheduling priority. Oversized or damaged records pause that source's
progress with a status error; originals are retained. Resolve errors before claiming a complete
backup. A busy audit writer causes a nonblocking retry after five to nine seconds, without
increasing the network failure backoff; staging and all network I/O occur outside its lock.

If a batch exceeds the file, chunk, manifest or staging limit, the worker retries with fewer complete
source records and remembers that smaller batch size. It never splits a capture or advances its source
checkpoint before a verified receipt. A single record that still exceeds capacity is reported explicitly
and retained; it is never skipped.

Persistent source `DISABLED` flags stop upload; audit `ENABLING` also waits. For manually run
workers, `MERCURY_CLOUD_DISABLE=1` or `MERCURY_AUDIT=0` stops upload;
`MERCURY_FORENSICS=0` and `MERCURY_TELEMETRY_DISABLE=1` stop legacy upload. A session's environment
does not change an already running system service; use `mercury cloud pause` for that service.
Existing collection exclusions remain exclusions; the exporter does not read arbitrary project
directories or recover collection-disabled intervals.

## Receiver and enrollment

Build the provided Dockerfile with only `Dockerfile`, `requirements.lock`, `common.py`,
`enrollment.py` and `service.py` in the build context. Deploy behind HTTPS (for example Azure Container Apps).
Set `MERCURY_STORAGE_ACCOUNT` and `AZURE_CLIENT_ID` for a user-assigned managed identity. The
receiver uses that identity, never an account key. Disable shared keys and anonymous blob access.
Use private `audit`, `legacy-telemetry`, and `control` containers. Give the receiver Blob Data
Contributor on the first two containers. Automatic enrollment also requires Blob Data Contributor
on `control`; a receiver used only with administrative pre-enrollment needs Reader there.
This permits the enrollment receiver to change device records. Deploying enrollment as a separate
service/identity is an option when stronger separation is required. Device credentials
cannot use the administrative control container or the Azure management API.

### Automated fleet enrollment

Use the administrator virtual environment and Azure login described below to issue one grant
per intended machine/account. A policy file selects the stores to archive. For canonical local
paths it can contain:

```json
[{"kind":"audit"},{"kind":"legacy-telemetry"}]
```

An optional absolute `path` in each item selects a specific local store. Audit defaults to
`$MERCURY_AUDIT_STORE` or `~/.local/share/mercury/audit`; legacy telemetry defaults to
`$XDG_DATA_HOME/mercury/telemetry` or `~/.local/share/mercury/telemetry`. The service installer
preserves these source-path environment overrides. Enrollment records resolved paths locally;
changing them later requires an administrator to update the local policy. Only store identifiers
and the credential digest are sent during enrollment, not conversations or local paths.

```sh
python packaging/cloud/admin.py --account ACCOUNT --subscription SUBSCRIPTION grant \
  --endpoint https://RECEIVER --sources policy.json \
  --output /private/fleet/MACHINE/cloud-bootstrap.json
```

Deliver that file through the fleet's SSH, configuration-management or secret-management system
as `~/.config/mercury/cloud-bootstrap.json`, owned by the Mercury account, mode 0600, in a 0700
directory. Deliver it before installing/updating Mercury. The same deployment automation should
ensure a Linux systemd user manager and user lingering, or existing noninteractive administrator
access for the managed macOS daemon. Each machine needs its own file; never copy a claimed device configuration or reuse
one grant throughout the fleet. Client machines need neither Azure CLI nor administrator credentials.
If a grant arrives after Mercury was installed, the deployment can run `mercury cloud install-service`.

The grant expires after 24 hours unless `--ttl-seconds` selects 60–604800 seconds. An unused expired
grant needs a newly issued file. Re-running issuance against the same output file preserves its
identity and does not renew expiry, reset a claim, or reactivate a revoked device.

The worker saves its own random device secret privately before requesting enrollment. One
conditional registry update consumes the grant and binds its reserved device ID to the new secret
digest. An identical retry recovers a lost reply, including after expiry; a different credential
cannot claim the grant. The grant bearer cannot upload data or register additional stores.
Revocation stops both subsequent claims and device requests. The consumed grant may remain as
a private administrative record; it cannot issue another credential.

Pending credentials live beside the config as `cloud.json.pending`. Confirmed enrollment creates
`cloud.json` and removes that pending file. Existing configuration takes precedence over any grant,
and upgrades preserve upload checkpoints and pause. A changed grant cannot silently replace an
interrupted enrollment; recover or revoke the old identity before deliberately clearing its pending
file. Never delete cloud state to repair an enrollment error.

Fresh installations can enroll before source stores exist. The worker checks for authorized stores
once per minute and adds their identities using its device credential. Registration only expands
the allowlist, up to 16 stores. Disabled, changing or missing stores wait; enrollment never starts
collection. Source identity replacement at an existing path requires administrator recovery.
`mercury cloud status` reports pending enrollment, retry errors and waiting sources without exposing
credentials. `mercury cloud pause` also prevents pending enrollment and source registration.

This provides install/update automation for managed Linux and macOS accounts. The fleet's authenticated
grant-delivery channel, platform supervisor setup, receiver deployment and release rollout remain
deployment responsibilities; possession of a public Mercury package is not fleet membership.

### Deliver grants over SSH

The administrator `fleet` command delivers unique grants to an explicit inventory of managed
Linux or macOS accounts. Each target needs Python 3, a stable machine identity (`/etc/machine-id`
on Linux or the hardware `IOPlatformUUID` on macOS), a writable account-owned home, and working
noninteractive SSH authentication. Trust the host keys through your normal
administrative process first; unknown or changed keys are refused. Host values accept DNS names,
IPv4 addresses or SSH aliases. Use aliases in SSH configuration for custom ports, jump hosts or
IPv6 destinations. The target does not need Mercury installed yet.

Create an inventory containing the exact account home and authorized source policy:

```json
{
  "schema": "mercury-cloud-fleet-v1",
  "endpoint": "https://RECEIVER",
  "targets": [
    {
      "id": "server-a",
      "host": "server-a",
      "user": "mercury",
      "home": "/home/mercury",
      "sources": [{"kind": "audit"}, {"kind": "legacy-telemetry"}]
    }
  ]
}
```

Version 1 uses `HOME/.config/mercury/cloud-bootstrap.json`; custom XDG config locations are
unsupported. Homes and `.config` must be owned by the account and not writable by other users.
The Mercury config directory must be private (0700). Linked or unsafe paths are refused.

Preview locally, then apply using the administrator virtual environment and Azure login with
Blob Data Contributor on `control`:

```sh
python packaging/cloud/admin.py --account ACCOUNT --subscription SUBSCRIPTION fleet \
  --inventory fleet.json --state /private/fleet-controller
python packaging/cloud/admin.py --account ACCOUNT --subscription SUBSCRIPTION fleet \
  --inventory fleet.json --state /private/fleet-controller --apply
```

The default preview validates the inventory without contacting SSH or Azure or creating state.
Apply checks each remote account before issuing a grant. It sends private bytes over SSH stdin,
uses atomic private writes and verifies a digest receipt. It never prints tokens or remote
diagnostics. An SSH failure reports a sanitized exit code; investigate authentication and host
configuration separately. Each exchange has a 90-second deadline and bounded output.

Preserve the private controller directory between runs and back it up as credential material.
It binds each inventory ID to its target, policy, receiver, Azure account/subscription and remote
machine/account identity. Repeated apply runs reuse the same grant, including after a lost reply
or interrupted registry write. Concurrent runs share a lock. Changing a binding is refused;
recover the old enrollment deliberately before provisioning a replacement. The command does
not renew expired grants or reactivate revoked devices. An unmanaged pending enrollment or
different grant is a conflict. Existing enrollment is reported as `preserved`; that status does
not assert that its cloud credential or uploader is healthy.

The JSON result and private `last-result.json` report each target. Exit status 1 means at least
one target failed; other targets can complete, and the same command can be retried. This makes
the command suitable for an administrator's deployment runner. Delivery only places authorization:
it does not start services, enable collection, change pause/checkpoints, or configure lingering.
Follow it with the normal Mercury install/update and supervisor setup described above. Validate
enrollment, upload receipts and restore on pilot machines before expanding the inventory.

### Administrative pre-enrollment

Install `requirements.lock` in a dedicated administrator virtual environment, and use an Azure
CLI login with Blob Data Contributor on `control` for enrollment/revocation. Supply a sources
JSON array containing each authorized store's `kind`, `store_id`, and absolute `path` on the
client. An audit identity comes from `inventory.json`; a legacy identity from `install-id`.
Do not put administrative or device upload credentials in that sources file or in a package.

```sh
python packaging/cloud/admin.py --account ACCOUNT --subscription SUBSCRIPTION enroll \
  --endpoint https://RECEIVER --sources sources.json --config /private/path/cloud.json
```

Provision that resulting private configuration through the fleet's existing secret-management
system, as `~/.config/mercury/cloud.json` on its intended account. Use a distinct enrollment per
machine; never embed a device upload token in a Mercury release. The registration contains only a SHA-256
digest of a random 256-bit device secret and an allowlist of that device's stores. Repeating
enrollment with the same configuration preserves its identity. `--rotate` explicitly replaces
the credential (including reactivating a revoked device), preserving its archive namespace.

```sh
python packaging/cloud/admin.py --account ACCOUNT --subscription SUBSCRIPTION revoke --device DEVICE
```

Every data request checks that registry; revocation applies to subsequent requests. Receiver
responses and client status do not contain credentials. HTTPS redirects are refused so a
receiver cannot forward a device's bearer credential to another origin. Service `/healthz`
is public and contains no device or archive information.

## Durability and restore

Audit export follows completed capture records, validates event chains and referenced evidence,
and preserves original event lines, completion records and compressed raw/blob objects. An
unfinished capture or append tail waits. Legacy export preserves complete `mrec-v1` and
`mforensic-v1` records and referenced blobs with their source name, generation and byte offset.
Copies of source metadata accompany batches. This is an evidence archive, not a filesystem
image or a replacement for machine backup.

Legacy file generations use the inode and file creation time where available, so a
changed device number after reboot does not replay acknowledged records. Existing
device/inode checkpoints migrate after matching the inode and verifying the saved
length and last acknowledged record. Old checkpoints and filesystems without creation
time retain the inode-reuse limitation of those checks; an identical saved record
cannot distinguish every replacement. A changed inode or recorded creation time starts
a new generation. Returning to an older uploader may replay legacy records; existing
archive batches are retained unchanged.

Objects are split into chunks of at most 4 MiB and stored by digest within a device/store
namespace. A batch manifest is committed only after all file hashes and dependencies verify.
The client advances its durable checkpoint only on an exact matching receipt. Offline periods,
interrupted uploads, and lost responses retain pending data and replay idempotently. The worker
does not delete local captured history or implement cloud retention deletion. Storage soft
delete/versioning are additional protections; they are not immutable legal-hold guarantees.

For a restore, give the administrator Blob Data Reader on the selected archive container. Take
the latest acknowledged `batch_id` and store identity from `mercury cloud status`:

```sh
python packaging/cloud/admin.py --account ACCOUNT --subscription SUBSCRIPTION restore \
  --device DEVICE --kind audit --store STORE --batch BATCH --destination /new/restore-directory
```

Restore walks the manifest chain, verifies every chunk and reconstructed file, and writes a
separate directory per batch plus `verified.json`. It refuses an existing destination. Repeated
metadata or evidence across batches remains separately verifiable; the result is not a rebuilt
live audit database. Preserve device/checkpoint metadata in administrative backups for recovery
if a client is lost. Archive manifests can also be enumerated by an authorized Blob administrator.

Run `bash tests/mercury-cloud.test.sh` and `bash tests/mercury-install-update.test.sh` for isolated
failure, recovery, authentication, export, restore and update checks.

## Private managed lab releases

A lab administrator can issue a reusable enrollment profile. It remains valid until
revoked. The profile authorizes new device registration only; it is not an Azure
administrator credential, an archive reader, or a shared upload credential.
Every fresh installation saves a random device ID and a separate random upload
credential before enrollment. Retries preserve that identity. Existing enrolled
configurations, local history and upload checkpoints are retained.

```sh
python packaging/cloud/admin.py --account ACCOUNT --subscription SUBSCRIPTION lab \
  --endpoint https://RECEIVER --sources lab-sources.json --output /private/lab-profile.json
mercury package build --source SOURCE --output PRIVATE_PACKAGE --lab-profile /private/lab-profile.json
```

The source policy is a JSON array such as `[{"kind":"audit"},{"kind":"legacy-telemetry"}]`;
paths default to the installing account's stores. The generic source contains no live
profile. `--lab-profile` explicitly includes the validated profile after generic code
checks, before the package/release inventory is computed. `mercury release` also accepts
this option for a private distribution. Keep these packages and their update channel
private: anyone possessing the profile can enroll another device. Never include Azure
administrative credentials or a device's upload credential in a release.

After successful installation or update, the installer announces the managed policy,
enables the configured capture sources, clears an uploader pause and installs the
background enrollment/upload service. New capture is prospective: existing audit
switch history and disabled-period boundaries remain intact. Dry runs, staged-only
updates and failed activation checks do not apply the profile. Ordinary generic
packages without a profile retain the existing enrollment behavior.

Runtime pin maintenance: select a fixed upstream Python Build Standalone release,
retain its official release metadata, download each supported archive and compare its
SHA-256 and exact size before changing `runtime-pins.json`. Verify upstream build
attestations when tooling supports them. Exercise bootstrap, offline cache reuse,
standard-library imports and HTTPS on Linux and macOS, then run the cloud and installer
regressions and normal package gates. Retain upstream license files and test minimum
supported OS versions. Never replace pins with a moving “latest” URL or disable TLS
certificate verification to make a runtime work. Existing cached versions are retained
so an administrator can remove them after confirming no installed service uses them.

The cloud receiver must support `/v1/enrollment/lab` before distributing the profile.
The private installer uses an existing Python 3.9+ or downloads a pinned, SHA-256
verified Python 3.13 runtime into `$XDG_DATA_HOME/mercury/runtime` (normally
`~/.local/share/mercury/runtime`). Pins support glibc Linux x86_64/aarch64 and macOS
Intel/Apple Silicon. The runtime is private to the account and survives application
updates; ordinary cloud commands do not download it. Its archive license files are
retained. Missing Perl or curl on supported Linux package managers is prepared by
the installer using normal OS authorization. Neither global Python nor shell startup
files are replaced.

Linux setup enables account lingering and starts/waits for the systemd user manager.
macOS setup installs the account LaunchDaemon. Existing authorization is used first;
an interactive installer can request the normal administrator password when needed.
No sudoers change or OS permission bypass is made. The detached updater first tries
the existing noninteractive authorization. If a terminal prompt is required, it saves
an app/profile-bound `setup.json` in the account cloud state directory and exits with
the distinguished status20. The foreground updater revalidates the installed app under
the installation lock and completes setup with its controlling terminal. Password input
goes directly through the normal OS prompt, never through the worker log or Mercury IPC.
An unattended update retains the pending request; `mercury cloud complete-setup` can
finish it later. A changed app or profile must be revalidated with `mercury update`.
Unsupported init systems, denied OS permission
and failed runtime downloads fail local setup clearly. Internet access alone cannot
grant administrator rights.

Installation success is reported only after required local cloud setup succeeds. If
setup fails after app publication, Mercury retains the published app, all project data,
credentials and checkpoints and exits unsuccessfully. Rerunning the identical released
installer or an already-current `mercury --update` retries setup without replacing the
app. Checks, dry runs and staged-only updates never activate it. With the supervisor
installed, offline enrollment/upload is queued and retries automatically; an empty new
account enrolls and waits for future Mercury records. The installer reports observed
enrollment separately from pending connectivity and does not wait for historical
backlog to finish transferring.

`mercury cloud status`, `mercury audit status` and `mercury forensics status` expose
the managed policy and destination without printing credentials. The policy is saved
in the account's `cloud-policy.json`; the reusable profile is privately saved as
`cloud-lab.json`. Explicit managed activation selects this profile over an unused
`cloud-bootstrap.json`, retaining the old file. A different pending grant/destination is reported for
administrator recovery, never silently replaced. Ordinary `cloud pause`, `audit disable`
and `forensics disable` refuse while the managed policy is present.

This is an application policy, not protection against the machine administrator or
account owner. Administrators can stop/remove the service and remove `cloud-policy.json`
to restore ordinary controls. Existing environment overrides, store-transition checks
and low-level pause markers remain available for administrative recovery; they are
not bypassed. Removing the policy alone does not stop uploads. To decommission a host,
stop its service, revoke its device credential and remove the locally saved enrollment
profiles as appropriate. A later managed installation applies its bundled policy again.

```sh
python packaging/cloud/admin.py --account ACCOUNT --subscription SUBSCRIPTION revoke-lab --lab LAB_ID
python packaging/cloud/admin.py --account ACCOUNT --subscription SUBSCRIPTION revoke --device DEVICE_ID
```

Lab revocation stops subsequent enrollment requests; it does not revoke existing
children. Device revocation stops that credential's subsequent uploads, and retries
cannot reactivate it. Requests already authorized may finish. Rotate the lab capability
by issuing a new profile and distributing a new private package; existing device
credentials continue independently. Pending enrollment under a different grant needs
administrator recovery. Possession of a valid reusable grant permits a fresh identity,
so revoking a device is not a permanent hardware ban. Preserve account configuration
across reinstallations; cloning it also clones that installation's identity.

Managed collection uses the existing supported Mercury audit and legacy records. It
does not provide arbitrary host-file backup or reasoning that an agent never exposes.

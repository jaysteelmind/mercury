"""Build the published Mercury Remote source with a temporary GitHub Actions tag."""

import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import tempfile
import time


def output(*args, **kwargs):
    return subprocess.check_output(args, text=True, **kwargs).strip()


def main():
    os.chdir(Path(__file__).resolve().parents[3])
    source = output("git", "rev-parse", "HEAD")
    branch = "refs/heads/feature/mercury-remote"
    if output("git", "ls-remote", "--exit-code", "origin", branch).split()[0] != source:
        raise SystemExit("Build from the current published feature/mercury-remote commit.")
    remote = output("git", "remote", "get-url", "--push", "origin")
    match = re.fullmatch(r"(?:git@github\.com:|https://github\.com/|ssh://git@github\.com/)([\w.-]+/[\w.-]+)", remote)
    if not match:
        raise SystemExit("Use a GitHub HTTPS or SSH URL for origin.")
    repo = match[1].removesuffix(".git")
    output("gh", "api", f"repos/{repo}", "--jq", ".full_name")
    subprocess.run(["bash", "dist/bin/mercury-package", "verify-commit", ".", source], check=True)
    folder = source + ":dist/packaging/remote/"
    config = output("git", "show", folder + "apple/App.xcconfig")
    version = re.search(r"^MARKETING_VERSION = (\d+(?:\.\d+)+)$", config, re.M)[1]
    build = re.search(r"^CURRENT_PROJECT_VERSION = (\d+)$", config, re.M)[1]
    template = output("git", "show", folder + "apple-build.yml.in")
    workflow = template.replace("@SOURCE@", source).replace("@VERSION@", version).replace("@BUILD@", build)

    # Only the temporary commit carries .github/workflows. All jobs check out the
    # verified parent, and the developer's branch, index and working tree stay intact.
    with tempfile.TemporaryDirectory() as temp:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(temp) / "index"))
        subprocess.run(["git", "read-tree", source], env=env, check=True)
        blob = output("git", "hash-object", "-w", "--stdin", input=workflow + "\n")
        path = ".github/workflows/mercury-remote-pkg.yml"
        subprocess.run(["git", "update-index", "--add", "--cacheinfo", "100644", blob, path], env=env, check=True)
        tree = output("git", "write-tree", env=env)

    tag = f"ci-mercury-remote-{source[:12]}-{secrets.token_hex(4)}"
    commit = output("git", "commit-tree", tree, "-p", source, "-m", f"Build {version} ({build}) via {tag}")
    ref = "refs/tags/" + tag
    subprocess.run(["git", "push", "origin", f"{commit}:{ref}"], check=True)
    try:
        for _ in range(30):
            runs = json.loads(output("gh", "api", f"repos/{repo}/actions/runs?head_sha={commit}&event=push"))
            for run in runs["workflow_runs"]:
                if run["path"] == path and run["head_sha"] == commit:
                    print(run["html_url"], flush=True)
                    subprocess.run(["gh", "run", "watch", str(run["id"]), "--repo", repo,
                                    "--exit-status", "--interval", "10"], check=True)
                    print(f"Installer and checksum in mercury-remote-macos-{version}-{build}")
                    return
            time.sleep(4)
        raise SystemExit("GitHub did not register a build for " + commit)
    finally:
        subprocess.run(["git", "push", f"--force-with-lease={ref}:{commit}", "origin", ":" + ref], check=True)


if __name__ == "__main__":
    main()

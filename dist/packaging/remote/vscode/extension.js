"use strict";

const vscode = require("vscode");
const fs = require("node:fs/promises");
const path = require("node:path");
const { execFile } = require("node:child_process");
const { promisify } = require("node:util");
const run = promisify(execFile);
const LIMIT = 1024 * 1024;
const SCHEME = "mercury-git-base";

function git(root, ...args) {
  return run("git", ["-C", root, ...args], { encoding: "buffer", maxBuffer: LIMIT, timeout: 4000 });
}

async function diffTarget(uri) {
  const folder = vscode.workspace.getWorkspaceFolder(uri);
  if (!folder) return;
  const root = (await git(folder.uri.fsPath, "rev-parse", "--show-toplevel")).stdout.toString().trim();
  const actual = await fs.realpath(uri.fsPath);
  const relative = path.relative(root, actual);
  if (!relative || relative.startsWith("../") || path.isAbsolute(relative) || relative.split("/").includes(".git")) return;
  const status = await fs.lstat(uri.fsPath);
  if (!status.isFile() || status.size > LIMIT) return;
  const head = (await git(root, "rev-parse", "HEAD")).stdout.toString().trim();
  if (!/^[a-f0-9]{40,64}$/.test(head)) return;
  const oid = head + ":" + relative;
  const current = await fs.readFile(uri.fsPath);
  let baseline;
  try {
    baseline = (await git(root, "cat-file", "blob", oid)).stdout;
  } catch (error) {
    if (typeof error.code !== "number") return;
    // Include new text files that Git would actually add.
    const { stdout } = await git(root, "ls-files", "--others", "--exclude-standard", "-z", "--", relative);
    if (!stdout.toString().split("\0").includes(relative)) return;
    baseline = Buffer.alloc(0);
  }
  if (current.length > LIMIT || current.includes(0) || baseline.includes(0) || baseline.equals(current)) return;
  return { baseline, head, root, relative };
}

function activate(context) {
  if (vscode.env.remoteName !== "ssh-remote") return;
  const stateKey = "mercuryDiffs.autoOpen";
  const pending = new Map(), localSaves = new Map(), opened = new Map();
  let timer, running = false;

  async function showDiff(uri, automatic) {
    const target = await diffTarget(uri);
    if (!target) return false;
    const baselineURI = uri.with({ scheme: SCHEME, query: JSON.stringify([target.root, target.head, target.relative]) });
    opened.set(baselineURI.toString(), target.baseline.toString());
    if (opened.size > 100) opened.delete(opened.keys().next().value);
    const title = path.basename(target.relative) + " (Git HEAD ↔ live file)";
    await vscode.commands.executeCommand("vscode.diff", baselineURI, uri, title,
      { preview: automatic });
    return true;
  }

  async function flush() {
    if (running || !context.workspaceState.get(stateKey, false)) return;
    running = true;
    const batch = [...pending.values()].reverse();
    pending.clear();
    try {
      for (const uri of batch) {
        if (!context.workspaceState.get(stateKey, false)) break;
        const save = localSaves.get(uri.toString());
        if (save && Date.now() - save < 2000) continue;
        if (await showDiff(uri, true).catch(() => false)) break;
      }
    } finally {
      running = false;
      if (pending.size) timer = setTimeout(flush, 750);
    }
  }

  function changed(uri) {
    if (!context.workspaceState.get(stateKey, false)) return;
    pending.delete(uri.toString());
    pending.set(uri.toString(), uri);
    if (pending.size > 100) pending.delete(pending.keys().next().value);
    clearTimeout(timer);
    timer = setTimeout(flush, 750);
  }

  const provider = vscode.workspace.registerTextDocumentContentProvider(SCHEME, {
    async provideTextDocumentContent(uri) {
      const remembered = opened.get(uri.toString());
      if (remembered !== undefined) return remembered;
      const [root, head, relative] = JSON.parse(uri.query);
      const live = uri.with({ scheme: vscode.workspace.workspaceFolders?.[0]?.uri.scheme || "file", query: "" });
      if (!vscode.workspace.getWorkspaceFolder(live) || path.resolve(root, relative) !== live.fsPath ||
          !/^[a-f0-9]{40,64}$/.test(head)) throw new Error("Invalid Mercury diff resource.");
      try { return (await git(root, "cat-file", "blob", head + ":" + relative)).stdout.toString(); }
      catch { return ""; }
    }
  });
  const watchers = vscode.workspace.workspaceFolders?.map(folder =>
    vscode.workspace.createFileSystemWatcher(new vscode.RelativePattern(folder, "**/*"))) ?? [];
  for (const watcher of watchers) {
    watcher.onDidCreate(changed);
    watcher.onDidChange(changed);
  }

  context.subscriptions.push(provider, ...watchers, { dispose: () => clearTimeout(timer) },
    vscode.workspace.onDidSaveTextDocument(doc => {
      localSaves.set(doc.uri.toString(), Date.now());
      if (localSaves.size > 100) localSaves.delete(localSaves.keys().next().value);
    }),
    vscode.commands.registerCommand("mercuryDiffs.toggle", async () => {
      const enabled = !context.workspaceState.get(stateKey, false);
      await context.workspaceState.update(stateKey, enabled);
      if (!enabled) { clearTimeout(timer); pending.clear(); }
      vscode.window.showInformationMessage("Mercury auto-open diffs " + (enabled ? "enabled." : "disabled."));
    }),
    vscode.commands.registerCommand("mercuryDiffs.show", async () => {
      const tab = vscode.window.tabGroups.activeTabGroup.activeTab?.input;
      const active = tab instanceof vscode.TabInputTextDiff ? tab.modified : vscode.window.activeTextEditor?.document.uri;
      try {
        if (!active || !await showDiff(active, false)) vscode.window.showInformationMessage("No editable Git diff for this file.");
      } catch (error) {
        vscode.window.showErrorMessage("Mercury could not open the diff: " + error.message);
      }
    }));
}

module.exports = { activate };

"use strict";

if (["ios", "ipad", "vision"].includes(window.mercuryPlatform)) {
  document.documentElement.dataset.platform = window.mercuryPlatform;
}

const paths = {
  attach: "M20 11.5 11.4 20a6 6 0 0 1-8.5-8.5l9-9a4 4 0 0 1 5.7 5.7l-9 9a2 2 0 0 1-2.8-2.8L14 6",
  download: "M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4",
  server: "M4 5h16v6H4zM4 13h16v6H4zM7 8h1m-1 8h1m5-8h4m-4 8h4",
  terminal: "M3 5h18v14H3zM7 9l3 3-3 3m6 0h4",
  conversation: "M4 5h16v12H10l-4 3v-3H4zM8 9h8m-8 4h5",
  folder: "M3 6h6l2 3h10v10H3z",
  file: "M6 3h8l4 4v14H6zM14 3v5h4m-9 5h6m-6 4h6",
  close: "M6 6l12 12M18 6 6 18",
  plus: "M12 5v14M5 12h14",
  agent: "M5 8h14v11H5zM12 8V4m-2 0h4M8 12h1m6 0h1m-7 4h6",
  lead: "m12 3 2.8 5.7 6.2.9-4.5 4.4 1 6.2-5.5-2.9-5.5 2.9 1-6.2L3 9.6l6.2-.9z",
  live: "M2 12h4l3-7 4 14 3-7h6",
  panel: "M3 5h18v14H3zm0 5h18m-9 0v9",
  copy: "M8 8h12v12H8zM16 4H4v12",
  check: "m5 12 4 4L19 6",
  code: "m8 6-6 6 6 6m8-12 6 6-6 6m-3-15-2 18",
  refresh: "M20 9a8 8 0 1 0 1 5m-1-10v5h-5",
  arrow: "M14 5l-7 7 7 7",
  detach: "M13 4h7v7m0-7-9 9m7 1v6H4V6h6",
  dock: "M20 14v6H4V4h7m-3 8h4V8m0 4 8-8",
  hide: "M5 12h14",
  help: "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM9.1 9a3 3 0 1 1 5 2.2c-1.4 1-2.1 1.4-2.1 2.8m0 3h.01",
  font: "M3 19 9 5l6 14M5 15h8m1 4 4-10 4 10m-6-3h4",
};
const roleLabels = {
  symi: ["Symi", "agent"], "claude-code": ["Claude Code", "agent"], codex: ["Codex", "agent"],
  "mercury-panel": ["Status", "panel"], "mercury-live": ["Live feed", "live"], terminal: ["Terminal", "terminal"],
};
const phoneTabLabels = {"claude-code": "Claude", "mercury-live": "Live"};
const chatTime = new Intl.DateTimeFormat(undefined, {
  month: "short", day: "numeric", hour: "numeric", minute: "2-digit", second: "2-digit",
});
const fullChatTime = new Intl.DateTimeFormat(undefined, {
  year: "numeric", month: "long", day: "numeric", hour: "numeric",
  minute: "2-digit", second: "2-digit", timeZoneName: "short",
});
const el = id => document.getElementById(id);
const create = (tag, className, text) => {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text) node.textContent = text;
  return node;
};
function symbol(name) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("class", "icon");
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS(ns, "path");
  path.setAttribute("d", paths[name]);
  svg.append(path);
  return svg;
}
function button(title, icon, action, className = "icon-button") {
  const node = create("button", className);
  node.type = "button";
  node.title = title;
  node.setAttribute("aria-label", title);
  node.append(icon ? symbol(icon) : document.createTextNode(title));
  node.addEventListener("click", action);
  return node;
}
document.querySelectorAll("[data-icon]").forEach(node => node.append(symbol(node.dataset.icon)));

const agent = role => roleLabels[role] ?? roleLabels.terminal;
const shortHost = host => new URL(host).hostname.split(".")[0];
const ios = () => document.documentElement.dataset.platform === "ios";
const ipad = () => document.documentElement.dataset.platform === "ipad";
const spatial = () => document.documentElement.dataset.platform === "vision";
const supportsReviewGlass = () => spatial() && !document.documentElement.hasAttribute("data-arc-panel");
const singlePane = () => ios() || (spatial() && !!detachedPanel) || (ipad() && display.tabletLayout === "single");
if (ipad()) document.querySelector(".session-bar").append(el("open-review"));
const hostState = new Map();
const paneNodes = new Map();
const preferences = new Map();
let selected, activePane, metadata, layoutSignature, assetPath = "", assetsOpen = false;
let assetScope = "session";
let teamSave, savedTeam;
let detachedPanel, reviewLocation, controlLocation;
let preferredSessionKey;
let inlineReview = false;
let supportsReviewWindow = false, supportsCodeReview = false, autoLaunchImmersive = false;
let attemptedImmersiveLaunch = false, immersiveVisible = false;
let display = { mode: "conversation", font: "", fontSize: spatial() ? 17 : 14, revision: -1 };
let cutoffControls = false;
let scanInFlight, snapshotRunning = false, pendingSnapshot = false, fileTicket = 0;
let terminalRead = 0;
let liveSync, syncing = false;
let noticeTimer;

function invoke(action, data = {}) {
  const native = window.webkit?.messageHandlers?.mercury;
  if (!native) return Promise.reject(new Error("Open this workspace in Mercury Remote."));
  return native.postMessage({ action, ...data });
}
function displayError(id, error) {
  el(id).textContent = error?.message ?? String(error ?? "");
  el(id).hidden = !error;
}
function notice(error) {
  clearTimeout(noticeTimer);
  displayError("notice", error);
  if (error) noticeTimer = setTimeout(() => displayError("notice", null), 6000);
}

async function syncHosts() {
  const hosts = await invoke("hosts");
  const addresses = new Set(hosts.map(({ address }) => address));
  for (const { address, sshAlias } of hosts) {
    if (!hostState.has(address)) hostState.set(address, { sessions: [], status: "Connecting…" });
    hostState.get(address).sshAlias = sshAlias || "";
  }
  for (const address of hostState.keys()) if (!addresses.has(address)) hostState.delete(address);
}
function scan() {
  if (detachedPanel || reviewLocation || controlLocation || document.hidden) return;
  if (!scanInFlight) scanInFlight = scanHosts().finally(() => { scanInFlight = undefined; });
  return scanInFlight;
}

async function scanHosts() {
  try {
    await syncHosts();
    await Promise.all([...hostState].map(async ([host, model]) => {
      try {
        const { sessions } = await invoke("sessions", { host });
        // The project can be named after launch. Keep routing by host and immutable session ID.
        model.sessions = sessions.map(({id, project, name, signals = []}) => ({id, name: project?.trim() || name, signals}));
        model.status = sessions.length === 1 ? "1 session" : sessions.length + " sessions";
        model.offline = false;
      } catch (error) {
        model.status = error.message ?? String(error);
        model.offline = true;
      }
    }));
    if (!reviewLocation) {
      renderHosts();
      renderSessions();
    }
  } catch (error) {
    if (selected) notice(error);
    else el("empty-message").textContent = error.message ?? String(error);
  }
}
function renderHosts() {
  const list = el("host-list");
  const signature = JSON.stringify([...hostState].map(([host, model]) => [host, model.status, model.sshAlias]));
  if (list.dataset.signature === signature) return;
  list.dataset.signature = signature;
  list.replaceChildren();
  for (const [host, model] of hostState) {
    const row = create("div", "host-item");
    const text = create("div");
    text.append(create("strong", "", new URL(host).host), create("small", "", model.status));
    row.append(symbol("server"), text);
    if (!ios() && !ipad() && !spatial()) row.append(button("VS Code SSH host for " + shortHost(host), "code", () => showSSHSettings(host)));
    row.append(
      button("Remove " + shortHost(host), "close", async () => {
        try {
          await invoke("remove", { host });
          await syncHosts();
          renderHosts();
          renderSessions();
        } catch (error) { displayError("host-error", error); }
      }));
    list.append(row);
  }
}
function showSSHSettings(host) {
  const dialog = el("ssh-dialog");
  if (dialog.open) return;
  dialog.dataset.host = host;
  el("ssh-device").textContent = new URL(host).host;
  el("ssh-alias").value = hostState.get(host)?.sshAlias || "";
  el("ssh-alias").placeholder = shortHost(host);
  displayError("ssh-error", null);
  dialog.showModal();
}
el("ssh-close").onclick = () => el("ssh-dialog").close();
el("ssh-form").onsubmit = async event => {
  event.preventDefault();
  const dialog = el("ssh-dialog"), host = dialog.dataset.host;
  const submit = event.submitter;
  if (submit) submit.disabled = true;
  try {
    await invoke("saveSSHAlias", { host, alias: el("ssh-alias").value });
    await syncHosts();
    renderHosts();
    dialog.close();
  } catch (error) { displayError("ssh-error", error); }
  finally { if (submit) submit.disabled = false; }
};
function showAgent(role) {
  const pane = metadata?.panes.find(item => item.role === role);
  if (!pane) return;
  if (pref().detached.has(pane.id)) return invoke("focusPane", panelAddress(pane)).catch(notice);
  if (pref().hidden.has(pane.id)) setPaneHidden(pane, false);
  if (singlePane()) setActive(pane.id);
  const view = paneNodes.get(pane.id);
  if (view) (view.screen.hidden ? view.draft : view.screen).focus({preventScroll: true});
}

function showInterventions(signals) {
  const area = el("interventions");
  const signature = JSON.stringify([selected?.key, signals]);
  if (area.dataset.signature === signature) return;
  area.dataset.signature = signature;
  area.hidden = !signals.length;
  area.replaceChildren(...signals.map(({level, role, text}) => {
    const row = create("button", level === "ALARM" ? "urgent" : "");
    row.type = "button";
    row.append(create("strong", level === "ALARM" ? "signal urgent" : "signal",
      level + " · " + agent(role)[0] + "  "), document.createTextNode(text));
    row.onclick = () => showAgent(role);
    return row;
  }));
}

function renderSessions() {
  if (reviewLocation) return;
  const nav = el("sessions");
  const tabs = [...hostState].flatMap(([host, model]) =>
    model.sessions.map(session => ({ ...session, host, offline: model.offline, key: host + "|" + session.id })));
  const active = tabs.find(item => item.key === selected?.key);
  if (!active) {
    selectSession(tabs.find(item => item.key === preferredSessionKey && !item.offline) ??
      tabs.find(item => !item.offline) ?? tabs[0]);
    if (selected) preferredSessionKey = undefined;
  } else if (active.name !== selected.name) {
    selectSession(active);
  }
  const signals = tabs.flatMap(tab => tab.offline ? [] : tab.signals ?? []);
  const count = el("signal-count");
  count.hidden = !signals.length;
  count.className = signals.some(event => event.level === "ALARM") ? "signal urgent" : "signal";
  count.textContent = signals.length ? String(signals.length) : "";
  const signature = JSON.stringify(tabs.map(tab => [tab.key, tab.name, tab.offline, tab.signals, tab.key === selected?.key]));
  if (nav.dataset.signature !== signature) {
    nav.dataset.signature = signature;
    const picker = el("session-picker");
    const buttons = tabs.map(tab => {
      const node = button(tab.name + " on " + shortHost(tab.host), "terminal", () => {
        selectSession(tab);
        renderSessions();
        picker.open = false;
        picker.querySelector("summary").focus();
      }, "tab");
      const label = create("span", "session-label");
      label.append(create("strong", "", tab.name), create("small", "", shortHost(tab.host)));
      if (!tab.offline) for (const {level, role} of tab.signals ?? []) {
        const title = level + " · " + agent(role)[0];
        label.append(create("b", level === "ALARM" ? "signal urgent" : "signal", title));
        node.setAttribute("aria-label", node.getAttribute("aria-label") + ", " + title);
      }
      node.append(label);
      node.setAttribute("role", "tab");
      node.setAttribute("aria-controls", "workspace");
      node.setAttribute("aria-selected", String(selected?.key === tab.key));
      node.dataset.offline = String(!!tab.offline);
      return node;
    });
    nav.replaceChildren(...(buttons.length ? buttons : [create("span", "session-empty", "No Mercury sessions")]));
  }
  el("empty").hidden = !!selected;
  el("workspace").hidden = !selected;
  el("assets-toggle").disabled = !selected;
  if (!selected) {
    const online = [...hostState.values()].some(model => !model.offline && model.status !== "Connecting…");
    el("empty-title").textContent = !hostState.size ? "Connect to Mercury" :
      online ? "No Mercury sessions" : "Waiting for Mercury";
    el("empty-message").textContent = !hostState.size ? "Add a Mercury host using its Tailscale name." :
      online ? "Start Mercury on a connected host. Sessions appear here automatically." :
        "Check Tailscale and the connection details in Hosts.";
    setConnection(online ? "Connected" : hostState.size ? "Waiting" : "Disconnected",
      online ? "online" : hostState.size ? "warning" : "");
  }
}
function setConnection(label, status) {
  const indicator = el("connection");
  indicator.className = "connection " + status;
  if (indicator.lastElementChild.textContent !== label) indicator.lastElementChild.textContent = label;
}
function selectSession(session) {
  if (ios()) {
    const title = el("session-title");
    title.textContent = session?.name || "Sessions";
    title.parentElement.setAttribute("aria-label", session ? "Sessions, " + session.name + " on " + shortHost(session.host) : "Sessions");
  }
  if (ios() && session && !session.offline && !reviewLocation && !detachedPanel) {
    invoke("voiceSelection", {host: session.host, session: session.id, name: session.name}).catch(notice);
  }
  if (selected?.key === session?.key) {
    if (session) {
      selected.name = session.name;
      el("project").textContent = session.name;
    }
    return;
  }
  if (selected) {
    const model = pref();
    for (const [id, view] of paneNodes) {
      if (!model.detached.has(id)) model.paneState.set(id, paneState(view));
    }
  }
  selected = session;
  liveSync = undefined;
  activePane = undefined;
  showInterventions([]);
  metadata = undefined;
  layoutSignature = undefined;
  for (const view of paneNodes.values()) view.jumpResize?.disconnect();
  paneNodes.clear();
  el("grid").replaceChildren();
  el("panels").replaceChildren();
  el("open-review").hidden = true;
  el("new-request").disabled = true;
  el("spatial-tools").hidden = true;
  el("lead").replaceChildren();
  el("agents").replaceChildren();
  notice(null);
  el("sync-live").hidden = !session;
  assetPath = "";
  assetScope = "session";
  el("asset-choices").close();
  el("asset-reader").close();
  el("asset-kind").value = "";
  if (session) {
    el("project").textContent = session.name;
    el("host").textContent = new URL(session.host).host;
    setConnection("Connecting…", "warning");
    refresh();
    if (assetsOpen) loadAssets();
  } else setAssets(false);
}

function pref(key = selected.key) {
  if (!preferences.has(key)) preferences.set(key, {
    split: [66, 50, 50], history: new Map(), hidden: new Set(), detached: new Set(), paneState: new Map(), uploads: new Map(),
  });
  return preferences.get(key);
}
function docked(pane) {
  const { hidden, detached } = pref();
  return !hidden.has(pane.id) && !detached.has(pane.id);
}
function usesScrollback(pane) {
  return pref().history.get(pane.id) ?? (pane.role !== "mercury-panel");
}
async function refresh() {
  if (!selected || reviewLocation || document.hidden) return;
  if (snapshotRunning) {
    pendingSnapshot = true;
    return;
  }
  snapshotRunning = true;
  const read = ++terminalRead;
  const session = selected;
  const syncingThisSnapshot = liveSync;
  const history = metadata?.panes.filter(usesScrollback).map(pane => pane.id);
  const reflow = history ? history.join(",") || "visible" : "agents";
  const query = { host: session.host, session: session.id, reflow };
  if (!history || history.length) query.history = "1";
  if (detachedPanel) query.pane = detachedPanel.pane;
  else if (singlePane() && activePane) query.pane = activePane;
  try {
    const data = await invoke("snapshot", query);
    if (reviewLocation || session !== selected || liveSync !== syncingThisSnapshot) return;
    setConnection("Live", "online");
    if (syncingThisSnapshot) {
      const selection = getSelection();
      if (selection?.anchorNode?.parentElement?.closest(".terminal, .transcript, .dashboard")) {
        selection.removeAllRanges();
      }
    }
    renderWorkspace(data, read);
    if (syncingThisSnapshot) {
      for (const view of paneNodes.values()) {
        const output = view.transcript.hidden ? view.screen : view.transcript;
        output.scrollTop = output.scrollHeight;
      }
      liveSync = undefined;
      notice("Synced with the live Mercury session.");
    }
  } catch (error) {
    if (reviewLocation || session !== selected || liveSync !== syncingThisSnapshot) return;
    setConnection("Reconnecting", "warning");
    el("new-request").disabled = true;
    for (const view of paneNodes.values()) {
      view.screen.setAttribute("aria-disabled", "true");
      for (const control of view.keys.children) control.disabled = true;
      if (view.chooser) for (const control of view.chooser.keys.children) control.disabled = true;
      if (view.dashboard) {
        view.dashboard.root.setAttribute("aria-disabled", "true");
        view.dashboard.newTask.disabled = true;
        updateDashboardControls(view.dashboard);
      }
      if (singlePane()) {
        view.draft.disabled = true;
        view.stop.disabled = true;
      }
    }
    if (query.pane && (error.message ?? String(error)).includes("Pane is no longer available") &&
        activePane === query.pane) activePane = undefined;
    notice(error);
  } finally {
    snapshotRunning = false;
    if (pendingSnapshot) {
      pendingSnapshot = false;
      refresh();
    }
  }
}

async function syncLive() {
  if (!selected || syncing) return;
  const session = selected;
  syncing = true;
  try {
    await invoke("sync", { host: session.host, session: session.id });
    if (session !== selected) return;
    liveSync = {};
    for (const view of paneNodes.values()) if (view.dashboard) view.dashboard.nextRead = 0;
    await refresh();
  } catch (error) {
    if (session === selected) notice(error);
  } finally { syncing = false; }
}
el("sync-live").onclick = syncLive;

function setActive(pane) {
  if (activePane === pane) return;
  activePane = pane;
  showActivePane();
  refresh();
}
function showActivePane() {
  if (!singlePane()) return;
  const grid = el("grid");
  const previous = paneNodes.get(grid.firstElementChild?.dataset.pane);
  const view = paneNodes.get(activePane);
  if (grid.firstElementChild !== (view?.panel ?? null)) {
    if (previous) previous.savedScroll = [previous.screen.scrollTop, previous.transcript.scrollTop];
    grid.replaceChildren(...(view ? [view.panel] : []));
    if (view) {
      view.screen.scrollTop = view.savedScroll?.[0] ?? view.screen.scrollHeight;
      view.transcript.scrollTop = view.savedScroll?.[1] ?? view.transcript.scrollHeight;
    }
  }
  for (const node of el("panels").children) node.setAttribute("aria-selected", String(node.dataset.pane === activePane));
}

function panelAddress(pane, session = selected) {
  return { host: session.host, session: session.id, name: session.name, pane: pane.id };
}
function openSpatialPane(pane, session = selected) {
  const scene = pane.role === "mercury-live" ? "feed" : pane.role === "mercury-panel" ? "monitor" :
    pane.role === metadata?.lead ? "lead" : "agent";
  return invoke("openSpatialWindow", { ...panelAddress(pane, session), scene });
}
function paneState(view) {
  return { draft: view.draft.value, scrollback: usesScrollback(view.pane) };
}
function restorePaneState(view, state) {
  if (!state) return;
  view.draft.value = state.draft ?? "";
  pref().history.set(view.pane.id, !!state.scrollback);
  updatePaneMode(view);
}
function syncDetachedState(view) {
  if (detachedPanel && !spatial()) invoke("paneState", { state: paneState(view) }).catch(notice);
}
async function detachPane(pane) {
  const session = selected;
  const model = pref();
  const view = paneNodes.get(pane.id);
  if (view.upload?.files.length) return notice("Send or remove attachments before detaching this pane.");
  model.detached.add(pane.id);
  arrangePanes();
  try {
    await invoke("detachPane", { ...panelAddress(pane, session),
      title: agent(pane.role)[0] + " · " + shortHost(session.host), state: paneState(view) });
  } catch (error) {
    model.detached.delete(pane.id);
    if (selected === session) arrangePanes();
    notice(error);
  }
}
window.mercuryPanelReturned = (panel, state) => {
  const key = panel.host + "|" + panel.session;
  const model = pref(key);
  model.detached.delete(panel.pane);
  if (state.hidden) model.hidden.add(panel.pane);
  else model.hidden.delete(panel.pane);
  model.paneState.set(panel.pane, state);
  if (key !== selected?.key || !metadata) return;
  const view = paneNodes.get(panel.pane);
  if (view) {
    restorePaneState(view, state);
    model.paneState.delete(panel.pane);
  }
  arrangePanes();
};
function setPaneHidden(pane, hidden) {
  const model = pref();
  if (hidden) model.hidden.add(pane.id);
  else model.hidden.delete(pane.id);
  arrangePanes();
}
function collapsedPane(pane) {
  const [label, icon] = agent(pane.role);
  const header = create("div", "collapsed-pane");
  header.append(symbol(icon), create("strong", "", label));
  if (pref().detached.has(pane.id)) {
    header.append(
      button("Focus " + label + " window", "detach", () => invoke("focusPane", panelAddress(pane)).catch(notice)),
      button("Redock " + label, "dock", () => invoke("redockPane", panelAddress(pane)).catch(notice)),
    );
  } else {
    header.append(button("Restore " + label, "plus", () => setPaneHidden(pane, false)));
  }
  return header;
}
function arrangePanes() {
  if (!metadata) return;
  const { panes, lead, preferred } = metadata;
  const visible = panes.filter(docked);
  const chosen = activePane;
  if (!visible.some(pane => pane.id === activePane)) {
    activePane = (visible.find(pane => pane.role === (preferred || lead)) ??
      visible.find(pane => pane.role === "symi") ?? visible[0])?.id;
  }
  drawPanes(panes);
  showActivePane();
  if (singlePane() && chosen !== activePane && !detachedPanel) refresh();
}

function adjustable(parent, before, after, axis, index, label) {
  const separator = create("button", "split");
  separator.type = "button";
  separator.setAttribute("role", "separator");
  separator.setAttribute("aria-orientation", axis === "x" ? "vertical" : "horizontal");
  separator.setAttribute("aria-label", label);
  separator.setAttribute("aria-valuemin", "19");
  separator.setAttribute("aria-valuemax", "81");
  const split = pref().split;
  const update = value => {
    split[index] = Math.max(19, Math.min(81, Math.round(value)));
    before.style.flex = split[index] + " 1 0";
    after.style.flex = (100 - split[index]) + " 1 0";
    separator.setAttribute("aria-valuenow", split[index]);
  };
  update(split[index]);
  const move = event => {
    const bounds = parent.getBoundingClientRect();
    const percent = axis === "x" ? (event.clientX - bounds.left) / bounds.width :
      (event.clientY - bounds.top) / bounds.height;
    update(percent * 100);
  };
  separator.addEventListener("pointerdown", event => {
    separator.setPointerCapture(event.pointerId);
    separator.classList.add("dragging");
    move(event);
  });
  separator.addEventListener("pointermove", event => {
    if (separator.hasPointerCapture(event.pointerId)) move(event);
  });
  separator.addEventListener("lostpointercapture", () => separator.classList.remove("dragging"));
  separator.addEventListener("keydown", event => {
    const direction = (axis === "x" ? ["ArrowLeft", "ArrowRight"] : ["ArrowUp", "ArrowDown"]).indexOf(event.key);
    if (direction < 0) return;
    event.preventDefault();
    update(split[index] + (direction === 0 ? -3 : 3));
  });
  return separator;
}
function drawPanes(panes) {
  const grid = el("grid");
  const roles = new Map(panes.map(pane => [pane.id, pane.role]));
  for (const [id, view] of paneNodes) {
    if (roles.get(id) === view.pane.role) continue;
    view.jumpResize?.disconnect();
    paneNodes.delete(id);
  }
  for (const pane of panes) {
    if (!paneNodes.has(pane.id)) {
      makePane(pane);
      const state = pref().paneState.get(pane.id);
      if (state) restorePaneState(paneNodes.get(pane.id), state);
      pref().paneState.delete(pane.id);
    }
  }
  if (singlePane()) {
    el("panels").replaceChildren(...panes.map(pane => {
      const [name, icon] = agent(pane.role);
      const label = ipad() && pane.role === metadata.lead ? "Lead · " + name :
        ipad() && pane.role === metadata.team?.reviewer ? "Review · " + name : name;
      const tab = button(label, icon, () => setActive(pane.id), "tab");
      tab.append(create("span", "", ios() ? phoneTabLabels[pane.role] ?? label : label));
      tab.dataset.pane = pane.id;
      tab.setAttribute("role", "tab");
      return tab;
    }));
    return;
  }
  const rows = [];
  for (const pane of panes) {
    if (!rows.length || rows.at(-1)[0].top !== pane.top) rows.push([]);
    rows.at(-1).push(pane);
  }
  const rowViews = rows.map((panes, i) => {
    const visible = panes.filter(docked);
    if (!visible.length) return null;
    const row = create("div", "pane-row");
    const panels = visible.map(pane => paneNodes.get(pane.id).panel);
    row.append(...panels);
    if (panels.length === 2) {
      row.insertBefore(adjustable(row, ...panels, "x", i + 1, "Resize panels in row " + (i + 1)), panels[1]);
    } else for (const panel of panels) panel.style.flex = "1 1 0";
    return row;
  }).filter(Boolean);
  grid.replaceChildren(...rowViews);
  const collapsed = panes.filter(pane => !docked(pane));
  if (collapsed.length) {
    const strip = create("div", "collapsed-panes");
    strip.append(...collapsed.map(collapsedPane));
    grid.prepend(strip);
  }
  if (rowViews.length === 2) {
    grid.insertBefore(adjustable(grid, ...rowViews, "y", 0, "Resize top and bottom rows"), rowViews[1]);
  } else for (const row of rowViews) row.style.flex = "1 1 0";
}
function bindHostScroll(view, pane, session) {
  const screen = view.screen;
  const pixelsPerStep = 35, stepsPerRequest = 8;
  // Keep up to four batches so a fast swipe can travel beyond one request.
  const maxQueuedPixels = 4 * stepsPerRequest * pixelsPerStep;
  let pending = 0, timer, sending = false, touchY, dragging = false, dragEdge = 0;
  const canSend = () => selected === session && screen.isConnected && !screen.hidden && view.mouseScroll &&
    screen.getAttribute("aria-disabled") !== "true";
  const canScrollLocally = delta => delta < 0 ? screen.scrollTop > 1 :
    screen.scrollHeight - screen.clientHeight - screen.scrollTop > 1;
  function queue(delta) {
    pending = Math.max(-maxQueuedPixels, Math.min(maxQueuedPixels,
      Math.sign(pending) === Math.sign(delta) ? pending + delta : delta));
    if (!timer && !sending) flush();
  }
  function flush() {
    timer = undefined;
    if (!canSend()) { pending = 0; return; }
    const distance = Math.abs(pending);
    if (distance < 8) return;
    const steps = Math.max(1, Math.min(stepsPerRequest, Math.round(distance / pixelsPerStep)));
    const scroll = pending > 0 ? "down" : "up";
    pending = Math.sign(pending) * Math.max(0, distance - steps * pixelsPerStep);
    sending = true;
    send(pane, { scroll, steps }, session, view).catch(error => {
      pending = 0;
      notice(error);
    }).finally(() => {
      sending = false;
      if (!canSend()) pending = 0;
      else if (Math.abs(pending) >= 8) timer = setTimeout(flush, 16);
    });
  }
  view.scrollHistory = direction => {
    if (!canSend()) return;
    screen.scrollTop = direction < 0 ? 0 : screen.scrollHeight;
    queue(direction * pixelsPerStep * stepsPerRequest);
  };
  // Scrollbars only know the currently captured screen. When a user drags one
  // to an edge, ask the fullscreen program for the adjacent part of its history.
  // Latch once per edge/drag: repainting must never generate more host input.
  function endDrag() {
    dragging = false;
    window.removeEventListener("pointerup", endDrag);
    window.removeEventListener("pointercancel", endDrag);
  }
  screen.addEventListener("pointerdown", event => {
    endDrag();
    dragging = event.pointerType === "mouse" && event.button === 0;
    dragEdge = 0;
    if (dragging) {
      window.addEventListener("pointerup", endDrag);
      window.addEventListener("pointercancel", endDrag);
    }
  });
  screen.addEventListener("scroll", () => {
    if (!dragging || !canSend() || selectedText(screen)) return;
    const edge = screen.scrollTop <= 1 ? -1 :
      screen.scrollHeight - screen.clientHeight - screen.scrollTop <= 1 ? 1 : 0;
    if (!edge) { dragEdge = 0; return; }
    if (dragEdge === edge) return;
    dragEdge = edge;
    queue(edge * pixelsPerStep * stepsPerRequest);
  }, { passive: true });
  screen.addEventListener("wheel", event => {
    if (!canSend() || event.altKey || event.ctrlKey ||
        Math.abs(event.deltaX) > Math.abs(event.deltaY) || !event.deltaY) return;
    if (canScrollLocally(event.deltaY)) { pending = 0; return; }
    event.preventDefault();
    let delta = event.deltaY;
    if (event.deltaMode === 1) delta *= parseFloat(getComputedStyle(screen).lineHeight) || pixelsPerStep;
    if (event.deltaMode === 2) delta *= screen.clientHeight;
    queue(delta);
  }, { passive: false });
  screen.addEventListener("touchstart", event => {
    touchY = event.touches.length === 1 ? event.touches[0].clientY : undefined;
  }, { passive: true });
  screen.addEventListener("touchmove", event => {
    if (touchY === undefined || event.touches.length !== 1) return;
    const y = event.touches[0].clientY;
    const delta = touchY - y;
    touchY = y;
    if (!canSend() || !delta || selectedText(screen)) return;
    if (canScrollLocally(delta)) { pending = 0; return; }
    event.preventDefault();
    queue(delta);
  }, { passive: false });
}

function selectedText(container) {
  const selection = window.getSelection();
  return selection && !selection.isCollapsed && container.contains(selection.anchorNode) &&
    container.contains(selection.focusNode) ? selection.toString() : "";
}
function replaceOutput(container, content) {
  const scroll = container.scrollTop;
  const following = container.scrollHeight - scroll - container.clientHeight <= 12;
  container.replaceChildren(content);
  container.scrollTop = following ? container.scrollHeight : scroll;
}

// The software keyboard can resize either SwiftUI's frame or just WebKit's
// visual viewport. Use the smaller visible height, never subtract it twice.
function fitPhoneDraft() {
  const root = document.documentElement;
  const viewport = window.visualViewport;
  const height = Math.min(innerHeight, viewport?.height ?? innerHeight);
  root.style.setProperty("--phone-height", height + "px");
  root.style.setProperty("--phone-top", (viewport?.offsetTop ?? 0) + "px");
  root.toggleAttribute("data-short-phone", height < 480);
  root.toggleAttribute("data-tiny-phone", height < 224);
}
if (ios()) {
  window.addEventListener("resize", fitPhoneDraft);
  window.visualViewport?.addEventListener("resize", fitPhoneDraft);
  window.visualViewport?.addEventListener("scroll", fitPhoneDraft);
}

let promptSequence = 0;
function bindPrompt(form, draft, submit, reportError) {
  let composing = false, pending = false, returnEdit;
  const requestSend = () => {
    if (!pending && !composing && !returnEdit && document.activeElement === draft &&
        !draft.disabled && draft.getClientRects().length) form.requestSubmit();
  };
  if (ios()) {
    draft.addEventListener("compositionstart", () => { composing = true; });
    draft.addEventListener("compositionend", () => { composing = false; });
    draft.addEventListener("focus", () => {
      fitPhoneDraft();
      const id = ++promptSequence;
      window.mercuryKeyboardSend = tapped => {
        if (tapped === id) requestSend();
      };
      invoke("keyboardPrompt", {id}).catch(notice);
    });
    draft.addEventListener("blur", () => {
      composing = false;
      window.mercuryKeyboardSend = () => {};
      invoke("keyboardPrompt", {id: 0}).catch(notice);
    });
  }
  draft.setAttribute("enterkeyhint", "send");
  draft.title = "Enter to send · Shift–Enter for a newline";
  // Let WebKit insert Shift–Enter so it scrolls the caret into view even mid-draft.
  let softBreak = false;
  draft.addEventListener("keydown", event => {
    softBreak = event.key === "Enter" && event.shiftKey;
    if (event.key !== "Enter" || event.isComposing || composing || (!ios() && event.keyCode === 229)) return;
    if (softBreak) return;
    event.preventDefault();
    if (!event.repeat) requestSend();
  });
  draft.addEventListener("keyup", () => { softBreak = false; });
  // Some iPhone keyboards commit Return as an edit, without a usable
  // keydown. Restore the draft only for that exact edit, never for a paste.
  draft.addEventListener("blur", () => { softBreak = false; returnEdit = null; });
  draft.addEventListener("input", event => {
    if (event.isComposing || event.inputType !== returnEdit?.type) returnEdit = null;
    // Native caret reveal can leave the last line inside the bottom padding.
    if (draft.selectionStart === draft.value.length) draft.scrollTop = draft.scrollHeight;
  });
  draft.addEventListener("beforeinput", event => {
    returnEdit = null;
    if (softBreak || composing || event.isComposing ||
        !["insertLineBreak", "insertParagraph"].includes(event.inputType)) return;
    if (ios() && (!event.cancelable || event.inputType === "insertParagraph")) {
      const edit = {type: event.inputType, text: draft.value, start: draft.selectionStart, end: draft.selectionEnd};
      returnEdit = edit;
      // WebKit can split a multiline insertion into paragraph and text events.
      // Wait for the edit to finish, even if maxlength prevents insertion.
      requestAnimationFrame(() => {
        if (returnEdit !== edit) return;
        returnEdit = null;
        if (draft.value !== edit.text.slice(0, edit.start) + "\n" + edit.text.slice(edit.end)) return;
        draft.value = edit.text;
        draft.setSelectionRange(edit.start, edit.end);
        requestSend();
      });
      return;
    }
    if (!event.cancelable) return;
    event.preventDefault();
    requestSend();
  });
  form.addEventListener("submit", async event => {
    event.preventDefault();
    const text = draft.value;
    if (pending || (!text.trim() && draft.required)) return;
    pending = true;
    try {
      const submitted = await submit(text);
      if (submitted !== false && draft.value === text) {
        draft.value = "";
        draft.dispatchEvent(new Event("input"));
      }
    } catch (error) { reportError(error); }
    finally { pending = false; }
  });
}

// Hold File references locally per host/session/pane. Reading and transfer start
// only on explicit submission. No attachments in saved state or clipboard polling.
function setupAttachments(view, session) {
  const {draft, composer, pane} = view;
  const uploads = pref(session.key).uploads;
  if (uploads.get(pane.id)?.role !== pane.role) uploads.set(pane.id, {role: pane.role, files: [], busy: false});
  const upload = view.upload = uploads.get(pane.id);
  const picker = create("input");
  picker.type = "file";
  picker.multiple = true;
  picker.hidden = true;
  const add = button("Attach files", "attach", () => picker.click());
  const tray = create("div", "attachments");
  const list = create("div", "attachment-list");
  const submit = button("Send", null, () => composer.requestSubmit(), "button accent");
  tray.append(list, submit);
  composer.prepend(picker, tray, add);
  let shown;
  view.renderUploads = (conversation = display.mode === "conversation") => {
    const attached = upload.files.length > 0;
    tray.hidden = !attached || !conversation;
    add.hidden = !conversation;
    add.disabled = submit.disabled = draft.disabled || upload.busy;
    draft.required = !attached || !conversation;
    draft.readOnly = upload.busy;
    if (shown === upload.files && submit.textContent === (upload.busy ? "Sending…" : "Send")) return;
    shown = upload.files;
    submit.textContent = upload.busy ? "Sending…" : "Send";
    list.replaceChildren(...shown.map(file => {
      const chip = create("span", "attachment");
      const name = create("span", "", file.name);
      name.title = file.name;
      const remove = button("Remove " + file.name, "close", () => {
        upload.files = upload.files.filter(item => item !== file);
        view.renderUploads();
      });
      remove.disabled = upload.busy;
      chip.append(name, remove);
      return chip;
    }));
  };
  function stage(files) {
    if (upload.busy || draft.disabled || add.hidden || !files.length) return;
    const next = upload.files.concat(Array.from(files));
    if (next.length > 8 || next.reduce((size, file) => size + file.size, 0) > 16 * 1024 * 1024) {
      return notice("Attach up to 8 files totaling 16 MiB per message.");
    }
    if (next.some(file => !file.size)) return notice("Choose nonempty files, not folders.");
    upload.files = next;
    view.renderUploads();
    draft.focus({preventScroll: true});
  }
  picker.addEventListener("change", () => {
    stage(picker.files);
    picker.value = "";
  });
  draft.addEventListener("paste", event => {
    if (!event.clipboardData?.files.length) return;
    event.preventDefault();
    stage(event.clipboardData.files);
  });
  composer.addEventListener("dragover", event => {
    if (event.dataTransfer.types.includes("Files")) event.preventDefault();
  });
  composer.addEventListener("drop", event => {
    if (!event.dataTransfer.files.length) return;
    event.preventDefault();
    stage(event.dataTransfer.files);
  });
  view.renderUploads();
}

async function submitAttachments(view, session, text) {
  const {upload, pane} = view;
  upload.busy = true;
  view.renderUploads();
  try {
    const files = await Promise.all(upload.files.map(file => new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve({name: file.name, data: reader.result.slice(reader.result.indexOf(",") + 1)});
      reader.onerror = reader.onabort = () => reject(Error("Unable to read " + file.name + ". Reattach it and retry."));
      reader.readAsDataURL(file);
    })));
    if (selected !== session || !view.composer.isConnected || view.draft.disabled || view.composer.hidden ||
        display.mode !== "conversation") throw Error("Pane changed. Attachments were not sent.");
    const result = await send(pane.id, {text, files, role: pane.role}, session);
    if (!result?.ok) throw Error("Upload not acknowledged. Check the conversation before retrying.");
    upload.files = [];
    // A session switch can save this draft while the relay is accepting it.
    const saved = pref(session.key).paneState.get(pane.id);
    if (saved?.draft === text) saved.draft = "";
    const current = paneNodes.get(pane.id);
    if (current !== view && current?.upload === upload && current.draft.value === text) current.draft.value = "";
  } finally {
    upload.busy = false;
    view.renderUploads();
  }
}

async function stopPane(pane, role, session) {
  try {
    await send(pane, { interrupt: true }, session);
  } catch (error) {
    if (!(error.message ?? String(error)).includes("Unsupported terminal input")) throw error;
    await send(pane, { key: agent(role)[1] === "agent" ? "Escape" : "C-c" }, session);
  }
  notice("Interrupt sent to " + agent(role)[0] + ".");
}

function taskPrompt(session) {
  if (session === selected && teamSave !== session && metadata?.taskPane && !isFrozen(metadata.taskPane) &&
      !el("connection").classList.contains("warning")) {
    showInput(metadata.taskPane.id, "", metadata.taskPane.role);
  }
}

function makeDashboard(session) {
  const root = create("section", "dashboard");
  root.setAttribute("aria-label", "Mercury Status");
  root.hidden = true;
  const task = create("p", "dashboard-task", "Loading task…");
  const newTask = button("New request", "plus", () => taskPrompt(session), "button");
  const taskRow = create("div", "dashboard-task-row");
  const taskLabel = create("div");
  taskLabel.append(create("strong", "", "Task"), task);
  taskRow.append(taskLabel, newTask);
  const teamSummary = create("p", "dashboard-team");
  const teamControls = create("div", "dashboard-team-controls");
  const fields = {};
  const message = create("p", "dashboard-message");
  message.setAttribute("role", "status");
  const details = create("dl", "dashboard-details");
  root.append(taskRow, teamSummary, teamControls, message, details);
  const dashboard = { root, task, newTask, teamSummary, teamControls, fields, message, details, nextRead: 0 };

  for (const [operation, label] of [["mode", "Work mode"], ["lead", "Lead agent"]]) {
    const field = create("div", "dashboard-field");
    const title = create("label", "", label);
    const select = create("select");
    select.id = "dashboard-" + operation;
    title.htmlFor = select.id;
    const save = async () => {
      if (select.disabled || dashboard.saving || session !== selected) return;
      const revision = dashboard.team.revision;
      const value = select.value;
      const previous = teamSelection(dashboard.team, operation);
      if (!value || value === previous) return;
      dashboard.saving = true;
      teamSave = session;
      dashboard.newTask.disabled = el("new-request").disabled = true;
      dashboard.message.textContent = "Applying…";
      updateDashboardControls(dashboard);
      try {
        const team = await invoke("dashboard", {
          host: session.host, session: session.id, input: { operation, value, revision },
        });
        updateDashboardTeam(dashboard, team, dashboard.roles);
        if (session === selected) savedTeam = { session, team };
        dashboard.message.textContent = dashboard.coordinatorPaused
          ? "Saved. Automatic handoffs are paused on the host." : "Applied.";
      } catch (error) {
        select.value = teamSelection(dashboard.team, operation);
        dashboard.message.textContent = error.message ?? String(error);
      } finally {
        dashboard.nextRead = 0;
        dashboard.saving = false;
        if (teamSave === session) teamSave = undefined;
        updateDashboardControls(dashboard);
        if (session === selected) refresh();
      }
    };
    field.append(title, select);
    teamControls.append(field);
    fields[operation] = select;
    select.addEventListener("change", save);
  }
  return dashboard;
}

function teamSelection(team, operation) {
  return operation === "mode" ? (team.workMode === "single" ? team.taskAgent || "" : "dual") : team.lead || "";
}

function updateDashboardControls(dashboard) {
  const { fields, team, ready, saving, root, roles } = dashboard;
  const canEdit = ready && Number.isInteger(team?.revision) && roles?.length &&
    ["formed", "unassigned"].includes(team.phase) && root.getAttribute("aria-disabled") !== "true";
  fields.mode.disabled = !canEdit || !!saving;
  fields.lead.disabled = !canEdit || !!saving || team.workMode !== "dual";
}

function updateDashboardTeam(dashboard, team, roles) {
  if (!team || (Number.isInteger(dashboard.team?.revision) &&
      (!Number.isInteger(team.revision) || dashboard.team.revision > team.revision))) return;
  const signature = JSON.stringify([team, roles]);
  if (dashboard.signature !== signature) {
    const { fields } = dashboard;
    dashboard.signature = signature;
    dashboard.team = team;
    dashboard.roles = roles;
    fields.mode.replaceChildren(new Option("Both agents", "dual"),
      ...roles.map(role => new Option("Only " + agent(role)[0], role)));
    fields.mode.options[0].disabled = roles.length < 2;
    fields.mode.value = teamSelection(team, "mode");
    fields.lead.replaceChildren(new Option("Choose an agent", ""),
      ...roles.map(role => new Option(agent(role)[0], role)));
    fields.lead.options[0].disabled = true;
    fields.lead.value = teamSelection(team, "lead");
    dashboard.teamSummary.textContent = team.workMode === "single"
      ? (team.taskAgent ? agent(team.taskAgent)[0] + " is working solo" : "Single-agent mode")
      : (team.lead ? agent(team.lead)[0] + " leads" + (team.reviewer ? " · " + agent(team.reviewer)[0] + " reviews" : "")
        : "Lead and reviewer unassigned");
  }
  updateDashboardControls(dashboard);
}

async function readDashboard(dashboard, session) {
  if (dashboard.reading || Date.now() < dashboard.nextRead) return;
  dashboard.reading = true;
  try {
    const state = await invoke("dashboard", { host: session.host, session: session.id });
    if (selected !== session) return;
    dashboard.ready = true;
    dashboard.coordinatorPaused = state.coordinator?.label === "PAUSED";
    updateDashboardTeam(dashboard, state.team, dashboard.roles);
    dashboard.task.textContent = state.task || "No task recorded";
    const entries = [
      ["Stage", state.stage], ["Next", state.next], ["Repository", state.repo],
      ["Git", state.git], ["Coordinator", state.coordinator], ["Handoff", state.delivery],
      ["Checks", state.checks], ["Review", state.review], ["Attention", state.attention],
      ...Object.entries(state.agents || {}).map(([role, signal]) => [agent(role)[0], signal]),
    ];
    const signature = JSON.stringify(entries);
    if (signature !== dashboard.detailSignature) {
      dashboard.detailSignature = signature;
      dashboard.details.replaceChildren(...entries.filter(([, value]) => value).map(([label, value]) => {
        const row = create("div");
        const detail = typeof value === "string" ? value : value.label;
        const description = create("dd", "", detail);
        if (typeof value === "object" && value.detail) description.title = value.detail;
        row.append(create("dt", "", label), description);
        return row;
      }));
    }
    if (dashboard.readError && dashboard.message.textContent === dashboard.readError) dashboard.message.textContent = "";
    dashboard.readError = "";
  } catch (error) {
    if (selected !== session) return;
    dashboard.ready = false;
    dashboard.readError = error.message ?? String(error);
    dashboard.message.textContent = dashboard.readError;
  } finally {
    dashboard.nextRead = Date.now() + 2200;
    dashboard.reading = false;
    updateDashboardControls(dashboard);
  }
}

// A CLI chooser only exists in the live viewport. Ignore stale menus in
// scrollback and require navigation instructions at the end of the screen.
function chooserText(output, height) {
  const rows = terminalRuns(output.slice(-Math.min(height || 40, 160)))
    .map(runs => runs.map(run => run.text).join("").trimEnd());
  while (rows.length && !rows.at(-1).trim()) rows.pop();
  const footer = rows.slice(-3).join(" ").toLowerCase().trim();
  if (!/\benter to (?:save|confirm|select|submit|continue|accept|apply|choose)\b/.test(footer) ||
      !/(?:esc(?:ape)? to (?:cancel|go back|exit|dismiss)|[↑↓] to (?:navigate|select|move)|enter to continue)[^.!?\n]{0,60}$/.test(footer) ||
      rows.slice(-2).some(row => /^\s*[❯›]\s*$/.test(row))) return "";
  let start = rows.length - 2;
  for (; start > 0; start--) {
    if (/^\s*(?:select (?:a )?model\b|ask\s*·)/i.test(rows[start])) break;
    if (/^\s*[▔─━═]{4,}$/.test(rows[start])) { start++; break; }
  }
  return rows.slice(start).join("\n").trim();
}

function makeChooser(view, session, label) {
  const box = create("section", "chooser");
  box.hidden = true;
  const body = create("div", "chooser-body");
  body.tabIndex = 0;
  body.setAttribute("aria-label", label + " interactive prompt");
  const keys = create("div", "keys chooser-keys");
  const sendKey = input => {
    if (box.hidden || view.screen.getAttribute("aria-disabled") === "true") return;
    body.focus({preventScroll: true});
    send(view.pane.id, input, session).catch(notice);
  };
  for (const [mark, key] of [["↑","Up"], ["↓","Down"], ["←","Left"], ["→","Right"],
    ["Enter","Enter"], ["Esc","Escape"], ["Tab","Tab"], ["Space","Space"]]) {
    const control = button(mark, null, () => sendKey({key}), "");
    control.title = key;
    keys.append(control);
  }
  const once = button("Session only", null, () => sendKey({text: "s"}), "");
  keys.append(once);
  body.addEventListener("keydown", event => {
    if (event.metaKey || event.altKey || event.ctrlKey || event.isComposing) return;
    const key = {ArrowUp: "Up", ArrowDown: "Down", ArrowLeft: "Left", ArrowRight: "Right",
      Enter: "Enter", Escape: "Escape", Backspace: "BSpace", Tab: event.shiftKey ? "BTab" : "Tab"}[event.key];
    if (!key && event.key.length !== 1) return;
    event.preventDefault();
    if (event.repeat && (key === "Enter" || key === "Escape")) return;
    sendKey(key ? {key} : {text: event.key});
  });
  box.append(body, keys);
  view.screen.before(box);
  return {box, body, keys, once, inline: false};
}

function updateChooser(view, text) {
  const menu = view.chooser;
  if (!menu || menu.text === text) return;
  if (!chatResized(view)) rememberReadingPosition(view);
  const wasAsking = menu.ask;
  const following = !selectedText(view.transcript) && atLatest(view.transcript);
  menu.text = text;
  menu.ask = view.pane.role === "claude-code" && /^ask\s*·/i.test(text);
  menu.location = null;
  if (!text) {
    const restore = menu.box.contains(document.activeElement);
    menu.box.hidden = true;
    updatePaneMode(view);
    if (restore) (view.screen.hidden ? view.draft : view.screen).focus({preventScroll: true});
    return;
  }
  const focus = menu.box.hidden && (view.panel.contains(document.activeElement) ||
    (document.activeElement === document.body && view.pane.id === activePane));
  menu.box.hidden = false;
  updatePaneMode(view);
  menu.once.hidden = !/s to use this session only/i.test(text);
  const rows = text.split("\n").map(line => create("div", /^\s*[❯›]/.test(line) ? "chosen" : "", line));
  menu.body.replaceChildren(...rows);
  if (menu.inline) menu.location = questionLocation(menu.body);
  if (focus && (!menu.inline || following)) menu.body.focus({preventScroll: true});
  const chosen = menu.body.querySelector(".chosen");
  if (menu.inline) {
    if (!following && !wasAsking) view.unread = "ask";
    if (following) {
      const chat = view.transcript;
      chat.scrollTop = chat.scrollHeight;
      // A long set of options can push the question above a phone viewport.
      if (menu.location.line.getBoundingClientRect().top < chat.getBoundingClientRect().top) {
        jumpToQuestion(chat, menu.location);
      }
    }
    updateJump(view);
  } else if (chosen) chosen.scrollIntoView({block: "nearest"});
}

function makePane(pane) {
  const [label, icon] = agent(pane.role);
  const session = selected;
  const mobile = ios();
  const dashboard = pane.role === "mercury-panel";
  const dashboardView = dashboard ? makeDashboard(session) : undefined;
  const readOnly = mobile || (spatial() && icon !== "agent" && pane.role !== "terminal");
  const panel = create("section", "pane");
  panel.dataset.pane = pane.id;
  panel.dataset.role = pane.role;
  const header = create("header", "pane-head");
  const name = create("div", "pane-name");
  name.append(symbol(icon), create("strong", "", label));
  if (spatial() && detachedPanel) {
    name.append(create("span", "pane-context", shortHost(session.host) + " / " + session.name));
  }
  const status = create("div", "status");
  status.append(create("i"), create("span"));
  const screen = create("pre", "terminal");
  screen.tabIndex = 0;
  screen.setAttribute("aria-label", label + " terminal");
  screen.addEventListener("keydown", event => {
    if (event.target.closest("a.output-link")) return;
    if (readOnly || screen.getAttribute("aria-disabled") === "true" ||
        event.isComposing || event.keyCode === 229 || (event.altKey && !event.ctrlKey)) return;
    if (event.metaKey) {
      if (!event.ctrlKey && !event.shiftKey && event.key.toLowerCase() === "v") {
        event.preventDefault();
        invoke("pasteText").then(text => {
          if (text) return send(pane.id, { text, paste: true }, session, view);
        }).catch(notice);
      }
      return;
    }
    if (event.key === "Escape" && event.shiftKey) { screen.blur(); return; }
    if (event.key === "Enter" && event.shiftKey) {
      event.preventDefault();
      showInput(pane.id, "\n");
      return;
    }
    if (event.ctrlKey && event.key === "c" && window.getSelection()?.toString()) return;
    const keys = { Escape: "Escape", Enter: "Enter", Tab: event.shiftKey ? "BTab" : "Tab",
      Backspace: "BSpace", Delete: "DC", ArrowUp: "Up", ArrowDown: "Down",
      ArrowLeft: "Left", ArrowRight: "Right", Home: "Home", End: "End",
      PageUp: "PPage", PageDown: "NPage" };
    let data;
    if (event.ctrlKey && /^[a-z]$/i.test(event.key)) data = { key: "C-" + event.key.toLowerCase() };
    else if (keys[event.key] || /^F([1-9]|1[0-2])$/.test(event.key)) data = { key: keys[event.key] || event.key };
    else if ([...event.key].length === 1) data = { text: event.key };
    if (!data) return;
    event.preventDefault();
    send(pane.id, data, session, view).catch(notice);
  });
  screen.addEventListener("paste", event => {
    if (readOnly || screen.getAttribute("aria-disabled") === "true") return;
    const text = event.clipboardData?.getData("text/plain");
    if (!text) return;
    event.preventDefault();
    send(pane.id, { text, paste: true }, session, view).catch(notice);
  });
  screen.addEventListener("copy", event => {
    const text = selectedText(screen);
    if (!text || !event.clipboardData) return;
    event.clipboardData.setData("text/plain", terminalCopyText(text));
    event.preventDefault();
  });
  const transcript = create("div", "transcript");
  transcript.hidden = true;
  transcript.setAttribute("aria-label", label + " conversation");
  transcript.tabIndex = 0;
  const conversationNotice = create("div", "conversation-notice");
  const conversationStatus = create("span");
  conversationNotice.append(conversationStatus,
    button("Open Terminal", null, () => setDisplay("mode", "terminal"), "button"));
  conversationNotice.hidden = true;
  const copyFeedback = create("span", "copy-feedback");
  copyFeedback.setAttribute("role", "status");
  const copyArea = create("span", "copy-area");
  let pointerSelection = "", copyTimer;
  const copy = button("Copy output", "copy", async event => {
    const output = dashboardView && !dashboardView.root.hidden ? dashboardView.root : transcript.hidden ? screen : transcript;
    const selection = (event.detail > 0 && pointerSelection) || selectedText(output);
    pointerSelection = "";
    const text = output === screen ? terminalCopyText(selection || screen.textContent) : selection || output.innerText;
    clearTimeout(copyTimer);
    copy.replaceChildren(symbol("copy"));
    copyFeedback.textContent = "";
    if (!selection && !text.trim()) {
      notice("There is no output to copy from " + label + ".");
      return;
    }
    try {
      await invoke("copyText", { text });
      copy.replaceChildren(symbol("check"));
      copyFeedback.textContent = "Copied";
      copyTimer = setTimeout(() => {
        copy.replaceChildren(symbol("copy"));
        copyFeedback.textContent = "";
      }, 2000);
    } catch (error) { notice(error); }
  });
  copy.title = "Copy selected text or all pane output";
  copy.addEventListener("pointerdown", event => {
    const output = dashboardView && !dashboardView.root.hidden ? dashboardView.root : transcript.hidden ? screen : transcript;
    pointerSelection = selectedText(output);
    if (pointerSelection) event.preventDefault();
  });
  copyArea.append(copy, copyFeedback);
  const composer = create("form", "composer");
  composer.hidden = true;
  const draft = create("textarea");
  draft.setAttribute("aria-label", "Message " + label);
  draft.placeholder = "Message " + label;
  draft.rows = 3;
  draft.maxLength = 8192;
  draft.required = true;
  draft.addEventListener("input", () => {
    followConversation(view);
    syncDetachedState(view);
  });
  bindPrompt(composer, draft, async text => {
    if (draft.disabled || selected !== session || !composer.isConnected || composer.hidden ||
        (singlePane() && activePane !== pane.id)) return false;
    followConversation(view);
    if (view.upload?.files.length) {
      if (display.mode !== "conversation" || view.upload.busy) return false;
      await submitAttachments(view, session, text);
    } else await send(pane.id, { text, paste: true, enter: true }, session);
    if (mobile && draft.value === text && document.activeElement === draft) draft.blur();
  }, notice);
  const stop = button("Stop", null, () => stopPane(pane.id, pane.role, session).catch(notice), "button stop-button");
  composer.append(draft, stop);
  const keys = create("div", dashboard ? "keys status-controls" : "keys");
  const older = button("Older", null, () => view.scrollHistory?.(-1), "");
  const newer = button("Newer", null, () => view.scrollHistory?.(1), "");
  older.title = "Show older output held by the terminal app";
  newer.title = "Show newer output held by the terminal app";
  older.hidden = newer.hidden = true;
  let newTask;
  if (dashboard) {
    keys.setAttribute("role", "group");
    keys.setAttribute("aria-label", "Status controls");
    const options = [
      ["↑", "Previous row", { key: "Up" }], ["↓", "Next row", { key: "Down" }],
      ["←", "Previous option", { key: "Left" }], ["→", "Next option", { key: "Right" }],
      ["Apply", "Apply option (Y)", { text: "y" }], ["Esc", "Leave selection (Escape)", { key: "Escape" }],
    ];
    for (const [text, label, input] of options) {
      const control = button(text, null, () => send(pane.id, input, session).catch(notice), "");
      control.title = label;
      control.setAttribute("aria-label", label);
      keys.append(control);
    }
    newTask = button("New request", null, () => taskPrompt(session), "new-task");
    keys.append(newTask);
  } else {
    keys.append(older, newer);
    keys.append(button("Stop", null, () => stopPane(pane.id, pane.role, session).catch(notice), "stop-button"));
    const controls = [["Esc", "Escape"], ["Tab", "Tab"], ["↑", "Up"], ["↓", "Down"], ["←", "Left"],
      ["→", "Right"], ["PgUp", "PPage"], ["PgDn", "NPage"], ["⌫", "BSpace"], ["Enter", "Enter"], ["Ctrl+C", "C-c"], ["Ctrl+D", "C-d"]];
    for (const [mark, key] of controls) keys.append(button(mark, null,
      () => send(pane.id, { key }, session).catch(notice), ""));
  }
  if ((mobile || ipad() || spatial()) && !dashboard) keys.replaceChildren(older, newer);
  header.append(name, status);
  if (mobile) {
    panel.append(header, screen, transcript);
    if (icon === "agent") panel.append(composer);
    if (dashboard || icon === "agent") panel.append(keys);
  } else if (ipad()) {
    header.append(copyArea);
    panel.append(header, screen, transcript);
    if (icon === "agent") panel.append(composer);
    if (dashboard || icon === "agent") panel.append(keys);
  } else if (spatial()) {
    if (!detachedPanel) {
      header.append(button("Open " + label + " in a window", "detach", () => openSpatialPane(pane, session).catch(notice)));
    } else {
      header.append(button("Display settings", "font", showFontDialog));
    }
    header.append(copyArea);
    panel.append(header, screen, transcript);
    if (!readOnly) panel.append(composer);
    if (dashboard || icon === "agent") panel.append(keys);
  } else {
    if (detachedPanel) {
      const returnPane = hidden => view.upload?.files.length ? notice("Send or remove attachments before redocking.") :
        invoke("redockSelf", { state: { ...paneState(view), hidden } }).catch(notice);
      header.append(button("Hide " + label, "hide", () => returnPane(true)),
        button("Redock " + label, "dock", () => returnPane(false)),
        button("Display settings", "font", showFontDialog));
    } else {
      header.append(button("Hide " + label, "hide", () => setPaneHidden(pane, true)),
        button("Detach " + label + " to a new window", "detach", () => detachPane(pane)));
    }
    header.append(copyArea);
    panel.append(header, screen, transcript, keys, composer);
  }
  if (dashboardView) header.after(dashboardView.root);
  const usageButton = icon === "agent" ? button(label + " token usage", null, () => showUsage(view, session), "usage-bar") : undefined;
  const frozenNotice = usageButton ? create("div", "pane-frozen") : undefined;
  const resumeButton = frozenNotice ? button("Resume agent", null,
    () => changeCutoff("resume", {}, view, session), "button accent") : undefined;
  const cutoffError = frozenNotice ? create("div", "pane-frozen-error") : undefined;
  if (frozenNotice) {
    frozenNotice.hidden = true;
    const message = create("div", "pane-frozen-message");
    message.setAttribute("role", "status");
    message.append(create("strong", "", "FROZEN"), create("span"));
    const actions = create("div", "pane-frozen-actions");
    actions.append(resumeButton, button("Review cutoff", null, () => showUsage(view, session), "button"));
    cutoffError.setAttribute("role", "alert");
    cutoffError.hidden = true;
    frozenNotice.append(message, actions, cutoffError);
    header.append(usageButton);
    header.after(frozenNotice);
  }
  if (detachedPanel) {
    header.append(makeModeControls(true), button("Sync live", "refresh", syncLive));
  }
  transcript.before(conversationNotice);
  const view = { pane, panel, status, screen, keys, older, newer, transcript, composer, draft, stop, readOnly, newTask,
    dashboard: dashboardView, usageButton, frozenNotice, resumeButton, cutoffError,
    conversationNotice, conversationStatus, viewScroll: new Map() };
  if (usageButton) {
    setupAttachments(view, session);
    view.chooser = makeChooser(view, session, label);
    const jump = button("New messages", null, () => {
      if (view.jumpTarget) jumpToQuestion(transcript, view.jumpTarget);
      else transcript.scrollTop = transcript.scrollHeight;
      view.unread = false;
      updateJump(view);
    }, "conversation-jump");
    jump.hidden = true;
    jump.setAttribute("aria-live", "polite");
    const dock = create("div", "conversation-jump-dock");
    dock.append(jump);
    transcript.after(dock);
    view.jump = jump;
    transcript.addEventListener("scroll", () => {
      if (chatResized(view)) return; // WebKit can clamp scrollTop before ResizeObserver.
      rememberReadingPosition(view);
      updateJump(view);
    });
    // WebKit can deliver a queued scroll after rewrapping but before resize.
    // Compare against the previous bottom to distinguish that from scrolling up.
    let draftBottom = 0;
    const measureDraft = () => { draftBottom = draft.scrollHeight - draft.clientHeight; };
    draft.addEventListener("input", measureDraft);
    view.jumpResize = new ResizeObserver(entries => {
      if (entries.some(entry => entry.target === draft) && draft.clientHeight) {
        const following = draft.scrollTop >= draftBottom - 1 && draft.selectionStart === draft.value.length;
        measureDraft();
        if (following) draft.scrollTop = draftBottom;
      }
      restoreReadingPosition(view);
      updateJump(view);
    });
    view.jumpResize.observe(transcript);
    view.jumpResize.observe(draft);
  }
  paneNodes.set(pane.id, view);
  bindHostScroll(view, pane.id, session);
  return panel;
}

// Build this index only on a mode switch. A single terminal row may contain
// many ANSI spans, and the same words can wrap at different places in chat.
function readingIndex(container) {
  const walker = document.createTreeWalker(container, NodeFilter.SHOW_TEXT);
  const parts = [];
  let text = "", node;
  const skip = /[^\p{L}\p{N}]+/gu;
  while ((node = walker.nextNode())) {
    if (node.parentElement.closest(".message-head, button")) continue;
    const compact = node.data.replace(skip, "");
    if (!compact) continue;
    parts.push({ node, start: text.length });
    text += compact;
  }
  const range = document.createRange();
  function rect(index) {
    let lo = 0, hi = parts.length;
    while (lo + 1 < hi) {
      const mid = (lo + hi) >> 1;
      if (parts[mid].start <= index) lo = mid;
      else hi = mid;
    }
    const { node, start } = parts[lo];
    let offset = index - start;
    for (const gap of node.data.matchAll(skip)) {
      if (gap.index > offset) break;
      offset += gap[0].length;
    }
    range.setStart(node, offset);
    range.setEnd(node, offset + 1);
    return range.getBoundingClientRect();
  }
  return { text, rect };
}

function readingAnchor(view) {
  const source = view.transcript.hidden ? view.screen : view.transcript;
  const target = source === view.screen ? view.transcript : view.screen;
  if (!view.usageButton || !view.hasMessages || !source.clientHeight) return;
  const atEnd = source.scrollHeight - source.clientHeight - source.scrollTop <= 12;
  const agentScrolled = view.mouseScroll && /(?:jump|back) to bottom/i.test(view.screen.textContent);
  if (atEnd && !agentScrolled) return { bottom: true };

  const from = readingIndex(source), to = readingIndex(target);
  if (!from.text || !to.text) return;
  const top = source.getBoundingClientRect().top;
  const line = parseFloat(getComputedStyle(source).lineHeight) || 20;
  // Find the first legible line near the top, even in a long wrapped reply.
  let lo = 0, hi = from.text.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (from.rect(mid).bottom < top + line * .6) lo = mid + 1;
    else hi = mid;
  }
  // Seek a distinctive passage on either side of a tool log or status line.
  // Prefer the next passage when the preceding one is already off screen.
  for (const width of [24, 12]) {
    for (let distance = 0; distance < 4096; distance += width / 2) {
      for (const pos of distance ? [lo + distance, lo - distance] : [lo]) {
        if (pos < 0 || pos + width > from.text.length) continue;
        const snippet = from.text.slice(pos, pos + width);
        const match = to.text.indexOf(snippet);
        if (match < 0 || to.text.indexOf(snippet, match + 1) >= 0) continue;
        const offset = from.rect(pos).top - top;
        return { to, match, offset: offset >= -line && offset < source.clientHeight - line ? offset : 4 };
      }
    }
  }
}

function updatePaneMode(view, anchor) {
  const conversation = !!view.usageButton && display.mode === "conversation";
  const menu = view.chooser;
  // Keep an active Claude question and its existing keys after the conversation.
  // Other terminal menus still need the whole pane.
  const inline = conversation && !!menu?.ask;
  if (menu && menu.inline !== inline) {
    menu.inline = inline;
    if (inline) {
      view.transcript.append(menu.box);
      // Moving the chooser between modes collapses ranges in its former parent.
      menu.location = questionLocation(menu.body);
    } else {
      view.screen.before(menu.box);
      menu.location = null;
    }
  }
  if ((view.dashboard && !view.dashboard.root.hidden) || (menu && !menu.inline && !menu.box.hidden)) {
    view.transcript.hidden = view.screen.hidden = view.keys.hidden = view.composer.hidden =
      view.conversationNotice.hidden = true;
    if (view.jump) view.jump.hidden = true;
    return;
  }
  if (view.upload) view.renderUploads(conversation);
  const previous = view.transcript.hidden ? view.screen : view.transcript;
  const next = conversation ? view.transcript : view.screen;
  if (previous !== next && previous.isConnected) {
    view.viewScroll.set(previous, atLatest(previous) ? null : previous.scrollTop);
  }
  view.transcript.hidden = !conversation;
  view.conversationNotice.hidden = !conversation || inline || (view.hasMessages && !view.approval);
  view.conversationStatus.textContent = view.approval ? "Codex is waiting for approval." :
    "No conversation messages available.";
  const touchAgent = (ipad() || spatial()) && !!view.usageButton;
  view.composer.hidden = inline || (conversation && view.approval) ||
    (!singlePane() && !touchAgent && (!conversation || view.draft.disabled));
  view.screen.hidden = !!conversation;
  view.keys.hidden = !!conversation || ((ios() || ipad() || spatial()) && !view.mouseScroll && !view.dashboard);
  if (previous !== next && next.isConnected) {
    if (anchor?.to) {
      next.scrollTop += anchor.to.rect(anchor.match).top - next.getBoundingClientRect().top - anchor.offset;
    } else {
      next.scrollTop = anchor?.bottom ? next.scrollHeight : view.viewScroll.get(next) ?? next.scrollHeight;
    }
    if (conversation) rememberReadingPosition(view);
  }
  updateJump(view);
}

function renderWorkspace(snapshot, read) {
  if (savedTeam?.session === selected) {
    const team = savedTeam.team;
    if ((snapshot.team?.revision ?? -1) < team.revision) {
      snapshot = { ...snapshot, team, lead: team.lead, taskAgent: team.taskAgent };
    } else {
      savedTeam = undefined;
    }
  }
  const { lead } = snapshot;
  const panes = detachedPanel ? snapshot.panes.filter(pane => pane.id === detachedPanel.pane) : snapshot.panes;
  const taskRole = snapshot.taskAgent === undefined ? lead : snapshot.taskAgent;
  const taskPane = snapshot.panes.find(pane => pane.role === taskRole && !pane.dead && pane.status !== "Shell");
  metadata = { ...snapshot, panes, taskPane };
  showInterventions((snapshot.signals ?? []).filter(event => panes.some(pane => pane.role === event.role)));
  el("open-review").hidden = !!detachedPanel || !snapshot.projectPath;
  el("tablet-layout").hidden = !ipad();
  el("spatial-tools").hidden = !spatial() || !!detachedPanel || !panes.length;
  el("controls-open").hidden = !!controlLocation;
  el("review-show-last").hidden = !controlLocation;
  el("controls-stop").hidden = !controlLocation;
  el("new-request").disabled = teamSave === selected || !taskPane || isFrozen(taskPane);
  el("new-request").title = taskPane ? "New request for " + agent(taskPane.role)[0] :
    "Assign a lead or active agent first";
  el("controls-stop").disabled = !taskPane || isFrozen(taskPane);
  if (controlLocation) return;
  if (spatial() && !detachedPanel && autoLaunchImmersive && !attemptedImmersiveLaunch && panes.length >= 4) {
    attemptedImmersiveLaunch = true;
    enterImmersive(true).catch(error => {
      if (!document.documentElement.hasAttribute("data-immersive-active")) {
        notice(error);
      }
    });
  }
  const signature = JSON.stringify(panes.map(pane => [pane.id, pane.role, pane.top, pane.left]));
  if (signature !== layoutSignature) {
    layoutSignature = signature;
    arrangePanes();
  }
  showActivePane();
  const agentCount = panes.filter(pane => ["symi", "codex", "claude-code"].includes(pane.role) &&
    pane.status === "Running").length;
  el("agents").replaceChildren(symbol("agent"), document.createTextNode(agentCount + " running"));
  const solo = snapshot.team?.workMode === "single";
  const assigned = solo ? taskRole : lead;
  el("lead").replaceChildren(...(assigned ? [symbol("lead"),
    document.createTextNode(agent(assigned)[0] + (solo ? " solo" : " lead"))] : []));
  for (const pane of panes) {
    const view = paneNodes.get(pane.id);
    view.status.className = "status " + pane.status.toLowerCase();
    view.mouseScroll = pane.mouseScroll;
    view.older.hidden = view.newer.hidden = !pane.mouseScroll;
    view.screen.toggleAttribute("data-fullscreen", !!pane.mouseScroll);
    view.status.title = pane.command || pane.status;
    view.status.lastElementChild.textContent = pane.status;
    const frozen = isFrozen(pane);
    if (view.usageButton) {
      view.cutoff = pane.cutoffLimits ? { limits: pane.cutoffLimits, reason: frozen ? pane.cutoffReason : null,
        pauseError: pane.cutoffPauseError === true,
        meters: pane.usageMeters ?? view.cutoff?.meters, dead: pane.dead, budgetStart: pane.cutoffBudgetStart,
        willRenew: pane.cutoffWillRenew ?? view.cutoff?.willRenew } : null;
      if (pane.usage || typeof pane.screen === "string") view.usage = pane.usage;
      view.usageWindowSeconds = pane.usageWindowSeconds;
      view.frozenNotice.hidden = !frozen;
      if (frozen) {
        view.frozenNotice.querySelector(".pane-frozen-message strong").textContent =
          pane.cutoffPauseError ? "INPUT LOCKED" : "FROZEN";
        const detail = view.frozenNotice.querySelector(".pane-frozen-message span");
        const reason = pane.cutoffPauseError ? "The host could not suspend all processes. Check the relay." :
          cutoffDescription(pane.cutoffReason, view.cutoff?.limits, pane.usageWindowSeconds === 21600);
        if (detail.textContent !== reason) detail.textContent = reason;
        updateResumeButton(view);
      } else {
        view.cutoffError.hidden = true;
      }
      renderUsage(view);
    }
    view.screen.setAttribute("aria-disabled", String(pane.dead || frozen));
    if (view.dashboard) {
      const dashboard = view.dashboard;
      dashboard.root.hidden = !snapshot.dashboard;
      dashboard.root.setAttribute("aria-disabled", String(pane.dead));
      dashboard.newTask.disabled = pane.dead || !taskPane || isFrozen(taskPane) || !!dashboard.saving ||
        dashboard.team?.revision > snapshot.team?.revision;
      if (snapshot.dashboard) {
        const roles = snapshot.panes.filter(item => !item.dead && agent(item.role)[1] === "agent")
          .map(item => item.role);
        updateDashboardTeam(dashboard, snapshot.team, roles);
        updatePaneMode(view);
        if (!pane.dead && dashboard.root.isConnected) readDashboard(dashboard, selected);
        continue;
      }
    }
    view.draft.disabled = pane.dead || frozen || (ios() && pane.status !== "Running");
    view.stop.disabled = view.draft.disabled;
    for (const control of view.keys.children) control.disabled = pane.dead || frozen;
    if (view.chooser) for (const control of view.chooser.keys.children) control.disabled = pane.dead || frozen;
    if (view.newTask) {
      view.newTask.disabled = pane.dead || !taskPane || isFrozen(taskPane);
      view.newTask.title = taskPane ? "New request for " + agent(taskPane.role)[0] : "Assign a lead or active agent first";
    }
    if ((singlePane() && pane.id !== activePane) || typeof pane.screen !== "string") continue;
    const history = usesScrollback(pane);
    const lines = pane.screen.replace(/\n$/, "").split("\n");
    const output = pane.reflow || history ? lines : lines.slice(-pane.height);
    // The relay can omit messages when its only row was a temporary question.
    view.messages = pane.messages ?? view.messages?.filter(row => row.id !== "claude-current-question") ?? [];
    view.hasMessages = view.messages.length > 0;
    if (pane.role === "codex") {
      const screenText = pane.screen.replace(/\x1b\[[0-?]*[ -/]*[@-~]/g, "");
      view.approval = screenText.includes("Yes, proceed (y)") && screenText.includes("confirm or esc to cancel");
    }
    updatePaneMode(view);
    if (!view.fastEcho || !view.echoes || liveSync) renderTerminal(view, pane, output, read);
    if (view.hasMessages || view.messageEntries?.size) {
      const messages = view.chooser?.ask ? view.messages.filter(row => row.id !== "claude-current-question") : view.messages;
      renderConversation(view, messages, output);
    }
  }
}

function renderTerminal(view, pane, output, read) {
  if (read < (view.terminalRead ?? 0)) return;
  view.terminalRead = read;
  if (view.chooser) updateChooser(view, chooserText(output, pane.height));
  const messages = view.messages ?? [];
  const cursorRow = view.readOnly ? undefined : pane.reflow ? pane.cursor?.row : output.length - pane.height + pane.y;
  const cursorColumn = pane.reflow ? pane.cursor?.column : pane.x;
  const signature = JSON.stringify([output, cursorColumn, cursorRow, messages.map(message => message.text)]);
  if (signature === view.signature || selectedText(view.screen)) return;
  view.signature = signature;
  const content = create("span", "terminal-content");
  content.append(terminalText(output, cursorRow, cursorColumn, messages, pane.cursor?.row ?? cursorRow));
  replaceOutput(view.screen, content);
}

function atLatest(transcript) {
  return transcript.scrollHeight - transcript.scrollTop - transcript.clientHeight <= 12;
}

function followConversation(view) {
  const chat = view.transcript;
  if (chat.hidden || !chat.clientHeight) return;
  chat.scrollTop = chat.scrollHeight;
  rememberReadingPosition(view);
  updateJump(view);
}

function chatResized({transcript, reading}) {
  return reading && (reading.width !== transcript.clientWidth || reading.height !== transcript.clientHeight);
}

// Keep one visible character per pane. Pixel scroll offsets are invalid after
// rotation because every earlier message can wrap to a different line count.
function rememberReadingPosition(view) {
  const chat = view.transcript;
  if (!chat.clientHeight) return;
  const reading = {width: chat.clientWidth, height: chat.clientHeight, bottom: atLatest(chat)};
  view.reading = reading;
  if (reading.bottom) return;
  const rect = chat.getBoundingClientRect();
  const x = rect.left + rect.width / 2, y = rect.top + Math.min(24, rect.height / 2);
  const caret = document.caretRangeFromPoint?.(x, y);
  const point = caret && chat.contains(caret.startContainer) ? caret :
    document.elementFromPoint(x, y)?.closest("article");
  if (point && chat.contains(point.startContainer ?? point)) {
    reading.point = point;
    reading.offset = point.getBoundingClientRect().top - rect.top;
  }
}

function restoreReadingPosition(view) {
  const {transcript: chat, reading} = view;
  if (!chat.clientHeight || !chatResized(view)) return;
  if (reading.bottom) chat.scrollTop = chat.scrollHeight;
  else if (reading.point && chat.contains(reading.point.startContainer ?? reading.point)) {
    chat.scrollTop += reading.point.getBoundingClientRect().top - chat.getBoundingClientRect().top - reading.offset;
  }
  rememberReadingPosition(view);
}

// Match the latest conversational turn, ignoring peer traffic. Recognize a
// question mark at a word boundary, including trailing Markdown emphasis.
const questionMark = /[?？][*_~]*(?:\s|$)/u;

// Locate the last question once per changed reply. Only measure its range
// while scrolling, even in a long wrapped message or after a peer handoff.
function questionLocation(article) {
  const walker = document.createTreeWalker(article, NodeFilter.SHOW_TEXT);
  let target = article, line;
  const marks = new RegExp(questionMark.source, "gu");
  for (let text = walker.nextNode(); text; text = walker.nextNode()) {
    if (text.parentElement.closest("header, button, code, pre")) continue;
    for (const match of text.data.matchAll(marks)) {
      target = text.parentElement.closest("p, li, h1, h2, h3, h4, h5, h6, td, th, blockquote") ?? article;
      line = document.createRange();
      line.setStart(text, match.index);
      line.setEnd(text, match.index + 1);
    }
  }
  return {target, line: line ?? target};
}

function jumpToQuestion(transcript, {target, line}) {
  const top = line.getBoundingClientRect().top;
  transcript.scrollTop += top - transcript.getBoundingClientRect().top - Math.round(transcript.clientHeight * 0.28);
  target.animate([{backgroundColor: "rgba(244, 177, 65, .36)"}, {backgroundColor: "transparent"}], 2200);
}

function updateJump(view) {
  if (!view.jump) return;
  const {jump, transcript} = view;
  const visible = !transcript.hidden && transcript.clientHeight > 0;
  const latest = visible && atLatest(transcript);
  if (latest) view.unread = false;
  const location = view.unread === "ask" && view.chooser?.inline ? view.chooser.location :
    view.unread === "question" ? view.question : null;
  view.jumpTarget = visible && !latest && location &&
    location.line.getBoundingClientRect().bottom > transcript.getBoundingClientRect().bottom ? location : null;
  jump.hidden = !visible || latest || !view.unread;
  const title = view.jumpTarget ? "Question waiting" : "New messages";
  if (jump.title !== title) {
    jump.title = jump.textContent = title;
    jump.setAttribute("aria-label", title);
    jump.classList.toggle("question", !!view.jumpTarget);
  }
}

function renderConversation(view, messages, output) {
  restoreReadingPosition(view);
  const colors = messageColors(view, messages, output);
  const signature = JSON.stringify([messages, [...colors]]);
  const transcript = view.transcript;
  const selection = selectedText(transcript) ? getSelection().getRangeAt(0) : null;
  if (signature === view.messageSignature && (!view.deferredStyle || selection)) return;
  view.messageSignature = signature;
  view.deferredStyle = false;

  const previous = view.messageEntries ?? new Map();
  const scroll = transcript.scrollTop;
  const following = !selection && atLatest(transcript);
  const tail = messages.at(-1);
  const arrived = view.tail && tail && (view.tail.text !== tail.text || view.tail.at !== tail.at) &&
    previous.get(tail.id)?.text !== tail.text;
  view.tail = tail;
  const viewportTop = transcript.getBoundingClientRect().top;
  const keys = new Set(messages.map((message, index) => message.id ?? index));
  const anchor = following ? undefined : [...previous].find(([key, entry]) =>
    keys.has(key) && entry.node.getBoundingClientRect().bottom > viewportTop);
  const anchorTop = anchor?.[1].node.getBoundingClientRect().top;

  for (const [key, entry] of previous) {
    if (!keys.has(key)) entry.node.remove();
  }
  let sibling = transcript.firstElementChild;
  const entries = new Map();
  for (const [index, message] of messages.entries()) {
    const key = message.id ?? index;
    const runs = message.direction === "prompt" ? null : message.text.split("\n").map(line => colors.get(line.trim()));
    const entrySignature = JSON.stringify([message, runs]);
    const saved = previous.get(key);
    const node = saved?.node ?? create("article");
    if (saved?.text === message.text && node === sibling && selection?.intersectsNode(node) && saved.signature !== entrySignature) {
      // Defer style changes only for the selected bubble. Keep appending new replies.
      view.deferredStyle = true;
      entries.set(key, saved);
      sibling = sibling.nextElementSibling;
      continue;
    }
    if (saved?.signature !== entrySignature) {
      updateMessageEntry(node, message, view.pane.role, colors);
    }
    if (node === sibling) sibling = sibling.nextElementSibling;
    else transcript.insertBefore(node, sibling);
    entries.set(key, { signature: entrySignature, node, text: message.text });
  }
  view.messageEntries = entries;
  const index = messages.findLastIndex(message => message.direction !== "peer");
  const turn = messages[index];
  view.question = turn?.direction === "reply" && (turn.id === "claude-current-question" || questionMark.test(turn.text))
    ? questionLocation(transcript.children[index]) : null;
  if (following || (!tail && !view.chooser?.inline)) view.unread = false;
  else if (arrived && view.unread !== "ask") {
    const newQuestion = view.question && (view.unread === "question" || previous.get(turn.id)?.text !== turn.text);
    view.unread = newQuestion ? "question" : "message";
  }

  if (following) transcript.scrollTop = transcript.scrollHeight;
  else if (anchor) {
    const delta = entries.get(anchor[0]).node.getBoundingClientRect().top - anchorTop;
    if (delta) transcript.scrollTop += delta;
  } else if (transcript.scrollTop !== scroll) transcript.scrollTop = scroll;
  rememberReadingPosition(view);
  updateJump(view);
}

function updateMessageEntry(entry, message, role, colors) {
  const { lead, reviewer } = message;
  const isPrompt = message.direction === "prompt";
  const peer = message.direction === "peer";
  entry.className = "message " + (isPrompt ? "prompt" : peer ? "peer" : "reply");
  const header = create("header", "message-head");
  if (peer) {
    const route = create("span", "message-route");
    const direction = create("span", "", "→");
    direction.setAttribute("aria-label", "to");
    route.append(messageAgent(message.from, lead, reviewer), direction, messageAgent(message.to, lead, reviewer));
    header.append(route);
  } else {
    header.append(isPrompt ? create("strong", "", message.operator ? "You" : "Input") :
      messageAgent(role, lead, reviewer));
  }
  header.append(messageTime(message.at), messageCopyButton("Copy message", message.text));
  const body = messageBody(message.text, colors, !isPrompt);
  linkConversationAssets(body);
  entry.replaceChildren(header, body);
}

function plainMessageText(text) {
  return terminalRuns(text.split("\n")).map(runs => runs.map(run => run.text).join("")).join("\n");
}

function messageCopyButton(label, text) {
  let timer;
  const copy = button(label, "copy", async () => {
    try {
      await invoke("copyText", { text: plainMessageText(text) });
      copy.replaceChildren(symbol("check"));
      copy.title = "Copied";
      clearTimeout(timer);
      timer = setTimeout(() => {
        copy.replaceChildren(symbol("copy"));
        copy.title = label;
      }, 2000);
    } catch (error) { notice(error); }
  }, "icon-button message-copy");
  return copy;
}

// Only use Marked's lexer. Agent text, including raw HTML and image tags,
// never enters an HTML parser or triggers a request to an external resource.
function messageBody(text, colors, formatted) {
  const plain = () => {
    const paragraph = create("p");
    // The terminal paints its input row. A sent bubble uses the app's own
    // styling even when a reply or terminal row contains identical words.
    if (formatted) paragraph.append(renderMessage(text, colors));
    else {
      paragraph.textContent = plainMessageText(text);
      linkWebAddresses(paragraph);
    }
    return paragraph;
  };
  if (!formatted || !window.marked) return plain();
  try {
    const tokens = window.marked.lexer(text, { gfm: true });
    return messageTokens(tokens, colors);
  } catch {
    return plain();
  }
}

function messageTokens(tokens, colors, inLink = false) {
  const fragment = document.createDocumentFragment();
  for (const token of tokens) {
    let node;
    switch (token.type) {
      case "space": continue;
      case "hr": case "br": node = create(token.type); break;
      case "paragraph": node = create("p"); break;
      case "heading": node = create("h" + token.depth); break;
      case "strong": case "em": case "del": case "blockquote":
        node = create(token.type);
        break;
      case "codespan":
        node = create("code", "", token.text);
        break;
      case "code": {
        node = create("div", "message-code");
        const pre = create("pre");
        pre.append(renderMessage(token.text, colors));
        node.append(pre, messageCopyButton("Copy code", token.text));
        break;
      }
      case "list":
        node = create(token.ordered ? "ol" : "ul");
        if (token.ordered) node.start = token.start;
        node.append(messageTokens(token.items, colors));
        break;
      case "list_item":
        node = create("li");
        if (token.task) node.append(token.checked ? "☑ " : "☐ ");
        break;
      case "table": {
        node = create("div", "message-table");
        const table = create("table");
        const head = table.createTHead(), body = table.createTBody();
        for (const row of [token.header, ...token.rows]) {
          const header = row === token.header;
          const tr = (header ? head : body).insertRow();
          for (const cell of row) {
            const td = create(header ? "th" : "td");
            if (header) td.scope = "col";
            if (cell.align) td.style.textAlign = cell.align;
            td.append(messageTokens(cell.tokens, colors));
            tr.append(td);
          }
        }
        node.append(table);
        break;
      }
      case "link": {
        const link = !inLink && webLink(token.href);
        if (!link && !inLink && isAssetReference(token.href)) {
          const file = create("span", "", token.text);
          file.dataset.documentPath = token.href;
          fragment.append(file);
          continue;
        }
        if (!link) { fragment.append(token.raw); continue; }
        link.append(messageTokens(token.tokens, colors, true));
        fragment.append(link);
        continue;
      }
      case "text":
        if (token.tokens) fragment.append(messageTokens(token.tokens, colors, inLink));
        else fragment.append(inLink ? token.text : renderMessage(token.text, colors));
        continue;
      case "escape": fragment.append(token.text); continue;
      default: fragment.append(token.raw); continue;
    }
    if (token.tokens) node.append(messageTokens(token.tokens, colors, inLink));
    fragment.append(node);
  }
  return fragment;
}

function terminalCopyText(text) {
  return text.replace(/[ \t]+$/gm, "").replace(/^\n+|\n+$/g, "");
}

function messageAgent(role, lead, reviewer) {
  return create("strong", role === lead ? "message-lead" : role === reviewer ? "message-reviewer" : "", agent(role)[0]);
}

function messageTime(at) {
  if (!Number.isFinite(at)) return create("span", "message-time", "Time unavailable");
  const date = new Date(at * 1000);
  if (!Number.isFinite(date.getTime())) return create("span", "message-time", "Time unavailable");
  const time = create("time", "message-time", chatTime.format(date));
  time.dateTime = date.toISOString();
  time.title = fullChatTime.format(date);
  return time;
}

const palette = ["#181c20", "#f17d7b", "#a5d68b", "#e6c47e", "#80a6e8", "#c59be9", "#77d7d4", "#dddeda",
  "#778582", "#ffaaa4", "#c6f1b5", "#f7dc9b", "#accbff", "#dab7f2", "#aff0ea", "#ffffff"];
function indexedColor(index) {
  if (index < 0 || index > 255 || !Number.isInteger(index)) return "";
  if (index < 16) return palette[index];
  if (index >= 232) {
    const shade = (index - 232) * 10 + 8;
    return "rgb(" + [shade, shade, shade].join(",") + ")";
  }
  const temp = index - 16;
  const levels = [0, 95, 135, 175, 215, 255];
  return "rgb(" + [levels[Math.floor(temp / 36)], levels[Math.floor(temp / 6) % 6], levels[temp % 6]].join(",") + ")";
}
function applySGR(state, sequence) {
  const codes = (sequence || "0").split(";");
  for (let i = 0; i < codes.length; i++) {
    const [code, ...parts] = codes[i].split(":").map(Number);
    if (code === 0) Object.keys(state).forEach(key => delete state[key]);
    else if (code === 1 || code === 22) state.bold = code === 1;
    else if (code === 2) state.faint = true;
    else if (code === 3 || code === 23) state.italic = code === 3;
    else if (code === 4 || code === 24) state.underline = code === 4;
    else if (code === 7 || code === 27) state.reverse = code === 7;
    else if (code >= 30 && code <= 37) state.fg = palette[code - 30];
    else if (code >= 40 && code <= 47) state.bg = palette[code - 40];
    else if (code >= 90 && code <= 97) state.fg = palette[code - 82];
    else if (code >= 100 && code <= 107) state.bg = palette[code - 92];
    else if (code === 39) delete state.fg;
    else if (code === 49) delete state.bg;
    else if (code === 38 || code === 48) {
      const parameters = parts.length ? parts : codes.slice(i + 1).map(Number);
      const [mode, ...values] = parameters;
      const target = code === 38 ? "fg" : "bg";
      if (mode === 5) {
        state[target] = indexedColor(values[0]);
        if (!parts.length) i += 2;
      }
      if (mode === 2) {
        const rgb = parts.length ? values.slice(-3) : values.slice(0, 3);
        if (!parts.length) i += 4;
        if (rgb.length === 3 && rgb.every(channel => Number.isInteger(channel) && channel >= 0 && channel < 256)) {
          state[target] = "rgb(" + rgb.join(",") + ")";
        }
      }
    }
    if (code === 22) state.faint = false;
  }
}
function terminalRuns(lines) {
  const state = {};
  return lines.map(line => {
    const runs = [];
    const tokens = line.split(/(\x1b\[[0-9;:]*m|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[[0-?]*[ -/]*[@-~]|\x1b[()][A-Za-z])/g);
    for (const token of tokens) {
      if (token.startsWith("\x1b")) {
        const sgr = /^\x1b\[([0-9;:]*)m$/.exec(token);
        if (sgr) applySGR(state, sgr[1]);
        continue;
      }
      const text = token.replace(/[\x00-\x08\x0b-\x1f\x7f]/g, "");
      if (text) runs.push({ text, style: { ...state } });
    }
    return runs;
  });
}
function addStyledText(fragment, text, style, className = "") {
  if (!text) return;
  if (!className && !Object.values(style).some(Boolean)) { fragment.append(text); return; }
  const span = create("span", className, text);
  const basicColor = style.bg ? -1 : palette.indexOf(style.fg);
  const fg = basicColor < 0 ? style.fg || "var(--terminal-text)" : `var(--ansi-${basicColor}, ${style.fg})`;
  const bg = style.bg || "var(--panel)";
  const grayBackground = !style.reverse && bg === indexedColor(238);
  if (style.reverse || style.fg) {
    span.style.color = grayBackground ? `var(--ansi-gray-foreground, ${fg})` : style.reverse ? bg : fg;
  }
  if (style.reverse || style.bg) {
    span.style.backgroundColor = grayBackground ? `var(--ansi-gray-background, ${bg})` : style.reverse ? fg : bg;
  }
  if (style.bold) span.style.fontWeight = "bold";
  if (style.faint) span.style.opacity = ".65";
  if (style.italic) span.style.fontStyle = "italic";
  if (style.underline) span.style.textDecoration = "underline";
  fragment.append(span);
}

function webLink(address) {
  let url;
  try { url = new URL(address); } catch { return null; }
  if (!["https:", "http:"].includes(url.protocol) || !url.hostname ||
      url.username || url.password || address.length > 8192) return null;
  const link = create("a", "output-link");
  link.href = url.href;
  link.title = "Open in browser: " + url.href;
  link.rel = "noopener noreferrer";
  link.addEventListener("click", event => {
    event.preventDefault();
    event.stopPropagation();
    const selection = window.getSelection();
    if (event.detail > 0 && selection?.toString() && selection.containsNode(link, true)) return;
    invoke("openWebLink", { url: link.href }).catch(notice);
  });
  return link;
}

function linkWebAddresses(fragment) {
  // Match after ANSI rendering so a URL split across color spans stays one link.
  // Range extraction preserves the original text, styling, and copy behavior.
  const text = fragment.textContent;
  const matches = [];
  for (const match of text.matchAll(/https?:\/\/[^\s<>"'`]+/gi)) {
    let address = match[0];
    while (address) {
      const last = address.at(-1);
      const opening = { ")": "(", "]": "[", "}": "{" }[last];
      if (/[.,;:!?]/.test(last) || (opening &&
          address.split(last).length > address.split(opening).length)) address = address.slice(0, -1);
      else break;
    }
    try {
      const url = new URL(address);
      if (!url.hostname || url.username || url.password || address.length > 8192) continue;
      matches.push({ start: match.index, end: match.index + address.length, url: url.href });
    } catch { /* Malformed URLs remain selectable plain text. */ }
  }
  for (const match of matches.reverse()) {
    const walker = document.createTreeWalker(fragment, NodeFilter.SHOW_TEXT);
    const range = document.createRange();
    let offset = 0, started = false, node;
    while ((node = walker.nextNode())) {
      const end = offset + node.length;
      if (!started && match.start < end) {
        range.setStart(node, match.start - offset);
        started = true;
      }
      if (started && match.end <= end) {
        range.setEnd(node, match.end - offset);
        const link = webLink(match.url);
        link.append(range.extractContents());
        range.insertNode(link);
        break;
      }
      offset = end;
    }
  }
  return fragment;
}
function terminalText(lines, cursorRow, cursorColumn, messages = [], protectedRow = cursorRow) {
  const fragment = document.createDocumentFragment();
  const parsed = terminalRuns(lines);
  const normalized = text => text.trim().replace(/\s+/g, " ");
  const source = messages.flatMap(message => message.text.split("\n").map(normalized)).join("\n");
  const visible = parsed.map(runs => runs.map(run => run.text).join(""));
  // Only join rows when the audit confirms they came from a single logical line.
  const joins = visible.map((left, row) => {
    const right = visible[row + 1];
    if (!source || !right || row === protectedRow || row + 1 === protectedRow ||
        /[\u2500-\u259f]/.test(left + right) || parsed[row].some(run => run.style.reverse || run.style.bg) ||
        parsed[row + 1].some(run => run.style.reverse || run.style.bg)) return false;
    const current = normalized(left.replace(/^\s*[●❯›•]\s+/, ""));
    const next = normalized(right);
    return current.length >= 24 && next.length >= 6 && source.includes(current + " " + next);
  });
  parsed.forEach((runs, row) => {
    if (row) fragment.append(joins[row - 1] ? " " : "\n");
    // Only standalone box-drawing rules. Keep the cursor, table edges and command text literal.
    if (row !== protectedRow && row !== cursorRow && /^(?:─{12,}|━{12,}|═{12,})$/.test(visible[row].trim())) {
      const ink = runs.find(run => run.text.trim());
      addStyledText(fragment, visible[row], ink.style, "terminal-rule");
      return;
    }
    let column = 0;
    const left = joins[row - 1] ? visible[row].length - visible[row].trimStart().length : 0;
    const right = joins[row] ? visible[row].trimEnd().length : visible[row].length;
    let offset = 0;
    for (const run of runs) {
      const { style } = run;
      const text = run.text.slice(Math.max(0, left - offset), Math.max(0, right - offset));
      offset += run.text.length;
      const chars = Array.from(text);
      if (row === cursorRow && cursorColumn >= column && cursorColumn < column + chars.length) {
        const index = cursorColumn - column;
        addStyledText(fragment, chars.slice(0, index).join(""), style);
        addStyledText(fragment, chars[index], style, "cursor");
        addStyledText(fragment, chars.slice(index + 1).join(""), style);
      } else addStyledText(fragment, text, style);
      column += chars.length;
    }
    if (row === cursorRow && cursorColumn >= column && cursorColumn - column < 500) {
      fragment.append(" ".repeat(cursorColumn - column));
      addStyledText(fragment, " ", {}, "cursor");
    }
  });
  return linkWebAddresses(fragment);
}

function messageColors(view, messages, lines) {
  const colors = view.messageColors ??= new Map();
  const wanted = new Set(messages.flatMap(message => message.text.split("\n").map(line => line.trim())));
  for (const text of colors.keys()) if (!wanted.has(text)) colors.delete(text);
  // Match only whole visible lines. The transcript remains the source of the text.
  for (const runs of terminalRuns(lines)) {
    if (!runs.some(({ style }) => style.fg || style.bg || style.reverse)) continue;
    const plain = runs.map(run => run.text).join("");
    const trimmed = plain.trim();
    const key = wanted.has(trimmed) ? trimmed : trimmed.replace(/^[●❯›] +/, "");
    if (!key || !wanted.has(key)) continue;
    const start = plain.indexOf(key);
    let offset = 0;
    const slice = [];
    for (const run of runs) {
      const text = run.text.slice(Math.max(0, start - offset), Math.max(0, start + key.length - offset));
      if (text) slice.push({ text, style: run.style });
      offset += run.text.length;
    }
    colors.set(key, slice);
  }
  return colors;
}
function renderMessage(text, colors) {
  const fragment = document.createDocumentFragment();
  const lines = text.split("\n");
  const parsed = terminalRuns(lines);
  lines.forEach((line, index) => {
    const key = line.trim();
    const match = colors.get(key);
    if (match) fragment.append(line.slice(0, line.indexOf(key)));
    for (const run of match ?? parsed[index]) addStyledText(fragment, run.text, run.style);
    if (match) fragment.append(line.slice(line.indexOf(key) + key.length));
    if (index < lines.length - 1) fragment.append("\n");
  });
  return linkWebAddresses(fragment);
}

const inputQueues = new Map();
const typingBatches = new Map();
function send(pane, input, session = selected, view) {
  if (!session) return Promise.reject(new Error("Select a Mercury session."));
  const key = session.key + "|" + pane;
  const typing = view && input.text && !input.paste && !input.enter;
  const batch = typingBatches.get(key);
  if (typing && batch?.view === view && batch.input.text.length + input.text.length <= 8192) {
    batch.input.text += input.text;
    return batch.request;
  }
  typingBatches.delete(key);
  const payload = view ? { ...input, echo: usesScrollback(view.pane) ? "history" : "visible" } : input;
  const prior = inputQueues.get(key) ?? Promise.resolve();
  // A failed prefix must not be followed by the rest of a command or its Enter.
  // Explicit cancellation controls remain usable after a failed input request.
  const cancellation = input.interrupt || input.key === "Escape" || input.key === "C-c";
  const predecessor = cancellation ? prior.catch(() => {}) : prior;
  if (view) view.echoes = (view.echoes ?? 0) + 1;
  const request = predecessor.then(() => {
    if (typingBatches.get(key)?.request === request) typingBatches.delete(key);
    return invoke(input.files ? "attachments" : "input", { host: session.host, session: session.id, pane, input: payload });
  });
  if (typing) typingBatches.set(key, { view, input: payload, request });
  inputQueues.set(key, request);
  const finish = response => {
    if (inputQueues.get(key) === request) inputQueues.delete(key);
    if (typingBatches.get(key)?.request === request) typingBatches.delete(key);
    const echo = response?.pane;
    const captured = echo?.id === pane && typeof echo.screen === "string";
    if (view) {
      view.echoes--;
      if (response) view.fastEcho = captured;
    }
    if (!view || !captured) {
      refresh();
      return;
    }
    if (session === selected && view.screen.isConnected && !view.screen.hidden) {
      renderTerminal(view, echo, echo.screen.replace(/\n$/, "").split("\n"), ++terminalRead);
    }
  };
  request.then(finish, () => finish());
  return request;
}
let inputTarget;
function showInput(pane, initial = "", taskRole) {
  const role = taskRole || metadata.panes.find(item => item.id === pane)?.role;
  inputTarget = { pane, role, session: selected, task: !!taskRole };
  el("input-title").textContent = taskRole ? "New request" : "Write to pane";
  el("input-label").textContent = taskRole ? "Request" : "Terminal input";
  el("input-stop").hidden = !!taskRole;
  el("request-input-help").hidden = !taskRole;
  el("input-target").textContent = agent(role)[0] + " · " + selected.name;
  const input = el("input-text");
  input.value = initial;
  displayError("input-error", null);
  el("input-dialog").showModal();
  input.focus();
  input.setSelectionRange(initial.length, initial.length);
}
el("input-close").onclick = () => el("input-dialog").close();
const reportInputError = error => displayError("input-error", error);
bindPrompt(el("input-form"), el("input-text"), async text => {
  const target = inputTarget;
  reportInputError(null);
  if (target.task && (selected !== target.session || teamSave === target.session || metadata?.taskPane?.id !== target.pane ||
      el("connection").classList.contains("warning"))) {
    throw new Error("The recipient changed or disconnected. Reopen New request to check the current recipient.");
  }
  if (target.task && isFrozen(metadata.taskPane)) throw new Error("Resume the agent before sending a request.");
  await send(target.pane, { text, paste: true, enter: true }, target.session);
  if (inputTarget !== target) return false;
  if (el("input-text").value === text) el("input-dialog").close();
}, reportInputError);
el("input-stop").onclick = async () => {
  const target = inputTarget;
  reportInputError(null);
  try {
    await stopPane(target.pane, target.role, target.session);
  } catch (error) { reportInputError(error); }
};

// Recognize document names, not URL schemes, hidden paths or parent traversals.
// Filenames with spaces are supported in inline code and Markdown links.
const assetExtensions = new Set(("md mdx markdown mdown pdf png jpg jpeg gif webp heic tif tiff bmp svg " +
  "doc docx ppt pptx xls xlsx odt ods odp pages numbers key txt rtf rst tex csv tsv html htm adoc").split(" "));
function isAssetReference(text) {
  if (!text || text.length > 4096 || /[:\\?#<>\x00-\x1f]/.test(text)) return false;
  const parts = text.replace(/^(?:\.\/|\/)/, "").split("/");
  // The relay still requires an exact match in this session’s authorized documents.
  const workspace = (text.startsWith("/") || text.startsWith("~/")) ? parts.indexOf(".mercury") : -1;
  if (parts.some((part, index) => !part || (part.startsWith(".") && index !== workspace))) return false;
  const name = parts.at(-1);
  const dot = name.lastIndexOf(".");
  return dot > 0 && assetExtensions.has(name.slice(dot + 1).toLowerCase());
}
function assetLink(path, label) {
  const link = button(label, null, () => openReference(path, link), "asset-link");
  link.title = "Preview " + path;
  return link;
}
function linkConversationAssets(body) {
  for (const node of body.querySelectorAll("[data-document-path]")) {
    node.replaceWith(assetLink(node.dataset.documentPath, node.textContent));
  }
  const walker = document.createTreeWalker(body, NodeFilter.SHOW_TEXT);
  const replacements = [];
  let node;
  while ((node = walker.nextNode())) {
    if (node.parentElement?.closest("a, button")) continue;
    const text = node.data;
    if (!text.includes(".")) continue;
    if (node.parentElement?.matches("code") && isAssetReference(text)) {
      replacements.push([node, assetLink(text, text)]);
      continue;
    }
    const fragment = document.createDocumentFragment();
    let offset = 0;
    // Split prose into unquoted tokens, retaining punctuation and source text for copy.
    for (const match of text.matchAll(/[^\s"'“”‘’()[\]<>]+/gu)) {
      let end = match[0].length;
      while (end && ".,;:!?".includes(match[0][end - 1])) end--;
      const path = match[0].slice(0, end);
      if (!isAssetReference(path)) continue;
      fragment.append(text.slice(offset, match.index), assetLink(path, path));
      offset = match.index + path.length;
    }
    if (offset) {
      fragment.append(text.slice(offset));
      replacements.push([node, fragment]);
    }
  }
  for (const [original, replacement] of replacements) original.replaceWith(replacement);
}

let openingReference = false;
async function openReference(path, link) {
  const session = selected, ticket = fileTicket;
  if (!session || link.disabled) return;
  if (openingReference) { notice("Another document is opening."); return; }
  openingReference = true;
  link.disabled = true;
  link.setAttribute("aria-busy", "true");
  try {
    const reference = path.replace(/^\.\//, "");
    const response = await invoke("assets", { host: session.host, session: session.id, scope: "project", reference });
    if (selected !== session || ticket !== fileTicket) return;
    // Older hosts return an ordinary project page. Only use an unambiguous match.
    let matches = response.entries;
    if (response.reference !== reference) {
      if (!response.scope || response.truncated) throw Error("Update the relay to open this reference.");
      matches = matches.filter(item => {
        const relative = item.path.slice(item.path.indexOf("/") + 1);
        if (reference.startsWith("/")) {
          return item.path.startsWith("project-") && metadata?.projectPath + "/" + relative === reference;
        }
        return relative === reference || relative.endsWith("/" + reference);
      });
    }
    if (!matches.length) throw Error("File unavailable. Check that it belongs to this project or is shared in Assets.");
    if (matches.length === 1) {
      await openAsset(matches[0], "preview", link, null, "project");
    } else {
      const dialog = el("asset-choices");
      el("asset-matches").replaceChildren(...matches.map(item =>
        button(item.folder + "/" + item.name, null, () => {
          dialog.close();
          if (selected === session && ticket === fileTicket) openAsset(item, "preview", link, null, "project");
        }, "button")));
      dialog.showModal();
    }
  } catch (error) {
    if (selected === session && ticket === fileTicket) notice(error);
  } finally {
    openingReference = false;
    link.removeAttribute("aria-busy");
    link.disabled = false;
  }
}
el("asset-choices-close").onclick = () => el("asset-choices").close();
el("asset-choices").onclose = () => el("asset-matches").replaceChildren();

const assetHints = {
  task: "Changes since the task baseline and shared files linked to this task.",
  session: "Files modified since this session started, including changes by others.",
  project: "Project documents and shared files, including older files.",
};
const assetDate = new Intl.DateTimeFormat(undefined, { dateStyle: "short", timeStyle: "short" });
const assetAmount = new Intl.NumberFormat(undefined, { maximumFractionDigits: 1 });
function setAssets(open) {
  assetsOpen = open;
  el("assets").hidden = !open;
  el("assets-toggle").setAttribute("aria-expanded", String(open));
  if (open) {
    const floating = controlLocation || document.documentElement.hasAttribute("data-immersive-active");
    (floating ? el("workspace") : document.querySelector(".work-area")).append(el("assets"));
    loadAssets();
  } else {
    fileTicket++;
    el("asset-reader").close();
    el("asset-list").replaceChildren();
  }
}
function chooseAssets(scope) {
  assetScope = scope;
  loadAssets("");
}
function assetControls(path) {
  for (const node of document.querySelectorAll("[data-assets]")) {
    node.setAttribute("aria-pressed", String(node.dataset.assets === assetScope));
  }
  el("asset-folders").setAttribute("aria-pressed", String(!assetScope));
  el("asset-kind").hidden = !assetScope;
  el("asset-hint").textContent = assetHints[assetScope] || "Browse the folders shared by this host.";
  const breadcrumb = el("asset-path");
  breadcrumb.hidden = !!assetScope;
  breadcrumb.replaceChildren(button("Shared folders root", "folder", () => loadAssets("")));
  if (path) {
    const index = path.lastIndexOf("/");
    breadcrumb.append(button("Up one folder", "arrow", () => loadAssets(index < 0 ? "" : path.slice(0, index))));
    if (index >= 0) breadcrumb.append(create("span", "", path.slice(index + 1)));
  }
}
async function openAsset(item, action, source, status = "asset-status", scope = assetScope) {
  const session = selected, ticket = fileTicket;
  source.disabled = true;
  if (status) displayError(status, null);
  source.setAttribute("aria-busy", "true");
  try {
    const result = await invoke(action, { host: session.host, session: session.id, scope, path: item.path });
    if (ticket !== fileTicket || selected !== session || typeof result?.markdown !== "string") return;
    el("asset-reader-name").textContent = item.name;
    const documentView = el("asset-document");
    documentView.replaceChildren(messageBody(result.markdown, new Map(), true));
    displayError("asset-reader-status", null);
    const save = el("asset-save");
    save.onclick = () => openAsset(item, "download", save, "asset-reader-status", scope);
    el("asset-reader").showModal();
    documentView.scrollTop = 0;
  } catch (error) {
    if (ticket === fileTicket && selected === session) {
      if (status) displayError(status, error);
      else notice(error);
    }
  } finally {
    source.removeAttribute("aria-busy");
    source.disabled = false;
  }
}
function assetRow(item) {
  const row = create("div", "asset-row");
  const open = button(item.name, item.directory ? "folder" : "file", () => {
    if (item.directory) loadAssets(item.path);
    else openAsset(item, "preview", open);
  }, "asset-item");
  const label = create("span", "asset-label");
  label.append(create("strong", "", item.name));
  const details = [];
  if (item.modified != null) details.push(assetDate.format(item.modified * 1000));
  if (item.size != null) {
    const unit = item.size < 1024 ? 0 : item.size < 1048576 ? 1 : 2;
    details.push(assetAmount.format(item.size / 1024 ** unit) + [" B", " KB", " MB"][unit]);
  }
  if (item.folder) details.push(item.folder);
  if (details.length) label.append(create("small", "", details.join(" · ")));
  open.title = [item.name, ...details].join("\n");
  open.append(label);
  row.append(open);
  if (!item.directory) {
    const save = button("Download " + item.name, "download", () => openAsset(item, "download", save));
    row.append(save);
  }
  return row;
}
async function loadAssets(path = assetPath) {
  if (!selected || !assetsOpen) return;
  const session = selected, ticket = ++fileTicket;
  assetPath = path;
  assetControls(path);
  displayError("asset-status", null);
  const list = el("asset-list");
  list.replaceChildren(create("p", "", "Loading…"));
  list.scrollTop = 0;
  try {
    const options = assetScope ? { scope: assetScope, kind: el("asset-kind").value } : { path };
    const order = el("asset-order").value;
    const response = await invoke("assets", { host: session.host, session: session.id, order, ...options });
    if (ticket !== fileTicket || selected !== session) return;
    if (assetScope && !response.scope) {
      assetScope = "";
      assetControls("");
      displayError("asset-status", "Update this host’s relay for document views. Showing shared folders.");
    } else if (response.notice) displayError("asset-status", response.notice);
    const entries = response.entries;
    if (response.order !== order) {
      const direction = order === "newest" || order === "name-desc" ? -1 : 1;
      const names = order.startsWith("name");
      entries.sort((a, b) => Number(!!b.directory) - Number(!!a.directory) ||
        direction * (names ? a.name.localeCompare(b.name, undefined, {sensitivity: "base"}) :
          (a.modified ?? 0) - (b.modified ?? 0)));
      if (response.truncated || (!names && entries.some(item => item.modified == null))) {
        el("asset-hint").textContent += " Update the relay for complete sorting.";
      }
    }
    if (response.truncated) el("asset-hint").textContent += " Showing 2,000 items.";
    list.replaceChildren(...entries.map(assetRow));
    if (!entries.length) list.append(create("p", "", assetScope ? "No matching files." :
      path ? "This folder is empty." : "This session has no shared asset folders."));
  } catch (error) {
    if (ticket === fileTicket && selected === session) list.replaceChildren(create("p", "", error.message ?? String(error)));
  }
}
for (const node of document.querySelectorAll("[data-assets]")) node.onclick = () => chooseAssets(node.dataset.assets);
el("asset-kind").onchange = () => loadAssets("");
el("asset-order").onchange = () => loadAssets();
el("asset-folders").onclick = () => chooseAssets(assetScope ? "" : "session");
el("asset-dismiss").onclick = () => el("asset-reader").close();
el("asset-reader").onclose = () => {
  el("asset-document").replaceChildren();
  el("asset-save").onclick = null;
};

function showHosts() {
  if (!el("hosts-dialog").open) el("hosts-dialog").showModal();
  el("address").focus();
}
el("hosts-close").onclick = () => el("hosts-dialog").close();
el("hosts-dialog").addEventListener("close", () => displayError("host-error", null));
el("hosts-toggle").onclick = showHosts;
el("empty-hosts").onclick = showHosts;
el("assets-toggle").onclick = () => setAssets(!assetsOpen);
el("voice-setup").hidden = !ios();
el("online-speech").onchange = async event => {
  const control = event.currentTarget;
  control.disabled = true;
  try {
    control.checked = await invoke("setOnlineSpeech", { enabled: control.checked });
    displayError("voice-result", control.checked
      ? "Online speech allowed for CarPlay messages and confirmations."
      : "CarPlay messages and confirmations now require on-device dictation.");
  } catch (error) {
    control.checked = !control.checked;
    displayError("voice-result", error);
  } finally { control.disabled = false; }
};
el("phone-mic").onchange = async event => {
  const control = event.currentTarget;
  control.disabled = true;
  try {
    control.checked = await invoke("setPhoneMic", { enabled: control.checked });
    displayError("voice-result", control.checked ? "iPhone microphone requested for the next turn." : "Car microphone preferred.");
  } catch (error) {
    control.checked = !control.checked;
    displayError("voice-result", error);
  } finally { control.disabled = false; }
};
async function requestVoiceAccess(event, action, result) {
  const control = event.currentTarget;
  control.disabled = true;
  displayError(result, "Checking permissions…");
  try { displayError(result, await invoke(action)); }
  catch (error) { displayError(result, error); }
  finally { control.disabled = false; }
}
el("voice-access").onclick = event => requestVoiceAccess(event, "voicePermissions", "voice-result");
el("watch-voice-access").onclick = event => requestVoiceAccess(event, "watchSpeechPermission", "watch-voice-result");
el("assets-close").onclick = () => setAssets(false);
el("assets-refresh").onclick = () => loadAssets();
const sizeSelect = el("font-size");
for (let size = 10; size <= 36; size++) sizeSelect.add(new Option(String(size)));
if (ios()) {
  document.querySelector(".session-bar").append(
    makeModeControls(), el("open-review"), el("font-toggle"), el("assets-toggle"), el("new-request"));
} else {
  el("font-toggle").before(makeModeControls());
}

const compactTokens = new Intl.NumberFormat(undefined, { notation: "compact", maximumFractionDigits: 1 });
const exactTokens = new Intl.NumberFormat();
let inspectedUsage, inspectedSession;
const cutoffPending = new Set();
const isFrozen = pane => !pane.dead && pane.inputOff === true && !!pane.cutoffReason;

function updateResumeButton(view) {
  const title = "Resume agent";
  view.resumeButton.hidden = !cutoffControls || !view.cutoff;
  view.resumeButton.disabled = cutoffPending.has(view) || !!view.cutoff?.dead;
  view.resumeButton.textContent = title;
  view.resumeButton.setAttribute("aria-label", title);
  view.resumeButton.title = title;
}

function cutoffDescription(reason, limits, windowed = true) {
  if (reason === "total") return windowed ? "Six-hour token limit reached." : "Token allowance limit reached.";
  if (reason === "raw-rate") return "60-second limit on all tokens, including cache reads, reached.";
  if (reason === "rate" && limits?.rateBasis === "withoutCacheReads") {
    return "60-second limit on tokens excluding cache reads reached.";
  }
  if (reason === "rate") return "60-second token limit reached.";
  return "Manually frozen.";
}

function renderUsage(view) {
  const { usage: reading, usageButton: button, cutoff } = view;
  const signature = JSON.stringify([reading, cutoff, view.usageWindowSeconds]);
  if (button.dataset.signature === signature) return;
  button.dataset.signature = signature;
  if (!reading) {
    button.replaceChildren(create("span", "", "Usage unavailable"));
    button.title = "No usage telemetry for this pane yet";
  } else {
    const values = [
      [view.usageWindowSeconds === 21600 ? "last 6h" : "total · update relay", cutoff?.meters?.total ?? { value: reading.total }],
      ["/min", cutoff?.meters?.rate ?? { value: reading.perMinute }],
    ];
    button.replaceChildren(...values.map(([unit, { level, value, max }]) => {
      const cell = create("span", "usage-reading");
      cell.dataset.level = level ?? "unknown";
      cell.append(create("span", "", (Number.isFinite(value) ? compactTokens.format(value) : "—") + " " + unit));
      if (Number.isFinite(value) && Number.isFinite(max)) {
        const meter = create("meter");
        meter.min = 0;
        meter.max = max;
        meter.value = Math.min(value, max);
        const measure = unit !== "/min" ? (view.usageWindowSeconds === 21600 ? "Tokens used in the past six hours" : "Tokens in the host allowance") :
          cutoff?.limits.rateBasis === "withoutCacheReads" ? "Tokens in the last minute excluding cache reads" :
          "Tokens in the last minute";
        meter.setAttribute("aria-label", measure +
          (level === "red" ? ", near cutoff" : level === "yellow" ? ", warning" : ""));
        cell.append(meter);
      }
      return cell;
    }));
    button.title = exactTokens.format(reading.total) + (view.usageWindowSeconds === 21600 ? " tokens in the past six hours, including " : " tokens reported by an older relay, including ") +
      exactTokens.format(reading.cached) + " cached. Click for settings.";
  }
  if (cutoff?.reason) {
    button.title = "Knight Capital Cutoff engaged. Click to review.";
  }
  if (inspectedUsage === view && el("usage-dialog").open) updateUsageDetails(view);
}

function updateUsageDetails(view) {
  const usage = view.usage;
  const windowed = view.usageWindowSeconds === 21600;
  el("usage-details").textContent = windowed ? "Live six-hour totals and token rates are shown in each pane’s toolbar." :
    "Update this host’s relay to enable six-hour totals. Its current meter still uses the older allowance.";
  el("cutoff-form").hidden = !windowed;
  const cutoff = view.cutoff;
  el("cutoff").hidden = !cutoff;
  if (!cutoff) return;
  const { reason, dead, meters } = cutoff;
  el("cutoff-status").textContent = cutoff.pauseError ? "Input locked; host process suspension failed." :
    reason ? cutoffDescription(reason, cutoff.limits, windowed) : dead ? "Agent exited." :
    usage ? "Armed on the host." : "Waiting for host usage data.";
  const rawMax = meters?.rawRate?.max;
  el("cutoff-basis").textContent = Number.isFinite(rawMax)
    ? "The 60-second settings exclude cache reads. A separate limit of " + exactTokens.format(rawMax) +
      " tokens per minute includes all traffic. The six-hour total also includes cache reads."
    : "Cache reads count toward both limits.";
  el("cutoff-app-update").hidden = cutoffControls;
  const disabled = !cutoffControls || cutoffPending.has(view) || dead;
  const freeze = el("cutoff-freeze");
  freeze.disabled = disabled || !!reason;
  freeze.textContent = reason ? "Frozen" : "Freeze";
  freeze.toggleAttribute("data-frozen", !!reason);
  const resume = el("cutoff-resume");
  resume.disabled = disabled || !reason;
  resume.textContent = "Resume agent";
  const renewal = el("cutoff-renew");
  renewal.hidden = reason !== "total" || !windowed;
  renewal.textContent = "Resume once usage falls below the six-hour limit, or raise that limit. Resume does not reset the total.";
  el("cutoff-save").disabled = disabled;
}

function showUsage(view, session) {
  inspectedUsage = view;
  inspectedSession = session;
  const limits = view.cutoff?.limits;
  el("usage-title").textContent = agent(view.pane.role)[0] + " token usage";
  el("usage-total").value = limits?.warnTotal ?? "";
  el("usage-rate").value = limits?.warnRate ?? "";
  el("cutoff-total").value = limits?.total ?? "";
  el("cutoff-rate").value = limits?.rate ?? "";
  updateUsageDetails(view);
  displayError("cutoff-error", null);
  el("usage-dialog").showModal();
}
el("usage-close").onclick = () => el("usage-dialog").close();

async function changeCutoff(action, limits = {}, view = inspectedUsage, session = inspectedSession) {
  if (!cutoffControls || !view?.cutoff || cutoffPending.has(view) || view.cutoff.dead || session !== selected) return;
  const dialogOpen = () => inspectedUsage === view && el("usage-dialog").open;
  view.cutoffError.hidden = true;
  cutoffPending.add(view);
  updateResumeButton(view);
  if (dialogOpen()) {
    displayError("cutoff-error", null);
    updateUsageDetails(view);
  }
  try {
    await invoke("cutoff", { host: session.host, session: session.id, pane: view.pane.id,
      input: { action, ...limits } });
    await refresh();
  } catch (error) {
    if (dialogOpen()) displayError("cutoff-error", error);
    else if (!view.frozenNotice.hidden) {
      view.cutoffError.textContent = error.message ?? String(error);
      view.cutoffError.hidden = false;
    } else if (session === selected) notice(error);
  } finally {
    cutoffPending.delete(view);
    updateResumeButton(view);
    if (dialogOpen()) updateUsageDetails(view);
  }
}
el("cutoff-freeze").onclick = () => changeCutoff("freeze");
el("cutoff-resume").onclick = () => changeCutoff("resume");
el("cutoff-form").onsubmit = event => {
  event.preventDefault();
  return changeCutoff("save", { total: el("cutoff-total").valueAsNumber,
    rate: el("cutoff-rate").valueAsNumber, warnTotal: el("usage-total").valueAsNumber,
    warnRate: el("usage-rate").valueAsNumber });
};

function makeModeControls(compact = false) {
  const group = create("div", compact ? "mode-toggle compact" : "mode-toggle");
  group.setAttribute("role", "group");
  group.setAttribute("aria-label", "Output mode");
  for (const [mode, name] of [["conversation", "Conversation"], ["terminal", "Terminal"]]) {
    const control = button(name, mode, () => {
      if (display.mode !== mode) setDisplay("mode", mode);
    }, "button");
    control.dataset.mode = mode;
    control.setAttribute("aria-pressed", String(display.mode === mode));
    control.append(create("span", "mode-label", name));
    group.append(control);
  }
  return group;
}

const themeStorageKey = "mercury-remote.theme";
const validTheme = theme => theme === "light" || theme === "dark";
let localTheme = "dark";
try {
  if (localStorage.getItem(themeStorageKey) === "light") localTheme = "light";
} catch {}
const currentTheme = () => validTheme(display.theme) ? display.theme : localTheme;
function syncTheme() {
  const theme = currentTheme();
  document.documentElement.dataset.theme = theme;
  el("display-theme").textContent = theme === "light" ? "Use Dark theme" : "Use Light theme";
}
syncTheme();
window.addEventListener("storage", event => {
  if (event.key !== themeStorageKey || validTheme(display.theme)) return;
  localTheme = event.newValue === "light" ? "light" : "dark";
  syncTheme();
});

function syncDisplayControls() {
  el("font-face").value = display.font;
  syncTheme();
  sizeSelect.value = display.fontSize;
  for (const control of document.querySelectorAll(".mode-toggle button")) {
    control.setAttribute("aria-pressed", String(control.dataset.mode === display.mode));
  }
  for (const view of paneNodes.values()) if (view.usageButton) renderUsage(view);
  el("tablet-grid").setAttribute("aria-pressed", String(display.tabletLayout !== "single"));
  el("tablet-single").setAttribute("aria-pressed", String(display.tabletLayout === "single"));
  el("review-glass").setAttribute("aria-pressed", String(!!display.reviewGlass));
}
window.mercuryDisplayChanged = settings => {
  if (settings.revision <= display.revision) return;
  const changingMode = display.mode !== settings.mode;
  const changingLayout = ipad() && (display.tabletLayout === "single") !== (settings.tabletLayout === "single");
  const following = [];
  const anchors = new Map();
  if (changingMode) {
    // Measure before switching fonts or hiding any of the source panes.
    for (const pane of paneNodes.values()) anchors.set(pane, readingAnchor(pane));
  } else {
    for (const pane of paneNodes.values()) {
      const output = pane.transcript.hidden ? pane.screen : pane.transcript;
      if (output.isConnected && atLatest(output)) following.push(output);
      const draft = pane.draft;
      if (draft.value && draft.selectionStart === draft.value.length && atLatest(draft)) following.push(draft);
    }
  }
  display = settings;
  const root = document.documentElement;
  root.dataset.outputMode = display.mode;
  root.toggleAttribute("data-tablet-single", ipad() && display.tabletLayout === "single");
  root.toggleAttribute("data-review-glass", supportsReviewGlass() && !!display.reviewGlass);
  if (display.font) root.style.setProperty("--chosen-font", JSON.stringify(display.font));
  else root.style.removeProperty("--chosen-font");
  root.style.setProperty("--pane-size", display.fontSize + "px");
  if (changingMode) {
    for (const pane of paneNodes.values()) updatePaneMode(pane, anchors.get(pane));
  }
  if (changingLayout && metadata) {
    arrangePanes();
    refresh();
  }
  for (const output of following) output.scrollTop = output.scrollHeight;
  syncDisplayControls();
};
async function showFontDialog() {
  const dialog = el("font-dialog");
  if (!dialog.open) dialog.showModal();
  displayError("font-error", null);
  try {
    const fonts = await invoke("fonts");
    const select = el("font-face");
    select.replaceChildren(new Option("System default", ""), ...fonts.sort((a, b) => a.localeCompare(b))
      .map(font => new Option(font, font)));
    syncDisplayControls();
  } catch (error) { displayError("font-error", error); }
}
el("font-toggle").onclick = el("review-display").onclick = showFontDialog;
el("font-close").onclick = () => el("font-dialog").close();
el("font-dialog").querySelector("form").onsubmit = event => event.preventDefault();
async function setDisplay(setting, value) {
  displayError("font-error", null);
  try {
    window.mercuryDisplayChanged(await invoke("setDisplay", { setting, value }));
  } catch (error) {
    syncDisplayControls();
    if (setting === "mode" || setting === "tabletLayout") notice(error);
    else if (setting === "reviewGlass") displayError("review-status", error);
    else displayError("font-error", error);
  }
}
el("font-face").onchange = event => setDisplay("font", event.target.value);
sizeSelect.onchange = event => setDisplay("fontSize", Number(event.target.value));
el("display-theme").onclick = async event => {
  const next = currentTheme() === "dark" ? "light" : "dark";
  if (validTheme(display.theme)) {
    const button = event.currentTarget;
    button.disabled = true;
    try { await setDisplay("theme", next); }
    finally { button.disabled = false; }
  } else {
    localTheme = next;
    try { localStorage.setItem(themeStorageKey, next); } catch {}
    syncTheme();
  }
};
el("tablet-grid").onclick = () => setDisplay("tabletLayout", "grid");
el("tablet-single").onclick = () => setDisplay("tabletLayout", "single");
const changeLabels = { A: "Added", D: "Deleted", M: "Modified", T: "Type changed", "?": "New" };
let reviewScope = "task", reviewContext;
const changeQuery = location => ({ ...location, base: reviewScope,
  ...(location.path && reviewContext ? { context: reviewContext } : {}) });
function verifyReviewScope(result) {
  if (result.scope !== reviewScope || !result.context) {
    throw new Error("Update this host's Mercury relay to choose a comparison scope.");
  }
}
for (const control of el("review-scopes").children) {
  control.onclick = () => {
    if (reviewScope === control.dataset.scope) return;
    reviewScope = control.dataset.scope;
    reviewPath = "";
    for (const button of el("review-scopes").children) {
      button.setAttribute("aria-pressed", String(button === control));
    }
    refreshReview();
  };
}
const unknownRequest = error => /unknown mercury remote request/i.test(error.message ?? String(error));
const reviewNeedsFile = error => /choose a changed file to review/i.test(error.message ?? String(error));
el("open-review").onclick = async () => {
  const current = selected, control = el("open-review");
  if (!current) return;
  const { host, id: session, name } = current;
  const location = { host, session, name };
  control.disabled = true;
  try {
    if (supportsReviewWindow) {
      try {
        await invoke("openReview", location);
        return;
      } catch (error) {
        if (reviewNeedsFile(error)) {
          const { files } = await invoke("changes", changeQuery(location));
          if (current !== selected) return;
          if (files[0]) {
            try {
              await invoke("openReview", { ...location, path: files[0].path });
              return;
            } catch (retryError) {
              if (!unknownRequest(retryError) && !reviewNeedsFile(retryError)) throw retryError;
            }
          }
        } else if (!unknownRequest(error)) {
          throw error;
        }
      }
    }
    if (current === selected) await presentReview(location, true);
  } catch (error) { notice(error); }
  finally { control.disabled = false; }
};

function spatialOrder() {
  const { panes, lead, preferred } = metadata;
  const agents = panes.filter(pane => agent(pane.role)[1] === "agent");
  const focus = agents.find(pane => pane.role === (lead || preferred)) ?? agents[0];
  return [focus, ...agents.filter(pane => pane !== focus), ...panes.filter(pane => !agents.includes(pane))]
    .filter(Boolean);
}

el("arrange-panes").onclick = async () => {
  if (!selected || !metadata) return;
  const session = selected;
  try {
    for (const pane of spatialOrder()) await openSpatialPane(pane, session);
  } catch (error) { notice(error); }
};
el("controls-open").onclick = () => {
  if (!selected) return;
  const { host, id: session, name } = selected;
  invoke("openSpatialWindow", { host, session, name, scene: "controls" }).catch(notice);
};
async function enterImmersive(automatic = false) {
  if (!selected || !metadata || immersiveVisible) return;
  const { host, id: session, name } = selected;
  const panes = spatialOrder().slice(0, 4).map(pane => pane.id);
  const control = el("arc-open");
  control.disabled = true;
  try {
    await invoke("showArc", { host, session, name, panes, automatic });
  } finally { control.disabled = immersiveVisible; }
}
el("arc-open").onclick = () => enterImmersive().catch(notice);
window.mercuryImmersiveChanged = visible => {
  const root = document.documentElement;
  immersiveVisible = visible === true;
  if (root.hasAttribute("data-main-spatial")) root.toggleAttribute("data-immersive-active", immersiveVisible);
  if (assetsOpen) setAssets(true);
  if (spatial()) {
    el("arc-open").textContent = immersiveVisible ? "Immersive workspace open" : "Enter immersive workspace";
    el("arc-open").disabled = immersiveVisible;
  }
};
el("review-hide").onclick = () => {
  if (selected) invoke("hideReviews", { host: selected.host }).catch(notice);
};
el("review-show-last").onclick = async () => {
  if (!selected) return;
  try {
    if (!await invoke("showLastReview", { host: selected.host, session: selected.id })) el("open-review").click();
  } catch (error) { notice(error); }
};
el("new-request").onclick = () => { if (selected) taskPrompt(selected); };
el("controls-stop").onclick = () => {
  if (selected && metadata?.taskPane) {
    const { id, role } = metadata.taskPane;
    stopPane(id, role, selected).catch(notice);
  }
};

let reviewRequest = 0, reviewPath = "", moreChanges = false, reviewLaunching = false, reviewReady = false;
let reviewGitHubURL;
const fileList = el("review-files");
const reviewCode = el("review-code");
const reviewGitHub = el("review-github");
const reviewDesktop = el("review-desktop");
const getDesktop = el("review-get-desktop");
const reviewSSH = el("review-ssh");

function showDesktopAction(installed) {
  reviewDesktop.hidden = installed !== true;
  getDesktop.hidden = installed !== false;
}

getDesktop.onclick = event => {
  event.preventDefault();
  clearReviewLaunch();
  invoke("openWebLink", {url: getDesktop.href}).catch(error => displayError("review-launch-status", error));
};

reviewDesktop.onclick = async () => {
  const url = reviewGitHubURL, ticket = reviewRequest;
  if (!url || reviewDesktop.disabled) return;
  clearReviewLaunch();
  reviewDesktop.disabled = true;
  try {
    const opened = await invoke("openGitHubDesktop", {url});
    if (opened === false) showDesktopAction(false);
  } catch (error) {
    if (ticket === reviewRequest) displayError("review-launch-status", "Could not open GitHub Desktop. " + (error.message ?? error));
  } finally {
    reviewDesktop.disabled = !reviewGitHubURL;
  }
};

reviewGitHub.onclick = async () => {
  const url = reviewGitHubURL, ticket = reviewRequest;
  if (!url) return;
  clearReviewLaunch();
  try {
    await invoke("openGitHub", { url });
  } catch (error) {
    if (ticket !== reviewRequest) return;
    if (unknownRequest(error)) {
      try {
        await invoke("copyText", { text: url });
        if (ticket === reviewRequest) {
          displayError("review-launch-status", "Branch link copied. Paste it in your browser. Rebuild Mercury Remote to open it directly.");
        }
      } catch {
        if (ticket === reviewRequest) displayError("review-launch-status", "Rebuild Mercury Remote to open GitHub links.");
      }
    } else {
      displayError("review-launch-status", error);
    }
  }
};

function updateReviewGitHub(address) {
  reviewGitHubURL = undefined;
  try {
    const url = new URL(address);
    if (url.origin === "https://github.com" && !url.username && !url.password && !url.search && !url.hash &&
        /^\/[A-Za-z0-9_-]+\/[A-Za-z0-9_.-]+\/tree\/.+/.test(url.pathname)) {
      reviewGitHubURL = url.href;
    }
  } catch {}
  reviewGitHub.disabled = !reviewGitHubURL;
  reviewGitHub.title = reviewGitHubURL ? "Open this branch on GitHub" : "This session has no GitHub branch link";
  reviewDesktop.disabled = !reviewGitHubURL;
  reviewDesktop.title = reviewGitHubURL ? "Open or clone this branch on your Mac in GitHub Desktop" : reviewGitHub.title;
}

function clearReviewLaunch() {
  displayError("review-launch-status", null);
  reviewSSH.hidden = true;
}
reviewSSH.onclick = async () => {
  const location = reviewLocation;
  if (!location) return;
  try {
    if (!hostState.has(location.host)) await syncHosts();
    if (location === reviewLocation) showSSHSettings(location.host);
  } catch (error) {
    if (location === reviewLocation) displayError("review-launch-status", error);
  }
};
reviewCode.onclick = async () => {
  const location = reviewLocation, path = reviewPath, ticket = reviewRequest;
  if (!location || !path || reviewLaunching) return;
  reviewLaunching = reviewCode.disabled = true;
  displayError("review-launch-status", "Opening VS Code…");
  reviewSSH.hidden = true;
  try {
    const result = await invoke("openCodeReview", changeQuery({ host: location.host, session: location.session, path }));
    if (ticket !== reviewRequest) return;
    displayError("review-launch-status", result.launchError || null);
    reviewSSH.hidden = !result.launchError;
  } catch (error) {
    if (ticket === reviewRequest) displayError("review-launch-status", error);
  } finally {
    reviewLaunching = false;
    updateReviewCodeButton();
  }
};
function updateReviewCodeButton() {
  reviewCode.disabled = reviewLaunching || !reviewReady;
}

function renderReviewFiles(files) {
  fileList.replaceChildren(...files.map(file => {
    const parts = file.path.split("/");
    const name = parts.pop();
    const status = changeLabels[file.status] ?? "Changed";
    const entry = button(status + " " + file.path, null, () => showDiff(file.path), "review-file");
    entry.title = file.path + " · " + status;
    const badge = create("span", "review-file-status", file.status);
    badge.dataset.status = file.status;
    badge.setAttribute("aria-hidden", "true");
    const label = create("span", "review-file-label");
    label.append(create("strong", "", name));
    if (parts.length) label.append(create("small", "", parts.join("/")));
    entry.replaceChildren(badge, label);
    entry.dataset.path = file.path;
    return entry;
  }));
}

const diffOutput = el("review-output");
const diffHeader = diffOutput.querySelector(".diff-columns");
const diffLines = el("review-lines");
const diffComparison = el("review-comparison");
const diffDivider = el("review-divider");
const diffScrollbars = [el("review-before-scroll"), el("review-after-scroll")];
const diffSides = ["before", "after"];
const diffLimit = 4000;
let diffSplit = 50;

function setDiffSplit(percent) {
  diffSplit = Math.round(Math.min(80, Math.max(20, percent)));
  diffComparison.style.setProperty("--diff-split", diffSplit + "%");
  diffComparison.style.setProperty("--diff-ratio", diffSplit / 100);
  diffDivider.setAttribute("aria-valuenow", diffSplit);
}
new ResizeObserver(() => {
  diffComparison.style.setProperty("--diff-viewport", diffHeader.getBoundingClientRect().width + "px");
  diffComparison.style.setProperty("--diff-height", diffOutput.clientHeight + "px");
}).observe(diffOutput);
diffDivider.addEventListener("pointerdown", event => {
  if (event.button !== 0) return;
  diffDivider.setPointerCapture(event.pointerId);
  diffDivider.classList.add("dragging");
});
diffDivider.addEventListener("pointermove", event => {
  if (diffDivider.hasPointerCapture(event.pointerId)) {
    const bounds = diffHeader.getBoundingClientRect();
    setDiffSplit((event.clientX - bounds.left) / bounds.width * 100);
  }
});
diffDivider.addEventListener("lostpointercapture", () => diffDivider.classList.remove("dragging"));
diffDivider.addEventListener("dblclick", () => setDiffSplit(50));
diffDivider.addEventListener("keydown", event => {
  const values = { ArrowLeft: diffSplit - 3, ArrowRight: diffSplit + 3, Home: 20, End: 80, Enter: 50 };
  if (values[event.key] === undefined) return;
  event.preventDefault();
  setDiffSplit(values[event.key]);
});
diffScrollbars.forEach((rail, index) => {
  rail.addEventListener("scroll", () => {
    diffComparison.style.setProperty("--diff-" + diffSides[index] + "-offset", -rail.scrollLeft + "px");
  });
});
diffOutput.addEventListener("wheel", event => {
  if (diffOutput.hasAttribute("data-wrap") || Math.abs(event.deltaX) <= Math.abs(event.deltaY)) return;
  const bounds = diffHeader.getBoundingClientRect();
  const split = bounds.left + bounds.width * diffSplit / 100;
  diffScrollbars[event.clientX < split ? 0 : 1].scrollLeft += event.deltaX * (event.deltaMode === 1 ? 16 : 1);
  event.preventDefault();
}, { passive: false });

function sideBySide(diff) {
  const view = document.createDocumentFragment();
  let left = [], right = [], before, after;
  const columns = [0, 0];
  function cell(entry, style, index) {
    const item = create("div", "diff-cell " + (entry ? style : "diff-empty"));
    if (entry) {
      columns[index] = Math.max(columns[index], entry[1].replace(/\t/g, "    ").length);
      item.append(create("span", "diff-line-number", String(entry[0])),
        create("code", "diff-code", entry[1] || "\u00a0"));
    }
    return item;
  }
  function row(original, changed, oldStyle, newStyle) {
    const element = create("div", "diff-row");
    element.append(cell(original, oldStyle ?? "", 0), cell(changed, newStyle ?? "", 1));
    view.append(element);
  }
  function flush() {
    for (let i = 0; i < Math.max(left.length, right.length); i++) {
      row(left[i], right[i], "diff-delete", "diff-add");
    }
    left = [];
    right = [];
  }
  const lines = diff.replace(/\n$/, "").split("\n");
  for (const line of lines.slice(0, diffLimit)) {
    const match = line.match(/^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/);
    if (match) {
      flush();
      before = Number(match[1]);
      after = Number(match[2]);
      view.append(create("div", "diff-heading", line));
    } else if (before !== undefined) {
      const text = line.slice(1);
      if (line.startsWith("-")) left.push([before++, text]);
      else if (line.startsWith("+")) right.push([after++, text]);
      else if (line.startsWith(" ")) {
        flush();
        row([before++, text], [after++, text]);
      } else if (line.startsWith("\\")) {
        flush();
        view.append(create("div", "diff-heading", line.slice(2)));
      }
    }
  }
  flush();
  return { view, columns, truncated: lines.length > diffLimit };
}

async function showDiff(path) {
  const ticket = ++reviewRequest;
  reviewPath = path;
  reviewReady = false;
  updateReviewCodeButton();
  clearReviewLaunch();
  for (const entry of fileList.children) {
    if (entry.dataset.path === path) entry.setAttribute("aria-current", "true");
    else entry.removeAttribute("aria-current");
  }
  el("review-path").textContent = path;
  el("review-path").title = path;
  diffLines.replaceChildren();
  displayError("review-status", "Loading diff…");
  try {
    const response = await invoke("changes", changeQuery({ ...reviewLocation, path }));
    if (ticket !== reviewRequest) return;
    verifyReviewScope(response);
    const { diff, truncated, base } = response;
    const result = sideBySide(diff ?? "");
    const hasText = result.view.childNodes.length > 0;
    diffLines.replaceChildren(result.view);
    diffSides.forEach((side, index) => {
      diffComparison.style.setProperty("--diff-" + side + "-width", Math.min(result.columns[index] + 6, 8192) + "ch");
      diffScrollbars[index].scrollLeft = 0;
    });
    el("review-base").textContent = base ?? "Git HEAD";
    reviewReady = true;
    updateReviewCodeButton();
    if (spatial()) invoke("rememberReviewPath", { host: reviewLocation.host, path }).catch(() => {});
    diffOutput.scrollTop = 0;
    displayError("review-status", truncated || result.truncated ? "Showing part of this diff." :
      !hasText ? (/^Binary/m.test(diff ?? "") ? "This file has no text preview." : "No text changes in this file.") :
        moreChanges ? "Showing the first 500 changed files." : null);
  } catch (error) {
    if (ticket === reviewRequest) displayError("review-status", error);
  }
}
async function refreshReview() {
  const ticket = ++reviewRequest;
  const previous = reviewPath || reviewLocation.path;
  reviewContext = undefined;
  reviewPath = "";
  reviewReady = false;
  updateReviewCodeButton();
  clearReviewLaunch();
  fileList.inert = true;
  fileList.replaceChildren();
  diffLines.replaceChildren();
  el("review-path").textContent = el("review-path").title = "";
  el("review-scope-detail").textContent = "";
  updateReviewGitHub();
  el("review-refresh").disabled = true;
  displayError("review-status", "Loading changes…");
  let path;
  try {
    const response = await invoke("changes", changeQuery({
      host: reviewLocation.host, session: reviewLocation.session,
    }));
    if (ticket !== reviewRequest) return;
    verifyReviewScope(response);
    const { files, truncated, base, githubURL, context, project } = response;
    reviewContext = context;
    el("review-scope-detail").textContent = base;
    el("review-scope-detail").title = project ?? "";
    updateReviewGitHub(githubURL);
    moreChanges = truncated;
    el("review-base").textContent = base ?? "Git HEAD";
    renderReviewFiles(files);
    if (files.length) {
      path = files.some(file => file.path === previous) ? previous : files[0].path;
    } else {
      reviewPath = "";
      el("review-path").textContent = el("review-path").title = "";
      diffLines.replaceChildren();
      displayError("review-status", "No changed files against " + (base ?? "Git HEAD") + ".");
    }
  } catch (error) {
    if (ticket !== reviewRequest) return;
    updateReviewGitHub();
    diffLines.replaceChildren();
    displayError("review-status", error);
  } finally {
    if (ticket === reviewRequest) {
      el("review-refresh").disabled = false;
      fileList.inert = false;
    }
  }
  if (path) await showDiff(path);
}
el("review-refresh").onclick = refreshReview;
async function presentReview(location, inPlace = false) {
  reviewLocation = location;
  reviewScope = "task";
  reviewContext = undefined;
  for (const control of el("review-scopes").children) {
    control.setAttribute("aria-pressed", String(control.dataset.scope === reviewScope));
  }
  inlineReview = inPlace;
  const root = document.documentElement;
  root.dataset.review = "true";
  root.toggleAttribute("data-inline-review", inPlace);
  el("review-session").textContent = shortHost(location.host) + " / " + location.name;
  el("workspace").hidden = el("empty").hidden = true;
  el("review").hidden = false;
  el("review-glass").hidden = !supportsReviewGlass() || inPlace;
  el("review-wrap").checked = ios() || ipad();
  diffOutput.toggleAttribute("data-wrap", el("review-wrap").checked);
  setDiffSplit(50);
  reviewCode.hidden = !supportsCodeReview;
  updateReviewGitHub();
  reviewPath = "";
  el("review-path").textContent = el("review-path").title = "";
  fileList.replaceChildren();
  diffLines.replaceChildren();
  await refreshReview();
}
el("review-close").onclick = () => {
  if (!inlineReview) {
    invoke("closeReview").catch(error => displayError("review-status", error));
    return;
  }
  reviewRequest++;
  reviewLocation = undefined;
  inlineReview = false;
  delete document.documentElement.dataset.review;
  delete document.documentElement.dataset.inlineReview;
  el("review").hidden = true;
  renderSessions();
  refresh();
};
el("review-glass").onclick = () => setDisplay("reviewGlass", !display.reviewGlass);
el("review-wrap").onchange = event => diffOutput.toggleAttribute("data-wrap", event.target.checked);

const notifications = el("notifications");
function showNotifications(enabled) {
  notifications.hidden = typeof enabled !== "boolean";
  notifications.setAttribute("aria-pressed", String(!!enabled));
  notifications.textContent = enabled ? "Notifications on" : "Notifications off";
}
notifications.onclick = async () => {
  notifications.disabled = true;
  try {
    showNotifications(await invoke("setNotifications", {enabled: notifications.getAttribute("aria-pressed") !== "true"}));
  } catch (error) { notice(error); }
  finally { notifications.disabled = false; }
};
const sessionPicker = el("session-picker");
const helpDialog = el("help-dialog");
const interfaceVersion = document.querySelector('meta[name="mercury-remote-interface"]').content;
el("help-web-version").textContent = interfaceVersion;
window.mercuryShowHelp = () => {
  if (sessionPicker.open) {
    sessionPicker.open = false;
    sessionPicker.querySelector("summary").focus();
  }
  if (!helpDialog.open) helpDialog.showModal();
  if (ios()) invoke("carMicStatus").then(value => {
    el("car-mic-status").textContent = value;
  }).catch(error => displayError("car-mic-status", error));
  return true;
};
el("workspace-help").onclick = el("review-help").onclick = window.mercuryShowHelp;
el("help-close").onclick = () => helpDialog.close();
el("refresh-sessions").onclick = async event => {
  const control = event.currentTarget;
  const label = control.lastElementChild;
  control.disabled = true;
  label.textContent = "Refreshing…";
  try {
    await scanInFlight;
    await scan();
  } finally {
    control.disabled = false;
    label.textContent = "Refresh sessions";
  }
};
document.addEventListener("pointerdown", event => {
  if (!sessionPicker.contains(event.target)) sessionPicker.open = false;
});
sessionPicker.addEventListener("keydown", event => {
  if (event.key !== "Escape") return;
  sessionPicker.open = false;
  sessionPicker.querySelector("summary").focus();
});
el("host-form").onsubmit = async event => {
  event.preventDefault();
  const button = el("connect");
  button.disabled = true;
  displayError("host-error", null);
  try {
    await invoke("save", { host: el("address").value });
    event.target.reset();
    el("hosts-dialog").close();
    await syncHosts();
    renderHosts();
    renderSessions();
    await scan();
  } catch (error) { displayError("host-error", error); }
  finally { button.disabled = false; }
};

async function start() {
  try {
    const settings = await invoke("workspaceSettings");
    el("online-speech").checked = settings.onlineSpeech === true;
    el("phone-mic").checked = settings.phoneMic === true;
    showNotifications(settings.notifications);
    const { version, build } = settings.appInfo ?? {};
    if (version) el("help-app-version").textContent = build ? version + " (build " + build + ")" : version;
    const versionMessage = el("help-version-message");
    if (version !== interfaceVersion) {
      versionMessage.hidden = false;
      versionMessage.textContent = version ? "The app and interface versions differ. Rebuild from the same revision." :
        "The app version is unavailable here. Rebuild Mercury Remote to display it.";
    }
    cutoffControls = settings.cutoffControls === true;
    supportsReviewWindow = settings.reviewWindow === true;
    supportsCodeReview = settings.vscodeReview ?? !(ios() || ipad() || spatial());
    showDesktopAction(settings.githubDesktopInstalled);
    autoLaunchImmersive = settings.immersiveWorkspace === true && settings.immersiveAutoLaunch === true;
    if (settings.arcPanel) document.documentElement.dataset.arcPanel = "true";
    window.mercuryDisplayChanged(settings.display);
    if (settings.review) {
      await presentReview(settings.review);
      return;
    }
    if (settings.controls) {
      controlLocation = settings.controls;
      const { host, session, name } = controlLocation;
      document.documentElement.dataset.controls = "true";
      window.mercuryImmersiveChanged(settings.immersiveActive);
      selectSession({ host, id: session, name, key: host + "|" + session });
      el("workspace").hidden = false;
      el("empty").hidden = true;
      return;
    }
    if (settings.pane) {
      detachedPanel = settings.pane;
      const { host, session, name, pane } = detachedPanel;
      const key = host + "|" + session;
      document.documentElement.dataset.detached = "true";
      pref(key).paneState.set(pane, settings.state);
      selectSession({ host, id: session, name, key });
      el("workspace").hidden = false;
      el("empty").hidden = true;
      return;
    }
    if (spatial()) {
      document.documentElement.dataset.mainSpatial = "true";
      window.mercuryImmersiveChanged(settings.immersiveActive);
      const preferred = settings.preferredSession;
      if (preferred) preferredSessionKey = preferred.host + "|" + preferred.session;
    }
    for (const panel of settings.detached ?? []) pref(panel.host + "|" + panel.session).detached.add(panel.pane);
    await syncHosts();
    renderHosts();
    renderSessions();
    if (hostState.size === 0) showHosts();
    await scan();
  } catch (error) { el("empty-message").textContent = error.message ?? String(error); }
}
window.mercuryForeground = () => {
  if (!document.hidden) {
    scan();
    refresh();
  }
};
document.addEventListener("visibilitychange", window.mercuryForeground);
window.addEventListener("focus", window.mercuryForeground);
setInterval(scan, 4000);
setInterval(refresh, 750);
start();

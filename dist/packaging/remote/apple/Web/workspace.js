"use strict";

const paths = {
  server: "M4 5h16v6H4zM4 13h16v6H4zM7 8h1m-1 8h1m5-8h4m-4 8h4",
  terminal: "M3 5h18v14H3zM7 9l3 3-3 3m6 0h4",
  folder: "M3 6h6l2 3h10v10H3z",
  file: "M6 3h8l4 4v14H6zM14 3v5h4m-9 5h6m-6 4h6",
  close: "M6 6l12 12M18 6 6 18",
  plus: "M12 5v14M5 12h14",
  agent: "M5 8h14v11H5zM12 8V4m-2 0h4M8 12h1m6 0h1m-7 4h6",
  lead: "m12 3 2.8 5.7 6.2.9-4.5 4.4 1 6.2-5.5-2.9-5.5 2.9 1-6.2L3 9.6l6.2-.9z",
  live: "M2 12h4l3-7 4 14 3-7h6",
  panel: "M3 5h18v14H3zm0 5h18m-9 0v9",
  keyboard: "M3 6h18v12H3zM6 10h1m2 0h1m2 0h1m2 0h1m2 0h.1M6 14h1m3 0h5m3 0h.1",
  history: "M3 12a9 9 0 1 1 3 6m-3-6V7m0 5h5m4-5v5l3 2",
  refresh: "M20 9a8 8 0 1 0 1 5m-1-10v5h-5",
  arrow: "M14 5l-7 7 7 7",
};
const roleLabels = {
  symi: ["Symi", "agent"], "claude-code": ["Claude Code", "agent"], codex: ["Codex", "agent"],
  "mercury-panel": ["Status", "panel"], "mercury-live": ["Live feed", "live"], terminal: ["Terminal", "terminal"],
};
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
const hostState = new Map();
const paneNodes = new Map();
const preferences = new Map();
let selected, activePane, metadata, layoutSignature, assetPath = "", assetsOpen = false;
let scanRunning = false, snapshotRunning = false, pendingSnapshot = false, fileTicket = 0;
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
  for (const { address, needsToken } of hosts) {
    if (hostState.get(address)?.needsToken === needsToken) continue;
    hostState.set(address, { needsToken, sessions: [], status: needsToken ? "Access token required" : "Connecting…" });
  }
  for (const address of hostState.keys()) if (!addresses.has(address)) hostState.delete(address);
}
async function scan() {
  if (scanRunning || document.hidden) return;
  scanRunning = true;
  try {
    await syncHosts();
    await Promise.all([...hostState].map(async ([host, model]) => {
      if (model.needsToken) return;
      try {
        const { sessions } = await invoke("sessions", { host });
        model.sessions = sessions;
        model.status = sessions.length === 1 ? "1 session" : sessions.length + " sessions";
        model.offline = false;
      } catch (error) {
        model.status = error.message ?? String(error);
        model.offline = true;
      }
    }));
    renderHosts();
    renderSessions();
  } catch (error) {
    if (selected) notice(error);
    else el("empty-message").textContent = error.message ?? String(error);
  } finally {
    scanRunning = false;
  }
}
function renderHosts() {
  const list = el("host-list");
  const signature = JSON.stringify([...hostState].map(([host, model]) => [host, model.status, model.needsToken]));
  if (list.dataset.signature === signature) return;
  list.dataset.signature = signature;
  list.replaceChildren();
  for (const [host, model] of hostState) {
    const row = create("div", "host-item");
    const text = create("div");
    text.append(create("strong", "", new URL(host).host), create("small", "", model.status));
    row.append(symbol("server"), text);
    if (model.needsToken) row.append(button("Connect", null, () => showHosts(host), "button"));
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
function renderSessions() {
  const nav = el("sessions");
  const tabs = [...hostState].flatMap(([host, model]) =>
    model.sessions.map(session => ({ ...session, host, offline: model.offline, key: host + "|" + session.id })));
  if (!tabs.some(item => item.key === selected?.key)) {
    selectSession(tabs.find(item => !item.offline) ?? tabs[0]);
  }
  const signature = JSON.stringify(tabs.map(tab => [tab.key, tab.name, tab.offline, tab.key === selected?.key]));
  if (nav.dataset.signature !== signature) {
    nav.dataset.signature = signature;
    nav.replaceChildren(...tabs.map(tab => {
      const node = button(tab.name + " on " + shortHost(tab.host), "terminal", () => {
        selectSession(tab);
        renderSessions();
        nav.querySelector("[aria-selected=true]")?.focus();
      }, "tab");
      node.append(create("span", "", shortHost(tab.host) + " / " + tab.name));
      node.setAttribute("role", "tab");
      node.setAttribute("aria-controls", "workspace");
      node.setAttribute("aria-selected", String(selected?.key === tab.key));
      node.dataset.offline = String(!!tab.offline);
      return node;
    }));
  }
  el("empty").hidden = !!selected;
  el("workspace").hidden = !selected;
  el("assets-toggle").disabled = !selected;
  if (!selected) {
    const online = [...hostState.values()].some(model => !model.needsToken && !model.offline && model.status !== "Connecting…");
    const saved = lockedHost();
    el("empty-hosts").lastElementChild.textContent = saved ? "Connect host" : "Add host";
    el("empty-title").textContent = !hostState.size ? "Connect to Mercury" :
      online ? "No Mercury sessions" : saved ? "Connect to Mercury" : "Waiting for Mercury";
    el("empty-message").textContent = !hostState.size ? "Add a Mercury host using its Tailscale name." :
      online ? "Start Mercury on a connected host. Sessions appear here automatically." :
        saved ? "Enter the access token for your saved host." : "Check the host and relay in Hosts.";
    setConnection(online ? "Connected" : hostState.size ? "Waiting" : "Disconnected",
      online ? "online" : hostState.size ? "warning" : "");
  }
}
function setConnection(label, status) {
  el("connection").className = "connection " + status;
  el("connection").lastElementChild.textContent = label;
}
function selectSession(session) {
  if (selected?.key === session?.key) return;
  selected = session;
  activePane = undefined;
  metadata = undefined;
  layoutSignature = undefined;
  paneNodes.clear();
  el("grid").replaceChildren();
  el("panels").replaceChildren();
  el("lead").replaceChildren();
  el("agents").replaceChildren();
  notice(null);
  assetPath = "";
  if (session) {
    el("project").textContent = session.project || session.name;
    el("host").textContent = new URL(session.host).host;
    setConnection("Connecting…", "warning");
    refresh();
    if (assetsOpen) loadAssets();
  } else setAssets(false);
}

function pref() {
  if (!preferences.has(selected.key)) preferences.set(selected.key, { split: [66, 50, 50], history: new Set() });
  return preferences.get(selected.key);
}
async function refresh() {
  if (!selected || document.hidden) return;
  if (snapshotRunning) {
    pendingSnapshot = true;
    return;
  }
  snapshotRunning = true;
  const session = selected;
  const query = { host: session.host, session: session.id };
  if (pref().history.size > 0) query.history = "1";
  if (ios() && activePane) query.pane = activePane;
  try {
    const data = await invoke("snapshot", query);
    if (session !== selected) return;
    setConnection("Live", "online");
    renderWorkspace(data);
  } catch (error) {
    if (session !== selected) return;
    setConnection("Reconnecting", "warning");
    for (const pane of paneNodes.values()) pane.screen.setAttribute("aria-disabled", "true");
    if (query.pane && (error.message ?? String(error)).includes("Pane is no longer available")) activePane = undefined;
    notice(error);
  } finally {
    snapshotRunning = false;
    if (pendingSnapshot) {
      pendingSnapshot = false;
      refresh();
    }
  }
}

function setActive(pane) {
  if (activePane === pane) return;
  activePane = pane;
  showMobilePanel();
  refresh();
}
function showMobilePanel() {
  if (!ios()) return;
  for (const [id, node] of paneNodes) node.panel.hidden = id !== activePane;
  for (const row of el("grid").querySelectorAll(".pane-row")) {
    row.hidden = ![...row.querySelectorAll(".pane")].some(panel => !panel.hidden);
  }
  for (const node of el("panels").children) node.setAttribute("aria-selected", String(node.dataset.pane === activePane));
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
  grid.replaceChildren();
  paneNodes.clear();
  const rows = [];
  for (const pane of panes) {
    if (!rows.length || rows.at(-1)[0].top !== pane.top) rows.push([]);
    rows.at(-1).push(pane);
  }
  const rowViews = rows.map((panes, i) => {
    const row = create("div", "pane-row");
    const panels = panes.map(makePane);
    row.append(...panels);
    if (panels.length === 2) {
      row.insertBefore(adjustable(row, ...panels, "x", i + 1, "Resize panels in row " + (i + 1)), panels[1]);
    } else for (const panel of panels) panel.style.flex = "1 1 0";
    return row;
  });
  grid.append(...rowViews);
  if (rowViews.length === 2) {
    grid.insertBefore(adjustable(grid, ...rowViews, "y", 0, "Resize top and bottom rows"), rowViews[1]);
  } else for (const row of rowViews) row.style.flex = "1 1 0";
  el("panels").replaceChildren(...panes.map(pane => {
    const [label, icon] = agent(pane.role);
    const tab = button(label, icon, () => setActive(pane.id), "tab");
    tab.append(create("span", "", label));
    tab.dataset.pane = pane.id;
    tab.setAttribute("role", "tab");
    return tab;
  }));
}
function makePane(pane) {
  const [label, icon] = agent(pane.role);
  const panel = create("section", "pane");
  const header = create("header", "pane-head");
  const name = create("div", "pane-name");
  name.append(symbol(icon), create("strong", "", label));
  const status = create("div", "status");
  status.append(create("i"), create("span"));
  const screen = create("pre", "terminal");
  screen.tabIndex = 0;
  screen.setAttribute("aria-label", label + " terminal");
  screen.addEventListener("keydown", event => {
    if (event.isComposing || event.metaKey || (event.altKey && !event.ctrlKey)) return;
    if (event.key === "Escape" && event.shiftKey) { screen.blur(); return; }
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
    send(pane.id, data).catch(notice);
  });
  screen.addEventListener("paste", event => {
    const text = event.clipboardData?.getData("text/plain");
    if (!text) return;
    event.preventDefault();
    send(pane.id, { text }).catch(notice);
  });
  const history = button("Toggle scrollback", "history", () => {
    const set = pref().history;
    if (set.has(pane.id)) set.delete(pane.id); else set.add(pane.id);
    history.setAttribute("aria-pressed", String(set.has(pane.id)));
    refresh();
  });
  history.setAttribute("aria-pressed", String(pref().history.has(pane.id)));
  const write = button("Write to " + label, "keyboard", () => showInput(pane.id));
  const keys = create("div", "keys");
  const controls = [["Esc", "Escape"], ["Tab", "Tab"], ["↑", "Up"], ["↓", "Down"], ["←", "Left"],
    ["→", "Right"], ["⌫", "BSpace"], ["Enter", "Enter"], ["Ctrl+C", "C-c"], ["Ctrl+D", "C-d"]];
  for (const [mark, key] of controls) keys.append(button(mark, null,
    () => send(pane.id, { key }).catch(notice), ""));
  header.append(name, status, history, write);
  panel.append(header, screen, keys);
  paneNodes.set(pane.id, { panel, status, screen, keys, write });
  return panel;
}

function renderWorkspace(snapshot) {
  metadata = snapshot;
  const { panes, lead, preferred } = snapshot;
  if (!panes.some(pane => pane.id === activePane)) {
    activePane = (panes.find(pane => pane.role === (preferred || lead)) ?? panes[0])?.id;
  }
  const signature = JSON.stringify(panes.map(pane => [pane.id, pane.role, pane.top, pane.left]));
  if (signature !== layoutSignature) {
    layoutSignature = signature;
    drawPanes(panes);
  }
  showMobilePanel();
  const agentCount = panes.filter(pane => ["symi", "codex", "claude-code"].includes(pane.role) &&
    pane.status === "Running").length;
  el("agents").replaceChildren(symbol("agent"), document.createTextNode(agentCount + " running"));
  el("lead").replaceChildren(...(lead ? [symbol("lead"), document.createTextNode(agent(lead)[0] + " lead")] : []));
  for (const pane of panes) {
    const view = paneNodes.get(pane.id);
    view.status.className = "status " + pane.status.toLowerCase();
    view.status.title = pane.command || pane.status;
    view.status.lastElementChild.textContent = pane.status;
    view.screen.setAttribute("aria-disabled", String(pane.dead));
    view.write.disabled = pane.dead;
    for (const control of view.keys.children) control.disabled = pane.dead;
    if (typeof pane.screen !== "string") continue;
    const history = pref().history.has(pane.id);
    const lines = pane.screen.replace(/\n$/, "").split("\n");
    const output = history ? lines : lines.slice(-pane.height);
    const cursorRow = output.length - pane.height + pane.y;
    const signature = JSON.stringify([output, pane.x, cursorRow]);
    if (signature === view.signature || (window.getSelection()?.toString() &&
        view.screen.contains(window.getSelection().anchorNode))) continue;
    view.signature = signature;
    const distanceFromBottom = view.screen.scrollHeight - view.screen.scrollTop - view.screen.clientHeight;
    const scroll = view.screen.scrollTop;
    view.screen.replaceChildren(terminalText(output, cursorRow, pane.x));
    view.screen.scrollTop = history && distanceFromBottom > 12 ? scroll : view.screen.scrollHeight;
  }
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
  const codes = (sequence || "0").replaceAll(":", ";").split(";").map(Number);
  for (let i = 0; i < codes.length; i++) {
    const code = codes[i];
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
      const mode = codes[++i], target = code === 38 ? "fg" : "bg";
      if (mode === 5) state[target] = indexedColor(codes[++i]);
      if (mode === 2) {
        const rgb = codes.slice(i + 1, i + 4);
        i += 3;
        if (rgb.length === 3 && rgb.every(channel => Number.isInteger(channel) && channel >= 0 && channel < 256)) {
          state[target] = "rgb(" + rgb.join(",") + ")";
        }
      }
    }
    if (code === 22) state.faint = false;
  }
}
function terminalText(lines, cursorRow, cursorColumn) {
  const fragment = document.createDocumentFragment();
  const state = {};
  lines.forEach((line, row) => {
    let column = 0;
    const tokens = line.split(/(\x1b\[[0-9;:]*m|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[[0-?]*[ -/]*[@-~]|\x1b[()][A-Za-z])/g);
    const add = (text, cursor = false) => {
      if (!text) return;
      if (!cursor && !Object.values(state).some(Boolean)) { fragment.append(text); return; }
      const span = create("span", cursor ? "cursor" : "", text);
      const fg = state.fg || "#dddeda", bg = state.bg || "#121617";
      if (state.reverse || state.fg) span.style.color = state.reverse ? bg : fg;
      if (state.reverse || state.bg) span.style.backgroundColor = state.reverse ? fg : bg;
      if (state.bold) span.style.fontWeight = "bold";
      if (state.faint) span.style.opacity = ".65";
      if (state.italic) span.style.fontStyle = "italic";
      if (state.underline) span.style.textDecoration = "underline";
      fragment.append(span);
    };
    for (const token of tokens) {
      if (token.startsWith("\x1b")) {
        const sgr = /^\x1b\[([0-9;:]*)m$/.exec(token);
        if (sgr) applySGR(state, sgr[1]);
        continue;
      }
      const clean = token.replace(/[\x00-\x08\x0b-\x1f\x7f]/g, "");
      const chars = Array.from(clean);
      if (row === cursorRow && cursorColumn >= column && cursorColumn < column + chars.length) {
        const index = cursorColumn - column;
        add(chars.slice(0, index).join(""));
        add(chars[index], true);
        add(chars.slice(index + 1).join(""));
      } else add(clean);
      column += chars.length;
    }
    if (row === cursorRow && cursorColumn >= column && cursorColumn - column < 500) {
      add(" ".repeat(cursorColumn - column));
      add(" ", true);
    }
    if (row < lines.length - 1) fragment.append("\n");
  });
  return fragment;
}

const inputQueues = new Map();
function send(pane, input, session = selected) {
  if (!session) return Promise.reject(new Error("Select a Mercury session."));
  const key = session.key + "|" + pane;
  const prior = inputQueues.get(key) ?? Promise.resolve();
  const request = prior.catch(() => {}).then(() => invoke("input", { host: session.host, session: session.id, pane, input }));
  inputQueues.set(key, request);
  const finish = () => {
    if (inputQueues.get(key) === request) inputQueues.delete(key);
    refresh();
  };
  request.then(finish, finish);
  return request;
}
let inputTarget;
function showInput(pane) {
  inputTarget = { pane, session: selected };
  const role = metadata.panes.find(item => item.id === pane)?.role;
  el("input-target").textContent = agent(role)[0] + " · " + selected.name;
  el("input-text").value = "";
  displayError("input-error", null);
  el("input-dialog").showModal();
  el("input-text").focus();
}
el("input-close").onclick = () => el("input-dialog").close();
el("input-form").onsubmit = async event => {
  event.preventDefault();
  const form = event.currentTarget, submitter = event.submitter, target = inputTarget;
  for (const control of form.querySelectorAll("button")) control.disabled = true;
  try {
    await send(target.pane, { text: el("input-text").value, enter: submitter?.value === "submit" }, target.session);
    el("input-dialog").close();
  } catch (error) { displayError("input-error", error); }
  finally { for (const control of form.querySelectorAll("button")) control.disabled = false; }
};

function setAssets(open) {
  assetsOpen = open;
  el("assets").hidden = !open;
  el("assets-toggle").setAttribute("aria-expanded", String(open));
  if (open) loadAssets();
}
async function loadAssets(path = assetPath) {
  if (!selected) return;
  const session = selected, ticket = ++fileTicket;
  assetPath = path;
  const breadcrumb = el("asset-path"), list = el("asset-list");
  breadcrumb.replaceChildren(button("Assets", "folder", () => loadAssets("")));
  if (path) {
    const index = path.lastIndexOf("/");
    breadcrumb.append(button("Up one folder", "arrow", () => loadAssets(index < 0 ? "" : path.slice(0, index))));
    if (index >= 0) breadcrumb.append(create("span", "", path.slice(index + 1)));
  }
  list.replaceChildren(create("p", "", "Loading…"));
  try {
    const response = await invoke("assets", { host: session.host, session: session.id, path });
    if (ticket !== fileTicket || selected !== session) return;
    if (!response.entries.length) {
      list.replaceChildren(create("p", "", path ? "This folder is empty." : "This session has no shared asset folders."));
      return;
    }
    list.replaceChildren(...response.entries.map(item => {
      const row = button(item.name, item.directory ? "folder" : "file", async () => {
        if (item.directory) loadAssets(item.path);
        else {
          row.disabled = true;
          try { await invoke("preview", { host: session.host, session: session.id, path: item.path }); }
          catch (error) { notice(error); }
          finally { row.disabled = false; }
        }
      }, "asset-item");
      row.append(create("span", "", item.name));
      if (item.size !== null && item.size !== undefined) {
        const amount = new Intl.NumberFormat(undefined, { maximumFractionDigits: 1 }).format(
          item.size < 1024 ? item.size : item.size < 1048576 ? item.size / 1024 : item.size / 1048576);
        row.append(create("small", "", amount + (item.size < 1024 ? " B" : item.size < 1048576 ? " KB" : " MB")));
      }
      return row;
    }));
    if (response.truncated) list.append(create("p", "", "Showing the first 2,000 items."));
  } catch (error) {
    if (ticket === fileTicket && selected === session) list.replaceChildren(create("p", "", error.message ?? String(error)));
  }
}

function lockedHost() {
  return [...hostState].find(([, model]) => model.needsToken)?.[0];
}
function showHosts(host) {
  if (!el("hosts-dialog").open) el("hosts-dialog").showModal();
  if (host) {
    el("address").value = host;
    el("token").value = "";
    displayError("host-error", null);
    el("token").focus();
  } else el("address").focus();
}
el("hosts-close").onclick = () => el("hosts-dialog").close();
el("hosts-dialog").addEventListener("close", () => {
  el("token").value = "";
  displayError("host-error", null);
});
el("hosts-toggle").onclick = () => showHosts();
el("empty-hosts").onclick = () => showHosts(lockedHost());
el("assets-toggle").onclick = () => setAssets(!assetsOpen);
el("assets-close").onclick = () => setAssets(false);
el("assets-refresh").onclick = () => loadAssets();
el("host-form").onsubmit = async event => {
  event.preventDefault();
  const button = el("connect");
  button.disabled = true;
  displayError("host-error", null);
  try {
    await invoke("save", { host: el("address").value, token: el("token").value });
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
    await syncHosts();
    renderHosts();
    renderSessions();
    if ([...hostState.values()].every(model => model.needsToken)) showHosts(lockedHost());
    await scan();
  } catch (error) { el("empty-message").textContent = error.message ?? String(error); }
}
document.addEventListener("visibilitychange", () => { if (!document.hidden) { scan(); refresh(); } });
setInterval(scan, 4000);
setInterval(refresh, 950);
start();

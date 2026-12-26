"use strict";

const byId = id => document.getElementById(id);
const names = {"claude-code": "Claude Code", codex: "Codex", symi: "Symi"};
const state = byId("state");
let sessions = [], current = 0, updated = 0;
let refreshing = false, touch;

function meter(label, reading) {
  const row = document.createElement("label");
  const number = document.createElement("output");
  const bar = document.createElement("meter");
  row.append(label, number, bar);
  bar.max = 100;
  bar.value = reading?.percent ?? 0;
  bar.className = number.className = reading?.level || "";
  number.textContent = reading ? reading.percent + "%" : "Unavailable";
  return row;
}

function panel(agent, lead) {
  const card = byId("panel").content.firstElementChild.cloneNode(true);
  card.querySelector("h2").textContent = names[agent.role];
  const badge = card.querySelector("small");
  badge.hidden = !lead;
  badge.textContent = "Lead";
  const status = card.querySelector("b");
  status.textContent = agent.status;
  if (agent.status === "Running") status.className = "running";
  if (["Input locked", "Frozen"].includes(agent.status)) status.className = "red";
  card.querySelector(".usage").append(meter("6-hour limit", agent.total), meter("Rate limit", agent.rate));
  card.querySelector(".question").hidden = !agent.question;
  const reply = card.querySelector("p");
  reply.hidden = !agent.reply;
  reply.textContent = agent.reply || "";
  return card;
}

function render(empty = "No active sessions") {
  const item = sessions[current];
  byId("next").disabled = byId("back").disabled = sessions.length < 2;
  byId("name").textContent = item?.name || empty;
  byId("host").textContent = item?.host || "";
  const position = byId("position");
  position.replaceChildren();
  if (sessions.length > 7) position.textContent = (current + 1) + " / " + sessions.length;
  else sessions.forEach((_, i) => {
    const dot = document.createElement("i");
    if (i === current) dot.className = "active";
    position.append(dot);
  });
  const signal = byId("signal");
  signal.hidden = !item?.signal;
  signal.className = item?.signal === "ALARM" ? "red" : "";
  signal.textContent = item?.signal ? item.signal + " · Check Mercury Remote" : "";
  const cards = byId("agents");
  cards.replaceChildren();
  if (!item) return;
  for (const agent of item.agents) cards.append(panel(agent, agent.role === item.lead));
  if (!item.agents.length) cards.textContent = "No agents available";
}

function move(direction) {
  if (sessions.length < 2) return;
  current = (current + direction + sessions.length) % sessions.length;
  render();
}

function clearDashboard(reason) {
  sessions = [];
  updated = current = 0;
  state.className = "yellow";
  state.textContent = reason;
  render("Status unavailable");
}

function stale(stamp) {
  return !Number.isFinite(stamp) || Math.abs(Date.now() - stamp * 1000) > 60000;
}

async function refresh() {
  if (refreshing || document.hidden) return;
  refreshing = true;
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 6000);
  try {
    const response = await fetch("status.json", {cache: "no-store", signal: controller.signal});
    if (!response.ok) throw new Error("Status unavailable");
    const data = await response.json();
    if (document.hidden) return;
    if (stale(data.updated)) return clearDashboard("Out of date");
    const key = sessions[current]?.key;
    sessions = data.sessions;
    current = Math.max(0, sessions.findIndex(item => item.key === key));
    updated = data.updated;
    state.className = data.failures ? "yellow" : "live";
    state.textContent = data.failures ? "Partial update" :
      "Updated " + new Date(updated * 1000).toLocaleTimeString([], {hour: "2-digit", minute: "2-digit"});
    render(data.failures ? "Relay unavailable" : undefined);
  } catch {
    clearDashboard("Disconnected");
  } finally {
    clearTimeout(timeout);
    refreshing = false;
  }
}

byId("refresh").onclick = refresh;
byId("back").onclick = () => move(-1);
byId("next").onclick = () => move(1);
const main = document.querySelector("main");
main.addEventListener("touchstart", event => {
  touch = event.touches.length === 1 && !event.target.closest("button") ? event.touches[0] : null;
}, {passive: true});
main.addEventListener("touchcancel", () => { touch = null; });
main.addEventListener("touchend", event => {
  if (!touch) return;
  const end = event.changedTouches[0];
  const dx = end.clientX - touch.clientX;
  if (Math.abs(dx) > Math.max(60, Math.abs(end.clientY - touch.clientY))) move(dx < 0 ? 1 : -1);
  touch = null;
});
document.addEventListener("visibilitychange", () => {
  if (document.hidden) clearDashboard("Paused");
  else refresh();
});
setInterval(() => {
  if (updated && stale(updated)) clearDashboard("Out of date");
  refresh();
}, 10000);
refresh();

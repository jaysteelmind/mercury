"use strict";

// Serve synthetic data at the static-file boundary, with no live relay or network.
const assert = require("node:assert/strict");
const {chromium, webkit} = require(process.argv[2] || "playwright");
const agent = {role: "claude-code", status: "Running", question: true,
  total: {level: "green", percent: 42}, rate: {level: "yellow", percent: 78}};
const reviewer = {...agent, role: "codex", question: false, total: {level: "green", percent: 26},
  rate: {level: "green", percent: 8}};
const one = {key: "a", host: "mercury1", name: "Fine-tuning research", agents: [agent, reviewer], lead: agent.role};
const two = {...one, key: "b", name: "Review", signal: "ALARM",
  agents: [{...reviewer, status: "Frozen", reply: "<script>alert(1)</script>"}]};

async function check(engine, width, height) {
  const browser = await engine.launch();
  try {
    const page = await browser.newPage({viewport: {width, height}, hasTouch: true});
    page.setDefaultTimeout(4000);
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    let data = {updated: Math.floor(Date.now()/1000), failures: 0, sessions: [one, two, {...one, key: "c"}]};
    await page.route("**/*", route => {
      const request = route.request();
      assert.equal(request.method(), "GET");
      const path = new URL(request.url()).pathname;
      if (path === "/status.json") return data ? route.fulfill({json: data}) : route.abort();
      assert.ok(["/","/mark.svg","/dashboard.js","/dashboard.css"].includes(path));
      return route.fulfill({path: path === "/mark.svg" ? "apple/Web/mark.svg" :
        "tesla" + (path === "/" ? "/index.html" : path)});
    });
    await page.goto("https://display.example.org/");
    await page.waitForSelector("text=Question waiting");
    assert.equal(await page.locator("article").count(), 2);
    assert.equal(await page.locator("body").evaluate(el => el.scrollWidth <= innerWidth), true);
    if (process.env.PREVIEW && engine === chromium) await page.screenshot({path: process.env.PREVIEW});
    await page.click("#next");
    await page.waitForSelector("text=Frozen");
    assert.equal(await page.locator("p").textContent(), two.agents[0].reply);
    assert.ok(await page.isVisible("#signal"));
    data.sessions = [two, one];
    await page.click("#refresh");
    await page.waitForFunction(() => document.querySelectorAll("#position i").length === 2);
    assert.equal(await page.locator("h1").textContent(), two.name);
    await page.evaluate(() => {
      const target = document.querySelector("main");
      for (const [type, key, clientX] of [["touchstart", "touches", 180], ["touchend", "changedTouches", 70]]) {
        target.dispatchEvent(Object.assign(new Event(type), {[key]: [{clientX, clientY: 100}]}));
      }
    });
    assert.equal(await page.locator("h1").textContent(), one.name);
    data.updated -= 90;
    await page.click("#refresh");
    await page.waitForSelector("text=Out of date");
    assert.equal(await page.locator("article").count(), 0);
    data = null;
    await page.click("#refresh");
    await page.waitForSelector("text=Disconnected");
    data = {sessions: [], failures: 0, updated: Math.floor(Date.now()/1000)};
    await page.click("#refresh");
    await page.waitForSelector("text=No active sessions");
    assert.equal(await page.isDisabled("#next"), true);
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
}

(async () => {
  await check(chromium, 1200, 660);
  await check(webkit, 390, 740);
  console.log("Dashboard browser checks passed");
})();

"use strict";

// npm install playwright in a separate test directory, then pass its module path.
// Optional MERCURY_WEBKIT_EXECUTABLE selects an already-installed WebKit runner.
const assert = require("node:assert/strict");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { webkit } = require(process.argv[2] || "playwright");

(async () => {
  const browser = await webkit.launch({headless: true,
    ...(process.env.MERCURY_WEBKIT_EXECUTABLE ? {executablePath: process.env.MERCURY_WEBKIT_EXECUTABLE} : {})});
  try {
    for (const platform of ["", "ios", "ipad", "vision"]) {
      const page = await browser.newPage({viewport: platform === "ios" ? {width: 390, height: 740} :
        {width: 1100, height: 800}, hasTouch: !!platform, isMobile: platform === "ios"});
      page.setDefaultTimeout(6000);
      const errors = [];
      page.on("pageerror", error => errors.push(error.message));
      await page.addInitScript(platform => {
        window.mercuryPlatform = platform;
        window.calls = [];
        let display = {mode: "conversation", font: "", fontSize: 14, theme: "dark", revision: 0, tabletLayout: "grid"};
        const host = "https://example.tailnet.ts.net:8444", session = "$1:42:launch";
        const detached = new Map();
        const message = "A readable model reply with enough words to wrap in a narrow pane and fill a wider pane. " +
          "See https://example.org/path?q=one&next=two#section. " +
          "[PR](https://github.com/example/project/pull/12) " +
          "https://example.org/wiki/Thing_(detail). " +
          "Do not link javascript:alert(1) or file:///tmp/private or https://user:secret@example.org/ " +
          "<img src=x onerror=alert(1)>";
        window.expectedMessage = message;
        window.webkit = {messageHandlers: {mercury: {postMessage: async request => {
          calls.push(request);
          switch (request.action) {
            case "setNotifications": return request.enabled;
            case "workspaceSettings": return {display, notifications: false, cutoffControls: true, reviewWindow: true,
              ...(!platform ? {githubDesktopInstalled: location.search !== "?no-desktop"} : {}),
              ...(location.search === "?no-desktop" ? {review: {host, session, name: "Example"}} : {}),
              ...(location.search.startsWith("?pane=") ? {arcPanel: true, immersiveActive: true,
                pane: {host, session, name: "Example", pane: "%" + location.search.slice(6)}} : {}),
              ...(location.search === "?arc-review" ? {arcPanel: true, review: {host, session, name: "Example"},
                display: {...display, reviewGlass: true}} : {}),
              appInfo: {version: "0.3.57", build: "83"},
              immersiveWorkspace: platform === "vision", immersiveAutoLaunch: false};
            case "hosts": return [{address: host}];
            case "keyboardPrompt": case "voiceSelection": return true;
            case "voicePermissions": return "Speech ready.";
            case "carMicStatus": return "CarAudio · 0 buffers · silent";
            case "setPhoneMic": return request.enabled;
            case "watchSpeechPermission": return "Watch speech ready.";
            case "setOnlineSpeech": return request.enabled;
            case "assets": {
              if (window.oldAssets || !request.scope) return {entries: request.path ? [] :
                [{name: "artifacts", path: "root", directory: true}]};
              if (request.scope === "task") return {scope: "task", notice: "Missing task baseline", entries: []};
              if (request.reference) {
                if (request.reference === "/home/test/.mercury/projects/demo/notes/claude-code/report.md") {
                  return {scope: "project", reference: request.reference, entries: [
                    {name: "report.md", path: "pinned-note/report.md", folder: "claude-code"}]};
                }
                const item = {name: "DIFFERENCES.md", path: "pinned-abc/DIFFERENCES.md", folder: "h100"};
                const entries = request.reference === "/other/h100/DIFFERENCES.md" ? [item] :
                  request.reference === "DIFFERENCES.md" ? [item, {...item, folder: "docs", path: "project-abc/docs/DIFFERENCES.md"}] : [];
                return {scope: "project", reference: request.reference, entries};
              }
              const entries = ["report.md", "figure.pdf"].map((name, i) => ({
                name, path: "project-abc/docs/" + name, kind: i ? "pdf" : "markdown",
                folder: "docs", modified: 1700000000 - i, size: 4096,
              }));
              return {scope: request.scope, entries: entries.filter(entry => !request.kind || entry.kind === request.kind)};
            }
            case "preview":
              if (window.pausePreview) {
                window.pausePreview = false;
                return new Promise(resolve => { window.finishPreview = () => resolve({markdown: "# Downloaded"}); });
              }
              return request.path.endsWith(".md") ?
              {markdown: "# Report\n\n**Summary**\n\n<img src=x onerror=alert(1)>"} : true;
            case "download":
              if (window.denyDownload) throw new Error("Download unavailable");
              return true;
            case "sessions": return {sessions: [
              {id: session, signals: window.signals, name: "mercury-p-20260101-123456", project: window.projectLabel ?? "Example"},
              {id: "$2:99:other", name: "mercury-beta", project: "  "},
            ]};
            case "snapshot": return {signals: window.signals, lead: "claude-code", taskAgent: "claude-code", projectPath: "/project",
              panes: ["claude-code", "codex", "mercury-panel", "mercury-live"].map((role, index) => ({
                id: "%" + index, role, status: "Running", top: index < 2 ? 0 : 20, left: index % 2 * 60,
                dead: false, height: 20, width: 60, mouseScroll: index === 0 && !!window.fullscreen,
                screen: window.sample?.[index]?.terminal || index === 0 && window.historyScreen ||
                  message.replace("example.org/path", "exa\x1b[32mmple.org/path\x1b[0m"), reflow: true,
                usageWindowSeconds: window.legacyHost ? undefined : 21600,
                usage: index < 2 ? {total: 12345, cached: 10000, perMinute: 100} : undefined,
                messages: index < 2 ? [{id: "reply-" + index, direction: "reply", text: window.sample?.[index]?.chat || message,
                  lead: "claude-code", reviewer: "codex", at: 1700000000}, ...(index ? [] : window.added ?? [])] : undefined,
              }))};
            case "fonts": return ["monospace"];
            case "openReview": {
              const {action, ...location} = request;
              await window.presentReview(location); return {ok: true};
            }
            case "changes": {
              if (window.noTask && request.base === "task") throw Error("This task has no verified branch baseline.");
              const scope = request.base;
              const files = scope === "task" ? ["task.js"] : scope === "branch" ? ["earlier.js", "task.js"] :
                window.noEdits ? [] : ["live.js"];
              const result = {scope: window.oldRelay ? undefined : scope, context: "context-" + scope,
                project: "/project/task-worktree", base: scope === "task" ? "Task T-1 · branch start abc12345" : scope,
                files: files.map(path => ({path, status: "M"})), githubURL: "https://github.com/example/project/tree/feature/task%2B1",
                diff: "--- a/file\n+++ b/file\n@@ -1 +1 @@\n-before\n+" + scope + " after\n"};
              if (window.delayTask && scope === "task" && !request.path) {
                window.delayTask = false;
                return new Promise(resolve => {window.finishOldTask = () => resolve(result);});
              }
              return result;
            }
            case "openCodeReview": return {ok: true};
            case "openGitHub": return true;
            case "openGitHubDesktop":
              if (window.desktopError) throw Error("Desktop launch failed");
              return !window.desktopRemoved;
            case "setDisplay": display = {...display, [request.setting]: request.value, revision: display.revision + 1}; return display;
            case "detachPane": detached.set(request.pane, request); return true;
            case "redockPane": window.mercuryPanelReturned(detached.get(request.pane), detached.get(request.pane).state); return true;
            case "attachments":
              if (window.rejectUpload) throw Error("Upload refused");
              return {ok: true};
            case "input":
              if (request.input.scroll) {
                window.scrollPage = (window.scrollPage ?? 0) + (request.input.scroll === "up" ? 1 : -1);
                window.historyScreen = Array.from({length: 100}, (_, n) => "History page " + window.scrollPage + " line " + n).join("\n");
                return {ok: true, pane: {id: request.pane, screen: window.historyScreen, reflow: true, height: 20}};
              }
              if (window.failNextInput) {
                window.failNextInput = false;
                return new Promise((resolve, reject) => {window.rejectInput = () => reject(Error("Input connection failed"));});
              }
              return {ok: true};
            case "openWebLink": case "copyText": case "openSpatialWindow": case "showArc": case "rememberReviewPath": return {ok: true};
            default: throw Error("Unexpected request: " + request.action);
          }
        }}}};
      }, platform);
      const workspaceURL = pathToFileURL(path.join(__dirname, "apple/Web/index.html")).href;
      await page.goto(workspaceURL);
      const panes = page.locator("#grid .pane:visible");
      await panes.first().waitFor();
      assert.equal(await panes.count(), platform === "ios" ? 1 : 4);
      await page.waitForFunction(() => calls.some(c => c.action === "snapshot" && c.reflow.includes("%3")));
      await page.locator("#session-picker summary").click();
      const tabs = page.locator("#sessions [role=tab]");
      assert.deepEqual(await tabs.locator("strong").allTextContents(), ["Example", "mercury-beta"]);
      assert.deepEqual(await tabs.locator("small").allTextContents(), ["example", "example"]);
      assert.equal(await page.locator("#project").textContent(), "Example");
      await page.evaluate(() => { window.projectLabel = "Research Notes"; window.mercuryForeground(); });
      await page.waitForFunction(() => document.getElementById("project").textContent === "Research Notes");
      assert.equal(await tabs.first().locator("strong").textContent(), "Research Notes");
      assert.equal(await tabs.first().getAttribute("aria-selected"), "true");
      await page.locator("#notifications").click();
      assert.equal(await page.locator("#notifications").getAttribute("aria-pressed"), "true");
      await page.evaluate(() => {
        window.signals = [{id: "1", level: "ALARM", role: "codex", text: "Inspect <img src=x>"},
          {id: "2", level: "ALERT", role: "claude-code", text: "Choose a target."}];
        window.mercuryForeground();
      });
      await page.locator("#interventions button.urgent").waitFor();
      await page.locator("#sessions .signal.urgent").waitFor();
      assert.equal(await page.locator("#signal-count").textContent(), "2");
      assert.equal(await page.locator("#interventions img").count(), 0);
      await page.locator("#session-picker summary").click();
      await page.locator("#interventions button.urgent").click();
      if (platform === "ios") await page.locator('#grid [data-pane="%1"]').waitFor();
      await page.locator("#interventions button").last().click();
      await page.evaluate(() => { window.signals = []; window.mercuryForeground(); });
      await page.locator("#interventions").waitFor({state: "hidden"});
      await page.locator("#session-picker summary").click();
      await page.getByRole("button", {name: "Help & version", exact: true}).click();
      assert.ok(await page.locator("#help-dialog").isVisible());
      assert.equal(await page.locator("#voice-setup").isVisible(), platform === "ios");
      if (platform === "ios") {
        assert.ok(await page.evaluate(() => calls.some(c => c.action === "voiceSelection" &&
          c.session === "$1:42:launch" && c.host === "https://example.tailnet.ts.net:8444" &&
          c.name === "Research Notes")));
        const online = page.locator("#online-speech");
        assert.equal(await page.locator("#voice-setup > strong").first().textContent(), "CarPlay voice");
        assert.ok(await page.getByText("While parked, set up the Talk buttons", {exact: false}).isVisible());
        assert.equal(await online.isChecked(), false);
        await page.getByText("CarAudio · 0 buffers · silent", {exact:true}).waitFor();
        const phone = page.locator("#phone-mic");
        assert.equal(await phone.isChecked(), false);
        await phone.check();
        await page.getByText("iPhone microphone requested for the next turn.", {exact:true}).waitFor();
        await phone.uncheck();
        await page.getByText("Car microphone preferred.", {exact:true}).waitFor();
        await online.check();
        await page.locator("#voice-result").getByText("Online speech allowed for CarPlay messages and confirmations.").waitFor();
        await online.uncheck();
        await page.locator("#voice-result").getByText("CarPlay messages and confirmations now require on-device dictation.").waitFor();
        assert.deepEqual(await page.evaluate(() => calls.filter(c => c.action === "setOnlineSpeech").map(c => c.enabled)), [true, false]);
        await page.locator("#watch-voice-access").click();
        await page.getByText("Watch speech ready.", {exact: true}).waitFor();
        assert.ok(await page.evaluate(() => !calls.some(c => c.action === "voicePermissions")));
        await page.locator("#voice-access").click();
        await page.getByText("Speech ready.", {exact: true}).waitFor();
      }
      assert.equal(await page.locator("#help-app-version").textContent(), "0.3.57 (build 83)");
      assert.equal(await page.locator("#help-web-version").textContent(), "0.3.57");
      assert.ok(await page.locator("#help-version-message").isHidden());
      await page.getByRole("button", {name: "Close Help", exact: true}).click();
      const lead = page.locator('[data-pane="%0"]');
      assert.equal(await lead.locator(".transcript .message p").first().textContent(),
        await page.evaluate(() => expectedMessage.replace("[PR](https://github.com/example/project/pull/12)", "PR")));
      await lead.getByRole("button", {name: "Copy message", exact: true}).first().click();
      assert.equal(await page.evaluate(() => calls.filter(c => c.action === "copyText").at(-1).text), await page.evaluate(() => expectedMessage));
      const expectedURLs = ["https://example.org/path?q=one&next=two#section",
        "https://github.com/example/project/pull/12", "https://example.org/wiki/Thing_(detail)"];
      for (const agentPane of [lead, page.locator('[data-pane="%1"]')]) {
        // Phone may not have rendered the inactive agent yet.
        if (!await agentPane.locator(".transcript a").count()) continue;
        assert.deepEqual(await agentPane.locator(".transcript a").evaluateAll(nodes => nodes.map(n => n.href)), expectedURLs);
        assert.equal(await agentPane.locator(".transcript img").count(), 0);
      }
      await lead.locator(".transcript a").first().click();
      assert.equal(await page.evaluate(() => calls.filter(c => c.action === "openWebLink").at(-1).url), expectedURLs[0]);
      assert.ok(page.url().startsWith("file:"));
      await lead.locator(".transcript a").first().evaluate(node => {
        const range = document.createRange(); range.selectNodeContents(node);
        getSelection().removeAllRanges(); getSelection().addRange(range);
      });
      const opensBeforeSelection = await page.evaluate(() => calls.filter(c => c.action === "openWebLink").length);
      await lead.locator(".transcript a").first().dispatchEvent("click", {detail: 1});
      assert.equal(await page.evaluate(() => calls.filter(c => c.action === "openWebLink").length), opensBeforeSelection);
      await lead.locator(".transcript a").nth(1).dispatchEvent("click", {detail: 1});
      assert.equal(await page.evaluate(() => calls.filter(c => c.action === "openWebLink").length), opensBeforeSelection + 1);
      await page.evaluate(() => getSelection().removeAllRanges());
      await checkSentText(page, lead);
      await checkQuestionJump(page, lead, platform);
      await checkAttachments(page, lead);
      assert.match(await lead.locator(".usage-bar").innerText(), /last 6h/);
      await lead.locator(".usage-bar").click();
      assert.match(await page.locator("#usage-details").innerText(), /toolbar/);
      assert.doesNotMatch(await page.locator("#usage-details").innerText(), /12,345|10,000/);
      await page.locator("#usage-close").click();
      if (!platform) {
        await page.evaluate(() => {window.legacyHost = true;});
        await page.waitForFunction(() => document.querySelector(".usage-bar").textContent.includes("update relay"));
        await lead.locator(".usage-bar").click();
        assert.match(await page.locator("#usage-details").innerText(), /Update this host/);
        assert.ok(await page.locator("#cutoff-form").isHidden());
        await page.locator("#usage-close").click();
        await page.evaluate(() => {window.legacyHost = false;});
        await page.waitForFunction(() => document.querySelector(".usage-bar").textContent.includes("last 6h"));
      }
      const draft = lead.getByLabel("Message Claude Code", {exact: true});
      await draft.fill("Review this");
      await draft.press("Shift+Enter");
      assert.equal(await draft.inputValue(), "Review this\n");
      assert.equal(await page.evaluate(() => calls.filter(c => c.action === "input").length), 0);
      await draft.press("Enter");
      await page.waitForFunction(() => calls.some(c => c.action === "input" && c.input.text === "Review this\n" && c.input.enter));
      assert.equal(await draft.inputValue(), "");
      if (platform === "ios") {
        await draft.fill("Still editing");
        const first = await page.evaluate(() => calls.findLast(c => c.action === "keyboardPrompt").id);
        await draft.blur();
        await draft.focus();
        await page.evaluate(id => {
          const current = calls.findLast(c => c.action === "keyboardPrompt").id;
          window.mercuryKeyboardSend(id);
          document.activeElement.dispatchEvent(new CompositionEvent("compositionstart"));
          window.mercuryKeyboardSend(current);
          document.activeElement.dispatchEvent(new CompositionEvent("compositionend"));
        }, first);
        assert.equal(await page.evaluate(() => calls.filter(c => c.input?.text === "Still editing").length), 0);
        await page.evaluate(() => {
          const id = calls.findLast(c => c.action === "keyboardPrompt").id;
          window.mercuryKeyboardSend(id);
          window.mercuryKeyboardSend(id);
        });
        await page.waitForFunction(() => calls.some(c => c.pane === "%0" && c.input?.text === "Still editing" && c.input.enter));
        assert.equal(await page.evaluate(() => calls.filter(c => c.input?.text === "Still editing").length), 1);
        assert.equal(await draft.inputValue(), "");
        await checkPhoneSend(page, draft);
      }
      const chooser = lead.locator(".chooser");
      const showScreen = text => page.evaluate(terminal => {
        window.sample = terminal ? [{terminal}] : undefined;
        window.mercuryForeground();
      }, text);
      const modelMenu = "previous conversation\n▔▔▔▔▔▔\n Select model\n \x1b[32m❯ 1. Default\x1b[0m\n  2. Other\n" +
        " ↑/↓ to navigate · s to use this session only · enter to save · esc to cancel\n\n";
      await draft.fill("/model");
      await draft.press("Enter");
      await page.waitForFunction(() => calls.some(c => c.input?.text === "/model" && c.input.enter));
      await showScreen(modelMenu);
      await chooser.waitFor();
      assert.equal(await draft.isVisible(), false);
      assert.equal((await chooser.locator(".chosen").innerText()).trim(), "❯ 1. Default");
      assert.ok(!(await chooser.innerText()).includes("previous conversation"));
      await chooser.locator('button[title="Down"]').click();
      await page.waitForFunction(() => calls.some(c => c.pane === "%0" && c.input?.key === "Down"));
      await showScreen(modelMenu.replace("❯ 1", "  1").replace("  2.", "❯ 2."));
      await chooser.locator(".chosen").filter({hasText: "Other"}).waitFor();
      await chooser.locator(".chooser-body").press("Escape");
      await page.waitForFunction(() => calls.some(c => c.pane === "%0" && c.input?.key === "Escape"));
      await showScreen(modelMenu + "\n❯ \n");
      await draft.waitFor();
      assert.equal(await chooser.isVisible(), false);
      await showScreen("");

      if (!platform) {
        await draft.fill("Keep my draft");
        await lead.getByRole("button", {name: "Hide Claude Code", exact: true}).click();
        assert.equal(await panes.count(), 3);
        await page.getByRole("button", {name: "Restore Claude Code", exact: true}).click();
        assert.equal(await draft.inputValue(), "Keep my draft");
        await lead.getByRole("button", {name: "Detach Claude Code to a new window", exact: true}).click();
        assert.equal(await panes.count(), 3);
        await page.getByRole("button", {name: "Redock Claude Code", exact: true}).click();
        assert.equal(await panes.count(), 4);
        assert.equal(await draft.inputValue(), "Keep my draft");
      }
      if (platform === "ipad") {
        await page.getByRole("button", {name: "Single pane", exact: true}).click();
        assert.equal(await panes.count(), 1);
        await page.getByRole("tab", {name: "Codex", exact: true}).click();
        await page.locator('[data-pane="%1"] .transcript').waitFor();
        await page.getByRole("button", {name: "4 panes", exact: true}).click();
        assert.equal(await panes.count(), 4);
      }
      if (platform === "vision") {
        await page.getByRole("button", {name: "Open pane windows", exact: true}).click();
        await page.waitForFunction(() => calls.filter(c => c.action === "openSpatialWindow").length === 4);
        await page.getByRole("button", {name: "Enter immersive workspace", exact: true}).click();
        assert.deepEqual(await page.evaluate(() => calls.find(c => c.action === "showArc").panes), ["%0", "%1", "%2", "%3"]);
        await page.evaluate(() => window.mercuryImmersiveChanged(true));
        assert.equal(await page.locator("body").evaluate(el => getComputedStyle(el).backgroundColor), "rgba(0, 0, 0, 0)");
        assert.equal(await page.locator(".topbar").evaluate(el => getComputedStyle(el).backgroundColor), "rgba(16, 35, 34, 0.933)");
        await page.evaluate(() => window.mercuryImmersiveChanged(false));
      }
      await page.getByRole("button", {name: "Terminal", exact: true}).click();
      await lead.getByLabel("Claude Code terminal", {exact: true}).waitFor();
      await showScreen("Select Model and Effort\n› 1. Default\nPress enter to continue");
      await chooser.waitFor();
      await chooser.locator('button[title="Enter"]').click();
      await page.waitForFunction(() => calls.some(c => c.input?.key === "Enter" && c.pane === "%0"));
      await showScreen("");
      await lead.locator(".terminal").waitFor();
      assert.deepEqual(await lead.locator(".terminal a").evaluateAll(nodes => nodes.map(n => n.href)), expectedURLs);
      assert.ok(await lead.locator(".terminal a span").count() > 0); // ANSI colors survive inside links.
      const inputsBeforeLink = await page.evaluate(() => calls.filter(c => c.action === "input").length);
      await lead.locator(".terminal a").first().press("Enter");
      assert.equal(await page.evaluate(() => calls.filter(c => c.action === "input").length), inputsBeforeLink);
      assert.equal(await page.evaluate(() => calls.filter(c => c.action === "openWebLink").at(-1).url), expectedURLs[0]);

      await checkTerminalRules(page);
      await checkReadingPosition(page, lead);

      // Fullscreen history lives inside the agent, beyond the local scrollbar.
      await page.evaluate(() => {
        window.fullscreen = true;
        window.historyScreen = Array.from({length: 100}, (_, n) => "Initial history line " + n).join("\n");
      });
      const terminal = lead.locator(".terminal");
      await lead.getByRole("button", {name: "Older", exact: true}).waitFor();
      await terminal.evaluate(node => { node.scrollTop = 0; });
      await terminal.dispatchEvent("wheel", {deltaY: -70, deltaMode: 0});
      await page.waitForFunction(() => calls.some(c => c.input?.scroll === "up" && c.input.echo === "history"));
      await terminal.getByText("History page 1 line 0", {exact: false}).waitFor();
      await lead.getByRole("button", {name: "Newer", exact: true}).click();
      await page.waitForFunction(() => window.scrollPage === 0);
      await lead.getByRole("button", {name: "Older", exact: true}).click();
      await page.waitForFunction(() => window.scrollPage === 1);
      // One scrollbar edge crossing sends one batch; repainting at the edge
      // must not start a self-sustaining input loop.
      const beforeDrag = await page.evaluate(() => calls.filter(c => c.input?.scroll).length);
      await terminal.evaluate(node => { node.scrollTop = 40; });
      await terminal.dispatchEvent("pointerdown", {pointerType: "mouse", button: 0});
      await terminal.evaluate(node => { node.scrollTop = 0; });
      await terminal.dispatchEvent("scroll");
      await page.waitForFunction(count => calls.filter(c => c.input?.scroll).length === count + 1, beforeDrag);
      await terminal.dispatchEvent("scroll");
      await terminal.dispatchEvent("scroll");
      assert.equal(await page.evaluate(() => calls.filter(c => c.input?.scroll).length), beforeDrag + 1);
      await page.dispatchEvent("body", "pointerup");
      await terminal.dispatchEvent("scroll");
      assert.equal(await page.evaluate(() => calls.filter(c => c.input?.scroll).length), beforeDrag + 1);

      if (!platform) {
        const width = () => lead.locator(".terminal").evaluate(node => node.clientWidth);
        const narrow = await width();
        await page.setViewportSize({width: 1600, height: 800});
        assert.ok(await width() > narrow + 200);
        assert.equal(await lead.locator(".terminal").evaluate(node => node.scrollWidth), await width());
        const terminal = lead.getByLabel("Claude Code terminal", {exact: true});
        await page.evaluate(() => {window.failNextInput = true; calls.length = 0;});
        await terminal.press("x");
        await page.waitForFunction(() => window.rejectInput);
        await terminal.press("y");
        await terminal.press("Enter");
        await page.evaluate(() => window.rejectInput());
        await page.getByText("Input connection failed", {exact: true}).waitFor();
        await page.waitForTimeout(50);
        assert.deepEqual(await page.evaluate(() => calls.filter(c => c.action === "input").map(c => c.input.text)), ["x"]);
        await terminal.press("z");
        await page.waitForFunction(() => calls.some(c => c.action === "input" && c.input.text === "z"));
        await page.evaluate(() => {window.failNextInput = true; window.rejectInput = undefined;});
        await terminal.press("q");
        await page.waitForFunction(() => window.rejectInput);
        await lead.getByRole("button", {name: "Stop", exact: true}).click();
        await page.evaluate(() => window.rejectInput());
        await page.waitForFunction(() => calls.some(c => c.action === "input" && c.input.interrupt));
      }
      await page.getByRole("button", {name: "Display settings", exact: true}).click();
      await page.getByLabel("Font family").selectOption("monospace");
      await page.getByLabel("Text size").selectOption("20");
      await page.getByRole("button", {name: "Use Light theme", exact: true}).click();
      await page.locator('html[data-theme="light"]').waitFor();
      await page.getByRole("button", {name: "Close display settings", exact: true}).click();
      assert.ok(await page.locator(".terminal, .transcript").evaluateAll(nodes =>
        nodes.every(node => getComputedStyle(node).fontFamily.includes("monospace") && getComputedStyle(node).fontSize === "20px")));
      await page.getByRole("button", {name: "Conversation", exact: true}).click();
      await lead.getByLabel("Claude Code conversation", {exact: true}).waitFor();
      assert.ok(await lead.getByLabel("Claude Code terminal", {exact: true}).isHidden());
      await page.evaluate(() => {
        const path = "/home/test/.mercury/projects/demo/notes/claude-code/report.md";
        window.sample = [{chat: "**Send this file:** \x60" + path + "\x60 and [Report](" + path + ")"}];
        window.mercuryForeground();
      });
      await lead.locator(".asset-link").first().waitFor();
      assert.equal(await lead.locator(".asset-link").count(), 2);
      for (const link of await lead.locator(".asset-link").all()) {
        await link.click();
        await page.locator("#asset-reader").waitFor();
        assert.equal(await page.locator("#asset-reader-name").textContent(), "report.md");
        await page.locator("#asset-dismiss").click();
      }
      const beforeAssets = await page.evaluate(() => {
        const count = calls.filter(c => c.action === "assets" || c.action === "preview").length;
        window.pausePreview = true;
        window.sample = [{chat: "In \x60/other/h100/DIFFERENCES.md\x60, see DIFFERENCES.md. [Summary](docs/report.md) " +
          "https://example.org/file.pdf ../private.md .hidden.md"}];
        window.mercuryForeground();
        return count;
      });
      const links = lead.locator(".asset-link");
      await links.first().filter({hasText: "DIFFERENCES.md"}).waitFor();
      assert.deepEqual(await links.allTextContents(), ["/other/h100/DIFFERENCES.md", "DIFFERENCES.md", "Summary"]);
      assert.equal(await page.evaluate(() => calls.filter(c => c.action === "assets" || c.action === "preview").length), beforeAssets);
      await links.first().click();
      await page.waitForFunction(() => typeof window.finishPreview === "function");
      assert.equal(await links.first().getAttribute("aria-busy"), "true");
      assert.ok(await page.locator("#asset-reader").isHidden());
      await page.evaluate(() => window.finishPreview());
      await page.locator("#asset-reader").waitFor();
      assert.equal(await page.locator("#asset-document").innerText(), "Downloaded");
      assert.ok(await page.evaluate(() => calls.some(c => c.action === "preview" && c.scope === "project" &&
        c.path === "pinned-abc/DIFFERENCES.md")));
      await page.locator("#asset-dismiss").click();
      await links.nth(1).click();
      await page.locator("#asset-choices").waitFor();
      await page.getByRole("button", {name: "docs/DIFFERENCES.md", exact: true}).click();
      await page.locator("#asset-reader").waitFor();
      assert.ok(await page.evaluate(() => calls.some(c => c.action === "preview" && c.path === "project-abc/docs/DIFFERENCES.md")));
      await page.locator("#asset-dismiss").click();
      await links.last().click();
      await page.locator("#notice").filter({hasText: "File unavailable"}).waitFor();
      await page.evaluate(() => { window.sample = undefined; window.mercuryForeground(); });
      await page.getByRole("button", {name: "Assets", exact: true}).click();
      const drawer = page.locator("#assets");
      const order = drawer.getByLabel("Sort assets");
      for (const [value, first] of [["name-asc", "figure.pdf"], ["name-desc", "report.md"],
                                    ["oldest", "figure.pdf"], ["newest", "report.md"]]) {
        await order.selectOption(value);
        await drawer.locator(".asset-row strong").first().filter({hasText: first}).waitFor();
      }
      await drawer.getByRole("button", {name: "report.md", exact: true}).click();
      assert.equal(await page.locator("#asset-document strong").textContent(), "Summary");
      assert.equal(await page.locator("#asset-document img").count(), 0);
      await page.locator("#asset-save").click();
      await page.waitForFunction(() => calls.some(c => c.action === "download" && c.scope === "session" &&
        c.path === "project-abc/docs/report.md"));
      await page.locator("#asset-dismiss").click();
      await drawer.getByRole("button", {name: "This task", exact: true}).click();
      await drawer.getByText("Missing task baseline").waitFor();
      await drawer.getByText("No matching files.").waitFor();
      await drawer.getByRole("button", {name: "Project", exact: true}).click();
      await page.getByLabel("File type", {exact: true}).selectOption("pdf");
      await drawer.getByRole("button", {name: "figure.pdf", exact: true}).click();
      assert.equal(await drawer.locator(".asset-row").count(), 1);
      assert.ok(await page.evaluate(() => calls.some(c => c.action === "preview" && c.scope === "project" &&
        c.path === "project-abc/docs/figure.pdf")));
      await page.evaluate(() => { window.denyDownload = true; window.oldAssets = true; });
      await drawer.getByRole("button", {name: "Download figure.pdf"}).click();
      await drawer.getByText("Download unavailable").waitFor();
      await page.locator("#assets-refresh").click();
      await drawer.getByText(/Update this host/).waitFor();
      await drawer.getByRole("button", {name: "artifacts"}).click();
      await drawer.getByText("This folder is empty.").waitFor();
      await page.locator("#assets-close").click();
      await page.getByRole("button", {name: "Code Changes", exact: true}).click();
      const taskScope = page.getByRole("button", {name: "This task", exact: true});
      const branchScope = page.getByRole("button", {name: "Whole branch", exact: true});
      const liveScope = page.getByRole("button", {name: "Uncommitted", exact: true});
      await taskScope.waitFor();
      assert.equal(await taskScope.getAttribute("aria-pressed"), "true");
      await page.waitForFunction(() => document.querySelector("#review-lines").textContent.includes("task after"));
      assert.equal(await page.locator("#review-files .review-file").count(), 1);
      assert.equal(await page.locator("#review-path").textContent(), "task.js");
      const desktop = page.locator("#review-desktop");
      const download = page.locator("#review-get-desktop");
      assert.equal(await desktop.isVisible(), !platform);
      assert.ok(await download.isHidden());
      await page.locator("#review-github").click();
      const github = await page.evaluate(() => calls.findLast(c => c.action === "openGitHub"));
      assert.equal(github.url, "https://github.com/example/project/tree/feature/task%2B1");
      if (platform === "vision") {
        await page.locator("#review-glass").click();
        await page.locator("html[data-review-glass]").waitFor();
      }
      if (!platform) {
        await desktop.click();
        const launch = await page.evaluate(() => calls.findLast(c => c.action === "openGitHubDesktop"));
        assert.deepEqual(launch, {action: "openGitHubDesktop", url: github.url});
        await page.evaluate(() => {window.desktopError = true;});
        await desktop.click();
        await page.locator("#review-launch-status").filter({hasText: "Desktop launch failed"}).waitFor();
        assert.ok(await desktop.isEnabled());
        await page.evaluate(() => {window.desktopError = false;});
        await page.getByRole("button", {name: "VS Code", exact: true}).click();
        const request = await page.evaluate(() => calls.findLast(c => c.action === "openCodeReview"));
        assert.equal(request.base, "task"); assert.equal(request.context, "context-task"); assert.equal(request.path, "task.js");
      }
      await branchScope.click();
      await page.waitForFunction(() => document.querySelectorAll("#review-files .review-file").length === 2);
      await page.evaluate(() => {window.delayTask = true;});
      await taskScope.click();
      await page.waitForFunction(() => window.finishOldTask);
      assert.ok(await desktop.isDisabled());
      assert.equal(await page.locator("#review-files .review-file").count(), 0);
      await liveScope.click();
      await page.waitForFunction(() => document.querySelector("#review-path").textContent === "live.js");
      await page.evaluate(() => window.finishOldTask());
      assert.equal(await page.locator("#review-path").textContent(), "live.js");
      await page.evaluate(() => {window.noEdits = true;});
      await page.getByRole("button", {name: "Refresh changes", exact: true}).click();
      await page.waitForFunction(() => document.querySelector("#review-status").textContent.startsWith("No changed files"));
      assert.equal(await page.locator("#review-files .review-file").count(), 0);
      assert.equal(await page.locator("#review-lines").textContent(), "");
      await page.evaluate(() => {window.noTask = true;});
      await taskScope.click();
      await page.getByText("This task has no verified branch baseline.", {exact: true}).waitFor();
      assert.equal(await page.locator("#review-files .review-file").count(), 0);
      await page.evaluate(() => {window.oldRelay = true;});
      await branchScope.click();
      await page.getByText("Update this host's Mercury relay to choose a comparison scope.", {exact: true}).waitFor();
      assert.equal(await page.locator("#review-files .review-file").count(), 0);
      assert.ok(await page.locator("#review-code").isDisabled());
      assert.ok(await desktop.isDisabled());
      if (!platform) {
        await page.evaluate(() => {window.oldRelay = false; window.desktopRemoved = true;});
        await liveScope.click();
        await desktop.click();
        await download.waitFor();
        assert.ok(await desktop.isHidden());
        await page.setViewportSize({width: 570, height: 420});
        await page.goto(workspaceURL + "?no-desktop");
        await download.waitFor();
        assert.ok(await desktop.isHidden());
        assert.ok(await page.locator(".review-head").evaluate(el => el.scrollWidth <= el.clientWidth));
        await download.click();
        assert.equal(await page.evaluate(() => calls.findLast(c => c.action === "openWebLink").url),
          "https://github.com/apps/desktop");
        assert.equal(await page.evaluate(() => calls.filter(c => c.action === "openGitHubDesktop").length), 0);
      }
      if (platform === "vision") {
        for (let index = 0; index < 4; index++) {
          await page.goto(workspaceURL + "?pane=" + index);
          const pane = page.locator("html[data-arc-panel] .pane");
          await pane.waitFor();
          assert.equal(await pane.evaluate(el => getComputedStyle(el).backgroundColor), "rgb(18, 22, 23)");
          assert.match(await pane.locator(".pane-head").evaluate(el => getComputedStyle(el).backgroundImage), /linear-gradient/);
        }
        // A saved transparent window preference must never bleed into the immersive attachment.
        await page.goto(workspaceURL + "?arc-review");
        await page.waitForFunction(() => document.querySelector("#review-lines").textContent.includes("task after"));
        assert.ok(await page.locator("#review-glass").isHidden());
        assert.equal(await page.locator("body").evaluate(el => getComputedStyle(el).backgroundColor), "rgb(16, 18, 19)");
        await page.evaluate(() => window.mercuryDisplayChanged({revision: 1, reviewGlass: true, theme: "light",
          fontSize: 14, font: "", mode: "conversation"}));
        assert.equal(await page.locator("body").evaluate(el => getComputedStyle(el).backgroundColor), "rgb(246, 248, 248)");
      }
      await page.goto(workspaceURL);
      await checkDraftLayout(page);
      if (platform === "ios") {
        await checkPhoneKeyboard(page);
        await page.goto(workspaceURL);
        await checkPhoneLayout(page);
      }
      assert.deepEqual(errors, []);
      console.log((platform || "mac") + ": input, layout, display settings, and output modes passed");
      await page.close();
    }
  } finally { await browser.close(); }
})().catch(error => {console.error(error); process.exitCode = 1;});

async function checkDraftLayout(page) {
  const field = page.locator(".composer textarea:visible").first();
  await field.fill("One\nTwo\nThree");
  const problems = await field.evaluate(draft => {
    const errors = [];
    let revision = 1;
    for (const font of ["", "DejaVu Serif", "DejaVu Sans Mono"]) {
      for (let fontSize = 10; fontSize <= 36; fontSize++) {
        window.mercuryDisplayChanged({revision: ++revision, mode: "conversation", theme: "dark",
          tabletLayout: "grid", font, fontSize});
        const r = draft.getBoundingClientRect();
        const stop = draft.form.querySelector(".stop-button").getBoundingClientRect();
        if (draft.scrollHeight > draft.clientHeight + 1 ||
            r.bottom > draft.closest(".pane").getBoundingClientRect().bottom ||
            Math.abs(r.y + r.height / 2 - stop.y - stop.height / 2) > 1) errors.push([font, fontSize]);
      }
    }
    return errors;
  });
  assert.deepEqual(problems, []);
  const atEnd = () => field.evaluate(t => t.scrollTop > 0 && t.scrollHeight - t.clientHeight - t.scrollTop <= 1);
  await field.press("Shift+Enter");
  assert.equal(await field.inputValue(), "One\nTwo\nThree\n");
  assert.ok(await atEnd(), "fourth line fully visible");
  await page.keyboard.insertText("Long wrapped message ".repeat(12));
  assert.ok(await atEnd(), "wrapped paste fully scrolled");
  const resize = (fontSize, revision) => page.evaluate(settings => window.mercuryDisplayChanged(settings),
    {revision, mode: "conversation", theme: "dark", tabletLayout: "grid", font: "", fontSize});
  await resize(18, 100);
  await resize(32, 101);
  assert.ok(await atEnd(), "follow end on font change");
  const viewport = page.viewportSize();
  await page.setViewportSize({...viewport, width: viewport.width + 170});
  // Let WebKit display the wider pane before shrinking it back to the original width.
  await page.evaluate(() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done))));
  await page.keyboard.insertText("More wrapped text ".repeat(10));
  await page.setViewportSize(viewport);
  await page.waitForFunction(() => {
    const t = document.activeElement;
    return t.scrollTop > 0 && t.scrollHeight - t.clientHeight - t.scrollTop <= 1;
  });
  await field.evaluate(t => { t.scrollTop = 0; });
  await resize(28, 102);
  assert.equal(await field.evaluate(t => t.scrollTop), 0, "manual scroll preserved");
  await field.evaluate(t => { t.scrollTop = 0; t.setSelectionRange(3, 3); });
  await field.press("Shift+Enter");
  assert.ok((await field.inputValue()).startsWith("One\n\nTwo"));
  assert.equal(await field.evaluate(t => t.scrollTop), 0, "editing earlier lines should stay in place");
  assert.equal(await page.evaluate(() => calls.filter(c => c.action === "input").length), 0);
}

async function checkPhoneSend(page, draft) {
  for (const [type, cancelable] of [["insertLineBreak", true], ["insertParagraph", false],
                                    ["insertParagraph", true], ["insertLineBreak", false]]) {
    const text = "Keyboard " + type + " " + cancelable;
    await draft.fill(text);
    await draft.evaluate((t, {type, cancelable}) => {
      const init = {inputType: type, bubbles: true, cancelable};
      if (t.dispatchEvent(new InputEvent("beforeinput", init))) {
        t.setRangeText("\n", t.value.length, t.value.length, "end");
        t.dispatchEvent(new InputEvent("input", init));
      }
    }, {type, cancelable});
    await page.waitForFunction(() => document.activeElement.tagName !== "TEXTAREA");
    assert.deepEqual(await page.evaluate(value => calls.filter(c => c.input?.text?.startsWith(value))
      .map(c => c.input.text), text), [text]);
  }
  await draft.fill("Keyboard Enter");
  await draft.evaluate(t => {
    const key = new KeyboardEvent("keydown", {key: "Enter", cancelable: true});
    Object.defineProperty(key, "keyCode", {value: 229});
    t.dispatchEvent(key);
  });
  await page.waitForFunction(() => calls.some(c => c.input?.text === "Keyboard Enter" && c.input.enter));
  await draft.fill("Unsent");
  await page.keyboard.insertText("\nPasted");
  await draft.blur();
  assert.equal(await draft.inputValue(), "Unsent\nPasted");
  assert.ok(!await page.evaluate(() => calls.some(c => c.input?.text?.startsWith("Unsent"))));
  await draft.fill("");
  await draft.blur();
}

async function checkPhoneKeyboard(page) {
  const field = page.locator(".composer textarea:visible").first();
  const start = page.viewportSize();
  await field.fill("One\nTwo\nThree");
  for (const fontSize of [16, 24, 36]) {
    await page.evaluate(size => window.mercuryDisplayChanged({revision: 200 + size, mode: "conversation",
      theme: "dark", fontSize: size, font: "DejaVu Serif"}), fontSize);
    const normal = await field.evaluate(t => t.clientHeight);
    for (const [width, height] of [[390, 394], [320, 244], [667, 170]]) {
      await page.setViewportSize({width, height});
      await page.waitForFunction(h => document.documentElement.style.getPropertyValue("--phone-height") === h + "px", height);
      const metrics = await field.evaluate(t => ({
        height: t.clientHeight, scroll: t.scrollHeight, bottom: t.getBoundingClientRect().bottom
      }));
      if (height >= 224) assert.equal(metrics.height, normal);
      assert.ok(metrics.scroll <= metrics.height + 1 && metrics.bottom <= height + 1);
    }
    await page.setViewportSize(start);
    await page.locator(".topbar").waitFor();
  }
  await field.blur();
}

async function checkPhoneLayout(page) {
  await page.locator("#grid .pane:visible").waitFor();
  await page.evaluate(() => {
    window.projectLabel = "Research-" + "very-long-session-name".repeat(3);
    window.signals = [{id: "1", level: "ALARM", role: "codex", text: "Check the review."}];
    window.mercuryForeground();
  });
  await page.waitForFunction(() => document.getElementById("session-title").textContent === window.projectLabel);
  await page.locator("#signal-count").waitFor();
  const sizes = [[320, 568], [375, 667], [390, 844], [400, 840], [402, 874], [430, 932],
    [640, 320], [667, 320], [844, 390]];
  let revision = 0;
  for (const [width, height] of sizes) {
    await page.setViewportSize({width, height});
    for (const [font, fontSize, mode] of [["", 14, "conversation"], ["DejaVu Serif", 22, "conversation"],
      ["DejaVu Sans Mono", 36, "conversation"], ["DejaVu Sans Mono", 36, "terminal"]]) {
      const errors = await page.evaluate(settings => {
        window.mercuryDisplayChanged(settings);
        const problems = [];
        const output = document.querySelector(".pane:not([hidden]) " +
          (settings.mode === "conversation" ? ".transcript" : ".terminal"));
        if (getComputedStyle(output).fontSize !== settings.fontSize + "px" || output.clientHeight < settings.fontSize) {
          problems.push(settings.mode + " area");
        }
        const pane = output.closest(".pane");
        const field = pane.querySelector(".composer textarea");
        if (field.offsetHeight && field.getBoundingClientRect().bottom > pane.getBoundingClientRect().bottom + 1) {
          problems.push("clipped message field");
        }
        for (const selector of ["body", ".topbar", ".session-bar", "#panels", ".pane-head", ".composer"]) {
          const node = document.querySelector(selector);
          if (node.scrollWidth > node.clientWidth + 1) problems.push(selector);
        }
        for (const node of document.querySelectorAll(
          "#session-picker summary, #sync-live, .top-actions button, .session-bar > button, [data-mode], #panels .tab")) {
          const r = node.getBoundingClientRect();
          if (r.left < 0 || r.right > innerWidth || r.width < 44 || r.height < 44 ||
              !node.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2))) {
            problems.push(node.id || node.getAttribute("aria-label"));
          }
        }
        const mark = document.querySelector(".topbar .brand img");
        if (!mark.naturalWidth || !mark.offsetWidth || mark.getBoundingClientRect().right >
            document.querySelector("#session-picker").getBoundingClientRect().left) problems.push("Mercury icon");
        for (const node of document.querySelectorAll(".session-bar > button:not([hidden]), .session-bar [data-mode]")) {
          if (!node.querySelector("svg")?.getBoundingClientRect().width) problems.push(node.getAttribute("aria-label"));
        }
        for (const name of ["Conversation", "Terminal"]) {
          const button = document.querySelector('.session-bar [data-mode="' + name.toLowerCase() + '"]');
          if (!button || button.querySelector(".mode-label").offsetWidth || button.getAttribute("aria-label") !== name ||
              button.getAttribute("aria-pressed") !== String(settings.mode === button.dataset.mode)) problems.push(name);
        }
        for (const label of document.querySelectorAll("#panels .tab span")) {
          if (!label.offsetWidth || label.scrollWidth > label.clientWidth + 1) problems.push(label.textContent);
        }
        return problems;
      }, {font, fontSize, revision: ++revision, mode});
      assert.deepEqual(errors, [], JSON.stringify({width, height, font, fontSize, mode, errors}));
    }
  }
  await page.setViewportSize({width: 320, height: 568});
  await page.locator("#session-picker summary").click();
  await page.locator("#sessions .tab").last().click();
  assert.equal(await page.locator("#session-title").textContent(), "mercury-beta");
}

async function checkTerminalRules(page) {
  const checks = await page.evaluate(() => {
    const screen = document.createElement("pre");
    screen.className = "terminal";
    screen.style.position = "fixed";
    const content = document.createElement("span");
    content.className = "terminal-content";
    screen.append(content);
    document.body.append(screen);
    try {
      const top = "─".repeat(76), bottom = "─".repeat(85);
      const rows = [top, "› Ask", bottom, "─".repeat(11), "├" + top + "┤", "---", top + " text", top];
      const lines = rows.slice();
      lines[0] = "\x1b[38;2;100;125;140m" + top.slice(0, 40) + "\x1b[0m" + top.slice(40);
      content.append(terminalText(lines, 7, 3));
      const rules = [...content.querySelectorAll(".terminal-rule")];
      const checks = {count: rules.length, copied: content.textContent === rows.join("\n"),
        cursor: content.querySelector(".cursor")?.textContent, sizes: []};
      // Resize the same DOM without another snapshot or a terminal resize request.
      for (const [width, size] of [[300, 36], [920, 12], [495, 18]]) {
        screen.style.width = width + "px";
        screen.style.fontSize = size + "px";
        const [upper, lower] = rules.map(rule => rule.getBoundingClientRect());
        checks.sizes.push({
          fullWidth: [upper, lower].every(rect => Math.abs(rect.width - content.clientWidth) <= 1),
          singleRow: Math.abs(lower.top - upper.top - 2 * parseFloat(getComputedStyle(screen).lineHeight)) <= 2,
          color: getComputedStyle(rules[0]).borderTopColor,
          noOverflow: screen.scrollWidth <= screen.clientWidth + 1,
        });
      }
      return checks;
    } finally { screen.remove(); }
  });
  assert.equal(checks.count, 2);
  assert.ok(checks.copied);
  assert.equal(checks.cursor, "─");
  for (const size of checks.sizes) {
    assert.deepEqual(size, {fullWidth: true, singleRow: true, color: "rgb(100, 125, 140)", noOverflow: true});
  }
}

async function checkReadingPosition(page, lead) {
  const received = await page.evaluate(() => {
    const rows = Array.from({length: 52}, (_, i) =>
      "Checkpoint " + i + " contains the remaining results for worker " + i + ".");
    const chat = [
      "## How P-03 does it", "", "- **Slots** use `create_task`", "  - Each worker has a queue.",
      "", "| | Production | P-03 |", "|---|---|---|", "| In flight | One | Forty |",
      "", "```sh", "echo '  a  b  '", "```", "",
      "[unsafe](javascript:alert(1)) <img src=x onerror=alert(1)>",
      "", ...rows.map(row => "- **" + row + "**")
    ].join("\n");
    const terminal = rows.map((row, i) => "tool run " + i + "\n" +
      "  - \x1b[1m" + row.replace("remaining", "remaining\n    ") + "\x1b[0m").join("\n");
    window.sample = [{chat, terminal}, {chat, terminal}];
    return calls.filter(c => c.action === "input").length;
  });
  const chat = lead.locator(".transcript");
  const screen = lead.locator(".terminal");
  await screen.getByText("Checkpoint 17", {exact: false}).first().waitFor();
  assert.equal(await chat.locator("h2").textContent(), "How P-03 does it");
  assert.equal(await chat.locator("li li").textContent(), "Each worker has a queue.");
  assert.equal(await chat.locator("li code").textContent(), "create_task");
  assert.equal(await chat.locator("th").count(), 3);
  assert.equal(await chat.locator("tbody td").last().textContent(), "Forty");
  assert.equal(await chat.locator("a, img, script").count(), 0);
  const place = (output, phrase, move) => output.evaluate((pane, {phrase, move}) => {
    const walker = document.createTreeWalker(pane, NodeFilter.SHOW_TEXT);
    for (let node; (node = walker.nextNode());) {
      const index = node.data.indexOf(phrase);
      if (index < 0) continue;
      const range = new Range();
      range.setStart(node, index);
      range.setEnd(node, index + 1);
      const offset = () => range.getBoundingClientRect().top - pane.getBoundingClientRect().top;
      if (move) pane.scrollTop += offset() - 5;
      return Math.round(offset());
    }
    throw Error("Missing phrase " + phrase);
  }, {phrase, move});
  // A tool line has no chat equivalent. Align the closest shared sentence.
  await place(screen, "tool run 17", true);
  const prior = await place(screen, "Checkpoint 17");
  await page.getByRole("button", {name: "Conversation", exact: true}).click();
  await chat.waitFor();
  const now = await place(chat, "Checkpoint 17");
  assert.ok(Math.abs(now - prior) <= 25, "terminal → conversation " + prior + " → " + now);
  await place(chat, "Checkpoint 32", true);
  await page.getByRole("button", {name: "Terminal", exact: true}).click();
  await screen.waitFor();
  const back = await place(screen, "Checkpoint 32");
  assert.ok(Math.abs(back - 5) <= 24, "conversation → terminal " + back);
  assert.equal(await page.evaluate(() => calls.filter(c => c.action === "input").length), received);
  await page.getByRole("button", {name: "Conversation", exact: true}).click();
  await chat.getByRole("button", {name: "Copy code", exact: true}).click();
  assert.equal(await page.evaluate(() => calls.filter(c => c.action === "copyText").at(-1).text), "echo '  a  b  '");
  await page.evaluate(() => { window.sample = null; });
  await chat.locator("h2").waitFor({state: "detached"});
  await page.getByRole("button", {name: "Terminal", exact: true}).click();
}


async function checkAttachments(page, lead) {
  const form = lead.locator(".composer");
  const draft = form.locator("textarea");
  const uploads = () => page.evaluate(() => calls.filter(c => c.action === "attachments"));
  const before = await page.evaluate(() => calls.filter(c => c.action === "input").length);
  const picker = form.locator('input[type="file"]');
  await picker.setInputFiles({name: "remove me.md", mimeType: "text/markdown", buffer: Buffer.from("discard")});
  await form.getByRole("button", {name: "Remove remove me.md"}).click();
  assert.ok(await form.locator(".attachments").isHidden());
  await draft.evaluate(node => {
    const data = new DataTransfer();
    data.items.add(new File([new Uint8Array([0, 255, 3])], "paste.png", {type: "image/png"}));
    const event = new Event("paste", {cancelable: true, bubbles: true});
    Object.defineProperty(event, "clipboardData", {value: data});
    node.dispatchEvent(event);
    if (!event.defaultPrevented) throw Error("Image paste was not handled");
  });
  await picker.setInputFiles({name: "notes.md", mimeType: "text/markdown", buffer: Buffer.from("hello")});
  await draft.fill("Compare these");
  assert.equal(await form.locator(".attachment").count(), 2);
  assert.equal((await uploads()).length, 0);
  await page.evaluate(() => { window.rejectUpload = true; });
  const submit = form.getByRole("button", {name: "Send", exact: true});
  await submit.click();
  await page.getByText("Upload refused", {exact: true}).waitFor();
  assert.equal(await draft.inputValue(), "Compare these");
  assert.equal(await form.locator(".attachment").count(), 2);
  await page.evaluate(() => { window.rejectUpload = false; });
  await submit.click();
  await form.locator(".attachments").waitFor({state: "hidden"});
  assert.equal(await draft.inputValue(), "");
  const sent = await uploads();
  assert.equal(sent.length, 2);
  assert.equal(sent[1].pane, "%0");
  assert.equal(sent[1].session, "$1:42:launch");
  assert.deepEqual(sent[1].input, {role: "claude-code", text: "Compare these", files: [
    {name: "paste.png", data: "AP8D"}, {name: "notes.md", data: "aGVsbG8="}]});
  await picker.setInputFiles({name: "alone.txt", mimeType: "text/plain", buffer: Buffer.from("alone")});
  await draft.press("Enter");
  await form.locator(".attachments").waitFor({state: "hidden"});
  assert.equal((await uploads()).length, 3);
  assert.equal(await page.evaluate(() => calls.filter(c => c.action === "input").length), before);
}

async function checkSentText(page, lead) {
  const chat = lead.locator(".transcript");
  await page.evaluate(() => {
    window.sample = [{chat: "Same text", terminal:
      "\x1b[48;5;236m❯ \x1b[38;5;231mSame text\x1b[0m\n\x1b[7mSecond line\x1b[0m"}];
    window.added = [{id: "sent", direction: "prompt", operator: true,
      text: "Same text\nSecond line\nhttps://example.org/report\nsummary.pdf"}];
    window.mercuryForeground();
  });
  const sent = chat.locator(".prompt");
  await sent.getByText("You", {exact: true}).waitFor();
  assert.equal(await sent.locator("p [style]").count(), 0, "sent text must ignore terminal highlighting");
  assert.equal(await sent.locator("a").count(), 1);
  assert.equal(await sent.locator(".asset-link").textContent(), "summary.pdf");
  assert.ok(await chat.locator(".reply p [style]").count() > 0, "agent text still reflects terminal colors");
  await page.evaluate(() => { window.sample = null; window.added = []; window.mercuryForeground(); });
  await sent.waitFor({state: "detached"});
}

async function checkQuestionJump(page, lead, platform) {
  const chat = lead.locator(".transcript");
  const jump = lead.getByRole("button", {name: "Question waiting"});
  assert.ok(await jump.isHidden(), "URL parameters are not questions");
  await chat.evaluate(node => {
    getSelection().selectAllChildren(node.querySelector("article p"));
    window.savedSelection = getSelection().toString();
    window.added = [{id: "first", direction: "reply", text: "**Should I continue?** I recommend yes."}];
    window.mercuryForeground();
  });
  await chat.getByText("Should I continue?", {exact: true}).waitFor();
  assert.ok(await page.evaluate(() => savedSelection.length > 0 && getSelection().toString() === savedSelection));
  assert.match(await chat.innerText(), /Should I continue/);
  await page.evaluate(() => {
    getSelection().removeAllRanges();
    added.push({id: "answer", direction: "prompt", text: "Yes"},
      {id: "output", direction: "reply", text: "Earlier lines. ".repeat(500)});
    window.mercuryForeground();
  });
  await jump.waitFor({state: "hidden"});
  await chat.getByText(/Earlier lines/).waitFor();
  const control = lead.locator(".conversation-jump");
  await chat.evaluate(node => {
    node.scrollTop = node.scrollHeight;
    added.push({id: "bottom", direction: "reply", text: "Is this visible?"});
    window.mercuryForeground();
  });
  await chat.getByText("Is this visible?").waitFor();
  assert.ok(await control.isHidden(), "No banner while following a question at the bottom");
  if (platform === "ios") {
    const portrait = page.viewportSize();
    const landscape = {width: portrait.height, height: portrait.width};
    const rotate = async size => {
      await page.setViewportSize(size);
      await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    };
    for (const size of [landscape, portrait]) {
      await rotate(size);
      assert.ok(await chat.evaluate(n => n.scrollHeight - n.scrollTop - n.clientHeight < 2), "Follow after rotation");
      assert.ok(await control.isHidden());
    }
    await chat.evaluate(node => { node.scrollTop = node.scrollHeight / 2; });
    const position = () => chat.evaluate(node => {
      const rect = node.getBoundingClientRect();
      return document.caretRangeFromPoint(rect.left + rect.width / 2, rect.top + 24).startOffset;
    });
    const original = await position();
    assert.ok(original > 100);
    for (const size of [landscape, portrait]) {
      await rotate(size);
      assert.ok(Math.abs(await position() - original) < 100, "Keep the same passage in a long reply");
    }
  }
  await chat.evaluate(node => { node.scrollTop = 0; });
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
  assert.ok(await control.isHidden(), "Reading history alone does not announce an old question");
  await page.evaluate(() => {
    added.push({id: "incoming", direction: "reply", text: "Another question?"});
    window.mercuryForeground();
  });
  await jump.waitFor();
  const draft = lead.locator(".composer textarea");
  await draft.fill("Typing brings me back");
  assert.ok(await chat.evaluate(n => n.scrollHeight - n.scrollTop - n.clientHeight < 2));
  await draft.fill("");
  await draft.blur();
  await control.waitFor({state: "hidden"});
  const top = await chat.evaluate(node => {
    node.scrollTop = node.scrollHeight - node.clientHeight - 80;
    added.push({id: "second", direction: "reply", text: "First question?\n\n" +
      "Earlier in this paragraph? " + "More text. ".repeat(450) + "**Which test should I run?**\n\n" +
      "Some extra notes. ".repeat(250) + "\n\n`example?`"},
      {id: "peer", direction: "peer", from: "codex", to: "claude-code", text: "Peer note. ".repeat(300)});
    window.mercuryForeground();
    return node.scrollTop;
  });
  await jump.waitFor();
  assert.ok(top > 0 && Math.abs(await chat.evaluate(n => n.scrollTop) - top) < 2);
  await jump.click();
  assert.ok(await chat.evaluate(node => {
    const target = [...node.querySelectorAll("article p strong")].find(n => n.textContent === "Which test should I run?").getBoundingClientRect();
    const rect = node.getBoundingClientRect();
    return target.top >= rect.top && target.bottom <= rect.bottom;
  }), "Jump targets the question even after a peer handoff");
  await page.evaluate(() => {
    added.push({id: "new", direction: "reply", text: "Report finished."});
    window.mercuryForeground();
  });
  const more = lead.getByRole("button", {name: "New messages"});
  await more.click();
  assert.ok(await chat.evaluate(n => n.scrollHeight - n.scrollTop - n.clientHeight < 2));
  assert.ok(await control.isHidden());
  // A live Ask menu can precede the logged turn. Keep one copy with working keys.
  await page.evaluate(() => {
    window.sample = [{terminal: "old output\n Ask · Tests\n │ Which suite?\n ❯ 1. Unit\n  2. All\n" +
      " ↑/↓ to navigate · enter to confirm · esc to cancel\n"}];
    window.mercuryForeground();
  });
  const menu = chat.locator(".chooser");
  await menu.waitFor();
  assert.match(await chat.innerText(), /Report finished/);
  assert.match(await menu.innerText(), /Which suite/);
  assert.ok(!(await menu.innerText()).includes("old output"));
  assert.ok(await control.isHidden());
  await page.getByRole("button", {name: "Terminal", exact: true}).click();
  await menu.waitFor({state: "detached"});
  await lead.locator(".chooser .chosen").waitFor();
  await page.getByRole("button", {name: "Conversation", exact: true}).click();
  await menu.waitFor();
  assert.ok(await control.isHidden());
  await chat.evaluate(node => {
    node.scrollTop = 0;
    window.sample = undefined;
    window.mercuryForeground();
  });
  await menu.waitFor({state: "detached"});
  await page.evaluate(() => {
    window.sample = [{terminal: " Ask · Tests\n │ Which suite?\n ❯ 1. Unit\n  2. All\n" +
      " ↑/↓ to navigate · enter to confirm · esc to cancel\n"}];
    added.push({id: "claude-current-question", direction: "reply", text: "Which suite?"});
    window.mercuryForeground();
  });
  await jump.click();
  assert.equal((await chat.innerText()).split("Which suite?").length, 2);
  assert.ok(await menu.locator(".chosen").evaluate(n => {
    const rect = n.closest(".transcript").getBoundingClientRect();
    return n.getBoundingClientRect().top >= rect.top && n.getBoundingClientRect().bottom <= rect.bottom;
  }));
  await page.evaluate(() => { window.sample = undefined; window.mercuryForeground(); });
  await menu.waitFor({state: "detached"});
  await chat.getByText("Which suite?", {exact: true}).waitFor();
  await chat.evaluate(node => { node.scrollTop = node.scrollHeight; });
  await control.waitFor({state: "hidden"});
  await page.evaluate(() => { window.added = []; window.mercuryForeground(); });
  await chat.locator("article").nth(1).waitFor({state: "detached"});
}

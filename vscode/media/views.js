// OwnIt's webviews: the Commits and Review sidebar views, the Explainer chat and Settings. The extension posts
// each its whole state; this file draws it and posts back what was clicked. No framework: the views are small, and the graph keeps its SVG nodes between updates
// so commits slide from A's lane to B's when approved and fade out when rejected.
(function () {
  const vscode = acquireVsCodeApi();
  const kind = document.body.dataset.view;
  const app = document.getElementById("app");
  const post = (message) => vscode.postMessage(message);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[ch]);
  // Review's Summary while the commit has no explanation: the writer is on it, is starting, or failed (and why).
  const summaryWait = (w) => {
    if (w && w.problem) {
      return `<p class="small"><span class="tag red">not written</span> The explainer could not write this explanation: ${esc(w.problem)} · <a href="#" class="explain-again">Try again</a></p>`;
    }
    const what = w && !w.running ? "Starting the explainer…" : "The explainer is writing this explanation…";
    return `<p class="muted small"><span class="spinner" aria-hidden="true"></span> ${what}</p>`;
  };
  const short = (sha) => (sha || "").slice(0, 7);
  // [data-cmd] links and buttons run that explain.<name> command.
  const commands = (root) => root.querySelectorAll("[data-cmd]").forEach((el) =>
    el.addEventListener("click", (e) => { e.preventDefault(); post({ type: "command", name: el.dataset.cmd }); }));
  // What OwnIt needs on this machine (the setup screen and Settings): a row each, with its fix and setup button.
  const requirements = (list) => `${(list || []).map((r) => `<div class="req"><span class="${r.ok ? "green-text" : "error"}">${r.ok ? "✓" : "✕"}</span>
      <b>${esc(r.name)}</b> <span class="muted small">${esc(r.detail)}</span>${r.ok ? "" : `<div class="small">${esc(r.fix)}</div>`}
      ${!r.ok && r.install ? `<div class="actions"><button class="install" data-name="${esc(r.name)}" title="${esc(r.install)}">${esc(r.action || `Install ${r.name}`)}</button></div>` : ""}</div>`).join("")}
    <div class="actions"><button class="secondary recheck">Check again</button></div>`;
  const wireRequirements = (root) => {
    root.querySelectorAll(".install").forEach((el) => el.addEventListener("click", () => post({ type: "install", name: el.dataset.name })));
    root.querySelector(".recheck")?.addEventListener("click", () => post({ type: "recheck" }));
  };

  const lastJson = {}; // per pane: the Commits view holds the graph ("main") and Review ("review")
  window.addEventListener("message", (event) => {
    const state = event.data;
    const pane = state.pane || "main";
    const json = JSON.stringify(state);
    if (json === lastJson[pane]) return; // the extension polls; redraw only on change, so typing is never interrupted
    lastJson[pane] = json;
    if (kind === "commits") (pane === "review" ? review.drawReview : drawCommits)(state);
    if (kind === "chat") drawChat(state);
    if (kind === "settings") drawSettings(state);
  });
  post({ type: "ready" });

  // --- Commits: the B/A graph ---------------------------------------------------------------------------

  const ROW = 28;
  const LANE = { b: 14, a: 34, ghost: 54 };
  const SVGNS = "http://www.w3.org/2000/svg";
  let graph;

  function drawCommits(state) {
    if (state.type === "noRepo") return noRepo(state);
    if (state.type === "start") return startFlow(state);
    if (state.type === "planning") return planning(state);
    if (state.type === "error") {
      app.innerHTML = `<p class="error">${esc(state.message)}</p>`;
      graph = undefined;
      return;
    }
    const s = state.status;
    if (!graph) {
      app.innerHTML = `<div class="banner" hidden></div><div class="summary"></div>
        <div class="graph"><svg class="lanes"><path class="line b"/><path class="line a"/></svg><div class="rows"></div></div>
        <div class="legend muted"><span><i class="key approve"></i>on B</span><span><i class="key next"></i>to review</span>
          <span><i class="key patch"></i>patched</span><span><i class="key ghost"></i>rejected</span></div>
        <div class="entries"></div>`;
      graph = { svg: app.querySelector("svg"), rows: app.querySelector(".rows"), dots: new Map() };
    }
    const banner = app.querySelector(".banner");
    banner.hidden = !s.coder;
    if (s.coder) {
      const asked = s.coder.command ? `<div class="mono asked-cmd">${esc(s.coder.command.split("\n")[0])}</div>` : "";
      banner.innerHTML = `<div><b>The coder is asking permission</b><div class="muted">${esc(s.coder.message)}</div>${asked}</div>
        <div class="banner-actions"><button data-act="show">Answer it</button>
        ${state.allowRule ? `<button class="secondary" data-act="allow" title="Add ${esc(state.allowRule)} to this feature's allow list">Always allow <span class="mono">${esc(state.allowRule)}</span></button>` : ""}</div>`;
      banner.querySelector('[data-act="show"]').addEventListener("click", () => post({ type: "command", name: "showCoder" }));
      banner.querySelector('[data-act="allow"]')?.addEventListener("click", () => post({ type: "allow", rule: state.allowRule }));
    }
    const doomed = new Set(state.doomed || []);
    const paused = s.progress.working_on && s.progress.working_on.kind === "paused";
    const atLimit = !paused && s.window.unreviewed >= s.window.max;
    app.querySelector(".graph").classList.toggle("at-limit", atLimit || paused);
    const waiting = s.pending.filter((r) => !r.verdict).length;
    app.querySelector(".summary").innerHTML =
      `<span class="feature">${esc(s.feature)}</span> <span class="muted">→ ${esc(s.target)}</span>` +
      `<span class="pill">${s.done ? "all approved" : `${waiting} to review`}</span>` +
      (s.progress.total ? `<div class="bar" title="${s.progress.on_b} of ${s.progress.total} plan steps on B"><span style="width:${Math.round(100 * s.progress.on_b / s.progress.total)}%"></span></div>
        <div class="muted small">${s.progress.on_b} of ${s.progress.total} steps on B · ${working(s.progress.working_on)}</div>` : "") +
      `<div class="lead small ${atLimit ? "amber-text" : "muted"}" title="Commits with no verdict count toward the limit; a patched commit does not">Coder ${s.window.ahead} ahead of B · ${s.window.unreviewed} of ${s.window.max} unreviewed${atLimit ? " (limit reached)" : ""}</div>` +
      (s.progress.skipped && s.progress.skipped.length ? `<div class="warn small">Skipped so far: ${s.progress.skipped.map((n) => `#${n}`).join(", ")} (later steps landed first)</div>` : "");

    // Newest first. Open rejects (not redone yet) sit on top of A's lane as ghosts.
    const items = [];
    s.rejected.filter((e) => !e.resolved_by).forEach((e) => items.push({ ghost: e }));
    [...s.history].reverse().forEach((row) => items.push({ row }));
    items.push({ base: s.target });

    const ys = new Map();
    items.forEach((item, i) => item.row && ys.set(item.row.commit, i * ROW + ROW / 2));
    const height = items.length * ROW;
    graph.svg.setAttribute("height", height);
    graph.svg.style.height = `${height}px`;
    const baseY = height - ROW / 2;
    const bY = ys.get(s.refs.b) ?? baseY;
    const aY = ys.get(s.refs.a) ?? baseY;
    graph.svg.querySelector(".line.b").style.d = `path("M ${LANE.b} ${baseY} L ${LANE.b} ${bY}")`;
    graph.svg.querySelector(".line.a").style.d = s.refs.a === s.refs.b
      ? `path("M ${LANE.b} ${bY} C ${LANE.b} ${bY} ${LANE.b} ${bY} ${LANE.b} ${bY} L ${LANE.b} ${bY}")`
      : `path("M ${LANE.b} ${bY} C ${LANE.b} ${bY - 14} ${LANE.a} ${bY - 8} ${LANE.a} ${bY - 22} L ${LANE.a} ${aY}")`;

    const next = s.pending.find((r) => !r.verdict)?.commit;
    const resolvedBy = new Map(s.rejected.filter((e) => e.resolved_by).map((e) => [e.resolved_by, e]));
    const keep = new Set();
    items.forEach((item, i) => {
      const y = i * ROW + ROW / 2;
      if (item.row) {
        const r = item.row;
        keep.add(r.commit);
        dot(r.commit, r.on_b ? LANE.b : LANE.a, y, cls(r, next) + (doomed.has(r.commit) ? " doomed" : ""));
        const replaced = resolvedBy.get(short(r.commit));
        if (replaced) {
          keep.add(`ghost-${replaced.id}`);
          dot(`ghost-${replaced.id}`, LANE.ghost, y, "ghost");
        }
      } else if (item.ghost) {
        keep.add(`ghost-${item.ghost.id}`);
        dot(`ghost-${item.ghost.id}`, LANE.a, y, "ghost");
      } else {
        keep.add("base");
        dot("base", LANE.b, y, "base");
      }
    });
    graph.dots.forEach((node, key) => {
      if (!keep.has(key)) {
        graph.dots.delete(key);
        node.classList.add("leaving"); // a rejected commit slides out and fades
        setTimeout(() => node.remove(), 700);
      }
    });

    graph.rows.innerHTML = items.map((item) => {
      if (item.base) return `<div class="row base"><span class="muted">${esc(item.base)}</span></div>`;
      if (item.ghost) {
        const e = item.ghost;
        return `<div class="row ghost-row" title="${esc(e.note)}"><span class="step">#${e.step}</span>
          <span class="subject">rejected ${esc(e.subject || e.sha)}</span>${e.reason ? `<span class="tag red">${esc(e.reason)}</span>` : ""}<span class="tag red">redo pending</span></div>`;
      }
      const r = item.row;
      const tags = [];
      if (r.commit === s.refs.b) tags.push(`<span class="tag ref">B</span>`);
      if (r.commit === s.refs.a && s.refs.a !== s.refs.b) tags.push(`<span class="tag ref">A</span>`);
      if (r.resolves) tags.push(`<span class="tag">fixes ${esc(r.resolves)}</span>`);
      const replaced = resolvedBy.get(short(r.commit));
      if (replaced) tags.push(`<span class="tag red" title="${esc(replaced.note)}">replaced ${esc(replaced.sha)}${replaced.reason ? ` (${esc(replaced.reason)})` : ""}</span>`);
      if (r.commit === next) tags.push(`<span class="tag blue">next</span>`);
      else if (!r.on_b && r.verdict === "patch") tags.push(`<span class="tag amber">patched</span>`);
      else if (!r.on_b && r.verdict === "approve") tags.push(`<span class="tag green">approved</span>`);
      else if (!r.on_b && !r.explained) tags.push(`<span class="tag muted">explaining…</span>`);
      const sel = (r.commit === state.selected ? " selected" : "") + (doomed.has(r.commit) ? " doomed" : "");
      return `<div class="row commit${sel}" data-sha="${r.commit}" title="${short(r.commit)} ${esc(r.subject)}">
        <span class="step">#${r.step ?? "?"}</span><span class="subject">${esc(r.subject)}</span>${tags.join("")}</div>`;
    }).join("");
    graph.rows.querySelectorAll(".row.commit").forEach((el) =>
      el.addEventListener("click", () => post({ type: "select", sha: el.dataset.sha })));

    const open = s.open;
    app.querySelector(".entries").innerHTML = open.length
      ? `<div class="heading">Open in scoping.md</div>` + open.map((e) =>
          `<div class="entry ${e.kind}"><div><span class="tag ${e.kind === "steer" ? "" : e.kind === "reject" ? "red" : "amber"}">${esc(e.id)} ${e.kind}${e.step !== null ? ` #${e.step}` : ""}${e.reason ? ` · ${esc(e.reason)}` : ""}</span>
            ${progress(e, s)}</div><div class="note">${esc(e.note)}</div></div>`).join("")
      : "";
  }

  // Where an open entry stands: the coder fixing it, a fix waiting for review, or a fix that was patched again.
  function progress(e, s) {
    if (e.kind === "steer") return `<span class="state muted">standing instruction</span>`;
    const fix = s.pending.filter((r) => r.resolves === e.id).pop();
    if (!fix) return `<span class="state amber-text">coder fixing…</span>`;
    if (fix.verdict === "patch") return `<span class="state amber-text">fix patched again</span>`;
    if (fix.verdict === "approve") return `<span class="state green-text">fix approved</span>`;
    return `<span class="state blue-text">fix ready to review (${short(fix.commit)})</span>`;
  }

  // The Start flow (docs/FLOW.md "Startup"): new feature or continue one; on first use, the interview profile;
  // then a name, and grill-me takes over in the chat. Which screen is up lives here, so a poll never resets it.
  let startStep = "choose";
  let pickedProfile;

  // The open folder is not a git repository (or has no commit yet): OwnIt cannot start until it is.
  function noRepo(state) {
    graph = undefined;
    app.innerHTML = state.folder ? `<div class="form">
        <div class="heading">This folder is not a git repository</div>
        <p>OwnIt works on git branches, so it needs a repository with at least one commit.
          <span class="muted">${esc(state.folder)}</span></p>
        <p class="muted small">If this project is a repository inside a subfolder, open that folder instead
          (File &gt; Open Folder).</p>
        <p class="small">To start one here, run <code>git init</code> and make a first commit in the terminal, then
          reload the window.</p></div>`
      : `<div class="form"><div class="heading">Open a folder</div>
        <p>Open the folder of a git repository (File &gt; Open Folder) to use OwnIt.</p></div>`;
    commands(app);
  }

  function startFlow(state) {
    graph = undefined;
    const features = state.features || [];
    const profile = state.profile || { configured: true, choices: [] };
    const stageTag = { planning: `<span class="tag blue">planning</span>`, coding: `<span class="tag amber">in review</span>`,
      done: `<span class="tag green">ready to sign off</span>` };
    const cmd = () => commands(app);
    const back = state.current ? `<a href="#" class="cancel">Back to ${esc(state.current)}</a>` : "";
    const config = state.config || { initialized: true, target: {} };
    const missingBanner = (state.missing || []).length ? `<div class="banner missing"><div><b>Missing: ${state.missing.map((m) => esc(m.name)).join(", ")}</b>
        <div class="small">${esc(state.missing[0].fix)}</div></div><div class="banner-actions">${state.missing.some((m) => m.install) ? `<button data-cmd="installMissing">Install</button>` : ""}<button class="secondary" data-cmd="settings">Open Settings</button></div></div>` : "";

    // First run: nothing starts until what OwnIt needs is there. One row per requirement, each with its fix.
    if ((state.missing || []).length) {
      app.innerHTML = `<div class="form"><div class="heading">Set up OwnIt</div>
        <p class="muted small">OwnIt needs these on this machine. Each button runs its setup in a terminal you can watch.</p>
        ${requirements(state.requirements)}</div>`;
      wireRequirements(app);
      return;
    }

    if (!config.initialized) {
      app.innerHTML = `${missingBanner}<div class="form">
        <div class="heading">Set up this repository</div>
        <p>OwnIt is not set up here yet. Setting up writes <code>.ownit/config.json</code>, adds OwnIt's hook to
          <code>.claude/settings.json</code> and copies its skills to <code>.claude/skills/</code>, then <b>commits</b>
          those files, because the coder's worktree only gets committed setup. Nothing is pushed.</p>
        <p class="muted small">Pull requests will target <b>${esc(config.target.name || "no branch found")}</b>
          (${esc(config.target.source || "")}). Change it in <a href="#" data-cmd="settings">Settings</a>.</p>
        <div class="actions"><button data-cmd="init">Set up and commit…</button></div></div>`;
      cmd();
      return;
    }

    if (startStep === "continue") {
      const rows = features.map((f) => `<div class="choice feature-row" data-name="${esc(f.name)}">
          <span><b>${esc(f.name)}</b>${stageTag[f.stage] || ""}<br><span class="muted">${esc(f.title || "no plan yet")}</span></span></div>`).join("");
      app.innerHTML = `<div class="form">
        <div class="heading">Continue a feature</div>
        ${features.length ? rows : `<p>No features have been worked on in this repository yet. Start a new feature instead.</p>
          <div class="actions"><button class="go-new">New feature</button></div>`}
        <p class="muted small"><a href="#" class="back">Back</a></p></div>`;
      app.querySelectorAll(".feature-row").forEach((el) =>
        el.addEventListener("click", () => { startStep = "choose"; post({ type: "continueFeature", name: el.dataset.name }); }));
      app.querySelector(".go-new")?.addEventListener("click", () => { startStep = profile.configured ? "name" : "profile"; startFlow(state); });
      app.querySelector(".back").addEventListener("click", (e) => { e.preventDefault(); startStep = "choose"; startFlow(state); });
      return;
    }

    if (startStep === "profile") {
      pickedProfile = pickedProfile || profile.choices[0]?.id;
      const cards = profile.choices.map((p) => `<label class="choice"><input type="radio" name="profile" value="${esc(p.id)}"
          ${p.id === pickedProfile ? "checked" : ""}><span><b>${esc(p.id)}</b><br><span class="muted">${esc(p.summary)}</span></span></label>`).join("");
      app.innerHTML = `<div class="form">
        <div class="heading">First time in this repository</div>
        <p>Pick an interview profile. It decides what grill-me pushes hardest on while planning. It always covers the
          same four areas (mechanics, trade-offs, failure modes, ownership); the profile only changes the emphasis.
          You choose once for this repository.</p>
        ${cards}
        <div class="actions"><button class="go">Use this profile</button></div>
        <p class="muted small"><a href="#" class="back">Back</a></p></div>`;
      app.querySelectorAll('input[name="profile"]').forEach((el) => el.addEventListener("change", () => { pickedProfile = el.value; }));
      app.querySelector(".go").addEventListener("click", () => {
        post({ type: "setProfile", id: pickedProfile });
        startStep = "name";
      });
      app.querySelector(".back").addEventListener("click", (e) => { e.preventDefault(); startStep = "choose"; startFlow(state); });
      return;
    }

    if (startStep === "name") {
      app.innerHTML = `<div class="form">
        <div class="heading">New feature</div>
        <p>Name the feature. grill-me then interviews you in the Explainer chat: first your picture of the codebase,
          then the feature, then each step, and drafts the plan for you to approve. The interview starts skeptical.</p>
        <label class="field">Feature name<input type="text" class="name" placeholder="tags" spellcheck="false"></label>
        <div class="error-text name-error" hidden>Lower-case letters, digits, '.', '_' or '-', and not a name already used.</div>
        <div class="actions"><button class="go">Start the interview</button></div>
        <p class="muted small"><a href="#" class="back">Back</a></p></div>`;
      const name = app.querySelector(".name");
      const used = new Set(features.map((f) => f.name));
      name.focus();
      name.addEventListener("input", () => { app.querySelector(".name-error").hidden = true; });
      app.querySelector(".go").addEventListener("click", () => {
        if (!/^[a-z0-9][a-z0-9._-]*$/.test(name.value) || used.has(name.value)) {
          app.querySelector(".name-error").hidden = false;
          name.focus();
          return;
        }
        startStep = "choose";
        post({ type: "startNew", name: name.value });
      });
      name.addEventListener("keydown", (e) => e.key === "Enter" && app.querySelector(".go").click());
      app.querySelector(".back").addEventListener("click", (e) => { e.preventDefault(); startStep = "choose"; startFlow(state); });
      return;
    }

    const logo = (document.querySelector('link[href*="views.css"]') || {}).href?.replace(/views\.css.*$/, "icon.png");
    app.innerHTML = `${missingBanner}<div class="form">
      ${logo ? `<div class="brand"><img src="${esc(logo)}" alt="" width="56" height="56"><div><b>OwnIt</b><div class="muted small">Ship code you understand.</div></div></div>` : ""}
      <div class="actions"><button class="go-chat wide">💬 Chat with the explainer</button></div>
      <p class="muted small">Ask about the code without starting anything. When you describe something to build, it offers to start a feature.</p>
      <div class="heading">Build</div>
      <p>The coder implements a plan one commit at a time, at most a few commits ahead of you, and you review each one.</p>
      <div class="actions"><button class="secondary go-new">New feature</button><button class="secondary go-continue">Continue a feature</button></div>
      <p class="muted small">${back ? back + " · " : ""}First time here? <a href="#" data-cmd="init">Set up this repository</a></p></div>`;
    app.querySelector(".go-new").addEventListener("click", () => { startStep = profile.configured ? "name" : "profile"; startFlow(state); });
    app.querySelector(".go-continue").addEventListener("click", () => { startStep = "continue"; startFlow(state); });
    app.querySelector(".go-chat").addEventListener("click", () => post({ type: "openGeneral" }));
    app.querySelector(".cancel")?.addEventListener("click", (e) => { e.preventDefault(); post({ type: "cancelStart" }); });
    cmd();
  }

  function modelOptions(current) {
    const names = { default: "Default (Claude Code's own setting)", opus: "Opus", sonnet: "Sonnet", haiku: "Haiku" };
    return Object.entries(names).map(([id, label]) => `<option value="${id}" ${id === current ? "selected" : ""}>${label}</option>`).join("");
  }

  // Settings: an editor tab opened from the gear on the Commits view.
  function drawSettings(state) {
    if (state.type === "error") {
      app.innerHTML = `<div class="settings"><h2>OwnIt Settings</h2><p class="error">${esc(state.message)}</p></div>`;
      return;
    }
    const { config, profile } = state;
    const s = config.settings;
    const branchOptions = [`<option value="" ${s.integration_branch ? "" : "selected"}>Default (${esc(config.target.name || "none found")}, ${esc(config.target.source)})</option>`]
      .concat(config.branches.map((b) => `<option value="${esc(b)}" ${b === s.integration_branch ? "selected" : ""}>${esc(b)}</option>`)).join("");
    const profiles = profile.choices.map((p) => `<label class="choice"><input type="radio" name="profile" value="${esc(p.id)}"
        ${p.id === profile.id && profile.configured ? "checked" : ""}><span><b>${esc(p.id)}</b><br><span class="muted">${esc(p.summary)}</span></span></label>`).join("");
    app.innerHTML = `<div class="settings">
      <h2>OwnIt Settings</h2>
      <p class="muted">Saved to this repository's <code>.ownit/</code>. <a href="#" class="open-config">Open config.json</a></p>
      <div class="setting">
        <div class="heading">Repository</div>
        ${config.initialized ? `<p>Set up <span class="tag green">ready</span></p>`
          : `<p>Not set up yet <span class="tag amber">needs setup</span></p><div class="actions"><button class="secondary" data-cmd="init">Set up and commit…</button></div>`}
      </div>
      <div class="setting">
        <label class="field"><span class="heading">Target branch</span>
          <span class="muted small">Where the pull request goes, and what each feature starts from.</span>
          <select class="branch">${branchOptions}</select></label>
      </div>
      <div class="setting">
        <label class="field"><span class="heading">How far the coder may get ahead</span>
          <span class="muted small">Commits written but not yet reviewed before the coder waits for you (1 to 10).</span>
          <input type="number" class="ahead" min="1" max="10" value="${s.max_unverified}"></label>
      </div>
      <div class="setting">
        <label class="field"><span class="heading">Pre-flight questions per commit</span>
          <span class="muted small">True/false questions in the pre-flight check before each approval, from a single function up to
            the whole commit (3 to 10). 80% or more passes.</span>
          <input type="number" class="quiz-questions" min="3" max="10" value="${s.quiz_questions ?? 5}"></label>
      </div>
      <div class="setting">
        <label class="field"><span class="heading">Ponytail (smallest change)</span>
          <span class="muted small">How strictly the coder keeps each change minimal: reuse existing code, then the
            standard library, then the least new code. Lite is the loosest, ultra the strictest.</span>
          <select class="ponytail">${["lite", "full", "ultra", "off"].map((m) =>
            `<option value="${m}"${(s.ponytail || "full") === m ? " selected" : ""}>${m}${m === "full" ? " (default)" : ""}</option>`).join("")}</select></label>
      </div>
      <div class="setting">
        <label class="field"><span class="heading">Test command</span>
          <span class="muted small">What the explainer runs at each commit, in a scratch copy of it. Empty: guessed
            (npm, pnpm or yarn test, go test, cargo test, or pytest with the project's .venv).</span>
          <input type="text" class="test-command" value="${esc(s.test_command || "")}" placeholder="guessed" spellcheck="false"></label>
      </div>
      <div class="setting">
        <div class="heading">Interview profile</div>
        <p class="muted small">What grill-me pushes hardest on while planning.${profile.configured ? "" : " Not chosen yet."}</p>
        ${profiles}
      </div>
      <div class="setting">
        <div class="heading">You and the explainer</div>
        <p class="muted small">Saved for you in VS Code, for every repository. The explainer pitches what it says at this.</p>
        <div class="you-profiles">${Object.entries(state.profiles || {}).map(([id, p]) => `<label class="reason"><input type="radio" name="you-profile" value="${id}" ${state.you.profile === id ? "checked" : ""}> ${esc(p.label)}</label>`).join("")}</div>
        <label class="field"><span class="muted small">How much detail</span><select class="you-detail">
          ${["brief", "standard", "detailed"].map((v) => `<option value="${v}" ${state.you.detail === v ? "selected" : ""}>${v}</option>`).join("")}</select></label>
        <label class="field"><span class="muted small">How well you know this codebase</span><select class="you-familiarity">
          ${[["new", "new to it"], ["familiar", "familiar"], ["expert", "know it well"]].map(([v, l]) => `<option value="${v}" ${state.you.familiarity === v ? "selected" : ""}>${l}</option>`).join("")}</select></label>
        <label class="field"><span class="muted small">About you (optional): background, what you want from explanations</span>
          <textarea class="you-about" rows="2" placeholder="PhD student in ecology; comfortable with Python, new to testing.">${esc(state.you.about)}</textarea></label>
        <label class="reason"><input type="checkbox" class="you-walkthrough" ${state.you.walkthrough ? "checked" : ""}> Walk me through each commit as it comes up</label>
        <label class="reason"><input type="checkbox" class="you-full-in-chat" ${state.you.fullInChat !== false ? "checked" : ""}> Post the full explanation of each commit in the chat (the Review panel shows a short summary either way)</label>
        <label class="field"><span class="muted small">Summary in the Review panel</span><select class="you-summary-style">
          ${[["bullets", "bullet points"], ["paragraph", "short paragraph"]].map(([v, l]) => `<option value="${v}" ${(state.you.summaryStyle || "bullets") === v ? "selected" : ""}>${l}</option>`).join("")}</select></label>
      </div>
      <div class="setting">
        <div class="heading">Claude Code</div>
        <label class="field"><span class="muted small">Coder model</span><select class="coder-model">${modelOptions(state.agent.coderModel)}</select></label>
        <label class="field"><span class="muted small">grill-me and explainer model</span><select class="explainer-model">${modelOptions(state.agent.explainerModel)}</select></label>
        <label class="field"><span class="muted small">Pre-flight questions model (prepares them ahead; a faster one is ready sooner. default: the explainer's)</span><select class="quiz-model">${modelOptions(state.agent.quizModel)}</select></label>
        <label class="field"><span class="muted small">Claude Code command (empty: <code>claude</code> from PATH)</span>
          <input type="text" class="command" value="${esc(state.agent.command)}" placeholder="claude" spellcheck="false"></label>
      </div>
      <div class="setting">
        <div class="heading">Requirements</div>
        ${requirements(state.requirements)}
      </div>
      <div class="actions"><button class="save">Save</button></div>
      <p class="error-text save-error" hidden></p>
      <p class="muted small">Core: ${esc(state.core)} · extension ${esc(state.version)}</p>
    </div>`;
    app.querySelector(".save").addEventListener("click", () => {
      const ahead = Number(app.querySelector(".ahead").value);
      if (!(ahead >= 1 && ahead <= 10)) {
        const err = app.querySelector(".save-error");
        err.textContent = "How far ahead must be a number from 1 to 10.";
        err.hidden = false;
        return;
      }
      const questions = Number(app.querySelector(".quiz-questions").value);
      if (!(Number.isInteger(questions) && questions >= 3 && questions <= 10)) {
        const err = app.querySelector(".save-error");
        err.textContent = "Pre-flight questions must be a whole number from 3 to 10.";
        err.hidden = false;
        return;
      }
      post({ type: "save", integration_branch: app.querySelector(".branch").value, max_unverified: ahead,
        quiz_questions: questions, ponytail: app.querySelector(".ponytail").value,
        test_command: app.querySelector(".test-command").value.trim(),
        profile: app.querySelector('input[name="profile"]:checked')?.value, currentProfile: profile.configured ? profile.id : null,
        coderModel: app.querySelector(".coder-model").value,
        explainerModel: app.querySelector(".explainer-model").value, quizModel: app.querySelector(".quiz-model").value, command: app.querySelector(".command").value.trim(),
        you: { profile: app.querySelector('input[name="you-profile"]:checked')?.value || "custom",
          detail: app.querySelector(".you-detail").value, familiarity: app.querySelector(".you-familiarity").value,
          about: app.querySelector(".you-about").value.trim(), walkthrough: app.querySelector(".you-walkthrough").checked,
          fullInChat: app.querySelector(".you-full-in-chat").checked,
          summaryStyle: app.querySelector(".you-summary-style").value } });
    });
    wireRequirements(app);
    // Picking a profile fills in its detail and familiarity; they can still be changed (that makes it "custom").
    app.querySelectorAll('input[name="you-profile"]').forEach((el) => el.addEventListener("change", () => {
      const preset = (state.profiles || {})[el.value];
      if (preset && el.value !== "custom") {
        app.querySelector(".you-detail").value = preset.detail;
        app.querySelector(".you-familiarity").value = preset.familiarity;
      }
    }));
    app.querySelectorAll(".you-detail, .you-familiarity").forEach((el) => el.addEventListener("change", () => {
      const custom = app.querySelector('input[name="you-profile"][value="custom"]');
      if (custom) custom.checked = true;
    }));
    app.querySelector(".open-config").addEventListener("click", (e) => { e.preventDefault(); post({ type: "openConfig" }); });
    commands(app);
  }

  // A file as a small colored type badge (like an editor's file icon), its name, and its folder dimmed.
  const FILE_TYPES = { py: ["PY", "#3572a5"], ts: ["TS", "#3178c6"], tsx: ["TSX", "#3178c6"], js: ["JS", "#e8d44d"],
    jsx: ["JSX", "#e8d44d"], mjs: ["JS", "#e8d44d"], json: ["{}", "#cbcb41"], md: ["MD", "#519aba"], css: ["CSS", "#563d7c"],
    scss: ["SCSS", "#c6538c"], html: ["HTML", "#e34c26"], yml: ["YML", "#cb171e"], yaml: ["YML", "#cb171e"], toml: ["TOML", "#9c4221"],
    sh: ["SH", "#89e051"], go: ["GO", "#00add8"], rs: ["RS", "#dea584"], java: ["JAVA", "#b07219"], c: ["C", "#555555"],
    cpp: ["C++", "#f34b7d"], h: ["H", "#555555"], cs: ["C#", "#178600"], rb: ["RB", "#701516"], swift: ["SWIFT", "#f05138"],
    kt: ["KT", "#a97bff"], sql: ["SQL", "#e38c00"], txt: ["TXT", "#888888"], svg: ["SVG", "#ffb13b"], png: ["IMG", "#a074c4"],
    jpg: ["IMG", "#a074c4"], ipynb: ["NB", "#da5b0b"], r: ["R", "#198ce7"] };
  /** Five blocks, green for added lines and red for removed, like GitHub's diffstat. */
  function changeBar(added, removed) {
    const total = added + removed;
    if (!total) return "";
    const green = Math.round((added / total) * 5);
    return `<span class="cbar" aria-hidden="true">${"<i class=\"a\"></i>".repeat(green)}${"<i class=\"d\"></i>".repeat(5 - green)}</span>`;
  }

  function fileChip(path) {
    const name = String(path).replace(/\/$/, "").split("/").pop();
    const dir = String(path).slice(0, String(path).length - name.length);
    const folder = String(path).endsWith("/");
    const ext = folder ? "" : (name.includes(".") ? name.split(".").pop().toLowerCase() : "");
    const [label, color] = folder ? ["DIR", "#8a8a8a"] : FILE_TYPES[ext] || [(ext || "FILE").slice(0, 4).toUpperCase(), "#8a8a8a"];
    const test = /(^|\/)(tests?|__tests__|spec)\/|(^|\/)test_|_test\.|\.(test|spec)\./i.test(path);
    return `<span class="file-chip" title="${esc(path)}"><span class="ftype" style="--ft:${color}">${esc(label)}</span>` +
      `${dir ? `<span class="fdir">${esc(dir)}</span>` : ""}<span class="fbase">${esc(name)}</span>${test ? `<span class="ftest">test</span>` : ""}</span>`;
  }

  // Planning: grill-me is interviewing in the chat; once it saved a draft plan, the engineer approves it here (Gate 2).
  function planning(state) {
    graph = undefined;
    const d = state.draft || {};
    // Each step its own card in its own color, so steps are easy to tell apart; long fields become bullet points.
    const bullets = (text) => {
      const parts = String(text || "").split(/;\s+|\.\s+(?=[A-Z`])/).map((p) => p.trim().replace(/\.$/, "")).filter(Boolean);
      return parts.length > 1 ? `<ul>${parts.map((p) => `<li>${esc(p)}</li>`).join("")}</ul>` : `<p>${esc(parts[0] || "")}</p>`;
    };
    const steps = d.plan ? d.plan.steps.map((s, i) => `<div class="plan-step" style="--step: var(--step-${i % 6})">
        <div class="plan-step-head"><span class="step-num">${s.number}</span><b>${esc(s.title)}</b>
          ${s.risk ? `<span class="tag amber">risk: ${esc(s.risk)}</span>` : ""}
          ${(s.depends_on || []).length ? `<span class="tag muted">after ${s.depends_on.map((n) => `#${n}`).join(", ")}</span>` : ""}</div>
        <div class="plan-field"><span class="plan-label">What</span>${bullets(s.intent)}</div>
        ${s.acceptance ? `<div class="plan-field"><span class="plan-label">Done when</span>${bullets(s.acceptance)}</div>` : ""}
        ${s.touches.length ? `<div class="plan-field"><span class="plan-label">Files</span><div class="plan-files">${s.touches.map(fileChip).join("")}</div></div>` : ""}</div>`).join("") : "";
    app.innerHTML = `<div class="form">
      <div class="summary"><span class="feature">${esc(state.feature)}</span><span class="pill">planning</span></div>
      ${d.plan ? `<div class="heading">Plan: ${esc(d.plan.title)}</div><div class="plan-steps">${steps}</div>
          <div class="actions"><button class="approve-plan">Approve plan and start coding</button>
            <button class="secondary show-chat">Ask for changes in the chat</button></div>
          ${d.spec ? "" : `<p class="warn small">grill-me has not saved your confirmed spec summary yet, so scoping.md will hold the plan only.</p>`}`
        : `${state.busy && state.running ? `<p class="loading-line"><span class="spinner" aria-hidden="true"></span>${esc(state.activity || "grill-me is getting ready…")}</p>` : ""}
           <p>grill-me is interviewing you in the Explainer chat. Answer there; the draft plan appears here when it is ready.</p>
           ${d.error ? `<p class="warn small">The saved draft is not valid yet: ${esc(d.error)}</p>` : ""}
           <div class="actions"><button class="show-chat">Open the chat</button>
             ${state.running ? `<button class="secondary finish-interview">Write the plan now</button>` : ""}</div>`}
      <p class="muted small"><a href="#" data-cmd="start">Start or continue another feature</a> · <a href="#" data-cmd="discard">Discard ${esc(state.feature)}</a></p></div>`;
    app.querySelector(".approve-plan")?.addEventListener("click", (e) => {
      e.target.disabled = true;
      post({ type: "approvePlan" });
    });
    app.querySelectorAll(".show-chat").forEach((el) => el.addEventListener("click", () => post({ type: "showChat" })));
    app.querySelector(".finish-interview")?.addEventListener("click", (e) => {
      e.target.disabled = true;
      post({ type: "finishInterview" });
    });
    commands(app);
  }

  function working(w) {
    if (!w) return "every step written";
    if (w.kind === "fix") return `coder fixing ${esc(w.entry.id)} (${w.entry.kind} of #${w.entry.step})`;
    if (w.kind === "waiting") return "coder waiting for your review";
    if (w.kind === "paused") return `coder paused: the redo of #${w.entry.step} awaits your review`;
    return `coder on #${w.number} ${esc(w.title)}`;
  }

  function cls(r, next) {
    if (r.commit === next) return "next";
    if (r.verdict === "patch") return "patch";
    if (r.verdict === "approve" || r.on_b) return "approve";
    return "pending";
  }

  function dot(key, x, y, klass) {
    let node = graph.dots.get(key);
    if (!node) {
      node = document.createElementNS(SVGNS, "circle");
      node.setAttribute("r", key === "base" ? 4 : 6);
      node.style.cx = `${x}px`;
      node.style.cy = `${y}px`;
      graph.svg.appendChild(node);
      graph.dots.set(key, node);
      node.getBoundingClientRect(); // so a new dot fades in rather than appearing mid-transition
    }
    node.setAttribute("class", `dot ${klass}`);
    node.style.cx = `${x}px`;
    node.style.cy = `${y}px`;
  }

  // --- Review: the selected commit, drawn below the graph in the same view (its own #review root) ------------
  const review = (() => {
  const app = document.getElementById("review") || document.getElementById("app");
  // (section start) --------------------------------------------------------------------

  let draft = null; // {action, sha, text} while a patch or reject note is being typed
  let lastDraftId = 0; // the last note drafted in the chat that was put into the box

  let showTimeline = false; // the Review view's Timeline tab (per view, not saved)

  function drawReview(state) {
    reviewKeys = null;
    lastReview = state;
    if (showTimeline && state.timeline && state.type !== "empty") return drawTimeline(state);
    if (state.type === "empty") {
      app.innerHTML = ""; // nothing to review yet: the pane hides
      return;
    }
    if (state.type === "idle") {
      const w = state.progress && state.progress.working_on;
      const now = state.coder ? "The coder is waiting on a permission prompt: answer it in its terminal."
        : w && w.kind === "fix" ? `The coder is fixing ${esc(w.entry.id)}: "${esc(w.entry.note)}". Its fix will show up here.`
        : w && w.kind === "paused" ? `The coder is paused until the redo of #${w.entry.step} is approved. It will show up here.`
        : w && w.kind === "step" ? `The coder is writing step #${w.number}, ${esc(w.title)}. It will show up here when it is committed.`
        : "The coder is working; new commits show up here.";
      app.innerHTML = `<div class="head"><div class="title">Nothing to review yet</div></div><p class="pad">${now}</p>
        ${state.timeline && state.timeline.length ? `<p class="muted small"><a href="#" class="timeline-link">See the timeline</a></p>` : ""}`;
      app.querySelector(".timeline-link")?.addEventListener("click", (e) => { e.preventDefault(); showTimeline = true; drawReview(state); });
      return;
    }
    if (state.type === "signoff") return drawSignoff(state);
    const { show, row, html, isNext, position, total, entry, drops } = state;
    if (state.draft && state.draft.id !== lastDraftId) {
      lastDraftId = state.draft.id;
      draft = { action: state.draft.action, sha: state.draft.sha, text: state.draft.text, reason: state.draft.reason };
    }
    const verdictLine = row.on_b ? "on B"
      : row.verdict === "approve" ? "approved; B moves once the earlier patch is fixed"
      : row.verdict === "patch" ? "patched; the coder is fixing it" : isNext ? "next to review" : "waiting for earlier commits";
    const plan = show.plan || {};
    const outside = plan.outside_touches || [];
    const usedBy = groupBy((show.used_by || []).filter((u) => !/^\.(claude|explain|ownit)\//.test(u.file)), (u) => u.symbol); // not the tool's own skill copies
    const read = new Set(state.read || []);
    const unread = show.files.filter((f) => !read.has(f.path)).length;
    const locked = unread > 0 || state.quizzing;
    const gate = !isNext ? ""
      : state.quizzing ? `<div class="gate blue-text small">${quizProgress(state.quizRounds, state.quizQuestions)}Pre-flight check in progress: answer at the highlighted code or in the chat. 80% or more passes and records the approval. <a href="#" class="cancel-quiz">Cancel check</a></div>`
      : unread ? `<div class="gate muted small">Scroll to the end of ${unread} more file${unread === 1 ? "" : "s"} to unlock Approve. Patch and Reject work now.</div>`
      : row.quiz === "fail" ? `<div class="gate amber-text small">Last pre-flight check not passed. Approve to try again, or ask the explainer first.</div>`
      : `<div class="gate muted small">Every file read. Approve starts a short pre-flight check in the chat.</div>`;
    const actions = isNext ? `<div class="actions review-actions">
        <button data-act="approve" ${locked ? "disabled" : ""} title="${unread ? "Read every file first" : "Starts the pre-flight check"}">✓ Approve</button>
        <button class="secondary" data-act="patch">✎ Patch</button>
        <button class="secondary danger" data-act="reject">✕ Reject</button></div>
        <div class="note-box" hidden><div class="drops warn" hidden></div>
        <div class="reasons" hidden><span class="muted small">Why?</span>${REASONS.map(([id, label]) => `<label class="reason"><input type="radio" name="reason" value="${id}"> ${label}</label>`).join("")}
          <a href="#" class="help-reject small">Help me say why</a></div>
        <textarea rows="3"></textarea>
        <div class="actions"><button data-act="send"></button><button class="secondary" data-act="cancel">Cancel</button></div></div>` : "";
    const closed = new Set([...app.querySelectorAll("details:not([open]) summary")].map((el) => el.firstChild?.textContent?.trim()));
    app.innerHTML = `<div class="sticky">
      <div class="head">
        ${position ? `<div class="progress">Commit ${position} of ${total} to review</div>` : ""}
        <div class="title">#${show.step ?? "?"} ${esc(show.title || show.subject)}</div>
        <div class="muted" title="${esc(show.subject)}">${short(show.commit)}${show.resolves ? ` · fixes ${esc(show.resolves)}` : ""} · ${verdictLine} · <a href="#" class="walk">walk me through it</a> · <a href="#" class="timeline-link">timeline</a> · <a href="#" class="try" title="Opens a terminal on a separate copy of the code at this commit, to run it or its tests">test this code</a></div>
      </div>
      ${checks(show, state.testing)}
      ${entry ? `<div class="asked"><span class="tag ${entry.kind === "reject" ? "red" : "amber"}">${esc(entry.id)} ${entry.kind}${entry.reason ? ` · ${esc(entry.reason)}` : ""}</span> You asked: ${esc(entry.note)}${show.replaces ? ` · <a href="#" class="compare">compare with the rejected version</a>` : ""}</div>` : ""}
      ${actions}${gate}${isNext ? `<div class="keys muted">A approve · P patch · R reject · J/K files · Enter open</div>` : ""}</div>
      <details open class="review-files"><summary>Files <span class="muted small">${show.files.length - unread} of ${show.files.length} read · <span class="add">+${show.files.reduce((n, f) => n + f.added, 0)}</span> <span class="del">−${show.files.reduce((n, f) => n + f.removed, 0)}</span></span> <a href="#" class="open-all">open all</a></summary>
        ${show.files.map((f) => `<div class="file" data-path="${esc(f.path)}"><span class="read-mark ${read.has(f.path) ? "green-text" : "muted"}" title="${read.has(f.path) ? "Read to the end" : "Not read to the end yet"}">${read.has(f.path) ? "✓" : "○"}</span><span class="fname">${fileChip(f.path)}</span>
          <span class="fstat">${f.status === "modified" ? "" : `<span class="muted small">${f.status}</span>`} <span class="add">+${f.added}</span> <span class="del">−${f.removed}</span>${changeBar(f.added, f.removed)}</span>
          ${outside.includes(f.path) ? `<span class="tag red" title="Not in the step's touches">outside step</span>` : ""}</div>`).join("")}
      </details>
      <details open class="review-explanation"><summary>Summary</summary>
        ${state.brief ? `<div class="explanation-brief">${state.brief}</div>`
          : html ? "" : summaryWait(state.writer)}
        ${html ? `<details class="full-explanation"><summary class="small">Full explanation</summary><div class="msg explainer explanation-body">${html}</div></details>
          <p class="small"><a href="#" class="show-chat">Open the full explanation in the chat</a></p>` : ""}
      </details>
      <details open><summary>Impact</summary>
        ${show.symbols.length ? `<div class="heading">Changed</div>` + show.symbols.map((sym) =>
          `<div class="sym"><span class="tag ${sym.change === "new" ? "green" : "amber"}">${sym.change}</span> <code>${esc(sym.name)}</code> <span class="muted">${esc(sym.file)}:${sym.line}</span></div>`).join("") : ""}
        ${usedBy.length ? `<div class="heading">Used by</div>` + usedBy.map(([symbol, uses]) =>
          `<div class="uses"><code>${esc(symbol)}</code>${uses.slice(0, 6).map((u) =>
            `<div class="use muted">${esc(u.file)}:${u.line} <span class="mono">${esc(u.text)}</span></div>`).join("")}${uses.length > 6 ? `<div class="muted">and ${uses.length - 6} more</div>` : ""}</div>`).join("") : ""}
        <div class="heading">Plan</div>
        <div class="muted">Depends on ${list(plan.depends_on)} · needed by ${list(plan.needed_by)}</div>
        ${outside.length ? `<div class="warn">Outside this step's touches: ${outside.map(esc).join(", ")}</div>` : ""}
        <div class="heading">Tests</div>
        <div class="muted">Changed: ${show.tests.changed.length ? show.tests.changed.map(esc).join(", ") : "none"}</div>
        ${show.tests.covering.length ? `<div class="muted">Also name changed code: ${show.tests.covering.map(esc).join(", ")}</div>` : ""}
      </details>`;

    app.querySelectorAll("details summary").forEach((el) => closed.has(el.firstChild?.textContent?.trim()) && el.parentElement.removeAttribute("open"));
    app.querySelectorAll(".file").forEach((el) => el.addEventListener("click", () => post({ type: "openFile", path: el.dataset.path })));
    app.querySelector(".walk")?.addEventListener("click", (e) => { e.preventDefault(); post({ type: "walk", sha: show.commit }); });
    app.querySelector(".timeline-link")?.addEventListener("click", (e) => { e.preventDefault(); showTimeline = true; drawReview(state); });
    app.querySelector(".try")?.addEventListener("click", (e) => { e.preventDefault(); post({ type: "tryCode", sha: show.commit }); });
    app.querySelector(".show-chat")?.addEventListener("click", (e) => { e.preventDefault(); post({ type: "jumpTo", sha: show.commit }); });
    app.querySelector(".explain-again")?.addEventListener("click", (e) => { e.preventDefault(); post({ type: "command", name: "explainAgain" }); });
    app.querySelector(".open-all")?.addEventListener("click", (e) => { e.preventDefault(); e.stopPropagation(); post({ type: "openAll" }); });
    const box = app.querySelector(".note-box");
    const area = box?.querySelector("textarea");
    const openBox = (action) => {
      const same = draft?.sha === show.commit && draft.action === action;
      draft = { action, sha: show.commit, text: same ? draft.text : "", reason: same ? draft.reason : undefined };
      box.hidden = false;
      area.value = draft.text;
      area.placeholder = action === "patch" ? "What should the coder change? The commit stays." : "Why? This commit and everything after it are redone.";
      box.querySelector('[data-act="send"]').textContent = action === "patch" ? "Send patch" : "Reject";
      const warn = box.querySelector(".drops");
      const later = action === "reject" ? drops || [] : [];
      warn.hidden = !later.length;
      warn.textContent = later.length
        ? `Rejecting also drops ${later.map((d) => `#${d.step} ${short(d.commit)}`).join(", ")}: they came after this one and are redone too.`
        : "";
      post({ type: "preview", shas: action === "reject" ? [show.commit, ...later.map((d) => d.commit)] : [] });
      box.querySelector(".reasons").hidden = action !== "reject";
      if (action === "reject" && draft.reason) {
        const radio = box.querySelector(`input[name="reason"][value="${draft.reason}"]`);
        if (radio) radio.checked = true;
      }
      area.focus();
    };
    app.querySelectorAll("[data-act]").forEach((el) => el.addEventListener("click", () => {
      const act = el.dataset.act;
      if (act === "approve" && !locked) post({ type: "verdict", sha: show.commit, action: "approve" });
      else if (act === "patch" || act === "reject") openBox(act);
      else if (act === "cancel") { draft = null; box.hidden = true; post({ type: "preview", shas: [] }); }
      else if (act === "send" && area.value.trim()) {
        const reason = box.querySelector('input[name="reason"]:checked')?.value;
        if (draft.action === "reject" && !reason) {
          box.querySelector(".reasons").classList.add("missing");
          return;
        }
        post({ type: "verdict", sha: show.commit, action: draft.action, note: area.value.trim(), reason });
        draft = null;
      }
    }));
    area?.addEventListener("input", () => draft && (draft.text = area.value));
    box?.querySelectorAll('input[name="reason"]').forEach((el) => el.addEventListener("change", () => {
      if (draft) draft.reason = el.value;
      box.querySelector(".reasons").classList.remove("missing");
    }));
    box?.querySelector(".help-reject")?.addEventListener("click", (e) => { e.preventDefault(); post({ type: "helpReject", sha: show.commit }); });
    app.querySelector(".compare")?.addEventListener("click", (e) => { e.preventDefault(); post({ type: "compareRejected" }); });
    app.querySelector(".cancel-quiz")?.addEventListener("click", (e) => { e.preventDefault(); post({ type: "cancelQuiz" }); });
    reviewKeys = { show, isNext, openBox, locked };
    markFile();
    if (draft && draft.sha === show.commit && box) openBox(draft.action); // keep a half-typed note across refreshes
  }

  // Every verdict in order: what was approved, patched and fixed, rejected and redone, steered, and the interview.
  let lastReview = null;
  const EVENT_CLASS = { approve: "green", fix: "green", patch: "amber", reject: "red", pending: "blue", steer: "", interview: "green" };
  const EVENT_LABEL = { approve: "approved", fix: "fix", patch: "patched", reject: "rejected", pending: "to review", steer: "steer", interview: "interview" };
  function drawTimeline(state) {
    app.innerHTML = `<div class="head"><div class="title">Timeline</div>
      <div class="muted small">Every verdict so far, oldest first. <a href="#" class="back">Back to the commit</a></div></div>
      <ol class="timeline">${state.timeline.map((e) => `<li class="event ${e.kind}" ${e.sha ? `data-sha="${e.sha}"` : ""}>
        <span class="tag ${EVENT_CLASS[e.kind]}">${EVENT_LABEL[e.kind]}</span> <span>${esc(e.text)}</span></li>`).join("")
        || `<li class="muted">Nothing reviewed yet.</li>`}</ol>`;
    app.querySelector(".back").addEventListener("click", (ev) => { ev.preventDefault(); showTimeline = false; drawReview(lastReview); });
    app.querySelectorAll(".event[data-sha]").forEach((el) => el.addEventListener("click", () => {
      showTimeline = false;
      post({ type: "select", sha: el.dataset.sha });
    }));
  }

  // Keyboard review: A / P / R act on the commit up for review, J / K move through its files, Enter opens one.
  let reviewKeys = null;
  let fileIndex = -1;
  function markFile() {
    const files = [...app.querySelectorAll(".file")];
    if (fileIndex >= files.length) fileIndex = files.length - 1;
    files.forEach((el, i) => el.classList.toggle("focused", i === fileIndex));
    files[fileIndex]?.scrollIntoView({ block: "nearest" });
  }
  if (kind === "commits") {
    document.addEventListener("keydown", (e) => {
      if (!reviewKeys || e.metaKey || e.ctrlKey || e.altKey || e.target.closest("textarea, input")) return;
      const key = e.key.toLowerCase();
      const files = app.querySelectorAll(".file");
      if (key === "a" && reviewKeys.isNext && !reviewKeys.locked) post({ type: "verdict", sha: reviewKeys.show.commit, action: "approve" });
      else if ((key === "p" || key === "r") && reviewKeys.isNext) reviewKeys.openBox(key === "p" ? "patch" : "reject");
      else if (key === "j") { fileIndex = Math.min(fileIndex + 1, files.length - 1); markFile(); }
      else if (key === "k") { fileIndex = Math.max(fileIndex - 1, 0); markFile(); }
      else if (key === "enter" && files[fileIndex]) post({ type: "openFile", path: files[fileIndex].dataset.path });
      else return;
      e.preventDefault();
    });
  }

  function drawSignoff(state) {
    const iv = state.interview;
    let body;
    if (iv && iv.attested) {
      body = `<p>Signed off: attested in <code>${esc(iv.attested.slice(0, 7))}</code> on B.</p>
        <blockquote>${esc(iv.summary)}</blockquote>
        <p class="muted">Nothing left to review here. Merge the PR, or discard the feature from the menu once it is merged.</p>`;
    } else if (iv && iv.current) {
      body = `<p>The explainer's assessment: <b>${iv.assessment === "pass" ? "pass" : "not yet"}</b></p>
        <blockquote>${esc(iv.summary)}</blockquote>
        <p class="muted">Passing is your call. Attest records this summary, adds the stamp commit to B and opens the PR.</p>
        <div class="actions"><button data-act="attest">Attest and open PR</button>
        <button class="secondary" data-act="retake">Retake interview</button></div>`;
    } else {
      body = `<p class="muted">${state.busy ? "The explainer is running the signoff interview in the Explainer view. Answer its questions there." : "The signoff interview runs in the Explainer view."}</p>
        <div class="actions"><button class="secondary" data-act="retake">${state.busy ? "Restart interview" : "Start interview"}</button></div>
        ${iv && !iv.current ? `<p class="muted">An earlier interview is out of date: commits were approved after it.</p>` : ""}`;
    }
    app.innerHTML = `<div class="head"><div class="title">All approved</div><div class="muted">Every plan step is on B.</div></div>${body}
      ${missList(state.misses, state.steps || {})}
      <p class="muted small"><a href="#" class="try">Test the approved code</a>: a terminal on a separate copy of B, to run it before you attest. · <a href="#" class="timeline-link">Timeline</a></p>`;
    app.querySelector(".timeline-link")?.addEventListener("click", (e) => { e.preventDefault(); showTimeline = true; drawReview(state); });
    app.querySelector(".try")?.addEventListener("click", (e) => { e.preventDefault(); post({ type: "tryCode", sha: null }); });
    app.querySelector('[data-act="attest"]')?.addEventListener("click", () => post({ type: "attest" }));
    app.querySelector('[data-act="retake"]')?.addEventListener("click", () => post({ type: "send", text: "Ready to sign off." }));
    app.querySelectorAll(".miss-where").forEach((a) => a.addEventListener("click", (e) => {
      e.preventDefault();
      post({ type: "openQuizLine", commit: a.dataset.commit, where: a.dataset.where });
    }));
  }

  // At signoff: every quiz question missed the first time it was asked, by commit, and what that makes the interview.
  const SIGNOFF_SIZE = {
    none: "Every first-round question right: no signoff questions.",
    refresher: "A few misses: the interview asks one refresher question on each.",
    full: "Several misses: the interview is a full pre-flight round on these areas.",
  };
  function missList(m, steps) {
    if (!m || !m.quizzed) return "";
    const head = `<div class="misses"><div class="heading">Pre-flight check, first try</div>
      <p class="muted small">${m.asked - m.missed} of ${m.asked} right the first time, over ${m.quizzed} commit${m.quizzed === 1 ? "" : "s"}.
      ${esc(SIGNOFF_SIZE[m.size] || "")}</p>`;
    if (!m.misses.length) return `${head}</div>`;
    const byCommit = new Map();
    m.misses.forEach((q) => byCommit.set(q.commit, [...(byCommit.get(q.commit) || []), q]));
    const groups = [...byCommit].map(([commit, qs]) => {
      const step = steps[commit];
      const title = step ? `#${step.step} ${step.subject}` : short(commit);
      const items = qs.map((q) => {
        const said = q.answer === "true" ? "True" : q.answer === "false" ? "False" : q.answer === "dont-know" ? "I don't know" : q.answer;
        return `<li><span class="tag">${esc(q.scope)}</span> ${esc(q.statement)}
          <div class="muted small">You said ${esc(said)}${q.confidence ? ` (${esc(q.confidence)})` : ""}${q.where
            ? ` · <a href="#" class="miss-where" data-commit="${esc(commit)}" data-where="${esc(q.where)}">${esc(q.where)}</a>` : ""}</div></li>`;
      }).join("");
      return `<div class="miss-commit"><div class="small"><b>${esc(title)}</b> <span class="muted">${short(commit)}</span></div><ul>${items}</ul></div>`;
    }).join("");
    return `${head}${groups}</div>`;
  }

  const REASONS = [["misread-plan", "misread the plan"], ["approach", "wrong approach"], ["bug", "bug"],
    ["scope", "out of scope"], ["quality", "quality"], ["other", "other"]];

  // Tests run at this commit (ownit test) and the explainer's acceptance check, as two chips.
  function checks(show, testing) {
    const out = [];
    const t = show.tests_run;
    const which = (t && t.touched) ? "tests for these files" : (t && t.scope) ? "step tests" : "tests";
    if (testing && !t) out.push(`<span class="tag"><span class="spinner" aria-hidden="true"></span> testing the files it touched…</span>`);
    else if (t && t.skipped) out.push(`<span class="tag" title="${esc(t.tail)}">no tests for these files</span>`);
    else if (t) out.push(t.ran === false ? `<span class="tag amber" title="${esc(t.tail)}">tests could not run</span>`
      : `<span class="tag ${t.passed ? "green" : "red"}" title="${esc(t.command)}\n\n${esc(t.tail)}">${which} ${t.passed ? "passed" : "failed"} (${t.seconds} s${t.reused ? ", in the coder's run" : ""})</span>`);
    const a = show.acceptance;
    if (a) out.push(`<span class="tag ${a.verdict === "met" ? "green" : a.verdict === "not met" ? "red" : "amber"}" title="${esc(a.text)}">acceptance ${esc(a.verdict)}</span>`);
    return out.length ? `<div class="checks">${out.join("")}</div>` : "";
  }

  function groupBy(items, key) {
    const map = new Map();
    items.forEach((item) => map.set(key(item), [...(map.get(key(item)) || []), item]));
    return [...map.entries()];
  }

  function list(numbers) {
    return numbers && numbers.length ? numbers.map((n) => `#${n}`).join(", ") : "nothing";
  }

  return { drawReview };
  })();

  // --- Explainer chat --------------------------------------------------------------------------------

  let chat;

  let showActivity = false;

  function drawChat(state) {
    if (state.type === "jump") return jumpTo(state.sha);
    if (state.type === "draft") return drawDraft(state.html);
    if (state.type === "held") {
      // Sent while a quiz round runs: back into the box, unless something new was typed there since.
      if (chat && !chat.area.value.trim()) chat.area.value = state.text;
      return;
    }
    if (!chat) {
      const saved = (vscode.getState() || {}).railOpen;
      app.innerHTML = `<div class="chat-shell ${saved === false || (saved === undefined && window.innerWidth < 640) ? "rail-closed" : ""}">
        <nav class="rail"></nav><div class="chat"><div class="chat-head"><button class="secondary rail-toggle" title="Show or hide the chat list">☰</button>
        <span class="chat-title"></span><span class="filters"></span></div>
        <div class="readonly-bar" hidden></div><div class="log"></div>
        <div class="status"><span class="muted activity"></span>
        <span class="tools"><label class="toggle muted"><input type="checkbox"> Show activity</label>
        <a href="#" class="restart" title="Start a fresh explainer session">Restart</a></span></div>
        <div class="asks"><button class="secondary small-btn" data-ask="where">Where are we?</button>
          <button class="secondary small-btn" data-ask="run">Show me how it runs</button>
          <button class="secondary small-btn" data-say="Say that more simply.">Simpler</button>
          <button class="secondary small-btn" data-say="Go on.">Go on</button></div>
        <div class="composer"><textarea rows="3" placeholder="Ask, or answer the question"></textarea>
        <div class="composer-buttons"><button class="send-btn">Send</button>
        <button class="secondary stop-btn" title="Stop the reply being written (Esc)" hidden>■ Stop</button></div></div></div></div>`;
      app.querySelector(".rail-toggle").addEventListener("click", () => {
        const shell = app.querySelector(".chat-shell");
        shell.classList.toggle("rail-closed");
        vscode.setState({ ...(vscode.getState() || {}), railOpen: !shell.classList.contains("rail-closed") });
      });
      app.querySelectorAll("[data-ask]").forEach((el) => el.addEventListener("click", () => post({ type: "ask", kind: el.dataset.ask })));
      app.querySelectorAll("[data-say]").forEach((el) => el.addEventListener("click", () => post({ type: "send", text: el.dataset.say })));
      chat = { log: app.querySelector(".log"), activity: app.querySelector(".activity"), area: app.querySelector("textarea"),
        rail: app.querySelector(".rail"), title: app.querySelector(".chat-title"), filters: app.querySelector(".filters"),
        readonly: app.querySelector(".readonly-bar"), filter: "all" };
      // The box grows with what is typed, up to 40% of the panel, then scrolls; it shrinks back after sending.
      const grow = () => {
        chat.area.style.height = "auto";
        chat.area.style.height = `${Math.min(chat.area.scrollHeight + 2, Math.round(window.innerHeight * 0.4))}px`;
      };
      chat.area.addEventListener("input", grow);
      const send = () => {
        const text = chat.area.value.trim();
        if (text) {
          post({ type: "send", text });
          chat.area.value = "";
          grow();
        }
      };
      app.querySelector(".composer .send-btn").addEventListener("click", send);
      app.querySelector(".composer .stop-btn").addEventListener("click", () => post({ type: "stop" }));
      chat.area.addEventListener("keydown", (e) => {
        if (e.key === "Escape" && chat.state && chat.state.busy) {
          e.preventDefault();
          post({ type: "stop" });
        } else if (e.key === "Enter" && !e.shiftKey) {
          e.preventDefault();
          send();
        }
      });
      app.querySelector(".restart").addEventListener("click", (e) => { e.preventDefault(); post({ type: "command", name: "restartExplainer" }); });
      app.querySelector(".toggle input").addEventListener("change", (e) => {
        showActivity = e.target.checked;
        drawChat(chat.state);
      });
    }
    chat.state = state;
    const viewKey = JSON.stringify(state.viewing || {});
    if (chat.viewKey !== viewKey) { chat.viewKey = viewKey; chat.filter = "all"; chat.forceBottom = true; }
    drawRail(state);
    drawChatHead(state);
    const atBottom = chat.forceBottom || chat.log.scrollHeight - chat.log.scrollTop - chat.log.clientHeight < 40;
    chat.forceBottom = false;
    const general = state.viewing && state.viewing.kind === "general";
    const hide = (sel, yes) => { app.querySelector(sel).style.display = yes ? "none" : ""; }; // CSS display beats [hidden]
    hide(".asks", !!state.readOnly || general);
    hide(".composer", !!state.readOnly);
    hide(".status .tools", !!state.readOnly || general);
    chat.area.placeholder = general ? "Ask anything about this repository" : "Ask, or answer the question";
    const shown = state.messages.filter((m) => showActivity || !m.quiet).filter((m) => keep(m, chat.filter));
    chat.log.innerHTML = shown.map((m) => {
      const quiet = m.quiet ? " quiet" : "";
      if (m.role === "you") return `<div class="msg you">${esc(m.text)}</div>`;
      const tag = m.commit ? ` data-commit="${m.commit}"` : "";
      if (m.role === "explainer") return `<div class="msg explainer markdown${quiet}"${tag}>${m.html || esc(m.text)}</div>`;
      if (m.role === "tool") return `<div class="msg tool mono">${esc(m.text)}</div>`;
      if (m.role === "info") return `<div class="msg divider"${tag}><span>${esc(m.text)}</span></div>`;
      return `<div class="msg ${m.role}">${esc(m.text)}</div>`;
    }).join("");
    // Past sessions (what Restart archived): one link at the top brings them back into the log.
    if (state.history && chat.filter === "all") {
      const link = document.createElement("div");
      link.className = "msg divider";
      link.innerHTML = `<span><a href="#" class="show-history">Show earlier conversations (${state.history} messages)</a></span>`;
      link.querySelector("a").addEventListener("click", (e) => { e.preventDefault(); post({ type: "history" }); });
      chat.log.prepend(link);
    }
    chat.log.querySelectorAll(".msg.explainer").forEach(linkify);
    drawDiagrams(chat.log);
    // Buttons work on the newest message only, and only until the engineer answers it: a finished message is
    // complete, so its quiz can be answered while the explainer is still busy with something else.
    const last = [...chat.log.querySelectorAll(".msg:not(.divider):not(.tool)")].pop();
    chat.log.querySelectorAll(".msg.explainer").forEach((bubble) => cards(bubble, state, !state.readOnly && chat.filter === "all" && bubble === last));
    if (!shown.length && chat.filter !== "all") chat.log.innerHTML = `<p class="muted pad">Nothing here yet.</p>`;
    app.querySelector(".composer .stop-btn").hidden = !(state.running && state.busy) || !!state.readOnly;
    chat.activity.innerHTML = state.readOnly ? "" : !state.running ? "Not running. Send a message to start it."
      : state.busy ? `<span class="spinner" aria-hidden="true"></span>${esc(state.activity || "Thinking…")}${elapsed(state.since)}` : "";
    if (state.draft) drawDraft(state.draft, false);
    else if (state.running && state.busy && !state.messages.some((m) => m.role === "explainer" && !m.quiet)) {
      const wait = document.createElement("div");
      wait.className = "msg explainer loading";
      wait.innerHTML = `<span class="spinner" aria-hidden="true"></span>${esc(state.activity || "Getting ready…")}${elapsed(state.since)}`;
      chat.log.append(wait);
    }
    if (atBottom) chat.log.scrollTop = chat.log.scrollHeight;
  }

  // --- The chat list (left rail) and the chat's header filters ------------------------------------------------

  const ago = (t) => {
    const m = Math.round((Date.now() - t) / 60000);
    return m < 1 ? "now" : m < 60 ? `${m} min` : m < 1440 ? `${Math.round(m / 60)} h` : `${Math.round(m / 1440)} d`;
  };
  const STATE_LABEL = { planning: "planning", coding: "coding", review: "to review", done: "done" };

  function drawRail(state) {
    const nav = state.nav || { general: [], features: [] };
    const v = state.viewing || { kind: "live" };
    const isOpen = (t) => t.kind === "general" ? v.kind === "general" && v.id === t.id
      : v.kind === "stored" ? v.feature === t.feature && v.chat === t.chat
      : v.kind === "live" && t.feature === nav.current && t.live && t.chat === state.liveChat;
    const item = (target, label, meta, extra = "") => // "title" shows the whole name when it is cut

      `<div class="rail-item ${isOpen(target) ? "active" : ""}" data-target='${esc(JSON.stringify(target))}'>
        <span class="rail-label" title="${esc(label)}">${esc(label)}</span><span class="rail-meta muted">${meta}</span>${extra}</div>`;
    chat.rail.innerHTML = `<button class="new-chat">＋ New chat</button>
      <div class="rail-head">Chats</div>
      ${nav.general.length ? nav.general.map((g) => item({ kind: "general", id: g.id }, g.title, ago(g.updated),
        `<a href="#" class="rail-del" data-id="${esc(g.id)}" title="Delete this chat">✕</a>`)).join("")
        : `<div class="muted small rail-empty">Talk about the code without starting a feature.</div>`}
      <div class="rail-head">Features</div>
      ${nav.features.length ? nav.features.map((f) => `<div class="rail-feature ${f.current ? "current" : ""}">
        <div class="rail-fname"><span class="fdot ${f.state}"></span><b>${esc(f.name)}</b>
          <span class="muted small">${f.toReview ? `${f.toReview} to review` : STATE_LABEL[f.state] || ""}</span>
          ${f.current ? `<span class="tag">open</span>` : `<a href="#" class="rail-switch" data-feature="${esc(f.name)}" title="Make this the feature the Review panel and the chat work on">switch</a>`}</div>
        ${f.chats.map((ch) => item({ kind: "stored", feature: f.name, chat: ch.chat, live: f.current && ch.chat !== "history" }, ch.title,
          ch.count ? String(ch.count) : "")).join("")}</div>`).join("")
        : `<div class="muted small rail-empty">No features yet. Start one from the OwnIt sidebar.</div>`}`;
    chat.rail.querySelector(".new-chat").addEventListener("click", () => post({ type: "newChat" }));
    chat.rail.querySelectorAll(".rail-item").forEach((el) => el.addEventListener("click", (e) => {
      if (e.target.closest(".rail-del")) return;
      const target = JSON.parse(el.dataset.target);
      delete target.live;
      post({ type: "openChat", target });
      if (window.innerWidth < 640) app.querySelector(".chat-shell").classList.add("rail-closed");
    }));
    chat.rail.querySelectorAll(".rail-del").forEach((el) => el.addEventListener("click", (e) => {
      e.preventDefault(); e.stopPropagation(); post({ type: "deleteChat", id: el.dataset.id });
    }));
    chat.rail.querySelectorAll(".rail-switch").forEach((el) => el.addEventListener("click", (e) => {
      e.preventDefault(); e.stopPropagation(); post({ type: "switchFeature", feature: el.dataset.feature });
    }));
  }

  /** Which messages a filter keeps: Questions (your questions and their answers), Quiz, or one commit's thread. */
  function keep(m, filter) {
    if (filter === "all") return true;
    if (filter === "quiz") return !!m.quiz;
    if (filter === "questions") return !m.quiz && !m.commit && (m.role === "you" || m.role === "explainer");
    return m.about === filter;
  }

  function drawChatHead(state) {
    chat.title.textContent = state.title || "Explainer";
    const v = state.viewing || {};
    chat.readonly.hidden = !state.readOnly;
    if (state.readOnly) {
      const current = state.nav && state.nav.current === v.feature;
      chat.readonly.innerHTML = `Read-only: an earlier conversation.${v.feature && !current
        ? ` <a href="#" class="ro-switch">Switch to ${esc(v.feature)}</a> to continue it.` : ""}`;
      chat.readonly.querySelector(".ro-switch")?.addEventListener("click", (e) => { e.preventDefault(); post({ type: "switchFeature", feature: v.feature }); });
    }
    if (!state.filters) { chat.filters.innerHTML = ""; return; }
    const commits = [...new Set(state.messages.map((m) => m.about).filter(Boolean))];
    const steps = state.steps || {};
    const chip = (id, label, n) => `<button class="secondary chip ${chat.filter === id ? "on" : ""}" data-filter="${esc(id)}">${esc(label)}${n ? ` <span class="muted">${n}</span>` : ""}</button>`;
    const count = (id) => state.messages.filter((m) => !m.quiet && m.role !== "info" && keep(m, id)).length;
    chat.filters.innerHTML = chip("all", "All") + chip("questions", "Questions", count("questions")) + chip("quiz", "Pre-flight", count("quiz")) +
      commits.map((sha) => chip(sha, steps[sha] !== undefined && steps[sha] !== null ? `#${steps[sha]}` : sha.slice(0, 7))).join("");
    chat.filters.querySelectorAll(".chip").forEach((el) => el.addEventListener("click", () => {
      chat.filter = el.dataset.filter; chat.forceBottom = true; drawChat(chat.state);
    }));
  }

  // --- Chat cards: fenced blocks in the explainer's messages that the chat draws as UI (ownit-review "Chat cards").

  const revealed = new Set(); // check questions the engineer opened, by text, so a redraw keeps them open
  function cards(bubble, state, live) {
    const block = (lang, fn) => bubble.querySelectorAll(`code.language-${lang}`).forEach((code) => {
      const el = fn(code.textContent.trim());
      (code.closest("pre") || code).replaceWith(el);
      linkify(el);
    });
    const card = (cls, label, body) => {
      const el = document.createElement("div");
      el.className = `card ${cls}`;
      el.innerHTML = `${label ? `<div class="card-label">${esc(label)}</div>` : ""}${body}`;
      return el;
    };
    const lines = (text) => text.split(/\n/).map((l) => l.trim()).filter(Boolean);
    ["patch", "reject"].forEach((action) => block(action, (text) => {
      const reasonLine = /^Reason:\s*([a-z-]+)\s*\n?/i.exec(text); // "Reason: approach" picks the reject's reason
      const reason = reasonLine ? reasonLine[1].toLowerCase() : undefined;
      const note = reasonLine ? text.slice(reasonLine[0].length).trim() : text;
      const el = card(`draft-card ${action}`, `Suggested ${action} note${reason ? ` · reason: ${reason}` : ""}`,
        `<div class="draft-text">${esc(note)}</div><button class="secondary">Use as ${action} note</button>`);
      el.querySelector("button").addEventListener("click", () => post({ type: "draft", action, text: note, reason }));
      return el;
    }));
    block("choices", (text) => {
      const el = card("choices", "", "");
      lines(text).forEach((line) => {
        const b = document.createElement("button");
        b.className = "secondary small-btn";
        b.textContent = line;
        b.disabled = !live;
        b.addEventListener("click", () => post({ type: "send", text: line }));
        el.append(b);
      });
      return el;
    });
    // An approval-quiz question: explanation, where to look (a link to the lines), then a true/false statement.
    // The editor also opens those lines and asks it there; answering either place sends the same reply.
    // A whole round in one message (the extension asks it): one card at a time, earlier ones with your answer.
    const tfCount = bubble.querySelectorAll("code.language-truefalse, code.language-choice").length;
    let tfIndex = 0;
    const tfCard = (text) => {
      const field = (name) => (new RegExp(`^\\s*${name}:\\s*(.*)$`, "im").exec(text) || [])[1] || "";
      const scope = field("Scope");
      const i = tfIndex++;
      const batch = live ? state.quizBatch : undefined;
      // A True/False pair shows only the version the extension picked; without the pick (an earlier round, or after a
      // reload) neither is shown, since the True one would give the answer away. A choice block shows its question.
      const statement = (batch && batch.statements && batch.statements[i]) || field("Statement") || field("Question");
      if (batch && i > batch.index) {
        const later = document.createElement("span"); // not asked yet
        later.hidden = true;
        return later;
      }
      if (batch && i < batch.index) {
        return card("quiz-tf done", `Question ${i + 1} of ${tfCount}`,
          `<div class="tf-statement">${esc(statement)}</div><div class="muted small">You: ${esc(batch.answers[i] || "")}</div>`);
      }
      const label = batch ? `Question ${i + 1} of ${tfCount}` : "True or false";
      // Progress: a pill per question (green right, red wrong, ringed current, empty to come) and the score so far.
      const progress = batch ? `<div class="tf-progress"><span class="pills">${Array.from({ length: tfCount }, (_, k) =>
          `<span class="pill-dot ${k < batch.index ? (batch.results[k] ? "right" : "wrong") : k === batch.index ? "current" : ""}"></span>`).join("")}</span>
          <span class="muted small">${batch.index ? `${batch.results.filter(Boolean).length} of ${batch.index} right so far · ` : ""}${tfCount - batch.index} left</span></div>` : "";
      const el = card("quiz-tf", `${label}${scope ? ` · ${scope}` : ""}`,
        `${progress}${field("Explanation") ? `<div class="tf-explanation"><span class="tf-part">What this code does</span>${esc(field("Explanation"))}</div>` : ""}
         ${field("Where") ? `<div class="tf-where small">Where to look: <a href="#" class="tf-where-link" data-where="${esc(field("Where"))}">${esc(field("Where"))}</a></div>` : ""}
         ${statement ? `<div class="tf-part muted small">${batch && batch.options && batch.options[i] ? "Question: pick one" : "Question: is this true or false?"}</div>
         <div class="tf-statement"><b>${esc(statement)}</b></div>` : ""}`);
      el.append(quiz((batch && batch.options && batch.options[i]) || ["True", "False"], live && !!statement, batch ? i : undefined));
      // Opens those lines beside the chat without taking focus (a plain file:line link opened a diff instead).
      el.querySelector(".tf-where-link")?.addEventListener("click", (e) => {
        e.preventDefault();
        post({ type: "openQuizLine", where: e.currentTarget.dataset.where });
      });
      return el;
    };
    block("truefalse", tfCard);
    block("choice", tfCard);
    // A General chat noticed a feature: offer to start it (grill-me gets this conversation as context).
    block("start-feature", (text) => {
      const field = (name) => (new RegExp(`^\\s*${name}:\\s*(.*)$`, "im").exec(text) || [])[1] || "";
      const el = card("start-feature", "Start a feature?",
        `<div class="sf-goal">${esc(field("Goal"))}</div>
         <label class="field small"><span class="muted">Feature name</span><input type="text" class="sf-name" value="${esc(field("Name"))}" spellcheck="false"></label>
         <div class="error-text sf-error" hidden>Lower-case letters, digits, '.', '_' or '-'.</div>
         <div class="actions"><button class="sf-go" ${live ? "" : "disabled"}>Start feature</button>
         <button class="secondary sf-no" ${live ? "" : "disabled"}>Keep chatting</button></div>`);
      const input = el.querySelector(".sf-name");
      input.addEventListener("keydown", (e) => e.stopPropagation());
      el.querySelector(".sf-go").addEventListener("click", () => {
        if (!/^[a-z0-9][a-z0-9._-]*$/.test(input.value)) { el.querySelector(".sf-error").hidden = false; return; }
        post({ type: "startFromChat", name: input.value, goal: field("Goal") });
      });
      el.querySelector(".sf-no").addEventListener("click", () => post({ type: "send", text: "Not now, let's keep talking." }));
      return el;
    });
    // grill-me's plan: saved and shown in the sidebar's Plan view; the chat only points there.
    block("plan-saved", (text) => {
      const n = Number((/Steps:\s*(\d+)/.exec(text) || [])[1] || 0);
      const el = card("plan-saved", "", `<span>📋 <b>Plan saved</b>${n ? ` · ${n} step${n === 1 ? "" : "s"}` : ""}. Read it in the sidebar.</span>
        <button class="secondary small-btn">Open the plan</button>`);
      el.querySelector("button").addEventListener("click", () => post({ type: "command", name: "openPlan" }));
      return el;
    });
    block("trace", (text) => card("trace", "How it runs", `<ol>${lines(text).map((l) => `<li>${esc(l)}</li>`).join("")}</ol>`));
    block("risk", (text) => card("callout risk", "What could break", `<div>${esc(text)}</div>`));
    block("tested", (text) => card("callout tested", "What was tested", `<div>${esc(text)}</div>`));
    block("predict", (text) => card("callout predict", "Before you look: your guess", `<div>${esc(text)}</div>`));
    block("check", (text) => {
      const reading = state.reading;
      const ready = !reading || reading.read >= reading.total;
      const open = revealed.has(text);
      const el = card("callout check", "Check your understanding", open ? `<div>${esc(text)}</div>`
        : `<button class="secondary small-btn" ${ready ? "" : "disabled"}>${ready ? "Show the question"
          : `Read every file first (${reading.read} of ${reading.total})`}</button>`);
      el.querySelector("button")?.addEventListener("click", () => { revealed.add(text); drawChat(chat.state); });
      return el;
    });
    // A quiz question: a fenced block of A) … D) lines. On the latest message it becomes a card: pick an option,
    // say how sure you are and (optionally) why, or say you don't know.
    bubble.querySelectorAll("pre").forEach((pre) => {
      const options = lines(pre.textContent);
      if (options.length < 2 || !options.every((l) => /^[A-F]\)\s+\S/.test(l))) return;
      pre.replaceWith(quiz(options, live));
    });
  }

  // The running quiz in the Review view: the current round's name and score, and a dot per question (green right,
  // red wrong, outlined still to come; a retest's length is not known ahead, so it shows only what was answered).
  const ROUND_NAMES = { first: "Round 1", "retest-missed": "Retest of the misses", "retest-commit": "Retest of the commit" };
  function quizProgress(rounds, size) {
    if (!rounds || !rounds.length) return "";
    const round = rounds[rounds.length - 1];
    const name = rounds.length > 1 && round.kind !== "first" ? `${ROUND_NAMES[round.kind]} (round ${rounds.length})`
      : ROUND_NAMES[round.kind] || `Round ${rounds.length}`;
    const left = round.kind === "retest-missed" ? 0 : Math.max((size || 0) - round.questions.length, 0);
    const dots = round.questions.map((q) => `<span class="quiz-dot ${q.correct ? "right" : "wrong"}" title="${esc(q.statement)}"></span>`)
      .concat(Array.from({ length: left }, () => `<span class="quiz-dot"></span>`)).join("");
    return `<div class="quiz-progress">${esc(name)} · ${esc(round.score)} right <span class="quiz-dots">${dots}</span></div>`;
  }

  // How long the agent's current turn has been running ("· 1m 05s"), ticking once a second, so a long read or plan
  // shows it is still moving.
  function elapsed(since) {
    return since ? ` <span class="elapsed muted" data-since="${since}"></span>` : "";
  }
  function tick() {
    document.querySelectorAll(".elapsed[data-since]").forEach((el) => {
      const s = Math.max(0, Math.floor((Date.now() - Number(el.dataset.since)) / 1000));
      el.textContent = s < 5 ? "" : `· ${s >= 60 ? `${Math.floor(s / 60)}m ${String(s % 60).padStart(2, "0")}s` : `${s}s`}`;
    });
  }
  setInterval(tick, 1000);

  const SURE = ["Guess", "Fairly sure", "Sure"];
  // question: the card's number in a round the extension asks, sent with the answer so a stale click is dropped.
  function quiz(options, live, question) {
    const el = document.createElement("div");
    el.className = "card quiz";
    el.innerHTML = `<div class="options">${options.map((o, i) => `<button class="secondary option" data-i="${i}" ${live ? "" : "disabled"}>${esc(o)}</button>`).join("")}</div>
      ${live ? `<div class="answer" hidden>
        <div class="sure">${SURE.map((l) => `<button class="secondary small-btn" data-sure="${l}">${l}</button>`).join("")}</div>
        <textarea rows="2" placeholder="Why you picked it (optional)"></textarea>
        <div class="actions"><button class="send" disabled>Answer</button></div></div>
      <a href="#" class="dont-know">I don't know</a>` : ""}`;
    if (!live) return el;
    let pick, sure;
    const answer = el.querySelector(".answer");
    const send = el.querySelector(".send");
    const ready = () => { send.disabled = pick === undefined || !sure; };
    el.querySelectorAll(".option").forEach((b) => b.addEventListener("click", () => {
      el.querySelectorAll(".option").forEach((o) => o.classList.toggle("picked", o === b));
      pick = options[Number(b.dataset.i)];
      answer.hidden = false;
      ready();
    }));
    el.querySelectorAll("[data-sure]").forEach((b) => b.addEventListener("click", () => {
      el.querySelectorAll("[data-sure]").forEach((o) => o.classList.toggle("picked", o === b));
      sure = b.dataset.sure;
      ready();
    }));
    // One answer per card: it locks as soon as it is sent, before the extension moves on to the next question.
    let sent = false;
    const answered = (text) => {
      if (sent) return;
      sent = true;
      el.querySelectorAll("button, textarea").forEach((b) => { b.disabled = true; });
      el.querySelector(".dont-know").hidden = true;
      send.textContent = "Sent";
      post({ type: "send", text, ...(question === undefined ? {} : { question }) });
    };
    send.addEventListener("click", () => {
      const why = el.querySelector("textarea").value.trim();
      answered(`${pick}\nConfidence: ${sure.toLowerCase()}${why ? `\nWhy: ${why}` : ""}`);
    });
    el.querySelector(".dont-know").addEventListener("click", (e) => { e.preventDefault(); answered("I don't know."); });
    return el;
  }

  // The reply being written: one bubble at the end of the log, replaced as text arrives, gone when the message lands.
  function drawDraft(html, scroll = true) {
    if (!chat) return;
    const atBottom = chat.log.scrollHeight - chat.log.scrollTop - chat.log.clientHeight < 40;
    let bubble = chat.log.querySelector(".msg.streaming");
    if (!html) return bubble?.remove();
    chat.log.querySelector(".msg.loading")?.remove();
    if (!bubble) {
      bubble = document.createElement("div");
      bubble.className = "msg explainer markdown streaming";
      chat.log.append(bubble);
    }
    bubble.innerHTML = html;
    if (scroll && atBottom) chat.log.scrollTop = chat.log.scrollHeight;
  }

  // ```mermaid blocks from the explainer become diagrams (mermaid is loaded on the chat page only). Each source is
  // rendered once and cached, since the chat is redrawn on every change; a block that fails stays as code.
  // Flowcharts go to Pele first (its dark theme is the .diagram CSS variables), then Mermaid, then code.
  const diagrams = new Map();
  let diagramCount = 0;
  function drawDiagrams(root) {
    if (!window.mermaid && !window.pele) return;
    if (window.mermaid && !drawDiagrams.ready) {
      const dark = document.body.classList.contains("vscode-dark") || document.body.classList.contains("vscode-high-contrast");
      window.mermaid.initialize({ startOnLoad: false, securityLevel: "strict", theme: dark ? "dark" : "default" });
      drawDiagrams.ready = true;
    }
    // A ```mermaid block renders as <pre><code class="language-mermaid">, or, in VS Code builds whose Markdown has
    // Mermaid built in, as <pre class="mermaid"> (text only, drawn by nobody in a webview): both are drawn here.
    root.querySelectorAll("code.language-mermaid, pre.mermaid").forEach((code) => {
      const source = code.textContent;
      const box = document.createElement("div");
      box.className = "diagram";
      (code.closest("pre") || code).replaceWith(box);
      const cached = diagrams.get(source);
      if (cached) {
        box.innerHTML = cached;
        return;
      }
      const drawn = (svg) => { diagrams.set(source, svg); box.innerHTML = svg; };
      const asCode = () => { box.innerHTML = `<pre><code>${esc(source)}</code></pre>`; };
      if (window.pele && isFlowchart(source)) {
        try {
          // Pele escapes labels itself; idPrefix keeps ids unique across diagrams in one page.
          const svg = window.pele.render(source, { idPrefix: `pele-${++diagramCount}-` })?.svg;
          if (svg) return drawn(svg);
        } catch { /* fall through to Mermaid */ }
      }
      if (!window.mermaid) return asCode();
      box.textContent = "Drawing the diagram…";
      window.mermaid.render(`diagram-${++diagramCount}`, source)
        .then(({ svg }) => drawn(svg))
        .catch(asCode);
    });
  }

  // True when the first meaningful line (after --- front matter and %% lines) starts a flowchart or graph.
  function isFlowchart(source) {
    const lines = source.split("\n").map((line) => line.trim());
    let i = 0;
    while (i < lines.length && !lines[i]) i++;
    if (lines[i] === "---") {
      const end = lines.indexOf("---", i + 1);
      if (end > 0) i = end + 1;
    }
    for (; i < lines.length; i++) {
      if (lines[i] && !lines[i].startsWith("%%")) return /^(flowchart|graph)\b/.test(lines[i]);
    }
    return false;
  }

  // Scroll to the latest explanation of a commit (its divider on top) and flash it.
  function jumpTo(sha) {
    if (!chat) return;
    const hits = chat.log.querySelectorAll(`[data-commit="${sha}"]`);
    if (!hits.length) return;
    const explanation = [...hits].reverse().find((el) => el.classList.contains("explainer")) || hits[hits.length - 1];
    const divider = explanation.previousElementSibling?.dataset.commit === sha ? explanation.previousElementSibling : explanation;
    divider.scrollIntoView({ block: "start", behavior: "smooth" });
    explanation.classList.remove("flash");
    void explanation.offsetWidth; // restart the animation
    explanation.classList.add("flash");
  }

  // path/to/file.py:42 in the explainer's text opens that line of the commit's diff.
  const FILE_LINE = /([A-Za-z0-9_][A-Za-z0-9_.\/-]*\.[A-Za-z0-9]+):(\d+)/g;
  function linkify(root) {
    if (!root) return;
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    const nodes = [];
    while (walker.nextNode()) nodes.push(walker.currentNode);
    nodes.forEach((node) => {
      if (!/\.[A-Za-z0-9]+:\d/.test(node.nodeValue) || node.parentElement.closest("a, pre")) return;
      const frag = document.createDocumentFragment();
      let last = 0;
      for (const m of node.nodeValue.matchAll(FILE_LINE)) {
        frag.append(node.nodeValue.slice(last, m.index));
        const a = document.createElement("a");
        a.href = "#";
        a.textContent = m[0];
        a.title = "Open this line of the diff";
        a.addEventListener("click", (e) => { e.preventDefault(); post({ type: "openLine", path: m[1], line: Number(m[2]) }); });
        frag.append(a);
        last = m.index + m[0].length;
      }
      frag.append(node.nodeValue.slice(last));
      node.replaceWith(frag);
    });
  }
})();

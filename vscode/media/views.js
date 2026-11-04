// The three Explain sidebar views. The extension posts each view its whole state; this file draws it and posts
// back what was clicked. No framework: the views are small, and the graph keeps its SVG nodes between updates
// so commits slide from A's lane to B's when approved and fade out when rejected.
(function () {
  const vscode = acquireVsCodeApi();
  const kind = document.body.dataset.view;
  const app = document.getElementById("app");
  const post = (message) => vscode.postMessage(message);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[ch]);
  const short = (sha) => (sha || "").slice(0, 7);

  let lastJson = "";
  window.addEventListener("message", (event) => {
    const state = event.data;
    const json = JSON.stringify(state);
    if (json === lastJson) return; // the extension polls; redraw only on change, so typing is never interrupted
    lastJson = json;
    if (kind === "commits") drawCommits(state);
    if (kind === "review") drawReview(state);
    if (kind === "chat") drawChat(state);
  });
  post({ type: "ready" });

  // --- Commits: the B/A graph ---------------------------------------------------------------------------

  const ROW = 28;
  const LANE = { b: 14, a: 34, ghost: 54 };
  const SVGNS = "http://www.w3.org/2000/svg";
  let graph;

  function welcome(text) {
    app.innerHTML = `<div class="welcome"><p>${text}</p>
      <button data-cmd="start">Start a feature</button>
      <button class="secondary" data-cmd="selectFeature">Select a feature</button>
      <p class="muted">First time in this repository? <a href="#" data-cmd="init">Initialize it</a>.</p></div>`;
    graph = undefined;
    app.querySelectorAll("[data-cmd]").forEach((el) =>
      el.addEventListener("click", (e) => { e.preventDefault(); post({ type: "command", name: el.dataset.cmd }); }));
  }

  function drawCommits(state) {
    if (state.type === "empty") return startForm(state.plans, null);
    if (state.type === "unplanned") return startForm(state.plans, state.feature);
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
    const waiting = s.pending.filter((r) => !r.verdict).length;
    app.querySelector(".summary").innerHTML =
      `<span class="feature">${esc(s.feature)}</span> <span class="muted">→ ${esc(s.target)}</span>` +
      `<span class="pill">${s.done ? "all approved" : `${waiting} to review`}</span>` +
      (s.progress.total ? `<div class="bar" title="${s.progress.on_b} of ${s.progress.total} plan steps on B"><span style="width:${Math.round(100 * s.progress.on_b / s.progress.total)}%"></span></div>
        <div class="muted small">${s.progress.on_b} of ${s.progress.total} steps on B · ${working(s.progress.working_on)}</div>` : "");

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
          <span class="subject">rejected ${esc(e.sha)}</span><span class="tag red">redo pending</span></div>`;
      }
      const r = item.row;
      const tags = [];
      if (r.commit === s.refs.b) tags.push(`<span class="tag ref">B</span>`);
      if (r.commit === s.refs.a && s.refs.a !== s.refs.b) tags.push(`<span class="tag ref">A</span>`);
      if (r.resolves) tags.push(`<span class="tag">fixes ${esc(r.resolves)}</span>`);
      const replaced = resolvedBy.get(short(r.commit));
      if (replaced) tags.push(`<span class="tag red" title="${esc(replaced.note)}">replaced ${esc(replaced.sha)}</span>`);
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
          `<div class="entry ${e.kind}"><div><span class="tag ${e.kind === "steer" ? "" : e.kind === "reject" ? "red" : "amber"}">${esc(e.id)} ${e.kind}${e.step !== null ? ` #${e.step}` : ""}</span>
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

  // One form to start a feature (or plan a started one): name, plan, Start. Nothing to forget.
  function startForm(plans, feature) {
    graph = undefined;
    const slug = (title) => title.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 30);
    const options = plans.map((p, i) => `<label class="choice"><input type="radio" name="plan" value="file:${i}" ${i === 0 ? "checked" : ""}>
        <span><b>${esc(p.title)}</b><br><span class="muted">${esc(p.label)}</span></span></label>`).join("");
    app.innerHTML = `<div class="form">
      ${feature ? `<p><b>${esc(feature)}</b> has no plan yet. Pick one to start the coder and the explainer.</p>`
        : `<p>Start a feature: the coder implements a plan one commit at a time, and you review each one.</p>
           <label class="field">Feature name<input type="text" class="name" placeholder="tags" spellcheck="false"></label>
           <div class="error-text name-error" hidden>Lower-case letters, digits, '.', '_' or '-'.</div>`}
      <div class="heading">Plan</div>
      ${options}
      <label class="choice"><input type="radio" name="plan" value="browse" ${plans.length ? "" : "checked"}><span>Another plan.md…</span></label>
      <label class="choice"><input type="radio" name="plan" value="grill"><span>Plan it with grill-me</span></label>
      <div class="actions"><button class="go">${feature ? "Use this plan" : "Start"}</button></div>
      ${feature ? `<p class="muted"><a href="#" data-cmd="discard">Discard ${esc(feature)}</a> · <a href="#" data-cmd="selectFeature">Select another feature</a></p>`
        : `<p class="muted"><a href="#" data-cmd="selectFeature">Select an existing feature</a> · First time here? <a href="#" data-cmd="init">Set up this repository</a></p>`}
    </div>`;
    const name = app.querySelector(".name");
    let typed = false;
    const suggest = () => {
      const picked = app.querySelector('input[name="plan"]:checked').value;
      if (name && !typed && picked.startsWith("file:")) name.value = slug(plans[Number(picked.slice(5))].title);
    };
    name?.addEventListener("input", () => { typed = true; app.querySelector(".name-error").hidden = true; });
    app.querySelectorAll('input[name="plan"]').forEach((el) => el.addEventListener("change", suggest));
    suggest();
    app.querySelector(".go").addEventListener("click", () => {
      const picked = app.querySelector('input[name="plan"]:checked').value;
      const choice = picked.startsWith("file:") ? { kind: "file", path: plans[Number(picked.slice(5))].path } : { kind: picked };
      if (feature) return post({ type: "planForm", choice });
      if (!/^[a-z0-9][a-z0-9._-]*$/.test(name.value)) {
        app.querySelector(".name-error").hidden = false;
        name.focus();
        return;
      }
      post({ type: "startForm", name: name.value, choice });
    });
    name?.addEventListener("keydown", (e) => e.key === "Enter" && app.querySelector(".go").click());
    app.querySelectorAll("[data-cmd]").forEach((el) =>
      el.addEventListener("click", (e) => { e.preventDefault(); post({ type: "command", name: el.dataset.cmd }); }));
  }

  function working(w) {
    if (!w) return "every step written";
    if (w.kind === "fix") return `coder fixing ${esc(w.entry.id)} (${w.entry.kind} of #${w.entry.step})`;
    if (w.kind === "waiting") return "coder waiting for your review";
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

  // --- Review: the selected commit --------------------------------------------------------------------

  let draft = null; // {action, sha, text} while a patch or reject note is being typed
  let lastDraftId = 0; // the last note drafted in the chat that was put into the box

  function drawReview(state) {
    reviewKeys = null;
    if (state.type === "empty") {
      app.innerHTML = `<p class="muted pad">Start or select a feature in Commits.</p>`;
      return;
    }
    if (state.type === "idle") {
      const w = state.progress && state.progress.working_on;
      const now = state.coder ? "The coder is waiting on a permission prompt: answer it in its terminal."
        : w && w.kind === "fix" ? `The coder is fixing ${esc(w.entry.id)}: "${esc(w.entry.note)}". Its fix will show up here.`
        : w && w.kind === "step" ? `The coder is writing step #${w.number}, ${esc(w.title)}. It will show up here when it is committed.`
        : "The coder is working; new commits show up here.";
      app.innerHTML = `<div class="head"><div class="title">Nothing to review yet</div></div><p class="pad">${now}</p>`;
      return;
    }
    if (state.type === "signoff") return drawSignoff(state);
    const { show, row, html, isNext, position, total, entry, drops } = state;
    if (state.draft && state.draft.id !== lastDraftId) {
      lastDraftId = state.draft.id;
      draft = { action: state.draft.action, sha: state.draft.sha, text: state.draft.text };
    }
    const verdictLine = row.on_b ? "on B"
      : row.verdict === "approve" ? "approved; B moves once the earlier patch is fixed"
      : row.verdict === "patch" ? "patched; the coder is fixing it" : isNext ? "next to review" : "waiting for earlier commits";
    const plan = show.plan || {};
    const outside = plan.outside_touches || [];
    const usedBy = groupBy(show.used_by, (u) => u.symbol);
    const actions = isNext ? `<div class="actions">
        <button data-act="approve">✓ Approve</button>
        <button class="secondary" data-act="patch">✎ Patch</button>
        <button class="secondary danger" data-act="reject">✕ Reject</button></div>
        <div class="note-box" hidden><div class="drops warn" hidden></div><textarea rows="3"></textarea>
        <div class="actions"><button data-act="send"></button><button class="secondary" data-act="cancel">Cancel</button></div></div>` : "";
    const closed = new Set([...app.querySelectorAll("details:not([open]) summary")].map((el) => el.firstChild?.textContent?.trim()));
    app.innerHTML = `<div class="sticky">
      <div class="head">
        ${position ? `<div class="progress">Commit ${position} of ${total} to review</div>` : ""}
        <div class="title">#${show.step ?? "?"} ${esc(show.title || show.subject)}</div>
        <div class="muted" title="${esc(show.subject)}">${short(show.commit)}${show.resolves ? ` · fixes ${esc(show.resolves)}` : ""} · ${verdictLine} · <a href="#" class="walk">walk me through it</a></div>
      </div>
      ${entry ? `<div class="asked"><span class="tag ${entry.kind === "reject" ? "red" : "amber"}">${esc(entry.id)} ${entry.kind}</span> You asked: ${esc(entry.note)}</div>` : ""}
      ${actions}${isNext ? `<div class="keys muted">A approve · P patch · R reject · J/K files · Enter open</div>` : ""}</div>
      <p class="muted small">${html ? "The explainer explains this commit in the chat on the right." : "The explainer is writing this explanation…"}
        <a href="#" class="show-chat">Show in chat</a></p>
      <details open><summary>Files <a href="#" class="open-all">open all</a></summary>
        ${show.files.map((f) => `<div class="file" data-path="${esc(f.path)}"><span class="fname">${esc(f.path)}</span>
          <span class="muted">${f.status === "modified" ? "" : f.status} <span class="add">+${f.added}</span> <span class="del">−${f.removed}</span></span>
          ${outside.includes(f.path) ? `<span class="tag red" title="Not in the step's touches">outside step</span>` : ""}</div>`).join("")}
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
    app.querySelector(".show-chat")?.addEventListener("click", (e) => { e.preventDefault(); post({ type: "jumpTo", sha: show.commit }); });
    app.querySelector(".open-all")?.addEventListener("click", (e) => { e.preventDefault(); e.stopPropagation(); post({ type: "openAll" }); });
    const box = app.querySelector(".note-box");
    const area = box?.querySelector("textarea");
    const openBox = (action) => {
      draft = { action, sha: show.commit, text: draft?.sha === show.commit && draft.action === action ? draft.text : "" };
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
      area.focus();
    };
    app.querySelectorAll("[data-act]").forEach((el) => el.addEventListener("click", () => {
      const act = el.dataset.act;
      if (act === "approve") post({ type: "verdict", sha: show.commit, action: "approve" });
      else if (act === "patch" || act === "reject") openBox(act);
      else if (act === "cancel") { draft = null; box.hidden = true; post({ type: "preview", shas: [] }); }
      else if (act === "send" && area.value.trim()) {
        post({ type: "verdict", sha: show.commit, action: draft.action, note: area.value.trim() });
        draft = null;
      }
    }));
    area?.addEventListener("input", () => draft && (draft.text = area.value));
    reviewKeys = { show, isNext, openBox };
    markFile();
    if (draft && draft.sha === show.commit && box) openBox(draft.action); // keep a half-typed note across refreshes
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
  if (kind === "review") {
    document.addEventListener("keydown", (e) => {
      if (!reviewKeys || e.metaKey || e.ctrlKey || e.altKey || e.target.closest("textarea, input")) return;
      const key = e.key.toLowerCase();
      const files = app.querySelectorAll(".file");
      if (key === "a" && reviewKeys.isNext) post({ type: "verdict", sha: reviewKeys.show.commit, action: "approve" });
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
    if (iv && iv.current) {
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
    app.innerHTML = `<div class="head"><div class="title">All approved</div><div class="muted">Every plan step is on B.</div></div>${body}`;
    app.querySelector('[data-act="attest"]')?.addEventListener("click", () => post({ type: "attest" }));
    app.querySelector('[data-act="retake"]')?.addEventListener("click", () => post({ type: "send", text: "Ready to sign off." }));
  }

  function groupBy(items, key) {
    const map = new Map();
    items.forEach((item) => map.set(key(item), [...(map.get(key(item)) || []), item]));
    return [...map.entries()];
  }

  function list(numbers) {
    return numbers && numbers.length ? numbers.map((n) => `#${n}`).join(", ") : "nothing";
  }

  // --- Explainer chat --------------------------------------------------------------------------------

  let chat;

  let showActivity = false;

  function drawChat(state) {
    if (state.type === "jump") return jumpTo(state.sha);
    if (!chat) {
      app.innerHTML = `<div class="chat"><div class="log"></div>
        <div class="status"><span class="muted activity"></span>
        <span class="tools"><label class="toggle muted"><input type="checkbox"> Show activity</label>
        <a href="#" class="restart" title="Start a fresh explainer session">Restart</a></span></div>
        <div class="composer"><textarea rows="2" placeholder="Ask the explainer, or answer its question"></textarea>
        <button>Send</button></div></div>`;
      chat = { log: app.querySelector(".log"), activity: app.querySelector(".activity"), area: app.querySelector("textarea") };
      const send = () => {
        const text = chat.area.value.trim();
        if (text) {
          post({ type: "send", text });
          chat.area.value = "";
        }
      };
      app.querySelector(".composer button").addEventListener("click", send);
      chat.area.addEventListener("keydown", (e) => {
        if (e.key === "Enter" && !e.shiftKey) {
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
    const atBottom = chat.log.scrollHeight - chat.log.scrollTop - chat.log.clientHeight < 40;
    chat.log.innerHTML = state.messages.filter((m) => showActivity || !m.quiet).map((m) => {
      const quiet = m.quiet ? " quiet" : "";
      if (m.role === "you") return `<div class="msg you">${esc(m.text)}</div>`;
      const tag = m.commit ? ` data-commit="${m.commit}"` : "";
      if (m.role === "explainer") return `<div class="msg explainer markdown${quiet}"${tag}>${m.html || esc(m.text)}</div>`;
      if (m.role === "tool") return `<div class="msg tool mono">${esc(m.text)}</div>`;
      if (m.role === "info") return `<div class="msg divider"${tag}><span>${esc(m.text)}</span></div>`;
      return `<div class="msg ${m.role}">${esc(m.text)}</div>`;
    }).join("");
    chat.log.querySelectorAll(".msg.explainer").forEach(linkify);
    chat.log.querySelectorAll("code.language-patch, code.language-reject").forEach((code) => {
      const action = code.className.includes("reject") ? "reject" : "patch";
      const text = code.textContent.trim();
      const card = document.createElement("div");
      card.className = "draft-card";
      card.innerHTML = `<div class="muted">Suggested ${action} note</div><div class="draft-text"></div>
        <button class="secondary">Use as ${action} note</button>`;
      card.querySelector(".draft-text").textContent = text;
      card.querySelector("button").addEventListener("click", () => post({ type: "draft", action, text }));
      (code.closest("pre") || code).replaceWith(card);
    });
    chat.activity.textContent = !state.running ? "Explainer not running. Send a message to start it."
      : state.busy ? state.activity || "Thinking…" : "";
    if (atBottom) chat.log.scrollTop = chat.log.scrollHeight;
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

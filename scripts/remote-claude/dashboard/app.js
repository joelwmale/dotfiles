const find = (selector) => document.querySelector(selector);
const add = (parent, tag, text, cls = "") => {
  const item = document.createElement(tag);
  item.className = cls;
  if (text != null) item.textContent = text;
  parent.append(item);
  return item;
};
let snapshot,
  busy = false;
const open = new Set();
function age(time) {
  const minutes = Math.max(0, Math.floor((Date.now() / 1000 - time) / 60));
  return minutes < 1
    ? "just now"
    : minutes < 60
      ? minutes + "m ago"
      : minutes < 1440
        ? Math.floor(minutes / 60) + "h ago"
        : Math.floor(minutes / 1440) + "d ago";
}
const ANSWER = "Claude needs an answer";
const MAIN = /^(main|master|develop)$/;
function problems(c) {
  const list = [];
  const claude = c.agents.find((a) => a.name === "Claude");
  if (
    c.agents.some((a) => a.state === "Approval") ||
    (claude && claude.state !== "Working" && c.turn?.kind === "input")
  )
    list.push(ANSWER);
  if (c.pr?.checks === "Failed")
    list.push("Checks failed on PR #" + c.pr.number);
  if (c.pr?.review === "CHANGES_REQUESTED")
    list.push("Changes requested on PR #" + c.pr.number);
  if (c.preview.state === "Build failed")
    list.push(
      "Preview failed" + (c.preview.error ? ": " + c.preview.error : ""),
    );
  if (c.preview.state === "Check preview") list.push("Preview is not loading");
  if (!c.changes && c.branch) list.push("Git status unavailable");
  return list;
}
const working = (c) => c.agents.some((a) => a.state === "Working");
function activity(c) {
  if (working(c)) return "Working";
  if (!c.agents.length) return "";
  return c.turn?.kind === "ready" ? "Finished " + age(c.turn.at) : "Open";
}
function name(c) {
  if (!c.branch) return { title: "Files only" };
  if (MAIN.test(c.branch)) return { title: c.branch };
  const ticket = c.branch.match(/(?:^|\/)([a-z]{2,5}-\d+)-?(.*)$/i);
  const words = (ticket ? ticket[2] : c.branch.replace(/^[a-z]+\//, ""))
    .replaceAll("-", " ")
    .trim();
  return {
    ticket: ticket?.[1].toUpperCase(),
    title: words ? words[0].toUpperCase() + words.slice(1) : c.branch,
  };
}
function link(parent, label, url) {
  const a = add(parent, "a", label);
  a.href = url;
  a.target = "_blank";
  a.rel = "noopener noreferrer";
  return a;
}
const launches = new Map();
function launchControl(c, actions) {
  if (!c.branch || !c.commit) return;
  const agent = c.agents.find((a) => a.name === "Claude");
  const local = launches.get(c.key);
  if (agent?.bridge) {
    launches.delete(c.key);
    return;
  }
  if (local?.bridge) {
    link(
      actions,
      "Open Claude",
      "https://claude.ai/code/" + local.bridge,
    ).className = "primary";
    return;
  }
  const btn = add(
    actions,
    "button",
    local?.label || (agent ? "Check Claude" : "Start Claude"),
    "primary",
  );
  btn.disabled = !!local?.busy;
  btn.onclick = () => {
    if (local?.challenge) {
      if (
        !confirm(
          "Trust " +
            c.project +
            " · " +
            c.branch +
            " on Vultr?\n\n" +
            c.key +
            "\n\nClaude can read, edit and execute files. Project files can run code and change settings without asking. Only continue if you trust this folder.",
        )
      )
        return;
      launch(c, "trust", local.challenge);
    } else launch(c, agent ? "status" : "start");
  };
  if (local?.note) add(actions, "small", local.note, "notice");
}

async function launch(c, action, challenge) {
  function update(value) {
    launches.set(c.key, value);
    render();
  }
  update({ busy: true, label: "Connecting…" });
  try {
    for (let i = 0; i < 25; i++) {
      const response = await fetch("/launch", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Workspace": "launch",
        },
        body: JSON.stringify({
          key: c.key,
          branch: c.branch,
          commit: c.commit,
          action,
          challenge,
        }),
        signal: AbortSignal.timeout(16000),
      });
      if (!response.ok) throw Error();
      const data = await response.json();
      if (
        data.state === "ready" &&
        /^session_[A-Za-z0-9]{12,100}$/.test(data.bridge)
      ) {
        update({ bridge: data.bridge });
        setTimeout(() => {
          launches.delete(c.key);
          refresh();
        }, 45000);
        return;
      }
      if (data.state === "trust") {
        update({
          label: "Review trust",
          challenge: data.challenge,
          note: "First launch requires your approval.",
        });
        return;
      }
      if (data.state === "ended") {
        update({
          label: "Refresh needed",
          note: "Session ended. Refresh the dashboard before retrying.",
        });
        await refresh();
        return;
      }
      action = "status";
      challenge = undefined;
      await new Promise((resolve) => setTimeout(resolve, 1600));
    }
    update({
      label: "Check again",
      note: "Waiting for Remote Control. Check Ghostty for any setup prompts.",
    });
  } catch {
    update({
      label: "Retry",
      note: "Check Tailscale and refresh the workspace before retrying.",
    });
  }
}

function pull(c) {
  return [
    (c.pr.draft ? "Draft #" : "PR #") + c.pr.number,
    c.pr.checks && "checks " + c.pr.checks.toLowerCase(),
    c.pr.review === "APPROVED" && "approved",
  ]
    .filter(Boolean)
    .join(", ");
}
function buttons(c, parent) {
  const actions = add(parent, "div", null, "actions");
  const claude = c.agents.find((a) => a.name === "Claude");
  if (/^session_[a-zA-Z0-9]{12,100}$/.test(claude?.bridge || ""))
    link(
      actions,
      "Open Claude",
      "https://claude.ai/code/" + claude.bridge,
    ).className = "primary";
  launchControl(c, actions);
  const p = c.preview;
  if (
    p.url &&
    new URL(p.url).origin === p.url &&
    p.url.startsWith("https://") &&
    new URL(p.url).hostname.endsWith(location.hostname.slice(9))
  )
    link(actions, "Preview", p.url);
  if (/^[\w.-]+\/[\w.-]+$/.test(c.repo)) {
    const repo = "https://github.com/" + c.repo;
    if (Number.isInteger(c.pr?.number))
      link(actions, "PR #" + c.pr.number, repo + "/pull/" + c.pr.number);
    else link(actions, "GitHub", repo);
  }
}
function details(c, parent) {
  const body = add(parent, "div", null, "body");
  buttons(c, body);
  const facts = add(body, "dl");
  const fact = (label, value) => {
    if (!value) return;
    add(facts, "dt", label);
    add(facts, "dd", value);
  };
  if (c.branch !== name(c).title) fact("Branch", c.branch);
  if (c.pr) fact("Review", pull(c));
  fact(
    "Not pushed",
    c.pending && c.pending + (c.pending === 1 ? " commit" : " commits"),
  );
  if (c.when) fact("Last commit", age(c.when));
  if (!c.preview.url && c.preview.state !== "Build failed")
    fact("Preview", c.preview.state === "Building" ? "Building" : "None");
  if (c.githubError) fact("GitHub", "Not responding");
  const diff = c.changes;
  if (!diff?.total) return;
  const files = add(body, "ul");
  for (const f of diff.files) {
    const row = add(files, "li");
    add(row, "b", f.kind === "??" ? "New" : f.kind);
    add(row, "span", f.path);
    if (f.counts) add(row, "small", "+" + f.counts[0] + " −" + f.counts[1]);
  }
  if (diff.total > diff.files.length)
    add(files, "li", diff.total - diff.files.length + " more not shown");
}
function heading(c, parent, project) {
  const label = name(c),
    text = add(parent, "span", null, "name");
  if (project) add(text, "small", c.project);
  const line = add(text, "strong", null);
  if (label.ticket) add(line, "code", label.ticket);
  line.append(label.title);
}
function featured(c, parent, reasons) {
  const card = add(parent, "article", null, reasons.length ? "needs" : "busy");
  heading(c, card, true);
  for (const reason of reasons) add(card, "p", reason);
  const state = activity(c);
  if (state && !reasons.includes(ANSWER)) add(card, "p", state, "state");
  details(c, card);
}
function row(c, parent) {
  const item = add(parent, "details");
  item.open = open.has(c.key);
  item.ontoggle = () => (item.open ? open.add(c.key) : open.delete(c.key));
  const top = add(item, "summary");
  heading(c, top, false);
  const notes = add(top, "span", null, "notes");
  const state = activity(c);
  if (state) add(notes, "span", state, "live");
  if (c.pr) add(notes, "span", "PR #" + c.pr.number);
  if (c.pending) add(notes, "span", c.pending + " not pushed", "warn");
  if (c.changes?.total) add(notes, "span", c.changes.total + " changed");
  details(c, item);
}
function group(title, cls) {
  const section = add(find("main"), "section", null, cls);
  add(section, "h2", title);
  return add(section, "div", null, "grid");
}
function meters() {
  const parent = find("#host");
  parent.replaceChildren();
  for (const [label, value] of [
    ["Memory", snapshot.host?.memory],
    ["Processor", snapshot.host?.load],
    ["Disk", snapshot.host?.disk],
  ]) {
    if (!Number.isFinite(value)) continue;
    const item = add(parent, "div", null, value >= 85 ? "warn" : "");
    add(item, "span", label);
    const bar = add(item, "meter");
    bar.max = 100;
    bar.value = Math.min(100, value);
    bar.setAttribute("aria-label", label);
    add(item, "b", value + "%");
  }
}
function render() {
  const scroll = window.scrollY;
  find("main").replaceChildren();
  meters();
  const needs = [],
    busyNow = [],
    projects = new Map();
  for (const c of snapshot.cards) {
    const reasons = problems(c);
    if (reasons.length) needs.push([c, reasons]);
    else if (working(c)) busyNow.push(c);
    else {
      if (!projects.has(c.project)) projects.set(c.project, []);
      projects.get(c.project).push(c);
    }
  }
  if (needs.length) {
    const grid = group("Needs you");
    for (const [c, reasons] of needs) featured(c, grid, reasons);
  } else if (snapshot.cards.length)
    add(find("main"), "p", "Nothing needs you", "clear");
  if (busyNow.length) {
    const grid = group("Working");
    for (const c of busyNow) featured(c, grid, []);
  }
  if (projects.size) {
    const grid = group("Projects", "projects");
    for (const [project, cards] of projects) {
      const panel = add(grid, "div", null, "panel");
      add(panel, "h3", project);
      cards.sort((a, b) => b.when - a.when);
      for (const c of cards) row(c, panel);
    }
  }
  if (!snapshot.cards.length) add(find("main"), "p", "No workspaces yet");
  document.title = (needs.length ? "(" + needs.length + ") " : "") + "Basecamp";
  window.scrollTo(0, scroll);
}
async function refresh() {
  if (busy) return;
  busy = true;
  const status = find("#status");
  try {
    const response = await fetch("/state.json", {
      cache: "no-store",
      signal: AbortSignal.timeout(10000),
    });
    if (!response.ok) throw Error();
    snapshot = await response.json();
    render();
    status.textContent =
      Date.now() / 1000 - snapshot.time > 120
        ? "Out of date. Last update " + age(snapshot.time)
        : "";
  } catch {
    status.textContent =
      "Can't reach the server. Check Tailscale is connected." +
      (snapshot ? " Last update " + age(snapshot.time) : "");
  } finally {
    busy = false;
  }
}
find("#refresh").onclick = refresh;
setInterval(() => {
  if (!document.hidden) refresh();
}, 30000);
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) refresh();
});
refresh();

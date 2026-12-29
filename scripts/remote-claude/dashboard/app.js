const find = (selector) => document.querySelector(selector);
const add = (parent, tag, text, cls = "") => {
  const item = document.createElement(tag);
  item.className = cls;
  if (text != null) item.textContent = text;
  parent.append(item);
  return item;
};
let snapshot,
  filter = 0,
  busy = false;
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
function attention(c) {
  return (
    c.githubError ||
    !c.changes ||
    c.agents.some((a) => a.state === "Approval") ||
    ["Build failed", "Check preview"].includes(c.preview.state) ||
    c.pr?.checks === "Failed" ||
    c.pr?.review === "CHANGES_REQUESTED"
  );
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

function render() {
  const nav = find("nav"),
    section = find("section");
  const expanded = new Set(
    Array.from(section.querySelectorAll("details[open]"), (d) => d.dataset.id),
  );
  nav.replaceChildren();
  section.replaceChildren();
  const groups = [
    snapshot.cards,
    snapshot.cards.filter(attention),
    snapshot.cards.filter((c) => c.changes?.total),
  ];
  ["All", "Attention", "Changes"].forEach((label, i) => {
    const btn = add(nav, "button", label + " " + groups[i].length);
    btn.setAttribute("aria-pressed", String(filter === i));
    btn.onclick = () => {
      filter = i;
      render();
    };
  });
  if (!groups[filter].length)
    add(
      section,
      "article",
      ["No workspaces yet", "Nothing needs attention", "No pending edits"][
        filter
      ],
    );
  for (const c of groups[filter]) {
    const card = add(section, "article"),
      head = add(card, "div");
    add(head, "h2", c.project);
    if (c.when) add(head, "small", "Commit " + age(c.when));
    add(card, "code", "⑂ " + (c.branch || "Mirror only"));
    for (const a of c.agents)
      add(
        card,
        "span",
        a.name + " · " + a.state + (a.attached ? " · attached" : ""),
        a.state === "Approval" ? "warn" : "good",
      );
    if (!c.agents.length) add(card, "span", "No session");
    if (c.pending) add(card, "span", c.pending + " ahead of known origin refs");
    if (c.githubError) add(card, "span", "GitHub unavailable", "warn");
    if (c.pr) {
      add(
        card,
        "span",
        [
          c.pr.draft ? "Draft" : "PR",
          c.pr.checks,
          c.pr.review?.replaceAll("_", " ").toLowerCase(),
        ]
          .filter(Boolean)
          .join(" · "),
        c.pr.checks === "Failed" || c.pr.review === "CHANGES_REQUESTED"
          ? "warn"
          : "",
      );
    }
    const diff = c.changes;
    if (diff?.total) {
      const details = add(card, "details");
      details.dataset.id = JSON.stringify([c.project, c.branch]);
      details.open = expanded.has(details.dataset.id);
      add(
        details,
        "summary",
        diff.total +
          " changed " +
          (diff.total === 1 ? "entry" : "entries") +
          "   +" +
          diff.added +
          "  −" +
          diff.removed,
      );
      for (const f of diff.files)
        add(
          details,
          "div",
          f.kind +
            "  " +
            f.path +
            (f.counts ? "   +" + f.counts[0] + " −" + f.counts[1] : ""),
        );
      if (diff.total > diff.files.length)
        add(details, "small", "Some paths omitted");
    } else
      add(card, "div", diff ? "Working tree clean" : "Git status unavailable");
    const actions = add(card, "aside");
    for (const a of c.agents) {
      if (
        a.name === "Claude" &&
        typeof a.bridge === "string" &&
        /^session_[a-zA-Z0-9]{12,100}$/.test(a.bridge)
      )
        link(
          actions,
          "Open Claude",
          "https://claude.ai/code/" + a.bridge,
        ).className = "primary";
    }
    launchControl(c, actions);
    const p = c.preview;
    if (
      p.url &&
      new URL(p.url).origin === p.url &&
      p.url.startsWith("https://") &&
      new URL(p.url).hostname.endsWith(location.hostname.slice(9))
    )
      link(actions, p.state === "Ready" ? "Preview ↗" : p.state + " ↗", p.url);
    else
      add(actions, "small", p.state, p.state === "Build failed" ? "warn" : "");
    if (/^[\w.-]+\/[\w.-]+$/.test(c.repo)) {
      const repo = "https://github.com/" + c.repo;
      link(actions, "GitHub", repo);
      if (Number.isInteger(c.pr?.number))
        link(
          actions,
          "PR #" + c.pr.number,
          repo + "/pull/" + c.pr.number + "/files",
        );
      if (/^[a-f0-9]{7,40}$/.test(c.commit))
        link(head, c.commit, repo + "/commit/" + c.commit).className = "commit";
    }
  }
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
      (Date.now() / 1000 - snapshot.time > 120
        ? "Stale snapshot"
        : "Vultr · " + snapshot.freeGiB + " GiB free") +
      " · Updated " +
      age(snapshot.time);
  } catch {
    status.textContent =
      "Offline · Check Tailscale" +
      (snapshot ? " · Last update " + age(snapshot.time) : "");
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

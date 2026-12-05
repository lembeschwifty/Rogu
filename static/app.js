const state = { sort: "hot", q: "", themes: "", offset: 0, loading: false, done: false };
const PAGE_SIZE = 20;
const feed = document.getElementById("feed");
const leaderboardEl = document.getElementById("leaderboard");

async function api(path, opts = {}) {
  const res = await fetch(path, opts);
  return res.json();
}

function escapeHtml(s) {
  return s.replace(/[&<>"']/g, c => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  }[c]));
}

function memeCard(m, rank) {
  const card = document.createElement("div");
  card.className = "card";
  const dank = m.dankness != null ? `<span class="dankness">dankness ${m.dankness}%</span>` : "";
  const badges = (m.themes || []).map(t => `<span class="theme-badge">${t}</span>`).join("");
  const nsfwBadge = m.nsfw ? '<span class="theme-badge nsfw">18+</span>' : "";
  card.innerHTML = `
    <div class="rank-badge">${rank}</div>
    <div class="card-body">
      <h3>${escapeHtml(m.title)} ${badges}${nsfwBadge}</h3>
      <img src="${escapeHtml(m.image)}" alt="" loading="lazy"
           onerror="this.style.display='none'">
      <div class="meta">
        r/${escapeHtml(m.subreddit || "?")} · u/${escapeHtml(m.author || "?")} ·
        <a href="${escapeHtml(m.permalink || "#")}" target="_blank" rel="noopener">source</a>
      </div>
      <div class="actions">
        <button class="vote-btn up" data-id="${m.id}" data-dir="1">▲</button>
        <span class="score" id="score-${m.id}">${m.display_score}</span>
        <button class="vote-btn down" data-id="${m.id}" data-dir="-1">▼</button>
        ${dank} <span class="meta">(${m.community_ups}▲ ${m.community_downs}▼)</span>
        <button class="report-btn" data-id="${m.id}">report</button>
      </div>
    </div>`;
  return card;
}

async function loadMemes(refresh = false, append = false) {
  if (state.loading) return;
  state.loading = true;
  if (!append) {
    state.offset = 0;
    state.done = false;
    feed.innerHTML = '<p class="loading">Loading memes...</p>';
  }
  const params = new URLSearchParams({ sort: state.sort, limit: PAGE_SIZE, offset: state.offset });
  if (state.q) params.set("q", state.q);
  if (state.themes) params.set("themes", state.themes);
  if (refresh) params.set("refresh", "1");
  const data = await api("/api/memes?" + params);
  applyPrefs(data.prefs);
  if (!append) feed.innerHTML = "";
  if (!data.memes.length && !append) {
    feed.innerHTML = '<p class="loading">No memes found. Try Refresh to pull from the internet.</p>';
    if (!state.q && !state.themes && !refresh) loadMemes(true);
    state.loading = false;
    return;
  }
  const base = state.offset;
  data.memes.forEach((m, i) => feed.appendChild(memeCard(m, base + i + 1)));
  state.offset += data.memes.length;
  if (data.memes.length < PAGE_SIZE) state.done = true;
  state.loading = false;
}

function setupInfiniteScroll() {
  const sentinel = document.createElement("div");
  sentinel.id = "scroll-sentinel";
  feed.parentNode.insertBefore(sentinel, feed.nextSibling);
  const obs = new IntersectionObserver((entries) => {
    if (entries[0].isIntersecting && !state.done && !state.loading) {
      loadMemes(false, true);
    }
  });
  obs.observe(sentinel);
}

function applyPrefs(prefs) {
  if (!prefs) return;
  document.getElementById("pref-nsfw").checked = !!prefs.nsfw;
  document.querySelectorAll(".pref-theme").forEach(cb => {
    cb.checked = (prefs.themes || []).includes(cb.value);
  });
}

async function savePrefs() {
  const nsfw = document.getElementById("pref-nsfw").checked;
  const themes = [...document.querySelectorAll(".pref-theme:checked")].map(cb => cb.value);
  await api("/api/prefs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ nsfw, themes })
  });
  loadMemes();
}

document.getElementById("pref-nsfw").addEventListener("change", savePrefs);
document.querySelectorAll(".pref-theme").forEach(cb => cb.addEventListener("change", savePrefs));

async function loadSources() {
  const data = await api("/api/sources");
  const list = document.getElementById("source-list");
  list.innerHTML = "";
  for (const s of data.sources) {
    const row = document.createElement("label");
    row.className = "source-row";
    row.innerHTML = `<input type="checkbox" ${s.enabled ? "checked" : ""}> r/${escapeHtml(s.value)}
      <button type="button" class="source-del" data-id="${s.id}" title="remove">✕</button>`;
    row.querySelector("input").addEventListener("change", async (e) => {
      await api("/api/sources", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "toggle", id: s.id, enabled: e.target.checked }) });
      loadMemes(true);
    });
    row.querySelector(".source-del").addEventListener("click", async () => {
      await api("/api/sources", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "remove", id: s.id }) });
      loadSources();
      loadMemes();
    });
    list.appendChild(row);
  }
}

document.getElementById("source-add-btn").addEventListener("click", async () => {
  const input = document.getElementById("source-input");
  const value = input.value.trim();
  if (!value) return;
  await api("/api/sources", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ action: "add", value }) });
  input.value = "";
  loadSources();
  loadMemes(true);
});

async function loadSourceBoard() {
  const data = await api("/api/source-board");
  const el = document.getElementById("source-board");
  el.innerHTML = "";
  for (const s of data.sources) {
    const li = document.createElement("li");
    li.innerHTML = `<b>r/${escapeHtml(s.source)}</b>
      dankness ${s.dankness}% · ${s.ups}▲ ${s.downs}▼ · ${s.memes} memes`;
    el.appendChild(li);
  }
  if (!data.sources.length) el.innerHTML = '<li class="meta">No sources yet.</li>';
}

let progressTimer = null;

function showProgress(label) {
  const wrap = document.getElementById("progress-wrap");
  document.getElementById("progress-label").textContent = label || "Searching for the dankiest chronic memes...";
  document.getElementById("progress-bar").style.width = "5%";
  wrap.hidden = false;
}

function hideProgress() {
  document.getElementById("progress-wrap").hidden = true;
  if (progressTimer) { clearInterval(progressTimer); progressTimer = null; }
}

async function pollProgress() {
  try {
    const p = await api("/api/progress");
    if (!p.active) { hideProgress(); return; }
    showProgress(p.label);
    const pct = p.total ? Math.min(95, Math.round((p.done / p.total) * 100)) : 50;
    document.getElementById("progress-bar").style.width = pct + "%";
  } catch (e) { hideProgress(); }
}

function startProgressPolling() {
  showProgress();
  if (progressTimer) clearInterval(progressTimer);
  progressTimer = setInterval(pollProgress, 500);
}

async function loadRefreshStatus() {
  try {
    const p = await api("/api/progress");
    const el = document.getElementById("refresh-status");
    const parts = [`daily search ${p.scheduler_running ? "scheduled" : "off"} at ${String(p.refresh_hour).padStart(2, "0")}:00`];
    if (p.last_refresh) {
      parts.push(`last search ${new Date(p.last_refresh * 1000).toLocaleString()} (${p.last_ingested} new memes)`);
    } else {
      parts.push("no search run yet");
    }
    el.textContent = parts.join(" · ");
  } catch (e) { /* status line is optional */ }
}

async function loadLeaderboard() {
  const data = await api("/api/leaderboard");
  leaderboardEl.innerHTML = "";
  for (const m of data.leaderboard) {
    const li = document.createElement("li");
    li.innerHTML = `<b>#${escapeHtml(m.title.slice(0, 60))}</b>
      dankness ${m.dankness}% · ${m.community_ups}▲ ${m.community_downs}▼`;
    leaderboardEl.appendChild(li);
  }
  if (!data.leaderboard.length) {
    leaderboardEl.innerHTML = '<li class="meta">No community votes yet.</li>';
  }
}

feed.addEventListener("click", async (e) => {
  const voteBtn = e.target.closest(".vote-btn");
  if (voteBtn) {
    const { id, dir } = voteBtn.dataset;
    const res = await api("/api/vote", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ meme_id: id, dir: Number(dir) })
    });
    const scoreEl = document.getElementById("score-" + id);
    if (scoreEl) {
      const current = Number(scoreEl.textContent);
      scoreEl.textContent = current + Number(dir) * 20;
    }
    feed.querySelectorAll(`.vote-btn[data-id="${id}"]`).forEach(b => {
      b.classList.toggle("voted", Number(b.dataset.dir) === Number(dir));
    });
    loadLeaderboard();
    loadSourceBoard();
    return;
  }
  const reportBtn = e.target.closest(".report-btn");
  if (reportBtn) {
    await api("/api/report", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ meme_id: reportBtn.dataset.id, reason: "user_report" })
    });
    reportBtn.textContent = "reported";
    reportBtn.disabled = true;
  }
});

document.getElementById("search-form").addEventListener("submit", (e) => {
  e.preventDefault();
  state.q = document.getElementById("search-input").value.trim();
  state.themes = "";
  loadMemes();
});

document.getElementById("theme-search-btn").addEventListener("click", () => {
  const themes = [...document.querySelectorAll(".pref-theme:checked")].map(cb => cb.value).join(",");
  if (!themes) {
    state.themes = "";
    loadMemes();
    return;
  }
  state.themes = themes;
  state.q = "";
  document.getElementById("search-input").value = "";
  startProgressPolling();
  loadMemes(true).finally(() => pollProgress());
});

document.getElementById("refresh-btn").addEventListener("click", () => {
  startProgressPolling();
  loadMemes(true).finally(() => pollProgress());
});

document.getElementById("sort-tabs").addEventListener("click", (e) => {
  const btn = e.target.closest("button[data-sort]");
  if (!btn) return;
  state.sort = btn.dataset.sort;
  document.querySelectorAll("#sort-tabs button").forEach(b => b.classList.toggle("active", b === btn));
  loadMemes();
});

(async () => {
  const data = await api("/api/prefs");
  applyPrefs(data.prefs);
  const p = await api("/api/progress");
  if (p.active) startProgressPolling();
  loadRefreshStatus();
})();
loadMemes();
setupInfiniteScroll();
loadLeaderboard();
loadSources();
loadSourceBoard();

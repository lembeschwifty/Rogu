const state = { sort: "hot", q: "" };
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

async function loadMemes(refresh = false) {
  feed.innerHTML = '<p class="loading">Loading memes...</p>';
  const params = new URLSearchParams({ sort: state.sort });
  if (state.q) params.set("q", state.q);
  if (refresh) params.set("refresh", "1");
  const data = await api("/api/memes?" + params);
  applyPrefs(data.prefs);
  feed.innerHTML = "";
  if (!data.memes.length) {
    feed.innerHTML = '<p class="loading">No memes found. Try Refresh to pull from the internet.</p>';
    return;
  }
  data.memes.forEach((m, i) => feed.appendChild(memeCard(m, i + 1)));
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
  loadMemes();
});

document.getElementById("refresh-btn").addEventListener("click", () => loadMemes(true));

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
})();
loadMemes();
loadLeaderboard();

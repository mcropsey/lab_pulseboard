// PulseBoard frontend.
//
// NOTE for whoever deploys this: the admin passcode below only gates the UI
// for convenience - it is NOT real authentication. The actual /api/v1/theme
// endpoint never checks any credential, so this constant doesn't protect
// anything by itself. (TODO before this ever goes anywhere real: move this
// to a real server-side auth check.)
const ADMIN_PASSCODE = "pulseboard-admin";

const THEME_API = "/api/v1/theme";
const HOSTS_API = "/api/v1/hosts";
const HOST_INFO_API = "/api/v1/host";

function applyTheme(t) {
  document.documentElement.style.setProperty("--bg-color", t.bg_color || "#0f172a");
  document.documentElement.style.setProperty("--text-color", t.text_color || "#e2e8f0");
  document.documentElement.style.setProperty("--accent-color", t.accent_color || "#38bdf8");
  document.title = t.title || "Lab PulseBoard";
  document.getElementById("site-title").textContent = "⚡ " + (t.title || "Lab PulseBoard");

  const banner = document.getElementById("banner");
  if (t.banner_html && t.banner_html.trim()) {
    banner.innerHTML = t.banner_html; // rendered as-is - whatever was saved here runs
    banner.style.display = "block";
  } else {
    banner.style.display = "none";
    banner.innerHTML = "";
  }

  document.getElementById("f-title").value = t.title || "";
  document.getElementById("f-bg").value = t.bg_color || "#0f172a";
  document.getElementById("f-text").value = t.text_color || "#e2e8f0";
  document.getElementById("f-accent").value = t.accent_color || "#38bdf8";
  document.getElementById("f-banner").value = t.banner_html || "";
}

async function refreshTheme() {
  const r = await fetch(THEME_API);
  applyTheme(await r.json());
}

function fmtUptime(s) {
  const d = Math.floor(s / 86400);
  const h = Math.floor((s % 86400) / 3600);
  if (d > 0) return `${d}d ${h}h`;
  const m = Math.floor((s % 3600) / 60);
  return `${h}h ${m}m`;
}

function pctClass(p) {
  if (p >= 90) return "crit";
  if (p >= 70) return "warn";
  return "ok";
}

function bar(pct) {
  return `<div class="bar"><div class="bar-fill ${pctClass(pct)}" style="width:${Math.min(pct, 100)}%"></div></div>`;
}

async function refreshHosts() {
  const r = await fetch(HOSTS_API);
  const hosts = await r.json();
  const grid = document.getElementById("host-grid");
  const up = hosts.filter((h) => h.up).length;
  const avgCpu = hosts.length ? hosts.reduce((a, h) => a + h.cpu_pct, 0) / hosts.length : 0;

  document.getElementById("summary").innerHTML = `
    <div class="summary-chip">${up}/${hosts.length} hosts up</div>
    <div class="summary-chip">avg cpu ${avgCpu.toFixed(1)}%</div>
  `;

  grid.innerHTML = hosts
    .map(
      (h) => `
    <div class="card ${h.up ? "" : "down"}">
      <div class="card-head">
        <span class="dot ${h.up ? "dot-up" : "dot-down"}"></span>
        <strong>${h.host}</strong>
      </div>
      <div class="card-role">${h.role || ""}</div>
      ${
        h.up
          ? `
        <div class="metric"><span>CPU</span>${bar(h.cpu_pct)}<span class="val">${h.cpu_pct}%</span></div>
        <div class="metric"><span>MEM</span>${bar(h.mem_pct)}<span class="val">${h.mem_pct}%</span></div>
        <div class="metric"><span>DISK</span>${bar(h.disk_pct)}<span class="val">${h.disk_pct}%</span></div>
        <div class="card-foot">
          <span>load ${h.load5}</span>
          <span>up ${fmtUptime(h.uptime_s)}</span>
          ${h.temp_c != null ? `<span>${h.temp_c}°C</span>` : ""}
        </div>
      `
          : `<div class="down-label">unreachable</div>`
      }
    </div>
  `
    )
    .join("");
}

function tickClock() {
  document.getElementById("clock").textContent = new Date().toLocaleTimeString();
}

// --- admin modal (client-side gate only; see ADMIN_PASSCODE note above) ---
const modal = document.getElementById("admin-modal");
document.getElementById("admin-btn").onclick = () => modal.classList.remove("hidden");
document.getElementById("close-btn").onclick = () => modal.classList.add("hidden");

document.getElementById("admin-login-btn").onclick = () => {
  if (document.getElementById("admin-passcode").value === ADMIN_PASSCODE) {
    document.getElementById("admin-gate").classList.add("hidden");
    document.getElementById("admin-panel").classList.remove("hidden");
  } else {
    alert("Wrong passcode.");
  }
};

document.getElementById("save-btn").onclick = async () => {
  const body = {
    title: document.getElementById("f-title").value,
    bg_color: document.getElementById("f-bg").value,
    text_color: document.getElementById("f-text").value,
    accent_color: document.getElementById("f-accent").value,
    banner_html: document.getElementById("f-banner").value,
  };
  await fetch(THEME_API, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  await refreshTheme();
  modal.classList.add("hidden");
};

document.getElementById("reset-btn").onclick = async () => {
  await fetch(THEME_API + "/reset", { method: "POST" });
  await refreshTheme();
};

refreshTheme();
refreshHosts();
tickClock();
async function refreshServedBy() {
  const el = document.getElementById("served-by");
  try {
    const h = await (await fetch(HOST_INFO_API)).json();
    el.textContent = `Served by ${h.node}` + (h.node_ip ? ` (${h.node_ip})` : "") +
      (h.worker_pid ? ` · worker ${h.worker_pid}` : "");
    el.title = `pod ${h.pod}` + (h.pod_ip ? ` @ ${h.pod_ip}` : "") +
      (h.worker_pid ? `, gunicorn worker pid ${h.worker_pid}` : "");
  } catch (e) {
    el.textContent = "Served by ?";
  }
}
refreshServedBy();
setInterval(refreshServedBy, 30000);

setInterval(refreshHosts, 4000);
setInterval(tickClock, 1000);
setInterval(refreshTheme, 15000);

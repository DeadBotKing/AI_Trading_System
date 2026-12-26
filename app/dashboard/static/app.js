const byId = (id) => document.getElementById(id);
let csrfToken = "";

async function api(path, options = {}) {
  const method = (options.method || "GET").toUpperCase();
  const headers = new Headers(options.headers || {});
  if (options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (!["GET", "HEAD", "OPTIONS"].includes(method) && path !== "/auth/login" && csrfToken) {
    headers.set("X-CSRF-Token", csrfToken);
  }
  const response = await fetch(path, {
    ...options,
    method,
    headers,
    credentials: "same-origin",
    cache: "no-store",
  });
  const payload = await response.json().catch(() => ({}));
  if (response.status === 401 && path !== "/auth/login") {
    showLogin();
  }
  if (!response.ok) {
    throw new Error(payload.detail || `Request failed (${response.status})`);
  }
  return payload;
}

function showLogin(message = "") {
  csrfToken = "";
  byId("workspace").hidden = true;
  byId("login-panel").hidden = false;
  byId("login-error").textContent = message;
  byId("password").value = "";
}

function showWorkspace() {
  byId("login-panel").hidden = true;
  byId("workspace").hidden = false;
  currentView = "overview-view";
  for (const tab of document.querySelectorAll(".tab")) {
    tab.classList.toggle("active", tab.dataset.view === currentView);
  }
  for (const view of document.querySelectorAll(".view")) {
    view.hidden = view.id !== currentView;
  }
}

function formatTime(value) {
  if (!value) return "No record";
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? "Invalid timestamp" : parsed.toISOString();
}

function setText(id, value) {
  byId(id).textContent = String(value);
}

function renderOverview(data) {
  const config = data.configuration;
  const pill = byId("mode-pill");
  pill.textContent = config.demo_only_configuration
    ? "DEMO CONFIG · LIVE DISABLED"
    : "CONFIGURATION NOT DEMO-SAFE";
  pill.classList.toggle("warning", !config.demo_only_configuration);

  setText("captured-at", `Snapshot: ${formatTime(data.captured_at_utc)}`);
  setText("database-status", data.services.database);
  setText("mt5-status", data.services.mt5_terminal);
  setText("model-status", data.services.local_model);
  setText("orchestrator-status", data.services.orchestrator);

  const counts = data.data_counts;
  setText("count-market", counts.market_records);
  setText("count-news", counts.news_article_revisions);
  setText("count-forecasts", counts.forecasts);
  setText("count-proposals", counts.trade_proposals);
  setText("count-risk", counts.risk_decisions);
  setText("count-evaluations", counts.evaluation_runs);

  setText("latest-market", formatTime(data.latest_data.market_available_at_utc));
  setText("latest-news", formatTime(data.latest_data.news_ingested_at_utc));
  setText("latest-forecast", formatTime(data.latest_data.forecast_issued_at_utc));
}

async function refreshOverview() {
  byId("overview-error").textContent = "";
  try {
    const data = await api("/dashboard/overview");
    renderOverview(data);
  } catch (error) {
    byId("overview-error").textContent = error.message || "Unable to load the system snapshot.";
  }
}

const dataViews = {
  "agents-view": { endpoint: "/dashboard/agents", target: "agents-data" },
  "market-view": { endpoint: "/dashboard/market", target: "market-data" },
  "news-view": { endpoint: "/dashboard/news", target: "news-data" },
  "risk-view": { endpoint: "/dashboard/risk", target: "risk-data" },
  "execution-view": { endpoint: "/dashboard/execution", target: "execution-data" },
  "backtests-view": { endpoint: "/dashboard/backtests", target: "backtests-data" },
  "research-view": { endpoint: "/dashboard/research", target: "research-data" },
  "supervisor-view": { endpoint: "/dashboard/supervisor", target: "supervisor-data" },
  "audit-view": { endpoint: "/dashboard/audit", target: "audit-data" },
  "settings-view": { endpoint: "/dashboard/settings", target: "settings-data" },
};

let currentView = "overview-view";

async function loadDataView(viewId) {
  if (viewId === "overview-view") {
    await refreshOverview();
    return;
  }
  if (viewId === "forecasts-view") {
    const target = byId("forecasts-data");
    target.textContent = "Loading forecasts and decisions…";
    try {
      const [forecastData, decisionData] = await Promise.all([
        api("/dashboard/forecasts"),
        api("/dashboard/decisions"),
      ]);
      target.textContent = JSON.stringify(
        { forecasts: forecastData.items, decisions: decisionData.items },
        null,
        2,
      );
    } catch (error) {
      target.textContent = error.message || "Unable to load forecasts and decisions.";
    }
    return;
  }
  const config = dataViews[viewId];
  if (!config) return;
  const target = byId(config.target);
  target.textContent = "Loading persisted records…";
  try {
    const result = await api(config.endpoint);
    target.textContent = JSON.stringify(result, null, 2);
  } catch (error) {
    target.textContent = error.message || "Unable to load this view.";
  }
}

async function restoreSession() {
  try {
    const session = await api("/auth/session");
    csrfToken = session.csrf_token;
    showWorkspace();
    await refreshOverview();
  } catch {
    showLogin();
  }
}

byId("login-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  byId("login-error").textContent = "";
  const username = byId("username").value.trim();
  const password = byId("password").value;
  try {
    const result = await api("/auth/login", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    });
    csrfToken = result.csrf_token;
    showWorkspace();
    await refreshOverview();
  } catch (error) {
    byId("login-error").textContent = error.message || "Sign-in failed.";
  }
});

byId("refresh-button").addEventListener("click", () => loadDataView(currentView));

byId("logout-button").addEventListener("click", async () => {
  try {
    await api("/auth/logout", { method: "POST", body: "{}" });
  } finally {
    showLogin();
  }
});

for (const tab of document.querySelectorAll(".tab")) {
  tab.addEventListener("click", async () => {
    for (const item of document.querySelectorAll(".tab")) item.classList.remove("active");
    tab.classList.add("active");
    for (const view of document.querySelectorAll(".view")) view.hidden = true;
    currentView = tab.dataset.view;
    byId(currentView).hidden = false;
    await loadDataView(currentView);
  });
}

byId("research-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  byId("research-error").textContent = "";
  byId("research-result").textContent = "Research is running…";
  const query = byId("research-query").value.trim();
  try {
    const result = await api("/supervisor/research/brief", {
      method: "POST",
      body: JSON.stringify({ query, max_results: 5 }),
    });
    byId("research-result").textContent = JSON.stringify(result, null, 2);
  } catch (error) {
    byId("research-result").textContent = "No research brief was produced.";
    byId("research-error").textContent = error.message || "Research request failed.";
  }
});

restoreSession();

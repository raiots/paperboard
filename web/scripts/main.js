import { getConfig, getHealth, getStatus } from "./api.js";

const elementIds = [
  "active-scene",
  "connection-label",
  "connection-pill",
  "default-refresh",
  "min-refresh",
  "mode-pill",
  "provider-count",
  "resolution-label",
  "scene-state",
  "schedule-count",
  "server-endpoint",
  "service-status",
  "timezone",
  "uptime",
  "version-pill",
];

const elements = new Map(
  elementIds.map((id) => [id, document.getElementById(id)]),
);

function setText(id, value) {
  const element = elements.get(id);
  if (element) {
    element.textContent = value;
  }
}

function setConnection(state, label) {
  const pill = elements.get("connection-pill");
  if (pill) {
    pill.dataset.state = state;
  }
  setText("connection-label", label);
}

function formatSeconds(totalSeconds) {
  if (totalSeconds < 60) {
    return `${Math.floor(totalSeconds)} sec`;
  }
  const minutes = Math.floor(totalSeconds / 60);
  if (minutes < 60) {
    return `${minutes} min`;
  }
  const hours = Math.floor(minutes / 60);
  return `${hours} hr ${minutes % 60} min`;
}

function renderStatus(status) {
  const resolution = status.resolution ?? {};
  setText("mode-pill", status.mode ?? "unknown");
  setText("resolution-label", `${resolution.width ?? "?"} × ${resolution.height ?? "?"}`);
  setText("min-refresh", formatSeconds(status.min_refresh_interval_seconds ?? 0));
  setText("default-refresh", formatSeconds(status.default_refresh_interval_seconds ?? 0));
  setText("active-scene", status.active_scene ?? "None assigned");
  setText("scene-state", status.scene_state ?? "unknown");
  setText("uptime", formatSeconds(status.uptime_seconds ?? 0));
}

function renderConfig(config) {
  const server = config.server ?? {};
  const providers = config.providers ?? {};
  const schedule = Array.isArray(config.schedule) ? config.schedule : [];
  setText("server-endpoint", `${server.host ?? "?"}:${server.port ?? "?"}`);
  setText("timezone", config.timezone ?? "unknown");
  setText("schedule-count", String(schedule.length));
  setText("provider-count", String(Object.keys(providers).length));
}

async function loadDashboard() {
  setConnection("connecting", "Connecting");
  const [health, status, config] = await Promise.allSettled([
    getHealth(),
    getStatus(),
    getConfig(),
  ]);

  if (status.status === "fulfilled") {
    renderStatus(status.value);
  }
  if (config.status === "fulfilled") {
    renderConfig(config.value);
  }
  if (health.status === "fulfilled") {
    setText("service-status", health.value.status ?? "ok");
    setText("version-pill", `v${health.value.version ?? "unknown"}`);
  }

  const failed = [health, status, config].some((result) => result.status === "rejected");
  if (failed) {
    setConnection("error", "Partial data");
    setText("service-status", "degraded");
    return;
  }
  setConnection("ok", "Connected");
}

void loadDashboard();

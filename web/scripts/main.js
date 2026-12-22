import { getConfig, getHealth, getStatus, refreshDisplay } from "./api.js";

const preview = document.getElementById("preview-image");
const placeholder = document.getElementById("preview-placeholder");
const button = document.getElementById("refresh-button");

function setText(id, value) {
  document.getElementById(id).textContent = value;
}

function setConnection(state, label) {
  document.getElementById("connection-pill").dataset.state = state;
  setText("connection-label", label);
}

function hidePreview(message) {
  preview.hidden = true;
  delete preview.dataset.hash;
  placeholder.hidden = false;
  placeholder.textContent = message;
}

preview.addEventListener("load", () => {
  placeholder.hidden = true;
  preview.hidden = false;
});
preview.addEventListener("error", () => hidePreview("Could not load the preview."));

function renderPreview(status, reload) {
  if (!status.preview_available) {
    hidePreview("No frame yet. Select Refresh to display the welcome card.");
    if (status.last_error) setText("refresh-feedback", status.last_error);
    return;
  }
  if (reload || preview.dataset.hash !== status.last_frame_hash) {
    preview.dataset.hash = status.last_frame_hash;
    preview.src = `/api/v1/preview?t=${Date.now()}`;
  }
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

function renderStatus(status, reload = false) {
  renderPreview(status, reload);
  const last = status.last_refresh_at;
  setText("last-refresh", last ? new Date(last).toLocaleTimeString() : "Never");
  setText("refresh-count", String(status.refresh_count));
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

async function loadDashboard(reload = false) {
  const [health, status, config] = await Promise.allSettled([
    getHealth(),
    getStatus(),
    getConfig(),
  ]);

  if (status.status === "fulfilled") {
    renderStatus(status.value, reload);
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

function feedback(result) {
  switch (result.status) {
    case "displayed": return "Welcome card displayed.";
    case "skipped_duplicate": return "Frame unchanged. Refresh skipped.";
    case "rate_limited": return `Try again in ${Math.ceil(result.retry_after_seconds)} seconds.`;
    default: return result.error || "Refresh failed.";
  }
}

button.addEventListener("click", async () => {
  button.disabled = true;
  setText("refresh-feedback", "Refreshing…");
  try {
    const result = await refreshDisplay();
    setText("refresh-feedback", feedback(result));
  } catch {
    setText("refresh-feedback", "Refresh request failed. Check the connection.");
  } finally {
    await loadDashboard(true);
    button.disabled = false;
  }
});

async function monitor() {
  if (!document.hidden && !button.disabled) {
    await loadDashboard();
  }
  window.setTimeout(monitor, 15000);
}

void monitor();

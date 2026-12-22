const jsonHeaders = {
  Accept: "application/json",
};

const DEFAULT_TIMEOUT_MS = 15000;
const REFRESH_TIMEOUT_MS = 60000;

async function fetchJson(path, method = "GET", timeoutMs = DEFAULT_TIMEOUT_MS) {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(path, {
      method,
      headers: jsonHeaders,
      signal: controller.signal,
    });
    if (!response.ok) {
      throw new Error(`Request failed: ${response.status}`);
    }
    return await response.json();
  } finally {
    window.clearTimeout(timer);
  }
}

export function getHealth() {
  return fetchJson("/health");
}

export function getStatus() {
  return fetchJson("/api/v1/status");
}

export function getConfig() {
  return fetchJson("/api/v1/config");
}

export function refreshDisplay() {
  return fetchJson("/api/v1/refresh", "POST", REFRESH_TIMEOUT_MS);
}

const jsonHeaders = {
  Accept: "application/json",
};

async function fetchJson(path) {
  const response = await fetch(path, { headers: jsonHeaders });
  if (!response.ok) {
    throw new Error(`Request failed: ${response.status}`);
  }
  return response.json();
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

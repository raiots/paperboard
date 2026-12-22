import { getConfig, getProviders, getScenes, getStatus, getUploads } from "./api.js";

export async function snapshot(page) {
  const sources = {
    dashboard: { status: getStatus, providers: getProviders, scenes: getScenes },
    content: { history: getUploads },
    scenes: { scenes: getScenes, config: getConfig },
    settings: { providers: getProviders, config: getConfig },
  };
  const entries = await Promise.all(Object.entries(sources[page]).map(async ([key, load]) =>
    [key, await load()]));
  return Object.fromEntries(entries);
}

export function connection(online) {
  const label = document.querySelector("#connection");
  label.textContent = online ? "Connected" : "Disconnected";
  label.dataset.online = online;
}

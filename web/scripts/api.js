const base = "/api/v1";

async function request(path, method = "GET", data) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), method === "GET" ? 15000 : 60000);
  const multipart = data instanceof FormData;
  try {
    const response = await fetch(base + path, {
      method,
      headers: data && !multipart ? { "Content-Type": "application/json" } : {},
      body: multipart ? data : JSON.stringify(data),
      signal: controller.signal,
    });
    const payload = await response.json();
    if (!response.ok) {
      const detail = payload.detail;
      const reason = Array.isArray(detail)
        ? detail.map(item => item.loc.slice(1).join(" ") + " — " + item.msg).join(". ")
        : detail;
      throw new Error(reason || `Request failed (${response.status})`);
    }
    return payload;
  } catch (error) {
    if (controller.signal.aborted) throw new Error("Request timed out. Check the display status.");
    throw error;
  } finally {
    clearTimeout(timer);
  }
}

const scenePath = name => "/scenes/" + encodeURIComponent(name);
export const previewUrl = name => base + (name ? scenePath(name) : "") + "/preview";
export const getStatus = () => request("/status");
export const getConfig = () => request("/config");
export const getProviders = () => request("/providers");
export const getScenes = () => request("/scenes");
export const getUploads = () => request("/uploads");
export const refresh = () => request("/refresh", "POST");
export const resume = () => request("/resume", "POST");
export const show = scene => request("/scene", "POST", { scene });
export const display = data => request("/display", "POST", data);
export const upload = form => request("/upload", "POST", form);
export const configure = data => request("/config", "PUT", data);
export const enable = (name, enabled) => request(scenePath(name) + "/enabled", "POST", { enabled });

import * as api from "../api.js";
import { connection, snapshot } from "../state.js";
import {
  button, el, eyebrow, facts, feedback, note, perform, receipt, row, stack, stamp, titleCase,
} from "../utils/dom.js";

function frame() {
  const image = el("img");
  image.alt = "Current PaperBoard frame";
  const placeholder = note("Waiting for the first display refresh.");
  const label = eyebrow("Frame preview");
  const screen = el("div", "screen", image, placeholder);
  const panel = el("section", "panel stack preview",
    row(label, el("span", "mono", "600 × 400")), screen);
  image.addEventListener("error", () => {
    image.hidden = true;
    placeholder.hidden = false;
    placeholder.textContent = "Preview unavailable. Waiting for a frame.";
    delete image.dataset.frame;
  });
  image.addEventListener("load", () => {
    image.hidden = false;
    placeholder.hidden = true;
  });
  function update(status) {
    label.textContent = status.pending_refresh ? "Pending preview" : "Frame preview";
    if (!status.preview_available) {
      image.hidden = true;
      image.removeAttribute("src");
      delete image.dataset.frame;
      placeholder.hidden = false;
      return;
    }
    if (status.pending_refresh || image.dataset.frame !== status.last_frame_hash) {
      image.dataset.frame = status.pending_refresh ? "pending" : status.last_frame_hash;
      image.src = api.previewUrl() + "?v=" + Date.now();
    }
  }
  return { panel, update };
}

function providers(items) {
  if (!items.length) return note("No active providers.");
  return el("div", "provider-list", ...items.map(item =>
    el("div", "provider", el("strong", "", titleCase(item.name)),
      el("span", "badge " + (item.ok ? "ok" : "warn"), item.ok ? "Healthy" : "Degraded"),
      note(item.message || "—"), el("span", "mono", stamp(item.updated_at)))));
}

function schedule(status) {
  if (!status.temporary_expires_at) return titleCase(status.scene_state);
  const seconds = Math.max(0, Math.ceil((Date.parse(status.temporary_expires_at) - Date.now()) / 1000));
  return `Temporary · ${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
}

function monitor(signal, controls, update, tick) {
  let loading = false, generation = 0;
  async function reload() {
    const id = ++generation;
    loading = true;
    try {
      const data = await snapshot("dashboard");
      if (!signal.aborted && id === generation) {
        connection(true);
        update(data);
      }
    } catch {
      if (!signal.aborted && id === generation) connection(false);
    } finally {
      if (id === generation) loading = false;
    }
  }

  const timer = setInterval(() => {
    if (document.hidden) return;
    if (tick() && !loading && !controls.inert) void reload();
  }, 1000);
  const poll = setInterval(() => {
    if (!document.hidden && !loading && !controls.inert) void reload();
  }, 15000);
  signal.addEventListener("abort", () => { clearInterval(timer); clearInterval(poll); });
  return reload;
}

export function dashboard(initial, signal) {
  const preview = frame();
  const summary = stack();
  const output = feedback();
  const switches = el("div", "actions pills");
  const strip = el("section", "panel stack");
  const automatic = button("Resume Auto", () => act(api.resume));
  const controls = el("section", "panel stack controls", summary,
    el("div", "actions", button("Refresh Now", () => act(api.refresh), "primary"), automatic),
    el("div", "switcher stack", eyebrow("Quick scene switch"), switches), output);
  let status, countdown;
  const reload = monitor(signal, controls, update, () => {
    countdown.textContent = schedule(status);
    return status.temporary_expires_at && Date.parse(status.temporary_expires_at) <= Date.now();
  });

  function update(data) {
    status = data.status;
    preview.update(status);
    countdown = el("span", "", schedule(status));
    automatic.disabled = status.scene_state === "automatic";
    const next = new Date(Date.now() + status.next_attempt_seconds * 1000);
    summary.replaceChildren(row(eyebrow("Active scene"), el("span", "badge", status.mode)),
      el("h2", "scene-name", titleCase(status.active_scene)),
      facts([["Schedule", countdown], ["Last refresh", stamp(status.last_refresh_at)],
        ["Next attempt", stamp(next)], ["Frames displayed", status.refresh_count]]));
    if (status.last_error) summary.append(el("p", "error", status.last_error));
    const scenes = data.scenes.scenes;
    const key = JSON.stringify([scenes, status.active_scene]);
    if (key !== switches.dataset.key) {
      switches.dataset.key = key;
      switches.replaceChildren(...scenes.map(({ name, enabled }) => {
        const pill = button(titleCase(name), () => act(() => api.show(name), name));
        pill.disabled = !enabled;
        pill.setAttribute("aria-pressed", String(name === status.active_scene));
        return pill;
      }));
    }
    strip.replaceChildren(el("h2", "", "Data providers"), providers(data.providers));
  }

  function act(request, scene) {
    void perform(controls, output, async () => {
      const result = await request();
      await reload();
      return receipt(result, scene);
    });
  }

  update(initial);
  return stack(el("div", "columns", preview.panel, controls), strip);
}

import * as api from "../api.js";
import {
  button, el, feedback, field, input, note, perform, receipt, row, section, select, stack, submit, titleCase,
} from "../utils/dom.js";

function card(scene, onToggle) {
  const { name, description, required_providers: providers } = scene;
  const preview = el("img", "thumbnail");
  preview.alt = titleCase(name) + " preview";
  preview.src = api.previewUrl(name);
  const output = feedback();
  const show = button("Show Now", () => perform(actions, output, async () =>
    receipt(await api.show(name), name)), "primary");
  const toggle = button("", () => perform(actions, output, async () => {
    const data = await api.enable(name, !scene.enabled);
    onToggle(data.scenes);
    return scene.enabled ? "Scene enabled." : "Scene disabled.";
  }));
  toggle.setAttribute("role", "switch");
  toggle.setAttribute("aria-label", titleCase(name) + " enabled");
  const actions = row(show, toggle);
  const panel = el("article", "panel stack", preview, el("h2", "", titleCase(name)),
    note(description), el("p", "dependencies", "Providers · " + (providers.join(", ") || "None")), actions, output);

  function update(enabled) {
    scene.enabled = enabled;
    show.disabled = !enabled;
    toggle.textContent = enabled ? "Disable" : "Enable";
    toggle.setAttribute("aria-checked", String(enabled));
  }
  update(scene.enabled);
  return { panel, update };
}

function sceneLabel({ minute_start: start, minute_end: end }) {
  if (start == null || end == null) return "Scene";
  const minute = value => ":" + String(value).padStart(2, "0");
  const badge = el("span", "badge ok", `Hourly ${minute(start)}–${minute(end)}`);
  return el("span", "row", "Scene", badge);
}

function scheduleEditor({ schedule, timezone }, scenes) {
  const slots = stack();
  const output = feedback();
  const entries = new Map();
  const add = button("Add Slot", () => append({ start: "09:00", end: "17:00",
    scene: scenes.find(item => item.enabled).name }));
  function append(entry) {
    const start = input("time", entry.start.slice(0, 5), { required: true });
    const end = input("time", entry.end.slice(0, 5), { required: true });
    const scene = select(scenes.map(item => item.name), entry.scene);
    const remove = button("Remove Slot", () => {
      slots.removeChild(slot);
      entries.delete(slot);
      output.textContent = "";
    });
    const slot = el("div", "slot", field("Start", start), field("End", end),
      field(sceneLabel(entry), scene), remove);
    entries.set(slot, () => {
      if (start.value === end.value) throw new Error("Start and end must differ.");
      // Keep the rule name, priority and minute window attached to this row.
      return { ...entry, start: start.value, end: end.value, scene: scene.value };
    });
    slots.append(slot);
    output.textContent = "";
  }
  schedule.forEach(append);
  const form = el("form", "stack", slots, row(add, button("Save Schedule", null, "primary")), output);
  submit(form, output, async () => {
    await api.configure({ schedule: Array.from(entries.values(), read => read()) });
    return "Schedule saved until the service restarts.";
  });
  return section("Automatic schedule",
    note(`${timezone} · An earlier end time crosses midnight. Disabled scenes are skipped.`), form);
}

export function scenes({ scenes: { scenes: items }, config }) {
  const cards = new Map();
  const update = scenes => scenes.forEach(scene => cards.get(scene.name)?.update(scene.enabled));
  for (const item of items) cards.set(item.name, card(item, update));
  return stack(el("div", "gallery", ...Array.from(cards.values(), card => card.panel)),
    scheduleEditor(config, items));
}

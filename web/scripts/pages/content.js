import * as api from "../api.js";
import { paint, png } from "../utils/spectra6.js";
import {
  button, el, feedback, field, input, note, perform, receipt, row, section, select, stack, stamp, submit,
} from "../utils/dom.js";

function timing() {
  const minutes = input("number", 30, { min: 1, max: 35791394, required: true });
  const priority = input("number", 50, { required: true });
  const fields = el("div", "pair", field("Duration (min)", minutes), field("Priority", priority));
  const read = () => ({ duration: minutes.valueAsNumber * 60, priority: priority.valueAsNumber });
  return { fields, read };
}

function accents() {
  const choice = el("fieldset", "actions swatches", el("legend", "", "Accent"));
  for (const color of ["red", "blue", "green", "yellow", "black"]) {
    const radio = input("radio", color, { name: "accent", checked: color === "red", title: color });
    radio.setAttribute("aria-label", color);
    choice.append(radio);
  }
  return choice;
}

function message() {
  const title = input("text", "", { maxLength: 4096, placeholder: "Title" });
  const subtitle = input("text", "", { maxLength: 4096, placeholder: "Optional" });
  const text = Object.assign(el("textarea"), { rows: 5, required: true, maxLength: 4096 });
  const time = timing();
  const output = feedback();
  const form = el("form", "stack", field("Title", title), field("Subtitle", subtitle),
    field("Message", text), accents(), time.fields, button("Push Message", null, "primary"), output);
  submit(form, output, async () => receipt(await api.display({
    type: "message", title: title.value, subtitle: subtitle.value, message: text.value,
    accent: new FormData(form).get("accent"), ...time.read(),
  })));
  return section("Temporary message", form);
}

function history(items) {
  const list = el("div", "stack history");
  function update(uploads) {
    list.replaceChildren(...uploads.map(({ filename, image_id, created_at }) => {
      const output = feedback();
      const show = button("Display", () => perform(show, output, async () =>
        receipt(await api.display({ type: "custom", image_id }))));
      return stack(row(stack(el("strong", "mono", filename), note(stamp(created_at))), show), output);
    }));
    if (!uploads.length) list.append(note("Saved images will appear here."));
  }
  update(items);
  return { panel: section("Recent uploads", list), update };
}

function fileSource(picker, zone, output, signal, onChange) {
  let revision = 0;
  async function choose(file) {
    if (!file) return;
    const id = ++revision;
    onChange(null);
    output.textContent = "Reading image…";
    try {
      if (!picker.accept.split(",").includes(file.type)) throw new Error();
      const decoded = await createImageBitmap(file);
      if (signal.aborted || revision !== id) return decoded.close();
      onChange(decoded);
      output.textContent = "";
    } catch {
      if (revision === id) output.textContent = "Choose a readable PNG, JPEG or WebP image.";
    }
  }

  picker.addEventListener("change", () => choose(picker.files[0]));
  zone.addEventListener("dragover", event => {
    event.preventDefault();
    zone.classList.add("over");
  });
  zone.addEventListener("dragleave", () => zone.classList.remove("over"));
  zone.addEventListener("drop", event => {
    event.preventDefault();
    zone.classList.remove("over");
    void choose(event.dataTransfer.files[0]);
  });
}

function editor(output, signal) {
  const picker = input("file", "", { accept: "image/png,image/jpeg,image/webp" });
  const canvas = Object.assign(el("canvas"), { width: 600, height: 400, hidden: true });
  canvas.setAttribute("aria-label", "Six-color image preview");
  const prompt = stack(el("span", "upload-icon", "↑"), el("strong", "", "Choose or drop an image"),
    note("PNG, JPEG or WebP"));
  const zone = el("label", "dropzone", picker, prompt, canvas);
  picker.setAttribute("aria-label", "Choose image");
  const fit = select(["cover", "contain"], "cover");
  const x = input("range", 50);
  const y = input("range", 50);
  const dither = input("checkbox", "", { checked: true });
  const sliders = el("div", "pair", field("Horizontal crop", x), field("Vertical crop", y));
  const options = el("div", "pair", field("Fit", fit),
    el("label", "check", dither, "Floyd–Steinberg dithering"));
  const fields = stack(row(note("Spectra 6 · 600 × 400"), el("span", "inks")), zone, options, sliders);
  let image, pending, indices;

  function draw() {
    cancelAnimationFrame(pending);
    pending = undefined;
    if (!image) return;
    indices = paint(canvas, image, {
      fit: fit.value, x: x.value / 100, y: y.value / 100, dither: dither.checked,
    });
  }

  function preview() {
    sliders.hidden = fit.value !== "cover";
    cancelAnimationFrame(pending);
    pending = requestAnimationFrame(draw);
  }

  fileSource(picker, zone, output, signal, decoded => {
    image?.close();
    image = decoded;
    canvas.hidden = !image;
    prompt.hidden = Boolean(image);
    draw();
  });
  for (const control of [fit, dither, x, y]) control.addEventListener("input", preview);
  signal.addEventListener("abort", () => { cancelAnimationFrame(pending); image?.close(); });
  return { fields, exportImage() {
    if (!image) throw new Error("Choose an image first.");
    if (pending !== undefined) draw();
    return png(canvas, indices);
  } };
}

function uploader(recent, signal) {
  const output = feedback();
  const crop = editor(output, signal);
  const caption = input("text", "", { maxLength: 4096, placeholder: "Optional · added on display" });
  const time = timing();
  const display = button("Upload & Display", null, "primary");
  const form = el("form", "stack", crop.fields, field("Caption", caption), time.fields,
    el("div", "actions", display, button("Save Only")), output);
  submit(form, output, async submitter => {
    const data = new FormData();
    data.set("file", await crop.exportImage(), "paperboard.png");
    data.set("display", String(submitter === display));
    data.set("caption", caption.value);
    for (const [key, value] of Object.entries(time.read())) data.set(key, value);
    const result = await api.upload(data);
    try {
      recent.update((await api.getUploads()).uploads);
      return receipt(result);
    } catch {
      return receipt(result) + " History could not be refreshed.";
    }
  });
  return section("Image upload", form);
}

export function content({ history: data }, signal) {
  const recent = history(data.uploads);
  return stack(el("div", "columns", uploader(recent, signal), message()), recent.panel);
}

export function el(tag, className = "", ...children) {
  const node = document.createElement(tag);
  node.className = className;
  node.append(...children);
  return node;
}

export const row = (...children) => el("div", "row", ...children);
export const stack = (...children) => el("div", "stack", ...children);
export const note = text => el("p", "muted", text);
export const eyebrow = text => el("p", "eyebrow", text);
export const section = (title, ...children) => el("section", "panel stack", el("h2", "", title), ...children);
export const titleCase = name => name.charAt(0).toUpperCase() + name.slice(1);
export const stamp = date => date ? new Date(date).toLocaleString(undefined, {
  month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit",
}) : "Never";

export function facts(entries) {
  return el("dl", "facts", ...entries.map(([label, value]) =>
    row(el("dt", "", label), el("dd", "", value))));
}

export function input(type, value = "", attributes = {}) {
  return Object.assign(el("input"), { type, value }, attributes);
}

export function field(label, control) {
  return el("label", "field", label, control);
}

export function select(values, current) {
  return el("select", "", ...values.map(value => new Option(titleCase(value), value, false, value === current)));
}

export function button(text, action, style = "") {
  const node = el("button", style, text);
  node.type = action ? "button" : "submit";
  if (action) node.addEventListener("click", action);
  return node;
}

export function feedback() {
  const output = el("p", "feedback");
  output.setAttribute("role", "status");
  return output;
}

export function receipt(result, requestedScene) {
  if (requestedScene && result.expires_at) {
    return `Accepted · ${titleCase(requestedScene)} selected for after the temporary item expires at ${stamp(result.expires_at)}.`;
  }
  if (result.accepted === false) return "Rejected — a higher priority item is active.";
  if (!result.status) return "Image saved to history.";
  const parts = result.accepted ? ["Accepted"] : [];
  if (result.pending_refresh) parts.push("Queued");
  if (result.status === "displayed") parts.push("Displayed");
  if (result.status === "skipped_duplicate") parts.push("Duplicate frame skipped");
  if (result.status === "error") parts.push(result.error || "Display failed");
  if (result.status === "rate_limited") {
    parts.push(`Rate limited — retry in ${Math.ceil(result.retry_after_seconds)} s`);
    if (result.estimated_display_at) parts.push("Estimated display " + stamp(result.estimated_display_at));
    else if (result.expires_at) parts.push("Expires before the next refresh");
  }
  return parts.join(" · ");
}

export async function perform(target, output, task) {
  if (target.getAttribute("aria-busy") === "true") return;
  target.setAttribute("aria-busy", "true");
  target.inert = true;
  output.classList.remove("error");
  output.textContent = "Working…";
  try {
    output.textContent = await task();
  } catch (error) {
    output.classList.add("error");
    output.textContent = error.message;
  } finally {
    target.inert = false;
    target.removeAttribute("aria-busy");
  }
}

export function submit(form, output, task) {
  form.addEventListener("submit", event => {
    event.preventDefault();
    void perform(form, output, () => task(event.submitter));
  });
}

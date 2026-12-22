import { connection, snapshot } from "./state.js";
import { button, el, note, titleCase } from "./utils/dom.js";

export function start(pages) {
  const main = document.querySelector("main");
  let current;
  async function navigate() {
    current?.abort();
    const route = new AbortController();
    current = route;
    const hash = location.hash.slice(1);
    const name = Object.hasOwn(pages, hash) ? hash : "dashboard";
    for (const link of document.querySelectorAll("nav a")) {
      if (link.hash === "#" + name) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    }
    document.title = titleCase(name) + " · PaperBoard";
    const body = el("div", "page", note("Loading…"));
    main.replaceChildren(el("h1", "", titleCase(name)), body);
    main.focus({ preventScroll: true });
    window.scrollTo(0, 0);
    try {
      const data = await snapshot(name);
      if (route.signal.aborted) return;
      connection(true);
      body.replaceChildren(pages[name](data, route.signal));
    } catch (error) {
      if (route.signal.aborted) return;
      connection(false);
      body.replaceChildren(note(error.message), button("Retry", navigate));
    }
  }
  document.querySelector(".skip").addEventListener("click", event => {
    event.preventDefault();
    main.focus();
  });
  window.addEventListener("hashchange", navigate);
  void navigate();
}

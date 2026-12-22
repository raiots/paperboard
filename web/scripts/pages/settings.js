import { configure } from "../api.js";
import { button, el, facts, feedback, field, input, note, section, stack, submit, titleCase } from "../utils/dom.js";

function runtime({ timezone, display }, orientationFact) {
  const { mode, min_refresh_interval_seconds: min, default_refresh_interval_seconds: interval } = display;
  const zone = input("text", timezone, { required: true, placeholder: "Asia/Shanghai" });
  const minimum = input("number", min, { required: true, min: 1 });
  const normal = input("number", interval, { required: true, min: 1 });
  const orientation = el("select", "", new Option("0° · Standard", "0"),
    new Option("180° · Flipped 180°", "180"));
  orientation.value = String(display.rotation ?? 0);
  const output = feedback();
  const form = el("form", "stack", field("Time zone", zone),
    field("Minimum refresh interval (seconds)", minimum),
    field("Default refresh interval (seconds)", normal),
    field("Display orientation", orientation),
    note("Orientation persists across restarts; time zone and intervals apply until restart."),
    button("Save Settings", null, "primary"), output);
  submit(form, output, async () => {
    if (mode === "waveshare" && minimum.valueAsNumber < 180) {
      throw new Error("Waveshare requires a minimum interval of at least 180 seconds.");
    }
    if (normal.valueAsNumber < minimum.valueAsNumber) {
      throw new Error("The default interval must be at least the minimum interval.");
    }
    try {
      const saved = await configure({ timezone: zone.value.trim(), display: {
        min_refresh_interval_seconds: minimum.valueAsNumber,
        default_refresh_interval_seconds: normal.valueAsNumber,
        rotation: Number(orientation.value),
      } });
      const changed = saved.display.rotation !== (display.rotation ?? 0);
      display = saved.display;
      orientation.value = String(display.rotation);
      orientationFact.textContent = `${display.rotation}°`;
      if (changed) return "Settings saved. Screen orientation will refresh shortly.";
    } catch (error) {
      if (error.message === "Invalid runtime configuration") throw new Error("Check the IANA time zone and intervals.");
      throw error;
    }
    return "Runtime settings saved.";
  });
  return section("Runtime settings", form);
}

function hardware({ hardware: pins, width, height, mode }, orientationFact) {
  const mappings = ["rst", "power", "busy", "dc"].map(key =>
    [key.toUpperCase(), `${pins[key + "_chip"]} · line ${pins[key + "_line"]}`]);
  return section("Hardware & display", note("ROCK 3C · Spectra 6"),
    facts([["Mode", mode], ["Resolution", `${width} × ${height}`],
      ["Orientation", orientationFact],
      ["SPI bus / device", `${pins.spi_bus} / ${pins.spi_device}`], ...mappings]));
}

function configured(config, providers) {
  const names = new Set([...Object.keys(config), ...providers.map(item => item.name)]);
  const entries = [...names].map(name => {
    const live = providers.find(item => item.name === name);
    const options = config[name] || {};
    const interval = options.interval_seconds ?? options.refresh_interval_seconds;
    const status = live ? (live.ok ? "Healthy" : "Degraded") : options.enabled ? "Inactive" : "Disabled";
    const details = [options.location, interval && `Every ${interval} s`, status].filter(Boolean);
    return [titleCase(name), details.join(" · ")];
  });
  return section("Configured providers", entries.length ? facts(entries) : note("No providers configured."));
}

export function settings({ config, providers }) {
  const orientationFact = el("span", "", `${config.display.rotation ?? 0}°`);
  return stack(el("div", "columns", runtime(config, orientationFact), hardware(config.display, orientationFact)),
    configured(config.providers, providers));
}

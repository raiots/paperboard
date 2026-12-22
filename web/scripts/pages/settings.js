import { configure } from "../api.js";
import { button, el, facts, feedback, field, input, note, section, stack, submit, titleCase } from "../utils/dom.js";

function runtime({ timezone, display }) {
  const { mode, min_refresh_interval_seconds: min, default_refresh_interval_seconds: interval } = display;
  const zone = input("text", timezone, { required: true, placeholder: "Asia/Shanghai" });
  const minimum = input("number", min, { required: true, min: 1 });
  const normal = input("number", interval, { required: true, min: 1 });
  const output = feedback();
  const form = el("form", "stack", field("Time zone", zone),
    field("Minimum refresh interval (seconds)", minimum),
    field("Default refresh interval (seconds)", normal),
    note("Changes apply until the service restarts."), button("Save Settings", null, "primary"), output);
  submit(form, output, async () => {
    if (mode === "waveshare" && minimum.valueAsNumber < 180) {
      throw new Error("Waveshare requires a minimum interval of at least 180 seconds.");
    }
    if (normal.valueAsNumber < minimum.valueAsNumber) {
      throw new Error("The default interval must be at least the minimum interval.");
    }
    try {
      await configure({ timezone: zone.value.trim(), display: {
        min_refresh_interval_seconds: minimum.valueAsNumber,
        default_refresh_interval_seconds: normal.valueAsNumber,
      } });
    } catch (error) {
      if (error.message === "Invalid runtime configuration") throw new Error("Check the IANA time zone and intervals.");
      throw error;
    }
    return "Runtime settings saved.";
  });
  return section("Runtime settings", form);
}

function hardware({ hardware: pins, width, height, mode }) {
  const mappings = ["rst", "power", "busy", "dc"].map(key =>
    [key.toUpperCase(), `${pins[key + "_chip"]} · line ${pins[key + "_line"]}`]);
  return section("Hardware & display", note("ROCK 3C · Spectra 6"),
    facts([["Mode", mode], ["Resolution", `${width} × ${height}`],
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
  return stack(el("div", "columns", runtime(config), hardware(config.display)),
    configured(config.providers, providers));
}

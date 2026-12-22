import { dashboard } from "./pages/dashboard.js";
import { content } from "./pages/content.js";
import { scenes } from "./pages/scenes.js";
import { settings } from "./pages/settings.js";
import { start } from "./router.js";

start({ dashboard, content, scenes, settings });

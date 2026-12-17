// Runs HeelPlan's Python API inside the browser for the static GitHub Pages demo.
//
// Pyodide (CPython compiled to WebAssembly) loads FastAPI and Pydantic, installs the
// heelplan wheel that scripts/build_site.py put next to this file, copies data/ into
// Pyodide's in-memory file system, and builds heelplan.api.browser.BrowserApp.
// The page's api() helper then calls window.heelplanBackend instead of fetch().
(() => {
  const PYODIDE = "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/";

  const banner = document.createElement("div");
  banner.className = "demo-banner";
  banner.textContent = "Starting Python in your browser… (about 10 seconds on the first visit)";
  document.addEventListener("DOMContentLoaded", () => document.body.prepend(banner));

  function loadScript(src) {
    return new Promise((resolve, reject) => {
      const tag = document.createElement("script");
      tag.src = src;
      tag.onload = resolve;
      tag.onerror = () => reject(new Error(`Couldn't load ${src}`));
      document.head.append(tag);
    });
  }

  async function start() {
    const manifest = await (await fetch("manifest.json")).json();
    await loadScript(PYODIDE + "pyodide.js");
    const pyodide = await globalThis.loadPyodide({ indexURL: PYODIDE });
    await pyodide.loadPackage(["micropip", "pydantic", "fastapi"]);
    for (const file of manifest.data) {
      const bytes = new Uint8Array(await (await fetch("data/" + file)).arrayBuffer());
      const target = "/data/" + file;
      pyodide.FS.mkdirTree(target.slice(0, target.lastIndexOf("/")));
      pyodide.FS.writeFile(target, bytes);
    }
    const wheelUrl = new URL(manifest.wheel, location.href).href;
    await pyodide.runPythonAsync(`
import micropip
await micropip.install(${JSON.stringify(wheelUrl)}, deps=False)
from pathlib import Path
from heelplan.api.browser import BrowserApp
from heelplan.config import Settings
app = BrowserApp(Settings(environment="demo", data_dir=Path("/data"), log_level="WARNING"))
`);
    banner.textContent = "Live demo: HeelPlan's Python code is running in your browser. Sample data; not an official degree audit.";
    banner.classList.add("ready");
    return pyodide.globals.get("app");
  }

  const ready = start().catch((err) => {
    banner.textContent = "The demo couldn't start: " + err.message;
    banner.classList.add("failed");
    throw err;
  });

  window.heelplanBackend = async (path, options = {}) => {
    const app = await ready;
    const result = app.handle(options.method || "GET", path, options.body ?? null);
    const [status, text] = result.toJs();
    result.destroy();
    return new Response(text, { status, headers: { "Content-Type": "application/json" } });
  };
})();

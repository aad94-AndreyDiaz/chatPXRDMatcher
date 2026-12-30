// Exercise layout state, keyboard and pointer paths without a real browser.
// The Playwright smoke test covers actual grid geometry and canvas redraws.
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const ts = require("typescript");

function createHarness(initialPreference) {
  const properties = new Map(), storage = new Map(), frames = [];
  if (initialPreference !== undefined) storage.set("pxrd-workspace-layout-v1", JSON.stringify(initialPreference));
  let desktop = true;
  let viewport = 1440;
  const windowListeners = {};
  class Element {
    constructor() { this.dataset = {}; this.events = {}; this.attributes = {}; this.captured = new Set(); }
    addEventListener(name, handler) { this.events[name] = handler; }
    dispatch(name, event = {}) { this.events[name]?.({preventDefault() {}, ...event}); }
    setAttribute(name, value) { this.attributes[name] = value; }
    focus() {}
    setPointerCapture(id) { this.captured.add(id); }
    hasPointerCapture(id) { return this.captured.has(id); }
    releasePointerCapture(id) { this.captured.delete(id); }
  }
  const elements = Object.fromEntries([
    "analysis-workspace", "results", "workspace-width-divider", "workspace-height-divider", "reset-layout"
  ].map(id => [id, new Element()]));
  const workspace = elements["analysis-workspace"];
  Object.defineProperty(workspace, "clientWidth", {get: () => viewport - 32});
  workspace.style = {setProperty: (key, value) => properties.set(key, value),
    removeProperty: key => properties.delete(key)};
  elements["workspace-width-divider"].offsetWidth = 14;
  elements.results.getBoundingClientRect = () => ({
    width: Number.parseFloat(properties.get("--results-share") ?? "0.63") * (workspace.clientWidth - 14),
    height: Number.parseFloat(properties.get("--pane-height") ?? "1080")
  });
  const body = new Element();
  const mockedWindow = {
    matchMedia: () => ({get matches() { return desktop; }}),
    addEventListener: (name, handler) => { windowListeners[name] = handler; },
    scrollY: 0, innerHeight: 1000, scrollBy() {}
  };
  const context = vm.createContext({
    document: {getElementById: id => elements[id], body, querySelector: () => new Element()},
    window: mockedWindow,
    localStorage: {getItem: key => storage.get(key) ?? null, setItem: (key, value) => storage.set(key, value)},
    getComputedStyle: () => ({getPropertyValue: name => name === "--min-results-width" ? "440px" : "360px"}),
    requestAnimationFrame: callback => { frames.push(callback); return frames.length; },
    cancelAnimationFrame() {}, ResizeObserver: class {observe() {}}
  });
  const code = fs.readFileSync(path.join(__dirname, "../web_src/workspace.ts"), "utf8");
  vm.runInContext(ts.transpile(code) + "\nsetupWorkspaceLayout(() => {});", context);
  return {elements, props: properties, storage, body,
    viewport: (width, wide) => { viewport = width; desktop = wide; windowListeners.resize(); }};
}

test("pointer resizing adjusts width with bounds and persists", () => {
  const h = createHarness();
  const divider = h.elements["workspace-width-divider"];
  const initial = h.elements.results.getBoundingClientRect().width;
  divider.dispatch("pointerdown", {button: 0, pointerId: 1, clientX: 900});
  divider.dispatch("pointermove", {pointerId: 1, clientX: 1000});
  divider.dispatch("pointerup", {pointerId: 1});
  assert.ok(Math.abs(h.elements.results.getBoundingClientRect().width - initial - 100) < 0.001);
  assert.equal(h.body.dataset.layoutDrag, undefined);
  assert.ok(JSON.parse(h.storage.get("pxrd-workspace-layout-v1")).share > 0.63);
  divider.dispatch("keydown", {key: "End"});
  assert.ok(Math.abs(h.elements.results.getBoundingClientRect().width - (1408 - 14 - 360)) < 0.001);
  divider.dispatch("keydown", {key: "Home"});
  assert.ok(Math.abs(h.elements.results.getBoundingClientRect().width - 440) < 0.001);
});

test("height keyboard resizing and reset are independent of scientific defaults", () => {
  const h = createHarness({share: 0.67, height: 1350});
  const heightHandle = h.elements["workspace-height-divider"];
  heightHandle.dispatch("keydown", {key: "ArrowDown"});
  assert.equal(h.props.get("--pane-height"), "1398px");
  heightHandle.dispatch("keydown", {key: "Home"});
  assert.equal(h.props.get("--pane-height"), "820px");
  heightHandle.dispatch("dblclick");
  assert.equal(h.props.get("--pane-height"), undefined);
  assert.equal(h.props.get("--results-share"), "0.67fr");
  h.elements["reset-layout"].dispatch("click");
  assert.equal(h.props.get("--results-share"), "0.63fr");
  assert.equal(JSON.parse(h.storage.get("pxrd-workspace-layout-v1")).height, null);
});

test("small desktop clamps widths without discarding the preferred ratio; stacked mode preserves it", () => {
  const h = createHarness({share: 0.8, height: 1500});
  h.viewport(1100, true);
  const remaining = 1100 - 32 - 14 - h.elements.results.getBoundingClientRect().width;
  assert.ok(remaining >= 359.99);
  h.viewport(390, false);
  h.viewport(2200, true);
  assert.equal(h.props.get("--results-share"), "0.8fr");
  assert.equal(h.props.get("--pane-height"), "1500px");
});

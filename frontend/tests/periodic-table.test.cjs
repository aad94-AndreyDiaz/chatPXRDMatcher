const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");
const bundle = fs.readFileSync(path.join(__dirname, "../src/pxrd_frontend/web/assets/app.js"), "utf8");
const source = bundle.slice(bundle.indexOf("// Periodic table presentation"), bundle.indexOf("// Render returned peak traces"));
class Node {
  constructor(tag, cls = "", text = "") { this.tag = tag; this.className = cls; this.textContent = text; this.children = []; this.dataset = {}; this.style = {}; this.attributes = {}; this.listeners = {}; this.value = ""; }
  append(...nodes) { this.children.push(...nodes); }
  setAttribute(name, value) { this.attributes[name] = value; }
  addEventListener(name, callback) { this.listeners[name] = callback; }
  querySelector(selector) { return this.children.find(n => "." + n.className === selector); }
  *walk() { yield this; for (const child of this.children) yield* child.walk(); }
}
const context = vm.createContext({
  element: (tag, cls, text) => new Node(tag, cls, text),
  makeButton: (text, click) => Object.assign(new Node("button", "", text), {onclick: click}),
  updateGroupHighlight: () => {}
});
const setup = vm.runInContext(source + "\nsetupPeriodicTable", context);
test("all 118 elements, classification, toggling and typed selection are synchronized", () => {
  const required = new Node("input"), excluded = new Node("input");
  excluded.value = "C";
  const ui = setup(required, excluded);
  const nodes = [...ui.walk()];
  const cells = nodes.filter(node => node.dataset.element);
  const cell = symbol => cells.find(node => node.dataset.element === symbol);
  const toggle = nodes.find(node => node.id === "periodic-table-enabled");
  const panel = nodes.find(node => node.id === "periodic-table-panel");
  assert.equal(cells.length, 118);
  assert.equal(new Set(cells.map(node => node.dataset.element)).size, 118);
  assert.equal(new Set(cells.map(node => node.style.gridArea)).size, 118);
  assert.equal(panel.hidden, true);
  toggle.checked = true; toggle.listeners.change();
  assert.equal(panel.hidden, false);
  assert.equal(cell("C").dataset.state, "excluded");
  assert.match(cell("Fe").className, /category-transition/);
  assert.match(cell("U").className, /category-actinide/);
  cell("Fe").onclick({});
  assert.equal(required.value, "Fe");
  cell("O").oncontextmenu({preventDefault() {}});
  assert.equal(excluded.value, "C, O");
  cell("Fe").onclick({ctrlKey: true});
  assert.equal(required.value, "");
  assert.equal(excluded.value, "C, Fe, O");
  cell("Fe").onclick({ctrlKey: true});
  assert.equal(excluded.value, "C, O");
  toggle.checked = false; toggle.listeners.change();
  assert.equal(panel.hidden, true);
  required.value = "cu Fe"; required.listeners.input();
  assert.equal(cell("Cu").dataset.state, "required");
  assert.equal(cell("Fe").dataset.state, "required");
  toggle.checked = true; toggle.listeners.change();
  assert.equal(required.value, "cu Fe");
  nodes.find(node => node.textContent === "Clear all").onclick();
  assert.equal(required.value, "");
  assert.equal(excluded.value, "");
  assert.equal(cell("O").dataset.state, "neutral");
});

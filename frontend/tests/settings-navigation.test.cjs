// Test both scrollable ancestors, with synthetic geometry matching a
// normal-height or expanded workspace. Chromium smoke tests cover the DOM.
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const ts = require("typescript");

function harness({clientHeight, scrollHeight, pageY = 0, sticky = true}) {
  const viewportHeight = 800, panelTop = 220, navHeight = 60;
  let inner = 0;
  const window = {
    innerHeight: viewportHeight,
    scrollBy: ({top}) => { pageY = Math.max(0, Math.min(2600, pageY + top)); },
  };
  const fields = {
    clientHeight, scrollHeight,
    get scrollTop() { return inner; },
    set scrollTop(value) { inner = Math.max(0, Math.min(scrollHeight - clientHeight, value)); },
    getBoundingClientRect: () => ({top: panelTop - pageY, bottom: panelTop - pageY + clientHeight})
  };
  const nav = {
    getBoundingClientRect: () => {
      const top = sticky ? Math.max(0, panelTop - navHeight - pageY) : panelTop - navHeight - pageY;
      return {top, bottom: top + navHeight, height: navHeight};
    }
  };
  const section = (id, offset) => {
    const node = {id,
      getBoundingClientRect: () => {
        const top = panelTop + offset - inner - pageY;
        return {top, bottom: top + 48};
      },
      querySelector: () => null
    };
    return node;
  };
  const sections = [section("reference-data", 0), section("parallel-processing", 300),
    section("instrument-matching", 510), section("subclass-guards", 900),
    section("composition-settings", 1100), section("perturbation", 1340),
    section("output-paths", 1580)];
  const ctx = vm.createContext({
    window, getComputedStyle: el => el === nav ? {position: sticky ? "sticky" : "static"} : {overflowY: "auto"},
    fields, nav, sections
  });
  vm.runInContext(ts.transpile(fs.readFileSync(path.join(__dirname, "../web_src/settings-navigation.ts"), "utf8")), ctx);
  const invoke = (index) => vm.runInContext(`revealSettingsSection(fields, nav, sections[${index}]);`, ctx);
  const active = (preferred) => vm.runInContext(`currentSettingsSection(sections, fields, nav, ${JSON.stringify(preferred)})`, ctx);
  const visible = (index) => vm.runInContext(`settingsHeadingVisible(sections[${index}], fields, nav)`, ctx);
  return {invoke, active, visible, fields, nav, sections, pageY: () => pageY};
}

test("a regular settings pane scrolls internally to the selected group", () => {
  const h = harness({clientHeight: 500, scrollHeight: 1800});
  h.invoke(2);
  assert.equal(h.fields.scrollTop, 498);
  assert.equal(h.pageY(), 0);
  assert.equal(h.active("instrument-matching"), "instrument-matching");
  assert.ok(h.visible(2));
});
test("expanded panels without inner overflow use page scrolling for every section", () => {
  const h = harness({clientHeight: 2200, scrollHeight: 1800});
  for (const index of [6, 4, 1, 5, 0, 3, 2]) {
    h.invoke(index);
    assert.equal(h.fields.scrollTop, 0);
    assert.ok(h.visible(index), h.sections[index].id);
    assert.equal(h.active(h.sections[index].id), h.sections[index].id);
    assert.ok(h.sections[index].getBoundingClientRect().top >= h.nav.getBoundingClientRect().bottom);
  }
});
test("a partially scrollable tall pane scrolls both levels and handles its last group", () => {
  const h = harness({clientHeight: 1000, scrollHeight: 1800});
  h.invoke(6);
  assert.equal(h.fields.scrollTop, 800);
  assert.ok(h.pageY() > 0);
  assert.ok(h.visible(6));
  assert.equal(h.active("output-paths"), "output-paths");
  h.invoke(0);
  assert.equal(h.fields.scrollTop, 0);
  assert.ok(h.visible(0));
  assert.equal(h.active("reference-data"), "reference-data");
});
test("stacked mobile layout navigates without an inner scroll or sticky bar", () => {
  const h = harness({clientHeight: 1800, scrollHeight: 1800, sticky: false});
  h.invoke(6);
  assert.ok(h.pageY() > 0);
  assert.ok(h.visible(6));
  assert.equal(h.active("output-paths"), "output-paths");
});

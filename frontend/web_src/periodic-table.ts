// Periodic table presentation; the serialized values remain ordinary MatchConfig strings.
const periodicSymbols = ("H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn " +
  "Ga Ge As Se Br Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd Pm Sm Eu Gd " +
  "Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn Fr Ra Ac Th Pa U Np Pu Am Cm Bk Cf " +
  "Es Fm Md No Lr Rf Db Sg Bh Hs Mt Ds Rg Cn Nh Fl Mc Lv Ts Og").split(" ");
const periodicCategories = [
  ["alkali", "Alkali metals", "Li Na K Rb Cs Fr"],
  ["alkaline", "Alkaline earth", "Be Mg Ca Sr Ba Ra"],
  ["transition", "Transition metals", "Sc Ti V Cr Mn Fe Co Ni Cu Zn Y Zr Nb Mo Tc Ru Rh Pd Ag Cd Hf Ta W Re Os Ir Pt Au Hg Rf Db Sg Bh Hs Mt Ds Rg Cn"],
  ["post", "Post-transition metals", "Al Ga In Sn Tl Pb Bi Po Nh Fl Mc Lv"],
  ["metalloid", "Metalloids", "B Si Ge As Sb Te"],
  ["nonmetal", "Nonmetals", "H C N O P S Se"],
  ["halogen", "Halogens", "F Cl Br I At Ts"],
  ["noble", "Noble gases", "He Ne Ar Kr Xe Rn Og"],
  ["lanthanide", "Lanthanides", "La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu"],
  ["actinide", "Actinides", "Ac Th Pa U Np Pu Am Cm Bk Cf Es Fm Md No Lr"]
] as const;
const periodicPositions = [
  "H - - - - - - - - - - - - - - - - He",
  "Li Be - - - - - - - - - - B C N O F Ne",
  "Na Mg - - - - - - - - - - Al Si P S Cl Ar",
  "K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Ge As Se Br Kr",
  "Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe",
  "Cs Ba Ln Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn",
  "Fr Ra An Rf Db Sg Bh Hs Mt Ds Rg Cn Nh Fl Mc Lv Ts Og",
  "- - - La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu",
  "- - - Ac Th Pa U Np Pu Am Cm Bk Cf Es Fm Md No Lr"
];
const canonicalPeriodic = new Map(periodicSymbols.map(symbol => [symbol.toLowerCase(), symbol]));
function readElementSelection(value: string): Set<string> {
  const selected = new Set<string>();
  for (const token of value.split(/[,\s]+/)) {
    const letters = token.match(/^[A-Za-z]+/)?.[0] ?? "";
    const symbol = canonicalPeriodic.get(letters.toLowerCase());
    if (symbol) selected.add(symbol);
    else {
      const parts = letters.match(/[A-Z][a-z]?/g) ?? [];
      if (parts.join("") === letters && parts.every(part => periodicSymbols.includes(part))) {
        parts.forEach(part => selected.add(part));
      }
    }
  }
  return selected;
}
function formatElementSelection(values: Set<string>): string {
  return [...values].sort().join(", ");
}
function setupPeriodicTable(required: HTMLInputElement, excluded: HTMLInputElement): HTMLElement {
  const wrapper = element("div", "field full periodic-control");
  const enabled = element("input");
  enabled.type = "checkbox";
  enabled.id = "periodic-table-enabled";
  enabled.setAttribute("aria-controls", "periodic-table-panel");
  const toggle = element("label", "switch-field");
  toggle.htmlFor = enabled.id;
  toggle.append(enabled, element("span", "", "Enable periodic table"));
  const panel = element("div", "periodic-panel");
  panel.id = "periodic-table-panel";
  panel.hidden = true;
  const toolbar = element("div", "periodic-toolbar");
  const actionGroup = element("div", "periodic-actions");
  actionGroup.setAttribute("role", "group");
  actionGroup.setAttribute("aria-label", "Element selection action");
  let action: "required" | "excluded" = "required";
  const requireBtn = makeButton("Require", () => setAction("required"));
  const excludeBtn = makeButton("Exclude", () => setAction("excluded"));
  function setAction(value: typeof action): void {
    action = value;
    requireBtn.setAttribute("aria-pressed", String(value === "required"));
    excludeBtn.setAttribute("aria-pressed", String(value === "excluded"));
  }
  setAction("required");
  actionGroup.append(requireBtn, excludeBtn);
  const clearBtn = makeButton("Clear all", () => {
    required.value = excluded.value = "";
    refresh();
  }, "Clear all required and excluded elements");
  toolbar.append(actionGroup, clearBtn);
  const hint = element("small", "", "Choose Require or Exclude, then click an element. Click again to clear. Right-click or Ctrl-click to exclude.");
  const viewport = element("div", "periodic-scroll");
  viewport.tabIndex = 0;
  viewport.setAttribute("role", "region");
  viewport.setAttribute("aria-label", "Scrollable periodic table");
  const table = element("div", "periodic-grid");
  const buttons = new Map<string, HTMLButtonElement>();
  function choose(symbol: string, next: typeof action): void {
    const include = readElementSelection(required.value);
    const exclude = readElementSelection(excluded.value);
    const selected = next === "required" ? include : exclude;
    const other = next === "required" ? exclude : include;
    if (selected.has(symbol)) selected.delete(symbol);
    else { selected.add(symbol); other.delete(symbol); }
    required.value = formatElementSelection(include);
    excluded.value = formatElementSelection(exclude);
    refresh();
  }
  periodicPositions.forEach((row, r) => row.split(" ").forEach((symbol, c) => {
    if (symbol === "-") return;
    if (symbol === "Ln" || symbol === "An") {
      const marker = element("span", "periodic-placeholder", symbol === "Ln" ? "57–71" : "89–103");
      marker.style.gridArea = (r + 1) + " / " + (c + 1);
      table.append(marker);
      return;
    }
    const category = periodicCategories.find(entry => entry[2].split(" ").includes(symbol))!;
    const atomicNumber = periodicSymbols.indexOf(symbol) + 1;
    const cell = makeButton("", () => choose(symbol, action));
    cell.className = "periodic-element category-" + category[0];
    cell.dataset.element = symbol;
    cell.style.gridArea = (r + 1) + " / " + (c + 1);
    cell.append(element("span", "atomic-number", String(atomicNumber)),
      element("strong", "element-symbol", symbol), element("span", "element-state"));
    cell.title = symbol + " · " + category[1];
    cell.oncontextmenu = event => { event.preventDefault(); choose(symbol, "excluded"); };
    cell.onclick = event => choose(symbol, event.ctrlKey || event.metaKey ? "excluded" : action);
    buttons.set(symbol, cell);
    table.append(cell);
  }));
  viewport.append(table);
  const legend = element("div", "periodic-legend");
  for (const category of periodicCategories) {
    const item = element("span");
    item.append(element("i", "category-" + category[0]), element("span", "", category[1]));
    legend.append(item);
  }
  const summary = element("small", "periodic-summary");
  summary.setAttribute("aria-live", "polite");
  function refresh(): void {
    const include = readElementSelection(required.value), exclude = readElementSelection(excluded.value);
    for (const [symbol, cell] of buttons) {
      const state = include.has(symbol) && exclude.has(symbol) ? "conflict" :
        include.has(symbol) ? "required" : exclude.has(symbol) ? "excluded" : "neutral";
      cell.dataset.state = state;
      cell.setAttribute("aria-label", symbol + ", " + state);
      cell.setAttribute("aria-pressed", String(state !== "neutral"));
      cell.querySelector(".element-state")!.textContent = state === "required" ? "+" :
        state === "excluded" ? "−" : state === "conflict" ? "!" : "";
    }
    summary.textContent = "Required: " + (formatElementSelection(include) || "none") +
      " · Excluded: " + (formatElementSelection(exclude) || "none");
  }
  enabled.addEventListener("change", () => { panel.hidden = !enabled.checked; refresh(); updateGroupHighlight(); });
  required.addEventListener("input", refresh);
  excluded.addEventListener("input", refresh);
  panel.append(toolbar, hint, viewport, legend, summary);
  wrapper.append(toggle, panel);
  refresh();
  return wrapper;
}

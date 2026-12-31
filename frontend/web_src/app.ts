// Local UI controller. All calculations and filesystem access stay in Python.
function byId<T extends HTMLElement = HTMLElement>(id: string): T {
  const node = document.getElementById(id);
  if (!node) throw new Error("Missing interface element: " + id);
  return node as T;
}
const input = (id: string) => byId<HTMLInputElement>(id);
const select = (id: string) => byId<HTMLSelectElement>(id);
const btn = (id: string) => byId<HTMLButtonElement>(id);
function element<K extends keyof HTMLElementTagNameMap>(
  tag: K, cls = "", text?: string
): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;
  return node;
}
function makeButton(text: string, click: () => void, title?: string): HTMLButtonElement {
  const button = element("button", "", text);
  button.type = "button";
  button.onclick = click;
  if (title) {
    button.title = title;
    button.setAttribute("aria-label", title);
  }
  return button;
}
function message(text: string, kind: "error" | "success" = "error"): void {
  const node = byId("message");
  node.textContent = text;
  node.dataset.kind = kind;
  node.hidden = !text;
}
function showError(error: unknown): void { message(errorMessage(error)); }

let initial: RuntimeConfig;
let activeTab = "analysis-workspace";
let offset = 0;
let selected: number | null = null;
let selectedName = "";
let generation = -1;
let runCount = -1;
let activeRuns: MatchingRun[] = [];
let runState: RunState = "idle";
let displayed: DiffractionTrace | null = null;
let nativePickerInFlight = false;
let startInFlight = false;
let stopInFlight = false;
let currentRunGeneration = -1;
let experimentalUploadInFlight = false;
let pollInFlight: Promise<void> | undefined;
let rowsRequest = 0;
let plotRequest = 0;
let fieldsVersion = 0;
const discoveryVersions: Record<ReferenceKey, number> = {cache_file: 0};
const pageSize = 100;
const groupLinks = new Map<string, HTMLAnchorElement>();
let preferredSettingsGroup: string | null = null;
const workspaceLayout = setupWorkspaceLayout(() => {
  if (displayed && activeTab === "analysis-workspace") draw(displayed);
  updateGroupHighlight();
});

function tab(name: string): void {
  activeTab = name;
  for (const button of document.querySelectorAll<HTMLButtonElement>("[data-tab]")) {
    const current = button.dataset.tab === name;
    button.classList.toggle("active", current);
    if (current) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  }
  for (const panel of document.querySelectorAll<HTMLElement>(".panel")) {
    panel.hidden = panel.id !== name;
  }
  if (name === "analysis-workspace") { workspaceLayout.refresh(); draw(displayed); updateGroupHighlight(); }
}
for (const button of document.querySelectorAll<HTMLButtonElement>("[data-tab]")) {
  button.onclick = () => tab(button.dataset.tab ?? "analysis-workspace");
}
byId("home-link").onclick = event => {
  event.preventDefault();
  tab("analysis-workspace");
  window.scrollTo({top: 0, behavior: "auto"});
};

function highlightGroup(id: string): void {
  for (const [key, link] of groupLinks) {
    const active = id === key;
    link.classList.toggle("active", active);
    if (active) link.setAttribute("aria-current", "location");
    else link.removeAttribute("aria-current");
  }
}
function updateGroupHighlight(): void {
  if (activeTab !== "analysis-workspace" || !groupLinks.size) return;
  const fields = byId("fields"), nav = byId("section-nav");
  const sections = fieldGroups.map(group => byId(group.id));
  const current = currentSettingsSection(sections, fields, nav, preferredSettingsGroup);
  if (current === null) return;
  if (preferredSettingsGroup !== current) preferredSettingsGroup = null;
  highlightGroup(current);
}
window.addEventListener("scroll", updateGroupHighlight, {passive: true});
byId("fields").addEventListener("scroll", updateGroupHighlight, {passive: true});

function makeFields(): void {
  fieldsVersion += 1;
  const fields = byId("fields"), sectionNav = byId("section-nav");
  fields.replaceChildren();
  sectionNav.replaceChildren();
  groupLinks.clear();
  preferredSettingsGroup = null;
  for (const group of fieldGroups) {
    const section = element("section", "fieldgroup");
    section.id = group.id;
    const heading = element("h3", "", group.title);
    heading.id = group.id + "-title";
    section.setAttribute("aria-labelledby", heading.id);
    const header = element("div", "card-header"), title = element("div");
    title.append(heading, element("p", "", group.description));
    header.append(title);
    const grid = element("div", "fieldgrid");
    section.append(header, grid);
    fields.append(section);

    const anchor = element("a", "", group.title);
    anchor.href = "#" + group.id;
    anchor.onclick = event => {
      event.preventDefault();
      preferredSettingsGroup = group.id;
      revealSettingsSection(fields, sectionNav, section);
      highlightGroup(group.id);
    };
    groupLinks.set(group.id, anchor);
    sectionNav.append(anchor);

    for (const field of group.fields) {
      const {key, label, fileKind: kind, note, full} = field;
      const value = key in initial.match
        ? initial.match[key]
        : initial.desktop[key as keyof DesktopSettings];
      const wrapper = element("div", "field");
      if (full) wrapper.classList.add("full");
      if (key === "perturbation_mode") {
        const mode = element("select");
        mode.id = key;
        mode.dataset.valueType = "string";
        for (const [optionValue, title] of [["range", "Symmetric range (±)"], ["single", "Single signed shift"]]) {
          const option = element("option", "", title);
          option.value = optionValue;
          mode.append(option);
        }
        mode.value = String(value);
        const modeLabel = element("label", "field-label", label);
        modeLabel.htmlFor = key;
        wrapper.append(modeLabel, mode);
        grid.append(wrapper);
        continue;
      }
      const node = element("input");
      node.id = key;
      node.dataset.valueType = typeof value;
      node.autocomplete = "off";
      node.value = value === null || value === undefined ? "" : String(value);
      const fieldLabel = element("label", "field-label", label);
      fieldLabel.htmlFor = key;
      if (typeof value === "boolean") {
        node.type = "checkbox";
        node.checked = value;
        const toggle = element("label", "switch-field");
        toggle.htmlFor = key;
        toggle.append(node, element("span", "", label));
        wrapper.append(toggle);
      } else {
        if (typeof value === "number") {
          node.type = "number";
          node.step = integerFields.has(key) ? "1" : "any";
        } else {
          node.type = "text";
        }
        wrapper.append(fieldLabel);
        if (kind) {
          node.classList.add("path-field");
          const row = element("div", "pathrow");
          const browseButton = makeButton("Browse", () => void browse(key, kind).catch(showError));
          browseButton.setAttribute("aria-label", "Browse " + label);
          browseButton.dataset.filePicker = key;
          browseButton.id = key + "-browse";
          browseButton.title = "Open operating system file picker";
          const findButton = makeButton("▶", () => void discover([key as ReferenceKey]), "Find Path in Your Computer");
          findButton.classList.add("find-button");
          findButton.setAttribute("aria-label", "Find Path in Your Computer: " + label);
          findButton.id = key + "-find";
          row.append(node, browseButton, findButton);
          const status = element("small");
          status.id = key + "-status";
          status.setAttribute("aria-live", "polite");
          node.setAttribute("aria-describedby", status.id);
          wrapper.append(row, status);
        } else {
          if (key === "mmap_dir" || key.startsWith("output_")) node.classList.add("path-field");
          wrapper.append(node);
        }
        if (note) {
          const hint = element("small", "", note);
          hint.id = key + "-hint";
          node.setAttribute("aria-describedby", hint.id);
          wrapper.append(hint);
        }
      }
      grid.append(wrapper);
    }
  }
  const required = input("included_elements"), excluded = input("excluded_elements");
  required.closest(".field")!.before(setupPeriodicTable(required, excluded));
  const mode = select("perturbation_mode");
  const updatePerturbationFields = () => {
    const single = mode.value === "single";
    for (const [key, visible] of [["perturbation_range", !single], ["perturbation_count", !single],
        ["perturbation_shift", single]] as const) {
      const node = input(key);
      node.disabled = !visible;
      node.closest<HTMLElement>(".field")!.hidden = !visible;
    }
  };
  mode.addEventListener("change", updatePerturbationFields);
  updatePerturbationFields();
  fields.scrollTop = 0;
  highlightGroup(fieldGroups[0].id);
  input("experimental_file").value = initial.desktop.experimental_file;
  select("xaxis").value = initial.desktop.x_axis_mode;
  select("yaxis").value = initial.desktop.y_axis_mode;
  input("target-search").value = initial.desktop.target_search;
}

async function discover(keys: ReferenceKey[]): Promise<void> {
  const snapshot: Partial<Record<ReferenceKey, string>> = {};
  const version = fieldsVersion;
  const requestVersions: Partial<Record<ReferenceKey, number>> = {};
  for (const key of keys) {
    snapshot[key] = input(key).value;
    requestVersions[key] = ++discoveryVersions[key];
    const status = byId(key + "-status");
    status.textContent = "Finding path…";
    delete status.dataset.found;
    btn(key + "-find").disabled = true;
  }
  const relevant = (key: ReferenceKey) => fieldsVersion === version && discoveryVersions[key] === requestVersions[key];
  try {
    const found = await api<DiscoveryResult>("discover", snapshot);
    for (const key of keys) {
      if (!relevant(key)) continue;
      const status = byId(key + "-status");
      if (input(key).value !== snapshot[key]) {
        status.textContent = "Path edited manually";
        continue;
      }
      const match = found[key];
      if (!match) continue;
      if (match.path) input(key).value = match.path;
      status.textContent = match.message;
      status.dataset.found = String(Boolean(match.path));
    }
  } catch (error) {
    for (const key of keys) {
      if (relevant(key)) {
        byId(key + "-status").textContent = errorMessage(error);
        byId(key + "-status").dataset.found = "false";
      }
    }
  } finally {
    for (const key of keys) if (relevant(key)) btn(key + "-find").disabled = false;
  }
}
function discoverDefaults(): void {
  const keys: ReferenceKey[] = ["cache_file"];
  void discover(keys);
}

function collect(): StartPayload {
  const match: MatchSettings = {};
  for (const key of Object.keys(initial.match)) {
    const element = document.getElementById(key);
    if (element instanceof HTMLSelectElement) {
      match[key] = element.value;
      continue;
    }
    const node = element as HTMLInputElement | null;
    if (!node || (node.disabled && ["perturbation_range", "perturbation_count", "perturbation_shift"].includes(key))) {
      match[key] = initial.match[key];
      continue;
    }
    const type = node.dataset.valueType;
    if (type === "boolean") match[key] = node.checked;
    else if (type === "number") {
      if (!node.value.trim() || !Number.isFinite(Number(node.value))) {
        throw new Error(key.replace(/_/g, " ") + " requires a number");
      }
      match[key] = Number(node.value);
    } else match[key] = node.value;
  }
  return {match, desktop: {
    experimental_file: input("experimental_file").value,
    output_figure: input("output_figure").value,
    output_matchlist: input("output_matchlist").value,
    x_axis_mode: select("xaxis").value,
    y_axis_mode: select("yaxis").value
  }};
}

function setPickerControls(disabled: boolean): void {
  for (const button of document.querySelectorAll<HTMLButtonElement>("[data-file-picker]")) {
    button.disabled = disabled;
  }
  btn("reset").disabled = disabled;
  updateRunControls();
}

async function browse(key: string, kind: FileKind): Promise<void> {
  if (nativePickerInFlight || experimentalUploadInFlight) return;
  const field = input(key);
  nativePickerInFlight = true;
  field.disabled = true;
  setPickerControls(true);
  message("");
  try {
    const selected = await api<{path: string | null}>("pick-file", {kind, path: field.value});
    if (selected.path) {
      field.value = selected.path;
      if (kind !== "experimental") {
        // Invalidate any discovery request issued before the user's selection.
        const referenceKey = key as ReferenceKey;
        discoveryVersions[referenceKey] += 1;
        btn(key + "-find").disabled = false;
        byId(key + "-status").textContent = "Selected file";
        byId(key + "-status").dataset.found = "true";
      }
    }
  } catch (error) {
    if (kind === "experimental") {
      initial.native_file_picker = false;
      message(errorMessage(error) + " Click Browse again to use the browser's file picker.");
    } else showError(error);
  } finally {
    nativePickerInFlight = false;
    field.disabled = false;
    setPickerControls(false);
  }
}

btn("browse-experimental").onclick = () => {
  // A headless backend (Docker/HPC) has no OS window. The browser's own
  // native picker is still suitable for small experimental patterns.
  if (initial.native_file_picker) void browse("experimental_file", "experimental");
  else input("experimental-picker").click();
};
input("experimental-picker").onchange = async () => {
  const picker = input("experimental-picker");
  const file = picker.files?.[0];
  picker.value = ""; // Allow selecting the same file again after edits.
  if (!file || experimentalUploadInFlight || nativePickerInFlight) return;
  experimentalUploadInFlight = true;
  setPickerControls(true);
  input("experimental_file").disabled = true;
  message("Importing " + file.name + "…", "success");
  try {
    const imported = await importExperimental(file);
    input("experimental_file").value = imported.path;
    message("");
  } catch (error) {
    showError(error);
  } finally {
    experimentalUploadInFlight = false;
    input("experimental_file").disabled = false;
    setPickerControls(false);
  }
};

btn("reset").onclick = () => {
  makeFields();
  discoverDefaults();
  if (selected !== null) void selectRow(selected, selectedName).catch(showError);
};
btn("run").onclick = async () => {
  if (startInFlight || stopInFlight || nativePickerInFlight || experimentalUploadInFlight || isMatching()) return;
  message("");
  startInFlight = true;
  updateRunControls();
  try {
    await api<MatchingStatus>("start", collect());
    if (pollInFlight) await pollInFlight;
    tab("analysis-workspace");
    // Polling owns generation changes and clears old plots/results. Do not
    // overwrite a newer poll with a potentially stale start response.
    await poll();
  } catch (error) {
    showError(error);
  } finally {
    startInFlight = false;
    updateRunControls();
  }
};
btn("stop").onclick = async () => {
  if (stopInFlight || runState !== "running") return;
  stopInFlight = true;
  updateRunControls();
  try {
    if (pollInFlight) await pollInFlight;
    if (runState === "running") {
      await api<MatchingStatus>("stop", {generation: currentRunGeneration});
    }
    if (pollInFlight) await pollInFlight;
    await poll();
  } catch (error) {
    showError(error);
  } finally {
    stopInFlight = false;
    updateRunControls();
  }
};

function draw(trace: DiffractionTrace | null): void {
  const canvas = byId<HTMLCanvasElement>("plot");
  canvas.hidden = !trace;
  byId("empty-plot").hidden = Boolean(trace);
  if (trace && activeTab === "analysis-workspace") renderDiffraction(canvas, trace);
}
function clearPlot(): void {
  plotRequest += 1;
  selected = null;
  displayed = null;
  selectedName = "";
  byId("plot-title").textContent = "Select a result to compare patterns.";
  draw(null);
  updateFigureAvailability();
}
function updateFigureAvailability(): void {
  const run = activeRuns.find(r => String(r.id) === select("runs").value);
  btn("save-figure").disabled = selected === null && !(run && run.top > 0);
}
function clearSearch(): void {
  byId("search-summary").textContent = "";
  byId("search-hits").replaceChildren();
}
function setEmptyResults(text: string, detail: string): void {
  const empty = byId("empty-results");
  const title = empty.querySelector("strong");
  const body = empty.querySelector("p");
  if (title) title.textContent = text;
  if (body) body.textContent = detail;
  empty.hidden = false;
  byId("rows").replaceChildren();
}
function isMatching(): boolean { return runState === "running" || runState === "stopping"; }
function updateRunControls(): void {
  btn("run").disabled = startInFlight || stopInFlight || nativePickerInFlight || experimentalUploadInFlight || isMatching();
  btn("stop").disabled = startInFlight || stopInFlight || runState !== "running";
}
function poll(): Promise<void> {
  if (pollInFlight) return pollInFlight;
  pollInFlight = updateStatus().finally(() => { pollInFlight = undefined; });
  return pollInFlight;
}
function readableCount(value: number, unit: string): string {
  if (unit === "bytes") {
    const gb = value / (1024 ** 3);
    return gb >= 1 ? gb.toFixed(2) + " GiB" : (value / (1024 ** 2)).toFixed(1) + " MiB";
  }
  return value.toLocaleString() + (unit ? " " + unit : "");
}
function readableDuration(seconds: number): string {
  return Math.floor(seconds / 60) + "m " + (seconds % 60) + "s";
}
function renderProgress(status: MatchingStatus): void {
  const stage = status.stage;
  const bar = byId<HTMLProgressElement>("progress");
  const value = byId("progress-value");
  const detail = byId("progress-detail");
  const stageActive = (status.state === "running" || status.state === "stopping") && stage;
  const [run, runs, done, steps] = status.progress;
  byId("status").textContent = status.state === "running"
    ? `Run ${run}/${runs} · ${stage?.name ?? "Matching"}`
    : status.state === "stopping" ? "Stopping…" : status.state === "stopped" ? "Stopped"
    : status.state === "done" ? "Complete" : status.state === "error" ? "Failed" : "Ready";
  byId("run-dot").dataset.state = status.state;
  if (stageActive) {
    const known = stage.total !== null && stage.total > 0;
    if (known) {
      const percent = Math.min(100, Math.max(0, 100 * stage.completed / (stage.total ?? 1)));
      bar.value = percent;
      value.textContent = Math.round(percent) + "% of stage";
    } else {
      bar.removeAttribute("value");
      value.textContent = "Working…";
    }
    const counts = known
      ? readableCount(stage.completed, stage.unit) + " / " + readableCount(stage.total ?? 0, stage.unit)
      : stage.completed > 0 ? readableCount(stage.completed, stage.unit) : "";
    detail.textContent = [counts, stage.detail, readableDuration(stage.elapsed_seconds) + " in stage"].filter(Boolean).join(" · ");
    detail.hidden = false;
    return;
  }
  const fallbackPercent = status.state === "done" ? 100 : status.state === "running" && steps
    ? Math.min(100, Math.max(0, 100 * done / steps)) : 0;
  bar.value = fallbackPercent;
  value.textContent = Math.round(fallbackPercent) + "%";
  detail.hidden = true;
  detail.textContent = "";
}
async function updateStatus(): Promise<void> {
  const status = await api<MatchingStatus>("status");
  const previousState = runState;
  runState = status.state;
  currentRunGeneration = status.generation;
  updateRunControls();
  renderProgress(status);

  const logs = byId("logs");
  const text = status.logs.join("\n") || "No matching run yet.";
  if (logs.textContent !== text) logs.textContent = text;
  if (status.error && previousState !== status.state) message(status.error);

  activeRuns = status.runs;
  const reset = status.generation !== generation;
  if (reset || runCount !== status.runs.length ||
      (!status.runs.length && previousState !== status.state)) {
    const previous = select("runs").value;
    generation = status.generation;
    runCount = status.runs.length;
    if (reset) {
      clearSearch();
      clearPlot();
      rowsRequest += 1;
      offset = 0;
    }
    const runSelect = select("runs");
    runSelect.replaceChildren();
    for (const r of status.runs) {
      const option = element("option", "", `Run ${r.id + 1} · ${r.shift > 0 ? "+" : ""}${r.shift.toFixed(4)}°`);
      option.value = String(r.id);
      runSelect.append(option);
    }
    if (!reset && previous !== "" && status.runs[Number(previous)]) runSelect.value = previous;
    else { clearPlot(); offset = 0; }
    runSelect.disabled = !status.runs.length;
    updateFigureAvailability();
    btn("save-csv").disabled = !status.runs.length;
    btn("search").disabled = !status.runs.length;
    if (status.runs.length) await showRows(!reset && selected !== null);
    else {
      const busy = status.state === "running" || status.state === "stopping";
      setEmptyResults(busy ? "Matching in progress" : status.state === "stopped" ? "Run stopped" : "No matching results yet",
        busy ? "Candidate structures appear when a run completes." : status.state === "stopped"
          ? "Select an experimental pattern and start a new run." : "Choose an experimental pattern and run matching to populate the table.");
      byId("page").textContent = "No results";
      btn("previous").disabled = true;
      btn("next").disabled = true;
      clearPlot();
    }
  }
  const r = status.runs[Number(select("runs").value)];
  byId("run-summary").textContent = r
    ? `${r.structures.toLocaleString()} / ${r.total_structures.toLocaleString()} structures · ${r.seconds.toFixed(2)} s${status.state === "stopped" ? " · Batch stopped" : ""}`
    : status.state === "stopping" ? "Waiting for the engine to release resources."
    : status.state === "stopped" ? "Matching stopped. Ready for a new run."
    : status.state === "running" ? "The local engine is matching structures." : "Run a match to explore candidate structures.";
}

function syncResultColumns(): boolean {
  const target = select("kind").value === "target";
  byId("percentile-heading").hidden = !target;
  byId("candidate-table").classList.toggle("with-percentile", target);
  return target;
}

async function showRows(keep = false): Promise<void> {
  const showPercentile = syncResultColumns();
  if (!select("runs").options.length) return;
  const run = select("runs").value, kind = select("kind").value;
  const request = ++rowsRequest;
  const requestedOffset = offset;
  const data = await api<ResultPage>(query("rows", {run, kind, offset: requestedOffset, limit: pageSize}));
  if (request !== rowsRequest || run !== select("runs").value || kind !== select("kind").value) return;

  const rows = byId("rows");
  rows.replaceChildren();
  byId("empty-results").hidden = Boolean(data.rows.length);
  for (const result of data.rows) {
    const tr = element("tr");
    tr.dataset.index = String(result.structure_index);
    tr.tabIndex = 0;
    const values = [
      result.rank ?? "—", result.display_id,
      result.composition ?? "—",
      result.score == null ? "—" : result.score.toFixed(6)
    ];
    if (showPercentile) values.push(result.percentile === undefined ? "—" : result.percentile.toFixed(2) + "%");
    for (const value of values) tr.append(element("td", "", String(value)));
    tr.title = result.full_name;
    const choose = () => void selectRow(result.structure_index, result.display_id).catch(showError);
    tr.onclick = choose;
    tr.onkeydown = event => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        choose();
      }
    };
    tr.classList.toggle("selected", selected === result.structure_index);
    tr.setAttribute("aria-selected", String(selected === result.structure_index));
    rows.append(tr);
  }
  byId("page").textContent = data.total
    ? `${requestedOffset + 1}–${Math.min(requestedOffset + pageSize, data.total)} of ${data.total.toLocaleString()}`
    : "No results";
  btn("previous").disabled = requestedOffset === 0;
  btn("next").disabled = requestedOffset + pageSize >= data.total;
  if (!keep && data.rows.length) await selectRow(data.rows[0].structure_index, data.rows[0].display_id);
  if (!data.rows.length) {
    setEmptyResults("No structures in this result set", "Choose another result type or perturbation run.");
    if (!keep) clearPlot();
  }
}
async function selectRow(index: number, name: string): Promise<void> {
  selected = index;
  selectedName = name;
  const run = select("runs").value;
  const request = ++plotRequest;
  for (const row of byId("rows").querySelectorAll<HTMLTableRowElement>("tr")) {
    const active = Number(row.dataset.index) === index;
    row.classList.toggle("selected", active);
    row.setAttribute("aria-selected", String(active));
  }
  const trace = await api<DiffractionTrace>(query("plot", {
    run, index, x: select("xaxis").value, y: select("yaxis").value
  }));
  if (request === plotRequest && selected === index && select("runs").value === run) {
    displayed = trace;
    byId("plot-title").textContent = name + " · simulated vs experimental";
    draw(trace);
    updateFigureAvailability();
  }
}
select("runs").onchange = select("kind").onchange = () => {
  offset = 0;
  byId("rows").replaceChildren();
  clearPlot();
  void showRows().catch(showError);
};
btn("previous").onclick = () => {
  offset = Math.max(0, offset - pageSize);
  void showRows().catch(showError);
};
btn("next").onclick = () => {
  offset += pageSize;
  void showRows().catch(showError);
};
select("xaxis").onchange = select("yaxis").onchange = () => {
  if (selected !== null) void selectRow(selected, selectedName).catch(showError);
};

async function searchComposition(): Promise<void> {
  try {
    const result = await api<CompositionSearch>(query("search", {formula: input("target-search").value}));
    byId("search-summary").textContent = `${result.formula}: ${result.total} matches · ${result.unique} unique structures · ${result.runs} runs`;
    const box = byId("search-hits");
    box.replaceChildren();
    for (const hit of result.hits) {
      box.append(makeButton(`Run ${hit.run + 1}: ${hit.display_id}`, () => {
        select("runs").value = String(hit.run);
        offset = 0;
        void showRows(true).then(() => selectRow(hit.structure_index, hit.display_id)).catch(showError);
      }));
    }
  } catch (error) { showError(error); }
}
btn("search").onclick = () => void searchComposition();
input("target-search").addEventListener("keydown", event => {
  if (event.key === "Enter" && !btn("search").disabled) void searchComposition();
});
async function save(kind: "figure" | "csv"): Promise<void> {
  if (!select("runs").options.length) throw new Error("No result to save");
  const payload: ExportPayload = {
    run: Number(select("runs").value),
    kind,
    path: input(kind === "figure" ? "output_figure" : "output_matchlist").value,
    x_mode: select("xaxis").value,
    y_mode: select("yaxis").value
  };
  if (selected !== null) payload.index = selected;
  const result = await api<{path: string}>("save", payload);
  message("Saved: " + result.path, "success");
}
btn("save-csv").onclick = () => void save("csv").catch(showError);
btn("save-figure").onclick = () => void save("figure").catch(showError);

async function initialize(): Promise<void> {
  try {
    initial = await api<RuntimeConfig>("config");
    makeFields();
    btn("reset").disabled = false;
    btn("browse-experimental").disabled = false;
    if (initial.warnings.length) message(initial.warnings.join("\n"));
    await poll();
    discoverDefaults();
    const tick = async () => {
      try { await poll(); }
      catch (error) { showError(error); }
      finally { window.setTimeout(tick, 800); }
    };
    window.setTimeout(tick, 800);
  } catch (error) { showError(error); }
}
void initialize();

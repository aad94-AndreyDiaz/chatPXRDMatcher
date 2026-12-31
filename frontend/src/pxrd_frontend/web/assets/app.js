"use strict";
const sessionToken = document.querySelector('meta[name="pxrd-token"]')?.content;
async function api(path, body) {
    const headers = { "X-PXRD-Token": sessionToken ?? "" };
    const options = { headers };
    if (body !== undefined) {
        options.method = "POST";
        headers["Content-Type"] = "application/json";
        options.body = JSON.stringify(body);
    }
    const response = await fetch("/api/" + path, options);
    const result = await response.json();
    if (!response.ok)
        throw new Error(result.error || "Request failed");
    return result;
}
// Headless-service fallback: a browser picker cannot expose absolute paths.
// Send only the selected experimental file, never reference data.
async function importExperimental(file) {
    const response = await fetch("/api/" + query("experimental", { filename: file.name }), {
        method: "POST",
        headers: { "X-PXRD-Token": sessionToken ?? "", "Content-Type": "application/octet-stream" },
        body: file
    });
    const result = await response.json();
    if (!response.ok)
        throw new Error(result.error || "Could not import experimental pattern");
    return result;
}
function query(path, params) {
    return path + "?" + new URLSearchParams(Object.entries(params).map(([key, value]) => [key, String(value)]));
}
function errorMessage(error) {
    return error instanceof Error ? error.message : String(error);
}
const fieldGroups = [
    {
        id: "reference-data", title: "Reference data",
        description: "Self-contained diffraction and full composition data.",
        fields: [
            { key: "cache_file", label: "PXRD cache (.npz)", fileKind: "cache", full: true },
            { key: "mmap_dir", label: "Memory-mapped cache directory", full: true, note: "Blank uses the directory beside the selected cache." }
        ]
    },
    {
        id: "parallel-processing", title: "Parallel processing",
        description: "Manage the CPU workers and cache extraction.",
        fields: [
            { key: "nproc", label: "CPU worker processes" },
            { key: "ranges_per_process", label: "Ranges per process" },
            { key: "extraction_buffer_size", label: "Extraction buffer (bytes)" },
            { key: "rebuild_mmap_cache", label: "Force rebuild of memory-mapped cache", full: true }
        ]
    },
    {
        id: "instrument-matching", title: "Instrument geometry & matching",
        description: "Control diffraction geometry and scoring parameters.",
        fields: [
            { key: "wavelength", label: "Wavelength (Å)" },
            { key: "two_theta_tolerance", label: "2θ tolerance (degrees)" },
            { key: "subclass_count", label: "Subclass strata" },
            { key: "top_n", label: "Top matches" },
            { key: "intensity_match_threshold", label: "Intensity threshold" },
            { key: "intensity_quality_near", label: "Intensity quality (near)" },
            { key: "intensity_quality_floor", label: "Intensity quality (floor)" },
            { key: "intensity_quality_decay", label: "Intensity quality decay" },
            { key: "missing_peak_penalty", label: "Missing-peak penalty" }
        ]
    },
    {
        id: "subclass-guards", title: "Subclass guards",
        description: "Cap subclass weights and penalize unmatched simulated peaks. The intensity cutoff lowers to the weakest observed peak.",
        fields: [
            { key: "subclass_max_share", label: "Maximum subclass share" },
            { key: "extra_peak_penalty", label: "Unexplained-peak penalty" },
            { key: "extra_peak_min_intensity", label: "Simulated intensity cutoff (ceiling)" },
            { key: "shared_peak_credit", label: "Shared peak credit (0 = unique)" }
        ]
    },
    {
        id: "composition-settings", title: "Composition",
        description: "Filter using embedded formulas; known targets use full formulas, guesses use reduced ratios.",
        fields: [
            { key: "included_elements", label: "Required elements (optional)", full: true, note: "Every listed element must be present." },
            { key: "excluded_elements", label: "Excluded elements", full: true, note: "Any listed element removes a candidate. Separate symbols with spaces or commas." },
            { key: "target_composition_known", label: "Known target composition" },
            { key: "target_composition", label: "Target formula" },
            { key: "compositional_guess_enabled", label: "Enable compositional guess" },
            { key: "compositional_guess_composition", label: "Guess formula" }
        ]
    },
    {
        id: "perturbation", title: "Perturbation",
        description: "Apply one signed 2θ shift or compare a symmetric range of shifts.",
        fields: [
            { key: "perturbation_enabled", label: "Enable perturbation experiments", full: true },
            { key: "perturbation_mode", label: "Shift mode", full: true },
            { key: "perturbation_range", label: "Maximum 2θ shift (± degrees)" },
            { key: "perturbation_count", label: "Number of runs" },
            { key: "perturbation_shift", label: "Signed 2θ shift (degrees)", full: true,
                note: "Positive shifts right; negative shifts left. Exactly one run." }
        ]
    },
    {
        id: "output-paths", title: "Output paths",
        description: "Set the destinations for graphical and CSV reports.",
        fields: [
            { key: "output_figure", label: "Output PNG", full: true, note: "Blank saves the figure alongside the experiment." },
            { key: "output_matchlist", label: "Output CSV", full: true, note: "Blank saves the match list alongside the experiment." }
        ]
    }
];
const integerFields = new Set(["nproc", "ranges_per_process", "extraction_buffer_size", "subclass_count", "top_n", "perturbation_count"]);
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
];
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
function readElementSelection(value) {
    const selected = new Set();
    for (const token of value.split(/[,\s]+/)) {
        const letters = token.match(/^[A-Za-z]+/)?.[0] ?? "";
        const symbol = canonicalPeriodic.get(letters.toLowerCase());
        if (symbol)
            selected.add(symbol);
        else {
            const parts = letters.match(/[A-Z][a-z]?/g) ?? [];
            if (parts.join("") === letters && parts.every(part => periodicSymbols.includes(part))) {
                parts.forEach(part => selected.add(part));
            }
        }
    }
    return selected;
}
function formatElementSelection(values) {
    return [...values].sort().join(", ");
}
function setupPeriodicTable(required, excluded) {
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
    let action = "required";
    const requireBtn = makeButton("Require", () => setAction("required"));
    const excludeBtn = makeButton("Exclude", () => setAction("excluded"));
    function setAction(value) {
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
    const buttons = new Map();
    function choose(symbol, next) {
        const include = readElementSelection(required.value);
        const exclude = readElementSelection(excluded.value);
        const selected = next === "required" ? include : exclude;
        const other = next === "required" ? exclude : include;
        if (selected.has(symbol))
            selected.delete(symbol);
        else {
            selected.add(symbol);
            other.delete(symbol);
        }
        required.value = formatElementSelection(include);
        excluded.value = formatElementSelection(exclude);
        refresh();
    }
    periodicPositions.forEach((row, r) => row.split(" ").forEach((symbol, c) => {
        if (symbol === "-")
            return;
        if (symbol === "Ln" || symbol === "An") {
            const marker = element("span", "periodic-placeholder", symbol === "Ln" ? "57–71" : "89–103");
            marker.style.gridArea = (r + 1) + " / " + (c + 1);
            table.append(marker);
            return;
        }
        const category = periodicCategories.find(entry => entry[2].split(" ").includes(symbol));
        const atomicNumber = periodicSymbols.indexOf(symbol) + 1;
        const cell = makeButton("", () => choose(symbol, action));
        cell.className = "periodic-element category-" + category[0];
        cell.dataset.element = symbol;
        cell.style.gridArea = (r + 1) + " / " + (c + 1);
        cell.append(element("span", "atomic-number", String(atomicNumber)), element("strong", "element-symbol", symbol), element("span", "element-state"));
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
    function refresh() {
        const include = readElementSelection(required.value), exclude = readElementSelection(excluded.value);
        for (const [symbol, cell] of buttons) {
            const state = include.has(symbol) && exclude.has(symbol) ? "conflict" :
                include.has(symbol) ? "required" : exclude.has(symbol) ? "excluded" : "neutral";
            cell.dataset.state = state;
            cell.setAttribute("aria-label", symbol + ", " + state);
            cell.setAttribute("aria-pressed", String(state !== "neutral"));
            cell.querySelector(".element-state").textContent = state === "required" ? "+" :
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
// Render returned peak traces locally with the original axis and intensity data.
function renderDiffraction(canvas, trace) {
    const ctx = canvas.getContext("2d");
    if (!ctx)
        return;
    // CSS determines the plot's displayed dimensions; use those dimensions
    // for its backing buffer so splitter drags never stretch the rendered axes.
    const w = canvas.clientWidth || 600;
    const h = canvas.clientHeight || 330;
    const dpr = Math.min(window.devicePixelRatio || 1, 3);
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, w, h);
    let min = Infinity, max = -Infinity;
    for (const series of [trace.simulated, trace.experimental]) {
        for (const x of series.x) {
            if (!Number.isFinite(x))
                continue;
            min = Math.min(min, x);
            max = Math.max(max, x);
        }
    }
    if (!Number.isFinite(min) || !Number.isFinite(max))
        return;
    if (min === max) {
        min -= 1;
        max += 1;
    }
    const pad = (max - min) * .025;
    min -= pad;
    max += pad;
    const left = w < 650 ? 55 : 70;
    const right = w - 21;
    const graphHeight = (h - 128) / 2;
    const xPixel = (v) => left + (right - left) * (v - min) / (max - min);
    const plots = [
        { key: "simulated", label: "Simulated pattern", color: "#175eac" },
        { key: "experimental", label: "Experimental pattern", color: "#16806c" }
    ];
    for (const [index, { key, label, color }] of plots.entries()) {
        const top = 36 + index * (graphHeight + 46);
        const base = top + graphHeight;
        ctx.fillStyle = color;
        ctx.fillRect(left, top - 22, 12, 3);
        ctx.font = "600 13px system-ui, sans-serif";
        ctx.fillStyle = "#34475a";
        ctx.fillText(label, left + 19, top - 15);
        ctx.font = "11px system-ui, sans-serif";
        ctx.textAlign = "right";
        for (const y of [0, 25, 50, 75, 100]) {
            const yy = base - y * graphHeight / 105;
            ctx.strokeStyle = "#e4eaf0";
            ctx.beginPath();
            ctx.moveTo(left, yy);
            ctx.lineTo(right, yy);
            ctx.stroke();
            ctx.fillStyle = "#637589";
            ctx.fillText(String(y), left - 8, yy + 4);
        }
        ctx.textAlign = "left";
        ctx.strokeStyle = color;
        ctx.lineWidth = 1.2;
        ctx.beginPath();
        const series = trace[key];
        for (let i = 0; i < series.x.length; i++) {
            const x = series.x[i], y = series.y[i];
            if (!Number.isFinite(x) || !Number.isFinite(y))
                continue;
            ctx.moveTo(xPixel(x), base);
            ctx.lineTo(xPixel(x), base - y * graphHeight / 105);
        }
        ctx.stroke();
        ctx.lineWidth = 1;
        ctx.strokeStyle = "#aebdcb";
        ctx.beginPath();
        ctx.moveTo(left, top);
        ctx.lineTo(left, base);
        ctx.lineTo(right, base);
        ctx.stroke();
        if (index === 1) {
            ctx.fillStyle = "#637589";
            ctx.textAlign = "center";
            const ticks = w < 650 ? 4 : 7;
            for (let i = 0; i <= ticks; i++) {
                const v = min + (max - min) * i / ticks;
                ctx.fillText(v.toFixed(2), xPixel(v), base + 18);
            }
            ctx.font = "600 12px system-ui, sans-serif";
            ctx.fillText(trace.x_label, left + (right - left) / 2, base + 37);
            ctx.textAlign = "left";
        }
    }
    ctx.save();
    ctx.translate(12, (h - 15) / 2);
    ctx.rotate(-Math.PI / 2);
    ctx.fillStyle = "#637589";
    ctx.font = "600 12px system-ui, sans-serif";
    ctx.textAlign = "center";
    ctx.fillText(trace.y_label, 0, 0);
    ctx.restore();
}
// Responsive, keyboard-accessible workspace splitters. Layout preferences
// are local presentation state and never change scientific matching settings.
const WORKSPACE_LAYOUT_KEY = "pxrd-workspace-layout-v1";
const DEFAULT_RESULTS_SHARE = 0.63;
const MIN_WORKSPACE_HEIGHT = 820;
const MAX_WORKSPACE_HEIGHT = 3000;
const DESKTOP_WORKSPACE = "(min-width: 1001px)";
function clampLayout(value, min, max) {
    return Math.min(max, Math.max(min, value));
}
function loadLayout() {
    try {
        const saved = JSON.parse(localStorage.getItem(WORKSPACE_LAYOUT_KEY) ?? "null");
        return {
            share: typeof saved?.share === "number" && Number.isFinite(saved.share)
                ? clampLayout(saved.share, 0.1, 0.9) : DEFAULT_RESULTS_SHARE,
            height: typeof saved?.height === "number" && Number.isFinite(saved.height)
                ? clampLayout(saved.height, MIN_WORKSPACE_HEIGHT, MAX_WORKSPACE_HEIGHT) : null
        };
    }
    catch {
        return { share: DEFAULT_RESULTS_SHARE, height: null };
    }
}
function setupWorkspaceLayout(onResize) {
    const workspace = document.getElementById("analysis-workspace");
    const results = document.getElementById("results");
    const widthHandle = document.getElementById("workspace-width-divider");
    const heightHandle = document.getElementById("workspace-height-divider");
    const reset = document.getElementById("reset-layout");
    const desktop = window.matchMedia(DESKTOP_WORKSPACE);
    let preferences = loadLayout();
    let frame = 0;
    function redraw() {
        if (frame)
            return;
        frame = requestAnimationFrame(() => {
            frame = 0;
            onResize();
        });
    }
    function save() {
        try {
            localStorage.setItem(WORKSPACE_LAYOUT_KEY, JSON.stringify(preferences));
        }
        catch { /* optional */ }
    }
    function widthMetrics() {
        if (!desktop.matches || !workspace.clientWidth)
            return null;
        const css = getComputedStyle(workspace);
        const available = workspace.clientWidth - widthHandle.offsetWidth;
        const min = parseFloat(css.getPropertyValue("--min-results-width")) || 440;
        const max = available - (parseFloat(css.getPropertyValue("--min-settings-width")) || 360);
        return available > 0 && max >= min ? { available, min, max } : null;
    }
    function refresh() {
        const metrics = widthMetrics();
        if (metrics) {
            const displayedWidth = clampLayout(preferences.share * metrics.available, metrics.min, metrics.max);
            const share = displayedWidth / metrics.available;
            workspace.style.setProperty("--results-share", `${share}fr`);
            workspace.style.setProperty("--settings-share", `${1 - share}fr`);
            widthHandle.setAttribute("aria-valuemin", String(Math.round(metrics.min / metrics.available * 100)));
            widthHandle.setAttribute("aria-valuemax", String(Math.round(metrics.max / metrics.available * 100)));
            widthHandle.setAttribute("aria-valuenow", String(Math.round(share * 100)));
            widthHandle.setAttribute("aria-valuetext", `${Math.round(share * 100)}% results, ${Math.round((1 - share) * 100)}% settings`);
        }
        if (preferences.height !== null) {
            workspace.style.setProperty("--pane-height", `${preferences.height}px`);
        }
        else {
            workspace.style.removeProperty("--pane-height");
        }
        if (metrics) {
            // The CSS default may exceed 1080px on a tall display.
            const height = Math.round(results.getBoundingClientRect().height);
            heightHandle.setAttribute("aria-valuemax", String(Math.max(MAX_WORKSPACE_HEIGHT, height)));
            heightHandle.setAttribute("aria-valuenow", String(height));
            heightHandle.setAttribute("aria-valuetext", `${height} pixels high`);
        }
        redraw();
    }
    function setWidth(pixels) {
        const metrics = widthMetrics();
        if (!metrics)
            return;
        preferences.share = clampLayout(pixels, metrics.min, metrics.max) / metrics.available;
        refresh();
    }
    function setHeight(pixels) {
        preferences.height = Math.round(clampLayout(pixels, MIN_WORKSPACE_HEIGHT, MAX_WORKSPACE_HEIGHT));
        refresh();
    }
    function resetLayout() {
        preferences = { share: DEFAULT_RESULTS_SHARE, height: null };
        refresh();
        save();
    }
    // Pointer capture keeps resize working even when the cursor leaves a handle.
    // Height dragging scrolls the page at its edges, so the lower handle can
    // lengthen the workspace beyond the current viewport.
    function bindDrag(handle, axis) {
        let drag = null;
        let scrollFrame = 0;
        function update() {
            if (!drag)
                return;
            const position = drag.client + (axis === "height" ? window.scrollY : 0);
            const size = drag.size + position - drag.start;
            if (axis === "width")
                setWidth(size);
            else
                setHeight(size);
        }
        function scrollAtEdge() {
            scrollFrame = 0;
            if (!drag || axis !== "height")
                return;
            const edge = 48;
            const speed = drag.client > window.innerHeight - edge
                ? Math.max(1, Math.ceil((drag.client - window.innerHeight + edge) / 3))
                : drag.client < edge ? -Math.max(1, Math.ceil((edge - drag.client) / 3)) : 0;
            if (drag.moved && speed && (preferences.height ?? drag.size) < MAX_WORKSPACE_HEIGHT && (preferences.height ?? drag.size) > MIN_WORKSPACE_HEIGHT) {
                window.scrollBy(0, speed);
                update();
            }
            scrollFrame = requestAnimationFrame(scrollAtEdge);
        }
        function finish() {
            if (!drag)
                return;
            drag = null;
            if (scrollFrame)
                cancelAnimationFrame(scrollFrame);
            scrollFrame = 0;
            delete handle.dataset.dragging;
            delete document.body.dataset.layoutDrag;
            save();
        }
        handle.addEventListener("pointerdown", event => {
            if (!desktop.matches || !widthMetrics() || event.button !== 0 || drag)
                return;
            event.preventDefault();
            handle.focus({ preventScroll: true });
            const rect = results.getBoundingClientRect();
            const client = axis === "width" ? event.clientX : event.clientY;
            drag = {
                pointer: event.pointerId, client, moved: false,
                start: client + (axis === "height" ? window.scrollY : 0),
                size: axis === "width" ? rect.width : rect.height
            };
            handle.setPointerCapture(event.pointerId);
            handle.dataset.dragging = "";
            document.body.dataset.layoutDrag = axis;
            if (axis === "height")
                scrollFrame = requestAnimationFrame(scrollAtEdge);
        });
        handle.addEventListener("pointermove", event => {
            if (!drag || event.pointerId !== drag.pointer)
                return;
            const next = axis === "width" ? event.clientX : event.clientY;
            if (next !== drag.client)
                drag.moved = true;
            drag.client = next;
            update();
        });
        handle.addEventListener("pointerup", event => {
            if (drag?.pointer === event.pointerId) {
                finish();
                if (handle.hasPointerCapture(event.pointerId))
                    handle.releasePointerCapture(event.pointerId);
            }
        });
        handle.addEventListener("pointercancel", finish);
        handle.addEventListener("lostpointercapture", finish);
        handle.addEventListener("dblclick", () => {
            if (axis === "width")
                preferences.share = DEFAULT_RESULTS_SHARE;
            else
                preferences.height = null;
            refresh();
            save();
        });
    }
    bindDrag(widthHandle, "width");
    bindDrag(heightHandle, "height");
    widthHandle.addEventListener("keydown", event => {
        const metrics = widthMetrics();
        if (!metrics)
            return;
        const width = results.getBoundingClientRect().width;
        const step = event.shiftKey ? 80 : 24;
        const values = {
            ArrowLeft: width - step, ArrowRight: width + step,
            Home: metrics.min, End: metrics.max
        };
        if (!(event.key in values))
            return;
        event.preventDefault();
        setWidth(values[event.key]);
        save();
    });
    heightHandle.addEventListener("keydown", event => {
        if (!widthMetrics())
            return;
        const height = results.getBoundingClientRect().height;
        const step = event.shiftKey ? 150 : 48;
        const values = {
            ArrowUp: height - step, ArrowDown: height + step,
            Home: MIN_WORKSPACE_HEIGHT, End: MAX_WORKSPACE_HEIGHT
        };
        if (!(event.key in values))
            return;
        event.preventDefault();
        setHeight(values[event.key]);
        save();
    });
    reset.addEventListener("click", resetLayout);
    window.addEventListener("resize", refresh, { passive: true });
    if (typeof ResizeObserver !== "undefined") {
        // Canvas dimensions are CSS-controlled. Observe the plot container, not
        // the canvas backing buffer, to avoid feedback loops.
        const observer = new ResizeObserver(redraw);
        observer.observe(document.querySelector(".plot-area"));
    }
    refresh();
    return { refresh };
}
// A settings group is visible only inside both its panel and the document
// viewport. A sticky navigation bar may cover the upper part of that area.
function settingsVisibleBounds(fields, nav) {
    const rect = fields.getBoundingClientRect();
    const bottom = Math.min(window.innerHeight, rect.bottom);
    let top = Math.max(0, rect.top);
    if (getComputedStyle(nav).position === "sticky") {
        const bar = nav.getBoundingClientRect();
        if (bar.top < bottom && bar.bottom > top)
            top = bar.bottom;
    }
    return { top, bottom };
}
function settingsHeading(section) {
    return section.querySelector(".card-header") ?? section;
}
function settingsHeadingVisible(section, fields, nav) {
    const { top, bottom } = settingsVisibleBounds(fields, nav);
    const heading = settingsHeading(section).getBoundingClientRect();
    return bottom > top && heading.bottom > top && heading.top < bottom;
}
function revealSettingsSection(fields, nav, section) {
    const gap = 12;
    const style = getComputedStyle(fields);
    const scrollable = (style.overflowY === "auto" || style.overflowY === "scroll") &&
        fields.scrollHeight > fields.clientHeight + 1;
    // First scroll the inner settings panel if it really has overflow.
    // This is synchronous so the subsequent document scroll uses its new
    // position rather than geometry from an unfinished smooth animation.
    if (scrollable) {
        const rect = fields.getBoundingClientRect();
        const visible = settingsVisibleBounds(fields, nav);
        const anchor = visible.bottom > visible.top ? Math.max(rect.top, visible.top) : rect.top;
        fields.scrollTop = Math.max(0, Math.min(fields.scrollHeight - fields.clientHeight, fields.scrollTop + section.getBoundingClientRect().top - anchor - gap));
    }
    // A tall panel may have no inner scrollbar, or its last group may be
    // below the browser viewport even at the end of its inner scroll.
    // Move the page as well, leaving room for the sticky section nav.
    const heading = settingsHeading(section).getBoundingClientRect();
    const visible = settingsVisibleBounds(fields, nav);
    if (!scrollable || heading.top < visible.top + 1 || heading.bottom > visible.bottom - gap ||
        heading.top > window.innerHeight * 0.55) {
        const sticky = getComputedStyle(nav).position === "sticky";
        const inset = sticky ? nav.getBoundingClientRect().height + gap : gap;
        window.scrollBy({ top: heading.top - inset, behavior: "auto" });
    }
}
function currentSettingsSection(sections, fields, nav, preferred) {
    const { top, bottom } = settingsVisibleBounds(fields, nav);
    if (top >= bottom || !sections.length)
        return null;
    // Keep the last clicked link active if its heading is in view, including
    // the final section whose scroll position may be clamped at the bottom.
    const clicked = sections.find(section => section.id === preferred);
    if (clicked && settingsHeadingVisible(clicked, fields, nav))
        return clicked.id;
    let current = sections[0].id;
    for (const section of sections) {
        const rect = settingsHeading(section).getBoundingClientRect();
        if (rect.top <= top + 20)
            current = section.id;
        else
            break;
    }
    return current;
}
// Local UI controller. All calculations and filesystem access stay in Python.
function byId(id) {
    const node = document.getElementById(id);
    if (!node)
        throw new Error("Missing interface element: " + id);
    return node;
}
const input = (id) => byId(id);
const select = (id) => byId(id);
const btn = (id) => byId(id);
function element(tag, cls = "", text) {
    const node = document.createElement(tag);
    if (cls)
        node.className = cls;
    if (text !== undefined)
        node.textContent = text;
    return node;
}
function makeButton(text, click, title) {
    const button = element("button", "", text);
    button.type = "button";
    button.onclick = click;
    if (title) {
        button.title = title;
        button.setAttribute("aria-label", title);
    }
    return button;
}
function message(text, kind = "error") {
    const node = byId("message");
    node.textContent = text;
    node.dataset.kind = kind;
    node.hidden = !text;
}
function showError(error) { message(errorMessage(error)); }
let initial;
let activeTab = "analysis-workspace";
let offset = 0;
let selected = null;
let selectedName = "";
let generation = -1;
let runCount = -1;
let activeRuns = [];
let runState = "idle";
let displayed = null;
let nativePickerInFlight = false;
let startInFlight = false;
let stopInFlight = false;
let currentRunGeneration = -1;
let experimentalUploadInFlight = false;
let pollInFlight;
let rowsRequest = 0;
let plotRequest = 0;
let fieldsVersion = 0;
const discoveryVersions = { cache_file: 0 };
const pageSize = 100;
const groupLinks = new Map();
let preferredSettingsGroup = null;
const workspaceLayout = setupWorkspaceLayout(() => {
    if (displayed && activeTab === "analysis-workspace")
        draw(displayed);
    updateGroupHighlight();
});
function tab(name) {
    activeTab = name;
    for (const button of document.querySelectorAll("[data-tab]")) {
        const current = button.dataset.tab === name;
        button.classList.toggle("active", current);
        if (current)
            button.setAttribute("aria-current", "page");
        else
            button.removeAttribute("aria-current");
    }
    for (const panel of document.querySelectorAll(".panel")) {
        panel.hidden = panel.id !== name;
    }
    if (name === "analysis-workspace") {
        workspaceLayout.refresh();
        draw(displayed);
        updateGroupHighlight();
    }
}
for (const button of document.querySelectorAll("[data-tab]")) {
    button.onclick = () => tab(button.dataset.tab ?? "analysis-workspace");
}
byId("home-link").onclick = event => {
    event.preventDefault();
    tab("analysis-workspace");
    window.scrollTo({ top: 0, behavior: "auto" });
};
function highlightGroup(id) {
    for (const [key, link] of groupLinks) {
        const active = id === key;
        link.classList.toggle("active", active);
        if (active)
            link.setAttribute("aria-current", "location");
        else
            link.removeAttribute("aria-current");
    }
}
function updateGroupHighlight() {
    if (activeTab !== "analysis-workspace" || !groupLinks.size)
        return;
    const fields = byId("fields"), nav = byId("section-nav");
    const sections = fieldGroups.map(group => byId(group.id));
    const current = currentSettingsSection(sections, fields, nav, preferredSettingsGroup);
    if (current === null)
        return;
    if (preferredSettingsGroup !== current)
        preferredSettingsGroup = null;
    highlightGroup(current);
}
window.addEventListener("scroll", updateGroupHighlight, { passive: true });
byId("fields").addEventListener("scroll", updateGroupHighlight, { passive: true });
function makeFields() {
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
            const { key, label, fileKind: kind, note, full } = field;
            const value = key in initial.match
                ? initial.match[key]
                : initial.desktop[key];
            const wrapper = element("div", "field");
            if (full)
                wrapper.classList.add("full");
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
            }
            else {
                if (typeof value === "number") {
                    node.type = "number";
                    node.step = integerFields.has(key) ? "1" : "any";
                }
                else {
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
                    const findButton = makeButton("▶", () => void discover([key]), "Find Path in Your Computer");
                    findButton.classList.add("find-button");
                    findButton.setAttribute("aria-label", "Find Path in Your Computer: " + label);
                    findButton.id = key + "-find";
                    row.append(node, browseButton, findButton);
                    const status = element("small");
                    status.id = key + "-status";
                    status.setAttribute("aria-live", "polite");
                    node.setAttribute("aria-describedby", status.id);
                    wrapper.append(row, status);
                }
                else {
                    if (key === "mmap_dir" || key.startsWith("output_"))
                        node.classList.add("path-field");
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
    required.closest(".field").before(setupPeriodicTable(required, excluded));
    const mode = select("perturbation_mode");
    const updatePerturbationFields = () => {
        const single = mode.value === "single";
        for (const [key, visible] of [["perturbation_range", !single], ["perturbation_count", !single],
            ["perturbation_shift", single]]) {
            const node = input(key);
            node.disabled = !visible;
            node.closest(".field").hidden = !visible;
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
async function discover(keys) {
    const snapshot = {};
    const version = fieldsVersion;
    const requestVersions = {};
    for (const key of keys) {
        snapshot[key] = input(key).value;
        requestVersions[key] = ++discoveryVersions[key];
        const status = byId(key + "-status");
        status.textContent = "Finding path…";
        delete status.dataset.found;
        btn(key + "-find").disabled = true;
    }
    const relevant = (key) => fieldsVersion === version && discoveryVersions[key] === requestVersions[key];
    try {
        const found = await api("discover", snapshot);
        for (const key of keys) {
            if (!relevant(key))
                continue;
            const status = byId(key + "-status");
            if (input(key).value !== snapshot[key]) {
                status.textContent = "Path edited manually";
                continue;
            }
            const match = found[key];
            if (!match)
                continue;
            if (match.path)
                input(key).value = match.path;
            status.textContent = match.message;
            status.dataset.found = String(Boolean(match.path));
        }
    }
    catch (error) {
        for (const key of keys) {
            if (relevant(key)) {
                byId(key + "-status").textContent = errorMessage(error);
                byId(key + "-status").dataset.found = "false";
            }
        }
    }
    finally {
        for (const key of keys)
            if (relevant(key))
                btn(key + "-find").disabled = false;
    }
}
function discoverDefaults() {
    const keys = ["cache_file"];
    void discover(keys);
}
function collect() {
    const match = {};
    for (const key of Object.keys(initial.match)) {
        const element = document.getElementById(key);
        if (element instanceof HTMLSelectElement) {
            match[key] = element.value;
            continue;
        }
        const node = element;
        if (!node || (node.disabled && ["perturbation_range", "perturbation_count", "perturbation_shift"].includes(key))) {
            match[key] = initial.match[key];
            continue;
        }
        const type = node.dataset.valueType;
        if (type === "boolean")
            match[key] = node.checked;
        else if (type === "number") {
            if (!node.value.trim() || !Number.isFinite(Number(node.value))) {
                throw new Error(key.replace(/_/g, " ") + " requires a number");
            }
            match[key] = Number(node.value);
        }
        else
            match[key] = node.value;
    }
    return { match, desktop: {
            experimental_file: input("experimental_file").value,
            output_figure: input("output_figure").value,
            output_matchlist: input("output_matchlist").value,
            x_axis_mode: select("xaxis").value,
            y_axis_mode: select("yaxis").value
        } };
}
function setPickerControls(disabled) {
    for (const button of document.querySelectorAll("[data-file-picker]")) {
        button.disabled = disabled;
    }
    btn("reset").disabled = disabled;
    updateRunControls();
}
async function browse(key, kind) {
    if (nativePickerInFlight || experimentalUploadInFlight)
        return;
    const field = input(key);
    nativePickerInFlight = true;
    field.disabled = true;
    setPickerControls(true);
    message("");
    try {
        const selected = await api("pick-file", { kind, path: field.value });
        if (selected.path) {
            field.value = selected.path;
            if (kind !== "experimental") {
                // Invalidate any discovery request issued before the user's selection.
                const referenceKey = key;
                discoveryVersions[referenceKey] += 1;
                btn(key + "-find").disabled = false;
                byId(key + "-status").textContent = "Selected file";
                byId(key + "-status").dataset.found = "true";
            }
        }
    }
    catch (error) {
        if (kind === "experimental") {
            initial.native_file_picker = false;
            message(errorMessage(error) + " Click Browse again to use the browser's file picker.");
        }
        else
            showError(error);
    }
    finally {
        nativePickerInFlight = false;
        field.disabled = false;
        setPickerControls(false);
    }
}
btn("browse-experimental").onclick = () => {
    // A headless backend (Docker/HPC) has no OS window. The browser's own
    // native picker is still suitable for small experimental patterns.
    if (initial.native_file_picker)
        void browse("experimental_file", "experimental");
    else
        input("experimental-picker").click();
};
input("experimental-picker").onchange = async () => {
    const picker = input("experimental-picker");
    const file = picker.files?.[0];
    picker.value = ""; // Allow selecting the same file again after edits.
    if (!file || experimentalUploadInFlight || nativePickerInFlight)
        return;
    experimentalUploadInFlight = true;
    setPickerControls(true);
    input("experimental_file").disabled = true;
    message("Importing " + file.name + "…", "success");
    try {
        const imported = await importExperimental(file);
        input("experimental_file").value = imported.path;
        message("");
    }
    catch (error) {
        showError(error);
    }
    finally {
        experimentalUploadInFlight = false;
        input("experimental_file").disabled = false;
        setPickerControls(false);
    }
};
btn("reset").onclick = () => {
    makeFields();
    discoverDefaults();
    if (selected !== null)
        void selectRow(selected, selectedName).catch(showError);
};
btn("run").onclick = async () => {
    if (startInFlight || stopInFlight || nativePickerInFlight || experimentalUploadInFlight || isMatching())
        return;
    message("");
    startInFlight = true;
    updateRunControls();
    try {
        await api("start", collect());
        if (pollInFlight)
            await pollInFlight;
        tab("analysis-workspace");
        // Polling owns generation changes and clears old plots/results. Do not
        // overwrite a newer poll with a potentially stale start response.
        await poll();
    }
    catch (error) {
        showError(error);
    }
    finally {
        startInFlight = false;
        updateRunControls();
    }
};
btn("stop").onclick = async () => {
    if (stopInFlight || runState !== "running")
        return;
    stopInFlight = true;
    updateRunControls();
    try {
        if (pollInFlight)
            await pollInFlight;
        if (runState === "running") {
            await api("stop", { generation: currentRunGeneration });
        }
        if (pollInFlight)
            await pollInFlight;
        await poll();
    }
    catch (error) {
        showError(error);
    }
    finally {
        stopInFlight = false;
        updateRunControls();
    }
};
function draw(trace) {
    const canvas = byId("plot");
    canvas.hidden = !trace;
    byId("empty-plot").hidden = Boolean(trace);
    if (trace && activeTab === "analysis-workspace")
        renderDiffraction(canvas, trace);
}
function clearPlot() {
    plotRequest += 1;
    selected = null;
    displayed = null;
    selectedName = "";
    byId("plot-title").textContent = "Select a result to compare patterns.";
    draw(null);
    updateFigureAvailability();
}
function updateFigureAvailability() {
    const run = activeRuns.find(r => String(r.id) === select("runs").value);
    btn("save-figure").disabled = selected === null && !(run && run.top > 0);
}
function clearSearch() {
    byId("search-summary").textContent = "";
    byId("search-hits").replaceChildren();
}
function setEmptyResults(text, detail) {
    const empty = byId("empty-results");
    const title = empty.querySelector("strong");
    const body = empty.querySelector("p");
    if (title)
        title.textContent = text;
    if (body)
        body.textContent = detail;
    empty.hidden = false;
    byId("rows").replaceChildren();
}
function isMatching() { return runState === "running" || runState === "stopping"; }
function updateRunControls() {
    btn("run").disabled = startInFlight || stopInFlight || nativePickerInFlight || experimentalUploadInFlight || isMatching();
    btn("stop").disabled = startInFlight || stopInFlight || runState !== "running";
}
function poll() {
    if (pollInFlight)
        return pollInFlight;
    pollInFlight = updateStatus().finally(() => { pollInFlight = undefined; });
    return pollInFlight;
}
function readableCount(value, unit) {
    if (unit === "bytes") {
        const gb = value / (1024 ** 3);
        return gb >= 1 ? gb.toFixed(2) + " GiB" : (value / (1024 ** 2)).toFixed(1) + " MiB";
    }
    return value.toLocaleString() + (unit ? " " + unit : "");
}
function readableDuration(seconds) {
    return Math.floor(seconds / 60) + "m " + (seconds % 60) + "s";
}
function renderProgress(status) {
    const stage = status.stage;
    const bar = byId("progress");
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
        }
        else {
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
async function updateStatus() {
    const status = await api("status");
    const previousState = runState;
    runState = status.state;
    currentRunGeneration = status.generation;
    updateRunControls();
    renderProgress(status);
    const logs = byId("logs");
    const text = status.logs.join("\n") || "No matching run yet.";
    if (logs.textContent !== text)
        logs.textContent = text;
    if (status.error && previousState !== status.state)
        message(status.error);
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
        if (!reset && previous !== "" && status.runs[Number(previous)])
            runSelect.value = previous;
        else {
            clearPlot();
            offset = 0;
        }
        runSelect.disabled = !status.runs.length;
        updateFigureAvailability();
        btn("save-csv").disabled = !status.runs.length;
        btn("search").disabled = !status.runs.length;
        if (status.runs.length)
            await showRows(!reset && selected !== null);
        else {
            const busy = status.state === "running" || status.state === "stopping";
            setEmptyResults(busy ? "Matching in progress" : status.state === "stopped" ? "Run stopped" : "No matching results yet", busy ? "Candidate structures appear when a run completes." : status.state === "stopped"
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
function syncResultColumns() {
    const target = select("kind").value === "target";
    byId("percentile-heading").hidden = !target;
    byId("candidate-table").classList.toggle("with-percentile", target);
    return target;
}
async function showRows(keep = false) {
    const showPercentile = syncResultColumns();
    if (!select("runs").options.length)
        return;
    const run = select("runs").value, kind = select("kind").value;
    const request = ++rowsRequest;
    const requestedOffset = offset;
    const data = await api(query("rows", { run, kind, offset: requestedOffset, limit: pageSize }));
    if (request !== rowsRequest || run !== select("runs").value || kind !== select("kind").value)
        return;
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
        if (showPercentile)
            values.push(result.percentile === undefined ? "—" : result.percentile.toFixed(2) + "%");
        for (const value of values)
            tr.append(element("td", "", String(value)));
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
    if (!keep && data.rows.length)
        await selectRow(data.rows[0].structure_index, data.rows[0].display_id);
    if (!data.rows.length) {
        setEmptyResults("No structures in this result set", "Choose another result type or perturbation run.");
        if (!keep)
            clearPlot();
    }
}
async function selectRow(index, name) {
    selected = index;
    selectedName = name;
    const run = select("runs").value;
    const request = ++plotRequest;
    for (const row of byId("rows").querySelectorAll("tr")) {
        const active = Number(row.dataset.index) === index;
        row.classList.toggle("selected", active);
        row.setAttribute("aria-selected", String(active));
    }
    const trace = await api(query("plot", {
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
    if (selected !== null)
        void selectRow(selected, selectedName).catch(showError);
};
async function searchComposition() {
    try {
        const result = await api(query("search", { formula: input("target-search").value }));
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
    }
    catch (error) {
        showError(error);
    }
}
btn("search").onclick = () => void searchComposition();
input("target-search").addEventListener("keydown", event => {
    if (event.key === "Enter" && !btn("search").disabled)
        void searchComposition();
});
async function save(kind) {
    if (!select("runs").options.length)
        throw new Error("No result to save");
    const payload = {
        run: Number(select("runs").value),
        kind,
        path: input(kind === "figure" ? "output_figure" : "output_matchlist").value,
        x_mode: select("xaxis").value,
        y_mode: select("yaxis").value
    };
    if (selected !== null)
        payload.index = selected;
    const result = await api("save", payload);
    message("Saved: " + result.path, "success");
}
btn("save-csv").onclick = () => void save("csv").catch(showError);
btn("save-figure").onclick = () => void save("figure").catch(showError);
async function initialize() {
    try {
        initial = await api("config");
        makeFields();
        btn("reset").disabled = false;
        btn("browse-experimental").disabled = false;
        if (initial.warnings.length)
            message(initial.warnings.join("\n"));
        await poll();
        discoverDefaults();
        const tick = async () => {
            try {
                await poll();
            }
            catch (error) {
                showError(error);
            }
            finally {
                window.setTimeout(tick, 800);
            }
        };
        window.setTimeout(tick, 800);
    }
    catch (error) {
        showError(error);
    }
}
void initialize();

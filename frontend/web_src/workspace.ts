// Responsive, keyboard-accessible workspace splitters. Layout preferences
// are local presentation state and never change scientific matching settings.
const WORKSPACE_LAYOUT_KEY = "pxrd-workspace-layout-v1";
const DEFAULT_RESULTS_SHARE = 0.63;
const MIN_WORKSPACE_HEIGHT = 820;
const MAX_WORKSPACE_HEIGHT = 3000;
const DESKTOP_WORKSPACE = "(min-width: 1001px)";

type LayoutPreferences = {share: number; height: number | null};

function clampLayout(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

function loadLayout(): LayoutPreferences {
  try {
    const saved = JSON.parse(localStorage.getItem(WORKSPACE_LAYOUT_KEY) ?? "null") as Partial<LayoutPreferences> | null;
    return {
      share: typeof saved?.share === "number" && Number.isFinite(saved.share)
        ? clampLayout(saved.share, 0.1, 0.9) : DEFAULT_RESULTS_SHARE,
      height: typeof saved?.height === "number" && Number.isFinite(saved.height)
        ? clampLayout(saved.height, MIN_WORKSPACE_HEIGHT, MAX_WORKSPACE_HEIGHT) : null
    };
  } catch {
    return {share: DEFAULT_RESULTS_SHARE, height: null};
  }
}

function setupWorkspaceLayout(onResize: () => void): {refresh: () => void} {
  const workspace = document.getElementById("analysis-workspace")!;
  const results = document.getElementById("results")!;
  const widthHandle = document.getElementById("workspace-width-divider")!;
  const heightHandle = document.getElementById("workspace-height-divider")!;
  const reset = document.getElementById("reset-layout")!;
  const desktop = window.matchMedia(DESKTOP_WORKSPACE);
  let preferences = loadLayout();
  let frame = 0;

  function redraw(): void {
    if (frame) return;
    frame = requestAnimationFrame(() => {
      frame = 0;
      onResize();
    });
  }
  function save(): void {
    try { localStorage.setItem(WORKSPACE_LAYOUT_KEY, JSON.stringify(preferences)); } catch { /* optional */ }
  }
  function widthMetrics(): {available: number; min: number; max: number} | null {
    if (!desktop.matches || !workspace.clientWidth) return null;
    const css = getComputedStyle(workspace);
    const available = workspace.clientWidth - widthHandle.offsetWidth;
    const min = parseFloat(css.getPropertyValue("--min-results-width")) || 440;
    const max = available - (parseFloat(css.getPropertyValue("--min-settings-width")) || 360);
    return available > 0 && max >= min ? {available, min, max} : null;
  }
  function refresh(): void {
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
    } else {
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
  function setWidth(pixels: number): void {
    const metrics = widthMetrics();
    if (!metrics) return;
    preferences.share = clampLayout(pixels, metrics.min, metrics.max) / metrics.available;
    refresh();
  }
  function setHeight(pixels: number): void {
    preferences.height = Math.round(clampLayout(pixels, MIN_WORKSPACE_HEIGHT, MAX_WORKSPACE_HEIGHT));
    refresh();
  }
  function resetLayout(): void {
    preferences = {share: DEFAULT_RESULTS_SHARE, height: null};
    refresh();
    save();
  }

  // Pointer capture keeps resize working even when the cursor leaves a handle.
  // Height dragging scrolls the page at its edges, so the lower handle can
  // lengthen the workspace beyond the current viewport.
  function bindDrag(handle: HTMLElement, axis: "width" | "height"): void {
    let drag: {pointer: number; start: number; size: number; client: number; moved: boolean} | null = null;
    let scrollFrame = 0;
    function update(): void {
      if (!drag) return;
      const position = drag.client + (axis === "height" ? window.scrollY : 0);
      const size = drag.size + position - drag.start;
      if (axis === "width") setWidth(size);
      else setHeight(size);
    }
    function scrollAtEdge(): void {
      scrollFrame = 0;
      if (!drag || axis !== "height") return;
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
    function finish(): void {
      if (!drag) return;
      drag = null;
      if (scrollFrame) cancelAnimationFrame(scrollFrame);
      scrollFrame = 0;
      delete handle.dataset.dragging;
      delete document.body.dataset.layoutDrag;
      save();
    }
    handle.addEventListener("pointerdown", event => {
      if (!desktop.matches || !widthMetrics() || event.button !== 0 || drag) return;
      event.preventDefault();
      handle.focus({preventScroll: true});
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
      if (axis === "height") scrollFrame = requestAnimationFrame(scrollAtEdge);
    });
    handle.addEventListener("pointermove", event => {
      if (!drag || event.pointerId !== drag.pointer) return;
      const next = axis === "width" ? event.clientX : event.clientY;
      if (next !== drag.client) drag.moved = true;
      drag.client = next;
      update();
    });
    handle.addEventListener("pointerup", event => {
      if (drag?.pointer === event.pointerId) {
        finish();
        if (handle.hasPointerCapture(event.pointerId)) handle.releasePointerCapture(event.pointerId);
      }
    });
    handle.addEventListener("pointercancel", finish);
    handle.addEventListener("lostpointercapture", finish);
    handle.addEventListener("dblclick", () => {
      if (axis === "width") preferences.share = DEFAULT_RESULTS_SHARE;
      else preferences.height = null;
      refresh();
      save();
    });
  }
  bindDrag(widthHandle, "width");
  bindDrag(heightHandle, "height");
  widthHandle.addEventListener("keydown", event => {
    const metrics = widthMetrics();
    if (!metrics) return;
    const width = results.getBoundingClientRect().width;
    const step = event.shiftKey ? 80 : 24;
    const values: Record<string, number> = {
      ArrowLeft: width - step, ArrowRight: width + step,
      Home: metrics.min, End: metrics.max
    };
    if (!(event.key in values)) return;
    event.preventDefault();
    setWidth(values[event.key]);
    save();
  });
  heightHandle.addEventListener("keydown", event => {
    if (!widthMetrics()) return;
    const height = results.getBoundingClientRect().height;
    const step = event.shiftKey ? 150 : 48;
    const values: Record<string, number> = {
      ArrowUp: height - step, ArrowDown: height + step,
      Home: MIN_WORKSPACE_HEIGHT, End: MAX_WORKSPACE_HEIGHT
    };
    if (!(event.key in values)) return;
    event.preventDefault();
    setHeight(values[event.key]);
    save();
  });
  reset.addEventListener("click", resetLayout);
  window.addEventListener("resize", refresh, {passive: true});
  if (typeof ResizeObserver !== "undefined") {
    // Canvas dimensions are CSS-controlled. Observe the plot container, not
    // the canvas backing buffer, to avoid feedback loops.
    const observer = new ResizeObserver(redraw);
    observer.observe(document.querySelector(".plot-area")!);
  }
  refresh();
  return {refresh};
}

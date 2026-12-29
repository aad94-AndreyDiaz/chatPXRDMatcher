// Render returned peak traces locally with the original axis and intensity data.
function renderDiffraction(canvas: HTMLCanvasElement, trace: DiffractionTrace): void {
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  const w = Math.max(300, canvas.clientWidth || 1100);
  const preferredHeight = w < 650 ? 330 : 350;
  // Keep the ranked table usable beneath the plot in the desktop split pane.
  const paneHeight = document.getElementById("results-content")?.clientHeight ?? 0;
  const h = window.matchMedia("(min-width: 1001px)").matches && paneHeight
    ? Math.min(preferredHeight, Math.max(270, paneHeight - 315))
    : preferredHeight;
  const dpr = Math.min(window.devicePixelRatio || 1, 3);
  canvas.width = Math.round(w * dpr);
  canvas.height = Math.round(h * dpr);
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.fillStyle = "#ffffff";
  ctx.fillRect(0, 0, w, h);

  let min = Infinity, max = -Infinity;
  for (const series of [trace.simulated, trace.experimental]) {
    for (const x of series.x) {
      if (!Number.isFinite(x)) continue;
      min = Math.min(min, x);
      max = Math.max(max, x);
    }
  }
  if (!Number.isFinite(min) || !Number.isFinite(max)) return;
  if (min === max) { min -= 1; max += 1; }
  const pad = (max - min) * .025;
  min -= pad;
  max += pad;

  const left = w < 650 ? 55 : 70;
  const right = w - 21;
  const graphHeight = (h - 128) / 2;
  const xPixel = (v: number) => left + (right - left) * (v - min) / (max - min);
  const plots: Array<{key: "simulated" | "experimental"; label: string; color: string}> = [
    {key: "simulated", label: "Simulated pattern", color: "#175eac"},
    {key: "experimental", label: "Experimental pattern", color: "#16806c"}
  ];
  for (const [index, {key, label, color}] of plots.entries()) {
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
      if (!Number.isFinite(x) || !Number.isFinite(y)) continue;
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

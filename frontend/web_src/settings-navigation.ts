// A settings group is visible only inside both its panel and the document
// viewport. A sticky navigation bar may cover the upper part of that area.
function settingsVisibleBounds(fields: HTMLElement, nav: HTMLElement): {top: number; bottom: number} {
  const rect = fields.getBoundingClientRect();
  const bottom = Math.min(window.innerHeight, rect.bottom);
  let top = Math.max(0, rect.top);
  if (getComputedStyle(nav).position === "sticky") {
    const bar = nav.getBoundingClientRect();
    if (bar.top < bottom && bar.bottom > top) top = bar.bottom;
  }
  return {top, bottom};
}

function settingsHeading(section: HTMLElement): HTMLElement {
  return section.querySelector<HTMLElement>(".card-header") ?? section;
}

function settingsHeadingVisible(section: HTMLElement, fields: HTMLElement, nav: HTMLElement): boolean {
  const {top, bottom} = settingsVisibleBounds(fields, nav);
  const heading = settingsHeading(section).getBoundingClientRect();
  return bottom > top && heading.bottom > top && heading.top < bottom;
}

function revealSettingsSection(fields: HTMLElement, nav: HTMLElement, section: HTMLElement): void {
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
    fields.scrollTop = Math.max(0, Math.min(fields.scrollHeight - fields.clientHeight,
      fields.scrollTop + section.getBoundingClientRect().top - anchor - gap));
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
    window.scrollBy({top: heading.top - inset, behavior: "auto"});
  }
}

function currentSettingsSection(sections: HTMLElement[], fields: HTMLElement, nav: HTMLElement,
                                preferred: string | null): string | null {
  const {top, bottom} = settingsVisibleBounds(fields, nav);
  if (top >= bottom || !sections.length) return null;
  // Keep the last clicked link active if its heading is in view, including
  // the final section whose scroll position may be clamped at the bottom.
  const clicked = sections.find(section => section.id === preferred);
  if (clicked && settingsHeadingVisible(clicked, fields, nav)) return clicked.id;
  let current = sections[0].id;
  for (const section of sections) {
    const rect = settingsHeading(section).getBoundingClientRect();
    if (rect.top <= top + 20) current = section.id;
    else break;
  }
  return current;
}

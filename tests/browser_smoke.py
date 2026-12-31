"""Optional real Chromium UI regression with synthetic PXRD data.

Install Playwright and its Chromium browser in a developer environment.
Use --python to run the backend with a different Python interpreter, and
--chromium for an existing Chromium executable.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parents[1]


def open_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python", default=sys.executable, help="Python executable with both PXRD packages installed")
    parser.add_argument("--chromium", help="Optional local Chromium executable")
    parser.add_argument("--screenshots", type=Path, help="Optional directory for QA screenshots")
    args = parser.parse_args()
    from playwright.sync_api import sync_playwright, expect

    with tempfile.TemporaryDirectory(prefix="pxrd-browser-") as directory:
        root = Path(directory).resolve()
        subprocess.run([args.python, "-c",
                        "import sys; from pathlib import Path; sys.path.insert(0, sys.argv[1]); "
                        "from test_monorepo import create_fixture; create_fixture(Path(sys.argv[2]))",
                        str(ROOT / "tests"), str(root)], check=True)
        port = open_port()
        url = f"http://127.0.0.1:{port}"
        env = {**os.environ, "PXRD_PROJECT_ROOT": str(root)}
        with subprocess.Popen([args.python, str(ROOT / "run_web.py"), "--no-browser", "--port", str(port)],
                              env=env) as server:
            try:
                for _ in range(120):
                    try:
                        with urlopen(url, timeout=2):
                            break
                    except OSError:
                        if server.poll() is not None:
                            raise RuntimeError("Local PXRD server exited")
                        time.sleep(.1)
                else:
                    raise RuntimeError("Local PXRD server did not start")
                with sync_playwright() as playwright:
                    browser = playwright.chromium.launch(executable_path=args.chromium, headless=True)
                    page = browser.new_page(viewport={"width": 1440, "height": 1000})
                    errors = []
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    # Test the browser wiring without opening a real OS window in CI.
                    native = True
                    chosen = {"cache": str(root / "data/CompositionCukaCache.npz"),
                              "experimental": str(root / "data/experiment.xy")}
                    selections = []

                    def mock_config(route):
                        response = route.fetch()
                        config = response.json()
                        config["native_file_picker"] = native
                        route.fulfill(response=response, json=config)

                    def mock_picker(route):
                        payload = route.request.post_data_json
                        kind = payload["kind"]
                        selections.append(kind)
                        path = chosen[kind] if payload["path"] != "cancel" else None
                        route.fulfill(json={"path": path})

                    page.route("**/api/config", mock_config)
                    page.route("**/api/pick-file", mock_picker)
                    page.goto(url)
                    expect(page.locator("#status")).to_have_text("Ready", timeout=15000)
                    expect(page.locator("#cache_file-status")).to_contain_text("Found", timeout=15000)
                    # Every backend matching key has an editable frontend control.
                    keys = page.evaluate("""async () => {
                      const token = document.querySelector('meta[name=pxrd-token]').content;
                      return Object.keys((await (await fetch('/api/config', {headers: {'X-PXRD-Token': token}})).json()).match);
                    }""")
                    for key in keys:
                        expect(page.locator(f"#{key}")).to_be_attached()
                    expect(page.locator("#section-nav a")).to_have_count(7)
                    for label in ("Native CPU engine", "Local session", "Structure matching"):
                        expect(page.get_by_text(label, exact=True)).to_have_count(0)
                    expect(page.locator("#percentile-heading")).to_be_hidden()
                    page.locator("#kind").select_option("target")
                    expect(page.locator("#percentile-heading")).to_be_visible()
                    page.locator("#kind").select_option("top")
                    expect(page.locator("#percentile-heading")).to_be_hidden()
                    expect(page.locator("#settings")).to_be_visible()
                    expect(page.locator("#results")).to_be_visible()
                    expect(page.locator("#stop")).to_be_disabled()
                    left = page.locator("#results").bounding_box()
                    right = page.locator("#settings").bounding_box()
                    assert left["x"] + left["width"] <= right["x"], "Results must be left of settings"
                    assert abs(left["y"] - right["y"]) < 2, "Panes must share a row"
                    # Wide, tall, adjustable workspace; no desktop width cap.
                    assert left["height"] >= 1080 and left["height"] == right["height"]
                    page.set_viewport_size({"width": 2400, "height": 1200})
                    expect(page.locator("#workspace-width-divider")).to_be_visible()
                    assert page.locator("#analysis-workspace").bounding_box()["width"] > 2300
                    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
                    page.set_viewport_size({"width": 1440, "height": 1000})
                    left = page.locator("#results").bounding_box()
                    divider = page.locator("#workspace-width-divider")
                    divider.scroll_into_view_if_needed()
                    bounds = divider.bounding_box()
                    # Use the visible part of the vertical handle, not its full center
                    # when the panel extends past the viewport.
                    y = max(10, min(bounds["y"] + bounds["height"] / 2, 950))
                    x = bounds["x"] + bounds["width"] / 2
                    page.mouse.move(x, y)
                    page.mouse.down()
                    page.mouse.move(x + 100, y, steps=8)
                    page.mouse.up()
                    wider = page.locator("#results").bounding_box()["width"]
                    assert wider > left["width"] + 85
                    assert page.locator("#settings").bounding_box()["width"] >= 359
                    divider.focus()
                    page.keyboard.press("ArrowLeft")
                    keyboard_width = page.locator("#results").bounding_box()["width"]
                    assert keyboard_width < wider - 10
                    # The chosen layout is persisted locally across reloads.
                    page.reload()
                    expect(page.locator("#status")).to_have_text("Ready", timeout=15000)
                    assert abs(page.locator("#results").bounding_box()["width"] - keyboard_width) < 5
                    height = page.locator("#results").bounding_box()["height"]
                    page.locator("#workspace-height-divider").focus()
                    page.keyboard.press("ArrowDown")
                    assert page.locator("#results").bounding_box()["height"] >= height + 47
                    page.locator("#reset-layout").click()
                    assert abs(page.locator("#results").bounding_box()["width"] - left["width"]) < 5
                    assert page.locator("#results").bounding_box()["height"] == height
                    # Resizing the panel to a height larger than its content
                    # removes the inner scrollbar. Navigation must then scroll
                    # the document, and each of the seven links must still work.
                    page.locator("#workspace-height-divider").focus()
                    page.keyboard.press("End")
                    assert page.locator("#results").bounding_box()["height"] >= 2999
                    page.evaluate("window.scrollTo(0, 0)")
                    for group in ("output-paths", "composition-settings", "reference-data",
                                  "parallel-processing", "instrument-matching", "subclass-guards",
                                  "perturbation", "output-paths"):
                        link = page.locator(f'#section-nav a[href="#{group}"]')
                        link.click()
                        expect(page.locator(f"#{group}-title")).to_be_in_viewport()
                        expect(link).to_have_attribute("aria-current", "location")
                    assert page.evaluate("window.scrollY") > 0
                    expect(page.locator("#output_matchlist")).to_be_in_viewport()
                    page.locator("#reset-layout").click()
                    page.evaluate("window.scrollTo(0, 0)")
                    page.locator("#section-nav a").last.click()
                    expect(page.locator("#output_matchlist")).to_be_in_viewport()
                    assert page.locator("#fields").evaluate("(el) => el.scrollTop") > 0
                    expect(page.locator("#results")).to_be_in_viewport()
                    page.locator("#section-nav a").first.click()
                    expect(page.locator("#cache_file")).to_be_in_viewport()
                    if args.screenshots:
                        args.screenshots.mkdir(parents=True, exist_ok=True)
                        page.screenshot(path=str(args.screenshots / "settings-desktop.png"), full_page=False)
                    page.set_viewport_size({"width": 390, "height": 844})
                    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "Mobile page overflows"
                    assert page.locator("#results").bounding_box()["y"] < page.locator("#settings").bounding_box()["y"]
                    expect(page.locator("#workspace-width-divider")).to_be_hidden()
                    expect(page.locator("#workspace-height-divider")).to_be_hidden()
                    if args.screenshots:
                        page.screenshot(path=str(args.screenshots / "settings-mobile.png"), full_page=False)
                    page.set_viewport_size({"width": 1440, "height": 1000})

                    # Existing reference discovery button and file selection.
                    page.locator("#cache_file").fill("missing/CompositionCukaCache.npz")
                    page.locator("#cache_file-find").click()
                    expect(page.locator("#cache_file")).to_have_value(str(root / "data/CompositionCukaCache.npz"))
                    # Both Browse controls share the OS-dialog path endpoint.
                    for kind, field_id, browse_id in [
                        ("cache", "cache_file", "cache_file-browse"),
                        ("experimental", "experimental_file", "browse-experimental"),
                    ]:
                        page.locator(f"#{field_id}").fill("")
                        page.locator(f"#{browse_id}").click()
                        expect(page.locator(f"#{field_id}")).to_have_value(chosen[kind])
                        expect(page.locator(f"#{browse_id}")).to_be_enabled()
                    assert selections == ["cache", "experimental"]
                    page.locator("#experimental_file").fill("cancel")
                    page.locator("#browse-experimental").click()
                    expect(page.locator("#browse-experimental")).to_be_enabled()
                    expect(page.locator("#experimental_file")).to_have_value("cancel")
                    expect(page.locator("#file-dialog")).to_have_count(0)

                    # On a headless service the browser's native experimental
                    # chooser still works and sends only the small pattern.
                    native = False
                    page.reload()
                    expect(page.locator("#cache_file-status")).to_contain_text("Found", timeout=15000)
                    with page.expect_file_chooser() as chooser:
                        page.locator("#browse-experimental").click()
                    chooser.value.set_files(str(root / "data/experiment.xy"))
                    expect(page.locator("#experimental_file")).not_to_have_value("")
                    expect(page.locator("#browse-experimental")).to_be_enabled()
                    expect(page.locator("#file-dialog")).to_have_count(0)
                    imported = Path(page.locator("#experimental_file").input_value())
                    assert imported.parent.parent == root / "data/experimental_uploads"
                    assert imported.name == "experiment.xy"
                    assert imported.read_bytes() == (root / "data/experiment.xy").read_bytes()

                    # Periodic-table selections round-trip through the same text controls.
                    table = page.locator("#periodic-table-panel")
                    toggle = page.locator("#periodic-table-enabled")
                    expect(table).to_be_hidden()
                    expect(page.locator("#excluded_elements")).to_have_value("C")
                    toggle.check()
                    expect(table.locator("[data-element]")).to_have_count(118)
                    expect(table.locator("[data-element=C]")).to_have_attribute("data-state", "excluded")
                    table.locator("[data-element=Cu]").click()
                    expect(page.locator("#included_elements")).to_have_value("Cu")
                    table.locator("[data-element=O]").click(button="right")
                    expect(page.locator("#excluded_elements")).to_have_value("C, O")
                    table.locator("[data-element=O]").click(button="right")
                    expect(page.locator("#excluded_elements")).to_have_value("C")
                    toggle.uncheck()
                    expect(table).to_be_hidden()
                    expect(page.locator("#included_elements")).to_have_value("Cu")
                    page.locator("#included_elements").fill("Cu O")
                    toggle.check()
                    expect(table.locator("[data-element=O]")).to_have_attribute("data-state", "required")
                    # A required selection survives into the real backend request below.
                    toggle.uncheck()

                    # Mode-specific controls preserve their own values while switching modes.
                    mode = page.locator("#perturbation_mode")
                    expect(mode).to_have_value("range")
                    expect(page.locator("#perturbation_shift")).to_be_hidden()
                    mode.select_option("single")
                    expect(page.locator("#perturbation_range")).to_be_hidden()
                    expect(page.locator("#perturbation_count")).to_be_hidden()
                    expect(page.locator("#perturbation_shift")).to_be_visible()
                    page.locator("#perturbation_shift").fill("-0.03")
                    mode.select_option("range")
                    expect(page.locator("#perturbation_range")).to_be_visible()
                    mode.select_option("single")
                    expect(page.locator("#perturbation_shift")).to_have_value("-0.03")
                    mode.select_option("range")

                    # Exercise the original backend via the newly compiled browser controls.
                    for key, value in {"nproc": "1", "ranges_per_process": "2", "top_n": "3",
                                       "excluded_elements": "C", "target_composition": "C",
                                       "compositional_guess_composition": "Cu2O2",
                                       "perturbation_range": "0.05", "perturbation_count": "3",
                                       "output_matchlist": "results/matches.csv",
                                       "output_figure": "results/comparison.png"}.items():
                        page.locator(f"#{key}").fill(value)
                    for key in ("target_composition_known", "compositional_guess_enabled", "perturbation_enabled"):
                        page.locator(f"#{key}").check()
                    page.locator("#run").click()
                    expect(page.locator("#stop")).to_be_enabled(timeout=15000)
                    page.locator("#stop").click()
                    expect(page.locator("#status")).to_have_text("Stopped", timeout=120000)
                    expect(page.locator("#run")).to_be_enabled()
                    expect(page.locator("#stop")).to_be_disabled()
                    # Start a fresh run after stopping and keep both panes visible.
                    page.locator("#run").click()
                    expect(page.locator("#status")).to_have_text("Complete", timeout=120000)
                    expect(page.locator("#settings")).to_be_visible()
                    expect(page.locator("#results")).to_be_visible()
                    expect(page.locator("#runs option")).to_have_count(3)
                    expect(page.locator("#rows tr")).to_have_count(2)
                    expect(page.locator("#percentile-heading")).to_be_hidden()
                    expect(page.locator("#rows tr").first.locator("td")).to_have_count(4)
                    expect(page.locator("#plot")).to_be_visible()
                    # Resizing the results pane redraws the existing canvas at
                    # the new dimensions, rather than stretching an old image.
                    old_plot_width = page.locator("#plot").evaluate("(el) => el.width")
                    page.locator("#workspace-width-divider").focus()
                    page.keyboard.press("Shift+ArrowRight")
                    page.wait_for_function("(old) => document.getElementById('plot').width > old", arg=old_plot_width)
                    page.locator("#reset-layout").click()
                    page.locator("#runs").select_option("1")
                    page.locator("#kind").select_option("target")
                    expect(page.locator("#rows tr")).to_have_count(1)
                    expect(page.locator("#rows")).to_contain_text("C")
                    expect(page.locator("#percentile-heading")).to_be_visible()
                    expect(page.locator("#rows tr").first.locator("td")).to_have_count(5)
                    expect(page.locator("#rows tr").first.locator("td").last).to_contain_text("%")
                    page.locator("#kind").select_option("guess")
                    expect(page.locator("#rows tr")).to_have_count(2)
                    expect(page.locator("#percentile-heading")).to_be_hidden()
                    expect(page.locator("#rows tr").first.locator("td")).to_have_count(4)
                    page.locator("#kind").select_option("top")
                    page.locator("#rows tr").first.focus()
                    page.keyboard.press("Enter")
                    page.locator("#xaxis").select_option("d")
                    page.locator("#yaxis").select_option("intensity")
                    page.locator("#target-search").fill("CuO")
                    page.locator("#search").click()
                    expect(page.locator("#search-summary")).to_contain_text("CuO:")
                    page.locator("#save-figure").click()
                    expect(page.locator("#message")).to_contain_text("Saved:")
                    page.locator("#save-csv").click()
                    expect(page.locator("#message")).to_contain_text("Saved:")
                    assert len(list((root / "results").glob("*.png"))) == 3
                    assert len(list((root / "results").glob("*.csv"))) == 3
                    if args.screenshots:
                        page.screenshot(path=str(args.screenshots / "results-desktop.png"), full_page=True)
                    page.get_by_role("button", name="Activity log", exact=True).click()
                    expect(page.locator("#logs")).to_contain_text("Total time")
                    page.get_by_role("button", name="Help", exact=True).click()
                    expect(page.locator("#help")).to_be_visible()
                    page.get_by_role("button", name="Sources & acknowledgements", exact=True).click()
                    expect(page.locator("#bibliography-title")).to_be_visible()
                    expect(page.locator("#data-sources-title")).to_be_visible()
                    expect(page.locator("#funding-title")).to_be_visible()
                    expect(page.locator("#source-total")).to_have_text("5,215,598")
                    expect(page.locator(".source-table tbody tr")).to_have_count(12)
                    expect(page.locator(".source-citation-group")).to_have_count(9)
                    expect(page.locator(".source-reference-list li")).to_have_count(16)
                    expect(page.get_by_role("link", name="DOI: 10.1088/2515-7639/ae6620")).to_have_attribute(
                        "href", "https://doi.org/10.1088/2515-7639/ae6620")
                    page.locator(".source-table a[href='#cite-alexandria']").first.click()
                    expect(page.locator("#cite-alexandria")).to_be_in_viewport()
                    # The table may scroll locally, but never makes the whole page wider.
                    page.set_viewport_size({"width": 390, "height": 844})
                    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
                    page.set_viewport_size({"width": 1440, "height": 1000})
                    expect(page.locator("#analysis-workspace")).not_to_be_visible()
                    page.get_by_role("button", name="Workspace", exact=True).click()
                    expect(page.locator("#settings")).to_be_visible()
                    expect(page.locator("#results")).to_be_visible()
                    # Single mode sends exactly one signed shift in either direction.
                    for shift in ("-0.03", "0.03"):
                        mode.select_option("single")
                        page.locator("#perturbation_shift").fill(shift)
                        page.locator("#run").click()
                        expect(page.locator("#status")).to_have_text("Complete", timeout=120000)
                        expect(page.locator("#runs option")).to_have_count(1)
                        expect(page.locator("#runs option").first).to_contain_text(f"{float(shift):+.4f}")
                    page.locator("#reset").click()
                    expect(page.locator("#experimental_file")).to_have_value("")
                    assert not errors, errors
                    browser.close()
            finally:
                server.terminate()
                server.wait(timeout=15)
    print("Browser smoke test passed (split-pane desktop/mobile layout, reference search, native Browse, Stop/restart, range and signed single perturbation runs, plots, exports, sources, log and reset).")


if __name__ == "__main__":
    main()

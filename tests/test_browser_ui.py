"""End-to-end browser verification using Playwright in an authentic local environment."""

import json
import threading
import time
from pathlib import Path
import pytest
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

from character_rating.web.app import create_app

SAMPLE_COLLECTION = {
    "version": 2,
    "settings": {"sortLeavesBy": "Creation Date", "isReverse": False},
    "groupConfigs": [{"name": "Series", "active": True}],
    "items": [
        {"id": "char_1", "name": "Edward Elric", "attributes": {"Series": "Fullmetal Alchemist", "Role": "Protagonist"}},
        {"id": "char_2", "name": "Alphonse Elric", "attributes": {"Series": "Fullmetal Alchemist", "Role": "Deuteragonist"}},
        {"id": "char_3", "name": "Spike Spiegel", "attributes": {"Series": "Cowboy Bebop", "Role": "Protagonist"}},
        {"id": "char_4", "name": "Faye Valentine", "attributes": {"Series": "Cowboy Bebop", "Role": "Femme Fatale"}},
    ],
}


class ServerThread(threading.Thread):
    def __init__(self, app, port):
        super().__init__()
        self.server = make_server("127.0.0.1", port, app, threaded=True)
        self.ctx = app.app_context()
        self.ctx.push()

    def run(self):
        self.server.serve_forever()

    def shutdown(self):
        self.server.shutdown()


@pytest.fixture(scope="module")
def live_server(tmp_path_factory):
    tmp_dir = tmp_path_factory.mktemp("browser_test")
    db_file = tmp_dir / "browser.db"

    app = create_app(db_path=db_file)
    service = app.config["RATING_SERVICE"]
    service.import_collection_json(SAMPLE_COLLECTION)

    port = 5892
    server = ServerThread(app, port)
    server.start()
    time.sleep(1.0)

    yield f"http://127.0.0.1:{port}"

    server.shutdown()
    server.join()


def test_browser_full_navigation_and_interactions(live_server):
    """Verify authentic browser experience: console errors, cards, keyboard, tabs, modals."""
    console_errors = []
    page_errors = []

    with sync_playwright() as p:
        # Launch installed system Chrome or Edge browser
        chrome_path = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
        edge_path = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
        exec_path = chrome_path if Path(chrome_path).exists() else edge_path

        browser = p.chromium.launch(executable_path=exec_path, headless=True)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()

        # Listen for console logs and uncaught errors (filtering expected browser resource 404s for removed/deleted images)
        page.on(
            "console",
            lambda msg: console_errors.append(msg.text)
            if msg.type in ("error", "warning") and "Failed to load resource" not in msg.text
            else None,
        )
        page.on("pageerror", lambda exc: page_errors.append(str(exc)))

        # 1. Navigate to root application URL
        page.goto(live_server)
        page.wait_for_selector(".character-card")

        # 2. Verify Compare screen components
        assert page.is_visible("#card-char1")
        assert page.is_visible("#card-char2")
        assert page.is_visible("#card-char1 .character-image-box")
        assert page.is_visible("#card-char2 .character-image-box")
        assert page.is_visible("#char1-search-btn")
        assert page.is_visible("#char2-search-btn")
        assert page.is_visible("#focus-char1-select")

        # Test Dual Focus / Head-to-Head selection directly on Compare screen
        page.select_option("#focus-char1-select", "char_1")
        page.wait_for_timeout(300)
        assert page.is_visible("#focus-char2-select")
        page.select_option("#focus-char2-select", "char_2")
        page.wait_for_timeout(300)
        assert page.inner_text("#char1-name") == "Edward Elric"
        assert page.inner_text("#char2-name") == "Alphonse Elric"

        # Verify focus persistence across comparison decision
        page.click("#card-char1")
        page.wait_for_timeout(300)
        assert page.input_value("#focus-char1-select") == "char_1"
        assert page.inner_text("#char1-name") == "Edward Elric" or page.inner_text("#char2-name") == "Edward Elric"

        # Switch back to Adaptive mode
        page.select_option("#focus-char1-select", "")
        page.wait_for_timeout(300)
        assert not page.is_visible("#focus-char2-select")

        # Verify Stage Tracker components
        assert page.is_visible("#comparison-stage-bar")
        assert page.is_visible("#stage-stepper")
        assert page.is_visible("#stage-name-badge")
        stage_text = page.inner_text("#stage-name-badge")
        assert "Stage 1: Initial Discovery" in stage_text

        # Verify character card comparison badges
        assert page.is_visible("#char1-comps-badge")
        assert page.is_visible("#char2-comps-badge")
        c1_badge_text = page.inner_text("#char1-comps-badge")
        assert "Unranked" in c1_badge_text or "comp" in c1_badge_text

        # Verify image styling: uncropped full portrait with object-fit: contain
        img_fit = page.evaluate("window.getComputedStyle(document.getElementById('char1-image')).objectFit")
        assert img_fit == "contain"

        # Verify minimal zero-scroll layout within standard viewports (1280x800 and 1366x768)
        viewport_h = page.evaluate("window.innerHeight")
        body_scroll_h = page.evaluate("document.documentElement.scrollHeight")
        assert body_scroll_h <= viewport_h + 20, f"Page requires vertical scrolling: scrollHeight {body_scroll_h} > viewport {viewport_h}"

        char1_text = page.inner_text("#char1-name")
        char2_text = page.inner_text("#char2-name")
        assert len(char1_text) > 0 and len(char2_text) > 0

        # 3. Test Clicking card Option A
        page.click("#card-char1")
        page.wait_for_timeout(300)

        # 4. Test Keyboard shortcut for Option B ('2')
        page.keyboard.press("2")
        page.wait_for_timeout(300)

        # 5. Test Keyboard shortcut for Tie ('t')
        page.keyboard.press("t")
        page.wait_for_timeout(300)

        # 6. Test Undo button ('z')
        page.keyboard.press("z")
        page.wait_for_timeout(300)

        # 7. Navigate to Rankings Tab
        page.click("button[data-tab='tab-rankings']")
        page.wait_for_selector("#rankings-tbody tr")
        assert page.is_visible("#btn-batch-search-images")
        rows = page.query_selector_all("#rankings-tbody tr")
        assert len(rows) == 4

        # Verify no horizontal scrollbar is needed on the rankings table
        scroll_w = page.evaluate("document.querySelector('.table-responsive').scrollWidth")
        client_w = page.evaluate("document.querySelector('.table-responsive').clientWidth")
        assert scroll_w <= client_w + 10, f"Rankings table requires horizontal scroll: scrollWidth {scroll_w} > clientWidth {client_w}"

        # Verify all columns and attribute tags format properly without raw URLs
        assert page.is_visible(".col-rank")
        assert page.is_visible(".col-char")
        assert page.is_visible(".col-attrs")
        assert page.is_visible(".col-score")
        assert page.is_visible(".col-rating")
        assert page.is_visible(".col-ci")
        assert page.is_visible(".col-comps")
        assert page.is_visible(".col-actions")
        attrs_text = page.inner_text("#rankings-tbody tr:first-child .col-attrs")
        assert "http" not in attrs_text

        # 8. Test Search in Rankings
        page.fill("#rankings-search", "Edward")
        page.wait_for_function("document.querySelectorAll('#rankings-tbody tr').length === 1")
        filtered_rows = page.query_selector_all("#rankings-tbody tr")
        assert len(filtered_rows) == 1
        page.fill("#rankings-search", "")
        page.wait_for_function("document.querySelectorAll('#rankings-tbody tr').length === 4")

        # 9. Test Character Inspection Modal and Removal Action
        page.click("#rankings-tbody tr:first-child")
        page.wait_for_selector("#character-modal.active")
        modal_name = page.inner_text("#modal-body h2")
        assert len(modal_name) > 0
        assert page.is_visible("#modal-search-web-btn")
        assert page.is_visible("#evolution-canvas")

        # Close modal
        page.click("#modal-close-btn")
        page.wait_for_timeout(200)

        # Test Reset Comparisons and Remove Character buttons in rankings table
        page.on("dialog", lambda dialog: dialog.accept())
        reset_btns = page.query_selector_all(".btn-reset-comps-char")
        assert len(reset_btns) == 4
        # Reset comparisons for the first character
        reset_btns[0].click()
        page.wait_for_timeout(300)

        remove_btns = page.query_selector_all(".btn-remove-char")
        assert len(remove_btns) == 4
        remove_btns[0].click()
        page.wait_for_function("document.querySelectorAll('#rankings-tbody tr').length === 3")
        rows_after = page.query_selector_all("#rankings-tbody tr")
        assert len(rows_after) == 3

        # 10. Navigate to Analytics Tab
        page.click("button[data-tab='tab-analytics']")
        page.wait_for_selector("#histogram-canvas")
        assert page.is_visible("#h2h-results")
        assert page.is_visible("#analytics-stage-pill")
        h2h_p1 = page.inner_text("#h2h-p1")
        assert "%" in h2h_p1

        # 11. Navigate to Calibration Tab
        page.click("button[data-tab='tab-calibration']")
        page.wait_for_selector("#calibration-canvas")
        assert page.is_visible("#calib-input-a")

        # Test selecting Reference Characters mode
        page.select_option("#calib-mode", "reference_characters")
        page.wait_for_selector("#calib-refchars-fields")
        page.wait_for_timeout(300)
        ref1_options = page.query_selector_all("#calib-ref1-id option")
        assert len(ref1_options) >= 3  # Remaining active characters populated into dropdowns!

        # 12. Navigate to History & Snapshots Tab
        page.click("button[data-tab='tab-history']")
        page.wait_for_selector("#snapshots-tbody tr")

        # 13. Navigate to Import / Export Tab
        page.click("button[data-tab='tab-import-export']")
        assert page.is_visible("#dropzone-collection")
        assert page.is_visible("#btn-load-sample")
        assert page.is_visible("#sample-count-slider")
        assert page.is_visible("#btn-reset-data")

        # Test selecting 6 characters preset and loading sample
        page.click(".sample-preset-btn[data-count='6']")
        assert page.inner_text("#sample-count-disp") == "6"
        page.click("#btn-load-sample")
        page.wait_for_selector(".character-card")
        page.wait_for_timeout(500)

        # 14. Navigate to Settings Tab
        page.click("button[data-tab='tab-settings']")
        assert page.is_visible("#setting-prior-std")

        # Verify Console is completely clean of errors
        browser.close()

    assert len(page_errors) == 0, f"Uncaught page errors: {page_errors}"
    assert len(console_errors) == 0, f"Console errors or warnings: {console_errors}"

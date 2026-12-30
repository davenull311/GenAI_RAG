"""Live end-to-end check for the default Compose demo (requires Playwright).

Run from the repository root. Only the synthetic examples should be mounted.
The check uses the private link internally and never prints it in CI output.
"""

import re
import shutil
import subprocess
import time

from playwright.sync_api import sync_playwright


def demo_url() -> str:
    """Wait for first-run model downloads and indexing to finish."""
    for _ in range(180):
        logs = subprocess.check_output(
            ["docker", "compose", "logs", "--no-color", "rag"], text=True, encoding="utf8"
        )
        urls = re.findall(r"http://127\.0\.0\.1:8765/#[a-zA-Z0-9_-]+", logs)
        if urls:
            return urls[-1]
        if "genai-rag:" in logs or "Traceback (most recent call last)" in logs:
            raise RuntimeError("App failed to start. Inspect private Compose logs locally.")
        time.sleep(5)
    raise RuntimeError("Demo did not start in 15 minutes.")


def check() -> None:
    url = demo_url()
    with sync_playwright() as driver:
        browser = driver.chromium.launch(executable_path=shutil.which("google-chrome"))
        for width, height in ((1280, 800), (390, 844)):
            page = browser.new_page(viewport={"width": width, "height": height})
            page.goto(url)
            page.get_by_text("2 files · 2 passages").wait_for()
            page.locator("#question").fill("When is the open house?")
            page.locator("[data-mode=search]").click()
            page.locator("#submit").click()
            page.locator("#sources details").first.wait_for()
            assert "Thursdays" in page.locator("#sources").inner_text()
            page.locator("[data-mode=prompt]").click()
            page.locator("#submit").click()
            page.get_by_text("Copy prompt", exact=True).wait_for()
            assert "Thursdays" in page.locator("#body").inner_text()
            assert page.evaluate("document.body.scrollWidth") <= width
            page.locator("#refresh").click()
            page.get_by_text("Index updated.").wait_for()
            if width == 1280:
                page.locator("[data-mode=ask]").click()
                page.locator("#submit").click()
                page.locator("#response").wait_for(timeout=320_000)
                # Model prose may vary, but an answer must have real evidence.
                assert page.locator("#body").inner_text().strip()
                assert "Thursdays" in page.locator("#sources").text_content()
            page.close()
        browser.close()
    print("Local model, search, prompt, refresh and two viewport sizes passed.")


if __name__ == "__main__":
    check()

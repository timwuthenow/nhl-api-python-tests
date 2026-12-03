"""Render the rankings capture area into a PNG without temporary-file leaks."""
from playwright.sync_api import sync_playwright


def render_rankings_png(html):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            page = browser.new_page(
                viewport={'width': 1400, 'height': 1200},
                device_scale_factor=2, locale='en-US',
            )
            page.set_content(html, wait_until='load', timeout=60000)
            capture = page.locator('[data-capture-area="true"]')
            capture.wait_for(state='visible')
            # Confirm the poster layout is ready before capture.
            page.wait_for_function("""() => {
                const grid = document.querySelector('[data-capture-area="true"] .poster-columns');
                return grid && getComputedStyle(grid).display === 'grid';
            }""", timeout=30000)
            page.evaluate('() => document.fonts.ready')
            page.wait_for_function("""() => Array.from(
                document.querySelectorAll('[data-capture-area="true"] img')
            ).every(img => img.complete)""", timeout=30000)
            missing = capture.locator('img').evaluate_all(
                '(images) => images.filter(img => !img.naturalWidth).map(img => img.alt)'
            )
            if missing:
                raise RuntimeError('Could not load poster images: ' + ', '.join(missing))
            return capture.screenshot(type='png', animations='disabled')
        finally:
            browser.close()

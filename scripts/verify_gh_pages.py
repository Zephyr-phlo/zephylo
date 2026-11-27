"""Verify a running static export using real Chromium."""
import json
import sys
from playwright.sync_api import sync_playwright


def main():
    errors, broken = [], []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.on('console', lambda m: errors.append(m.text) if m.type == 'error' else None)
        page.on('response', lambda r: broken.append(r.url) if r.status >= 400 else None)
        page.goto(sys.argv[1] if len(sys.argv) > 1 else 'http://127.0.0.1:8769/', wait_until='networkidle')
        page.locator('[data-run="icml2025_steering_plm"]').click()
        for i in range(1, 7):
            print('node', i, file=sys.stderr, flush=True)
            page.locator(f'[data-node="{i}"]').click()
            page.wait_for_timeout(150)
            assert page.locator('.panel-head h2').inner_text().startswith(f'0{i} · ')
            page.locator('img').evaluate_all('(images) => images.forEach(i => i.loading = "eager")')
            page.wait_for_timeout(600)
            for frame in page.frames:
                frame.locator('details').evaluate_all('(items) => items.forEach(i => i.open = true)')
                frame.locator('img').evaluate_all('(images) => images.forEach(i => i.loading = "eager")')
                frame.wait_for_function('Array.from(document.images).every(i => i.complete && i.naturalWidth > 0)')
            assert page.locator('img').evaluate_all('(images) => images.every(i => i.complete && i.naturalWidth > 0)')
        for tab in ('poster', 'web', 'video', 'slides'):
            print('tab', tab, file=sys.stderr, flush=True)
            page.locator(f'[data-tab="{tab}"]').click()
            page.wait_for_timeout(250)
            page.wait_for_timeout(600)
            for frame in page.frames:
                frame.locator('details').evaluate_all('(items) => items.forEach(i => i.open = true)')
                frame.locator('img').evaluate_all('(images) => images.forEach(i => i.loading = "eager")')
                frame.wait_for_function('Array.from(document.images).every(i => i.complete && i.naturalWidth > 0)')
        page.locator('[data-view="rsi"]').click()
        page.locator('#evolve').wait_for()
        page.locator('#evolve').click()
        assert 'GitHub Pages' in page.locator('#rsi-status').inner_text()
        page.locator('[data-view="home"]').click()
        page.locator('#submit').click()
        assert 'GitHub Pages' in page.locator('#message').inner_text()
        browser.close()
    result = {'console_and_js_errors': errors, 'failed_http_responses': broken, 'nodes_verified': 6, 'deliverable_tabs_verified': 4, 'rsi_verified': True}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    assert not errors and not broken, result


if __name__ == '__main__':
    main()

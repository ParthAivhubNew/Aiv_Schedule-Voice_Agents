"""Runs axe-core (WCAG 2.2 AA) on Find Leads in a real browser and exits 1 on any violation.
Needs: pip install playwright; npm install axe-core (path in AXE_JS); the app running at APP_URL.
Env: APP_URL (default http://127.0.0.1:5173/), A11Y_EMAIL, A11Y_PASSWORD, AXE_JS."""
import os
import sys

from playwright.sync_api import sync_playwright

URL = os.environ.get("APP_URL", "http://127.0.0.1:5173/")
AXE = open(os.environ["AXE_JS"], encoding="utf-8").read()
TAGS = "['wcag2a','wcag2aa','wcag21a','wcag21aa','wcag22aa']"


def check(pg, label):
    pg.evaluate(AXE)
    found = pg.evaluate(f"axe.run(document, {{runOnly:{{type:'tag',values:{TAGS}}}}}).then(r => r.violations.map(v => [v.id, v.nodes.length, v.nodes[0].target.join(' ')]))")
    for v in found:
        print(f"{label}: {v[0]} x{v[1]} e.g. {v[2]}")
    return len(found)


with sync_playwright() as p:
    browser = p.chromium.launch()
    pg = browser.new_page(viewport={"width": 1600, "height": 1000})
    pg.goto(URL, wait_until="networkidle", timeout=60000)
    pg.fill("input[placeholder='you@company.com']", os.environ["A11Y_EMAIL"])
    pg.fill("input[placeholder='Your password']", os.environ["A11Y_PASSWORD"])
    pg.click("button:has-text('Sign in')")
    pg.wait_for_timeout(4000)
    pg.get_by_role("button", name="Open").first.click()
    pg.wait_for_timeout(12000)
    bad = check(pg, "results")
    pg.get_by_role("button", name="Filters").first.click()
    pg.wait_for_timeout(800)
    bad += check(pg, "filters panel")
    pg.keyboard.press("Escape")
    pg.locator("[data-company-row]").first.click()
    pg.wait_for_timeout(3000)
    bad += check(pg, "company drawer")
    browser.close()
print("violations:", bad)
sys.exit(1 if bad else 0)

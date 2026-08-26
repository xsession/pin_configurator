from __future__ import annotations

import json
from pathlib import Path

from playwright.sync_api import sync_playwright

from capture_ui_baseline import install_app

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "review_artifacts" / "ui-responsive"
OUT.mkdir(parents=True, exist_ok=True)


def select_tab(page, tab: str) -> None:
    page.select_option("#appTabSelect", tab)
    page.wait_for_function(
        '(value) => document.querySelector(`.tab-content[data-app-content="${value}"]`)?.classList.contains("active")',
        arg=tab,
    )
    page.wait_for_timeout(300)


def metrics(page) -> dict:
    return page.evaluate(
        """() => ({
          viewport: {width: innerWidth, height: innerHeight},
          body: {scrollWidth: document.body.scrollWidth, clientWidth: document.body.clientWidth},
          activeWorkspace: document.querySelector('.tab-content.active')?.dataset.appContent || '',
          activeModule: document.querySelector('.modcfg-module-item[aria-selected="true"]')?.getAttribute('aria-label') || '',
          visiblePinPanes: ['periphPanel', 'chipArea', 'configPanel'].filter(id => {
            const el=document.getElementById(id); return el && getComputedStyle(el).display !== 'none' && el.getClientRects().length > 0;
          }).length,
          visibleUnlabeled: [...document.querySelectorAll('input:not([type=hidden]), select, textarea')]
            .filter(el => { const r=el.getBoundingClientRect(); return r.width > 0 && r.height > 0; })
            .filter(el => !el.labels?.length && !el.getAttribute('aria-label') && !el.getAttribute('aria-labelledby') && !el.getAttribute('title')).length
        })"""
    )


def main() -> None:
    report = {"screens": {}, "console": []}
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path="/usr/bin/chromium", args=["--no-sandbox"])

        mobile = browser.new_page(viewport={"width": 437, "height": 1045}, device_scale_factor=1, is_mobile=True, has_touch=True)
        mobile.on("console", lambda msg: report["console"].append({"type": msg.type, "text": msg.text}))
        mobile.on("pageerror", lambda exc: report["console"].append({"type": "pageerror", "text": str(exc)}))
        install_app(mobile)
        mobile.wait_for_selector(".modcfg-module-item[aria-selected='true']")
        mobile.screenshot(path=str(OUT / "modules-list-437x1045.png"))
        report["screens"]["modules-list"] = metrics(mobile)

        mobile.locator("#modMain").scroll_into_view_if_needed()
        mobile.screenshot(path=str(OUT / "modules-detail-437x1045.png"))
        report["screens"]["modules-detail"] = metrics(mobile)

        select_tab(mobile, "configurator")
        mobile.wait_for_selector(".pin-pad")
        mobile.evaluate("window.pinUiuxActivatePane?.('canvas')")
        mobile.wait_for_timeout(150)
        mobile.screenshot(path=str(OUT / "pin-437x1045.png"))
        report["screens"]["pin"] = metrics(mobile)

        select_tab(mobile, "board-editor")
        mobile.screenshot(path=str(OUT / "board-editor-437x1045.png"))
        report["screens"]["board-editor"] = metrics(mobile)
        mobile.close()

        tablet = browser.new_page(viewport={"width": 944, "height": 917}, device_scale_factor=1)
        tablet.on("console", lambda msg: report["console"].append({"type": msg.type, "text": msg.text}))
        tablet.on("pageerror", lambda exc: report["console"].append({"type": "pageerror", "text": str(exc)}))
        install_app(tablet)
        select_tab(tablet, "lvgl-layout")
        tablet.screenshot(path=str(OUT / "lvgl-944x917.png"))
        report["screens"]["lvgl-tablet"] = metrics(tablet)
        tablet.close()
        browser.close()

    report["errors"] = [event for event in report["console"] if event["type"] in {"error", "pageerror"}]
    report["passed"] = not report["errors"] and all(
        item["body"]["scrollWidth"] <= item["body"]["clientWidth"] + 1 and item["visibleUnlabeled"] == 0
        for item in report["screens"].values()
    )
    report["passed"] = report["passed"] and report["screens"]["pin"]["visiblePinPanes"] == 1
    (OUT / "responsive-audit.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({"passed": report["passed"], "screens": len(report["screens"]), "errors": report["errors"]}, indent=2))
    raise SystemExit(0 if report["passed"] else 1)


if __name__ == "__main__":
    main()

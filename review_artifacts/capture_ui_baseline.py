from __future__ import annotations

import json
import os
import re
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
OUT = ROOT / "review_artifacts" / os.environ.get("UI_AUDIT_DIR", "ui-baseline")
OUT.mkdir(parents=True, exist_ok=True)
FIXTURES = json.loads((ROOT / "review_artifacts" / "ui_fixtures.json").read_text(encoding="utf-8"))
SCRIPT_ORDER = [
    "main.js",
    "package-manager-live.js",
    "lvgl-registry.js",
    "lvgl-model.js",
    "lvgl-build.js",
    "lvgl-ui.js",
    "protocol-editor.js",
    "interrupt-configurator.js",
]


def payload_for(path: str, method: str):
    if path in FIXTURES:
        return 200, FIXTURES[path]
    if path.startswith("/api/board/"):
        key = path.split("/api/board/", 1)[1]
        return (200, FIXTURES["boards"].get(key)) if key in FIXTURES["boards"] else (404, {"error": "not found"})
    if path.startswith("/api/peripheral-instances/"):
        key = path.split("/api/peripheral-instances/", 1)[1]
        return (200, FIXTURES["peripherals"].get(key)) if key in FIXTURES["peripherals"] else (404, {"error": "not found"})
    if path.startswith("/api/clock-tree/"):
        key = path.split("/api/clock-tree/", 1)[1]
        return (200, FIXTURES["clock_payloads"].get(key)) if key in FIXTURES["clock_payloads"] else (404, {"error": "not found"})
    if path == "/api/clock-frequencies":
        return 200, {"frequencies": {}}
    if path.startswith("/api/sensor-job/") or path.startswith("/api/board-editor/draft/"):
        return 404, {"error": "not found"}
    if method == "POST":
        return 200, {"success": True, "files": {}, "artifacts": [], "overlay": "", "prj_conf": ""}
    return 200, {}


def build_mock_script() -> str:
    serializable = {
        "exact": {k: v for k, v in FIXTURES.items() if k.startswith("/api/")},
        "boards": FIXTURES["boards"],
        "peripherals": FIXTURES["peripherals"],
        "clock_payloads": FIXTURES["clock_payloads"],
    }
    data = json.dumps(serializable, ensure_ascii=False)
    return f"""
(() => {{
  const stores = {{ localStorage: new Map(), sessionStorage: new Map() }};
  for (const name of Object.keys(stores)) {{
    const map = stores[name];
    Object.defineProperty(window, name, {{
      configurable: true,
      value: {{
        getItem(key) {{ key=String(key); return map.has(key) ? map.get(key) : null; }},
        setItem(key, value) {{ map.set(String(key), String(value)); }},
        removeItem(key) {{ map.delete(String(key)); }},
        clear() {{ map.clear(); }},
        key(index) {{ return Array.from(map.keys())[index] || null; }},
        get length() {{ return map.size; }},
      }}
    }});
  }}
  const fixtures = {data};
  window.fetch = async function(input, init={{}}) {{
    const raw = typeof input === 'string' ? input : input.url;
    const method = String(init.method || (typeof input !== 'string' && input.method) || 'GET').toUpperCase();
    let path = raw;
    try {{ path = new URL(raw, 'http://fixture.local/').pathname; }} catch (_err) {{}}
    let status = 200;
    let payload;
    if (Object.prototype.hasOwnProperty.call(fixtures.exact, path)) payload = fixtures.exact[path];
    else if (path.startsWith('/api/board/')) {{
      const key = decodeURIComponent(path.slice('/api/board/'.length));
      payload = fixtures.boards[key]; if (!payload) {{status=404; payload={{error:'not found'}};}}
    }} else if (path.startsWith('/api/peripheral-instances/')) {{
      const key = decodeURIComponent(path.slice('/api/peripheral-instances/'.length));
      payload = fixtures.peripherals[key]; if (!payload) {{status=404; payload={{error:'not found'}};}}
    }} else if (path.startsWith('/api/clock-tree/')) {{
      const key = decodeURIComponent(path.slice('/api/clock-tree/'.length));
      payload = fixtures.clock_payloads[key]; if (!payload) {{status=404; payload={{error:'not found'}};}}
    }} else if (path === '/api/clock-frequencies') payload = {{frequencies: {{}}}};
    else if (path.startsWith('/api/sensor-job/') || path.startsWith('/api/board-editor/draft/')) {{status=404;payload={{error:'not found'}};}}
    else if (method === 'POST') payload = {{success:true,files:{{}},artifacts:[],overlay:'',prj_conf:''}};
    else payload = {{}};
    return new Response(JSON.stringify(payload), {{status, headers: {{'Content-Type':'application/json'}}}});
  }};
  if (!navigator.clipboard) Object.defineProperty(navigator, 'clipboard', {{value: {{writeText: async () => {{}}}}}});
  if (!URL.createObjectURL) URL.createObjectURL = () => 'blob:fixture';
  if (!URL.revokeObjectURL) URL.revokeObjectURL = () => {{}};
}})();
"""


def install_app(page):
    html = (WEB / "index.html").read_text(encoding="utf-8")
    html = re.sub(r"\s*<script\s+src=\"[^\"]+\"></script>", "", html)
    page.set_content(html, wait_until="load")
    page.add_script_tag(content=build_mock_script())
    for script_name in SCRIPT_ORDER:
        page.add_script_tag(content=(WEB / script_name).read_text(encoding="utf-8"))
    page.evaluate("document.dispatchEvent(new Event('DOMContentLoaded', {bubbles:true}))")
    page.wait_for_timeout(1000)


def run():
    audit = {"pages": [], "console": []}
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path="/usr/bin/chromium", args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
        page.on("console", lambda msg: audit["console"].append({"type": msg.type, "text": msg.text}))
        page.on("pageerror", lambda exc: audit["console"].append({"type": "pageerror", "text": str(exc)}))
        install_app(page)

        captures = [
            ("modules-1920x1080", 1920, 1080, "modules"),
            ("modules-1366x768", 1366, 768, "modules"),
            ("lvgl-1366x768", 1366, 768, "lvgl-layout"),
            ("pin-1366x768", 1366, 768, "configurator"),
            ("pin-1024x768", 1024, 768, "configurator"),
            ("board-editor-1280x800", 1280, 800, "board-editor"),
            ("protocols-1280x800", 1280, 800, "protocols"),
            ("packages-1024x768", 1024, 768, "packages"),
        ]

        for name, width, height, tab in captures:
            page.set_viewport_size({"width": width, "height": height})
            page.select_option('#appTabSelect', tab)
            page.wait_for_function('(value) => document.querySelector(`.tab-content[data-app-content=\"${value}\"]`)?.classList.contains(\"active\")', arg=tab)
            page.wait_for_timeout(700)
            metrics = page.evaluate(
                """(tab) => {
                  const body = document.body;
                  const content = document.querySelector(`.tab-content[data-app-content="${tab}"]`);
                  const visible = [...document.querySelectorAll('button, input, select, textarea, [tabindex], a[href]')]
                    .filter(el => { const r=el.getBoundingClientRect(); const s=getComputedStyle(el); return r.width>0&&r.height>0&&s.visibility!=='hidden'&&s.display!=='none'; });
                  const unnamed = visible.filter(el => !(el.getAttribute('aria-label')||el.getAttribute('title')||el.textContent||el.value||'').trim()).map(el => el.outerHTML.slice(0,180));
                  const tiny = visible.filter(el => { const r=el.getBoundingClientRect(); return r.width<32||r.height<32; }).map(el => { const r=el.getBoundingClientRect(); return {tag:el.tagName,id:el.id,cls:el.className,w:Math.round(r.width),h:Math.round(r.height),text:(el.textContent||el.getAttribute('aria-label')||'').trim().slice(0,50)}; }).slice(0,120);
                  const unlabeled = [...document.querySelectorAll('input:not([type="hidden"]), select, textarea')]
                    .filter(el => { const r=el.getBoundingClientRect(); return r.width>0&&r.height>0; })
                    .filter(el => !el.labels?.length&&!el.getAttribute('aria-label')&&!el.getAttribute('aria-labelledby')&&!el.getAttribute('title'))
                    .map(el => ({tag:el.tagName,id:el.id,placeholder:el.getAttribute('placeholder')||''}));
                  const clickDivs=[...document.querySelectorAll('.app-tab,.output-tab,.periph-item,.af-list li,.modcfg-module-item,.pcfg-instance-item,.clkcfg-node-item')]
                    .filter(el=>{const r=el.getBoundingClientRect();return r.width>0&&r.height>0;})
                    .filter(el=>!['BUTTON','A','INPUT','SELECT','TEXTAREA'].includes(el.tagName))
                    .map(el=>({tag:el.tagName,cls:el.className,role:el.getAttribute('role'),tabindex:el.getAttribute('tabindex'),text:(el.textContent||'').trim().slice(0,80)}));
                  const clipped = content ? [...content.querySelectorAll('*')].filter(el => { const r=el.getBoundingClientRect(); return r.width>0&&r.height>0&&(r.right>innerWidth+1||r.left<-1||r.bottom>innerHeight+1||r.top<-1); }).slice(0,100).map(el=>{const r=el.getBoundingClientRect();return {tag:el.tagName,id:el.id,cls:el.className,left:Math.round(r.left),right:Math.round(r.right),top:Math.round(r.top),bottom:Math.round(r.bottom)};}) : [];
                  return { tab, viewport:{w:innerWidth,h:innerHeight}, body:{scrollWidth:body.scrollWidth,clientWidth:body.clientWidth,scrollHeight:body.scrollHeight,clientHeight:body.clientHeight}, content:content?{scrollWidth:content.scrollWidth,clientWidth:content.clientWidth,scrollHeight:content.scrollHeight,clientHeight:content.clientHeight}:null, unnamed,unlabeled,tiny,clickDivs,clipped,activeElement:document.activeElement?.outerHTML?.slice(0,180)||'' };
                }""",
                tab,
            )
            audit["pages"].append({"name": name, **metrics})
            page.screenshot(path=str(OUT / f"{name}.png"), full_page=False)

        page.close()
        page = browser.new_page(viewport={"width": 1366, "height": 768}, device_scale_factor=1)
        page.on("console", lambda msg: audit["console"].append({"type": msg.type, "text": msg.text}))
        page.on("pageerror", lambda exc: audit["console"].append({"type": "pageerror", "text": str(exc)}))
        install_app(page)
        focus_trace = []
        for _ in range(30):
            page.keyboard.press("Tab")
            focus_trace.append(page.evaluate("""() => { const e=document.activeElement; const r=e?.getBoundingClientRect(); return {tag:e?.tagName,id:e?.id,cls:e?.className,text:(e?.textContent||e?.getAttribute('aria-label')||e?.getAttribute('placeholder')||'').trim().slice(0,80),x:r?Math.round(r.x):null,y:r?Math.round(r.y):null,w:r?Math.round(r.width):null,h:r?Math.round(r.height):null}; }"""))
        audit["focus_trace"] = focus_trace
        audit["global"] = page.evaluate("""() => { const tabs=[...document.querySelectorAll('.app-tab')]; const style=getComputedStyle(document.querySelector('.btn')); return {tabSemantics:tabs.map(t=>({text:t.textContent.trim(),tag:t.tagName,role:t.getAttribute('role'),tabindex:t.getAttribute('tabindex'),ariaSelected:t.getAttribute('aria-selected')})),appTabsRole:document.querySelector('.app-tabs')?.getAttribute('role'),lang:document.documentElement.lang,mainLandmarks:document.querySelectorAll('main').length,navLandmarks:document.querySelectorAll('nav').length,btnOutline:style.outline}; }""")
        browser.close()

    (OUT / "audit.json").write_text(json.dumps(audit, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"screenshots": len(captures), "console_events": len(audit["console"]), "audit": str(OUT / "audit.json")}, indent=2))


if __name__ == "__main__":
    run()

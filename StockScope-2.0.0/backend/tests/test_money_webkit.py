"""Optional browser component test, using real routes with an isolated owner.

Install Python Playwright and the WebKit browser to run. No external requests,
production credentials or unlabelled fixture screenshots are involved.
"""
import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import money

playwright = pytest.importorskip("playwright.sync_api")
WEB = Path(__file__).resolve().parents[1] / "app" / "web"
SHELL = """<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="stylesheet" href="/styles.css"><link rel="stylesheet" href="/money.css">
<p>Synthetic test data</p><main></main><script type="module">
import {renderMoney} from "/money.js"
const ctx = {
  api:async(path, options={})=>{
    const r=await fetch(path,{...options,headers:{"Content-Type":"application/json"},body:JSON.stringify(options.body)});
    if(!r.ok) throw new Error((await r.json()).detail);
    return r.json();
  },
  go:page=>renderMoney(document.querySelector("main"),ctx,page), toast:()=>{}
};
window.go=ctx.go;
ctx.go("plan");
</script>"""


def test_money_webkit():
    app = FastAPI()
    money.init_money()
    app.include_router(money.router_for(lambda: "synthetic-user"))
    client = TestClient(app)

    def route(request):
        path = request.request.url.split("https://local.test")[-1]
        if path == "/":
            request.fulfill(content_type="text/html", body=SHELL)
        elif path in ("/styles.css", "/money.css", "/money.js"):
            request.fulfill(path=WEB / path[1:])
        elif path.startswith("/money"):
            response = client.request(request.request.method, path, json=json.loads(request.request.post_data or "null"))
            request.fulfill(status=response.status_code, content_type="application/json", body=response.text)
        else:
            request.abort()

    with playwright.sync_playwright() as runtime:
        browser = runtime.webkit.launch()
        page = browser.new_page(viewport={"width":375, "height":667}, is_mobile=True, has_touch=True)
        page.set_default_timeout(4500)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.route("**/*", route)
        page.goto("https://local.test/")

        def click(text):
            page.get_by_text(text, exact=True).first.click()

        def fill(key, value):
            page.locator(f'input[name="{key}"]:visible').first.fill(str(value))

        def save(label):
            with page.expect_response(lambda response: response.request.method == "POST") as info:
                click(label)
            assert info.value.ok, info.value.text()
            page.wait_for_function("!document.querySelector('button:disabled')")

        fill("settled_cad", 2000)
        save("Save opening cash")
        click("What stays protected?")
        fill("emergency_cad", 150)
        fill("pay_cap", 150)
        save("Save limits")
        click("Add a bill or savings commitment")
        fill("name", "Rent")
        fill("amount", 650)
        save("Add bill")
        click("What does each job pay?")
        fill("name", "Shifts")
        fill("amount", 1000)
        save("Add job")
        fill("amount", 1000)
        save("Confirm pay")
        assert page.locator(".money-lead").inner_text() == "C$150.00"
        save("Record transfer")
        click("Pending transfer · C$150.00")
        save("Confirm cleared at broker")
        page.evaluate("go('portfolio')")
        assert page.locator(".money-lead").inner_text() == "C$2,150.00"
        click("Add a holding")
        fill("symbol", "TEST.NE")
        fill("quantity", 5)
        fill("price", 12)
        save("Save holding")
        assert page.locator(".money-stock").inner_text() == "TEST.NE"
        click("Import holdings from CSV")
        page.locator("[type=file]").set_input_files(dict(name="test.csv", mimeType="text/csv",
            buffer=b"symbol,market,currency,account,quantity,price\nTEST,US,USD,TFSA,10,30"))
        save("Preview import")
        save("Import 1 holdings")
        assert page.locator(".money-stock").count() == 2
        for view in ("plan", "portfolio"):
            page.evaluate(f"go('{view}')")
            page.evaluate("document.querySelectorAll('details').forEach(el=>el.open=true)")
            for width,height in ((375,667),(390,844),(430,932),(667,375),(375,320)):
                page.set_viewport_size(dict(width=width,height=height))
                for scale in (100,150):
                    page.evaluate(f"document.documentElement.style.fontSize='{scale}%'")
                    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        assert not errors
        browser.close()

"""Run with python tests/browser_alerts.py after installing Playwright WebKit.

Exercises browser permission and installation paths with local synthetic data.
The PushManager is a test double. No notification leaves this machine.
"""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from playwright.sync_api import sync_playwright


WEB = Path(__file__).resolve().parents[1] / "app" / "web"


class Shell(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path == "/sw.js" or self.path.startswith("/api/"):
            script = self.path == "/sw.js"
            self.send_response(200 if script or self.path == "/api/mock" else 401)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Type", "text/javascript" if script else "application/json")
            self.end_headers()
            if script:
                src = (WEB / "sw.js").read_text()
                self.wfile.write(src.replace("stockscope-shell-v11", self.server.release).encode())
            else:
                self.wfile.write(b'{"synthetic":true}')
            return
        if self.path == "/harness":
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(b'<link rel="stylesheet" href="styles.css"><main></main><output></output>')
            return
        super().do_GET()


HARNESS = """
async () => {
  await caches.open("another-application");
  await caches.open("stockscope-shell-v8");
  const alerts = await import("./alerts.js");
  const registration = await Promise.race([alerts.prepareAlerts(),new Promise((_, reject) =>
    setTimeout(() => reject(new Error("Worker unavailable. Check each shell asset.")),5000))]);
  await navigator.serviceWorker.ready;
  const root = document.querySelector("main");
  const state = {
    settings:{enabled:false,quiet_start:22,quiet_end:7,morning_hour:8,frequency:"changes"},
    status:{state:"Awaiting scheduler",devices:0,requested:0,covered:0,missed_cycles:0,overdue_seconds:660},
    public_key:"dGVzdA",unread:0
  };
  window.calls = [];
  const ctx = {
    api:async (path,options={})=>{
      calls.push([path,options.method]);
      if (path.startsWith("/monitor/inbox/")) return {symbol:"SYNT.NE", market:"CA", current:false};
      if (path==="/monitor") {
        if(options.body) state.settings=options.body;
        return state;
      }
      return {items:[],unread:0};
    },
    toast:msg=>document.querySelector("output").textContent = msg,
    esc:String, stock:(symbol,market)=>calls.push([symbol,market]), go:()=>{}, refreshBell:()=>{}
  };
  window.render = () => alerts.renderAlerts(root,ctx);
  Object.defineProperty(window,"PushManager",{value:{},configurable:true});
  Object.defineProperty(window,"Notification",{value:{permission:"denied"},configurable:true});
  Object.defineProperty(registration,"pushManager",{value:{
    subscribe:async options=>{
      calls.push(["subscribe",options.userVisibleOnly,navigator.userActivation.isActive]);
      return {toJSON:()=>({}), unsubscribe:async()=>true};
    },
    getSubscription:async()=>null
  }});
  await window.render();
}
"""


def main():
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Shell, directory=str(WEB)))
    server.release = "stockscope-shell-v11"
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as engine:
            browser = engine.webkit.launch()
            context = browser.new_context(viewport={"width":375,"height":667})
            page = context.new_page()
            page.set_default_timeout(6000)
            errors = []
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.goto(f"http://127.0.0.1:{server.server_port}/harness")
            page.evaluate(HARNESS)
            page.get_by_text("Permission denied", exact=False).wait_for()
            page.wait_for_function("async () => !(await caches.keys()).includes('stockscope-shell-v8')")
            assert "another-application" in page.evaluate("caches.keys()")
            assert page.evaluate("document.documentElement.scrollWidth <= 375")
            page.evaluate("async () => {Notification.permission='default'; await window.render();}")
            page.get_by_role("button", name="Enable alerts").click()
            page.get_by_role("button", name="Send test alert").wait_for()
            assert ["subscribe", True, True] in page.evaluate("calls")
            assert ["/monitor/subscription", "POST"] in page.evaluate("calls")
            page.get_by_role("button", name="Unsubscribe this device").click()
            page.get_by_role("button", name="Enable alerts").wait_for()
            assert any(call[1] == "DELETE" for call in page.evaluate("calls"))
            page.evaluate("async () => {location.hash='alerts?id='+'1'.repeat(32); await window.render()}")
            assert ["SYNT.NE", "CA"] in page.evaluate("calls")
            page.get_by_text("Expired.", exact=False).wait_for()
            assert not errors, errors
            # A new shell must wait for an open form, then take over on cold start.
            page.evaluate("document.body.insertAdjacentHTML('beforeend','<input id=draft value=unsaved>')")
            server.release = "stockscope-shell-next"
            page.evaluate("async () => await (await navigator.serviceWorker.ready).update()")
            page.wait_for_function("async () => !!(await navigator.serviceWorker.ready).waiting")
            assert page.locator("#draft").input_value() == "unsaved"
            origin = f"http://127.0.0.1:{server.server_port}"
            recovered = context.new_page()
            recovered.set_default_timeout(9000)
            page.close()
            recovered.goto(origin+"/harness")
            recovered.wait_for_function("async () => !(await caches.keys()).includes('stockscope-shell-v11')")
            assert "stockscope-shell-next" in recovered.evaluate("caches.keys()")
            assert recovered.evaluate("async () => (await (await fetch('/api/mock')).json()).synthetic")
            assert not recovered.evaluate("async () => !!(await caches.match('/api/mock'))")
            context.set_offline(True)
            recovered.goto(origin+"/")
            assert recovered.title() == "StockScope"
            assert recovered.evaluate("fetch('/api/mock').then(()=>false,()=>true)")
            # Offline reload and a cold offline page must both land on the
            # cached shell, not a browser error page. Private API traffic
            # stays uncached and fails honestly while offline.
            recovered.reload()
            assert recovered.title() == "StockScope"
            cold = context.new_page()
            cold.set_default_timeout(9000)
            cold.goto(origin+"/")
            assert cold.title() == "StockScope"
            assert cold.evaluate("fetch('/api/mock').then(()=>false,()=>true)")
            assert not cold.evaluate("async () => !!(await caches.match('/api/mock'))")
            cold.close()
            context.set_offline(False)
            assert recovered.evaluate("async () => (await (await fetch('/api/mock')).json()).synthetic")
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
    print("WebKit alert controls, denied permission, direct opt-in, revalidation cache isolation, upgrade and offline recovery passed (simulated push).")


if __name__ == "__main__":
    main()

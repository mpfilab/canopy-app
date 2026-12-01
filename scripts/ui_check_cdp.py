"""Drive headless Chrome over the DevTools protocol: run the steps given as a Python file that defines `async def run(p)`.
p.js(expr) evaluates JS (awaits promises); p.shot(name) saves a PNG; p.errors lists console errors / exceptions."""
import asyncio, base64, json, subprocess, sys, time, urllib.request, importlib.util
import websockets

OUT = sys.argv[2]


class Page:
    def __init__(self, ws):
        self.ws, self.n, self.errors, self.pending = ws, 0, [], {}

    async def pump(self):
        async for raw in self.ws:
            m = json.loads(raw)
            if "id" in m and m["id"] in self.pending:
                self.pending.pop(m["id"]).set_result(m)
            elif m.get("method") == "Runtime.exceptionThrown":
                d = m["params"]["exceptionDetails"]
                self.errors.append("EXC " + (d.get("exception", {}).get("description") or d.get("text", ""))[:400])
            elif m.get("method") == "Runtime.consoleAPICalled" and m["params"]["type"] == "error":
                self.errors.append("console.error " + " ".join(str(a.get("value", a.get("description", "")))[:300] for a in m["params"]["args"]))
            elif m.get("method") == "Page.javascriptDialogOpening":
                asyncio.ensure_future(self.cmd("Page.handleJavaScriptDialog", accept=True))

    async def cmd(self, method, **params):
        self.n += 1
        fut = asyncio.get_event_loop().create_future()
        self.pending[self.n] = fut
        await self.ws.send(json.dumps(dict(id=self.n, method=method, params=params)))
        return await asyncio.wait_for(fut, 60)

    async def js(self, expr):
        r = await self.cmd("Runtime.evaluate", expression=f"(async () => {{ {expr} }})()", awaitPromise=True, returnByValue=True)
        res = r.get("result", {})
        if "exceptionDetails" in res:
            raise RuntimeError(res["exceptionDetails"].get("exception", {}).get("description", str(res["exceptionDetails"]))[:500])
        return res.get("result", {}).get("value")

    async def shot(self, name):
        r = await self.cmd("Page.captureScreenshot", format="jpeg", quality=80)
        open(f"{OUT}/{name}.jpg", "wb").write(base64.b64decode(r["result"]["data"]))

    async def click(self, x, y):
        for t in ("mousePressed", "mouseReleased"):
            await self.cmd("Input.dispatchMouseEvent", type=t, x=x, y=y, button="left", clickCount=1)

    async def key(self, key, code, mods=0, vk=0):
        for t in ("keyDown", "keyUp"):
            await self.cmd("Input.dispatchKeyEvent", type=t, key=key, code=code, modifiers=mods, windowsVirtualKeyCode=vk)


async def main():
    port = 9333
    proc = subprocess.Popen(["google-chrome", "--headless=new", f"--remote-debugging-port={port}", "--window-size=1500,950", "--no-first-run",
                             f"--user-data-dir={OUT}/../chrome-profile", "--disable-gpu", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try:
                tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json")); break
            except Exception:
                time.sleep(0.2)
        ws_url = next(t["webSocketDebuggerUrl"] for t in tabs if t["type"] == "page")
        async with websockets.connect(ws_url, max_size=50_000_000) as ws:
            p = Page(ws)
            asyncio.ensure_future(p.pump())
            for d in ("Page", "Runtime"):
                await p.cmd(d + ".enable")
            spec = importlib.util.spec_from_file_location("steps", sys.argv[1]); mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
            await mod.run(p)
            print("ERRORS:", p.errors or "none")
    finally:
        proc.terminate()

asyncio.run(main())

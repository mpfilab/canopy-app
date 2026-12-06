"""v0.15 browser check: take in plants that were already cut - (1) the ZIP, (2) the unpacked files - on the single-plant upload page.
    python scripts/ui_check_cdp.py scripts/ui_check_import_v015.py <shots dir>   (env UITEST_URL, UITEST_EID = empty experiment, UITEST_ZIP, UITEST_DIR)"""
import asyncio, glob, os
A = os.environ.get("UITEST_URL", "http://127.0.0.1:8701/")
EID, ZIP, DIR = os.environ["UITEST_EID"], os.environ["UITEST_ZIP"], os.environ["UITEST_DIR"]
W = "await new Promise(r => setTimeout(r, %d));"
CLICK = "[...document.querySelectorAll('%s')].find(b => b.textContent.includes('%s')).click();"

async def choose(p, files):
    r = lambda m: m.get("result", m)
    doc = r(await p.cmd("DOM.getDocument"))
    node = r(await p.cmd("DOM.querySelector", nodeId=doc["root"]["nodeId"], selector="input[type=file][accept]"))
    await p.cmd("DOM.setFileInputFiles", nodeId=node["nodeId"], files=files)
    await asyncio.sleep(1)

async def run(p):
    await p.cmd("Page.navigate", url=A); await asyncio.sleep(2)
    await p.js(f"localStorage.setItem('canopy.eid', '{EID}'); localStorage.setItem('canopy.mode', 'analysis'); location.reload();"); await asyncio.sleep(3)
    await p.js(CLICK % ('.stepper .stp', '照片來源') + W % 800)
    print("source cards:", await p.js("return [...document.querySelectorAll('.mcard')].map(c => c.textContent.slice(0, 14))"))
    await p.js(CLICK % ('.mcard', '單株') + W % 1500)
    files = sorted(glob.glob(DIR + "/**/*plant-0[12]*.png", recursive=True)) + glob.glob(DIR + "/manifest.csv")
    await choose(p, files)
    print("files:", len(files), "| panel:", await p.js("return document.querySelector('.panel')?.innerText.replace(/\\n/g, ' ').slice(0, 150)"))
    await p.shot("i1_cut_files_recognised")
    await p.js(CLICK % ('.panel button', '開始匯入'))
    for _ in range(120):
        await asyncio.sleep(1)
        if await p.js("return !!document.querySelector('.panel.ok')"): break
    print("result:", await p.js("return document.querySelector('.panel.ok')?.innerText.replace(/\\n/g, ' ').slice(0, 200)"))
    await choose(p, [ZIP])
    print("zip panel:", await p.js("return document.querySelector('.panel:not(.ok)')?.innerText.replace(/\\n/g, ' ').slice(0, 80)"))
    await p.js(CLICK % ('.panel button', '開始匯入'))
    for _ in range(180):
        await asyncio.sleep(1)
        if await p.js("return !!document.querySelector('.panel.ok') && !document.querySelector('.drop progress')"): break
    print("result:", await p.js("return document.querySelector('.panel.ok')?.innerText.replace(/\\n/g, ' ').slice(0, 200)"))
    print("experiment:", await p.js(f"return fetch('/api/exps/{EID}').then(r => r.json()).then(e => e.images.length + ' plants, conditions ' + e.conditions.join(',') + ', spectral keys ' + e.spectral_keys.length)"))

"""v0.15 browser check of the upload itself: choose the files of one capture (colour + 16 bands + an index picture) in the
page's own file input and see that the page sends the colour photo as a frame, the bands as bands and skips the rest.
    python scripts/ui_check_cdp.py scripts/ui_check_upload_v015.py <shots dir>   (env UITEST_URL, UITEST_EID = empty experiment, UITEST_FILES = folder, UITEST_CAP = capture)"""
import asyncio, glob, os
A = os.environ.get("UITEST_URL", "http://127.0.0.1:8701/")
EID, D, CAP = os.environ["UITEST_EID"], os.environ["UITEST_FILES"], os.environ["UITEST_CAP"]
W = "await new Promise(r => setTimeout(r, %d));"
CLICK = "[...document.querySelectorAll('%s')].find(b => b.textContent.includes('%s')).click();"

async def run(p):
    await p.cmd("Page.navigate", url=A); await asyncio.sleep(2)
    await p.js(f"localStorage.setItem('canopy.eid', '{EID}'); localStorage.setItem('canopy.mode', 'analysis'); location.reload();"); await asyncio.sleep(3)
    await p.js(CLICK % ('.stepper .stp', '照片來源') + W % 800)
    await p.js(CLICK % ('.mcard', '整張照片') + W % 1500)
    print("checkbox:", await p.js("return [...document.querySelectorAll('label.chk')].filter(l => l.textContent.includes('波段')).map(l => l.textContent.trim() + ' checked=' + l.querySelector('input').checked)"))
    files = sorted(glob.glob(f"{D}/{CAP}__*.png"))
    print("files chosen:", len(files), [os.path.basename(f).split("__")[1] for f in files])
    r = lambda m: m.get("result", m)
    doc = r(await p.cmd("DOM.getDocument"))
    node = r(await p.cmd("DOM.querySelector", nodeId=doc["root"]["nodeId"], selector="input[type=file][accept]"))
    await p.cmd("DOM.setFileInputFiles", nodeId=node["nodeId"], files=files)
    for _ in range(120):
        await asyncio.sleep(1)
        if await p.js("return !!document.querySelector('.panel.ok')"): break
    print("note:", await p.js("return [...document.querySelectorAll('.panel.ok p')].map(e => e.textContent)"))
    await p.shot("u1_upload_done")
    print("frames now:", await p.js(f"return fetch('/api/exps/{EID}/frames').then(r => r.json()).then(f => f.map(x => x.filename + ' bands=' + x.n_bands + ' plants=' + x.plants.length))"))

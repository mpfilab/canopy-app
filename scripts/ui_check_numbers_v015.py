"""v0.15 browser check: a photo was counted as 7 plants and has 6. Delete the extra seed in the editor: the numbers close
up, the other photos follow the rule; then give a plant another number (swap).
    python scripts/ui_check_cdp.py scripts/ui_check_numbers_v015.py <shots dir>   (env UITEST_URL, UITEST_EID, UITEST_FID = frame with one plant too many)"""
import asyncio, os
A = os.environ.get("UITEST_URL", "http://127.0.0.1:8701/")
EID, FID = os.environ["UITEST_EID"], os.environ["UITEST_FID"]
W = "await new Promise(r => setTimeout(r, %d));"
CLICK = "[...document.querySelectorAll('%s')].find(b => b.textContent.includes('%s')).click();"
SETVAL = "const set = (el, v) => { Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(el, v); el.dispatchEvent(new Event('input', { bubbles: true })) };"
TABLE = f"return fetch('/api/exps/{EID}/frames/folders').then(r => r.json()).then(t => t.rows[0].frames.map(f => f.id.slice(-1) + ':' + f.light + ' n=' + f.n + ' start=' + f.start).join(' | '))"
FRAME = f"return fetch('/api/exps/{EID}/frames/{FID}').then(r => r.json()).then(f => ({{ numbers: [...new Set(f.seeds.map(s => s.plant))].sort((a, b) => a - b), areas: f.result.plants.map(p => [p.plant, p.area]) }}))"

async def busy(p):
    for _ in range(120):
        await asyncio.sleep(0.5)
        if not await p.js("return [...document.querySelectorAll('.muted.small')].some(e => e.textContent.includes('計算中'))"): break
    await asyncio.sleep(1.5)

async def run(p):
    await p.cmd("Page.navigate", url=A); await asyncio.sleep(2)
    await p.js(f"localStorage.setItem('canopy.eid', '{EID}'); localStorage.setItem('canopy.mode', 'analysis'); location.reload();"); await asyncio.sleep(3)
    await p.js(CLICK % ('.stepper .stp', '照片來源') + W % 800)
    await p.js(CLICK % ('.mcard', '整張照片') + W % 1500)
    await p.js(CLICK % ('.stepper.sub .stp', '逐張檢查分株') + W % 2500)
    print("before:", await p.js(TABLE))
    fr = await p.js(FRAME); print("frame", FID, "numbers", fr["numbers"])
    small = min(fr["areas"], key=lambda a: a[1])[0]
    # open the photo with one plant too many
    await p.js(f"[...document.querySelectorAll('.fcard .fimg')].find(b => b.querySelector('img')?.src.includes('/{FID}/')).click();" + W % 2500)
    print("hint shown:", await p.js("return [...document.querySelectorAll('p.small.muted')].some(e => e.textContent.includes('電腦多數了一株'))"))
    # select the seed of the smallest "plant" (the split-off piece) by clicking it, then delete it
    pos = await p.js(f"const f = await fetch('/api/exps/{EID}/frames/{FID}').then(r => r.json()); const s = f.seeds.find(s => s.plant === {small}); const svg = [...document.querySelectorAll('svg')].find(v => v.querySelector('circle')); svg.scrollIntoView({{ block: 'center' }}); await new Promise(r => setTimeout(r, 500)); const b = svg.getBoundingClientRect(); return [b.left + s.x / f.size[0] * b.width, b.top + s.y / f.size[1] * b.height]")
    for t in ("mousePressed", "mouseReleased"):
        await p.cmd("Input.dispatchMouseEvent", type=t, x=pos[0], y=pos[1], button="left", clickCount=1)
    await asyncio.sleep(0.8)
    print("click at", [round(v) for v in pos], "viewport", await p.js("return [innerWidth, innerHeight]"))
    print("selected:", await p.js("return document.querySelector('.renum')?.innerText.replace(/\\n/g, ' ')"))
    await p.shot("n1_extra_seed_selected")
    await p.js(CLICK % ('.ctrl button', '刪除這個點')); await busy(p)
    fr = await p.js(FRAME); print("after delete: numbers", fr["numbers"])
    print("note:", await p.js("return [...document.querySelectorAll('p.okmsg')].map(e => e.textContent).filter(t => t.includes('株變成')).join('')"))
    print("after: ", await p.js(TABLE))
    await p.shot("n2_numbers_closed_up")
    # give plant with the highest number the number of the first one: the two swap
    hi, lo = fr["numbers"][-1], fr["numbers"][0]
    pos = await p.js(f"const f = await fetch('/api/exps/{EID}/frames/{FID}').then(r => r.json()); const s = f.seeds.find(s => s.plant === {hi}); window._xy = [s.x, s.y]; const svg = [...document.querySelectorAll('svg')].find(v => v.querySelector('circle')); svg.scrollIntoView({{ block: 'center' }}); await new Promise(r => setTimeout(r, 500)); const b = svg.getBoundingClientRect(); return [b.left + s.x / f.size[0] * b.width, b.top + s.y / f.size[1] * b.height]")
    for t in ("mousePressed", "mouseReleased"):
        await p.cmd("Input.dispatchMouseEvent", type=t, x=pos[0], y=pos[1], button="left", clickCount=1)
    await asyncio.sleep(0.8)
    await p.js(SETVAL + f"const i = document.querySelector('.renum input'); i.focus(); set(i, '{lo}');" + W % 300)
    await p.js(CLICK % ('.renum button', '改號')); await busy(p)
    print(f"plant {hi} -> {lo}: seed at the same place now has number", await p.js(f"const f = await fetch('/api/exps/{EID}/frames/{FID}').then(r => r.json()); return [f.seeds.find(s => s.x === window._xy[0] && s.y === window._xy[1]).plant, [...new Set(f.seeds.map(s => s.plant))].sort((a, b) => a - b)]"))
    await p.shot("n3_number_typed")

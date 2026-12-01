import asyncio
A = "http://127.0.0.1:8700/"
DEMO = "20261126_221840_0626_A-2_Claude"
W = "await new Promise(r => setTimeout(r, %d));"

async def run(p):
    await p.cmd("Page.navigate", url=A); await asyncio.sleep(1.5)
    await p.js(f"localStorage.setItem('canopy.mode','frames'); localStorage.setItem('canopy.eid','{DEMO}');")
    await p.cmd("Page.navigate", url=A); await asyncio.sleep(2.5)
    print("tabs:", await p.js("return [...document.querySelectorAll('.modes button')].map(b => b.textContent + (b.className ? '*' : ''))"))
    print("stepper:", await p.js("return [...document.querySelectorAll('.stepper:not(.sub) .stp')].map(b => b.textContent + (b.classList.contains('on') ? ' <on>' : ''))"))
    await p.shot("1_open")
    # step 1: sources
    await p.js("document.querySelector('.stepper:not(.sub) .stp').click();" + W % 1500)
    print("sources:", await p.js("return [...document.querySelectorAll('.mcard')].map(b => b.querySelector('b').textContent + (b.classList.contains('on') ? ' <on>' : ''))"))
    print("sub steps:", await p.js("return [...document.querySelectorAll('.stepper.sub .stp')].map(b => b.textContent + (b.classList.contains('on') ? ' <on>' : ''))"))
    await p.shot("2_source_frames_c")
    # b: editor, add a seed, undo with the button, add again, undo with Ctrl+Z
    await p.js("document.querySelectorAll('.stepper.sub .stp')[1].click();" + W % 1800)
    info = await p.js("document.querySelector('.frameview').scrollIntoView({block:'center'});" + W % 300 + "const b = document.querySelector('.frameview svg').getBoundingClientRect(); return {x: b.x, y: b.y, w: b.width, h: b.height, seeds: document.querySelectorAll('.frameview svg g').length}")
    print("editor:", info)
    cx, cy = info["x"] + info["w"] * 0.5, info["y"] + info["h"] * 0.93          # black cloth near the bottom edge: off any plant
    undo = "return [...document.querySelectorAll('button')].find(b => b.textContent.includes('復原上一步')).outerHTML.replace(/title=\"[^\"]*\"/, '')"
    print("undo before:", await p.js(undo))
    await p.click(cx, cy); await asyncio.sleep(2)
    print("after add: seeds", await p.js("return document.querySelectorAll('.frameview svg g').length"), "|", await p.js(undo))
    await p.js("[...document.querySelectorAll('button')].find(b => b.textContent.includes('復原上一步')).click();" + W % 2000)
    print("after undo button: seeds", await p.js("return document.querySelectorAll('.frameview svg g').length"))
    # manual region: 3 corners, undo one corner with Ctrl+Z, add again, close, then undo the finished region
    await p.js("[...document.querySelectorAll('.seg button')].find(b => b.textContent === '手動圈選').click(); [...document.querySelectorAll('.toolbar .chip')].find(b => b.textContent.includes('不是植株')).click();" + W % 300)
    b = await p.js("const b = document.querySelector('.frameview svg').getBoundingClientRect(); return {x: b.x, y: b.y, w: b.width, h: b.height}")
    pts = [(0.45, 0.90), (0.55, 0.90), (0.55, 0.97), (0.45, 0.97)]
    for fx, fy in pts[:3]:
        await p.click(b["x"] + b["w"] * fx, b["y"] + b["h"] * fy); await asyncio.sleep(0.2)
    print("corners:", await p.js("return document.querySelector('.regionbar span').textContent.slice(-8)"))
    await p.key("z", "KeyZ", mods=2, vk=90); await asyncio.sleep(0.3)
    print("after Ctrl+Z:", await p.js("return document.querySelector('.regionbar span').textContent.slice(-8)"))
    for fx, fy in pts[2:]:
        await p.click(b["x"] + b["w"] * fx, b["y"] + b["h"] * fy); await asyncio.sleep(0.2)
    await p.click(b["x"] + b["w"] * pts[0][0], b["y"] + b["h"] * pts[0][1]); await asyncio.sleep(2)
    print("regions saved:", await p.js(f"return (await fetch('/api/exps/{DEMO}/frames/f0001').then(r => r.json())).regions.length"), "| list:", await p.js("return [...document.querySelectorAll('.chip.static')].map(c => c.textContent)"))
    await p.shot("3_region_done")
    await p.key("z", "KeyZ", mods=2, vk=90); await asyncio.sleep(2)
    f = await p.js(f"const f = await fetch('/api/exps/{DEMO}/frames/f0001').then(r => r.json()); return {{regions: f.regions.length, seeds: f.seeds.length, stale: f.summary.cut.stale}}")
    print("after Ctrl+Z on the finished region:", f)
    # source: library, upload
    await p.js("window.scrollTo(0, 0); [...document.querySelectorAll('.mcard')].find(b => b.textContent.includes('資料庫')).click();" + W % 2500)
    print("library:", await p.js("return document.querySelector('.intro h2')?.textContent + ' | ' + (document.querySelector('.sticky.top')?.textContent || '').slice(0, 60)"))
    await p.shot("4_source_library")
    await p.js("[...document.querySelectorAll('.mcard')].find(b => b.textContent.includes('單株照片')).click();" + W % 800)
    print("upload:", await p.js("return document.querySelector('.intro h2')?.textContent"))
    # step 2: open an image -> delete button exists
    await p.js("document.querySelectorAll('.stepper:not(.sub) .stp')[1].click();" + W % 1500 + "document.querySelector('.tile')?.click();" + W % 1500)
    print("review buttons:", await p.js("return [...document.querySelectorAll('.bigbtns button')].map(b => b.textContent)"))
    await p.shot("5_review_delete_button")
    # experiment bar: create, rename, delete (confirm dialogs are accepted by the driver)
    await p.js("window.scrollTo(0, 0); const i = document.querySelector('.expbar input.txt'); const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set; set.call(i, 'UI 刪除測試（Claude）'); i.dispatchEvent(new Event('input', {bubbles: true}));" + W % 300 + "[...document.querySelectorAll('.expbar button')].find(b => b.textContent === '建立新實驗').click();" + W % 1500)
    print("created:", await p.js("return document.querySelector('.expbar select').selectedOptions[0].textContent + ' | sources: ' + document.querySelectorAll('.mcard').length + ' | selected source: ' + document.querySelectorAll('.mcard.on').length"))
    await p.js("[...document.querySelectorAll('.expbar button')].find(b => b.textContent === '改名／刪除').click();" + W % 400)
    await p.shot("6_new_experiment_manage")
    await p.js("[...document.querySelectorAll('.expbar button')].find(b => b.textContent === '刪除這個實驗').click();" + W % 2000)
    print("after delete:", await p.js("return document.querySelector('.expbar select').value === '' ? 'no experiment selected' : document.querySelector('.expbar select').value"),
          "| still listed:", await p.js("return [...document.querySelectorAll('.expbar option')].some(o => o.textContent.includes('UI 刪除測試'))"))
    # tools
    for t in ("比例尺", "整盤", "說明"):
        await p.js(f"[...document.querySelectorAll('.modes button')].find(b => b.textContent.includes('{t}')).click();" + W % 1200)
        print(t, "->", await p.js("return (document.querySelector('.card h2')?.textContent || document.querySelector('h2')?.textContent || '').slice(0, 40)"))

import asyncio
A = "http://127.0.0.1:8700/"
E = "20261126_233210_Claude"
W = "await new Promise(r => setTimeout(r, %d));"
FR = f"return (await fetch('/api/exps/{E}/frames').then(r => r.json())).map(f => [f.id, f.meta.light, f.plants.join(','), f.hold ? 'HOLD' : '', f.cut ? (f.cut.stale ? 'stale' : 'cut' + f.cut.n) : 'uncut', f.meta.order])"

async def run(p):
    await p.cmd("Page.navigate", url=A); await asyncio.sleep(1.2)
    await p.js(f"localStorage.setItem('canopy.mode','analysis'); localStorage.setItem('canopy.eid','{E}');")
    await p.cmd("Page.navigate", url=A); await asyncio.sleep(2.5)
    await p.js("[...document.querySelectorAll('.mcard')].find(b => b.textContent.includes('整張照片')).click();" + W % 2500)
    print("sub step:", await p.js("return [...document.querySelectorAll('.stepper.sub .stp.on')].map(b => b.textContent)"), "| cards:", await p.js("return document.querySelectorAll('.fcard').length"))
    print("bar:", await p.js("return [...document.querySelectorAll('.toolbar button')].map(b => b.textContent + (b.disabled ? ' (disabled)' : ''))"))
    await p.js("document.querySelector('.fgrid').scrollIntoView({block: 'center'});" + W % 1500)
    await p.shot("b1_grid")
    # hold the third photo, apply an arrangement to the photos that are not cut
    await p.js("[...document.querySelectorAll('.fcard')][2].querySelector('button.small').click();" + W % 1200)
    await p.js("const s = document.querySelector('.panel select'); const set = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set; set.call(s, 'col_tb_lr'); s.dispatchEvent(new Event('change', {bubbles: true}));" + W % 300 + "[...document.querySelectorAll('.panel button')].find(b => b.textContent.includes('套用到還沒切的')).click();" + W % 6000)
    print("after layout:", await p.js(FR)); print("msg:", await p.js("return document.querySelector('.panel p').textContent"))
    await p.shot("b2_grid_col_order_hold")
    # cut all the rest (confirm is accepted by the driver)
    await p.js("[...document.querySelectorAll('.toolbar button')].find(b => b.textContent.includes('一鍵切出其餘')).click();" + W % 9000)
    print("after cut-all:", await p.js(FR))
    print("filter + view:", await p.js("return [...document.querySelectorAll('.chips .chip.on')].map(b => b.textContent) + ' | cards ' + document.querySelectorAll('.fcard').length"))
    # open the held photo, number by clicking: bottom-right plant first
    await p.js("document.querySelector('.fcard .fimg').click();" + W % 2000)
    await p.js("[...document.querySelectorAll('.seg button')].find(b => b.textContent === '點選順序編號').click();" + W % 300 + "document.querySelector('.frameview').scrollIntoView({block: 'center'});" + W % 400)
    b = await p.js("const b = document.querySelector('.frameview svg').getBoundingClientRect(); return {x: b.x, y: b.y, w: b.width, h: b.height}")
    for fx, fy in ((0.62, 0.64), (0.23, 0.65), (0.61, 0.22)):          # 0630 frame: bottom-right, bottom-left, top-right; the 4th is left for 'finish'
        await p.click(b["x"] + b["w"] * fx, b["y"] + b["h"] * fy); await asyncio.sleep(0.3)
    print("numbering:", await p.js("return document.querySelector('.toolbar span.small').textContent.slice(-12) + ' | labels ' + [...document.querySelectorAll('.frameview svg text')].map(t => t.textContent)"))
    await p.shot("b3_number_by_click")
    await p.js("[...document.querySelectorAll('.toolbar button')].find(b => b.textContent.includes('完成')).click();" + W % 2500)
    f = await p.js(f"const f = await fetch('/api/exps/{E}/frames/f0003').then(r => r.json()); return f.result.plants.map(q => [q.plant, q.cx, q.cy])")
    print("f0003 plants [number, cx, cy]:", f)
    # undo brings the old numbers back; per-photo order in the settings
    await p.js("[...document.querySelectorAll('button')].find(b => b.textContent.includes('復原上一步')).click();" + W % 2500)
    print("after undo:", await p.js(f"const f = await fetch('/api/exps/{E}/frames/f0003').then(r => r.json()); return f.result.plants.map(q => [q.plant, q.cx, q.cy])"))
    print("hold button:", await p.js("return [...document.querySelectorAll('button')].filter(b => b.textContent.includes('🚩')).map(b => b.textContent)"))
    await p.js("[...document.querySelectorAll('.ctrl button')].find(b => b.textContent.includes('分得對')).click();" + W % 4000)
    print("final:", await p.js(FR)); print("sub step now:", await p.js("return [...document.querySelectorAll('.stepper.sub .stp.on')].map(b => b.textContent)"))

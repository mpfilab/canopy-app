"""v0.14 browser check of step 4: 比處理 / 比時間 / 比植株 on the trial experiment with two dates (06-10, 06-30).
    python scripts/ui_check_cdp.py scripts/ui_check_steps_v014b.py <shots dir>     (env UITEST_URL, UITEST_EID)"""
import asyncio, os
A = os.environ.get("UITEST_URL", "http://127.0.0.1:8701/")
EID = os.environ["UITEST_EID"]
W = "await new Promise(r => setTimeout(r, %d));"
CLICK = "[...document.querySelectorAll('%s')].find(b => b.textContent.includes('%s')).click();"

async def run(p):
    await p.cmd("Page.navigate", url=A); await asyncio.sleep(2)
    await p.js(f"localStorage.setItem('canopy.eid', '{EID}'); localStorage.setItem('canopy.mode', 'analysis'); location.reload();"); await asyncio.sleep(3)
    await p.js(CLICK % ('.stepper:not(.sub) .stp', '比較與匯出') + W % 3500)
    print("switch:", await p.js("return [...document.querySelectorAll('.modesw .seg button')].map(b => b.innerText.replace(/\\n/g, ' / ') + (b.classList.contains('on') ? ' [on]' : ''))"))
    print("day chips:", await p.js("return [...document.querySelectorAll('.daypick .chip')].map(b => b.textContent + (b.classList.contains('on') ? ' [on]' : ''))"))
    print("treat: conditions in table:", await p.js("return [...document.querySelectorAll('.tbl tbody tr td:first-child')].slice(0, 12).map(t => t.textContent)"))
    # choose the control on the last date, then switch the date: the control follows the treatment
    await p.js("const s = document.querySelector('.setbox select'); s.value = [...s.options].find(o => o.textContent.includes('A-1')).value; s.dispatchEvent(new Event('change', { bubbles: true }));" + W % 3000)
    print("control on 0630:", await p.js("return document.querySelector('.setbox select').value"))
    await p.js(CLICK % ('.daypick .chip', '0610') + W % 3000)
    print("control after switching to 0610:", await p.js("return document.querySelector('.setbox select').value"), "| rows:", await p.js("return document.querySelectorAll('.tbl tbody tr').length"))
    await p.js("document.querySelector('.modesw').scrollIntoView();" + W % 800); await p.shot("c1_treat")
    # ---- time ----
    await p.js(CLICK % ('.modesw .seg button', '比時間') + W % 3500)
    print("time: lines drawn:", await p.js("return document.querySelectorAll('.lc svg path').length"), "| chips on:", await p.js("return [...document.querySelectorAll('.panel .chips .chip.on')].map(b => b.textContent)"),
          "| control select:", await p.js("return document.querySelector('.panel select').value"))
    print("curve table:", await p.js("return [...document.querySelectorAll('.tbl')[0].querySelectorAll('tr')].slice(0, 3).map(r => r.innerText.replace(/\\t/g, ' | '))"))
    print("change table head:", await p.js("return document.querySelectorAll('.tbl')[1].querySelector('thead').innerText.replace(/\\t/g, ' | ')"))
    for r in await p.js("return [...document.querySelectorAll('.tbl')[1].querySelectorAll('tbody tr')].map(r => r.innerText.replace(/\\t/g, ' | '))"): print("   ", r)
    print("anova line:", await p.js("return [...document.querySelectorAll('p.small')].map(e => e.innerText).find(t => t.includes('ANOVA'))"))
    print("warning:", await p.js("return [...document.querySelectorAll('p.small.warnc')].map(e => e.innerText)"))
    # hover: the tooltip lists every treatment at that date
    box = await p.js("const r = document.querySelector('.lc svg').getBoundingClientRect(); return [r.left, r.top, r.width, r.height]")
    await p.js("document.querySelector('.lc').scrollIntoView({block: 'center'});" + W % 600)
    box = await p.js("const r = document.querySelector('.lc svg').getBoundingClientRect(); return [r.left, r.top, r.width, r.height]")
    await p.cmd("Input.dispatchMouseEvent", type="mouseMoved", x=box[0] + box[2] * 0.85, y=box[1] + box[3] * 0.4); await asyncio.sleep(0.6)
    print("tooltip:", await p.js("return document.querySelector('.lctip')?.innerText.replace(/\\n/g, ' ; ')"))
    await p.shot("c2_time_chart")
    # only 3 treatments: whiskers and direct labels
    for name in ("A-3", "B-1", "B-2", "B-3", "C-1"):
        await p.js("[...document.querySelectorAll('.panel .chips .chip')].find(b => b.textContent === '%s').click();" % name + W % 250)
    await asyncio.sleep(2.5)
    print("3 lines: chips on:", await p.js("return [...document.querySelectorAll('.panel .chips .chip.on')].map(b => b.textContent)"), "| end labels:", await p.js("return [...document.querySelectorAll('.lc svg text')].map(t => t.textContent).filter(t => /^[A-D]-/.test(t))"),
          "| change rows:", await p.js("return document.querySelectorAll('.tbl')[1].querySelectorAll('tbody tr').length"))
    await p.cmd("Input.dispatchMouseEvent", type="mouseMoved", x=5, y=5); await asyncio.sleep(0.3)
    await p.shot("c3_time_three")
    await p.js("document.querySelectorAll('.tbl')[1].scrollIntoView({block: 'center'});" + W % 600); await p.shot("c4_change_table")
    # ---- plant ----
    await p.js(CLICK % ('.modesw .seg button', '比植株') + W % 3000)
    print("plant: treatment on:", await p.js("return [...document.querySelectorAll('.panel .chips .chip.on')].map(b => b.textContent)"), "| lines:", await p.js("return document.querySelectorAll('.lc svg path').length"),
          "| table rows:", await p.js("return document.querySelectorAll('.tbl tbody tr').length"))
    await p.js("document.querySelectorAll('.tbl tbody tr')[2].click();" + W % 1500)
    print("picked:", await p.js("return document.querySelector('.condblock .ch b')?.textContent"), "| images:", await p.js("return [...document.querySelectorAll('.condblock .pthumb')].map(b => b.innerText.replace(/\\n/g, ' '))"))
    await p.js("document.querySelector('.modesw').scrollIntoView();" + W % 800); await p.shot("c5_plant")
    await p.js("document.querySelector('.condblock .pthumb').click();" + W % 1500)
    print("large view open:", await p.js("return !!document.querySelector('.lbox')"))
    await p.key("Escape", "Escape", vk=27); await asyncio.sleep(0.5)
    await p.cmd("Emulation.setDeviceMetricsOverride", width=420, height=900, deviceScaleFactor=1, mobile=False); await asyncio.sleep(0.8)
    print("420 px (plant): sideways scroll =", await p.js("return document.documentElement.scrollWidth > document.documentElement.clientWidth"))
    await p.js(CLICK % ('.modesw .seg button', '比時間') + W % 2500)
    print("420 px (time): sideways scroll =", await p.js("return document.documentElement.scrollWidth > document.documentElement.clientWidth"))
    await p.js("document.querySelector('.modesw').scrollIntoView();" + W % 600); await p.shot("c6_narrow")
    await p.cmd("Emulation.clearDeviceMetricsOverride")

"""v0.12 browser check on a throw-away server without the lab database (like a laptop): the automatic plant count on
real 2026-06-30 frames, and 'set the light once' in the overview.  Server: port 8792, data in a test folder.
    python scripts/ui_check_cdp.py scripts/ui_check_steps_v012.py <shots dir>     (env UITEST_EID = the experiment)"""
import asyncio, os
A = "http://127.0.0.1:8792/"
E = os.environ["UITEST_EID"]
W = "await new Promise(r => setTimeout(r, %d));"
FR = f"return (await fetch('/api/exps/{E}/frames').then(r => r.json())).map(f => [f.id, f.meta.light, f.meta.date, f.plants.join(','), f.cut ? (f.cut.stale ? 'stale' : 'cut' + f.cut.n) : 'uncut'])"
SET = "const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set; "

async def run(p):
    await p.cmd("Page.navigate", url=A); await asyncio.sleep(1.2)
    await p.js(f"localStorage.setItem('canopy.mode','analysis'); localStorage.setItem('canopy.eid','{E}');")
    await p.cmd("Page.navigate", url=A); await asyncio.sleep(2.5)
    await p.js("[...document.querySelectorAll('.mcard')].find(b => b.textContent.includes('整張照片')).click();" + W % 2500)
    print("sub step:", await p.js("return [...document.querySelectorAll('.stepper.sub .stp.on')].map(b => b.textContent)"), "| cards:", await p.js("return document.querySelectorAll('.fcard').length"))
    print("before:", await p.js(FR))
    print("panels:", await p.js("return [...document.querySelectorAll('.panel .ctrl > b')].map(b => b.textContent)"))
    await p.js("[...document.querySelectorAll('.panel')].find(x => x.textContent.includes('光照與條件')).scrollIntoView({block: 'start'});" + W % 1200)
    await p.shot("a1_overview_no_light")
    # tick the first card, shift-click the third: three photos picked
    box = "document.querySelectorAll('.fpick input')"
    await p.js(f"{box}[0].click();" + W % 200)
    await p.js(f"{box}[2].dispatchEvent(new MouseEvent('click', {{bubbles: true, shiftKey: true}}));" + W % 300)
    print("picked after tick + shift-click:", await p.js("return document.querySelectorAll('.fcard.picked').length"), "|", await p.js("return [...document.querySelectorAll('.panel')].find(x => x.textContent.includes('光照與條件')).querySelector('.ctrl span:last-of-type').textContent"))
    # type the light once and apply
    await p.js(SET + "const i = document.querySelector('input[list=mb-lights]'); set.call(i, 'A-1'); i.dispatchEvent(new Event('input', {bubbles: true}));" + W % 200)
    await p.js(SET + "const i = document.querySelector('input[list=mb-dates]'); set.call(i, '2026-06-30'); i.dispatchEvent(new Event('input', {bubbles: true}));" + W % 200)
    await p.shot("a2_three_picked_light_typed")
    await p.js("[...document.querySelectorAll('.panel button')].find(b => b.textContent.includes('套用到選取的')).click();" + W % 2500)
    print("after apply to 3:", await p.js(FR))
    print("msg:", await p.js("return [...document.querySelectorAll('.panel')].find(x => x.textContent.includes('光照與條件')).querySelector('p').textContent"))
    # the rest: 'not filled' chip, the used light is offered as a button, running numbers on
    await p.js("[...document.querySelectorAll('.panel .chip')].find(b => b.textContent.includes('未填光照的')).click();" + W % 300)
    print("picked by 'not filled':", await p.js("return document.querySelectorAll('.fcard.picked').length"))
    await p.js(SET + "const i = document.querySelector('input[list=mb-lights]'); set.call(i, 'B-2'); i.dispatchEvent(new Event('input', {bubbles: true}));" + W % 200)
    await p.js("[...document.querySelectorAll('.panel label')].find(l => l.textContent.includes('株號接續編')).querySelector('input').click();" + W % 300)
    await p.js("[...document.querySelectorAll('.panel button')].find(b => b.textContent.includes('套用到選取的')).click();" + W % 5000)
    print("after apply B-2 + running numbers:", await p.js(FR))
    await p.js("document.querySelector('.fgrid').scrollIntoView({block: 'start'});" + W % 1500)
    await p.shot("a3_overview_filled")
    # cut all, then the summary table of step c
    await p.js("[...document.querySelectorAll('.toolbar button')].find(b => b.textContent.includes('一鍵切出其餘')).click();" + W % 14000)
    print("after cut-all:", await p.js(FR))
    print("step c table:", await p.js("return [...document.querySelectorAll('table.mini tr')].map(r => [...r.children].map(c => c.textContent).join(' | '))"))
    imgs = await p.js(f"return (await fetch('/api/exps/{E}').then(r => r.json())).images.map(i => i.condition + ' ' + i.relpath.split('/').slice(-2, -1)[0])")
    print("cut-outs:", len(imgs), sorted(set(imgs)))
    # narrow screen: no sideways scroll in the overview
    await p.js("[...document.querySelectorAll('.stepper.sub .stp')][1].click();" + W % 1500)
    await p.cmd("Emulation.setDeviceMetricsOverride", width=420, height=900, deviceScaleFactor=1, mobile=False); await asyncio.sleep(1.0)
    print("420 px wide: page scrolls sideways =", await p.js("return document.documentElement.scrollWidth > document.documentElement.clientWidth + 1"))
    await p.js("[...document.querySelectorAll('.panel')].find(x => x.textContent.includes('光照與條件')).scrollIntoView({block: 'start'});" + W % 600)
    await p.shot("a4_narrow")

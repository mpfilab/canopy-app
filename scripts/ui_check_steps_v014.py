"""v0.14 browser check of "資料夾與處理": the trial server holds one experiment with two shooting days uploaded by
folder name (0610_lettuce_5A..D, 0630_lettuce_16_A..D), no lab database.
    python scripts/ui_check_cdp.py scripts/ui_check_steps_v014.py <shots dir>     (env UITEST_URL, UITEST_EID)"""
import asyncio, os
A = os.environ.get("UITEST_URL", "http://127.0.0.1:8701/")
EID = os.environ["UITEST_EID"]
W = "await new Promise(r => setTimeout(r, %d));"
CLICK = "[...document.querySelectorAll('%s')].find(b => b.textContent.includes('%s')).click();"
RUNS = "return [...document.querySelectorAll('.fold-row')].map(r => r.querySelector('.fold-name .mono').textContent + ': ' + [...r.querySelectorAll('.fold-cap')].map(c => c.querySelector('input').value + ' ' + c.querySelector('span').textContent).join(' | '))"
SETVAL = """const set = (el, v) => { Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(el, v); el.dispatchEvent(new Event('input', { bubbles: true })) };"""

async def wait_idle(p, what):
    for _ in range(240):
        await asyncio.sleep(0.5)
        if not await p.js("return !!document.querySelector('.foldp') && [...document.querySelectorAll('.foldp .ctrl .small.muted')].some(e => e.textContent.includes('處理中'))"):
            return
    print("STILL BUSY after 120 s:", what)

async def run(p):
    await p.cmd("Page.navigate", url=A); await asyncio.sleep(2)
    await p.js(f"localStorage.setItem('canopy.eid', '{EID}'); localStorage.setItem('canopy.mode', 'analysis'); location.reload();"); await asyncio.sleep(3)
    await p.js(CLICK % ('.stepper .stp', '照片來源') + W % 800)
    await p.js(CLICK % ('.mcard', '整張照片') + W % 1500)
    await p.js(CLICK % ('.stepper.sub .stp', '逐張檢查分株') + W % 2500)
    print("panel:", await p.js("return document.querySelector('.foldp')?.innerText.split('\\n').slice(0, 6)"))
    for r in await p.js(RUNS): print("  ", r)
    await p.shot("f1_folders_as_groups")
    # the rule: 12 plants per treatment -> A-1, A-2, A-3 in every folder
    await p.js(SETVAL + "set(document.querySelector('.foldp .ctrl input.txt'), 'run1'); const i = document.querySelector('.foldp input[type=number]'); i.focus(); set(i, '12');" + W % 300)
    await p.key("Enter", "Enter", vk=13)                       # the rule applies itself on Enter
    await wait_idle(p, "apply rule")
    await asyncio.sleep(1.5)
    print("after 12 plants per treatment:")
    for r in await p.js(RUNS): print("  ", r)
    print("status:", await p.js("return [...document.querySelectorAll('.foldp > p')].map(e => e.innerText)[0]"))
    await p.shot("f2_split_by_12")
    # move a border: join A-2 and A-3 of the first row, then split again one photo later
    await p.js("document.querySelectorAll('.fold-row')[0].querySelectorAll('.fold-join')[1].click();"); await wait_idle(p, "join"); await asyncio.sleep(1)
    print("joined 2nd and 3rd treatment of row 1:", (await p.js(RUNS))[0])
    await p.js("const r = document.querySelectorAll('.fold-row')[0].querySelectorAll('.fold-run')[1]; r.querySelectorAll('.fold-cut')[1].click();"); await wait_idle(p, "split"); await asyncio.sleep(1)
    print("split it again after its 2nd photo:  ", (await p.js(RUNS))[0])
    # rename a treatment by typing
    await p.js(SETVAL + "const i = document.querySelectorAll('.fold-row')[1].querySelector('.fold-cap input'); i.focus(); set(i, '紅光'); i.blur();"); await wait_idle(p, "rename"); await asyncio.sleep(1)
    print("renamed first treatment of row 2:    ", (await p.js(RUNS))[1])
    await p.shot("f3_after_edits")
    # back to the rule for everything
    await p.js(CLICK % ('.foldp .ctrl button', '全部照規則重排')); await wait_idle(p, "re-apply"); await asyncio.sleep(1)
    print("re-applied; row 2:", (await p.js(RUNS))[1])
    await p.cmd("Emulation.setDeviceMetricsOverride", width=420, height=900, deviceScaleFactor=1, mobile=False); await asyncio.sleep(0.8)
    print("420 px: sideways scroll =", await p.js("return document.documentElement.scrollWidth > document.documentElement.clientWidth"))
    await p.shot("f4_narrow")
    await p.cmd("Emulation.clearDeviceMetricsOverride"); await asyncio.sleep(0.5)
    # cut everything, then the table of step c and the grouping step
    await p.js(CLICK % ('.toolbar button', '一鍵切出其餘'))
    for _ in range(600):
        await asyncio.sleep(1)
        if await p.js("return !document.querySelector('.toolbar progress') && !document.querySelector('.progressline progress')"): break
    await asyncio.sleep(2)
    await p.js(CLICK % ('.stepper.sub .stp', '切出與下載') + W % 1500)
    print("step c table:", await p.js("return document.querySelector('.mx')?.innerText"))
    await p.shot("f5_cut_table")
    await p.js(CLICK % ('.stepper:not(.sub) .stp', '分組') + W % 2500)
    print("step 3:", await p.js("return [document.querySelector('.intro h2')?.innerText, document.querySelector('.stepper:not(.sub)')?.innerText.replace(/\\n/g, ' '), document.querySelector('.mx p')?.innerText]"))
    await p.shot("f6_group_step")
    await p.js(CLICK % ('.card .ctrl button', '下一步：比較與匯出') + W % 4000)
    print("step 4 heading:", await p.js("return document.querySelector('.intro h2')?.innerText"))
    await p.shot("f7_compare")

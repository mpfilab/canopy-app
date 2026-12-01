"""v0.14 browser check: the rule of "資料夾與處理" applies itself, rows arranged by hand are kept.
Needs an experiment that was uploaded by folder name and has no rule yet (0610_lettuce_5A..D, 0630_lettuce_16_A..D).
    python scripts/ui_check_cdp.py scripts/ui_check_steps_v014c.py <shots dir>     (env UITEST_URL, UITEST_EID)"""
import asyncio, os
A = os.environ.get("UITEST_URL", "http://127.0.0.1:8701/")
EID = os.environ["UITEST_EID"]
W = "await new Promise(r => setTimeout(r, %d));"
CLICK = "[...document.querySelectorAll('%s')].find(b => b.textContent.includes('%s')).click();"
RUNS = "return [...document.querySelectorAll('.fold-row')].map(r => r.querySelector('.fold-name .mono').textContent + (r.querySelector('.fold-name .warnc') ? ' [手動]' : '') + ': ' + [...r.querySelectorAll('.fold-cap')].map(c => c.querySelector('input').value + ' ' + c.querySelector('span').textContent).join(' | '))"
SETVAL = "const set = (el, v) => { Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(el, v); el.dispatchEvent(new Event('input', { bubbles: true })) };"

async def idle(p):
    for _ in range(240):
        await asyncio.sleep(0.5)
        if not await p.js("return [...document.querySelectorAll('.foldp .ctrl .small.muted')].some(e => e.textContent.includes('處理中'))"): break
    await asyncio.sleep(1.2)

async def run(p):
    await p.cmd("Page.navigate", url=A); await asyncio.sleep(2)
    await p.js(f"localStorage.setItem('canopy.eid', '{EID}'); localStorage.setItem('canopy.mode', 'analysis'); location.reload();"); await asyncio.sleep(3)
    await p.js(CLICK % ('.stepper .stp', '照片來源') + W % 800)
    await p.js(CLICK % ('.mcard', '整張照片') + W % 1500)
    await p.js(CLICK % ('.stepper.sub .stp', '逐張檢查分株') + W % 2500)
    print("start:", (await p.js(RUNS))[:2], "| buttons:", await p.js("return [...document.querySelectorAll('.foldp > .ctrl button')].map(b => b.textContent + (b.disabled ? ' (off)' : ''))"))
    # type 12 and press Enter: every row becomes <group>-1, -2, -3 by itself
    await p.js(SETVAL + "const i = document.querySelector('.foldp input[type=number]'); i.focus(); set(i, '12');" + W % 300)
    await p.key("Enter", "Enter", vk=13); await idle(p)
    rows = await p.js(RUNS)
    print("after 12 + Enter:"); [print("   ", r) for r in rows[:3]]
    print("msg:", await p.js("return document.querySelector('.foldp .okmsg:last-of-type')?.textContent"))
    # type another group for row 1: the names follow
    await p.js(SETVAL + "const i = document.querySelector('.fold-row .fold-name input'); i.focus(); set(i, 'X');" + W % 300)
    await p.key("Enter", "Enter", vk=13); await idle(p)
    print("group X typed in row 1:", (await p.js(RUNS))[0])
    # arrange row 2 by hand: join its first two treatments
    await p.js("document.querySelectorAll('.fold-row')[1].querySelector('.fold-join').click();"); await idle(p)
    print("row 2 joined by hand:  ", (await p.js(RUNS))[1])
    # change the rule to 6: row 2 keeps its borders, the others follow
    await p.js(SETVAL + "const i = document.querySelector('.foldp input[type=number]'); i.focus(); set(i, '6');" + W % 300)
    await p.key("Enter", "Enter", vk=13); await idle(p)
    rows = await p.js(RUNS)
    print("rule changed to 6:"); [print("   ", r) for r in rows[:3]]
    # typing a group for the hand-arranged row renames it in order and keeps the borders
    await p.js(SETVAL + "const i = document.querySelectorAll('.fold-row')[1].querySelector('.fold-name input'); i.focus(); set(i, 'Y');" + W % 300)
    await p.key("Enter", "Enter", vk=13); await idle(p)
    print("group Y typed in row 2:", (await p.js(RUNS))[1])
    await p.js("document.querySelector('.foldp').scrollIntoView();" + W % 1500); await p.shot("h1_auto_apply_manual_row")
    # back to 12 and put the hand-arranged row under the rule again
    await p.js(SETVAL + "const i = document.querySelector('.foldp input[type=number]'); i.focus(); set(i, '12');" + W % 300)
    await p.key("Enter", "Enter", vk=13); await idle(p)
    await p.js(CLICK % ('.fold-row .fold-name button', '照規則重排')); await idle(p)
    rows = await p.js(RUNS)
    print("12 again + row 2 back under the rule:"); [print("   ", r) for r in rows[:3]]
    print("buttons:", await p.js("return [...document.querySelectorAll('.foldp > .ctrl button')].map(b => b.textContent + (b.disabled ? ' (off)' : ''))"))

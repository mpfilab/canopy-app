"""v0.15 browser check (lab server): the "import from the instrument computer" panel lists folders and can be filtered.
    python scripts/ui_check_cdp.py scripts/ui_check_instrument_v015.py <shots dir>   (env UITEST_URL, UITEST_EID)"""
import asyncio, os
A = os.environ.get("UITEST_URL", "http://127.0.0.1:8701/")
EID = os.environ["UITEST_EID"]
W = "await new Promise(r => setTimeout(r, %d));"
CLICK = "[...document.querySelectorAll('%s')].find(b => b.textContent.includes('%s')).click();"
SETVAL = "const set = (el, v) => { Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(el, v); el.dispatchEvent(new Event('input', { bubbles: true })) };"

async def run(p):
    await p.cmd("Page.navigate", url=A); await asyncio.sleep(2)
    await p.js(f"localStorage.setItem('canopy.eid', '{EID}'); localStorage.setItem('canopy.mode', 'analysis'); location.reload();"); await asyncio.sleep(3)
    await p.js(CLICK % ('.stepper .stp', '照片來源') + W % 800)
    await p.js(CLICK % ('.mcard', '整張照片') + W % 1500)
    await p.js(CLICK % ('.stepper.sub .stp', '上傳') + W % 1200)
    await p.js(CLICK % ('.instp button', '選資料夾') + W % 4000)
    print("folders listed:", await p.js("return document.querySelectorAll('.instlist label').length"))
    await p.js(SETVAL + "set(document.querySelector('.instp input.txt'), '0630');" + W % 600)
    print("filter 0630:", await p.js("return [...document.querySelectorAll('.instlist label')].map(l => l.innerText.replace(/\\n/g, ' '))"))
    await p.js(CLICK % ('.instp button', '全選篩出') + W % 500)
    print("button:", await p.js("return [...document.querySelectorAll('.instp .ctrl button')].pop().textContent"))
    await p.js("document.querySelector('.instp').scrollIntoView({ block: 'center' });" + W % 600); await p.shot("j1_import_from_instrument")

"""v0.15 browser check, part 2: band tab of a plant, "leave this plant out" in step 4, the formula manager,
the band storage panel. Needs an experiment with band cut-outs.
    python scripts/ui_check_cdp.py scripts/ui_check_steps_v015b.py <shots dir>     (env UITEST_URL, UITEST_EID)"""
import asyncio, os
A = os.environ.get("UITEST_URL", "http://127.0.0.1:8701/")
EID = os.environ["UITEST_EID"]
W = "await new Promise(r => setTimeout(r, %d));"
CLICK = "[...document.querySelectorAll('%s')].find(b => b.textContent.includes('%s')).click();"
SETVAL = "const set = (el, v) => { Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(el, v); el.dispatchEvent(new Event('input', { bubbles: true })) };"
N = "return [...document.querySelectorAll('.condblock:not(.outblock) .ch')].slice(0, 2).map(e => e.textContent.slice(0, 40))"

async def run(p):
    await p.cmd("Page.navigate", url=A); await asyncio.sleep(2)
    await p.js(f"localStorage.setItem('canopy.eid', '{EID}'); localStorage.setItem('canopy.mode', 'analysis'); location.reload();"); await asyncio.sleep(3)
    await p.js("window.confirm = () => true;")
    await p.js(CLICK % ('.stepper .stp', '比較') + W % 3000)
    await p.js("const s = [...document.querySelectorAll('.setbox select')].find(s => s.querySelector('optgroup')); s.value = 'ari'; s.dispatchEvent(new Event('change', { bubbles: true }));" + W % 3000)
    print("trait groups:", await p.js("return [...document.querySelectorAll('.setbox select optgroup')].map(g => g.label + ' x' + g.children.length)"))
    print("ARI doc:", await p.js("return [...document.querySelectorAll('.tdoc p')].map(e => e.textContent.slice(0, 90))"))
    print("before:", await p.js(N))
    # leave the first plant of the first condition out, straight from the strip
    await p.js("document.querySelector('.condblock:not(.outblock) .pout').click();" + W % 3500)
    print("after ✕:", await p.js(N), "| out block:", await p.js("return document.querySelector('.outblock .ch')?.textContent.slice(0, 30)"))
    await p.js("document.querySelector('.outblock')?.scrollIntoView({ block: 'center' });" + W % 700); await p.shot("t1_plant_left_out")
    await p.js("document.querySelector('.outblock .pout.back').click();" + W % 3500)
    print("after ↩:", await p.js(N), "| out block gone:", await p.js("return !document.querySelector('.outblock')"))
    # big view of a plant: band tab
    await p.js("document.querySelector('.condblock .pthumb').click();" + W % 1500)
    await p.js(CLICK % ('.lbox .seg button', '波段') + W % 2500)
    print("band tab: image ok", await p.js("const i = document.querySelector('.lbox img.view'); return i.complete && i.naturalWidth > 0 ? i.naturalWidth + 'x' + i.naturalHeight : 'not loaded'"),
          "| rows", await p.js("return [...document.querySelectorAll('.spectwo table')].map(t => t.rows.length)"), "|", await p.js("return document.querySelector('.spectwo tr')?.textContent"))
    await p.shot("t2_plant_bands")
    await p.js("document.querySelector('.lbox-x').click();" + W % 600)
    # formula manager: add the vendor's NDVI, see it in the menu, delete it again
    await p.js("window.scrollTo(0, 0);" + CLICK % ('.setbox button', '指數公式') + W % 1500)
    print("manager rows:", await p.js("return document.querySelectorAll('.idxtbl tbody tr').length"), "| unavailable:", await p.js("return [...document.querySelectorAll('.idxtbl tr.off code')].map(c => c.textContent)"))
    await p.js(CLICK % ('.idxm .ctrl button', '新增公式') + W % 500)
    await p.js(SETVAL + "const i = [...document.querySelectorAll('.idxform input')]; set(i[0], 'ndvi_vendor'); set(i[1], '廠商 NDVI (770/630)'); set(i[3], '(R770 − R630) ÷ (R770 + R630)'); set(i[4], 'vendor formula.txt');" + W % 400)
    await p.js(CLICK % ('.idxform button', '試算') + W % 1200)
    print("check:", await p.js("return document.querySelector('.idxform .okmsg, .idxform .warnc')?.textContent"))
    await p.shot("t3_formula_manager")
    await p.js(CLICK % ('.idxform button', '儲存') + W % 1500)
    print("saved row:", await p.js("return [...document.querySelectorAll('.idxtbl tbody tr')].filter(r => r.textContent.includes('ndvi_vendor')).map(r => r.textContent.slice(0, 80))"))
    await p.js("document.querySelector('.idxm .lbox-x').click();")
    for _ in range(60):
        await asyncio.sleep(1)
        if await p.js("return [...document.querySelectorAll('.setbox select option')].some(o => o.value === 'ndvi_vendor')"): break
    await p.js("const s = [...document.querySelectorAll('.setbox select')].find(s => s.querySelector('optgroup')); s.value = 'ndvi_vendor'; s.dispatchEvent(new Event('change', { bubbles: true }));" + W % 3000)
    print("custom index in menu and compared:", await p.js("return [...document.querySelectorAll('table tbody tr')].slice(0, 2).map(r => [...r.children].slice(0, 4).map(c => c.textContent.trim()).join(' | '))"))
    await p.js(CLICK % ('.setbox button', '指數公式') + W % 1500)
    await p.js("[...document.querySelectorAll('.idxtbl tbody tr')].find(r => r.textContent.includes('ndvi_vendor')).querySelectorAll('button')[1].click();" + W % 1500)
    print("deleted:", await p.js("return ![...document.querySelectorAll('.idxtbl tbody tr')].some(r => r.textContent.includes('ndvi_vendor'))"))
    await p.js("document.querySelector('.idxm .lbox-x').click();" + W % 8000)
    # cutting step c: band download and storage panel
    await p.js(CLICK % ('.stepper .stp', '照片來源') + W % 800)
    await p.js(CLICK % ('.mcard', '整張照片') + W % 1500)
    await p.js(CLICK % ('.stepper.sub .stp', '切出與下載') + W % 2000)
    print("download links:", await p.js("return [...document.querySelectorAll('a.btn')].map(a => a.textContent.trim().slice(0, 40) + ' -> ' + a.getAttribute('href').split('/').pop())"))
    print("storage panel:", await p.js("return document.querySelector('.bandst')?.innerText.replace(/\\n/g, ' / ').slice(0, 220)"))
    await p.js("document.querySelector('.bandst')?.scrollIntoView({ block: 'center' });" + W % 600); await p.shot("t4_band_download_storage")
    await p.cmd("Emulation.setDeviceMetricsOverride", width=420, height=900, deviceScaleFactor=1, mobile=False); await asyncio.sleep(1.2)
    print("420 px: page wider than screen?", await p.js("return document.documentElement.scrollWidth > window.innerWidth + 1"))
    await p.cmd("Emulation.clearDeviceMetricsOverride")

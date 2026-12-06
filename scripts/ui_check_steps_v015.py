"""v0.15 browser check: band photos -> spectral traits in step 4 and the spectrum view.
Needs an experiment whose plants were cut from frames with band photos.
    python scripts/ui_check_cdp.py scripts/ui_check_steps_v015.py <shots dir>     (env UITEST_URL, UITEST_EID)"""
import asyncio, os
A = os.environ.get("UITEST_URL", "http://127.0.0.1:8701/")
EID = os.environ["UITEST_EID"]
W = "await new Promise(r => setTimeout(r, %d));"
CLICK = "[...document.querySelectorAll('%s')].find(b => b.textContent.includes('%s')).click();"
ERRS = "return [...document.querySelectorAll('.err, .error')].map(e => e.textContent).filter(Boolean)"

async def run(p):
    await p.cmd("Page.navigate", url=A); await asyncio.sleep(2)
    await p.js(f"localStorage.setItem('canopy.eid', '{EID}'); localStorage.setItem('canopy.mode', 'analysis'); location.reload();"); await asyncio.sleep(3)
    # frames overview: band tag on every tile, checkbox on the upload page
    await p.js(CLICK % ('.stepper .stp', '照片來源') + W % 800)
    await p.js(CLICK % ('.mcard', '整張照片') + W % 1500)
    print("upload page:", await p.js("return [...document.querySelectorAll('label.chk')].map(l => l.textContent.trim()).filter(t => t.includes('波段'))"),
          "|", await p.js("return document.querySelector('.ctrl .muted.small')?.textContent"))
    await p.shot("s1_upload_with_bands")
    await p.js(CLICK % ('.stepper.sub .stp', '逐張檢查分株') + W % 2500)
    print("band tags on tiles:", await p.js("return [...document.querySelectorAll('.bandtag')].map(e => e.textContent)"))
    await p.js("document.querySelector('.fgrid')?.scrollIntoView();" + W % 800); await p.shot("s2_tiles_band_tag")
    # step 4: trait menu has the two spectral groups
    await p.js(CLICK % ('.stepper .stp', '比較') + W % 2500)
    print("mode buttons:", await p.js("return [...document.querySelectorAll('.modesw .seg button')].map(b => b.firstChild.textContent)"))
    print("trait groups:", await p.js("return [...document.querySelectorAll('.setbox select optgroup')].map(g => g.label + ' x' + g.children.length)"))
    await p.js("const s = [...document.querySelectorAll('.setbox select')].find(s => s.querySelector('optgroup')); s.value = 'ndvi'; s.dispatchEvent(new Event('change', { bubbles: true }));" + W % 2500)
    print("NDVI doc:", await p.js("return [...document.querySelectorAll('.tdoc p')].map(e => e.textContent.slice(0, 70))"))
    print("NDVI rows:", await p.js("return [...document.querySelectorAll('table tbody tr')].slice(0, 4).map(r => [...r.children].slice(0, 5).map(c => c.textContent.trim()).join(' | '))"))
    await p.shot("s3_compare_ndvi")
    await p.js("const s = [...document.querySelectorAll('.setbox select')].find(s => s.querySelector('optgroup')); s.value = 'refl_730'; s.dispatchEvent(new Event('change', { bubbles: true }));" + W % 2000)
    print("refl_730 rows:", await p.js("return [...document.querySelectorAll('table tbody tr')].slice(0, 3).map(r => [...r.children].slice(0, 4).map(c => c.textContent.trim()).join(' | '))"))
    # spectrum view
    await p.js(CLICK % ('.modesw .seg button', '看光譜') + W % 2500)
    print("spectrum: lines", await p.js("return document.querySelectorAll('.lc svg path').length"), "| x labels", await p.js("return [...document.querySelectorAll('.lc svg text')].map(t => t.textContent).filter(t => /^\\d{3}$/.test(t)).join(' ')"),
          "| table", await p.js("return [...document.querySelectorAll('.spec-tbl tbody tr')].map(r => [...r.children].slice(0, 6).map(c => c.textContent.trim()).join(' '))"))
    await p.js("window.scrollTo(0, document.querySelector('.modesw').offsetTop - 10);" + W % 600); await p.shot("s4_spectrum")
    # hover: one tooltip with every treatment at that wavelength
    box = await p.js("const r = document.querySelector('.lc svg').getBoundingClientRect(); return [r.left + r.width * 0.62, r.top + r.height * 0.4]")
    await p.cmd("Input.dispatchMouseEvent", type="mouseMoved", x=box[0], y=box[1]); await asyncio.sleep(0.6)
    print("tooltip:", await p.js("return document.querySelector('.lctip')?.innerText.replace(/\\n/g, ' / ')"))
    await p.shot("s5_spectrum_hover")
    # narrow screen: no sideways scroll
    await p.cmd("Emulation.setDeviceMetricsOverride", width=420, height=900, deviceScaleFactor=1, mobile=False); await asyncio.sleep(1.2)
    print("420 px: page wider than screen?", await p.js("return document.documentElement.scrollWidth > window.innerWidth + 1"))
    await p.cmd("Emulation.clearDeviceMetricsOverride")
    # guide section
    await p.js(CLICK % ('.spec-note a', '光譜怎麼算') + W % 1500)
    print("guide:", await p.js("return document.querySelector('#g-spectral h2')?.textContent"), "| index cards", await p.js("return document.querySelectorAll('#g-spectral .tcard').length"))
    await p.js("document.querySelector('#g-spectral').scrollIntoView();" + W % 600); await p.shot("s6_guide_spectral")
    print("errors on page:", await p.js(ERRS))

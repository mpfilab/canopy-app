"""v0.15 browser check: the explanatory drawings - measurement picture with ellipse and longest path (plant view),
guide page figures (eccentricity, colour values, leaf spectrum with the 16 bands, band strip on index cards).
    python scripts/ui_check_cdp.py scripts/ui_check_figures_v015.py <shots dir>     (env UITEST_URL, UITEST_EID)"""
import asyncio, os
A = os.environ.get("UITEST_URL", "http://127.0.0.1:8701/")
EID = os.environ["UITEST_EID"]
W = "await new Promise(r => setTimeout(r, %d));"
CLICK = "[...document.querySelectorAll('%s')].find(b => b.textContent.includes('%s')).click();"
SIDE = "return document.documentElement.scrollWidth - document.documentElement.clientWidth"

async def run(p):
    await p.cmd("Page.navigate", url=A); await asyncio.sleep(2)
    await p.js(f"localStorage.setItem('canopy.eid', '{EID}'); localStorage.setItem('canopy.mode', 'analysis'); location.reload();"); await asyncio.sleep(3)
    # plant view: measurement tab
    await p.js(CLICK % ('.stepper .stp', '比較') + W % 3000)
    await p.js("document.querySelector('.condblock .pthumb').click();" + W % 1500)
    await p.js(CLICK % ('.lbox .seg button', '量測方式') + W % 3000)
    print("measure tab:", await p.js("const i = document.querySelector('.lbox img.view'); return [i.src.split('/').pop().split('?')[0], i.complete && i.naturalWidth > 0 ? i.naturalWidth + 'x' + i.naturalHeight : 'not loaded']"),
          "| legend:", await p.js("return document.querySelector('.lbox .legendline').textContent"))
    await p.shot("f1_plant_measure")
    await p.js("document.querySelector('.lbox-x').click();" + W % 600)
    # guide page
    await p.js(CLICK % ('[role=tab]', '說明') + W % 1500)
    print("guide figures:", await p.js("return { svgs: document.querySelectorAll('.guide figure svg').length, bars: document.querySelectorAll('.cbar').length, strips: document.querySelectorAll('.bandstrip').length,"
          " cards: document.querySelectorAll('#g-spectral .tcard').length, bandDots: document.querySelectorAll('#g-spectral figure svg circle').length,"
          " imgs: [...document.querySelectorAll('#g-traits img')].map(i => i.complete && i.naturalWidth + 'x' + i.naturalHeight) }"))
    for sel, name in (("#g-traits", "f2_guide_measure_pictures"), ("#g-traits .figscroll", "f3_guide_eccentricity_colour"), ("#g-spectral", "f4_guide_spectrum"), ("#g-spectral .traitcards", "f5_guide_index_cards")):
        await p.js(f"document.querySelector('{sel}').scrollIntoView({{ block: 'start' }});" + W % 700); await p.shot(name)
    print("sideways scroll (desktop):", await p.js(SIDE))
    await p.cmd("Emulation.setDeviceMetricsOverride", width=420, height=900, deviceScaleFactor=1, mobile=False); await asyncio.sleep(1)
    print("sideways scroll (420 px):", await p.js(SIDE))
    await p.js("document.querySelector('#g-traits .figscroll svg').scrollIntoView({ block: 'start' });" + W % 700); await p.shot("f6_guide_narrow")
    await p.js("document.querySelector('#g-spectral .figscroll svg').scrollIntoView({ block: 'start' });" + W % 700); await p.shot("f7_guide_narrow_spectrum")

"""v0.13 browser check of the one-click update on a throw-away installed copy (started with its Start Canopy.command;
the update source is a local folder given by CANOPY_UPDATE_VERSION_URL / CANOPY_UPDATE_ZIP_URL, one version ahead).
    python scripts/ui_check_cdp.py scripts/ui_check_steps_v013.py <shots dir>     (env UITEST_URL, default port 8710)"""
import asyncio, os
A = os.environ.get("UITEST_URL", "http://127.0.0.1:8710/")
W = "await new Promise(r => setTimeout(r, %d));"
VER = "return document.querySelector('.ver')?.textContent"
BAR = "return document.querySelector('.updbar')?.innerText ?? null"

async def run(p):
    await p.cmd("Page.navigate", url=A); await asyncio.sleep(3)
    before = await p.js(VER)
    # the server reuses GitHub's answer for an hour: 檢查更新 asks again now
    await p.js("[...document.querySelectorAll('header .chip')].find(b => b.textContent.includes('檢查更新')).click();" + W % 1500)
    print("version shown:", before, "| bar:", repr(await p.js(BAR)))
    print("header chip:", await p.js("return [...document.querySelectorAll('header .chip')].map(b => b.textContent)"))
    await p.shot("u1_new_version_offered")
    await p.cmd("Emulation.setDeviceMetricsOverride", width=420, height=900, deviceScaleFactor=1, mobile=False); await asyncio.sleep(0.8)
    print("420 px: sideways scroll =", await p.js("return document.documentElement.scrollWidth > document.documentElement.clientWidth"))
    await p.shot("u2_narrow")
    await p.cmd("Emulation.clearDeviceMetricsOverride"); await asyncio.sleep(0.5)
    # press 更新 (the confirm box is accepted by the driver)
    await p.js("[...document.querySelectorAll('.updbar button')].find(b => b.textContent === '更新').click();")
    seen, shot = [], False
    for i in range(240):
        await asyncio.sleep(0.5)
        try:
            ver, bar = await p.js(VER), await p.js(BAR)
        except Exception as ex:                       # the page is reloading
            ver, bar = None, f"(reloading: {type(ex).__name__})"
        line = (bar or "").split("\n")[0]
        if not seen or seen[-1][1] != line:
            seen.append((round(i * 0.5, 1), line)); print("  t=%5.1fs  %s" % seen[-1])
        if bar and "更新中" in bar and not shot:
            await p.shot("u3_updating"); shot = True
        if bar and "沒有完成" in bar:
            print("failure shown:", repr(bar)); await p.shot("u5_failed"); break
        if ver and ver != before:
            print("page reloaded by itself; version shown:", ver, "after", i * 0.5, "s"); break
    else:
        print("NOT UPDATED within 120 s")
    await asyncio.sleep(2)
    print("bar after update:", repr(await p.js(BAR)), "| health:", await p.js("return (await fetch('/api/health').then(r => r.json())).app"))
    await p.js("[...document.querySelectorAll('header .chip')].find(b => b.textContent.includes('檢查更新')).click();" + W % 1500)
    print("after 檢查更新:", await p.js("return document.querySelector('.updnote')?.textContent ?? null"))
    await p.shot("u4_after_update")

import asyncio
A = "http://127.0.0.1:8700/"
W = "await new Promise(r => setTimeout(r, %d));"
async def run(p):
    await p.cmd("Page.navigate", url=A); await asyncio.sleep(1.2)
    await p.js("localStorage.setItem('canopy.mode','analysis'); localStorage.setItem('canopy.eid','20261126_234034_ANOVA_Claude');")
    await p.cmd("Page.navigate", url=A); await asyncio.sleep(2.5)
    await p.js("document.querySelectorAll('.stepper:not(.sub) .stp')[3].click();" + W % 3500)
    print("anova panel:", await p.js("return document.querySelector('.anova p')?.textContent.slice(0, 150)"))
    print("table:", await p.js("return [...document.querySelectorAll('.anova table.mini:not(.pmat) tr')].map(r => [...r.children].map(c => c.textContent).join(' | '))"))
    print("letters column:", await p.js("return [...document.querySelectorAll('.tbl table:not(.pmat) tbody tr')].map(r => r.children[0].textContent + ':' + r.lastElementChild.textContent)"))
    print("plot letters:", await p.js("return [...document.querySelectorAll('.plotwrap svg text')].filter(t => t.getAttribute('font-weight') === '700' && t.getAttribute('fill') === 'var(--checkc)').map(t => t.textContent)"))
    print("matrix:", await p.js("return [...document.querySelectorAll('table.pmat tr')].map(r => [...r.children].map(c => c.textContent).join(' | '))"))
    await p.js("document.querySelector('.plotwrap').scrollIntoView({block: 'start'});" + W % 600); await p.shot("c1_plot_letters")
    await p.js("document.querySelector('.anova').scrollIntoView({block: 'start'});" + W % 600); await p.shot("c2_anova_panel")

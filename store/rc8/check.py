from playwright.sync_api import sync_playwright,expect
from pathlib import Path
import os
with sync_playwright() as pw:
    b=pw.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH') or None)
    page=b.new_page(viewport={'width':1440,'height':900},reduced_motion='no-preference',offline=True)
    errors=[]
    page.on('pageerror',lambda err:errors.append(str(err)))
    page.goto(Path('dist/index.html').resolve().as_uri())
    cats=page.locator('#spaceScene .space-cat')
    def check(n):
        expect(cats).to_have_count(n)
        ids=cats.evaluate_all("""async els=>{await Promise.all(els.map(e=>e.decode()));return els.map(e=>e.dataset.catId)}""")
        assert len(set(ids))==len(ids)==n and all(ids)
        return set(ids)
    first=check(10)
    page.evaluate("document.querySelector('.space-flight').getAnimations()[0].finish()")
    page.wait_for_function("ids=>[...document.querySelectorAll('#spaceScene .space-cat')].some(e=>!ids.includes(e.dataset.catId))",arg=list(first))
    assert first|check(10)==set(map(str,range(1,12)))
    page.locator('#spaceToggle').click()
    check(0)
    page.locator('#spaceToggle').click()
    check(10)
    page.set_viewport_size({'width':640,'height':460})
    check(7)
    page.emulate_media(reduced_motion='reduce')
    check(0)
    assert not errors,errors
    b.close()
    print('PASS RC8 11 sprites, rotation, pause, resume, resize and reduced motion')

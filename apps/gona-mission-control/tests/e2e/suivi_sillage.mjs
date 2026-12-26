// En lecture seule sur une instance peuplée. GONA=… TOKEN=… node tests/e2e/suivi_sillage.mjs
import {launch,newPage} from './cdp.mjs';
import assert from 'node:assert/strict';
const b=await launch(9391);
try {
  for(const width of [1440,390,360]) {
    const p=await newPage(b.port,{width,height:860,mobile:width<500});
    await p.goto(process.env.GONA+'/?t='+encodeURIComponent(process.env.TOKEN),1800);
    for(const view of ['tasks','reports']) {
      await p.eval(`openView('${view}',false)`);
      const page='#view-'+view;
      assert(await p.waitFor(`document.querySelector('${page} .sv-open')`));
      assert(await p.eval(`(()=>{const n=document.querySelector('${page}');return n.scrollWidth<=n.clientWidth+1})()`));
      await p.eval(`[...document.querySelectorAll('${page} .sv-bar button')].find(n=>n.textContent.startsWith('Commandes')).click()`);
      assert(await p.waitFor(`document.querySelector('.sv-palette[open]')`));
      await p.eval(`document.querySelector('.sv-palette').close()`);
      if(view==='tasks') {
        await p.click(page+' .sv-open');
        assert(await p.eval(`!document.querySelector('${page} .sv-side').hidden`));
        await p.click(page+' .sv-side button');
        assert(await p.eval(`document.activeElement.matches('.sv-open')`));
      }
    }
    p.close();
  }
} finally {await b.close();}

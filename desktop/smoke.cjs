// Exercised only in the disposable verification copy created by verify.py.
'use strict';
const {app}=require('electron');
const fs=require('node:fs'), path=require('node:path'), assert=require('node:assert/strict');
const dir=path.resolve(process.execPath,'../../output');
fs.mkdirSync(dir,{recursive:true});
const result=[], errors=[];
function note(...a) {
  result.push(a.join(' '));
  fs.writeFileSync(path.join(dir,'check.txt'),result.join('\n'));
}
const wait=ms=>new Promise(r=>setTimeout(r,ms));
app.once('browser-window-created',(_,w)=>{
  const c=w.webContents, run=code=>c.executeJavaScript(code);
  c.on('console-message',(_,d)=>{ if (d.level==='error') { errors.push(d.message); note('error',d.message); } });
  c.once('did-finish-load',async()=>{
    try {
      note('MUSE',app.getVersion());
      await run('window.muse.onState(s=>window.snapshot=s);true');
      const until=async(test,ms=12000,interval=100)=>{
        const end=Date.now()+ms;
        do {
          if (await run(`!!(window.snapshot && (${test}))`)) return;
          if (await run(`window.snapshot?.status==='error'`)) throw Error(await run('snapshot.detail'));
          await wait(interval);
        } while (Date.now()<end);
        throw Error('timeout '+test);
      };
      const check=async test=>assert.ok(await run(`!!(${test})`),test);
      const capture=async name=>{
        await wait(220);
        fs.writeFileSync(path.join(dir,name+'.png'),(await c.capturePage()).toPNG());
        note(name,await run('[snapshot.status,snapshot.pid,snapshot.gpu?.used,snapshot.release,innerWidth,innerHeight].join(" ")'));
        await check(`document.body.scrollWidth<=innerWidth && document.body.scrollHeight<=innerHeight &&
          [...document.querySelectorAll('section:not([hidden]),section:not([hidden]) .pane,header,footer,.popup:not([hidden])')].every(el=>el.scrollWidth<=el.clientWidth+1)`);
        await check(`[...document.querySelectorAll('section:not([hidden]) .pane')].every(el=>el.scrollHeight<=el.clientHeight+1)`);
        await check(`[...document.querySelectorAll('.popup:not([hidden])')].every(el=>{const r=el.getBoundingClientRect();return r.top>=0 && r.bottom<=innerHeight && r.right<=innerWidth && r.left>=0})`);
      };
      const click=selector=>run(`document.querySelector(${JSON.stringify(selector)}).click()`);
      const point=async (selector,clickIt=false)=>{
        const pos=await run(`(()=>{let r=document.querySelector(${JSON.stringify(selector)}).getBoundingClientRect();return {x:Math.round(r.left+r.width/2),y:Math.round(r.top+r.height/2)}})()`);
        c.sendInputEvent({...pos,type:'mouseMove'});
        if (clickIt) for (const type of ['mouseDown','mouseUp']) c.sendInputEvent({...pos,type,button:'left',clickCount:1});
        await wait(100);
      };
      const key=async keyCode=>{
        for (const type of ['keyDown','keyUp']) c.sendInputEvent({type,keyCode});
        await wait(60);
      };
      const resize=async (width,height)=>{ w.setContentSize(width,height); await until(`innerWidth===${width} && innerHeight===${height}`); await wait(120); };
      await until('snapshot.gpu && snapshot.status==="off" && !$("profile").disabled');
      await check(`snapshot.settings.idle===0 && $('idleValue').textContent==='不自动卸载' && $('profile').value==='max'`);
      await check(`!document.querySelector('select') && $('guide').rows.length===7 && $('profileList').children.length===7 && $('idleList').children.length===6`);
      await check(`new Set([...document.querySelectorAll('[id]')].map(el=>el.id)).size===document.querySelectorAll('[id]').length`);
      await check(`$('power').textContent===$('homePower').textContent && $('powerIcon').querySelector('path')`);
      await capture('home');
      for (let i of [1,2,3,0]) {
        await click(`nav button:nth-child(${i+1})`);
        await check(`document.querySelector('section:not([hidden])').id===document.querySelector('nav [aria-current]').getAttribute('aria-controls')`);
        await capture('tab'+i);
        if (i===2) {
          await click('[data-action=quit]'); await check('dialog.open'); await capture('confirm'); await click('#cancel');
          await run(`$('port').value='1023';$('port').dispatchEvent(new Event('input'));$('portForm').requestSubmit()`);
          await check(`!$('toast').hidden && snapshot.settings.port===18080`);
          await run(`$('port').dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}));$('toast').hidden=true`);
          await check(`$('port').value==='18080' && $('savePort').disabled`);
        }
        if (i===3) { await run(`$('about').scrollTop=$('about').scrollHeight`); await capture('about-end'); }
      }
      w.focus();
      await point('#profile',true);
      await check(`!$('profileList').hidden && $('profileOption0').ariaSelected==='true' &&
        [...$('profileList').children].every((el,i)=>el.querySelector('em').textContent===$('guide').rows[i].cells[1].textContent)`);
      await point('#profileOption1'); await check(`$('profileOption1').classList.contains('active')`);
      await capture('profiles');
      await key('End'); await wait(1200);
      await check(`$('profile').getAttribute('aria-activedescendant')==='profileOption6' && $('profileList').scrollHeight===$('profileList').clientHeight && $('profileOption6').getBoundingClientRect().bottom<innerHeight`);
      await capture('profiles-end');
      await key('Escape'); await check(`$('profileList').hidden && $('profile').value==='max'`);
      await key('Enter'); await key('End'); await key('Enter');
      await until(`snapshot.settings.profile==='128k' && $('scope').textContent.includes('纯文本') && !$('profile').disabled`);
      await point('#idle',true); await point('#idleOption2'); await capture('idle');
      await point('#idleOption2',true); await until(`snapshot.settings.idle===10 && !$('idle').disabled`);
      await point('#idle',true); await key('Home'); await key('Enter'); await until(`snapshot.settings.idle===0 && !$('idle').disabled`);
      await point('#idle',true); await point('.hardware',true); await check(`$('idleList').hidden`);
      await resize(940,560); await capture('minimum');
      await point('#profile',true);
      await check(`$('profileList').scrollTop>0 && $('profileOption6').ariaSelected==='true' && $('profileOption6').getBoundingClientRect().bottom<innerHeight`);
      await key('Home'); await check(`$('profileList').scrollTop===0`); await capture('minimum-menu');
      await point('#profileOption0',true); await until(`snapshot.settings.profile==='max' && !$('profile').disabled`);
      for (const id of ['monitor','settings','about','model']) {
        await click(`nav button[aria-controls=${id}]`); await capture('minimum-'+id);
      }
      await resize(1360,820); await capture('wide');
      await resize(1160,650);
      await point('.hardware');
      note('Controls, menus, keyboard, scrolling and saved values OK');
      if (process.argv.includes('--load-test')) {
        await click('#primary');
        await until('snapshot.status==="loading"');
        await check(`$('profile').disabled && $('port').disabled && document.querySelector('[data-action=test]').disabled`);
        await capture('loading');
        await until('snapshot.status==="ready"',600000,700); await capture('ready');
        await click('[data-action=test]');
        await until('snapshot.testResult!=null',120000,200);
        await check(`snapshot.testResult.ok && snapshot.logs.some(l=>l.includes('API 测试成功')) && !$('toast').hidden && $('toast').textContent===snapshot.testResult.message`);
        note('API OK',await run(`snapshot.logs.findLast(l=>l.includes('API 测试成功'))`));
        await until(`snapshot.status==='ready'`);
        await capture('tested');
        await click('#primary');
        await until(`snapshot.status==='off' && snapshot.release!==null && !snapshot.measuring`,30000);
        await capture('released');
      }
      assert.deepEqual(errors,[]);
      note('PASS');
      await run('window.muse.action("quit")');
    } catch(e) {
      note(e.stack || String(e),await run(`window.snapshot?.logs.slice(-6).join('\\n')`).catch(()=>''));
      app.exit(2);
    }
  });
});

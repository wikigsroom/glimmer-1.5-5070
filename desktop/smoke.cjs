// Exercised only in the disposable verification copy created by verify.py.
'use strict';
const {app,clipboard}=require('electron');
const os=require('node:os'), http=require('node:http');
const {execFileSync}=require('node:child_process');
const fs=require('node:fs'), path=require('node:path'), assert=require('node:assert/strict');
const dir=path.resolve(process.execPath,'../../output');
fs.mkdirSync(dir,{recursive:true});
const result=[], errors=[];
function note(...a) {
  result.push(a.join(' '));
  fs.writeFileSync(path.join(dir,'check.txt'),result.join('\n'));
}
const wait=ms=>new Promise(r=>setTimeout(r,ms));
function checkListener(port,pid) {
  assert.ok(Number.isInteger(port) && Number.isInteger(pid) && pid>0);
  const ps=path.join(process.env.SystemRoot,'System32/WindowsPowerShell/v1.0/powershell.exe');
  const rows=execFileSync(ps,['-NoProfile','-NonInteractive','-Command',
    `$ErrorActionPreference='Stop'; Get-NetTCPConnection -State Listen -LocalPort ${port} | ForEach-Object { "$($_.LocalAddress) $($_.OwningProcess)" }`],{encoding:'utf8',timeout:15000,windowsHide:true});
  assert.equal(rows.trim(),`0.0.0.0 ${pid}`);
  note('Verified Windows listener',`0.0.0.0:${port}`,pid);
}
async function health(host,port) {
  const response=await new Promise((resolve,reject)=>{
    const req=http.get({host,port,path:'/health',agent:false,signal:AbortSignal.timeout(5000)},resolve);
    req.on('error',reject);
  });
  assert.equal(response.statusCode,200);
  let body='';
  for await (const chunk of response) body+=chunk;
  assert.equal(JSON.parse(body).status,'ok');
}
// Exercise renderer → IPC → clipboard without replacing the user's clipboard.
let copied;
clipboard.writeText=text=>{copied=text;};
app.once('browser-window-created',(_,w)=>{
  const c=w.webContents, run=code=>c.executeJavaScript(code);
  // Cold model loads can outlast the Windows occlusion timeout. Keep screenshots current.
  c.setBackgroundThrottling(false);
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
        // Wait for a paint after the DOM state change, not just the IPC response.
        await run(`new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve(true))))`);
        await wait(220);
        fs.writeFileSync(path.join(dir,name+'.png'),(await c.capturePage()).toPNG());
        note(name,await run('[snapshot.status,snapshot.pid,snapshot.gpu?.used,snapshot.release,innerWidth,innerHeight].join(" ")'));
        await check(`document.body.scrollWidth<=innerWidth && document.body.scrollHeight<=innerHeight &&
          [...document.querySelectorAll('section:not([hidden]),section:not([hidden]) .pane,header,footer,.popup:not([hidden]),#network:popover-open,#network:popover-open #adapters')].every(el=>el.scrollWidth<=el.clientWidth+1)`);
        await check(`[...document.querySelectorAll('section:not([hidden]) .pane')].every(el=>el.scrollHeight<=el.clientHeight+1)`);
        await check(`[...document.querySelectorAll('.popup:not([hidden]),#network:popover-open')].every(el=>{const r=el.getBoundingClientRect();return r.top>=0 && r.bottom<=innerHeight && r.right<=innerWidth && r.left>=0})`);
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
      await check(`$('profileValue').textContent==='日常加速（推荐）' && $('profileOption0').textContent.includes('（推荐）') &&
        [...$('guide').rows].filter(r=>r.cells[0].textContent.includes('（推荐）')).length===1 &&
        $('guide').rows[0].cells[1].textContent==='SOLO MAX' && $('guide').rows[0].cells[0].textContent===$('profileValue').textContent &&
        $('guide').rows[0].textContent.includes('max_tokens') && $('about').textContent.includes('24,064')`);
      await check(`$('bindLabel').textContent==='监听设置' && $('bind').textContent==='0.0.0.0:18080' && $('url').textContent==='http://127.0.0.1:18080/v1'`);
      await check(`$('note').textContent.includes('所有 IPv4 网卡') && $('note').textContent.includes('无需认证')`);
      await capture('home');
      const addresses=async name=>{
        const expected=Object.values(os.networkInterfaces()).flat().filter(n=>n.family==='IPv4' && !n.internal && n.address!=='0.0.0.0' && !n.address.startsWith('127.'));
        await click('#addresses');
        await until(`$('network').matches(':popover-open') && !$('adapters').textContent.includes('正在读取')`);
        assert.deepEqual(await run(`all('#adapters code').map(el=>el.textContent)`),expected.map(n=>`http://${n.address}:18080/v1`));
        await check(`$('toast').hidden && $('network').textContent.includes('无需认证')`);
        if (!expected.length) await check(`$('adapters').textContent.includes('没有可用')`);
        await capture(name);
        if (expected.length) {
          await click('#adapters button');
          await until(`!$('network').matches(':popover-open') && $('toast').textContent==='网卡地址已复制'`);
          assert.equal(copied,`http://${expected[0].address}:18080/v1`);
        } else await click('#addresses');
        await run(`$('toast').hidden=true`);
      };
      await click('[data-action=copy]');
      await until(`$('toast').textContent==='本机地址已复制'`);
      assert.equal(copied,'http://127.0.0.1:18080/v1');
      assert.equal((await run(`muse.action('copy',{address:'0.0.0.0',port:18080})`)).ok,false);
      assert.equal(copied,'http://127.0.0.1:18080/v1');
      await addresses('network');
      const original=os.networkInterfaces;
      try {
        os.networkInterfaces=()=>({loopback:[{family:'IPv4',internal:true,address:'127.0.0.1'}]});
        await addresses('network-empty');
      } finally { os.networkInterfaces=original; }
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
      await addresses('minimum-network');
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
        await check(`$('bindLabel').textContent==='正在监听'`);
        const {port,items}=await run(`muse.action('interfaces')`);
        checkListener(port,await run('snapshot.pid'));
        await health('127.0.0.1',port);
        for (const {address} of items) await health(address,port);
        note('Local HTTP /health OK: loopback and',items.length,'non-loopback IPv4 addresses');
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

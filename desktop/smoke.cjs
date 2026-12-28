// Run in a test build only, via desktop/verify.py.
const {app,BrowserWindow}=require('electron'),fs=require('fs'),path=require('path');
const dir=path.resolve(process.execPath,'../../output');fs.mkdirSync(dir,{recursive:true});
let result=[];function note(...a){result.push(a.join(' '));fs.writeFileSync(path.join(dir,'check.txt'),result.join('\n'))}
const wait=ms=>new Promise(r=>setTimeout(r,ms));
app.once('browser-window-created',(_,w)=>{const c=w.webContents;const run=code=>c.executeJavaScript(code);
 c.on('console-message',(_,d)=>{if(d.level==='error')note('error',d.message)});
 c.once('did-finish-load',async()=>{try{
 await run('window.muse.onState(s=>window.snapshot=s);true');
 const until=async(test,ms=15000)=>{const end=Date.now()+ms;while(Date.now()<end){await wait(500);let r=await run(`window.snapshot && (${test})`);if(r)return;if(await run(`window.snapshot?.status==='error'`))throw Error(await run('window.snapshot.detail'))}throw Error('timeout '+test)};
 const capture=async name=>{await wait(450);fs.writeFileSync(path.join(dir,name+'.png'),(await c.capturePage()).toPNG());note(name,await run('[snapshot.status,snapshot.pid,snapshot.gpu?.used,snapshot.release,document.body.scrollWidth,innerWidth].join(" ")'))};
 await until('snapshot.gpu && snapshot.status==="off"');await capture('home');
 for(let i of [1,2,3,0]){await run(`document.querySelectorAll('nav button')[${i}].click()`);await capture('tab'+i)}
 if(process.argv.includes('--load-test')){
 await run('document.querySelector("#primary").click()');await until('snapshot.status==="ready"',600000);await capture('ready');
 note(JSON.stringify(await run('window.muse.action("test")')));await until('snapshot.logs.some(l=>l.includes("API 测试成功")) && snapshot.status==="ready"',120000);note('API OK');
 await run('document.querySelector("#primary").click()');await until('snapshot.status==="off" && snapshot.release!==null',30000);await capture('released')}
 note('PASS');await run('window.muse.action("quit")')
 }catch(e){note(String(e),await run('window.snapshot?.logs.slice(-8).join("\\n")'));app.exit(2)}})});

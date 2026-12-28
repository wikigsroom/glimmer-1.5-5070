'use strict';
const {app,BrowserWindow,Menu,Tray,ipcMain,clipboard,dialog,nativeImage}=require('electron');
const fs=require('fs'),path=require('path'),rl=require('readline'),{spawn}=require('child_process');
const home=path.dirname(process.execPath),root=path.dirname(home),data=path.join(root,'desktop-data');
const file=path.join(data,'settings.json'), icon=path.join(__dirname,'muse.png');
fs.mkdirSync(data,{recursive:true});app.setPath('userData',data);app.disableHardwareAcceleration();
app.setAppUserModelId('MUSE.Desktop');
const presets=require('./profiles'),profiles=Object.keys(presets);
const defaults={profile:'max',port:18080,idle:15,autostart:false,top:false};
function validate(v){return Object.keys(v).every(k=>Object.hasOwn(defaults,k))&&profiles.includes(v.profile)&&Number.isInteger(v.port)&&v.port>=1024&&v.port<=65535&&[0,5,10,15,30,60].includes(v.idle)&&typeof v.top==='boolean'&&typeof v.autostart==='boolean'}
let settings={...defaults};try{let v={...defaults,...JSON.parse(fs.readFileSync(file))};if(validate(v))settings=v}catch{}
const state={status:'off',detail:'检查本地服务',gpu:null,ram:null,history:[],logs:[],pid:null,requests:null,settings,version:app.getVersion(),idleLeft:null,release:null,measuring:false,testResult:null};
const labels={off:'未加载',loading:'加载中',ready:'已就绪',busy:'忙碌',error:'异常',stopping:'正在释放',external:'端口已占用'};
let win,tray,engine,meter,closing=false,restart=false,lastMenu='',idleSince=0,lastReport=0,lastTokens=null,baseline=null,measureAt=0,sampling=0;
function log(text){state.logs.push(`${new Date().toLocaleTimeString('zh-CN',{hour12:false})}  ${String(text).slice(0,800)}`);if(state.logs.length>250)state.logs.shift()}
function send(){state.measuring=Boolean(measureAt);
 if(win&&!win.isDestroyed()&&!win.webContents.isDestroyed())win.webContents.send('state',state);
 if(!tray||closing)return;
 const status=state.status;
 tray.setToolTip(`MUSE · ${labels[status]} · ${presets[settings.profile].name}${state.gpu?' · 显存 '+(state.gpu.used/1024).toFixed(1)+' GiB':''}`);
 const key=status+settings.profile+state.measuring;if(key===lastMenu)return;lastMenu=key;
 const item=(label,name,enabled=true)=>({label,enabled,click:async()=>{const r=await action(name);if(!r.ok){log(r.message);show()}}});
 tray.setContextMenu(Menu.buildFromTemplate([
   {label:'打开面板 · '+labels[status],click:show},{type:'separator'},
   {label:'所有 IPv4 网卡 · API 无需认证',enabled:false},
   item('启动模型 · '+presets[settings.profile].name,'start',['off','error'].includes(status)&&!state.measuring),
   item(status==='loading'?'取消加载':'卸载模型','stop',['ready','loading'].includes(status)),
   item('重启服务','restart',status==='ready'),{type:'separator'},item('完全退出','quit')]))}
function show(){if(closing)return;if(win){if(win.isMinimized())win.restore();win.show();win.focus();send();return}
 win=new BrowserWindow({width:1160,height:650,minWidth:940,minHeight:560,frame:false,show:false,alwaysOnTop:settings.top,backgroundColor:'#101010',icon,webPreferences:{preload:path.join(__dirname,'preload.js'),contextIsolation:true,nodeIntegration:false,sandbox:true}});
 win.webContents.setWindowOpenHandler(()=>({action:'deny'}));win.webContents.on('will-navigate',e=>e.preventDefault());
 win.webContents.on('render-process-gone',(_,d)=>{log('窗口异常退出 '+d.reason);win?.destroy()});
 win.on('closed',()=>{win=null});win.once('ready-to-show',()=>{win?.show();send()});win.loadFile(path.join(__dirname,'index.html'))}
function worker(script,args,receive,exit){const child=spawn(path.join(home,'python','python.exe'),['-B','-X','utf8','-u',path.join(home,script),...args],{cwd:root,windowsHide:true,stdio:'pipe'});
 child.stdin.on('error',e=>log(e.message));child.on('error',e=>log(e.message));
 rl.createInterface({input:child.stderr}).on('line',log);
 rl.createInterface({input:child.stdout}).on('line',s=>{try{receive(JSON.parse(s))}catch(e){log('进程消息异常 '+e.message)}});child.once('close',exit);return child}
// Only enumerate when requested. Never accept arbitrary clipboard text from the renderer.
function interfaces(){
 const result=[];
 for(const [name,items] of Object.entries(require('node:os').networkInterfaces())){
   for(const {family,internal,address} of items??[]){
     if(family==='IPv4'&&!internal&&address!=='0.0.0.0'&&!address.startsWith('127.'))result.push({name,address});
   }
 }
 return result;
}
function command(action){if(!engine?.stdin.writable)throw Error('管理进程不可用，请重新打开面板');engine.stdin.write(JSON.stringify({action,port:settings.port,profile:settings.profile})+'\n')}
function report(s){
 if(s.log){if(s.log.includes('拒绝停止')){restart=false;baseline=null}log(s.log);return}
 if(typeof s.test==='boolean'){
   state.testResult={id:(state.testResult?.id??0)+1,ok:s.test,message:s.test?'测试成功，本地 API 已响应。':'测试失败或已中断，请查看运行监控中的日志。'};
   send();return
 }
 if(!Object.hasOwn(labels,s.status))return;
 const now=Date.now(),prev=state.status;
 if(s.status==='ready'&&s.requests===0){if(!idleSince||lastTokens!==s.tokens||now-lastReport>6000)idleSince=now}else idleSince=0;
 lastReport=now;lastTokens=s.tokens;
 if(prev!==s.status){log(`${labels[s.status]} · ${s.detail||''}`);
 if(s.status==='stopping'&&baseline==null)baseline=state.gpu?.used??null;
 if(s.status==='off'&&baseline!=null)measureAt=now+1600;
 if(['error','busy','external'].includes(s.status)){restart=false;if(s.status!=='external')baseline=null;measureAt=0}}
 for(const k of ['status','detail','pid','requests'])state[k]=s[k]??null;
 if(s.status==='off'&&restart&&!measureAt){restart=false;start()}
 if(prev!==s.status)send()}
function start(){idleSince=0;state.release=null;baseline=null;measureAt=0;command('start');state.status='loading';state.detail='启动前检查';log('加载 '+presets[settings.profile].name);send()}
function stop(mode){baseline=state.gpu?.used??null;idleSince=0;restart=mode==='restart';command(mode==='force'?'force':'stop');state.status='stopping';state.detail='正在停止推理服务';send()}
function tick(){if(closing)return;const now=Date.now();
 if(!sampling&&meter?.stdin.writable){sampling=now;meter.stdin.write('sample\n')}
 if(sampling&&now-sampling>7500){meter?.kill();state.gpu=null}
 state.history=state.history.filter(e=>e.time>now-60500);
 const count=settings.idle&&state.status==='ready'&&state.requests===0&&now-lastReport<4500&&idleSince;
 state.idleLeft=count?Math.max(0,Math.ceil((idleSince+settings.idle*60000-now)/1000)):null;
 if(state.idleLeft===0){log('空闲时间已到，准备卸载');stop('stop')}
 if(measureAt&&now>=measureAt&&state.status==='off'){
 state.release=state.gpu&&baseline!=null?Math.max(0,baseline-state.gpu.used):null;
 log(state.release==null?'引擎已退出，显存读数不可用':`引擎已退出，全卡显存净下降 ${state.release} MiB`);baseline=null;measureAt=0;
 if(restart){restart=false;start()}}
 send();setTimeout(tick,!win&&!measureAt&&!['loading','stopping'].includes(state.status)?3000:1000)}
function monitor(){meter=worker('telemetry.py',[],s=>{sampling=0;state.gpu=s.gpu;state.ram=s.ram;if(s.gpu)state.history.push({...s.gpu,time:Date.now()})},()=>{meter=null;sampling=0;state.gpu=null;if(!closing)setTimeout(monitor,5000)})}
function save(patch){const next={...settings,...patch};if(!validate(next))throw Error('无效的设置');const change=next.port!==settings.port;
 if((change||next.profile!==settings.profile)&&!['off','error','external'].includes(state.status))throw Error('停服后才能更换端口或预设');
 fs.writeFileSync(file+'.new',JSON.stringify(next,null,2));fs.renameSync(file+'.new',file);
 if(next.autostart!==settings.autostart)app.setLoginItemSettings({openAtLogin:next.autostart,path:process.execPath,args:['--tray']});
 if(next.idle!==settings.idle)idleSince=Date.now();settings=state.settings=next;win?.setAlwaysOnTop(next.top);if(change)command('port');log('设置已保存');send()}
async function quit(confirmed){if(closing)return false;
 if(['busy','loading'].includes(state.status)&&!(confirmed?.status===state.status&&confirmed?.pid===state.pid)){
 const {response}=await dialog.showMessageBox({type:'warning',message:'完全退出会中断当前任务并卸载模型。',buttons:['取消','停止并退出'],cancelId:0,defaultId:0});if(!response)return false}
 closing=true;restart=false;meter?.stdin.end();win?.hide();if(!engine){app.exit();return true}
 const child=engine;child.once('close',()=>app.exit());if(child.stdin.writable)child.stdin.end('{"action":"shutdown"}\n');setTimeout(()=>child.kill(),16000);return true}
async function action(name,v){try{const status=state.status;let message='操作已提交';switch(name){
 case 'start':if(!['off','error'].includes(status)||measureAt)throw Error('请等待资源检查结束');start();break;
 case 'restart':case 'force':case 'stop':if(!(status==='ready'||(name==='force'&&status==='busy')||(name==='stop'&&status==='loading')))throw Error('请检查服务状态，有任务时请先确认中断');stop(name);break;
 case 'test':if(status!=='ready')throw Error('服务尚未空闲');command('test');message='正在发送测试请求…';break;
 case 'save':save(v);message='设置已保存';break;
 case 'interfaces':return {ok:true,port:settings.port,items:interfaces()};
 case 'copy':{
   const host=v===undefined?'127.0.0.1':v.address;
   if(v!==undefined&&(v.port!==settings.port||!interfaces().some(item=>item.address===host)))throw Error('网卡或端口已变化，请重新打开局域网地址列表。');
   clipboard.writeText(`http://${host}:${settings.port}/v1`);message=v===undefined?'本机地址已复制':'网卡地址已复制';break;
 }
 case 'export':{const r=await dialog.showSaveDialog(win,{defaultPath:path.join(root,'output','MUSE-'+Date.now()+'.log')});if(r.canceled)return {ok:true,message:'已取消'};fs.writeFileSync(r.filePath,state.logs.join('\r\n'));message='日志已导出';break}
 case 'min':win?.minimize();break;case 'maximize':if(win?.isMaximized())win.unmaximize();else win?.maximize();break;
 case 'hide':setImmediate(()=>win?.close());break;case 'quit':await quit(v);break;
 default:throw Error('未知操作')}
 return {ok:true,message}}catch(e){return {ok:false,message:e.message}}}
if(!app.requestSingleInstanceLock())app.quit();else{
 app.on('second-instance',show);app.on('window-all-closed',()=>{});app.on('before-quit',e=>{if(!closing){e.preventDefault();quit()}});
 app.whenReady().then(()=>{Menu.setApplicationMenu(null);tray=new Tray(nativeImage.createFromPath(icon).resize({width:32}));tray.on('click',show);
 ipcMain.on('subscribe',send);ipcMain.handle('action',(e,n,v)=>e.sender===win?.webContents?action(n,v):{ok:false,message:'窗口已关闭'});
 log('MUSE Desktop '+state.version);engine=worker('engine.py',[String(settings.port)],report,code=>{engine=null;if(!closing){state.status='error';state.detail='管理进程退出 '+code+'，请完全退出后重开';log(state.detail);send()}});
 monitor();tick();if(!process.argv.includes('--tray'))show();
 });}

'use strict';
const $=id=>document.getElementById(id);
const all=selector=>[...document.querySelectorAll(selector)];
const phases={off:'未加载',loading:'正在加载',ready:'已就绪',busy:'服务忙碌',stopping:'正在卸载',error:'启动异常',external:'端口已被占用'};
const metrics={used:['显存','GiB'],util:['利用率','%'],temp:['温度','°C'],power:['功耗','W']};
const finite=Number.isFinite;
const gb=n=>finite(n)?(n/1024).toFixed(1):'—';
const reading=(key,n)=>finite(n)?`${key==='used'?gb(n):Math.round(n)} ${metrics[key][1]}`:'—';
function text(id,value) {
  const el=$(id), next=String(value??'—');
  if (el.textContent!==next) el.textContent=next;
}
const choices=Object.entries(presets).map(([id,p])=>({...p,id}));
const profilePicker=new Picker($('profile'),choices,profile=>act('save',{profile}));
const idlePicker=new Picker($('idle'),[0,5,10,15,30,60].map(id=>({id,name:id?`空闲 ${id} 分钟后卸载`:'不自动卸载'})),idle=>act('save',{idle}));
for (const p of choices) {
  const row=$('guide').insertRow();
  for (const content of [p.name,p.legacy,p.scope,p.detail]) row.insertCell().textContent=content;
}
for (const [key,[label]] of Object.entries(metrics)) {
  const item=document.createElement('div');
  item.className='metric';
  item.innerHTML=`<div class="row">${label}<b id="${key}">—</b></div><div class="plot"><canvas id="${key}Plot" role="img" aria-label="最近 60 秒的${label}趋势"></canvas></div>`;
  $('charts').append(item);
}
let state,page='model',portDirty=false,toastTimer,frame,confirmation;
const pending=new Set();
const editable=()=>['off','error','external'].includes(state?.status);
const actionButton=name=>document.querySelector(`[data-action="${name}"]`);
function notify(message,error=false) {
  clearTimeout(toastTimer);
  text('toast',message);
  $('toast').classList.toggle('error',error);
  $('toast').hidden=false;
  toastTimer=setTimeout(()=>{ $('toast').hidden=true; },error?5500:2100);
}
function controls() {
  if (!state) return;
  const {status,settings,measuring}=state;
  const external=status==='external', canEdit=editable(), saving=pending.has('save');
  const busy=status==='busy', loading=status==='loading';
  const waiting=['start','stop','restart','force'].some(name=>pending.has(name));
  $('primary').disabled=waiting || external || status==='stopping' || measuring || (canEdit && saving);
  $('primaryIcon').setAttribute('href',canEdit?'#play':busy?'#warningMark':'#stop');
  text('primaryLabel',external?'请先更换端口':status==='stopping'?'正在卸载模型':measuring?'正在核对显存':busy?'强制停止':loading?'取消加载':canEdit?'启动模型':'卸载模型');
  const restart=actionButton('restart');
  restart.hidden=status!=='ready';
  restart.disabled=waiting;
  profilePicker.sync(settings.profile,!canEdit || saving || waiting || measuring);
  $('profile').title=canEdit?'切换运行预设':'卸载模型后可切换预设';
  idlePicker.sync(settings.idle,external || saving);
  $('port').disabled=$('profile').disabled;
  $('savePort').disabled=$('port').disabled || !portDirty;
  text('portHint',canEdit?'范围为 1024 至 65535。修改后请同步更新客户端地址。':'卸载模型后可修改端口。');
  for (const key of ['top','autostart']) {
    $(key).disabled=saving;
    if (!saving) $(key).checked=settings[key];
  }
  for (const name of ['test','copy','export']) actionButton(name).disabled=pending.has(name) || (name==='test' && (status!=='ready' || waiting));
  actionButton('test').title=status==='ready'?'发送一条简短请求，结果见运行监控':'模型就绪且空闲时可测试';
  if (!saving && !portDirty && $('port').value!==String(settings.port)) $('port').value=settings.port;
  const p=presets[settings.profile];
  text('scope',`${p.scope} · ${settings.profile==='128k'?'纯文本':'图文'}`);
  text('profileHint',p.hint);
  text('currentProfile',`${p.name} · ${p.scope}`);
  text('url',`http://127.0.0.1:${settings.port}/v1`);
  text('bindLabel',status==='ready' || (busy && state.requests!=null)?'正在监听':'监听设置');
  text('bind',`0.0.0.0:${settings.port}`);
  $('addresses').disabled=saving;
}
async function act(name,data) {
  if (pending.has(name)) return;
  const focus=document.activeElement;
  pending.add(name);
  controls();
  try {
    const result=await window.muse.action(name,data);
    if (!result.ok) return notify(result.message || '操作未完成，请查看事件日志。',true);
    if (name==='save') {
      Object.assign(state.settings,data);
      if ('port' in data) portDirty=false;
    }
    if (['test','copy','export'].includes(name) || (name==='save' && 'port' in data)) notify(result.message);
  } catch (err) { notify(err.message || '面板连接失败，请重试。',true); }
  finally {
    pending.delete(name);
    controls();
    if (name==='save' && document.activeElement===document.body) focus?.focus({preventScroll:true});
  }
}
const network=$('network');
network.addEventListener('beforetoggle',e=>{
  if (e.newState!=='open') return;
  $('toast').hidden=true;
  text('adapters','正在读取网卡地址…');
});
network.addEventListener('toggle',async e=>{
  if (e.newState!=='open') return;
  try {
    const {ok,items,port}=await window.muse.action('interfaces');
    if (!ok) throw Error();
    if (!items.length) return text('adapters','没有可用的网卡地址，请连接网络后重新打开。');
    $('adapters').replaceChildren(...items.map(({name,address})=>{
      const row=document.createElement('div'), label=document.createElement('span');
      const code=document.createElement('code'), copy=document.createElement('button');
      label.textContent=label.title=name;
      code.textContent=`http://${address}:${port}/v1`;
      copy.textContent='复制';
      copy.setAttribute('aria-label',`复制 ${name} 的地址 ${address}`);
      copy.onclick=()=>{ network.hidePopover(); act('copy',{address,port}); };
      row.append(label,code,copy);
      return row;
    }));
  } catch { text('adapters','无法读取网卡地址，请检查网络后重新打开。'); }
});
const dialog=document.querySelector('dialog');
function ask(name) {
  const force=name==='force';
  confirmation={name,pid:state?.pid,status:state?.status};
  text('confirmTitle',force?'强制停止模型？':'完全退出 MUSE？');
  text('warning',force?'目前有请求或无法确认服务空闲。强制停止会中断正在进行的推理。':
    ['busy','loading'].includes(state.status)?'完全退出会中断当前任务并卸载模型。若要保留服务，请取消后关闭窗口。':
    '退出会卸载由本应用启动的模型。若要保留服务，请取消后点击右上角的关闭按钮。');
  text('confirm',force?'强制停止':'完全退出');
  dialog.showModal();
}
$('cancel').onclick=()=>dialog.close();
$('confirm').onclick=()=>{
  const {name,pid}=confirmation;
  dialog.close();
  if (name==='force' && (state.status!=='busy' || state.pid!==pid)) return;
  act(name,confirmation);
};
$('primary').onclick=()=>{
  if (state.status==='busy') ask('force');
  else if (editable()) act('start');
  else if (['loading','ready'].includes(state.status)) act('stop');
};
for (const button of all('[data-action]')) {
  const name=button.dataset.action;
  button.onclick=()=>name==='quit'?ask(name):act(name);
}
for (const id of ['top','autostart']) $(id).onchange=()=>act('save',{[id]:$(id).checked});
$('port').oninput=()=>{ portDirty=true; controls(); };
$('port').onkeydown=e=>{ if (e.key==='Escape') { portDirty=false; controls(); } };
$('portForm').onsubmit=e=>{
  e.preventDefault();
  if (!editable() || $('savePort').disabled) return;
  if (!$('port').validity.valid) {
    $('port').focus();
    return notify('请输入 1024 到 65535 之间的整数端口。',true);
  }
  act('save',{port:$('port').valueAsNumber});
};
for (const button of all('nav button')) button.onclick=()=>{
  Picker.current?.close();
  $(page).hidden=true;
  document.querySelector('nav [aria-current]').removeAttribute('aria-current');
  page=button.getAttribute('aria-controls');
  button.setAttribute('aria-current','page');
  $(page).hidden=false;
  if (page==='monitor') updateLogs();
  scheduleCharts();
};
document.querySelector('.runtime').addEventListener('scroll',()=>Picker.current?.close());
function updateLogs() {
  if (!state) return;
  const el=$('logs'), next=state.logs.join('\n') || '暂无事件记录';
  if (el.textContent===next) return;
  const follow=el.scrollHeight-el.clientHeight-el.scrollTop<8;
  el.textContent=next;
  if (follow) el.scrollTop=el.scrollHeight;
}
function render(snapshot) {
  const old=state;
  state={...snapshot,settings:{...snapshot.settings}};
  const {gpu,ram,status,requests,detail,pid,version,idleLeft,release}=state;
  if (!editable()) portDirty=false;
  if (dialog.open && confirmation.name==='force' && (status!=='busy' || confirmation.pid!==pid)) dialog.close();
  document.body.dataset.status=status;
  const name=gpu?.name || '显卡读数不可用';
  for (const id of ['gpuName','cardName','device']) { text(id,name); $(id).title=name; }
  const total=gpu?.total, ok=finite(gpu?.used) && total>0;
  text('capacity',ok?`总显存 ${gb(total)} GiB`:'');
  text('memory',ok?gb(gpu.used):'—');
  text('available',ok?reading('used',Math.max(0,total-gpu.used)):'—');
  const percent=ok?Math.max(0,Math.min(100,100*gpu.used/total)):0;
  $('fill').style.width=`${percent}%`;
  if (ok) $('meter').setAttribute('aria-valuenow',String(Math.round(percent)));
  else $('meter').removeAttribute('aria-valuenow');
  $('meter').title=ok?`已用 ${Math.round(percent)}% · ${gpu.used} / ${total} MiB`:'等待采样';
  text('phase',phases[status]);
  $('phase').title=detail;
  text('requests',requests);
  let note=detail;
  if (status==='ready' && finite(idleLeft) && state.settings.idle) {
    const left=Math.max(0,Math.ceil(idleLeft));
    note=`若持续空闲，${Math.floor(left/60)}:${String(left%60).padStart(2,'0')} 后自动卸载`;
  } else if (status==='off') {
    note=finite(release)?`卸载后整卡显存净下降 ${Math.round(release).toLocaleString('zh-CN')} MiB`:state.measuring?'模型已停止，正在读取显存。':'启动后监听所有 IPv4 网卡，API 无需认证。';
  } else if (status==='error') note='启动失败，请查看「运行监控」中的日志。';
  else if (status==='external') note='此端口已被占用，请在系统设置中更换。';
  else if (status==='loading') note='正在加载并验证模型，冷启动可能需要几分钟。';
  text('note',note);
  $('note').title=detail || note;
  text('detail',detail);
  text('pid',pid);
  text('version','v'+version+' · Windows x64');
  for (const key of ['free','commit']) text(key,reading('used',ram?.[key]));
  for (const key in metrics) {
    const value=reading(key,gpu?.[key]);
    text(key,value);
    if (key!=='used') text('home'+key[0].toUpperCase()+key.slice(1),value);
  }
  if (old && state.testResult && state.testResult.id!==old.testResult?.id) notify(state.testResult.message,!state.testResult.ok);
  controls();
  if (page==='monitor') updateLogs();
  scheduleCharts();
}

// Render real timestamps only. Leave unsampled time and gaps between segments empty.
function chart(canvas,key,history,now,large=false) {
  const w=canvas.clientWidth,h=canvas.clientHeight,ratio=window.devicePixelRatio || 1;
  if (!w || !h) return;
  const ctx=canvas.getContext('2d');
  if (canvas.width!==Math.round(w*ratio)) canvas.width=Math.round(w*ratio);
  if (canvas.height!==Math.round(h*ratio)) canvas.height=Math.round(h*ratio);
  ctx.setTransform(ratio,0,0,ratio,0,0);
  ctx.clearRect(0,0,w,h);
  const points=history.filter(p=>finite(p[key]));
  const max=Math.max(0,...points.map(p=>p[key]));
  const upper=key==='used'?Math.ceil((state.gpu?.total || max || 1024)/1024):key==='power'?Math.max(50,Math.ceil(max/50)*50):Math.max(100,max);
  const rows=large?(h>=200?6:4):2, cols=large?6:2;
  const label=n=>String(+n.toFixed(1));
  ctx.font=`${large?12:11}px "Segoe UI", "Microsoft YaHei UI", sans-serif`;
  const x0=Math.ceil(ctx.measureText(label(upper)).width)+(large?13:7),x1=w-14;
  const y0=8,y1=h-(large?28:23);
  const x=f=>Math.round(x0+(x1-x0)*f)+.5,y=f=>Math.round(y1-(y1-y0)*f)+.5;
  ctx.lineWidth=1;
  ctx.beginPath();
  ctx.fillStyle='#a7a7a7'; ctx.textAlign='right'; ctx.textBaseline='middle';
  for (let i=0;i<=rows;i++) {
    const pos=y(i/rows);
    ctx.moveTo(x(0),pos); ctx.lineTo(x(1),pos);
    ctx.fillText(label(upper*i/rows),x0-(large?12:6),pos);
  }
  ctx.strokeStyle='#363636'; ctx.stroke();
  ctx.textAlign='center'; ctx.textBaseline='bottom'; ctx.beginPath();
  for (let i=0;i<=cols;i++) {
    const pos=x(i/cols);
    ctx.moveTo(pos,y(1)); ctx.lineTo(pos,y(0));
    ctx.fillText(i===cols?'现在':`${60-i*60/cols} 秒`,pos,h);
  }
  ctx.setLineDash([2,4]); ctx.strokeStyle='#3b3b3b'; ctx.stroke(); ctx.setLineDash([]);
  if (!points.length) {
    ctx.textBaseline='middle'; ctx.fillText('等待采样',x(.5),y(.5)); return;
  }
  const fill=ctx.createLinearGradient(0,y(1),0,y(0));
  fill.addColorStop(0,'rgba(220,220,220,.25)'); fill.addColorStop(1,'rgba(220,220,220,.025)');
  ctx.fillStyle=fill; ctx.strokeStyle='#e6e6e6'; ctx.lineWidth=large?2:1.5; ctx.lineJoin='round';
  let first,last,previous;
  function finish(end=false) {
    if (first!==last) {
      ctx.stroke(); ctx.lineTo(last.x,y(0)); ctx.lineTo(first.x,y(0)); ctx.closePath(); ctx.fill();
    }
    if (first===last || end) {
      ctx.save(); ctx.fillStyle=ctx.strokeStyle; ctx.beginPath(); ctx.arc(last.x,last.y,large?3.5:2.5,0,2*Math.PI); ctx.fill(); ctx.restore();
    }
  }
  for (const p of points) {
    const point={x:x(1-(now-p.time)/60000),y:y(Math.min(1,Math.max(0,p[key]/(key==='used'?1024:1)/upper)))};
    if (!last || p.time-previous>5500) {
      if (last) finish();
      first=point; ctx.beginPath(); ctx.moveTo(point.x,point.y);
    } else ctx.lineTo(point.x,point.y);
    last=point; previous=p.time;
  }
  finish(true);
}
function scheduleCharts() {
  if (frame || !state || document.hidden) return;
  frame=requestAnimationFrame(()=>{
    frame=0;
    const now=Date.now();
    const history=state.history.filter(p=>p.time>=now-60000 && p.time<=now).sort((a,b)=>a.time-b.time);
    if (page==='model') chart($('memoryPlot'),'used',history,now,true);
    if (page==='monitor') for (const key in metrics) chart($(key+'Plot'),key,history,now);
  });
}
window.addEventListener('resize',scheduleCharts);
document.addEventListener('visibilitychange',scheduleCharts);
window.muse.onState(render);

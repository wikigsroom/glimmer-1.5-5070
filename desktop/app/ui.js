'use strict';
const $ = id => document.getElementById(id);
const all = selector => [...document.querySelectorAll(selector)];
const profiles = {max:'SOLO MAX · 256K',long:'SOLO LONG · 256K',stock:'SOLO STOCK · 256K',solo:'SOLO · 256K',perf:'256K PERF','256k':'256K','128k':'128K'};
const phases = {off:'未启动',loading:'加载中',ready:'已就绪',busy:'推理中',stopping:'卸载中',error:'异常',external:'外部服务'};
const metrics = {used:['显存','GB'],util:['利用率','%'],temp:['温度','°C'],power:['功耗','W']};
const finite = Number.isFinite;
const gb = n => finite(n) ? (n/1024).toFixed(1) : '—';
const reading = (key,n) => finite(n) ? `${key==='used'?gb(n):Math.round(n)} ${metrics[key][1]}` : '—';
function text(id,value) {
  const el=$(id), next=String(value ?? '—');
  if (el.textContent!==next) el.textContent=next;
}
function truncate(id,value) { text(id,value); $(id).title=value || ''; }
for (const [id,label] of Object.entries(profiles)) $('profile').add(new Option(label,id));
for (const n of [0,5,10,15,30,60]) $('idle').add(new Option(n?`空闲 ${n} 分钟后卸载`:'不自动卸载',n));
for (const [key,[label]] of Object.entries(metrics)) {
  const item=document.createElement('div');
  item.className='metric';
  item.innerHTML=`<div class="row">${label}<b id="${key}">—</b></div><div class="plot"><canvas id="${key}Plot" aria-label="${label}趋势"></canvas></div>`;
  $('charts').append(item);
}
let state, page='model', portDirty=false, toastTimer, frame, confirmation;
const pending=new Set();
const editable=()=>['off','error','external'].includes(state?.status);
const actionButton=name=>document.querySelector(`[data-action="${name}"]`);
function notify(message,error=false) {
  clearTimeout(toastTimer);
  text('toast',message);
  $('toast').classList.toggle('error',error);
  $('toast').hidden=false;
  toastTimer=setTimeout(()=>{ $('toast').hidden=true; },error?5500:2600);
}
function controls() {
  if (!state) return;
  const {status,settings}=state;
  const external=status==='external', canEdit=editable(), saving=pending.has('save');
  const start=canEdit, busy=status==='busy', loading=status==='loading';
  const primary=start?'start':busy?'force':'stop';
  const waiting=pending.has(primary) || (start && saving);
  $('primary').disabled=waiting || external || status==='stopping';
  $('primary').classList.toggle('danger',busy);
  $('primaryIcon').setAttribute('href',start?'#play':'#trash');
  text('primaryLabel',external?'外部服务，无法操作':status==='stopping'?'正在卸载模型':waiting?'正在处理…':busy?'强制停止模型':loading?'取消加载':start?'启动模型':'卸载模型并释放显存');
  const restart=actionButton('restart');
  restart.hidden=status!=='ready';
  restart.disabled=pending.has('restart') || pending.has('stop');
  if (status==='ready' && pending.has('restart')) $('primary').disabled=true;
  $('profile').disabled=!canEdit || saving || pending.has('start');
  $('profile').title=canEdit?'切换模型预设':'卸载模型后可切换预设';
  $('idle').disabled=external || saving;
  $('port').disabled=$('profile').disabled;
  $('savePort').disabled=$('port').disabled || !portDirty;
  text('portHint',canEdit?'可用范围为 1024 至 65535。':'停止模型后可修改端口。');
  for (const key of ['top','autostart']) $(key).disabled=saving;
  for (const name of ['test','copy','export']) actionButton(name).disabled=pending.has(name) || (name==='test' && status!=='ready');
  if (!saving) {
    for (const key of ['profile','idle','port','top','autostart']) {
      const el=$(key);
      if (key==='port' && portDirty && canEdit) continue;
      if (el.type==='checkbox') {
        if (el.checked!==settings[key]) el.checked=settings[key];
      } else if (el.value!==String(settings[key])) el.value=settings[key];
    }
  }
}
async function act(name,data) {
  if (pending.has(name)) return;
  pending.add(name);
  controls();
  try {
    const result=await window.muse.action(name,data);
    if (!result.ok) { notify(result.message || '操作未完成，请查看事件日志。',true); return; }
    if (name==='save') {
      Object.assign(state.settings,data);
      if ('port' in data) portDirty=false;
      settingsInfo();
    }
    if (!['min','maximize','hide','quit'].includes(name)) {
      const fallback={save:'设置已保存',test:'连接成功',copy:'已复制 API 地址',export:'日志已导出'};
      if (result.message || fallback[name]) notify(result.message || fallback[name]);
    }
  } catch (err) { notify(err.message || '面板连接失败，请重试。',true); }
  finally { pending.delete(name); controls(); }
}
const dialog=document.querySelector('dialog');
function ask(name) {
  const force=name==='force';
  confirmation={name,pid:state?.pid};
  text('confirmTitle',force?'强制停止模型？':'退出 MUSE？');
  text('warning',force?'模型正在处理请求。强制停止会中断当前推理，未完成的结果将丢失。':'如需保留后台面板，请取消并点击右上角的关闭按钮。');
  text('confirm',force?'强制停止':'完全退出');
  dialog.showModal();
}
$('cancel').onclick=()=>dialog.close();
$('confirm').onclick=()=>{
  const {name,pid}=confirmation;
  dialog.close();
  if (name==='force' && (state.status!=='busy' || state.pid!==pid)) return;
  act(name);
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
for (const key of ['profile','idle','top','autostart']) {
  $(key).onchange=event=>{
    const el=event.target;
    if (el.disabled || (key==='profile' && !editable())) return;
    act('save',{[key]:key==='idle'?Number(el.value):key==='profile'?el.value:el.checked});
  };
}
$('port').oninput=()=>{ portDirty=true; $('savePort').disabled=false; };
$('port').onkeydown=e=>{ if(e.key==='Escape'){ portDirty=false; controls(); } };
$('portForm').onsubmit=e=>{
  e.preventDefault();
  if (editable() && !$('savePort').disabled) act('save',{port:$('port').valueAsNumber});
};
for (const button of all('nav button')) button.onclick=()=>{
  $(page).hidden=true;
  document.querySelector('nav [aria-current]').removeAttribute('aria-current');
  page=button.getAttribute('aria-controls');
  button.setAttribute('aria-current','page');
  $(page).hidden=false;
  if (page==='monitor') updateLogs();
  scheduleCharts();
};
function settingsInfo() {
  text('url',`http://127.0.0.1:${state.settings.port}/v1`);
  text('currentProfile',profiles[state.settings.profile]);
}
function updateLogs() {
  if (!state) return;
  const el=$('logs'), next=state.logs.join('\n') || '暂无事件记录';
  if (el.textContent===next) return;
  const follow=el.scrollHeight-el.clientHeight-el.scrollTop<8;
  el.textContent=next;
  if (follow) el.scrollTop=el.scrollHeight;
}
function render(snapshot) {
  state={...snapshot,settings:{...snapshot.settings}};
  const {gpu,ram,status,requests,detail,pid,version,idleLeft,release}=state;
  if (!editable()) portDirty=false;
  if (dialog.open && confirmation.name==='force' && (status!=='busy' || confirmation.pid!==pid)) dialog.close();
  document.body.dataset.status=status;
  const name=gpu?.name || '未检测到显卡';
  truncate('gpuName',name);
  truncate('cardName',gpu?name.replace(/^(?:NVIDIA\s+)?(?:GeForce\s+)?/i,''):'显卡');
  $('cardName').title=name;
  text('device',name);
  const total=gpu?.total;
  text('memory',finite(gpu?.used) && total>0?`${gb(gpu.used)} / ${+gb(total)} GB`:'—');
  text('available',finite(gpu?.used) && total>0?`${gb(Math.max(0,total-gpu.used))} GB`:'—');
  text('value',reading('used',gpu?.used));
  text('status',phases[status]);
  text('phase',({ready:'已就绪（已加载）',off:'未启动（未加载）',external:'外部服务（只读）',error:'启动异常',busy:'推理中（已加载）'})[status] || phases[status]);
  $('phase').title=detail;
  text('requests',requests);
  let note=detail;
  if (status==='ready' && finite(idleLeft) && state.settings.idle) {
    const left=Math.max(0,Math.ceil(idleLeft));
    note=`${Math.floor(left/60)}:${String(left%60).padStart(2,'0')} 后卸载`;
  } else if (status==='off' && finite(release)) note=`显存净下降 ${Math.round(release)} MiB`;
  truncate('note',note);
  text('detail',detail);
  text('pid',pid);
  text('version',version);
  for (const key of ['free','commit']) text(key,reading('used',ram?.[key]));
  for (const key in metrics) text(key,reading(key,gpu?.[key]));
  settingsInfo();
  controls();
  if (page==='monitor') updateLogs();
  scheduleCharts();
}

// 按采样时间定位；没有采样的时间段不填充，不生成模拟曲线。
function chart(canvas,key,history,now,large=false) {
  const w=canvas.clientWidth,h=canvas.clientHeight,ratio=window.devicePixelRatio || 1;
  if (!w || !h) return;
  const ctx=canvas.getContext('2d');
  if (canvas.width!==Math.round(w*ratio)) canvas.width=Math.round(w*ratio);
  if (canvas.height!==Math.round(h*ratio)) canvas.height=Math.round(h*ratio);
  ctx.setTransform(ratio,0,0,ratio,0,0);
  ctx.clearRect(0,0,w,h);
  ctx.lineWidth=1;
  const points=history.filter(p=>finite(p[key]));
  const max=Math.max(0,...points.map(p=>p[key]));
  const upper=key==='used'?Math.ceil((state.gpu?.total || max || 1024)/1024):key==='power'?Math.max(50,Math.ceil(max/50)*50):Math.max(100,max);
  const font=large?Math.min(17,Math.max(13,innerWidth*.013)):12;
  const rows=large?Math.max(1,Math.ceil(upper/Math.ceil(upper/Math.max(1,Math.floor((h-36)/(font+4)))))):2;
  const cols=large?12:4;
  const label=n=>large?n.toFixed(1):String(+n.toFixed(1));
  ctx.font=`${font}px "Segoe UI", "Microsoft YaHei UI", sans-serif`;
  const x0=Math.ceil(ctx.measureText(label(upper)).width)+(large?13:7),x1=w-(large?12:6);
  const y0=Math.ceil(font*.6),y1=h-Math.ceil(font*1.85);
  const x=f=>Math.round(x0+(x1-x0)*f)+.5, y=f=>Math.round(y1-(y1-y0)*f)+.5;
  ctx.beginPath();
  ctx.fillStyle='#d8e7e8'; ctx.textAlign='right'; ctx.textBaseline='middle';
  for (let i=0;i<=rows;i++) {
    const pos=y(i/rows);
    ctx.moveTo(x(0),pos); ctx.lineTo(x(1),pos);
    ctx.fillText(label(upper*i/rows),x0-(large?11:5),pos);
  }
  ctx.textAlign='center'; ctx.textBaseline='bottom';
  for (let i=0;i<=cols;i++) {
    const pos=x(i/cols);
    ctx.moveTo(pos,y(1)); ctx.lineTo(pos,y(0));
    ctx.fillText(`${60-i*60/cols}${large?' s':''}`,pos,h);
  }
  ctx.strokeStyle='#325e5e'; ctx.stroke();
  ctx.beginPath(); ctx.moveTo(x(0),y(1)); ctx.lineTo(x(0),y(0)); ctx.lineTo(x(1),y(0));
  if (large) {
    for(let i=0;i<=cols;i++){ ctx.moveTo(x(i/cols),y(0)); ctx.lineTo(x(i/cols),y(0)+5); }
    for(let i=0;i<=rows;i++){ ctx.moveTo(x(0)-5,y(i/rows)); ctx.lineTo(x(0),y(i/rows)); }
  }
  ctx.strokeStyle='#a1babb'; ctx.stroke();
  if (!points.length) {
    ctx.textBaseline='middle'; ctx.fillStyle='#a0bcbc'; ctx.fillText('等待采样',x(.5),y(.5)); return;
  }
  const fill=ctx.createLinearGradient(0,y(1),0,y(0));
  fill.addColorStop(0,'rgba(48,229,178,.55)'); fill.addColorStop(1,'rgba(10,173,145,.04)');
  ctx.fillStyle=fill; ctx.strokeStyle='#79f2cd'; ctx.lineWidth=large?2.6:1.8; ctx.lineJoin='round';
  let first, last, previous;
  function finish() {
    if (first===last) {
      ctx.save(); ctx.fillStyle=ctx.strokeStyle; ctx.beginPath(); ctx.arc(last.x,last.y,2.5,0,2*Math.PI); ctx.fill(); ctx.restore();
    } else {
      ctx.stroke(); ctx.lineTo(last.x,y(0)); ctx.lineTo(first.x,y(0)); ctx.closePath(); ctx.fill();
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
  finish();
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

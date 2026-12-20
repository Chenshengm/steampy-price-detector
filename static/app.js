'use strict';
const $ = id => document.getElementById(id);
let state=null,hours=1,points=[],plot={};
const money=c=>c==null?'—':'¥'+(c/100).toFixed(2);
const stamp=ts=>new Date(ts*1000).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false});
function render(){
  if(!state)return;
  if(state.desktop){
    $('edit').hidden=$('quit').hidden=false;
    $('mail-status').nextElementSibling.textContent='在顶部「监测设置」中开启 QQ 邮箱提醒。退出程序后需要重新配置邮箱。';
    document.querySelector('footer').textContent='关闭标签页后程序继续运行。再次双击可打开仪表盘，点击「退出程序」停止运行。';
  }
  const picker=$('game');
  if(!picker.options.length){
    for(const [key,title] of Object.entries(state.games)) picker.add(new Option(title,key));
  }
  picker.value=state.game_id;
  $('title').textContent=state.title;
  $('frequency').textContent='每 '+state.interval+' 秒采样 · '+state.game_id;
  $('product').href='https://steampy.com/cdkDetail?name=cn&gameId='+state.game_id;
  $('export').href='/api/export?game='+state.game_id;
  $('export').download='steampy-'+state.game_id+'.csv';
  $('legend').textContent=state.thresholds.length?'虚线为提醒价 '+state.thresholds.map(money).join(' / '):'有库存挂单最低单价';
  const samples=state.samples,valid=samples.filter(s=>s.cents!==null),last=valid[valid.length-1];
  $('current').textContent=money(last ? last.cents : null);
  $('last').textContent=last?'采样于 '+stamp(last.ts):'尚无真实价格数据';
  $('low').textContent=valid.length?money(Math.min(...valid.map(s=>s.cents))):'—';
  $('high').textContent=valid.length?money(Math.max(...valid.map(s=>s.cents))):'—';
  $('count').textContent=valid.length+' 条有效采样';
  $('status').textContent=state.status;
  $('mail-status').textContent=state.mail_status||'邮件未配置';
  $('start').textContent=state.enabled?'更新全部登录状态':'全部开始';
  
  $('token').placeholder=state.configured?'已配置 · 留空继续使用当前令牌':'在本机粘贴登录令牌';
  draw();tick();
}
function tick(){
  $('clock').textContent=stamp(Date.now()/1000)+' CST';
  $('next').textContent=(state && state.busy)?'查询中':(state && state.enabled)&&state.next_at?Math.max(0,Math.ceil(state.next_at-Date.now()/1000))+' 秒':'—';
}
function draw(){
  const canvas=$('chart'),rect=canvas.getBoundingClientRect(),dpr=devicePixelRatio||1;
  canvas.width=rect.width*dpr;canvas.height=rect.height*dpr;
  const ctx=canvas.getContext('2d');ctx.scale(dpr,dpr);
  const W=rect.width,H=rect.height,L=55,R=20,T=20,B=32;
  const samples=(state && state.samples)||[],valid=samples.filter(s=>s.cents!==null);
  $('empty').hidden=valid.length>0;
  const levels=state?state.thresholds:[];
  let min=Infinity,max=-Infinity;
  for(const c of levels.concat(valid.map(s=>s.cents))){min=Math.min(min,c);max=Math.max(max,c);}
  if(!isFinite(min)){min=0;max=100;}
  const pad=Math.max(100,(max-min)*.18);min=Math.max(0,min-pad);max+=pad;
  const end=Date.now()/1000,start=end-hours*3600;
  const x=t=>L+(t-start)/(end-start)*(W-L-R),y=c=>T+(max-c)/(max-min)*(H-T-B);
  ctx.font='11px system-ui';ctx.lineWidth=1;
  for(let i=0;i<5;i++){const value=min+(max-min)*i/4,yy=y(value);ctx.strokeStyle='#2b363b';ctx.beginPath();ctx.moveTo(L,yy);ctx.lineTo(W-R,yy);ctx.stroke();ctx.fillStyle='#94a7ad';ctx.fillText((value/100).toFixed(1),4,yy+4);}
  ctx.setLineDash([5,5]);ctx.strokeStyle='#8a996b';for(const level of levels){ctx.beginPath();ctx.moveTo(L,y(level));ctx.lineTo(W-R,y(level));ctx.stroke();}ctx.setLineDash([]);
  ctx.fillStyle='#94a7ad';ctx.textAlign='center';
  for(let i=0;i<5;i++){let t=start+(end-start)*i/4;ctx.fillText(new Date(t*1000).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',...(hours>24?{month:'2-digit',day:'2-digit'}:{hour:'2-digit',minute:'2-digit'}),hour12:false}),x(t),H-8);}
  ctx.textAlign='left';ctx.strokeStyle='#b6f17e';ctx.lineWidth=2;ctx.beginPath();
  let previous=null;points=[];
  for(const s of samples){if(s.cents===null){previous=null;continue;}const px=x(s.ts),py=y(s.cents);if(!previous||s.ts-previous.ts>state.interval*2.25)ctx.moveTo(px,py);else ctx.lineTo(px,py);points.push({x:px,y:py,s});previous=s;}
  ctx.stroke();ctx.fillStyle='#b6f17e';
  if(points.length<120)for(const p of points){ctx.beginPath();ctx.arc(p.x,p.y,2.5,0,Math.PI*2);ctx.fill();}
  plot={L,R,W};
}
let requestId=0;
$('game').addEventListener('change',()=>{$('tooltip').hidden=true;refresh();});
async function refresh(){const id=++requestId;try{const response=await fetch('/api/state?hours='+hours+'&game='+$('game').value);if(!response.ok)throw Error();const data=await response.json();if(id!==requestId)return;state=data;render();}catch{if(id!==requestId)return;$('status').textContent='本机服务连接中断';$('next').textContent='离线';state=null;}}
$('config').addEventListener('submit',async event=>{event.preventDefault();await control('start');});
$('pause').addEventListener('click',()=>control('pause'));
async function control(action){
  if(!state){$('message').textContent='无法连接本机服务';return;}
  try{const response=await fetch('/api/control',{method:'POST',headers:{'Content-Type':'application/json','X-CSRF':state.csrf},body:JSON.stringify({action,token:action==='start'?$('token').value.trim():''})});const result=await response.json();if(!response.ok)throw Error(result.error);$('token').value='';$('message').textContent=action==='start'?'已开始采集；请稍候查看首次查询结果。':'已暂停，历史数据仍保留。';await refresh();}catch(error){$('message').textContent=error.message;}
}
document.querySelectorAll('[data-hours]').forEach(button=>button.addEventListener('click',()=>{hours=Number(button.dataset.hours);document.querySelectorAll('[data-hours]').forEach(b=>b.classList.toggle('selected',b===button));refresh();}));
$('chart').addEventListener('mousemove',event=>{if(!points.length)return;const x=event.offsetX;const p=points.reduce((a,b)=>Math.abs(b.x-x)<Math.abs(a.x-x)?b:a);$('tooltip').hidden=false;$('tooltip').textContent=stamp(p.s.ts)+' · '+money(p.s.cents);});
$('chart').addEventListener('mouseleave',()=>{$('tooltip').hidden=true;});
window.addEventListener('resize',draw);
const refreshTimer=setInterval(refresh,5000),clockTimer=setInterval(tick,1000);
$('quit').onclick=async()=>{
  if(!state || !confirm('退出后将停止全部采集，确定退出？'))return;
  const response=await fetch('/api/quit',{method:'POST',headers:{'X-CSRF':state.csrf}});
  if(response.ok){
    clearInterval(refreshTimer);clearInterval(clockTimer);++requestId;
    document.querySelector('main').textContent='程序已退出，可以关闭此页面。';
  }
};
refresh();

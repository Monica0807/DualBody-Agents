'use strict';
const $ = id => document.getElementById(id);
const actors = {codex:'Codex', claude:'Claude', remote:'SSH worker', system:'Coordinator'};
const colors = {codex:'#61d6ff', claude:'#ffa875', remote:'#bbccff', system:'#b8c7dd'};
const modes = {duo:'Peer review', solo:'Solo', parallel:'Parallel', debate:'Debate'};
const statuses = {running:'Running', done:'Complete', review:'Needs review', revise:'Revise', error:'Error'};
let tasks=[], selected='', index=-1, follow=true, pin=false, playing=false, replay=false, connected=false;
let now=0, timer, menuKey='', eventKey='', phaseActors=[], focusActor='', priorActor='';
let snapshot={}, demo=false, headerKey='';
const task = () => tasks.find(t=>t.id===selected);
const steps = () => task()?.events || [];
const pad = n=>String(n).padStart(2,'0');
function clock(d){
  const t = new Date(d);
  return !d||isNaN(t)?'—':[t.getHours(),t.getMinutes(),t.getSeconds()].map(pad).join(':');
}
function duration(a,b){
  if(!a||!b) return '—';
  const n=Math.max(0,Math.floor((Date.parse(b)-Date.parse(a))/1000));
  if(!Number.isFinite(n)) return '—';
  if(n===0) return '<1s';
  return (n>=3600?pad(Math.floor(n/3600))+':':'')+pad(Math.floor(n/60)%60)+':'+pad(n%60);
}
function el(tag,cls,text){
  const node=document.createElement(tag);
  node.className=cls;
  if(text!=null)node.textContent=text;
  return node;
}
function set(id,text){
  if($(id).textContent!==text)$(id).textContent=text;
}
function endReplay(){
  clearTimeout(timer);
  replay=playing=false;
}
function selectTask(id,manual){
  endReplay();selected=id;follow=true;index=-1;pin=manual;
  eventKey='';$('events').scrollTop=0;
}
// A task-specific link is a local view of an existing record. It cannot submit a job.
function openRecord(){
  const match=/^#(D-[A-F0-9]{6})(\/replay)?$/.exec(location.hash);
  const item=match&&tasks.find(t=>t.id===match[1]);
  if(!item)return false;
  selectTask(item.id,true);
  if(match[2]&&item.status!=='running'&&item.events?.length)play();
  else render();
  return true;
}
addEventListener('hashchange',()=>{
  if(!openRecord()&&tasks.length){selectTask(tasks[0].id,false);render();}
});
function selectFromList(id){
  const manual=id!==tasks[0]?.id;
  history.replaceState(null,'',location.pathname+(manual?'#'+id:''));
  selectTask(id,manual);render();
}
function choose(i){
  if(i<0||i>=steps().length)return;
  clearTimeout(timer);playing=false;follow=false;index=i;
  render();
}
function play(){
  if(!steps().length)return;
  if(playing){
    playing=false;clearTimeout(timer);render();return;
  }
  if(!replay||index===steps().length-1)index=0;
  replay=playing=true;follow=false;
  const tick=()=>{
    if(!playing)return;
    if(index>=steps().length-1){endReplay();render();return;}
    index++;render();timer=setTimeout(tick,5200);
  };
  render();timer=setTimeout(tick,5200);
}
$('tasks').onchange=e=>selectFromList(e.target.value);
$('prev').onclick=()=>choose(index-1);
$('next').onclick=()=>choose(index+1);
$('follow').onclick=()=>selectFromList(tasks[0]?.id||'');
$('replay').onclick=play;
function verdict(e){
  if(!e?.verdict)return '';
  return demo?'Demo '+e.verdict:e.verdict;
}
function drawLog(list){
  const key=JSON.stringify([demo,list.map(e=>[e.actor,e.label,e.started,e.finished,e.status,e.verdict])]);
  if(key!==eventKey){
    const oldFocus=document.activeElement?.dataset?.step;
    eventKey=key;
    const log=$('events');
    log.replaceChildren();
    if(!list.length)log.append(el('div','empty','Handoffs will appear here when a task starts.'));
    list.forEach((e,i)=>{
      const shared=e.label==='Independent analysis';
      const b=el('button','event '+e.actor+(e.status==='running'?' live':'')+(shared?' fork':''));
      if(shared&&list[i+1]?.label===e.label)b.classList.add('sibling');
      b.dataset.step=String(i);
      b.title=e.label;
      b.onclick=()=>{choose(i);if(!mobileView&&matchMedia('(max-width:880px)').matches)$('detail').scrollIntoView({block:'nearest'})};
      const center=el('div','');
      center.append(el('span','actor',actors[e.actor]||'Coordinator'),el('span','when',clock(e.started)),el('b','',e.label));
      const tag=el('div','tag '+e.status);
      tag.append(el('span','',verdict(e)||statuses[e.status]||e.status),el('small',''));
      b.append(el('div','step',shared?'∥':pad(i+1)),center,tag);
      log.append(b);
    });
    if(oldFocus!=null)log.children[oldFocus]?.focus({preventScroll:true});
  }
  const log=$('events');
  list.forEach((e,i)=>{
    const b=log.children[i];
    const changed=b.getAttribute('aria-pressed')!==String(index===i);
    b.setAttribute('aria-pressed',String(index===i));
    b.querySelector('small').textContent=duration(e.started,e.finished||(e.status==='running'?now:null));
    if(index===i&&changed){
      const lo=log.getBoundingClientRect(), rect=b.getBoundingClientRect();
      if(rect.bottom>lo.bottom)log.scrollTop+=rect.bottom-lo.bottom+8;
      else if(rect.top<lo.top)log.scrollTop-=lo.top-rect.top+8;
    }
  });
}
function render(){
  const t=task(), list=steps(), running=t?.status==='running';
  demo=snapshot.demo===true||t?.demo===true;
  drawHeader(snapshot);
  if(follow||index>=list.length)index=list.length-1;
  const e=list[index];
  drawTaskModels(t);
  set('title',t?.title||'Waiting for a task');
  set('mode',modes[t?.mode]||'Peer review');
  set('taskid',t?.id||'');
  $('tasks').value=selected||'Task history';
  $('tasks').disabled=!tasks.length;
  set('status',replay?(playing?'Replaying':'Paused'):(statuses[t?.status]||'Idle'));
  $('status').className='pill '+(replay?'running':t?.status||'');
  set('elapsed',duration(t?.started,t?.finished||(running?now:null)));
  set('count',list.length?pad(index+1)+' / '+pad(list.length):'00');
  $('replay').disabled=running||!list.length;
  set('replay',playing?'Ⅱ Pause':replay?'▶ Resume':'▶ Replay');
  $('prev').disabled=index<=0;
  $('next').disabled=index>=list.length-1;
  $('follow').hidden=(!pin&&(follow||!running)&&!replay);
  set('follow',pin?'Latest task':replay?'Exit replay':'Follow live');
  drawLog(list);
  const active=list.filter(v=>v.status==='running');
  const live=running&&!replay&&connected;
  phaseActors=live?active.map(v=>v.actor):[];
  focusActor=e?.actor||'';
  const relevant=live&&active.length?active[0]:e;
  let prev=list.indexOf(relevant)-1;
  const independent=relevant?.label==='Independent analysis';
  const joining=relevant?.label==='Compare independent answers';
  if(independent)while(prev>=0&&list[prev].label==='Independent analysis')prev--;
  priorActor=joining?'':list[prev]?.actor||'';
  if(phaseActors.length>1&&!independent) priorActor='';
  for(const a of ['codex','claude','remote'])$(a).classList.toggle('lit',phaseActors.includes(a)||a===focusActor);
  const route=joining?'Both drafts → ':independent?((actors[priorActor]||'Coordinator')+' → '):
    priorActor&&priorActor!==focusActor?(actors[priorActor]+' → '):'';
  const prefix=independent?'Parallel':'Running';
  set('phase',live&&active.length?prefix+' · '+active.map(v=>actors[v.actor]).join(' + '):e?((replay?'Replay':'Stage')+' · '+route+actors[focusActor]):'Waiting for a task');
  set('hint',replay?'Replay advances every five seconds.':mobileView?'Read only. Select a stage to check its duration.':demo?'Choose a stage or replay the full example.':running?'Select a stage to inspect live progress.':t?'Shared notes saved · '+(t.saved??0):'Select a stage to see its output.');
  $('dot').className='dot '+(e?.actor||'system');
  set('heading',e?(actors[e.actor]+' · '+e.label):'Stage output');
  $('verdict').hidden=!e?.verdict;
  $('verdict').className=e?.verdict==='PASS'?'pass':'revise';
  set('verdict',verdict(e));
  const meta=e?[clock(e.started)+' – '+(e.finished?clock(e.finished):statuses[e.status]||'—'),
    duration(e.started,e.finished||(e.status==='running'?now:null)),demo?'Simulated':e.model,
    e.references?.length?'Shared notes from '+e.references.join(', '):'']:[];
  set('meta',meta.filter(Boolean).join(' · '));
  renderBody(e);
}
const windowNames={'5h':'5 hours','7d':'Weekly','7d_fable':'Fable weekly','7d_opus':'Opus weekly','7d_sonnet':'Sonnet weekly','7d_cowork':'Cowork weekly','7d_oauth_apps':'Apps weekly'};
const quotaModels={};
function modelName(id){
  if(id.startsWith('gpt-'))return 'GPT‑'+id.slice(4).replace(/-([a-z])/g,(_,ch)=>' '+ch.toUpperCase());
  const match=/^claude-(opus|sonnet|haiku|fable)-(\d+)-(\d{1,2})(?:-\d{8})?$/.exec(id);
  return match?match[1][0].toUpperCase()+match[1].slice(1)+' '+match[2]+'.'+match[3]:id;
}
function drawTaskModels(t){
  for(const [actor,node] of Object.entries(quotaModels)){
    const id=t?.models?.[actor];
    const visible=typeof id==='string'&&id.length>0;
    const text=visible?modelName(id):'';
    if(node.textContent!==text)node.textContent=text;
    node.hidden=!visible;
    node.title=visible?id:'';
  }
}
function quotaTime(date){
  const d=new Date(date), current=new Date(now);
  if(!date||isNaN(d))return '';
  const day=d.toDateString()===current.toDateString()?'':d.toLocaleDateString('en',{month:'short',day:'numeric'})+' ';
  return day+pad(d.getHours())+':'+pad(d.getMinutes());
}
function quotaValue(used){
  if(used>0&&used<.05)return '>99.9%';
  if(used<100&&used>99.95)return '<0.1%';
  return (Math.round((100-used)*10)/10)+'%';
}
function quotaMeter(w){
  const label=windowNames[w.key]||w.label||w.key||'Current window';
  const reset=Number.isFinite(w.reset_at)&&w.reset_at>0?w.reset_at*1000:0;
  const expired=reset>0&&reset<=Date.parse(now);
  const hasValue=Number.isFinite(w.used_percent)&&w.used_percent>=0&&w.used_percent<=100&&!expired;
  const value=hasValue?quotaValue(w.used_percent):'—';
  const meter=el('div','quota-meter');
  const display=el('div','quota-value');
  display.append(el('span','',label),el('b',hasValue&&w.used_percent>=90?'low':'',value));
  const bar=el('progress',hasValue?'':'unknown');
  bar.max=100;bar.value=hasValue?100-w.used_percent:0;
  bar.setAttribute('aria-label',label+' limit remaining');
  if(!hasValue)bar.setAttribute('aria-hidden','true');
  const resetText=quotaTime(reset)||w.reset_label;
  const note=expired?'Awaiting new limits':resetText?'Resets '+resetText:'Reset time unavailable';
  meter.append(display,bar,el('small','',note));
  return meter;
}
function quotaCard(actor,q){
  const card=el('div','quota-card '+actor);
  const status=q?.status||'unavailable';
  const windows=Array.isArray(q?.windows)?q.windows.filter(Boolean):[];
  const old=status==='stale';
  const who=el('div','quota-who');
  const at=quotaTime(q?.checked_at);
  who.title=[q?.source,q?.checked_at&&new Date(q.checked_at).toLocaleString('en')].filter(Boolean).join(' · ');
  const since=old?'Cached '+at:status==='loading'?'Checking…':at&&status==='ok'?'As of '+at:'';
  quotaModels[actor]=el('span','quota-model');
  quotaModels[actor].hidden=true;
  who.append(el('b','',actors[actor]),quotaModels[actor],el('small',old?'cached':'',since));
  const meters=el('div','quota-meters');
  if(windows.length&&['ok','stale','loading'].includes(status)){
    for(const w of windows)meters.append(quotaMeter(w));
  }else{
    meters.append(el('span','quota-none',status==='loading'?'Checking limits…':'Limit unavailable'));
  }
  card.append(who,meters);
  return card;
}
let quotaKey='',mobileView=false;
function drawQuotas(data){
  mobileView=data.mobile===true;
  $('phone').hidden=mobileView||demo||data.can_pair===false;
  $('refreshQuota').hidden=mobileView||demo||data.can_refresh!==true;
  $('allowance').hidden=demo;
  $('demo').hidden=!demo;
  if(demo)return;
  // The account window is independent of the selected task and its replay clock.
  const key=JSON.stringify([data.quotas,Math.floor(Date.parse(now)/60000)]);
  if(key===quotaKey)return;
  quotaKey=key;
  $('quotas').replaceChildren(...['codex','claude'].map(k=>quotaCard(k,data.quotas?.[k])));
}
$('refreshQuota').onclick=async()=>{
  const b=$('refreshQuota');
  if(b.hidden||b.disabled)return;
  b.disabled=true;b.textContent='Refreshing…';
  let cooldown=30;
  try{
    const r=await fetch('/api/refresh',{method:'POST',headers:{'X-DualBody-Refresh':'1'},
      signal:AbortSignal.timeout(8000),referrerPolicy:'same-origin',redirect:'error'});
    if(r.status===429){
      cooldown=Math.min(300,Math.max(1,Number(r.headers.get('Retry-After'))||30));
      b.textContent='Try later';
    }else if(r.status===202)b.textContent='Requested';
    else throw Error();
  }catch{
    b.textContent='Retry';cooldown=5;
  }
  setTimeout(()=>{b.disabled=false;b.textContent='Refresh'},cooldown*1000);
};
function drawHeader(data){
  drawQuotas(data);
  const health=data.health||{},mem=data.memory||{};
  if(connected){
    set('sync',demo?'Demo':'Live '+clock(now));
    $('sync').className=demo?'sync example':'sync ok';
  }
  const key=JSON.stringify([demo,mobileView,health,mem]);
  if(key===headerKey)return;
  headerKey=key;
  set('workerRole',demo?'Simulation':'Optional compute');
  if(demo){
    $('health').title='This example runs without external connections';
    $('health').replaceChildren(...['Codex plans','Claude reviews','SSH worker computes'].map(s=>el('span','',s)));
    set('memory','Sample workflow · private memory stays local');
    set('check','Offline demo · simulated responses');
    return;
  }
  $('health').title='Most recent connection checks';
  set('memory',mobileView?'Read only. Open task details on the host.':'Shared memory · '+(mem.topics??'—')+' topics · '+(mem.entries??'—')+' entries');
  set('check',health.checked_at?'Last full check '+clock(health.checked_at):'No full check yet');
  $('health').replaceChildren(...['codex','claude','remote'].map(a=>{
    const val=health[a],txt=val===true?(a==='remote'?'connected':'signed in'):val===false?'unavailable':'unchecked';
    return el('span',val===true?'ok':val===false?'bad':'',actors[a]+' '+txt);
  }));
}
function apply(data){
  snapshot=data;
  connected=true;now=data.now;
  tasks=data.tasks||[];
  const key=JSON.stringify(tasks.map(t=>[t.id,t.title,t.status]));
  if(key!==menuKey){
    menuKey=key;
    const opts=tasks.map(t=>new Option(t.id+' · '+t.title,t.id));
    $('tasks').replaceChildren(...(opts.length?opts:[new Option('Task history','')]));
  }
  if(!selected&&openRecord())return;
  if(!task()||(!pin&&tasks[0]?.id!==selected))selectTask(tasks[0]?.id||'',false);
  render();
}
async function poll(){
  const controller=new AbortController();
  const cancel=setTimeout(()=>controller.abort(),5500);
  try{
    const response=await fetch('/api/state',{cache:'no-store',signal:controller.signal});
    if(mobileView&&(response.status===401||response.status===403)){
      location.replace('/');
      return;
    }
    if(!response.ok)throw Error();
    apply(await response.json());
  }catch{
    connected=false;phaseActors=[];
    set('sync','Reconnecting');$('sync').className='sync bad';
    set('phase','Last known state');
  }finally{clearTimeout(cancel);setTimeout(poll,1500)}
}
poll();

// Orbital map: fixed role anchors, subdued ambient arcs, active trajectories only.
const sky=$('sky'),c=sky.getContext('2d'),reduce=matchMedia('(prefers-reduced-motion: reduce)');
let w=0,h=0,last=0;
function resize(){
  const r=sky.getBoundingClientRect(),d=Math.min(2,devicePixelRatio||1);
  w=r.width;h=r.height;sky.width=w*d;sky.height=h*d;c.setTransform(d,0,0,d,0,0);
}
new ResizeObserver(resize).observe(sky);
resize();
const dust=Array.from({length:135},(_,i)=>[(i*71.351)%1,(i*i*17.626)%1,.35+(i*8.727)%1]);
function circle(x,y,r,fill){
  c.beginPath();c.arc(x,y,r,0,Math.PI*2);c.fillStyle=fill;c.fill();
}
function scene(ms){
  requestAnimationFrame(scene);
  if(!w||!h||document.hidden||ms-last<(reduce.matches?300:32))return;
  last=ms;const t=reduce.matches?1:ms/1000;
  c.clearRect(0,0,w,h);
  for(const [u,v,r] of dust){
    c.globalAlpha=.28+.17*Math.sin(2*t+u*21);circle(u*w,v*h,r,'#b0d5ff');
  }
  c.globalAlpha=1;
  const pts={codex:[.23*w,.36*h],claude:[.77*w,.36*h],remote:[.5*w,.735*h]};
  const m=Math.min(h,w*.55);
  const cx=w/2,cy=h*.36;
  for(const dir of [-1,1]){
    const tint=dir===1?colors.codex:colors.claude;
    for(const [rx,ry,width] of [[.422,.231,1],[.454,.27,.55],[.487,.302,.38]]){
      c.beginPath();c.ellipse(cx,cy,w*rx,m*ry,dir*.15*m*2/w,0,Math.PI*2);
      c.lineWidth=width;c.strokeStyle=tint+'42';c.stroke();
    }
  }
  for(const a of ['codex','claude']){
    const [x,y]=pts[a], [px,py]=pts.remote;
    c.beginPath();c.moveTo(x,y);c.quadraticCurveTo((x+px)/2,y,px,py);
    c.setLineDash([3,6]);c.strokeStyle=colors[a]+'54';c.lineWidth=1;c.stroke();c.setLineDash([]);
  }
  const arrows=replay?[focusActor]:phaseActors;
  for(const target of arrows){
    const from=pts[priorActor],to=pts[target];
    if(!from||!to||priorActor===target)continue;
    const [x,y]=from,[xx,yy]=to;
    const ink=colors[target],middle=(x+xx)/2,top=Math.min(y,yy)-(y===yy?m*.28:0);
    c.beginPath();c.moveTo(x,y);c.quadraticCurveTo(middle,top,xx,yy);
    c.strokeStyle=ink+'7a';c.lineWidth=1.2;c.stroke();
    for(let j=0;j<23;j++){
      const u=(t*.39+1-j*.007)%1,v=1-u;
      c.globalAlpha=(23-j)/23;
      circle(v*v*x+2*u*v*middle+u*u*xx,v*v*y+2*u*v*top+u*u*yy,j===0?3:1.55,ink);
    }
    c.globalAlpha=1;
  }
  for(const [key,[x,y]] of Object.entries(pts)){
    const ink=colors[key],small=key==='remote';
    const lit=phaseActors.includes(key)||(replay&&focusActor===key);
    const radius=small?m*.043:Math.min(34,m*.102);
    const size=radius*(lit?3.5+.25*Math.sin(t*3):2.65);
    const halo=c.createRadialGradient(x,y,0,x,y,size);
    halo.addColorStop(0,ink+(lit?'de':'8c'));halo.addColorStop(.48,ink+(lit?'56':'2e'));halo.addColorStop(1,ink+'00');
    circle(x,y,size,halo);
    const globe=c.createRadialGradient(x-radius*.36,y-radius*.43,0,x,y,radius);
    globe.addColorStop(0,'#ffffff');globe.addColorStop(.27,ink);
    globe.addColorStop(.86,key==='codex'?'#1676b4':small?'#6778ab':'#ca5220');
    globe.addColorStop(1,ink);circle(x,y,radius,globe);
    for(let j=0;j<2;j++){
      const r=radius*(1.35+j*.22);
      c.beginPath();c.arc(x,y,r,0,Math.PI*2);c.strokeStyle=ink+(lit?'8d':'40');c.lineWidth=.85;c.stroke();
      const theta=(key==='claude'?-1:1)*t*(lit?1.7:.22)+j*2.6;
      if(!small&&j===0)circle(x+r*Math.cos(theta),y+r*Math.sin(theta),lit?3:2,ink);
    }
  }
}
requestAnimationFrame(scene);

let detailKey='';
function renderBody(e){
  if(mobileView){
    detailKey='';
    set('body',e?'This phone shows timing and status only. Open the dashboard on the host to view task content.':'Stage progress will appear here when a task starts.');
    return;
  }
  const key=JSON.stringify([selected,index,e?.text,e?.status,e?.actor]);
  if(key===detailKey)return;
  detailKey=key;
  const parent=$('body');
  parent.replaceChildren();
  if(!e?.text){
    parent.textContent=!e?'Select a stage in the timeline to inspect its output.':e.status==='running'?'Working… Output will appear when this stage finishes.':'No output was shared for this stage.';
    return;
  }
  const text=String(e.text);
  if(e.actor==='remote'&&queueStudy(parent,text))return;
  markdown(parent,text);
}
function queueStudy(parent,text){
  let data;
  try{data=JSON.parse(text)}catch{return false}
  const configs=[['fifo12','FIFO · 12 GiB'],['lpt12','Longest first · 12 GiB'],['lpt15','Longest first · 15 GiB']];
  if(!data?.synthetic||!configs.every(([k])=>['finish','peak','ram_head_block_min'].every(prop=>Number.isFinite(data[k]?.[prop]))))return false;
  const grid=el('div','stats');
  for(const [k,name] of configs){
    const d=data[k],card=el('div','stat');
    card.append(el('span','',name),el('b','',d.finish+' min'),el('small','','Peak '+d.peak+' GiB · Blocked '+d.ram_head_block_min+' min'));
    grid.append(card);
  }
  const more=el('details','');
  more.append(el('summary','','View raw simulation output (JSON)'),el('pre','',text));
  parent.append(el('p','','Total runtime for three simulated schedules'),grid,more);
  return true;
}
function inline(node,text){
  let start=0;
  for(const match of text.matchAll(/\*\*([^*\n]+?)\*\*|\x60([^\x60\n]+?)\x60/g)){
    if(start<match.index)node.append(document.createTextNode(text.slice(start,match.index)));
    node.append(el(match[1]?'strong':'code','',match[1]||match[2]));
    start=match.index+match[0].length;
  }
  if(start<text.length)node.append(document.createTextNode(text.slice(start)));
  return node;
}
function markdown(parent,text){
  const lines=text.replace(/\r\n?/g,'\n').split('\n');
  const cells=line=>line.trim().replace(/^\||\|$/g,'').split(/(?<!\\)\|/).map(v=>v.trim().replace(/\\\|/g,'|'));
  const tableStart=i=>lines[i]?.includes('|')&&lines[i+1]?.includes('|')&&cells(lines[i+1]).every(v=>/^:?-{2,}:?$/.test(v));
  const fence=/^\s*\x60{3}/, heading=/^#{1,6}\s+/, bullet=/^\s*[-*+]\s+/;
  let i=0;
  while(i<lines.length){
    const line=lines[i];
    if(!line.trim()){i++;continue}
    if(fence.test(line)){
      i++;
      const rows=[];
      while(i<lines.length&&!fence.test(lines[i]))rows.push(lines[i++]);
      parent.append(el('pre','',rows.join('\n')));i++;continue;
    }
    if(tableStart(i)){
      const box=el('div','tablebox'),table=el('table','');
      let header=true;
      do{
        const row=el('tr','');
        for(const cell of cells(lines[i]))row.append(inline(el(header?'th':'td',''),cell));
        table.append(row);
        i+=header?2:1;
        header=false;
      }while(i<lines.length&&lines[i].includes('|'));
      box.append(table);parent.append(box);continue;
    }
    if(heading.test(line)){parent.append(inline(el('h3',''),line.replace(heading,'')));i++;continue}
    if(bullet.test(line)){
      const list=el('ul','');
      while(i<lines.length&&bullet.test(lines[i]))list.append(inline(el('li',''),lines[i++].replace(bullet,'')));
      parent.append(list);continue;
    }
    const start=i++;
    while(i<lines.length&&lines[i].trim()&&!fence.test(lines[i])&&!heading.test(lines[i])&&!bullet.test(lines[i])&&!tableStart(i))i++;
    parent.append(inline(el('p',''),lines.slice(start,i).join('\n')));
  }
}

'use strict';
const pin=document.getElementById('pin'),btn=document.getElementById('confirm'),statusNode=document.getElementById('status');
async function pair(code) {
  if(btn.disabled)return;
  btn.disabled=true;
  pin.value='';
  statusNode.textContent='Pairing…';
  const controller=new AbortController();
  const cancel=setTimeout(()=>controller.abort(),8000);
  try{
    const response=await fetch('/pair',{method:'POST',headers:{'X-DualBody-Pair':'1'},
      body:code,credentials:'same-origin',cache:'no-store',referrerPolicy:'same-origin',signal:controller.signal});
    if(response.status===204){location.replace('/');return;}
    statusNode.textContent='This code is invalid, expired or already used. Generate a new code on the host.';
  }catch{statusNode.textContent='Cannot reach the host. Check Wi-Fi and pairing status.';}
  finally{clearTimeout(cancel);}
  btn.disabled=false;
}
document.getElementById('link').addEventListener('submit',e=>{e.preventDefault();pair(pin.value.trim());});
const ticket=/^#pair=([a-zA-Z0-9_-]{35,48})$/.exec(location.hash);
if(ticket){
  history.replaceState(null,'','/');
  pair(ticket[1]);
}

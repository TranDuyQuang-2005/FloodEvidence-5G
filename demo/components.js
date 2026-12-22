'use strict';
const $=id=>document.getElementById(id);
const query=(root,selector)=>root.querySelector(selector);
const all=(root,selector)=>[...root.querySelectorAll(selector)];
const names={new720:'Nguồn 01',new1080:'Nguồn 02'};
const controls={
home:'<path d="m3 10 9-7 9 7M5 9v12h5v-7h4v7h5V9"/>',
waves:'<path d="M2 11c4-5 7-5 11-3 4 2 6 2 9-2M2 17c4-5 7-5 11-3 4 2 6 2 9-2"/>',
video:'<rect x="2.5" y="5" width="13" height="14" rx="2"/><path d="m15.5 10 6-3v10l-6-3"/>',
layers:'<path d="m12 2 9 5-9 5-9-5zm-9 10 9 5 9-5m-18 5 9 5 9-5"/>',
settings:'<circle cx="12" cy="12" r="3"/><path d="M9 3h6l1 3 3 1 2 4-2 2v3l-3 3-3-1-3 1-3-2v-3l-3-2 1-4 3-1z"/>',
cpu:'<rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9 2v4m6-4v4M9 18v4m6-4v4M2 9h4m-4 6h4m12-6h4m-4 6h4"/><rect x="10" y="10" width="4" height="4" rx=".5"/>',
folder:'<path d="M3 7a2 2 0 0 1 2-2h5l2 3h7a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
alert:'<circle cx="12" cy="12" r="9"/><path d="M12 7v6m0 3h.01"/>',
info:'<circle cx="12" cy="12" r="9"/><path d="M12 11v6m0-10h.01"/>',
help:'<circle cx="12" cy="12" r="9"/><path d="M9 9a3 3 0 1 1 4 3c-1 .5-1 1-1 2m0 3h.01"/>',
menu:'<path d="M4 6h16M4 12h16M4 18h16"/>',
chevron:'<path d="m9 6 6 6-6 6"/>',left:'<path d="m15 6-6 6 6 6"/>',
play:'<circle cx="12" cy="12" r="9"/><path d="m10 8 6 4-6 4z"/>',
pause:'<path d="M9 5v14m6-14v14"/>',
clock:'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
grid:'<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
list:'<path d="M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01"/>',
download:'<path d="M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4"/>',
save:'<path d="M4 4h13l3 3v13H4zM7 4v6h10V4m-9 16v-6h8v6"/>',
image:'<rect x="3" y="3" width="18" height="18" rx="3"/><path d="m3 17 5-4 4 3 3-4 6 5"/><circle cx="9" cy="8" r="1.5"/>',
expand:'<path d="M9 3H3v6m12-6h6v6m-6 12h6v-6M9 21H3v-6"/>',
close:'<path d="m6 6 12 12M18 6 6 18"/>',
copy:'<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 5V4H4v12h1"/>',
check:'<path d="m5 12 4 4L19 6"/>'
};
function icon(name){return '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+(controls[name]||controls.info)+'</svg>';}
function icons(root){for(const el of all(root,'[data-icon]'))if(!el.firstChild)el.innerHTML=icon(el.dataset.icon);}
icons(document);
function change(node,text){const value=String(text);if(node.textContent!==value)node.textContent=value;}
function hide(node,value){if(node.hidden!==value)node.hidden=value;}
function disable(node,value){if(node.disabled!==value)node.disabled=value;}
function state(node,text,tone='neutral'){
    change(node,text);if(node.dataset.tone!==tone)node.dataset.tone=tone;
}
function create(tag,name,text){const node=document.createElement(tag);if(name)node.className=name;if(text)node.textContent=text;return node;}
const number=new Intl.NumberFormat('vi-VN',{minimumFractionDigits:1,maximumFractionDigits:1});
const interval=ms=>Number.isFinite(ms)?number.format(Math.max(0,ms)/1000)+' giây':'—';
const stamp=ms=>{
    if(!Number.isFinite(ms))return '—';
    const tenths=Math.max(0,Math.round(ms/100));
    return String(Math.floor(tenths/600)).padStart(2,'0')+':'+String(Math.floor(tenths/10)%60).padStart(2,'0')+','+(tenths%10);
};
const showMs=n=>Number.isFinite(n)?Math.round(n)+' ms':'—';
const asset=(run,source,slot,kind)=>'/evidence?'+new URLSearchParams({run,source,slot,kind});
async function getJson(path,signal){const result=await fetch(path,{signal});if(!result.ok)throw Error('HTTP '+result.status);return result.json();}

'use strict';
const pageSize=8;
let reviewRun=null, reviewRows=[], reviewPage=0, reviewSignature='', opener=null;
let reviewGeneration=0, historyBusy=false, nextHistory=0, loadedRun=null, refreshQueued=false;
const selection=new Set(), thumbs=new Map();
let activeThumbs=0;
const figures={original:$('detail-original'),mask:$('detail-mask')};
let detail=null, detailID=0, detailController=null, detailURLs=[];
const ident=(run,key,index)=>run+'/'+key+'/'+index;
const notePrefix='floodevidence-8784/review/';
function readNote(id) {
    try { return JSON.parse(localStorage.getItem(notePrefix+id))||{note:'',marked:false}; }
    catch (_) { return {note:'',marked:false}; }
}
function saveNote(id,marked,note) {
    localStorage.setItem(notePrefix+id,JSON.stringify({marked,note,saved_at:new Date().toISOString()}));
}
function make(tag,name,value) {
    const elem=document.createElement(tag);
    if (name) elem.className=name;
    if (value) elem.textContent=value;
    return elem;
}
async function jsonGet(url,signal) {
    const response=await fetch(url,{signal});
    if(!response.ok) throw Error('HTTP '+response.status);
    return response.json();
}
async function getImage(run,source,index,kind,signal) {
    const response=await fetch(asset(run,source,index,kind),{signal});
    if(!response.ok) throw Error('HTTP '+response.status);
    return response.blob();
}
function runName(run,listIndex) {
    if (run===current) return 'Phiên hiện tại';
    return 'Phiên đã lưu '+(listIndex+1)+' · '+run.slice(-5);
}
async function activateHistory() {
    const token=++reviewGeneration;
    nextHistory=0;
    try {
        const data=await jsonGet('/archive');
        if (panel!=='history'||token!==reviewGeneration) return;
        const runs=[...new Set([...(current?[current]:[]),...data.runs])];
        const selector=$('run-filter');
        const original=reviewRun;
        reviewRun=runs.includes(original)?original:runs[0]||null;
        selector.replaceChildren(...(runs.length?runs.map((run,i)=>new Option(runName(run,i),run)):[new Option('Chưa có phiên','')]));
        selector.value=reviewRun||'';
        if (loadedRun!==reviewRun) { reviewRows=[]; reviewPage=0; reviewSignature=''; }
        if (reviewRun) refreshHistory();
        else renderReview(true);
    } catch (_) {
        if(panel==='history') text($('history-count'),'Chưa đọc được danh sách phiên.');
    }
}
function deactivateHistory() {
    ++reviewGeneration;
    for (const [node,thumb] of thumbs) {
        thumb.controller?.abort();
        if(thumb.url) URL.revokeObjectURL(thumb.url);
        thumbnailObserver.unobserve(node);
    }
    thumbs.clear();
    $('entries').replaceChildren(); reviewSignature='';
}
function maybeRefreshHistory() {
    if(reviewRun===current&&performance.now()>=nextHistory) refreshHistory();
}
async function refreshHistory() {
    if (!reviewRun||panel!=='history') return;
    if(historyBusy){refreshQueued=true;return;}
    historyBusy=true;nextHistory=performance.now()+1900;
    const run=reviewRun;
    try {
        const data=await jsonGet('/history?run='+encodeURIComponent(run));
        if(panel!=='history'||run!==reviewRun) return;
        loadedRun=run;
        reviewRows=data.rows.sort((a,b)=>b.capture_ms-a.capture_ms||a.source.localeCompare(b.source));
        renderReview();
    } catch (_) { if(panel==='history'&&run===reviewRun) text($('history-count'),'Chưa đọc được hồ sơ của phiên này.'); }
    finally {
        historyBusy=false;
        if(refreshQueued){refreshQueued=false;refreshHistory();}
    }
}
function pumpThumbs() {
    if (panel!=='history') return;
    while(activeThumbs<2) {
        const next=[...thumbs.values()].find(thumb=>thumb.visible&&!thumb.controller&&!thumb.url);
        if(!next) return;
        next.controller=new AbortController(); activeThumbs++;
        getImage(next.run,next.row.source,next.row.index,'thumbnail',next.controller.signal).then(blob=>{
            if(!next.node.isConnected||!thumbs.has(next.node)) return;
            const image=make('img');
            image.alt='Ảnh thu nhỏ '+names[next.row.source]; image.decoding='async';
            next.url=URL.createObjectURL(blob);image.src=next.url;next.node.replaceChildren(image);
        }).catch(error=>{if(error.name!=='AbortError'&&next.node.isConnected)text(next.node,'Chưa tải được ảnh');})
            .finally(()=>{activeThumbs--;pumpThumbs();});
    }
}
const thumbnailObserver=new IntersectionObserver(entries=>{
    for(const entry of entries) {
        const item=thumbs.get(entry.target);
        if(item) item.visible=entry.isIntersecting;
    }
    pumpThumbs();
},{rootMargin:'60px'});
function renderReview(force=false) {
    if(panel!=='history') return;
    const source=$('source-filter').value, from=$('from').valueAsNumber, to=$('to').valueAsNumber;
    const lo=Number.isFinite(from)?from:0, hi=Number.isFinite(to)?to:Infinity;
    const marked=$('marked-only').checked, entries=$('entries');
    const matching=reviewRows.filter(row=>(!source||row.source===source)&&row.capture_ms/1000>=lo-1e-6&&
      row.capture_ms/1000<=hi+1e-6&&(!marked||readNote(ident(reviewRun,row.source,row.index)).marked));
    const pages=Math.max(1,Math.ceil(matching.length/pageSize));reviewPage=Math.min(reviewPage,pages-1);
    const view=matching.slice(reviewPage*pageSize,(reviewPage+1)*pageSize), ids=view.map(row=>ident(reviewRun,row.source,row.index));
    text($('history-count'),lo>hi?'Mốc bắt đầu cần sớm hơn mốc kết thúc.':matching.length?
      matching.length+' bằng chứng · Trang '+(reviewPage+1)+' / '+pages:'Chưa có bằng chứng trong khoảng đã chọn.');
    disabled($('prev-page'),reviewPage===0);disabled($('next-page'),reviewPage+1>=pages);
    disabled($('export'),selection.size===0);
    text($('export'),selection.size?'Xuất gói ('+selection.size+')':'Xuất gói bằng chứng');
    if(!force&&(reviewSignature===ids.join(',')||entries.contains(document.activeElement))) return;
    reviewSignature=ids.join(',');
    const previous=new Map([...entries.children].map(card=>[card.dataset.identity,card]));
    const rendered=view.map((row,i)=>{
        const id=ids[i], note=readNote(id), run=reviewRun;
        if(previous.has(id)&&!force)return previous.get(id);
        const item=make('article','entry');item.dataset.identity=id;
        const thumb=make('div','thumb-empty','Ảnh thu nhỏ');
        thumbs.set(thumb,{node:thumb,row,run,visible:false,controller:null,url:null});
        const body=make('div','entry-body');
        body.append(make('strong',null,names[row.source]+' · '+time(row.capture_ms)),
            make('span',null,note.marked?'Cần kiểm tra':'Đã lưu và kiểm tra'));
        if(note.note) {
            const line=make('span','brief-note',note.note);
            line.title=note.note;body.append(line);
        }
        const actions=make('div','review-actions'), button=make('button',null,'Xem chi tiết');
        button.addEventListener('click',()=>openEvidence(run,row.source,row.index,row));
        const select=make('input');select.type='checkbox';select.checked=selection.has(id);
        const label=make('label','check',' Chọn xuất');label.prepend(select);
        select.addEventListener('change',()=>{
            if (select.checked&&selection.size>=12) {
                select.checked=false;text($('export-status'),'Chọn tối đa 12 bằng chứng mỗi gói.');return;
            }
            if(select.checked)selection.add(id);else selection.delete(id);
            renderReview();
        });
        actions.append(button,label);body.append(actions);item.append(thumb,body);return item;
    });
    if (entries.children.length===rendered.length&&rendered.every((node,i)=>entries.children[i]===node)) return;
    entries.replaceChildren(...rendered);
    for(const [node,item] of thumbs) {
        if(node.isConnected){thumbnailObserver.observe(node);continue;}
        thumbnailObserver.unobserve(node);item.controller?.abort();
        if(item.url)URL.revokeObjectURL(item.url);
        thumbs.delete(node);
    }
}
$('run-filter').addEventListener('change',event=>{
    reviewRun=event.target.value||null;reviewPage=0;reviewRows=[];selection.clear();
    renderReview(true);refreshHistory();
});
for(const id of ['source-filter','from','to','marked-only'])
    $(id).addEventListener('input',()=>{reviewPage=0;renderReview();});
$('prev-page').addEventListener('click',()=>{reviewPage--;renderReview(true);});
$('next-page').addEventListener('click',()=>{reviewPage++;renderReview(true);});
function closeDetail() {
    detailID++;detailController?.abort();
    for(const url of detailURLs)URL.revokeObjectURL(url);
    detailURLs=[];
    for(const img of Object.values(figures)){img.removeAttribute('src');hidden(img,true);}
}
$('detail').addEventListener('close',closeDetail);
async function openEvidence(run,key,index,row=null) {
    closeDetail(); const token=detailID, id=ident(run,key,index);
    detailController=new AbortController();
    const signal=detailController.signal, note=readNote(id);
    detail={run,key,index,id,row,assets:null};
    $('mark').checked=note.marked;$('note').value=note.note;
    text($('note-status'),''); disabled($('export-current'),true); disabled($('save-note'),true);
    text($('detail-status'),'Đang đọc ảnh và vùng nước đã lưu…');
    text($('detail-meta'),names[key]+(row?' · '+time(row.capture_ms)+' trong phiên':''));
    const canvas=$('detail-overlay');canvas.width=canvas.height=1;
    if(!$('detail').open)$('detail').showModal();
    try {
        if(!row) {
            row=(await jsonGet('/history?run='+encodeURIComponent(run),signal)).rows
                .find(x=>x.source===key&&x.index===index);
            if (!row)throw Error('identity');
        }
        const original=await getImage(run,key,index,'original',signal);
        const mask=await getImage(run,key,index,'mask',signal);
        if(token!==detailID)return;
        const pairs={original,mask};
        for(const [kind,img] of Object.entries(figures)){
            const url=URL.createObjectURL(pairs[kind]);detailURLs.push(url);img.src=url;
        }
        await Promise.all(Object.values(figures).map(img=>img.decode()));
        if(token!==detailID)return;
        const width=figures.original.naturalWidth,height=figures.original.naturalHeight;
        const maskWidth=figures.mask.naturalWidth,maskHeight=figures.mask.naturalHeight;
        if(Math.abs(width*maskHeight-maskWidth*height)>Math.max(width,height))throw Error('geometry');
        canvas.width=width;canvas.height=height;
        const layer=document.createElement('canvas');layer.width=maskWidth;layer.height=maskHeight;
        const lc=layer.getContext('2d',{willReadFrequently:true});
        lc.drawImage(figures.mask,0,0);
        const image=lc.getImageData(0,0,maskWidth,maskHeight);
        for(let i=0;i<image.data.length;i+=4){
            const isWater=image.data[i]>127;
            image.data[i]=43;image.data[i+1]=229;image.data[i+2]=185;image.data[i+3]=isWater?98:0;
        }
        lc.putImageData(image,0,0);
        const ctx=canvas.getContext('2d');ctx.drawImage(figures.original,0,0);
        ctx.imageSmoothingEnabled=false;ctx.drawImage(layer,0,0,width,height);
        for(const img of Object.values(figures))hidden(img,false);
        detail.row=row;detail.assets=pairs;
        text($('detail-meta'),names[key]+' · '+time(row.capture_ms)+' trong phiên');
        text($('detail-status'),'Ảnh gốc và vùng đánh dấu khớp bằng chứng đã lưu.');
        disabled($('export-current'),false);disabled($('save-note'),false);
    } catch(error){if(token===detailID)text($('detail-status'),'Không đọc được cặp ảnh của bằng chứng này.');}
}
$('save-note').addEventListener('click',()=>{
    try {
        saveNote(detail.id,$('mark').checked,$('note').value.trim());
        text($('note-status'),'Đã lưu ghi chú trên trình duyệt này.');
        renderReview(true);
    } catch(_) {text($('note-status'),'Trình duyệt chưa lưu được ghi chú.');}
});

const utf8=new TextEncoder();
const crcTable=Uint32Array.from({length:256},(_,i)=>{
    for(let j=0;j<8;j++) i=(i&1)?0xedb88320^(i>>>1):i>>>1;
    return i>>>0;
});
function zipStore(files) {
    const chunks=[], central=[];
    let position=0,centralSize=0;
    for(const [name,data] of files){
        const key=utf8.encode(name);
        let crc=0xffffffff;for(const value of data)crc=crcTable[(crc^value)&255]^(crc>>>8);
        crc=(crc^0xffffffff)>>>0;
        const header=new DataView(new ArrayBuffer(30));
        const directory=new DataView(new ArrayBuffer(46));
        header.setUint32(0,0x04034b50,true);header.setUint16(4,20,true);header.setUint16(6,2048,true);
        header.setUint16(12,0x21,true);header.setUint32(14,crc,true);header.setUint32(18,data.length,true);
        header.setUint32(22,data.length,true);header.setUint16(26,key.length,true);
        directory.setUint32(0,0x02014b50,true);directory.setUint16(4,20,true);directory.setUint16(6,20,true);
        directory.setUint16(8,2048,true);directory.setUint16(14,0x21,true);directory.setUint32(16,crc,true);
        directory.setUint32(20,data.length,true);directory.setUint32(24,data.length,true);
        directory.setUint16(28,key.length,true);directory.setUint32(42,position,true);
        position+=header.byteLength+key.length+data.length;centralSize+=directory.byteLength+key.length;
        chunks.push(header.buffer,key,data);central.push(directory.buffer,key);
    }
    const end=new DataView(new ArrayBuffer(22));end.setUint32(0,0x06054b50,true);
    end.setUint16(8,files.length,true);end.setUint16(10,files.length,true);
    end.setUint32(12,centralSize,true);end.setUint32(16,position,true);
    return new Blob([...chunks,...central,end.buffer],{type:'application/zip'});
}
async function digest(bytes) {
    return [...new Uint8Array(await crypto.subtle.digest('SHA-256',bytes))].map(n=>n.toString(16).padStart(2,'0')).join('');
}
let exporting=false;
async function exportRows(specific=false) {
    if(exporting)return;
    const snapshot=specific?detail:null;
    const run=specific?snapshot.run:reviewRun, status=$(specific?'note-status':'export-status');
    const rows=specific?[snapshot.row]:reviewRows.filter(item=>selection.has(ident(run,item.source,item.index)));
    if(!rows.length)return;
    exporting=true;
    text(status,'Đang chuẩn bị gói bằng chứng…');
    try {
        const files=[], manifest=[];
        for(const row of rows){
            const info={...row,review:readNote(ident(run,row.source,row.index)),files:{}};
            for(const kind of ['original','mask']) {
                const blob=specific?snapshot.assets[kind]:await getImage(run,row.source,row.index,kind);
                const bytes=new Uint8Array(await blob.arrayBuffer());
                const file=row.source+'_'+row.index+'/'+kind+'.png';
                info.files[kind]={path:file,sha256:await digest(bytes)};
                files.push([file,bytes]);
            }
            manifest.push(info);
        }
        const reviewText=['FloodEvidence 5G', 'Ghi chú rà soát của người trực ban', '',
            ...manifest.flatMap(item=>[names[item.source]+' · '+time(item.capture_ms)+' trong phiên',
                item.review.marked?'Cần kiểm tra':'Chưa đánh dấu',item.review.note||'Chưa có ghi chú',''])].join(String.fromCharCode(10));
        files.unshift(['ghi_chu.txt',utf8.encode(reviewText)],['manifest.json',utf8.encode(JSON.stringify({run,
          description:'Ghi chú và dấu cần kiểm tra do người trực ban nhập. Đây là dữ liệu rà soát.',
          evidence:manifest},null,2))]);
        const url=URL.createObjectURL(zipStore(files));const link=make('a');
        link.href=url;link.download='FloodEvidence_'+run+'.zip';link.click();
        setTimeout(()=>URL.revokeObjectURL(url),2000);
        text(status,'Đã chuẩn bị gói tải xuống.');
    } catch(_) {text(status,'Chưa xuất được gói. Hãy kiểm tra bằng chứng và thử lại.');}
    finally {exporting=false;}
}
$('export-current').addEventListener('click',()=>exportRows(true));
$('export').addEventListener('click',()=>exportRows());

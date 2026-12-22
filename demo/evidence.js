'use strict';
const reviewStorage='floodevidence-8786/evidence/';
const selectedForExport=new Set(), notes=new Map(), activeThumbs=new Map();
const thumbs=new Map(), thumbnailImages=new Map(), renderedChoices=new WeakMap();
const evidenceData=new Map();
let timelineAnchor=null, newestThumbStarted=0, thumbTimer=null, assetEpoch=null;
const evidenceOrder=(a,b)=>b.capture_ms-a.capture_ms||a.source.localeCompare(b.source)||b.index-a.index;
function rangeKey(run,row){return JSON.stringify([run,row.source,row.index,row.frame,row.pts,row.sha,row.mask]);}
function invalidateImages(){
    for(const job of activeThumbs.values())job.abort();
    for(const cached of thumbnailImages.values()) URL.revokeObjectURL(cached.url);
    thumbnailImages.clear();
    for(const item of thumbs.values()) {
        item.loaded=false;
        item.node.innerHTML=icon('image');
    }
}

let thumbPeak=0,thumbRequests=0;
let historyRun=null,archiveRuns=[],historyPage=0,timelineOffset=0,viewMode='grid', scopedRows=[],scopedRun=null;
let request=null,nextFetch=0;
let selectedEvidence=null,detailToken=0,detailSignal=null,detailUrls=[],picture='overlay',inspectorOpen=false,inspectorDismissed=false;
let lastHistoryKey='',lastTimelineKey='',lastRecentKey='',exporting=false;
const pageSize=8, timelineSize=8;
const identity=(run,key,index)=>run+'/'+key+'/'+index;
function getNote(id){
    if(!notes.has(id)){
        try{notes.set(id,JSON.parse(localStorage.getItem(reviewStorage+id))||{note:'',marked:false});}
        catch(_){notes.set(id,{note:'',marked:false});}
    }
    if(notes.size>900){const first=notes.keys().next().value;if(first!==id)notes.delete(first);}
    return notes.get(id);
}
function noteCount(){
    if(!current)return 0;
    const prefix=reviewStorage+current+'/';
    let n=0;
    try{for(let i=0;i<localStorage.length;i++){
        const key=localStorage.key(i);
        if(key?.startsWith(prefix)&&getNote(key.slice(reviewStorage.length)).marked)n++;
    }}catch(_){return n;}
    return n;
}
function badgeCount(){change($('sum-review'),noteCount());}
function sessionEvidenceChanged(run){
    timelineOffset=0;timelineAnchor=null;historyPage=0;badgeCount();
    nextFetch=0;
    if(panel==='history')updateArchive();
    refreshVisibleEvidence();
}
function pageEvidenceChanged(name){
    updateExport();
    const node=$('inspector');
    const host=name==='field'?$('field-inspector'):name==='history'?$('history-inspector'):$('inspector-parking');
    if(host!==node.parentElement)host.append(node);
    syncInspector();
    for(const id of (name==='overview'?['entries','timeline-items']:name==='field'?['entries','recent']:name==='history'?['timeline-items','recent']:['timeline-items','recent','entries'])){
        $(id).replaceChildren();cleanupThumbs();
    }
    lastHistoryKey=lastTimelineKey=lastRecentKey='';
    request?.controller.abort();request=null;
    nextFetch=0;
    if(name==='history')updateArchive();
    else if(name==='field'||name==='overview'){
        if(scopedRun!==current){scopedRows=[];scopedRun=null;}
        renderEvidence();
    }
    refreshVisibleEvidence();
}
function syncInspector(){
    const node=$('inspector');node.classList.toggle('intent-open',inspectorOpen);
    const host=node.parentElement?.closest('.with-inspector');
    if(host)host.classList.toggle('collapsed',inspectorDismissed);
    hide($('field-review'),panel!=='field'||!inspectorDismissed);
    $('field-review').setAttribute('aria-expanded',String(!inspectorDismissed));
}
async function updateArchive(){
    try{
        const info=await getJson('/archive');
        if(panel!=='history')return;
        const runs=[...new Set([...(current?[current]:[]),...info.runs])];
        if(!runs.includes(historyRun))historyRun=runs[0]??null;
        if(archiveRuns.join(',')!==runs.join(',')||!$('run-filter').options.length){
            archiveRuns=runs;
            $('run-filter').replaceChildren(...(runs.length?runs.map((r,i)=>new Option(r===current?'Phiên hiện tại':'Phiên đã lưu '+(i+1)+' · '+r.slice(-6),r)):[new Option('Chưa có phiên','')]));
        }
        $('run-filter').value=historyRun??'';
        nextFetch=0;renderEvidence();refreshVisibleEvidence();
    }catch(_){change($('history-count'),'Không đọc được danh sách phiên.');}
}
function refreshVisibleEvidence(){
    const run=panel==='history'?historyRun:['field','overview'].includes(panel)?current:null;
    if(!run||document.hidden){
        if(request){request.controller.abort();request=null;}
        if(!run&&panel!=='system')renderEvidence();
        return;
    }
    if(request&&request.run!==run){request.controller.abort();request=null;}
    if(request)return;
    let cache=evidenceData.get(run);
    if(!cache){
        if(evidenceData.size>=3)evidenceData.delete(evidenceData.keys().next().value);
        cache={cursor:0,index:new Map(),rows:[],final:false};
        evidenceData.set(run,cache);
    }
    if(scopedRun!==run){
        scopedRun=run; scopedRows=cache.rows;
        renderEvidence(true);
    }
    if(cache.final||performance.now()<nextFetch)return;
    const signal=new AbortController(), entry={run,controller:signal};
    request=entry;nextFetch=performance.now()+(panel==='overview'?4200:2350);
    const url='/timeline?'+new URLSearchParams({run,after:cache.cursor});
    getJson(url,signal.signal).then(data=>{
        if(request!==entry||data.run!==run)return;
        if(data.asset_epoch!==assetEpoch){
            if(assetEpoch!==null)invalidateImages();
            assetEpoch=data.asset_epoch;
        }
        cache.cursor=data.next;
        cache.final=data.final;
        if(!data.rows.length)return;
        for(const row of data.rows)cache.index.set(identity(run,row.source,row.index),row);
        cache.rows=[...cache.index.values()].sort(evidenceOrder);
        scopedRows=cache.rows;
        renderEvidence();
    }).catch(error=>{
        if(error.name!=='AbortError'&&panel==='history')change($('history-count'),'Chưa đọc được bằng chứng của phiên.');
    }).finally(()=>{if(request===entry)request=null;});
}
document.addEventListener('visibilitychange',()=>{nextFetch=0;refreshVisibleEvidence();if(!document.hidden)pumpThumbs();});
const observer=new IntersectionObserver(entries=>{
    for(const entry of entries){const thumb=thumbs.get(entry.target);if(thumb)thumb.visible=entry.isIntersecting;}
    pumpThumbs();
},{rootMargin:'45px'});
function showThumb(item,cached){
    const img=create('img');img.alt='Ảnh '+names[item.row.source]+' tại '+stamp(item.row.capture_ms);
    img.decoding='async';img.src=cached.url;
    item.loaded=true;item.node.replaceChildren(img);
}
function pendingThumb(node,row,run){
    const item={node,row,run,visible:false,loaded:false,key:rangeKey(run,row)};
    thumbs.set(node,item);observer.observe(node);
    const cached=thumbnailImages.get(item.key);
    if(cached){thumbnailImages.delete(item.key);thumbnailImages.set(item.key,cached);showThumb(item,cached);}
}
function cleanupThumbs(){
    for(const [node,item] of thumbs){
        if(node.isConnected)continue;
        observer.unobserve(node);thumbs.delete(node);
        const job=activeThumbs.get(item.key);
        if(job&&![...thumbs.values()].some(t=>t.key===item.key))job.abort();
    }
    if(!thumbs.size&&thumbTimer!==null){clearTimeout(thumbTimer);thumbTimer=null;}
}
function trimThumbs(){
    if(thumbnailImages.size<=60)return;
    const liveKeys=new Set([...thumbs.values()].map(item=>item.key));
    for(const [key,file] of thumbnailImages){
        if(liveKeys.has(key))continue;
        URL.revokeObjectURL(file.url);thumbnailImages.delete(key);
        if(thumbnailImages.size<=60)break;
    }
}
async function imageBlob(run,key,index,kind,signal){
    const response=await fetch(asset(run,key,index,kind),{signal});
    if(!response.ok){
        const err=Error('HTTP '+response.status);err.status=response.status;throw err;
    }
    return response.blob();
}
function pumpThumbs(){
    if(document.hidden||activeThumbs.size>=1)return;
    const thumb=[...thumbs.values()].find(x=>x.visible&&!x.loaded&&!activeThumbs.has(x.key)&&
        (!x.waitingSeal||packet?.state==='FINISHED'||x.run!==current));
    if(!thumb)return;
    const remaining=130-(performance.now()-newestThumbStarted);
    if(remaining>0){
        if(thumbTimer===null)thumbTimer=setTimeout(()=>{thumbTimer=null;pumpThumbs();},remaining);
        return;
    }
    const abort=new AbortController();activeThumbs.set(thumb.key,abort);
    newestThumbStarted=performance.now();thumbRequests++;thumbPeak=Math.max(thumbPeak,activeThumbs.size);
    thumb.node.innerHTML=icon('image')+'<span class="thumb-loading-label">Đang tải ảnh</span>';
    imageBlob(thumb.run,thumb.row.source,thumb.row.index,'thumbnail',abort.signal).then(blob=>{
        const using=[...thumbs.values()].filter(x=>x.key===thumb.key&&!x.loaded&&x.node.isConnected);
        if(!using.length)return;
        const cached={url:URL.createObjectURL(blob)};
        thumbnailImages.set(thumb.key,cached);
        for(const item of using)showThumb(item,cached);
        trimThumbs();
    }).catch(error=>{
        if(error.name==='AbortError')return;
        for(const item of thumbs.values())if(item.key===thumb.key){
            const later=error.status===425&&item.run===current&&packet?.state!=='FINISHED';
            item.waitingSeal=later;item.loaded=!later;
            change(item.node,later?'Ảnh sẽ có sau khi phiên kết thúc':'Chưa tải được ảnh');
        }
    }).finally(()=>{activeThumbs.delete(thumb.key);pumpThumbs();});
}
function itemCard(row,run,layout){
    const id=identity(run,row.source,row.index), card=create('article','entry'), note=getNote(id);
    card.dataset.id=id;
    if(selectedEvidence?.id===id)card.setAttribute('aria-current','true');
    const button=create('button','thumb');button.type='button';
    button.setAttribute('aria-label','Mở '+names[row.source]+' tại '+stamp(row.capture_ms));
    button.innerHTML=icon('image');button.addEventListener('click',()=>{
        if(layout==='timeline'&&timelineAnchor===null)timelineAnchor=scopedRows[0]?.capture_ms??null;
        openEvidence(run,row);
    });
    const meta=create('div','entry-meta');meta.append(create('b',null,names[row.source]),create('time',null,stamp(row.capture_ms)));
    if(note.marked||layout==='history'){
        const status=create('span','pill',note.marked?'! Cần kiểm tra':'✓ Đã lưu');status.dataset.tone=note.marked?'amber':'green';meta.append(status);
    }
    card.append(button,meta);
    if(layout==='history'){
        const comment=create('p','entry-note',note.note||(viewMode==='list'?'Chưa có ghi chú':''));comment.title=note.note;card.append(comment);
        const label=create('label','entry-selection'),check=create('input');check.type='checkbox';
        check.checked=selectedForExport.has(id);check.setAttribute('aria-label','Chọn xuất '+names[row.source]+' '+stamp(row.capture_ms));
        check.addEventListener('change',()=>{
            if(check.checked&&selectedForExport.size>=12){
                check.checked=false;change($('export-status'),'Tối đa 12 bằng chứng trong một gói.');return;
            }
            if(check.checked)selectedForExport.add(id);else selectedForExport.delete(id);
            updateExport();card.dataset.checked=String(check.checked);
        });
        label.append(check,document.createTextNode(' Chọn xuất'));card.append(label);card.dataset.checked=String(check.checked);
    }
    return {node:card,thumb:button,row,run};
}
function empty(message){
    const node=create('div','empty-cell');node.innerHTML=icon('folder'); node.append(create('span',null,message));return node;
}
function drawCards(container,items,run,layout){
    const old=new Map([...container.children].map(card=>[card.dataset.id,card]));
    const list=items.map(row=>{
        const id=identity(run,row.source,row.index), note=getNote(id);
        const key=JSON.stringify([layout,viewMode,note,selectedForExport.has(id)]);
        const have=old.get(id);
        if(have?.dataset.signature===key)return {node:have};
        const candidate=itemCard(row,run,layout);candidate.node.dataset.signature=key;return candidate;
    });
    if(!list.length){
        if(container.firstElementChild?.classList.contains('empty-cell'))return;
        container.replaceChildren(empty(layout==='timeline'?'Chưa có bằng chứng đã lưu trong khoảng đang xem.':'Chưa có bằng chứng đã lưu.'));
        cleanupThumbs();return;
    }
    const keep=new Set(list.map(item=>item.node));
    for(const element of [...container.children])if(!keep.has(element))element.remove();
    for(const [index,item] of list.entries()){
        const at=container.children[index]??null;
        if(at!==item.node)container.insertBefore(item.node,at);
        if(item.thumb)pendingThumb(item.thumb,item.row,item.run);
    }
    cleanupThumbs();
    paintChosen();
}
function renderEvidence(force=false){
    if(panel==='overview'){
        const rows=scopedRun===current?scopedRows.slice(0,4):[];
        const signature=rows.map(row=>row.source+'/'+row.index).join(',');
        if(force||signature!==lastRecentKey||!$('recent').children.length){
            lastRecentKey=signature;drawCards($('recent'),rows,current,'recent');
        }
    } else if(panel==='field'){
        const chosen=$('timeline-source').value;
        const rows=(scopedRun===current?scopedRows:[]).filter(x=>(!chosen||x.source===chosen)&&(timelineAnchor===null||x.capture_ms<=timelineAnchor));
        const group=Math.max(1,Math.ceil(rows.length/timelineSize));
        timelineOffset=Math.min(timelineOffset,group-1);
        const currentRows=rows.slice(timelineOffset*timelineSize,(timelineOffset+1)*timelineSize).reverse();
        const signature=currentRows.map(row=>row.source+'/'+row.index).join(',');
        if(force||signature!==lastTimelineKey||!$('timeline-items').children.length){
            lastTimelineKey=signature;drawCards($('timeline-items'),currentRows,current,'timeline');
        }
        disable($('timeline-older'),timelineOffset>=group-1);disable($('timeline-newer'),timelineOffset===0&&timelineAnchor===null);
        change($('timeline-page'),rows.length?rows.length+' mục · Nhóm '+(timelineOffset+1)+' / '+group+(timelineAnchor!==null?' · Đang giữ mốc rà soát.':' · Chọn ảnh để rà soát.'):'Mốc hiển thị theo thời điểm ghi trong phiên.');
    } else if(panel==='history'){
        const key=$('source-filter').value,low=$('from').valueAsNumber,high=$('to').valueAsNumber,marked=$('marked-only').checked;
        const from=Number.isFinite(low)?low:0,to=Number.isFinite(high)?high:Infinity;
        const rows=(scopedRun===historyRun?scopedRows:[]).filter(x=>(!key||x.source===key)&&x.capture_ms/1000>=from-1e-6&&
          x.capture_ms/1000<=to+1e-6&&(!marked||getNote(identity(historyRun,x.source,x.index)).marked));
        const count=Math.max(1,Math.ceil(rows.length/pageSize));historyPage=Math.min(historyPage,count-1);
        change($('history-count'),from>to?'Mốc đầu cần sớm hơn mốc cuối.':rows.length+' bằng chứng phù hợp');
        change($('page-info'),(historyPage+1)+' / '+count);
        disable($('prev-page'),historyPage===0);disable($('next-page'),historyPage+1>=count);
        const page=rows.slice(historyPage*pageSize,(historyPage+1)*pageSize);
        const signature=historyRun+viewMode+page.map(row=>row.source+'/'+row.index).join(',');
        if(force||signature!==lastHistoryKey||!$('entries').children.length){
            lastHistoryKey=signature;drawCards($('entries'),page,historyRun,'history');
        }
        updateExport();
    }
}
function paintChosen(){
    for(const card of all(document,'.entry[data-id]')){
        const chosen=card.dataset.id===selectedEvidence?.id;
        if(renderedChoices.get(card)!==chosen){
            renderedChoices.set(card,chosen);
            if(chosen)card.setAttribute('aria-current','true');else card.removeAttribute('aria-current');
        }
    }
}
function updateExport(){
    const button=$('export');
    hide(button,panel!=='history');disable(button,selectedForExport.size===0||exporting);
    change($('export-label'),selectedForExport.size?'Xuất bằng chứng đã chọn ('+selectedForExport.size+')':'Xuất bằng chứng đã chọn');
}
const exportButton=create('button','primary');exportButton.id='export';exportButton.hidden=true;
exportButton.innerHTML=icon('download')+'<span id="export-label">Xuất bằng chứng đã chọn</span>';
$('actions').append(exportButton);
$('run-filter').addEventListener('change',event=>{
    historyRun=event.target.value||null;historyPage=0;selectedForExport.clear();nextFetch=0;
    renderEvidence(true);refreshVisibleEvidence();
});
for(const id of ['source-filter','from','to','marked-only'])$(id).addEventListener('input',()=>{historyPage=0;renderEvidence(true);});
$('reset-filter').addEventListener('click',()=>{
    for(const id of ['source-filter','from','to'])$(id).value='';
    $('marked-only').checked=false;historyPage=0;renderEvidence(true);
});
$('timeline-source').addEventListener('change',()=>{timelineOffset=0;timelineAnchor=null;renderEvidence(true);});
$('timeline-older').addEventListener('click',()=>{if(timelineAnchor===null)timelineAnchor=scopedRows[0]?.capture_ms??null;timelineOffset++;renderEvidence(true);});
$('timeline-newer').addEventListener('click',()=>{if(timelineOffset>0)timelineOffset--;else timelineAnchor=null;renderEvidence(true);});
$('prev-page').addEventListener('click',()=>{historyPage--;renderEvidence(true);});
$('next-page').addEventListener('click',()=>{historyPage++;renderEvidence(true);});
for(const mode of ['grid','list'])$(mode+'-view').addEventListener('click',()=>{
    viewMode=mode;$('entries').classList.toggle('list-view',mode==='list');
    for(const option of ['grid','list'])$(option+'-view').setAttribute('aria-pressed',String(option===mode));
    renderEvidence(true);
});
function closeInspector(){
    inspectorOpen=false;inspectorDismissed=true;syncInspector();
    const button=all(document,'.entry[data-id]').find(x=>x.dataset.id===selectedEvidence?.id)?.querySelector('button');
    button?.focus();
}
$('close-inspector').addEventListener('click',closeInspector);
$('field-review').addEventListener('click',()=>{
    inspectorDismissed=false;inspectorOpen=true;syncInspector();$('close-inspector').focus({preventScroll:true});
});
window.addEventListener('keydown',event=>{
    if(event.key==='Escape'&&mql.matches&&inspectorOpen&&!query(document,'dialog[open]'))closeInspector();
});
function clearDetail(){
    detailSignal?.abort();detailSignal=new AbortController();
    for(const url of detailUrls)URL.revokeObjectURL(url);detailUrls=[];
    for(const kind of ['original','mask']){
        const img=$('inspect-'+kind);img.removeAttribute('src');hide(img,true);
    }
    const canvas=$('inspect-overlay');canvas.width=canvas.height=1;hide(canvas,true);
}
async function openEvidenceByID(run,key,index){
    try{
        const cached=scopedRun===run?scopedRows.find(x=>x.source===key&&x.index===index):null;
        const row=cached||(await getJson('/history?run='+encodeURIComponent(run))).rows.find(x=>x.source===key&&x.index===index);
        if(row)openEvidence(run,row);
    }catch(_){notice('Chưa đọc được bằng chứng đã lưu.','red',2000);}
}
function showPicture(){
    for(const kind of ['original','overlay','mask'])hide($('inspect-'+kind),picture!==kind||!selectedEvidence?.assets);
    for(const button of all($('inspector'),'[data-picture]'))button.setAttribute('aria-pressed',String(picture===button.dataset.picture));
}
for(const button of all($('inspector'),'[data-picture]'))button.addEventListener('click',()=>{picture=button.dataset.picture;showPicture();});
async function openEvidence(run,row){
    if(panel==='overview'){historyRun=run;location.hash='history';}
    clearDetail();const token=++detailToken,id=identity(run,row.source,row.index),signal=detailSignal.signal;
    const note=getNote(id);selectedEvidence={run,row,id,assets:null};inspectorOpen=true;inspectorDismissed=false;syncInspector();
    if(mql.matches)$('close-inspector').focus({preventScroll:true});
    picture='overlay';hide($('inspector-empty'),true);hide($('inspect-content'),false);
    $('mark').checked=note.marked;$('note').value=note.note;change($('note-status'),'');updateProof();
    for(const button of ['save-note','export-current','compare'])disable($(button),true);
    change($('detail-source'),names[row.source]);change($('detail-time'),stamp(row.capture_ms));
    change($('detail-status'),'Đang đối chiếu gói đã lưu…');showPicture();paintChosen();
    try{
        const original=await imageBlob(run,row.source,row.index,'original',signal);
        const mask=await imageBlob(run,row.source,row.index,'mask',signal);
        if(token!==detailToken)return;
        const assets={original,mask};
        for(const [kind,blob] of Object.entries(assets)){
            const url=URL.createObjectURL(blob);detailUrls.push(url);$('inspect-'+kind).src=url;
        }
        const a=$('inspect-original'),b=$('inspect-mask');
        await Promise.all([a.decode(),b.decode()]);
        if(token!==detailToken)return;
        if(Math.abs(a.naturalWidth*b.naturalHeight-b.naturalWidth*a.naturalHeight)>Math.max(a.naturalWidth,a.naturalHeight))throw Error('geometry');
        const layer=create('canvas');layer.width=b.naturalWidth;layer.height=b.naturalHeight;
        const overlay=$('inspect-overlay');overlay.width=a.naturalWidth;overlay.height=a.naturalHeight;
        const pencil=layer.getContext('2d',{willReadFrequently:true});pencil.drawImage(b,0,0);
        const pixels=pencil.getImageData(0,0,layer.width,layer.height);
        for(let i=0;i<pixels.data.length;i+=4){
            const water=pixels.data[i]>127;pixels.data[i]=43;pixels.data[i+1]=229;pixels.data[i+2]=185;pixels.data[i+3]=water?98:0;
        }
        pencil.putImageData(pixels,0,0);
        const ctx=overlay.getContext('2d');ctx.drawImage(a,0,0);ctx.imageSmoothingEnabled=false;
        ctx.drawImage(layer,0,0,overlay.width,overlay.height);
        selectedEvidence.assets=assets;
        change($('detail-status'),'Đã lưu và kiểm tra');showPicture();
        for(const button of ['save-note','export-current','compare'])disable($(button),false);
    }catch(error){if(token===detailToken&&error.name!=='AbortError')change($('detail-status'),'Chưa đọc được cặp ảnh.');}
}
$('compare').addEventListener('click',()=>{
    const box=$('compare-images');
    box.replaceChildren(...[['original','Ảnh gốc'],['mask','Ảnh phân tích'],['overlay','Ảnh có lớp phủ']].map(([kind,caption])=>{
        const fig=create('figure'),img=create('img');img.alt=caption;
        img.src=kind==='overlay'?$('inspect-overlay').toDataURL('image/png'):$('inspect-'+kind).src;
        fig.append(img,create('figcaption',null,caption));return fig;
    }));
    $('compare-dialog').showModal();
});
$('compare-dialog').addEventListener('close',()=>$('compare-images').replaceChildren());
$('save-note').addEventListener('click',()=>{
    if(!selectedEvidence?.assets)return;
    const note={note:$('note').value.trim(),marked:$('mark').checked,saved_at:new Date().toISOString()};
    try{
        localStorage.setItem(reviewStorage+selectedEvidence.id,JSON.stringify(note));notes.set(selectedEvidence.id,note);
        change($('note-status'),'Đã lưu ghi chú trên trình duyệt này.');badgeCount();renderEvidence(true);
    }catch(_){change($('note-status'),'Không lưu được ghi chú trên trình duyệt.');}
});
const proofNodes={};
for(const [key,label] of [['run','Session ID'],['source','Source ID'],['frame','Frame ID'],['pts','PTS'],
 ['sha','SHA-256 RGB đầu vào'],['mask','SHA-256 mask'],['checkpoint','Checkpoint']]){
    const dt=create('dt',null,label),dd=create('dd',null,'—');$('proof').append(dt,dd);proofNodes[key]=dd;
}
function updateProof(){if(panel==='system')renderProof();}
function renderProof(){
    const sel=selectedEvidence,row=sel?.row;
    const data={run:sel?.run,source:row?.source,frame:row?.frame,pts:row?row.pts+' s':null,sha:row?.sha,mask:row?.mask,
      checkpoint:sel?(sel.run===current&&packet?.model_sha256?'M2 · '+packet.model_sha256:'M2 · P1_V2/best.pt'):null};
    for(const key of Object.keys(proofNodes))change(proofNodes[key],data[key]??'—');
    disable($('copy-proof'),!sel);
}
$('copy-proof').addEventListener('click',async()=>{
    try{await navigator.clipboard.writeText(Object.entries(proofNodes).map(([k,v])=>k+' '+v.textContent).join(String.fromCharCode(10)));
       change($('proof-status'),'Đã sao chép thông tin kiểm chứng.');}
    catch(_){change($('proof-status'),'Trình duyệt chưa cấp quyền sao chép. Có thể chọn và sao chép từng giá trị.');}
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

async function exportEvidence(single=false){
    if(exporting)return;
    const snapshot=single?selectedEvidence:null,run=single?snapshot?.run:historyRun;
    const records=single?(snapshot?.assets?[snapshot.row]:[]):scopedRows.filter(row=>selectedForExport.has(identity(run,row.source,row.index)));
    if(!records.length)return;
    const status=$(single?'note-status':'export-status');
    exporting=true;disable($('export-current'),true);updateExport();change(status,'Đang chuẩn bị gói đã chọn…');
    try{
        const files=[],manifest=[];
        for(const row of records){
            const item={...row,review:getNote(identity(run,row.source,row.index)),files:{}};
            for(const kind of ['original','mask']){
                const blob=single?snapshot.assets[kind]:await imageBlob(run,row.source,row.index,kind);
                const bytes=new Uint8Array(await blob.arrayBuffer());
                const file=row.source+'_'+row.index+'/'+kind+'.png';
                item.files[kind]={path:file,sha256:await digest(bytes)};files.push([file,bytes]);
            }
            manifest.push(item);
        }
        const noteText=['FloodEvidence 5G','Ghi chú rà soát của người trực ban','',
            ...manifest.flatMap(row=>[names[row.source]+' · '+stamp(row.capture_ms),
              row.review.marked?'Cần kiểm tra':'Chưa đánh dấu',row.review.note||'Chưa có ghi chú',''])].join(String.fromCharCode(10));
        files.unshift(['ghi_chu.txt',utf8.encode(noteText)],['manifest.json',utf8.encode(JSON.stringify({run,
            description:'Tệp rà soát gồm ảnh nguồn, vùng nước AI và ghi chú của người dùng.',evidence:manifest},null,2))]);
        const href=URL.createObjectURL(zipStore(files)),link=create('a');
        link.href=href;link.download='FloodEvidence_'+run+'.zip';link.click();
        setTimeout(()=>URL.revokeObjectURL(href),3500);
        change(status,'Đã chuẩn bị gói tải xuống.');
    }catch(_){change(status,'Chưa xuất được gói. Kiểm tra kết nối cục bộ và thử lại.');}
    finally{exporting=false;disable($('export-current'),!selectedEvidence?.assets);updateExport();}
}
$('export-current').addEventListener('click',()=>exportEvidence(true));
$('export').addEventListener('click',()=>exportEvidence());

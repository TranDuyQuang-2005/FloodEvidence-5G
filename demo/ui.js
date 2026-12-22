'use strict';
const PAGE={overview:['Tổng quan','Tổng quan phiên giám sát','Theo dõi hai nguồn UAV đã ghi và kiểm tra bằng chứng trong phiên.'],
 field:['Giám sát hiện trường','Giám sát ngập lụt','Quan sát khung hình, đối chiếu vùng nước và bàn giao bằng chứng.'],
 history:['Lịch sử bằng chứng','Lịch sử bằng chứng','Tra cứu ảnh đã lưu theo phiên, nguồn và thời điểm.'],
 system:['Thông tin hệ thống','Thông tin hệ thống','Theo dõi trạng thái, hiệu năng và định danh bằng chứng.']};
const AI={UNKNOWN:'Chưa có kết quả',PENDING:'Đang xử lý',READY:'Sẵn sàng',
 STALE:'Kết quả chưa cập nhật kịp',DEGRADED:'Tạm gián đoạn'};
const toneForAI={UNKNOWN:'neutral',PENDING:'neutral',READY:'green',STALE:'amber',DEGRADED:'red'};
let panel='overview', current=null, packet=null, attached=false, pendingRun=null, connected=false;
let started=false, drillNext=false, holdUntil=0, shownEventCount=0, prevAI='UNKNOWN';
let lastLabels=0,lastSystem=0,loadedMetrics=null,resultRun=null,resources=null;
const observations={notices:[],states:[]};
const sourceNodes={}, seenState={};
const tags={video:'Chưa bắt đầu',ai:'Chưa có kết quả',store:'Chưa bắt đầu'};
const mql=matchMedia('(max-width:980px)');
const region=$('overview-videos');
const videos=create('div','streams overview-preview');
videos.id='streams';
region.append(videos);
for(const key of keys){
    const card=create('article','source');
    card.id=key;
    card.innerHTML='<div class="video-head"><b class="source-name"></b><span class="state pill">Chưa bắt đầu</span></div>'+
      '<div class="frame"><canvas width="640" height="360" aria-label="Video UAV"></canvas><canvas width="640" height="360" class="water" aria-hidden="true"></canvas>'+
      '<div class="empty-cell"><span data-icon="video"></span><b>Chưa nhận hình ảnh</b><span>Bắt đầu phiên quan sát để xem nguồn.</span></div></div>'+
      '<button class="preview-open"><span class="video-time">Chưa có khung hình</span><span>Mở nguồn <span data-icon="chevron"></span></span></button>'+
      '<div class="source-actions"><button class="toggle" aria-pressed="true"><span data-icon="layers"></span> Lớp vùng nước</button>'+
      '<label class="opacity">Độ đậm <input type="range" min="0" max="100" value="38" aria-label="Độ đậm lớp phủ"><output>38%</output></label>'+
      '<button class="original" disabled>Ảnh đã lưu</button><button class="full" title="Phóng to" aria-label="Phóng to" disabled><span data-icon="expand"></span></button></div>'+
      '<div class="source-metrics"><div>Tuổi khung đang xem<b class="capture">—</b></div><div>Kết quả AI gần nhất<b class="ai">Chưa có kết quả</b></div>'+
      '<div>Tuổi lớp phủ đúng khung<b class="overlay-age">—</b></div><div>Bằng chứng gần nhất<b class="persist">Chưa có dữ liệu</b></div></div>';
    videos.append(card);
    const n=Object.fromEntries(['source-name','state','frame','water','empty-cell','preview-open','video-time','toggle','original','full','capture','ai','overlay-age','persist'].map(name=>[name,query(card,'.'+name)]));
    sourceNodes[key]=n;streams[key]={card};change(n['source-name'],names[key]);
    icons(card);
    n['preview-open'].addEventListener('click',()=>{location.hash='field';requestAnimationFrame(()=>n.toggle.focus({preventScroll:true}));});
    const slider=query(card,'input'), out=query(card,'output');
    slider.addEventListener('input',()=>{n.water.style.opacity=Number(slider.value)/100;change(out,slider.value+'%');});
    n.toggle.addEventListener('click',()=>{
        const track=streams[key];track.showMask=!track.showMask;
        n.toggle.setAttribute('aria-pressed',String(track.showMask));hide(n.water,!track.showMask);
        if(!track.showMask)change(n['overlay-age'],'Đã tắt lớp phủ');
    });
    n.original.addEventListener('click',()=>{const index=packet?.sources?.[key]?.last_saved;if(index!=null)openEvidenceByID(current,key,index);});
    n.full.addEventListener('click',async()=>{
        try{if(document.fullscreenElement)await document.exitFullscreen();else await n.frame.requestFullscreen();}
        catch(_){notice('Chưa phóng to được video.','amber');}
    });
}
resetPlayer();
function updateMenu(){
    const expanded=mql.matches?document.body.classList.contains('nav-expanded'):!document.body.classList.contains('nav-compact');
    $('menu').setAttribute('aria-expanded',String(expanded));
}
mql.addEventListener('change',updateMenu);
$('menu').addEventListener('click',()=>{document.body.classList.toggle(mql.matches?'nav-expanded':'nav-compact');updateMenu();});
$('help').addEventListener('click',()=>$('help-dialog').showModal());
$('pause').addEventListener('click',()=>{paused=!paused;lastLabels=0;change($('pause-text'),paused?'Tiếp tục xem':'Tạm dừng màn hình');});
$('drill').addEventListener('change',e=>drillNext=e.target.checked);
$('start').addEventListener('click',async()=>{
    if(attached&&packet?.run===current&&packet.state==='RUNNING'){location.hash='field';return;}
    if(started)return;
    pendingRun=packet?.run??null;started=true;disable($('start'),true);
    notice('Đang chuẩn bị video và bộ phân tích.','neutral');
    try{
        const response=await fetch('/start'+(drillNext?'?drill=1':''),{method:'POST'});
        if(!response.ok)throw Error('HTTP '+response.status);
        drillNext=false;$('drill').checked=false;
        if(!['overview','field'].includes(panel))location.hash='field';
    }catch(_){
        started=false;disable($('start'),false);
        notice('Không mở được phiên. Kiểm tra máy cục bộ hoặc chờ phiên đang chạy kết thúc.','red',3500);
    }
});
const alert=create('p','notification');alert.id='notice';alert.setAttribute('role','status');alert.setAttribute('aria-live','polite');alert.hidden=true;
$('overview').before(alert);
function notice(message,tone='neutral',ms=0){
    state(alert,message,tone);hide(alert,!message);
    if(ms)holdUntil=performance.now()+ms;
    if(observations.notices.at(-1)?.text!==message){
        observations.notices.push({text:message,tone,time:performance.now()});
        if(observations.notices.length>120)observations.notices.shift();
    }
}
function switchPanel(){
    const hash=location.hash.slice(1);
    panel=Object.hasOwn(PAGE,hash)?hash:'overview';
    document.body.classList.remove('nav-expanded');updateMenu();
    for(const link of all($('nav'),'a')){
        link.setAttribute('aria-label',PAGE[link.hash.slice(1)][0]);
        if(link.hash==='#'+panel)link.setAttribute('aria-current','page');else link.removeAttribute('aria-current');
    }
    for(const name of Object.keys(PAGE))hide($(name),name!==panel);
    const [crumb,title,sub]=PAGE[panel];
    change($('crumb'),crumb);change($('title'),title);change($('subtitle'),sub);
    const parent=panel==='overview'?$('overview-videos'):panel==='field'?$('field-videos'):null;
    if(parent&&parent!==videos.parentNode)parent.append(videos);
    videos.classList.toggle('overview-preview',panel==='overview');
    hide($('actions'),!['overview','field','history'].includes(panel));
    hide($('start'),!['overview','field'].includes(panel));
    hide($('pause'),panel!=='field');
    pageEvidenceChanged(panel);
    if(panel==='system')renderSystem(performance.now(),true);
    window.scrollTo(0,0);
}
window.addEventListener('hashchange',switchPanel);
function prepare(data,live){
    resetPlayer();current=data.run;attached=live;started=false;holdUntil=0;shownEventCount=0;
    resultRun=null;loadedMetrics=null;resources=null;prevAI='UNKNOWN';
    observations.states=[];observations.notices=[];
    for(const key of keys){
        const n=sourceNodes[key];
        hide(n['empty-cell'],false);hide(n.water,false);
        n.toggle.setAttribute('aria-pressed','true');
        if(live)openStream(key);
    }
    sessionEvidenceChanged(current);
}
function readSource(key,s,data,now){
    const tr=streams[key], best=s.latest,n=sourceNodes[key];
    if(attached) {
        for(const [idx,mask] of s.masks){
            if(idx>tr.slot&&!tr.masks.has(idx))makeOverlay(tr,idx,mask);
            tr.cursor=Math.max(tr.cursor,idx);
        }
        for(const [idx,bmp] of tr.masks)if(idx<tr.slot-25){bmp.close();tr.masks.delete(idx);}
    }
    const age=best?(t0!==null?now-t0-best.capture_ms:best.age_ms):null;
    const ai=s.ai_recovering?'DEGRADED':age===null?(data.state==='RUNNING'?'PENDING':'UNKNOWN'):age<=200?'READY':'STALE';
    if(t0!==null){
        flags[key].push({at_ms:now,status:ai,stale_alarm:ai==='STALE',age_ms:age,index:best?.index??null});
        if(best&&tr.latestIndex!==best.index){
            latest[key].push({display_ms:now,capture_ms:best.capture_ms,index:best.index,age_ms:age});tr.latestIndex=best.index;
        }
    }
    const visible=tr.shown>=0,frameAge=visible?now-t0-tr.shown*slotMs:null;
    const playing=!paused&&tr.draws.length>0&&now-tr.draws.at(-1)<350&&(!tr.complete||tr.frames.length>0);
    if(now-lastLabels>=220||seenState[key]!==ai){
        const broken=errors.some(x=>x.startsWith(key));
        state(n.state,broken?'! Lỗi nhận hình':paused&&visible?'Ⅱ Tạm dừng':playing?'● Đang phát':
            data.state==='FINISHED'?'Đã kết thúc':'○ Chờ nhận hình',broken?'red':playing?'green':paused?'amber':'neutral');
        hide(n['empty-cell'],visible);disable(n.full,!visible);disable(n.original,s.last_saved===null);
        change(n['video-time'],visible?'Ảnh tại '+stamp(tr.shown*slotMs):'Chưa có khung hình');
        change(n.capture,interval(frameAge));
        state(n.ai,AI[ai]+(age!==null&&ai!=='DEGRADED'?' · '+interval(age):''),toneForAI[ai]);
        change(n['overlay-age'],!tr.showMask?'Đã tắt lớp phủ':tr.displayMask?interval(frameAge):'Khung này chưa có lớp phủ');
        const status=best?.persistence;
        state(n.persist,data.storage_recovering?'Đang khôi phục':status==='DURABLE'?'Đã lưu và kiểm tra':
             status?.startsWith('FAILED')?'Không thể lưu':status==='PENDING'?'Đang lưu':'Chưa có dữ liệu',
             status?.startsWith('FAILED')?'red':status==='DURABLE'?'green':'neutral');
    }
    seenState[key]=ai;
    return {ai,playing};
}
function renderShared(data,now,values){
    const count=values.filter(x=>x.playing).length;
    const active=data.run&&['WAITING','RUNNING'].includes(data.state);
    const ai=['DEGRADED','STALE','PENDING','READY','UNKNOWN'].find(x=>values.some(v=>v.ai===x))||'UNKNOWN';
    const sources=Object.values(data.sources||{});
    const saved=sources.reduce((sum,x)=>sum+x.saved,0);
    const ts=Math.max(-1,...sources.map(x=>x.latest?.capture_ms??-1));
    const recentEvents=(data.events||[]).slice(shownEventCount);shownEventCount=data.events?.length||0;
    const diskFault=recentEvents.includes('PERSIST_PROCESS_KILL_AFTER_RENAME_BEFORE_ACK');
    const storageError=sources.some(x=>x.latest?.persistence?.startsWith('FAILED'));
    tags.video=count?'● Đang nhận':paused&&active?'Ⅱ Tạm dừng':data.state==='FINISHED'?'✓ Đã kết thúc':active?'○ Chờ nhận':'○ Chưa bắt đầu';
    tags.ai=(ai==='DEGRADED'?'! ':ai==='STALE'?'◷ ':ai==='READY'?'✓ ':'○ ')+AI[ai];
    tags.store=data.storage_recovering?'↻ Đang khôi phục':storageError?'! Không thể lưu':saved?'✓ Đã lưu và kiểm tra':active?'○ Đang chờ':'○ Chưa bắt đầu';
    for(const id of ['status','system']){
        state($(id+'-video'),tags.video,count?'green':'neutral');state($(id+'-ai'),tags.ai,toneForAI[ai]);
        state($(id+'-store'),tags.store,storageError?'red':saved?'green':'neutral');
    }
    change($('sum-video'),count+' / 2');state($('sum-ai'),AI[ai],toneForAI[ai]);change($('sum-store'),saved);
    change($('update-time'),ts<0?'Chưa có kết quả của phiên.':'Cập nhật gần nhất tại '+stamp(ts)+' trong phiên.');
    change($('field-video'),count+' nguồn đang phát');state($('field-ai'),ai==='STALE'?'Phân tích AI':AI[ai],toneForAI[ai]);change($('field-store'),saved+' bằng chứng đã lưu');
    state($('field-age'),ai==='STALE'?'Kết quả chưa cập nhật kịp':ts<0?'Chưa có cập nhật':'Cập nhật '+stamp(ts),toneForAI[ai]);
    disable($('start'),started||!!active&&(panel==='field'||data.state==='WAITING'||!attached));
    disable($('pause'),!active||!keys.some(key=>streams[key].shown>=0));disable($('drill'),!!active);
    change($('start-text'),active?panel==='overview'&&attached&&data.state==='RUNNING'?'Mở giám sát':'Phiên đang chạy':
        current?'Bắt đầu phiên mới':'Bắt đầu quan sát');
    if(data.errors?.length||errors.length)notice('Lỗi phiên. Mở Thông tin hệ thống để kiểm tra.','red');
    else if(data.storage_recovering||diskFault)notice('Bộ lưu tạm gián đoạn. Đang khôi phục và kiểm tra lại gói.','red',1750);
    else if(ai==='DEGRADED')notice('Tạm gián đoạn phân tích.'+(count?' Video vẫn nhận hình ảnh.':''),'red',600);
    else if(prevAI==='DEGRADED'||recentEvents.includes('WORKER_PROCESS_KILL'))notice('Đã khôi phục phân tích AI.','green',1400);
    else if(now>=holdUntil)notice(paused&&active?'Màn hình tạm dừng. Phiên vẫn có thể nhận và lưu dữ liệu.':'',paused?'amber':'neutral');
    prevAI=ai;
    if(observations.states.at(-1)?.ai!==ai)observations.states.push({ai,count,time:now});
}
const rowNames=['FPS hiển thị','Tần suất AI (Hz)','Ready P95','Ghi bền P95','Ready ≤ 200 ms','Hàng đợi video / AI / lưu',
    'Khung đã giải mã','Khung đã hiển thị','Lỗi ghép khung–mask','Bitrate video / mask'];
const metrics=rowNames.map(name=>{
    const row=create('tr');const th=create('th',null,name);th.scope='row';row.append(th);
    const cells=keys.map(()=>create('td',null,'—'));row.append(...cells);query($('metrics'),'tbody').append(row);return cells;
});
function renderSystem(now,force=false){
    if(panel!=='system'||!force&&now-lastSystem<850)return;
    lastSystem=now;
    change($('backend'),connected?(packet?.errors?.length?'Có lỗi':packet?.state==='FINISHED'?'Phiên đã kết thúc':'Đã kết nối'):'Chưa kết nối');
    change($('session-id'),current??'—');
    if(!packet?.sources)return;
    if(packet.errors?.length||errors.length)change($('resources'),[...(packet.errors||[]),...errors].join(' · '));
    else if(packet.state==='FINISHED'&&resultRun!==current){
        const run=current;resultRun=run;
        Promise.all([getJson('/session-metrics?run='+encodeURIComponent(run)),getJson('/telemetry-last')])
          .then(([data,system])=>{if(run===current){loadedMetrics=data;resources=system;renderSystem(performance.now(),true);}})
          .catch(()=>{resultRun=null;});
    }
    const a=packet.sources;
    change($('device'),loadedMetrics?.gpu_name??(loadedMetrics?.gpu==='cuda'?'GPU · CUDA':loadedMetrics?.gpu??'—'));
    if(resources?.system_cpu_pct){
        change($('resources'),'Mẫu cuối phiên · CPU '+resources.system_cpu_pct+'% · GPU '+(resources.gpu_pct??'—')+
          '% · GPU '+(resources.gpu_board_mib??'—')+' MiB · RAM tiến trình '+Math.round(Number(resources.python_rss_mib||0)+Number(resources.child_rss_mib||0))+' MiB');
    }
    for(const [i,key] of keys.entries()){
        const tr=streams[key],s=a[key],m=loadedMetrics?.sources[key];
        const values=[attached&&tr.draws.length?tr.draws.filter(x=>now-x<=1000).length:'—',packet.state==='RUNNING'?s.updates:'—',
         showMs(m?.ready_p95),showMs(m?.durable_p95),m?.requested?number.format(m.ready_200*100/m.requested)+'% ('+m.ready_200+'/'+m.requested+')':'—',
         [s.queue,s.latest?.i_queue??'—',s.latest?.p_queue??'—'].join(' / '),
         attached?tr.counts.decoded:'—',attached?tr.counts.painted:'—',attached?tr.counts.overlay_stale:'—',
         packet.state==='RUNNING'?s.video_Mbps.toFixed(2)+' / '+s.evidence_Mbps.toFixed(2)+' Mbit/s':'—'];
        metrics.forEach((cells,j)=>change(cells[i],values[j]));
    }
    renderProof();
}
async function poll(){
    const begin=performance.now();let delay=105;
    try{
        const q=new URLSearchParams(Object.fromEntries(keys.map(k=>[k,streams[k].cursor])));
        if(!attached&&!started)q.set('metadata','1');
        const data=await getJson('/compact-status?'+q),now=performance.now();
        packet=data;connected=true;
        if(data.run&&data.run!==current&&(started&&data.run!==pendingRun||data.state==='FINISHED'&&!started)){
            prepare(data,started);
        }
        if(data.run&&data.run===current&&data.sources){
            if(attached&&data.millis_to_start!==null&&t0===null)t0=(begin+now)/2+data.millis_to_start;
            const values=keys.map(key=>readSource(key,data.sources[key],data,now));
            renderShared(data,now,values);
            if(now-lastLabels>=220)lastLabels=now;
            refreshVisibleEvidence();
            if(data.state==='FINISHED')pumpThumbs();
        }else if(data.run&&data.state!=='FINISHED'&&!started) {
            disable($('start'),true);notice('Phiên đang mở trong một cửa sổ khác.','amber');
        }
        renderSystem(now);
        if(data.state==='IDLE'||data.state==='FINISHED'&&keys.every(k=>!attached||streams[k].complete))delay=450;
    }catch(_){connected=false;notice('Không đọc được trạng thái máy chủ cục bộ.','red');}
    setTimeout(poll,delay);
}
window.addEventListener('DOMContentLoaded',()=>{updateMenu();switchPanel();poll();});

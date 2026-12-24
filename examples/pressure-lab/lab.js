const modes={
    web:{name:'Web Worker',color:'#078777'},
    single:{name:'CPU · 1 thread',grant:'cpu',color:'#4668ac'},
    multi:{name:'CPU · parallel',grant:'cpu',color:'#7953bc'},
    cuda:{name:'GPU · CUDA',grant:'gpu',color:'#cb662c'}
};
const ids=Object.keys(modes);
const params=[...document.querySelectorAll('.param')];
const post=data=>window.webkit.messageHandlers.strata.postMessage(JSON.stringify(data));
let actionReply=null;
const fmt=n=>Math.round(n).toLocaleString('en-US');
const frame=()=>new Promise(resolve=>requestAnimationFrame(resolve));
let grants={}, busy=false, results={}, current=null, queuedFrame=null, nextDraw=0;
const tolerance=0.001;
function status(text,error=false){
    $('status').textContent=text;
    $('status').classList.toggle('error',error);
}

function updateRows(){
    const ref=results.web;
    for(const key of ids){
        const mode=modes[key], row=$('row-'+key), result=results[key];
        const button=row.querySelector('button');
        button.textContent='Run';
        button.disabled=busy;
        button.title=mode.grant && !grants[mode.grant]?'Ask Strata for '+mode.grant.toUpperCase()+' access':'Run '+mode.name;
        row.classList.toggle('active',current?.mode===key);
        if (key==='multi' && result?.threads) row.cells[0].textContent='CPU · '+result.threads+' threads';
        const values=['—','—','—','—','—'];
        let verified=false;
        if(result?.error) values[0]=result.cancelled?'Stopped':'Failed';
        else if(result){
            values[0]=fmt(result.ms)+' ms'+(result.restored?' *':'');
            values[1]=fmt(result.steps*1000/result.ms);
            values[2]=result.gap===null?'—':fmt(result.gap)+' ms';
            if(key==='web'){values[3]='Reference'; values[4]='1.00×';}
            else if(ref?.field && ref.input===result.input){
                if(result.reference!==ref.field){
                    let diff=0;
                    for(let i=0;i<ref.field.length;i++)
                        diff=Math.max(diff,Math.abs(ref.field[i]-result.field[i]));
                    result.diff=diff;
                    result.reference=ref.field;
                }
                verified=result.diff<=tolerance;
                values[3]=result.diff===0?'0':result.diff.toExponential(2);
                if(!verified) values[4]='Mismatch';
                else if(!result.restored) values[4]=(ref.ms/result.ms).toFixed(2)+'×';
            }
        }
        values.forEach((value,i)=>row.cells[i+1].textContent=value);
        row.cells[5].className=verified?'good':values[4]==='Mismatch'?'bad':'';
    }
    $('save').disabled=$('load').disabled=busy || !storageEnabled;
    $('compare').disabled=busy;
    const active=['cpu','gpu'].filter(k=>grants[k]).map(k=>k.toUpperCase());
    $('permission').textContent=active.length?
        'Allowed for this tab: '+active.join(' + ')+'. Manage access in App library.':
        'Web is always available. Choose CPU and GPU access when you compare.';
    for(const el of params) el.disabled=busy;
    $('play').disabled=$('timeline').disabled=busy || !finalField;
}

function tick(){
    const t=performance.now();
    if(current){
        if(document.hidden) current.hidden=true;
        current.gap=Math.max(current.gap,t-current.last);
        current.last=t;
        if(queuedFrame && t>=nextDraw){
            draw(queuedFrame); queuedFrame=null; nextDraw=t+95;
        }
    }
    requestAnimationFrame(tick);
}

function progress(evt){
    if(evt.device) {
        current.device=evt.device;
        $('device').textContent=evt.device;
    }
    if(evt.threads) current.threads=evt.threads;
    if(evt.frame){
        const pixels=evt.frame;
        if(typeof pixels==='string'){
            const decoded=new Uint8Array(pixels.length/2);
            for(let i=0;i<decoded.length;i++) decoded[i]=parseInt(pixels.slice(i*2,i*2+2),16);
            frames.push(decoded);
        } else frames.push(pixels);
        queuedFrame=frames.length-1;
        $('timeline').max=queuedFrame;
        status(current.name+' · '+Math.round(evt.fraction*100)+'%');
    }
}

function web(){
    return new Promise((resolve,reject)=>{
        const url=URL.createObjectURL(new Blob([$('solver').textContent],{type:'text/javascript'}));
        const worker=new Worker(url);
        const close=()=>{worker.terminate(); URL.revokeObjectURL(url);};
        worker.onmessage=({data})=>{
            if(data.field){close(); resolve(data.field);}
            else progress(data);
        };
        worker.onerror=e=>{close(); reject(new Error(e.message || 'Web Worker unavailable'));};
        worker.postMessage(model());
    });
}

function native(data){
    if(!current || current.mode==='web' || (data.id && current.id && data.id!==current.id)) return;
    if(data.state==='stopping'){status('Stopping native task…'); return;}
    if(data.state==='cancelled'){
        current.cancelled=true;
        current.reject(new Error('Stopped by user'));
        return;
    }
    if(data.error) {current.reject(new Error(data.error)); return;}
    if(data.id){
        current.id=data.id;
        current.name=modes[current.mode].name+' #'+data.id;
    }
    if(data.event) progress(data.event);
    if(data.events) data.events.forEach(progress);
    if(data.state==='done'){
        current.hostMs=data.hostMs;
        const raw=atob(data.data), bytes=new Uint8Array(raw.length);
        for(let i=0;i<raw.length;i++) bytes[i]=raw.charCodeAt(i);
        current.resolve(new Float32Array(bytes.buffer));
    } else if(data.state==='running') status(current.name+' · Running');
}

async function measure(mode,resume,ticket){
    const input=model().join(' ')+'\n';
    const [w,steps]=model();
    resetMap();
    const run={mode,input,steps,restored:!!resume,name:modes[mode].name,gap:0};
    current=run;
    delete results[mode];
    status(run.name+' · Starting');
    updateRows();
    run.last=run.start=performance.now();
    try{
        const field=await (mode==='web'?web():new Promise((resolve,reject)=>{
            Object.assign(run,{resolve,reject});
            if(resume) native(resume);
            else post({type:'run',mode,input,ticket});
        }));
        const ms=resume?run.hostMs:performance.now()-run.start;
        if(field.length!==w*w/2 || frames.length!==17) throw new Error('Incomplete result');
        queuedFrame=null;
        await frame();
        results[mode]={field,input,ms,steps,threads:run.threads,restored:!!resume,
            gap:resume||run.hidden?null:Math.max(run.gap,performance.now()-run.last)};
        finalField=field;
        draw(16);
        status(run.name+' · '+fmt(ms)+' ms'+(resume?' · Restored':''));
    }catch(error){
        if(run.cancelled) resetMap();
        results[mode]={error:error.message,cancelled:run.cancelled};
        status(error.message,true);
    }finally{
        current=null;
        queuedFrame=null;
        updateRows();
    }
}

async function runModes(list,resume=null){
    if(busy) return;
    busy=true;
    let ticket=null;
    const requested=list.filter(k=>k!=='web');
    if(!resume && requested.length){
        status('Waiting for Strata');
        updateRows();
        const action=await new Promise(resolve=>{
            actionReply=resolve;
            post({type:'authorize',modes:requested,input:model().join(' ')+'\n'});
        });
        ticket=action.ticket;
        list=list.filter(k=>k==='web'||action.modes?.includes(k));
        if(action.error || !list.length){
            busy=false;
            status(action.error || 'Native access declined',!!action.error);
            updateRows();
            return;
        }
    }
    if(requested.length>1) results={};
    $('detail').textContent=resume?'* Restored job. Host elapsed time only. Run again for a comparable UI measurement.':
        'UI gap = longest animation frame interval. Ratios require a matching Web field (within 0.001 bar).';
    try {
        for(const mode of list){
            await measure(mode,resume,ticket);
            if(results[mode]?.cancelled){
                $('detail').textContent='Task stopped. Remaining modes skipped. Start a new run when ready.';
                break;
            }
        }
    } finally {
        if(ticket) post({type:'finish',ticket});
    }
    busy=false;
    updateRows();
    const failed=list.find(k=>results[k]?.error);
    const stopped=list.find(k=>results[k]?.cancelled);
    if(stopped) status(modes[stopped].name+' · Stopped');
    else if(failed) status(modes[failed].name+' · '+results[failed].error,true);
    else if(list.length>1) {
        const ok=list.slice(1).every(k=>results[k].diff<=tolerance);
        status(ok?list.length+' modes · Fields match':'Field mismatch',!ok);
    }
    if(finalField && !resume) { cachePreview(); replay(); }
}

window.onStrataResult=data=>{
    if(data.action){
        const resolve=actionReply;
        actionReply=null;
        resolve?.(data.action);
        return;
    }
    if(data.storage) {received(data.storage); return;}
    if(data.permissions){grants=data.permissions; updateRows();}
    else if('restore' in data){
        storageEnabled=data.storageAPI===1;
        note(storageEnabled?'Reopened job - load a save when ready':'Storage unavailable in this browser');
        const job=data.restore;
        if(job){
            const settings=job.input.trim().split(' ');
            ['width','steps','high','low'].forEach((id,i)=>$(id).value=settings[i]);
            runModes([job.mode],job);
        }else if(storageEnabled) loadScenario(true);
        else runModes(['web']);
    }else native(data);
};

for(const key of ids){
    const row=$('rows').insertRow();
    row.id='row-'+key;
    for(let i=0;i<7;i++) row.insertCell();
    row.cells[0].textContent=modes[key].name;
    row.cells[0].className='mode';
    row.cells[0].style.setProperty('--ink',modes[key].color);
    const button=document.createElement('button');
    button.onclick=()=>runModes([key]);
    row.cells[6].append(button);
}
for(const el of params) el.oninput=()=>{
    results={}; resetMap(); updateRows();
    if(storageEnabled) note('Unsaved changes');
    status('Settings changed · Ready');
};
$('save').onclick=saveScenario;
$('load').onclick=()=>loadScenario();
$('compare').onclick=()=>runModes(ids);
resetMap();
updateRows();
requestAnimationFrame(tick);
post({type:'ready'});

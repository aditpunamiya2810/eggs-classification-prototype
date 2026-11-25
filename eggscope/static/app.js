'use strict';
const $=id=>document.getElementById(id);
const state={model:null,file:null,url:null,stream:null,running:false,busy:false,generation:0,controller:null,logs:[],runId:null};
function status(message,error=false){$('status').textContent=message;$('status').classList.toggle('error',error);}
function clearResult(){
  $('resultTitle').textContent='No result yet.';$('resultImage').hidden=true;
  $('resultImage').removeAttribute('src');$('counts').textContent='';$('resultNotes').textContent='';
  $('saveResult').hidden=true;$('saveResult').removeAttribute('href');
}
function updateButton(){
  const source=$('sourceMode').value;
  $('analyze').textContent=state.running?'Stop':source==='camera'?'Start camera':source==='video'?'Analyze video':'Analyze image';
  $('analyze').classList.toggle('stop',state.running);
  $('analyze').disabled=state.busy||(!state.running&&(!state.model||(source!=='camera'&&!state.file)));
  $('clearLog').disabled=state.running||!state.logs.length;
}
function stop(){
  state.generation++;state.running=false;state.controller?.abort();state.controller=null;
  $('sourceVideo').pause();
  if(state.stream){state.stream.getTracks().forEach(t=>t.stop());state.stream=null;$('sourceVideo').srcObject=null;}
  updateButton();
}
async function api(url,options={}){
  const response=await fetch(url,options);let result;
  try{result=await response.json();}catch{throw new Error('The server returned an unreadable response. Check the Python window.');}
  if(!response.ok)throw new Error(typeof result.detail==='string'?result.detail:'Request failed. Check the Python window.');
  return result;
}
function hydrate(payload){
  if(!payload.loaded||!payload.model)return;
  state.model=payload.model;$('confidence').value=state.model.profile.confidence;
  $('modelStatus').textContent=state.model.pipeline
    ? `Model ready${state.model.classifier_loaded?' · detector and fertility classifier':' · detector only'}.`
    : 'Legacy model loaded. Its labels are experimental; use the two-stage deployment ZIP for the new pipeline.';
  $('modelStatus').classList.remove('error');
  status('Choose a source and click Analyze.');updateButton();
}
function resetMedia(resetInput=true){
  stop();state.file=null;clearResult();$('setupConfirmed').checked=false;
  if(state.url){URL.revokeObjectURL(state.url);state.url=null;}
  $('sourceImage').removeAttribute('src');$('sourceImage').hidden=true;
  $('sourceVideo').removeAttribute('src');$('sourceVideo').load();$('sourceVideo').hidden=true;
  $('sourcePreview').hidden=true;if(resetInput)$('mediaFile').value='';
}
$('sourceMode').onchange=()=>{
  resetMedia();const mode=$('sourceMode').value;
  $('mediaFile').hidden=mode==='camera';$('mediaLabel').hidden=mode==='camera';
  $('mediaFile').accept=mode==='video'?'video/*':'image/*';
  $('mediaLabel').textContent=mode==='video'?'Choose a video':'Choose an image';
  status(mode==='camera'?'Click Start camera and allow camera access.':'Choose a file to inspect.');updateButton();
};
$('captureMode').onchange=()=>{
  stop();clearResult();$('setupConfirmed').checked=false;
  const tray=$('captureMode').value==='tray';$('experimentalTray').checked=false; $('experimentalLabel').hidden=!tray; $('confirmationLabel').hidden=tray;
  $('modeHint').textContent=tray
    ? 'Tray mode detects eggs. Optional fertility predictions are experimental and require candling confirmation.'
    : 'Use one fully visible egg at a fixed candling station.';
  status('Capture mode changed. Analyze again.');
};
$('mediaFile').onchange=async()=>{
  const file=$('mediaFile').files[0];if(!file)return;
  resetMedia(false);state.file=file;state.url=URL.createObjectURL(file);
  const generation=state.generation;$('sourcePreview').hidden=false;$('sourcePreview').open=true;
  try{
    if($('sourceMode').value==='image'){
      $('sourceImage').src=state.url;await $('sourceImage').decode();
      if(generation!==state.generation)return;$('sourceImage').hidden=false;
    }else{
      const video=$('sourceVideo');video.src=state.url;video.hidden=false;video.controls=true;video.load();
      await new Promise((resolve,reject)=>{video.onloadedmetadata=resolve;video.onerror=()=>reject(new Error('This video cannot be opened. Try an MP4 or WebM file.'));});
      if(generation!==state.generation)return;
    }
    status('Source ready. Confirm the candling setup if applicable, then analyze.');
  }catch(error){if(generation===state.generation){state.file=null;status(error.message,true);}}
  updateButton();
};
async function sampledImage(){
  if($('sourceMode').value==='image')return {blob:state.file,captured_at_utc:null};
  const video=$('sourceVideo');const w=video.videoWidth,h=video.videoHeight;
  if(!w||!h)throw new Error('No camera/video frame is available yet.');
  const scale=Math.min(1,1920/Math.max(w,h));const canvas=$('captureCanvas');
  canvas.width=Math.round(w*scale);canvas.height=Math.round(h*scale);
  const captured_at_utc=new Date().toISOString();
  canvas.getContext('2d').drawImage(video,0,0,canvas.width,canvas.height);
  return new Promise((resolve,reject)=>canvas.toBlob(blob=>blob?resolve({blob,captured_at_utc}):reject(new Error('Could not capture the frame.')),'image/jpeg',.95));
}
function showResult(frame){
  const url=frame.annotated_jpeg?'data:image/jpeg;base64,'+frame.annotated_jpeg:null;
  if(url){$('resultImage').src=url;$('resultImage').hidden=false;$('saveResult').href=url;$('saveResult').hidden=false;}
  $('resultTitle').textContent=frame.total===0?'No eggs detected':frame.total===1?'1 egg detected':`${frame.total} eggs detected`;
  const c=frame.counts||{};
  $('counts').textContent=state.model.pipeline
    ? `Fertile: ${c.Fertile||0} · Infertile: ${c.Infertile||0} · Unable to assess: ${c['Unable to assess']||0}`
    : Object.entries(c).map(([label,n])=>`${label}: ${n}`).join(' · ');
  const notes=[...new Set(frame.detections.flatMap(d=>[...(d.assessment_warnings||[]),...(d.assessment_issues||[])]))];
  if(frame.experimental_tray_classification)notes.unshift('EXPERIMENTAL tray classifications: not validated on trays.');
  else if(frame.capture_mode==='tray'&&state.model.pipeline)notes.unshift('Tray fertility classification is off.');
  if(!frame.total)notes.unshift('No detection does not mean the tray is empty.');
  if(frame.invalid_boxes_discarded)notes.push(`${frame.invalid_boxes_discarded} invalid box(es) excluded.`);
  $('resultNotes').textContent=notes.slice(0,3).join(' ');
  $('sourcePreview').open=false;
}
async function inspect(generation){
  const sample=await sampledImage();const blob=sample.blob;if(generation!==state.generation)return;
  const form=new FormData();form.append('image',blob,state.file?.name||'frame.jpg');
  form.append('confidence',$('confidence').value);form.append('capture_mode',$('captureMode').value);
  form.append('setup_confirmed',String($('setupConfirmed').checked));form.append('experimental_tray',String($('experimentalTray').checked));form.append('return_image','true');
  state.controller=new AbortController();
  const frame=await api('/api/predict',{method:'POST',body:form,signal:state.controller.signal});
  if(generation!==state.generation)return;frame.captured_at_utc=sample.captured_at_utc;recordFrame(frame);showResult(frame);status('Analysis complete. Results are model predictions.');
}
$('analyze').onclick=async()=>{
  if(state.running){stop();status('Stopped. The last analyzed frame is shown.');return;}
  state.running=true;state.runId=new Date().toISOString()+'-'+String(state.generation+1);const generation=++state.generation;updateButton();
  try{
    const mode=$('sourceMode').value;const video=$('sourceVideo');
    if(mode==='video'){await analyzeVideo(generation);return;}
    if(mode==='camera'){
      if(!navigator.mediaDevices?.getUserMedia)throw new Error('Camera access requires HTTPS, or localhost for local testing.');
      const stream=await navigator.mediaDevices.getUserMedia({video:{width:{ideal:1920},height:{ideal:1080}},audio:false});
      if(generation!==state.generation){stream.getTracks().forEach(t=>t.stop());return;}
      state.stream=stream;video.srcObject=stream;video.hidden=false;video.controls=false;
      $('sourcePreview').hidden=false;await video.play();
    }else if(mode==='video'){
      video.controls=true;if(video.ended)video.currentTime=0;await video.play();
    }
    do{
      if(generation!==state.generation)break;
      status('Analyzing…');await inspect(generation);
      if(mode==='image'||(mode==='video'&&video.ended))break;
      await new Promise(resolve=>setTimeout(resolve,120));
    }while(state.running&&generation===state.generation);
  }catch(error){if(generation===state.generation&&error.name!=='AbortError')status(error.message,true);}
  finally{if(generation===state.generation){stop();}}
};
window.addEventListener('pagehide',()=>{stop();if(state.url)URL.revokeObjectURL(state.url);});
api('/api/status').then(payload=>{if(payload.loaded)hydrate(payload);else status('Models are not ready. Check the server startup log.');})
  .catch(()=>status('Server unavailable. Refresh after startup finishes.',true));

$('experimentalTray').onchange=()=>{
  stop();clearResult();$('setupConfirmed').checked=false;
  $('confirmationLabel').hidden=$('captureMode').value==='tray'&&!$('experimentalTray').checked;
  status($('experimentalTray').checked?'Experimental tray predictions enabled. Confirm that the eggs are candled before analysis.':'Tray fertility classification is off.');
};
function csvValue(value){
  let text=String(value??'');
  if(/^[=+@\-\t\r]/.test(text))text="'"+text;
  return '"'+text.replaceAll('"','""')+'"';
}
function buildCsv(rows){
  if(!rows.length)return '';
  const keys=Object.keys(rows[0]);
  return '\ufeff'+[keys.map(csvValue).join(','),...rows.map(row=>keys.map(k=>csvValue(row[k])).join(','))].join('\r\n');
}
function recordFrame(frame){
  const c=frame.counts||{};
  state.logs.push({run_id:state.runId,frame_number:state.logs.length+1,source:$('sourceMode').value,
    source_name:state.file?.name||'camera',source_frame_number:frame.source_frame_number??'',
    processed_at_utc:frame.processed_at_utc||new Date().toISOString(),captured_at_utc:frame.captured_at_utc||'',
    video_time_seconds:frame.video_time_seconds??'',video_timestamp_basis:frame.video_timestamp_basis||'',
    capture_mode:frame.capture_mode||$('captureMode').value,eggs:frame.total,
    fertile:c.Fertile||0,infertile:c.Infertile||0,unable_to_assess:c['Unable to assess']||0,
    experimental_tray:Boolean(frame.experimental_tray_classification),model:state.model?.name||'',
    egg_results:JSON.stringify(frame.detections.map((d,i)=>({egg_in_frame:d.egg_index??i+1,
      label:d.label,detector_score:d.confidence,fertility_score:d.fertility_confidence??null,
      fertility_status:d.fertility_status||'unassessed',experimental:Boolean(d.experimental),box:d.box,
      reasons:d.assessment_issues||[]})))});
  $('logRows').replaceChildren();
  for(const row of state.logs.slice(-8)){
    const tr=document.createElement('tr');
    for(const value of [row.frame_number,row.processed_at_utc.slice(11,23),row.video_time_seconds===''?'—':Number(row.video_time_seconds).toFixed(3)+' s',row.eggs,row.fertile,row.infertile,row.unable_to_assess]){
      const td=document.createElement('td');td.textContent=String(value);tr.append(td);
    }
    $('logRows').append(tr);
  }
  $('logInfo').textContent=`${state.logs.length} analyzed frame(s) logged, including zero-egg frames. Latest processing time: ${state.logs.at(-1).processed_at_utc}. Egg numbers reset within each frame; they are not tracked identities.`;
  $('downloadLog').disabled=false;$('clearLog').disabled=state.running;
}
$('downloadLog').onclick=()=>{
  const blob=new Blob([buildCsv(state.logs)],{type:'text/csv;charset=utf-8'});
  const url=URL.createObjectURL(blob);const link=document.createElement('a');link.href=url;link.download='eggscope_frame_log.csv';
  document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
};
$('clearLog').onclick=()=>{
  if(state.running)return;state.logs=[];$('logRows').replaceChildren();$('downloadLog').disabled=true;$('clearLog').disabled=true;
  $('logInfo').textContent='Log cleared. Download your CSV before closing or refreshing this page.';
};
async function analyzeVideo(generation){
  const form=new FormData();form.append('video',state.file,state.file.name);
  form.append('confidence',$('confidence').value);form.append('capture_mode',$('captureMode').value);
  form.append('setup_confirmed',String($('setupConfirmed').checked));
  form.append('experimental_tray',String($('experimentalTray').checked));
  state.controller=new AbortController();status('Uploading video. Every decoded frame will be analyzed in order…');
  const response=await fetch('/api/video/predict',{method:'POST',body:form,signal:state.controller.signal});
  if(!response.ok){const error=await response.json();throw new Error(error.detail||'Video analysis failed.');}
  const reader=response.body.getReader(),decoder=new TextDecoder();let buffer='',total=null,complete=false;
  function packet(line){
    if(!line.trim()||generation!==state.generation)return;
    const event=JSON.parse(line);
    if(event.type==='error')throw new Error(event.detail||event.message||'Video processing stopped.');
    if(event.type==='start')total=event.reported_total_frames;
    if(event.type==='frame'){
      recordFrame(event.frame);showResult(event.frame);
      status(`Analyzed video frame ${event.frame.source_frame_number}${total?' / '+total:''}. Processing every decoded frame.`);
    }
    if(event.type==='complete'){
      complete=true;
      status(event.reported_count_matches===false
        ? `Processed ${event.frames_processed} frames; decoder reported ${total}. The video may be incomplete. Download the log and check the file.`
        : `Finished: ${event.frames_processed} video frames analyzed. Download the CSV log.`,event.reported_count_matches===false);
    }
  }
  try{
    while(generation===state.generation){
      const {value,done}=await reader.read();
      if(done){buffer+=decoder.decode();if(buffer.trim())packet(buffer);break;}
      buffer+=decoder.decode(value,{stream:true});
      let newline;while((newline=buffer.indexOf('\n'))>=0){const line=buffer.slice(0,newline);buffer=buffer.slice(newline+1);packet(line);}
    }
    if(generation===state.generation&&!complete)throw new Error('Video stream ended early. The CSV contains only the frames analyzed so far.');
  }finally{await reader.cancel().catch(()=>{});reader.releaseLock();}
}

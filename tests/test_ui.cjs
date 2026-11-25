// UI flow check with mocked DOM/API only; no real inference or camera test.
const test=require('node:test');const assert=require('node:assert/strict');
const fs=require('node:fs');const vm=require('node:vm');const path=require('node:path');
test('prototype loads models, preserves image selection, submits capture flags and displays results',async()=>{
  const elements={};
  function element(id){return elements[id]||={
    value:({sourceMode:'image',captureMode:'single',confidence:'.25'})[id]||'',
    files:[],checked:false,hidden:false,disabled:false,textContent:'',
    classList:{toggle(){},remove(){}},removeAttribute(){},pause(){},load(){},
    async decode(){},async play(){},children:[],append(child){this.children.push(child);},replaceChildren(){this.children=[];},click(){},remove(){},
  };}
  let lastForm;
  const model={pipeline:true,classifier_loaded:true,profile:{confidence:.25}};
  const fetch=async(url,options={})=>({ok:true,body:new ReadableStream({start(controller){
    const frame=(index,total)=>({type:'frame',frame:{source_frame_number:index,video_time_seconds:(index-1)/10,processed_at_utc:'2026-11-23T01:00:00Z',total,capture_mode:'tray',counts:{'Unable to assess':total},detections:[],experimental_tray_classification:false}});
    const text=[{type:'start',reported_total_frames:2},frame(1,0),frame(2,2),{type:'complete',frames_processed:2,reported_count_matches:true}].map(x=>JSON.stringify(x)+'\n').join('');
    controller.enqueue(new TextEncoder().encode(text.slice(0,35)));controller.enqueue(new TextEncoder().encode(text.slice(35)));controller.close();
  }}),json:async()=>{
    if(url==='/api/status')return {loaded:true,model};
    if(url==='/api/artifacts/upload')return {id:'fixture',candidates:[{id:'detector',format:'pt'}]};
    if(url==='/api/model/load')return {loaded:true,model};
    if(url==='/api/predict'){
      lastForm=options.body;
      return {total:1,counts:{Fertile:1,Infertile:0,'Unable to assess':0},capture_mode:'single',
        annotated_jpeg:'TEST_FIXTURE',detections:[{label:'Fertile',assessment_issues:[]}]};
    }
    throw Error('Unexpected request '+url);
  }});
  const context={document:{getElementById:element,createElement:tag=>element('created-'+tag+'-'+Math.random()),body:element('body')},window:{addEventListener(){}},fetch,
    FormData,Blob,File,AbortController,URL:{createObjectURL(){return 'blob:fixture';},revokeObjectURL(){}},
    setTimeout,console,TextDecoder};
  vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../eggscope/static/app.js'),'utf8'),context);
  await new Promise(resolve=>setTimeout(resolve,0));
  assert.match(element('modelStatus').textContent,/detector and fertility classifier/);
  element('mediaFile').files=[new File(['fixture'],'egg.jpg',{type:'image/jpeg'})];
  element('mediaFile').value='egg.jpg';
  await element('mediaFile').onchange();
  assert.equal(element('mediaFile').value,'egg.jpg');
  assert.equal(element('analyze').disabled,false);
  element('setupConfirmed').checked=true;
  await element('analyze').onclick();
  assert.equal(lastForm.get('setup_confirmed'),'true');
  assert.equal(lastForm.get('capture_mode'),'single');
  assert.equal(lastForm.get('return_image'),'true');
  assert.equal(element('resultTitle').textContent,'1 egg detected');
  assert.match(element('counts').textContent,/Fertile: 1/);
  assert.equal(element('saveResult').hidden,false);
  assert.match(element('logInfo').textContent,/1 analyzed frame/);
  assert.equal(element('downloadLog').disabled,false);
  const csv=vm.runInNewContext("buildCsv([{source_name:'=formula',processed_at_utc:'2026-11-23T00:00:00Z',eggs:2,labels:'Fertile, Infertile'}])",context);
  assert.match(csv,/'=formula/);assert.match(csv,/2026-11-23T00:00:00Z/);
  assert.match(csv,/Fertile, Infertile/);
  element('captureMode').value='tray';element('captureMode').onchange();
  assert.equal(element('setupConfirmed').checked,false);
  assert.equal(element('confirmationLabel').hidden,true);
  assert.match(element('modeHint').textContent,/experimental/);
  assert.equal(element('resultImage').hidden,true);
  element('sourceMode').value='video';
  await vm.runInNewContext("state.file=new File(['fixture'],'clip.mp4');state.runId='video-test';analyzeVideo(state.generation)",context);
  assert.match(element('logInfo').textContent,/3 analyzed frame/);
  const records=vm.runInNewContext('state.logs',context);assert.equal(records[1].eggs,0);assert.equal(records[2].eggs,2);
  assert.equal(records[1].source_frame_number,1);assert.equal(records[2].video_time_seconds,.1);
  assert.match(element('status').textContent,/2 video frames analyzed/);
});

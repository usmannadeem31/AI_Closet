/* Fixed-person virtual try-on. All inference stays on the Ubuntu host. */
let tryonBottomSelection=null;
let tryonSelection=null, tryonJobId=null, tryonPolling=false, tryonActive=false;
function selectTryon(payload, title, imageUrl){
 if(tryonActive){message('tryon-error','Wait for the current preview to finish.');return;}
 tryonSelection=payload;
 if(!payload.wardrobe_id)$('tryon-wardrobe').value='';
 if(!payload.image)$('tryon-upload').value='';
 $('tryon-status').textContent='Ready to generate a preview.';
 $('tryon-garment').src=profileUrl(imageUrl);$('tryon-garment').hidden=false;
 $('tryon-garment-title').textContent=title;
 $('tryon-result').hidden=true;$('tryon-empty').hidden=false;
 $('tryon-download').hidden=true;$('tryon-details').textContent='';
 message('tryon-error','');message('tryon-note','');
}
function useLibraryTryon(item){
 navigate('tryon');
 if(['Jeans','Trousers','Shorts','Track Pants'].includes(item.article_type))selectTryonBottom({library_id:item.id},item.title,'/api/library/'+item.id+'/image');
 else selectTryon({library_id:item.id},item.title,'/api/library/'+item.id+'/image');
}
function renderTryonJob(job){
 if(!job)return;
 tryonJobId=job.id;
 tryonActive=['queued','loading','generating'].includes(job.state);
 $('tryon-generate').disabled=tryonActive;
 for(const id of ['tryon-upload','tryon-sample','tryon-wardrobe','tryon-demo','tryon-bottom-upload','tryon-bottom-wardrobe','tryon-bottom-clear'])$(id).disabled=tryonActive;
 const labels={queued:'Preparing your preview…',loading:'Loading the image model. This can take a moment…',generating:'Dressing the model…',done:job.cached?'Saved preview ready.':'Preview ready.',failed:'Preview could not finish.'};
 $('tryon-status').textContent=labels[job.state]||'';
 $('tryon-generate').textContent=tryonActive?'Generating preview…':'Generate preview';
 message('tryon-note',job.warning||'','notice');
 if(job.state==='done'){
  $('tryon-result').src=profileUrl(job.image_url);$('tryon-result').hidden=false;$('tryon-empty').hidden=true;
  $('tryon-download').href=profileUrl(job.image_url);$('tryon-download').hidden=false;
  $('tryon-details').textContent=job.title+' · '+job.seconds+' seconds · AI-generated preview';
 }
 if(job.state==='failed')message('tryon-error',job.error);
}
async function pollTryon(){
 if(tryonPolling)return;
 tryonPolling=true;
 try{
  while(tryonActive&&tryonJobId){
   const id=tryonJobId;
   await new Promise(r=>setTimeout(r,1500));
   const job=await api('/api/tryon/jobs/'+id);
   if(id!==tryonJobId)continue;
   renderTryonJob(job);
  }
  await updateStatus();
 }catch(e){message('tryon-error','Could not check progress. Reopen Virtual try-on to reconnect.');}
 finally{tryonPolling=false;}
}
async function loadTryon(){
 try{
  const status=await api('/api/tryon/status');
  if(!status.installed)message('tryon-error','Try-on needs its local setup. Follow TRYON_README.md, then restart the website.');
  if(status.latest && (!tryonSelection || status.active)){
   renderTryonJob(status.latest);if(tryonActive)pollTryon();
  }
  const records=await api('/api/items');
  const select=$('tryon-wardrobe');const previous=select.value;
  select.replaceChildren(new Option('Choose a saved shirt…',''));
  for(const item of records){
   if(item.has_image&&item.attributes.category==='top'&&['shirt','shirts','t-shirt','tshirt','tshirts','t-shirts','polo','polo shirt'].includes((item.attributes.type||'').toLowerCase())){
    select.append(new Option([item.attributes.color,item.attributes.type].filter(Boolean).join(' '),item.id));
   }
  }
  if([...select.options].some(o=>o.value===previous))select.value=previous;
  const bottoms=$('tryon-bottom-wardrobe');const prevBottom=bottoms.value;
  bottoms.replaceChildren(new Option('Keep the reference jeans',''));
  for(const item of records){
   if(item.has_image&&item.attributes.category==='bottom'&&['jeans','trousers','pants','shorts','chinos','track pants','trackpants'].includes((item.attributes.type||'').toLowerCase()))
    bottoms.append(new Option([item.attributes.color,item.attributes.type].filter(Boolean).join(' '),item.id));
  }
  if([...bottoms.options].some(o=>o.value===prevBottom))bottoms.value=prevBottom;
 }catch(e){message('tryon-error',e.message);}
}
$('tryon-wardrobe').onchange=()=>{
 const el=$('tryon-wardrobe');if(el.value)selectTryon({wardrobe_id:el.value},el.selectedOptions[0].textContent,'/api/items/'+encodeURIComponent(el.value)+'/image');
};
$('tryon-demo').onclick=()=>selectTryon({demo:true},'Demo brown jersey','/api/tryon/demo');
$('tryon-garment').onload=()=>{if(tryonSelection&&Math.min($('tryon-garment').naturalWidth,$('tryon-garment').naturalHeight)<256)message('tryon-note','This small source photo may produce distorted clothing. Try the demo jersey or upload a clear garment photo.','notice');};
$('tryon-sample').onclick=()=>selectTryon({sample:true},'Sample white T-shirt','/api/sample');
$('tryon-upload').onchange=async()=>{
 const file=$('tryon-upload').files[0];if(!file)return;
 if(file.size>8000000){message('tryon-error','Choose a shirt photo under 8 MB.');return;}
 try{
  const data=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=()=>reject(new Error('Could not read the shirt photo.'));reader.readAsDataURL(file)});
  selectTryon({image:data},file.name,data);
 }catch(e){message('tryon-error',e.message);}
};
$('tryon-generate').onclick=async()=>{
 if(tryonActive)return;
 if(!tryonSelection){message('tryon-error','Choose a shirt photo first.');return;}
 $('tryon-generate').disabled=true;message('tryon-error','');
 $('tryon-result').hidden=true;$('tryon-empty').hidden=false;$('tryon-download').hidden=true;
 try{const job=await api('/api/tryon/jobs',{...tryonSelection,bottom:tryonBottomSelection});renderTryonJob(job);updateStatus();if(tryonActive)pollTryon();}
 catch(e){message('tryon-error',e.message);$('tryon-generate').disabled=false;}
};

function selectTryonBottom(payload,title,imageUrl){
 if(tryonActive){message('tryon-error','Wait for the current preview to finish.');return;}
 tryonBottomSelection=payload;
 if(!payload?.wardrobe_id)$('tryon-bottom-wardrobe').value='';
 if(!payload?.image)$('tryon-bottom-upload').value='';
 $('tryon-bottom-figure').hidden=!payload;
 $('tryon-bottom-clear').hidden=!payload;
 if(payload){$('tryon-bottom-garment').src=profileUrl(imageUrl);$('tryon-bottom-title').textContent=title;}
 $('tryon-result').hidden=true;$('tryon-empty').hidden=false;$('tryon-download').hidden=true;
 $('tryon-details').textContent='';$('tryon-status').textContent='Ready to generate a preview.';
 message('tryon-error','');message('tryon-note','');
}
$('tryon-bottom-wardrobe').onchange=()=>{
 const el=$('tryon-bottom-wardrobe');
 if(el.value)selectTryonBottom({wardrobe_id:el.value},el.selectedOptions[0].textContent,'/api/items/'+encodeURIComponent(el.value)+'/image');
 else selectTryonBottom(null);
};
$('tryon-bottom-clear').onclick=()=>selectTryonBottom(null);
$('tryon-bottom-upload').onchange=async()=>{
 const file=$('tryon-bottom-upload').files[0];if(!file)return;
 if(file.size>8000000){message('tryon-error','Choose a bottoms photo under 8 MB.');return;}
 try{
  const data=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=()=>reject(new Error('Could not read the bottoms photo.'));reader.readAsDataURL(file)});
  selectTryonBottom({image:data},file.name,data);
 }catch(e){message('tryon-error',e.message);}
};

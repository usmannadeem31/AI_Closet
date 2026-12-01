/* Profile choice is per browser tab; wardrobe data is scoped on the server. */
let accountState=null, creatingProfile=false;
async function initializeProfiles(){
 const response=await fetch('/api/account');
 if(!response.ok)throw new Error('Could not load profiles. Refresh the page.');
 accountState=await response.json();
 if(!accountState.profiles.some(p=>p.id===activeProfile))activeProfile='default';
 sessionStorage.setItem('closet-profile',activeProfile);
 if(activeProfile==='default'&&!sessionStorage.getItem(chatStorageKey())&&sessionStorage.getItem('closet-chat')){
  sessionStorage.setItem(chatStorageKey(),sessionStorage.getItem('closet-chat'));sessionStorage.removeItem('closet-chat');
 }
 renderProfiles();
}
function renderProfiles(){
 const select=$('profile-select');select.replaceChildren();
 for(const p of accountState.profiles)select.append(new Option(p.name,p.id));
 select.value=activeProfile;
 $('profile-plan').textContent=accountState.plans[accountState.plan].name+' demo · '+accountState.profiles.length+' / '+accountState.plans[accountState.plan].profiles+' profiles';
 $('plan-cards').replaceChildren();
 for(const [key,plan] of Object.entries(accountState.plans)){
  const card=document.createElement('article');card.className='plan-card'+(key===accountState.plan?' selected':'');
  const title=document.createElement('h3');title.textContent=plan.name;
  const price=document.createElement('div');price.className='plan-price';price.textContent='$'+plan.price_usd.toFixed(2);const unit=document.createElement('small');unit.textContent=' / month';price.append(unit);
  const count=document.createElement('p');count.className='hint';count.textContent=plan.profiles+' profile'+(plan.profiles>1?'s':'');
  const button=document.createElement('button');button.type='button';button.className='btn secondary';button.textContent=key===accountState.plan?'Selected':'Try '+plan.name;button.disabled=key===accountState.plan;
  button.onclick=async()=>{button.disabled=true;try{accountState=await api('/api/account/plan',{plan:key});renderProfiles();message('profile-message','Demo plan updated. No payment was made.','success')}catch(e){message('profile-message',e.message);button.disabled=false}};
  card.append(title,price,count,button);$('plan-cards').append(card);
 }
 $('new-profile').disabled=accountState.profiles.length>=accountState.plans[accountState.plan].profiles;
}
function profileForm(isNew=false){
 creatingProfile=isNew;
 const current=isNew?{name:'',preferences:{}}:accountState.profiles.find(p=>p.id===activeProfile);
 $('profile-form-title').textContent=isNew?'Create a profile':'Edit '+current.name;
 $('profile-name').value=current.name;
 for(const key of ['style','sizes','clothing'])$('profile-'+key).value=current.preferences[key]||(key==='clothing'?'any':'');
 $('profile-budget').value=current.preferences.budget_usd||'';
 $('save-profile').textContent=isNew?'Create profile':'Save profile';$('cancel-new-profile').hidden=!isNew;
 message('profile-message','');
}
function switchProfile(pid){
 sessionStorage.setItem('closet-profile',pid);
 const u=new URL(location.href);u.searchParams.set('profile',pid);location.assign(u.href);
}
$('profile-select').onchange=()=>switchProfile($('profile-select').value);
$('manage-profiles').onclick=()=>{profileForm();$('profile-dialog').showModal()};
$('close-profiles').onclick=()=>$('profile-dialog').close();
$('new-profile').onclick=()=>profileForm(true);
$('cancel-new-profile').onclick=()=>profileForm();
$('profile-form').onsubmit=async e=>{
 e.preventDefault();const button=$('save-profile');button.disabled=true;
 try{
  const body={name:$('profile-name').value,clothing:$('profile-clothing').value,style:$('profile-style').value,sizes:$('profile-sizes').value,budget_usd:$('profile-budget').value?Number($('profile-budget').value):null};
  const result=await api(creatingProfile?'/api/profiles':'/api/profiles/'+activeProfile,body,creatingProfile?'POST':'PATCH');
  if(creatingProfile){switchProfile(result.id);return;}
  accountState=await api('/api/account');renderProfiles();profileForm();message('profile-message','Profile saved. New AI requests will use these preferences.','success');
 }catch(e){message('profile-message',e.message)}finally{button.disabled=false}
};

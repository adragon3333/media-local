// TikTok channel scan: grid of covers, filter/sort, quick + range selection, sticky action bar.
let channelId=localStorage.getItem('tiktok-channel-id'),channelData=null,channelSelection=new Set(),channelFilter='all',channelSort='new',channelQuery='',channelPage=60,channelLast=null,channelUser='';
const q=s=>document.querySelector(s);
const channelBox=q('#channel-box'),channelInput=q('#channel-url'),cards=new Map();
const RUNNING=['scanning','downloading','packing'];
const compactNum=new Intl.NumberFormat('vi',{notation:'compact',maximumFractionDigits:1});
const isPhotoSkip=v=>v.status==='error'&&/Bài ảnh/i.test(v.detail||'');
const ST={ready:['',''],queued:['Đang chờ','wait'],downloading:['Đang tải','dl'],processing:['Đang ghép','dl'],done:['✓ Đã tải','ok'],error:['Lỗi','err'],cancelled:['Đã dừng','wait']};

async function channelAction(path,data){try{showError('');return await request(path,data)}catch(e){showError(e.message);throw e}}
function openChannel(scroll=true){channelBox.hidden=false;if(scroll)channelBox.scrollIntoView({block:'start',behavior:'smooth'})}

q('#channel-form').onsubmit=async e=>{e.preventDefault();syncChannelClear();try{const r=await channelAction('/api/channel-scan',{url:channelInput.value.trim()});channelId=r.id;localStorage.setItem('tiktok-channel-id',channelId);channelSelection.clear();channelData=null;channelPage=60;channelLast=null;for(const c of cards.values())c.remove();cards.clear();await updateChannel()}catch{}};
function resetChannelView(){localStorage.removeItem('tiktok-channel-id');channelId=null;channelData=null;channelSelection.clear();channelLast=null;channelPage=60;for(const c of cards.values())c.remove();cards.clear();channelInput.value='';renderChannel()}
// Paste a profile link → scan right away. Empty the field → back to a clean state.
const channelRunning=()=>channelData&&RUNNING.includes(channelData.status);
function syncChannelClear(){q('#channel-clear-url').hidden=!channelInput.value}
channelInput.addEventListener('paste',()=>setTimeout(()=>{syncChannelClear();const v=channelInput.value.trim();if(!v)return;if(!isChannelUrl(v)){showError('Đây không phải link kênh TikTok. Dán link dạng https://www.tiktok.com/@tenkenh');return}if(channelRunning()){showError('Kênh khác đang quét / tải. Hãy dừng trước khi quét kênh mới.');return}q('#channel-form').requestSubmit()},0));
channelInput.addEventListener('input',()=>{syncChannelClear();if(channelInput.value.trim())return;showError('');if(!channelRunning())resetChannelView()});
q('#channel-clear-url').onclick=()=>{if(channelRunning()){showError('Kênh đang quét / tải. Hãy bấm Dừng trước khi làm mới.');return}channelInput.value='';syncChannelClear();showError('');resetChannelView();channelInput.focus()};
q('#channel-forget').onclick=async()=>{if(!channelData||!confirm('Xóa kết quả quét kênh @'+channelData.user+'? Video và file ZIP đã tải vẫn được giữ trong thư mục.'))return;try{await channelAction('/api/channel-clear',{id:channelId});resetChannelView();channelBox.hidden=true}catch{}};
q('#channel-stop').onclick=async()=>{try{await channelAction('/api/channel-stop',{id:channelId});await updateChannel()}catch{}};
q('#channel-folder').onclick=async()=>{try{await request('/api/open-folder',{})}catch(e){showError(e.message)}};
q('#channel-download').onclick=async()=>{try{await channelAction('/api/channel-download',{id:channelId,ids:[...channelSelection]});await updateChannel()}catch{}};
q('#channel-clear-sel').onclick=()=>{channelSelection.clear();renderChannel()};
q('#channel-retry').onclick=async()=>{const ids=channelData.entries.filter(v=>v.status==='error'&&!isPhotoSkip(v)).map(v=>v.id);channelSelection=new Set(ids);try{await channelAction('/api/channel-download',{id:channelId,ids});await updateChannel()}catch{renderChannel()}};
q('#channel-search').oninput=e=>{channelQuery=e.target.value.trim().toLowerCase();channelPage=60;renderChannel()};
q('#channel-sort').onchange=e=>{channelSort=e.target.value;renderChannel()};
q('#channel-more').onclick=()=>{channelPage+=60;renderChannel()};
q('#channel-filter').onclick=e=>{const b=e.target.closest('[data-filter]');if(!b)return;channelFilter=b.dataset.filter;channelPage=60;for(const x of q('#channel-filter').children)x.setAttribute('aria-pressed',x===b);renderChannel()};
q('#channel-all').onchange=e=>{const ids=visibleEntries().map(v=>v.id);for(const id of ids)e.target.checked?channelSelection.add(id):channelSelection.delete(id);renderChannel()};
q('#channel-newest').onclick=()=>{if(!channelData)return;channelSelection=new Set(channelData.entries.filter(v=>v.status!=='done').slice(0,10).map(v=>v.id));renderChannel()};

function visibleEntries(){if(!channelData)return[];let list=channelData.entries.slice();
  if(channelFilter==='todo')list=list.filter(v=>!['done','error'].includes(v.status));
  else if(channelFilter==='done')list=list.filter(v=>v.status==='done');
  else if(channelFilter==='error')list=list.filter(v=>v.status==='error');
  if(channelQuery)list=list.filter(v=>(v.title||'').toLowerCase().includes(channelQuery));
  if(channelSort==='old')list.reverse();
  else if(channelSort==='views')list.sort((a,b)=>(b.views??-1)-(a.views??-1));
  return list}

function toggleEntry(id,shift){const list=visibleEntries().map(v=>v.id);
  if(shift&&channelLast&&list.includes(channelLast)){const a=list.indexOf(channelLast),b=list.indexOf(id);const[lo,hi]=a<b?[a,b]:[b,a];for(const x of list.slice(lo,hi+1))channelSelection.add(x)}
  else channelSelection.has(id)?channelSelection.delete(id):channelSelection.add(id);
  channelLast=id;renderChannel()}

function makeCard(v){const card=el('label',null,'vcard');card.dataset.id=v.id;
  const thumb=el('span',null,'vthumb');
  if(v.thumbnail){const img=el('img');img.src=v.thumbnail;img.alt='';img.loading='lazy';img.referrerPolicy='no-referrer';img.onerror=()=>img.remove();thumb.append(img)}
  thumb.insertAdjacentHTML('afterbegin','<svg class="vph" width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="3" width="18" height="18" rx="3"/><path d="m10 8 6 4-6 4z"/></svg>');
  const check=el('span',null,'vcheck'),cb=el('input');cb.type='checkbox';cb.setAttribute('aria-label','Chọn '+v.title);check.append(cb);thumb.append(check);
  if(v.duration)thumb.append(el('span',duration(v.duration),'vdur'));
  const st=el('span',null,'vstatus');st.append(el('span',null,'vst-label'),el('span',null,'vbar'));st.querySelector('.vbar').append(el('span'));thumb.append(st);
  card.append(thumb,el('span',v.title,'vtitle'));
  const meta=[];if(Number.isFinite(v.views))meta.push(compactNum.format(v.views)+' lượt xem');if(v.timestamp)meta.push(new Date(v.timestamp*1000).toLocaleDateString('vi'));if(meta.length)card.append(el('span',meta.join(' · '),'vmeta'));
  card.onclick=e=>{e.preventDefault();if(card.classList.contains('is-locked'))return;toggleEntry(v.id,e.shiftKey)};
  return card}

function updateCard(card,v,locked){const sel=channelSelection.has(v.id);card.classList.toggle('is-selected',sel);card.classList.toggle('is-locked',locked);card.querySelector('input').checked=sel;card.querySelector('input').disabled=locked;
  const st=card.querySelector('.vstatus');let[label,kind]=ST[v.status]||[v.status,'wait'];
  if(isPhotoSkip(v)){label='Bài ảnh · bỏ qua';kind='skip'}else if(v.status==='error')label='Lỗi · có thể thử lại';
  if(v.status==='downloading')label+=' '+(v.percent||0)+'%';
  st.hidden=!label;st.className='vstatus '+kind;st.querySelector('.vst-label').textContent=label;st.querySelector('.vbar span').style.width=(v.status==='done'||v.status==='error'?100:v.status==='processing'?100:v.percent||0)+'%';card.title=v.detail||v.title}

function renderChannel(){const d=channelData;q('#channel-empty').hidden=!!d;q('#channel-results').hidden=!d;if(!d)return;
  const running=RUNNING.includes(d.status),scanning=d.status==='scanning',busy=['downloading','packing'].includes(d.status);
  q('#channel-scan').disabled=running;q('#channel-forget').disabled=running;
  q('#channel-user').textContent='@'+d.user;q('#channel-avatar').textContent=(d.user||'@').charAt(0).toUpperCase();q('#channel-progress').textContent=d.detail||'';
  const done=d.entries.filter(v=>v.status==='done').length,errs=d.entries.filter(v=>v.status==='error'),realErr=errs.filter(v=>!isPhotoSkip(v)).length;
  q('#ch-found').textContent=d.entries.length;q('#ch-done').textContent=done;q('#ch-err').textContent=errs.length;q('#channel-scanbar').hidden=!scanning;
  // grid
  const list=visibleEntries(),shown=list.slice(0,channelPage),grid=q('#channel-list'),ids=new Set(d.entries.map(v=>v.id));
  for(const[id,c]of cards)if(!ids.has(id)){c.remove();cards.delete(id)}
  const want=new Set(shown.map(v=>v.id));
  for(const c of grid.children)c.hidden=!want.has(c.dataset.id);
  // Move nodes only when out of place, so cards don't re-animate on every poll.
  shown.forEach((v,i)=>{let c=cards.get(v.id);if(!c){c=makeCard(v);cards.set(v.id,c)}updateCard(c,v,busy);c.hidden=false;if(grid.children[i]!==c)grid.insertBefore(c,grid.children[i]||null)});
  if(!shown.length&&!scanning){if(!q('#channel-none')){const n=el('p',channelQuery?'Không có bài nào khớp tìm kiếm.':'Không có bài nào trong mục này.','muted channel-none');n.id='channel-none';grid.after(n)}q('#channel-none').hidden=false}else if(q('#channel-none'))q('#channel-none').hidden=true;
  q('#channel-more').hidden=list.length<=channelPage;q('#channel-more').textContent='Hiện thêm · còn '+(list.length-channelPage)+' bài';
  const visIds=list.map(v=>v.id),selVis=visIds.filter(id=>channelSelection.has(id)).length;
  q('#channel-all').checked=!!visIds.length&&selVis===visIds.length;q('#channel-all').indeterminate=selVis>0&&selVis<visIds.length;q('#channel-all').disabled=busy;q('#channel-newest').disabled=busy;
  // action bar
  const n=channelSelection.size,bar=q('#channel-bar'),dl=q('#channel-download');
  bar.classList.toggle('is-busy',busy);q('#channel-stop').hidden=!running;q('#channel-stop').textContent=scanning?'Dừng quét':'Dừng tải';
  q('#channel-track').hidden=!busy;q('#channel-clear-sel').hidden=busy||!n;
  if(busy){const sel=(d.selected||[]).map(id=>d.entries.find(v=>v.id===id)).filter(Boolean);const fin=sel.filter(v=>['done','error','cancelled'].includes(v.status)).length;const pct=sel.length?Math.round(sel.reduce((a,v)=>a+(['done','error'].includes(v.status)?100:v.percent||0),0)/sel.length):0;
    q('#channel-count').textContent=d.status==='packing'?'Đang đóng gói ZIP…':'Đang tải '+fin+' / '+sel.length+' video';q('#channel-sub').textContent=d.detail||'';q('#channel-fill').style.width=pct+'%';dl.hidden=true;q('#channel-retry').hidden=true}
  else{dl.hidden=false;q('#channel-count').textContent=n?'Đã chọn '+n+' / '+d.entries.length+' bài':(scanning?'Đang quét… có thể chọn trước':done?'Xong '+done+' / '+d.entries.length+' bài':'Chưa chọn bài nào');
    q('#channel-sub').textContent=realErr&&!n?realErr+' video lỗi · các video đã xong sẽ được bỏ qua khi thử lại':'Video lưu trong thư mục ứng dụng · gom ZIP 100 video / file';
    dl.disabled=scanning||!n;dl.textContent=scanning?'Chờ quét xong…':n?'Tải '+n+' video':'Chọn video để tải';
    q('#channel-retry').hidden=scanning||!realErr;q('#channel-retry').textContent='Thử lại '+realErr+' lỗi'}
  const zips=q('#channel-zips');const sig=JSON.stringify(d.archives||[]);if(zips.dataset.sig!==sig){zips.dataset.sig=sig;zips.replaceChildren();for(const[i,url]of(d.archives||[]).entries()){const a=el('a',(d.archives.length>1?'Lưu ZIP '+(i+1):'Lưu ZIP'),'save');a.href=url;a.download='';zips.append(a)}}}

async function updateChannel(){if(!channelId)return;try{channelData=await request('/api/channel/'+channelId);if(!channelInput.value&&document.activeElement!==channelInput){channelInput.value=channelData.url||'';syncChannelClear()}if(RUNNING.includes(channelData.status)&&channelBox.hidden)openChannel(false);renderChannel()}catch(e){if(!channelData){localStorage.removeItem('tiktok-channel-id');channelId=null}}}
updateChannel();setInterval(updateChannel,2000);renderChannel();

q('#channel-toggle').onclick=()=>{openChannel();channelInput.focus({preventScroll:true})};
q('#nav-channel').onclick=e=>{e.preventDefault();openChannel();channelInput.focus({preventScroll:true})};
// A profile pasted into the main input follows the channel flow automatically.
q('#form').addEventListener('submit',e=>{const v=q('#url').value.trim();if(!isChannelUrl(v))return;e.preventDefault();e.stopImmediatePropagation();openChannel();channelInput.value=new URL(v).href;q('#channel-form').requestSubmit()},true);

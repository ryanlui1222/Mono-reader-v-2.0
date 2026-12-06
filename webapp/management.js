/* 1.03: paged spreadsheet editor. Drafts stay local until explicit save. */
(() => {
 const dialog=document.createElement('dialog');dialog.id='sheetDialog';
 dialog.innerHTML=`<div class="dialogtop"><h2>試算表管理</h2><button type="button" id="sheetClose" aria-label="關閉試算表">✕</button></div>
 <p id="sheetScope" class="small"></p><p class="small">每頁 30 筆，沿用目前篩選。直接編輯儲存格，或勾選多筆後套用同一值；按「儲存本頁變更」才寫入。已讀與收藏各自獨立。</p>
 <fieldset id="sheetControls" style="border:0;padding:0;margin:0"><div class="sheet-tools"><input id="sheetSearch" type="search" aria-label="搜尋管理範圍" placeholder="搜尋目前管理範圍" style="max-width:420px"><button type="button" id="sheetSearchButton">搜尋</button><button type="button" id="sheetReload">重新載入</button><button type="button" id="sheetExport">下載本頁與修改草稿</button></div>
 <div class="sheet-tools"><label for="sheetBulkField">套用至已勾選列</label><select id="sheetBulkField" style="width:auto"></select><span id="sheetBulkValue"></span><button type="button" id="sheetApply">套用值（尚未儲存）</button></div>
 <div class="sheet-scroll"><table class="sheet-grid"><thead id="sheetHead"></thead><tbody id="sheetBody"></tbody></table></div>
 <div class="sheet-tools"><button type="button" id="sheetPrev">← 上一頁</button><span id="sheetPage"></span><button type="button" id="sheetNext">下一頁 →</button><label>跳至 <input id="sheetJump" type="number" min="1" style="display:inline;width:80px"></label><button type="button" id="sheetGo">前往</button></div>
 <div class="sheet-tools"><button type="button" id="sheetSave" class="primary">儲存本頁變更</button><span id="sheetCounts"></span></div>
 <div class="sheet-tools"><label><input id="sheetDeleteConfirm" type="checkbox"> 我確認永久刪除已勾選條目，包括其筆記與已讀紀錄</label><button type="button" id="sheetDelete" disabled>刪除已勾選條目</button></div></fieldset><p id="sheetMessage" role="status" aria-live="polite"></p>`;
 document.body.append(dialog);
 let rows=[],fields=[],url=null,module='',busy=false,changedRemote=false,page=1,pages=1,categories=[];
 const el=id=>document.getElementById(id);
 const labels={...LABELS,read:'已讀',read_at:'標記已讀時間'};
 const choices={...CHOICES,read:['未讀','已讀']};
 const preferred=['title','author','source','category','shelf','stage','saved','read','read_at','notes','summary','url','identifier','published','issue','rating','pubtype'];
 const dirty=()=>rows.some(r=>Object.keys(r.changes).length&&!r.locked);
 const selected=()=>rows.filter(r=>r.selected&&!r.locked);
 const editable=(r,f)=>!r.locked&&(f==='read'?r.original._can_read:r.original._editable.includes(f));
 const original=(r,f)=>f==='read'?!!r.original.read_at:r.original[f]??'';
 const current=(r,f)=>Object.hasOwn(r.changes,f)?r.changes[f]:original(r,f);
 const message=t=>el('sheetMessage').textContent=t;
 function discard(){return !dirty()||confirm('本頁有尚未儲存的變更。放棄這些變更並繼續？')}
 function signalChange(){changedRemote=true;clearCaches();try{localStorage.setItem('monoreader-data-updated',String(Date.now()))}catch(e){}}
 function sync(){
  const n=rows.filter(r=>!r.locked&&Object.keys(r.changes).length).length,sel=selected().length;
  el('sheetCounts').textContent=`${n} 筆待儲存 · ${sel} 筆已勾選`;
  el('sheetSave').disabled=busy||!BOOT.writes||!n;
  el('sheetDelete').disabled=busy||!BOOT.writes||!sel||!el('sheetDeleteConfirm').checked;
  el('sheetApply').disabled=busy||!BOOT.writes||!sel||!el('sheetBulkField').value;
  el('sheetPrev').disabled=busy||page<=1;el('sheetNext').disabled=busy||page>=pages;
 }
 function setBusy(v){busy=v;el('sheetControls').disabled=v;el('sheetClose').disabled=v;sync()}
 function options(f,value){return (choices[f]||[]).map(v=>`<option value="${E(v)}" ${v===value?'selected':''}>${E(v)}</option>`).join('')}
 function valueLabel(f,v){return f==='saved'?(v?'已收藏':'未收藏'):f==='read'?(v?'已讀':'未讀'):String(v)}
 function cell(r,i,f){
  const val=current(r,f),attrs=`class="${Object.hasOwn(r.changes,f)?'sheet-changed':''}" data-row="${i}" data-field="${E(f)}" aria-label="第 ${i+1} 列 ${E(labels[f]||f)}"`;
  if(!editable(r,f)||!BOOT.writes)return `<span class="sheet-readonly">${E(f==='read_at'&&val?new Date(utc(val)).toLocaleString():valueLabel(f,val))}</span>`;
  if(f==='saved'||f==='read')return `<input type="checkbox" ${attrs} ${val?'checked':''}>`;
  if(choices[f])return `<select ${attrs}>${options(f,val)}</select>`;
  if(['notes','summary','title'].includes(f))return `<textarea ${attrs}>${E(val)}</textarea>`;
  return `<input ${attrs} type="text" value="${E(val)}" ${f==='category'?'list="sheetCategories"':''}>`;
 }
 function renderSheet(){
  fields=preferred.filter(f=>f==='read'?rows.some(r=>r.original._can_read):f==='read_at'?rows.some(r=>r.original._can_read):rows.some(r=>r.original._editable.includes(f)||f==='title'||f==='url'));
  el('sheetHead').innerHTML='<tr><th><label style="margin:0"><input type="checkbox" id="sheetSelectAll" aria-label="勾選本頁所有條目"> 本頁條目／結果</label></th>'+fields.map(f=>'<th>'+E(labels[f]||f)+'</th>').join('')+'</tr>';
  el('sheetBody').innerHTML=rows.map((r,i)=>`<tr data-locked="${!!r.locked}"><td><label style="margin:0"><input type="checkbox" data-select="${i}" aria-label="選取 ${E(r.original.title)}" ${r.selected?'checked':''} ${r.locked?'disabled':''}> ${i+1} · ${E(TYPE_LABEL[r.original.type]||r.original.type)}</label><small id="sheetRowStatus${i}">${E(r.status||'')}</small></td>${fields.map(f=>'<td>'+cell(r,i,f)+'</td>').join('')}</tr>`).join('')||'<tr><td>此範圍沒有條目。</td></tr>';
  el('sheetSelectAll').checked=rows.some(r=>!r.locked)&&rows.filter(r=>!r.locked).every(r=>r.selected);
  let list=el('sheetCategories');if(!list){list=document.createElement('datalist');list.id='sheetCategories';dialog.append(list)}
  list.innerHTML=[...new Set([...categories,...rows.map(r=>r.original.category).filter(Boolean)])].map(v=>`<option value="${E(v)}"></option>`).join('');
  const available=fields.filter(f=>f!=='read_at'&&rows.some(r=>editable(r,f)));
  el('sheetBulkField').innerHTML=available.map(f=>`<option value="${E(f)}">${E(labels[f]||f)}</option>`).join('');renderBulkValue();sync();
 }
 function renderBulkValue(){const f=el('sheetBulkField').value;el('sheetBulkValue').innerHTML=choices[f]?`<select id="sheetValue">${options(f,choices[f][0])}</select>`:`<input id="sheetValue" type="text" aria-label="批量套用值" ${f==='category'?'list="sheetCategories"':''}>`}
 function change(r,f,v){if(v===original(r,f))delete r.changes[f];else r.changes[f]=v}
 function parse(f,v){return f==='saved'?v==='已收藏':f==='read'?v==='已讀':v}
 async function fetchSheet(targetPage=page){
  setBusy(true);message('正在讀取完整資料…');url.searchParams.set('page',String(targetPage));
  try{
   const r=await fetch(url.pathname+url.search,{cache:'no-store'});if(r.status===401){expire();return}const b=await r.json();if(!r.ok)throw Error(b.detail||'讀取失敗');
   rows=b.items.map(x=>({original:x,changes:{},selected:false,status:'',locked:false}));page=b.page;pages=Math.max(1,Math.ceil(b.total/b.page_size));
   el('sheetPage').textContent=`第 ${page} / ${pages} 頁 · 共 ${b.total} 筆`;el('sheetJump').value=page;el('sheetJump').max=pages;
   el('sheetDeleteConfirm').checked=false;renderSheet();message(BOOT.writes?'修改先保留在本頁，按儲存才寫入資料庫。':'目前是唯讀模式，請先啟用 ENABLE_WRITES。');
  }catch(e){message(e.message+'；尚未切換頁面，原有草稿仍保留。')}
  finally{setBusy(false)}
 }
 async function open(){
  if(busy)return;module=state.module;changedRemote=false;rows=[];page=1;pages=1;
  url=new URL(endpoint(),location.origin);url.pathname='/api/browse';url.searchParams.set('module',module);url.searchParams.set('sheet','true');url.searchParams.set('refresh','1');
  if(isFolderHome()||isExploreDirectory()){
   url.search='';url.searchParams.set('module',module);url.searchParams.set('sheet','true');url.searchParams.set('refresh','1');url.searchParams.set('tab','管理總覽');
   el('sheetScope').textContent=MODS[module].name+' · 全部條目（包含各資料夾及資源）';
  }else el('sheetScope').textContent=MODS[module].name+' · '+state.tab+(state.sub?' / '+state.sub:'')+(state.bsource?' / '+state.bsource:'')+(state.folder?' / '+state.folder:'')+' · 沿用目前來源、期號與搜尋篩選';
  el('sheetSearch').value=url.searchParams.get('q')||'';renderSheet();dialog.showModal();
  categories=[];fetch('/api/categories?module='+encodeURIComponent(module),{cache:'no-store'}).then(r=>r.ok?r.json():null).then(b=>{if(b&&dialog.open&&module===state.module){categories=b.categories||[];const list=el('sheetCategories');if(list)list.innerHTML=categories.map(v=>`<option value="${E(v)}"></option>`).join('')}}).catch(()=>{});
  await fetchSheet(1);
 }
 async function close(){if(busy||!discard())return;dialog.close();if(changedRemote)await load(true)}
 async function commit(deleting){
  if(busy||!BOOT.writes)return;
  const targets=deleting?selected():rows.filter(r=>!r.locked&&Object.keys(r.changes).length);
  if(!targets.length)return;
  if(deleting&&(!el('sheetDeleteConfirm').checked||!confirm(`永久刪除這 ${targets.length} 筆條目？相關筆記與已讀紀錄也會刪除。`)))return;
  setBusy(true);let success=0,failed=0;
  try{
   for(let n=0;n<targets.length;n++){
    const row=targets[n],i=rows.indexOf(row);message(`正在${deleting?'刪除':'儲存'} ${n+1} / ${targets.length}，請保持此頁開啟。`);
    const payload={module,id:row.original.id,revision:row.original._revision,...(deleting?{confirmed:true}:{changes:row.changes})};
    try{
     const r=await fetch(deleting?'/api/delete':'/api/update',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
     const b=await r.json();if(!r.ok){const error=Error(b.detail||'操作未完成');error.status=r.status;throw error}
     success++;row.status=deleting?'已刪除':'已儲存';if(!deleting){for(const [k,v] of Object.entries(row.changes)){if(k==='read')row.original.read_at=v?(row.original.read_at||new Date().toISOString()):'';else row.original[k]=v}}row.locked=true;row.changes={};row.selected=false;signalChange();
    }catch(e){
     failed++;row.status=e.message;
     if(!e.status||e.status>=500){row.locked=true;row.status+='（結果未確認，請先下載草稿並重新載入核對，勿重複提交）';signalChange()}
     if(e.status===401){row.status='登入已過期；請下載草稿後重新登入。';break}
    }
    el('sheetRowStatus'+i).textContent=row.status;
   }
  }finally{
   setBusy(false);el('sheetDeleteConfirm').checked=false;
   if(success===targets.length){await fetchSheet(page);message(`完成：${success} 筆已${deleting?'刪除':'儲存'}。`)}
   else{renderSheet();message(`已確認成功 ${success} 筆，失敗／待確認 ${failed} 筆。逐筆儲存，不會撤銷已成功的變更。草稿保留；可先下載草稿，再重新載入處理衝突。`)}
  }
 }
 document.addEventListener('click',e=>{if(e.target.closest('[data-action="sheet"]')){e.preventDefault();e.stopImmediatePropagation();open()}},true);
 el('sheetBody').addEventListener('input',e=>{const t=e.target;if(t.dataset.row===undefined)return;const r=rows[Number(t.dataset.row)],f=t.dataset.field;if(!editable(r,f))return;change(r,f,['saved','read'].includes(f)?t.checked:t.value);t.classList.toggle('sheet-changed',Object.hasOwn(r.changes,f));sync()});
 el('sheetBody').addEventListener('change',e=>{const i=e.target.dataset.select;if(i!==undefined){rows[Number(i)].selected=e.target.checked;el('sheetDeleteConfirm').checked=false;sync()}});
 el('sheetHead').addEventListener('change',e=>{if(e.target.id==='sheetSelectAll'){rows.forEach(r=>{if(!r.locked)r.selected=e.target.checked});el('sheetDeleteConfirm').checked=false;renderSheet()}});
 el('sheetBulkField').onchange=renderBulkValue;
 el('sheetApply').onclick=()=>{const f=el('sheetBulkField').value,v=parse(f,el('sheetValue').value);let n=0;for(const r of selected())if(editable(r,f)){change(r,f,v);n++}renderSheet();message(`已在草稿套用 ${n} 筆；尚未儲存。`)};
 el('sheetClose').onclick=close;
 dialog.addEventListener('cancel',e=>{e.preventDefault();close()});
 el('sheetPrev').onclick=()=>{if(discard())fetchSheet(page-1)};el('sheetNext').onclick=()=>{if(discard())fetchSheet(page+1)};
 el('sheetGo').onclick=()=>{const n=Number(el('sheetJump').value);if(Number.isInteger(n)&&n>=1&&n<=pages&&discard())fetchSheet(n)};
 el('sheetReload').onclick=()=>{if(discard())fetchSheet(page)};
 el('sheetSearchButton').onclick=()=>{if(discard()){url.searchParams.set('q',el('sheetSearch').value.trim());fetchSheet(1)}};
 el('sheetSearch').onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();el('sheetSearchButton').click()}};
 el('sheetDeleteConfirm').onchange=sync;el('sheetSave').onclick=()=>commit(false);el('sheetDelete').onclick=()=>commit(true);
 el('sheetExport').onclick=()=>{const draft={version:'1.03',module,scope:url.search,exported_at:new Date().toISOString(),rows:rows.map(r=>{const item={...r.original};delete item._revision;return {item,changes:r.changes,status:r.status}})};const u=URL.createObjectURL(new Blob([JSON.stringify(draft,null,2)],{type:'application/json'})),a=document.createElement('a');a.href=u;a.download='monoreader-sheet-draft.json';a.click();setTimeout(()=>URL.revokeObjectURL(u),1000)};
 window.addEventListener('beforeunload',e=>{if(dialog.open&&(busy||dirty())){e.preventDefault();e.returnValue=''}});
})();

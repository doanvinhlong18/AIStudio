'use client';
import React,{useCallback,useEffect,useRef,useState} from 'react';
import {LoaderCircle,RefreshCw,Sparkles} from 'lucide-react';
import {VisualStyleSelect} from './StorySettings';
import {CharacterDesigner} from './CharacterDesigner';
import {ImageUploader,type UploadedImage} from './ImageUploader';
import type {ArtworkJob,ArtworkRequest,AssetPart,CharacterDefinition,PartRef} from '@studio/contracts';

type ToolStatus={installed:boolean;version:string;model:string;router_configured:boolean;generation_provider:string;image_capability?:{available:boolean;reason?:string;reference_supported?:boolean}};
type Binding=NonNullable<ArtworkRequest['sprite']>;
const refValue=(r:PartRef)=>`${r.id}@${r.version}`;
const parseRef=(value:string):PartRef=>{const [id,version]=value.split('@');return {id,version:Number(version)};};
async function request<T>(path:string,body?:unknown):Promise<T>{
  const response=await fetch(`/api/artwork/${path}`,body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  const value=await response.json();
  if(!response.ok)throw new Error(typeof value.detail==='string'?value.detail:JSON.stringify(value.detail));
  return value;
}

export function ArtworkStudio({parts,characters,onChange}:{parts:AssetPart[];characters:CharacterDefinition[];onChange:()=>Promise<void>}){
  const [mode,setMode]=useState<'new'|'pose'|'background'|'prop'>('new');
  const [status,setStatus]=useState<ToolStatus|null>(null),[jobs,setJobs]=useState<ArtworkJob[]>([]);
  const [kind,setKind]=useState<ArtworkRequest['kind']>('sprite'),[name,setName]=useState(''),[assetId,setAssetId]=useState(''),[prompt,setPrompt]=useState(''),[tags,setTags]=useState('');
  const [character,setCharacter]=useState(characters[0]?refValue(characters[0]):''),[expression,setExpression]=useState<Binding['expression']>('neutral'),[motion,setMotion]=useState<Binding['motion']>('idle');
  const [reference,setReference]=useState(''),[keyColor,setKeyColor]=useState<'magenta'|'green'>('magenta');
  const [busy,setBusy]=useState(false),[error,setError]=useState(''),[message,setMessage]=useState('');
  const [uploaded,setUploaded]=useState<UploadedImage|null>(null),[uploadBusy,setUploadBusy]=useState(false),[uploadMode,setUploadMode]=useState<'reference'|'import'>('reference');
  const [visualStyle,setVisualStyle]=useState('series'),[imageFormat,setImageFormat]=useState('landscape');
  const direct=!!uploaded&&(kind==='sprite'||uploadMode==='import');
  const lastRequest=useRef({signature:'',key:''});
  useEffect(()=>{
    if(kind!=='sprite')return;
    const c=characters.find(c=>refValue(c)===character)||characters[0];
    if(c){setCharacter(refValue(c));if(c.base_sprite&&!reference)setReference(refValue(c.base_sprite));}
  },[characters,character,reference,kind]);
  const load=useCallback(async()=>{
    const [tool,values]=await Promise.all([request<ToolStatus>('status'),request<ArtworkJob[]>('jobs')]);
    setStatus(tool);setJobs(values);
  },[]);
  useEffect(()=>{load().catch(e=>setError(e.message));const timer=setInterval(()=>load().catch(e=>setError(e.message)),6000);return()=>clearInterval(timer);},[load]);
  async function submit(){
    setBusy(true);setError('');setMessage('');
    try{
      const brief=prompt.trim();
      const imagePrompt=brief.length>=10?brief:uploaded?(direct?'Ảnh nhập từ thư viện cá nhân. ':kind==='background'?'Tạo bối cảnh minh họa dựa trên ảnh đã tải lên. ':'Tạo đạo cụ minh họa dựa trên ảnh đã tải lên. ')+brief:brief;
      const body={visual_style:visualStyle,image_format:imageFormat,asset_id:assetId,name,kind,prompt:imagePrompt,tags:tags.split(',').map(t=>t.trim()).filter(Boolean),reference:!uploaded&&reference?parseRef(reference):null,reference_upload:uploaded&&!direct?uploaded.id:null,
        sprite:kind==='sprite'?{character:parseRef(character),expression,motion}:null,key_color:keyColor};
      const signature=JSON.stringify({...body,upload_id:uploaded?.id,direct});
      if(lastRequest.current.signature!==signature)lastRequest.current={signature,key:crypto.randomUUID()};
      const payload={...body,request_key:lastRequest.current.key};
      const job=await request<ArtworkJob>(direct?'import-upload':'jobs',direct?{...payload,upload_id:uploaded!.id}:payload);
      setMessage(`Đã xếp hàng ${job.request.name}. Worker sẽ xử lý; kết quả cần được duyệt trong thư viện.`);
      await load();await onChange();
    }catch(e){setError((e as Error).message);}finally{setBusy(false);}
  }
  async function retry(id:string){setBusy(true);try{await request(`jobs/${id}/retry`,{});await load();}catch(e){setError((e as Error).message);}finally{setBusy(false);}}
  const references=parts.filter(p=>p.image&&(!p.sprite||kind!=='sprite'||refValue(p.sprite.character)===character));
  return <section className="panel artwork-panel">
    <div className="section-heading"><div><h2><Sparkles size={19}/> Xưởng hình ảnh</h2><p>Tạo ảnh qua {status?.generation_provider==='codex-native'?'Codex ChatGPT':'9Router'}, tách nền và lưu bản nháp có phiên bản.</p></div><span className="subtle">sprite-gen {status?.version||'…'} · {status?.installed?'Đã cài':'Chưa cài'}</span></div>
    <div className="artwork-modes" role="group" aria-label="Bạn muốn tạo gì?">{([{id:'new',name:'Nhân vật mới',detail:'Mô tả rồi chọn bản nháp'},{id:'pose',name:'Tư thế & biểu cảm',detail:'Cho nhân vật đã có'},{id:'background',name:'Bối cảnh',detail:'Không gian cho câu chuyện'},{id:'prop',name:'Đạo cụ',detail:'Đồ vật, vật dụng'}] as const).map(item=><button key={item.id} className={mode===item.id?'selected':''} aria-pressed={mode===item.id} onClick={()=>{setMode(item.id);setKind(item.id==='new'||item.id==='pose'?'sprite':item.id);setReference('');setUploaded(null);setUploadMode('reference');setError('');setMessage('');}}><strong>{item.name}</strong><span>{item.detail}</span></button>)}</div>
    {mode==='new'?<CharacterDesigner parts={parts} status={status} onChange={onChange}/>:<>
    {error&&<p className="error" role="alert">{error}</p>}{message&&<p role="status" className="hint">{message}</p>}
    <ImageUploader value={uploaded} onChange={image=>{setUploaded(image);if(image){if(!name.trim())setName(image.name.replace(/\.[^.]+$/,'').slice(0,150));if(!assetId.trim())setAssetId(`${kind}-${crypto.randomUUID()}`);}}} onBusy={setUploadBusy} label={kind==='background'?'Tải ảnh bối cảnh lên':'Tải ảnh lên'}/>
    {uploaded&&kind!=='sprite'&&<label className="field"><span>Cách dùng ảnh</span><select value={uploadMode} onChange={e=>setUploadMode(e.target.value as typeof uploadMode)}><option value="reference">Tạo bản nháp từ ảnh</option><option value="import">Dùng ảnh này làm {kind==='background'?'bối cảnh':'đạo cụ'}</option></select></label>}
    <div className="artwork-fields">
      <VisualStyleSelect value={visualStyle} onChange={setVisualStyle} disabled={direct||kind==='sprite'}/>{kind==='background'&&<label className="field"><span>Khung ảnh</span><select value={imageFormat} disabled={direct} onChange={e=>setImageFormat(e.target.value)}><option value="landscape">Ngang 16:9</option><option value="portrait">Dọc 9:16</option></select></label>}
      <label className="field"><span>Tên hiển thị</span><input value={name} maxLength={150} placeholder="Nhân vật vui vẻ, vẫy tay" onChange={e=>setName(e.target.value)}/></label>
      <label className="field"><span>ID thư viện</span><input value={assetId} maxLength={80} pattern="[A-Za-z0-9_-]+" placeholder="character-happy-wave" onChange={e=>setAssetId(e.target.value)}/><small>Dùng lại ID để tạo phiên bản mới.</small></label>
      {kind==='sprite'&&<>
        <label className="field"><span>Nhân vật cần tạo tư thế</span><select value={character} onChange={e=>{setCharacter(e.target.value);const c=characters.find(c=>refValue(c)===e.target.value);setReference(c?.base_sprite?refValue(c.base_sprite):'');}}>{characters.map(c=><option key={refValue(c)} value={refValue(c)}>{c.name} · v{c.version}</option>)}</select></label>
        <label className="field"><span>Biểu cảm</span><select value={expression} onChange={e=>setExpression(e.target.value as typeof expression)}>{['neutral','happy','sad','angry','surprised','thinking'].map(v=><option key={v}>{v}</option>)}</select></label>
        <label className="field"><span>Tư thế minh họa</span><select value={motion} onChange={e=>setMotion(e.target.value as typeof motion)}>{['idle','nod','wave','point','walk','sit'].map(v=><option key={v}>{v}</option>)}</select></label>
      </>}
      <label className="field"><span>Ảnh tham chiếu trong thư viện</span><select value={uploaded?'':reference} disabled={!!uploaded} onChange={e=>setReference(e.target.value)}><option value="">{kind==='sprite'?'Dùng ảnh chuẩn của nhân vật':'Không có ảnh tham chiếu'}</option>{references.map(p=><option key={refValue(p)} value={refValue(p)}>{p.name} · v{p.version}</option>)}</select></label>
      {kind!=='background'&&<label className="field"><span>Màu nền cần tách</span><select value={keyColor} onChange={e=>setKeyColor(e.target.value as typeof keyColor)}><option value="magenta">Hồng magenta</option><option value="green">Xanh lá</option></select></label>}
      <label className="field"><span>Tag, cách nhau bằng dấu phẩy</span><input value={tags} onChange={e=>setTags(e.target.value)} placeholder="sticker, pastel, phòng khách"/></label>
    </div>
    <label className="field"><span>Mô tả mỹ thuật</span><textarea rows={3} value={prompt} maxLength={6000} onChange={e=>setPrompt(e.target.value)} placeholder="Nét viền kem, tóc buộc cao gọn, áo hồng đất, nét mặt vui… Mô tả rõ chất liệu, ánh sáng và bố cục."/></label>
    <div className="artwork-submit">
      <button className="button primary" disabled={busy||uploadBusy||!status||!name.trim()||!/^[A-Za-z0-9_-]{1,80}$/.test(assetId)||(kind==='sprite'&&!character)||(!direct&&(!status.image_capability?.available||(!uploaded&&prompt.trim().length<10)||(!!uploaded&&status.image_capability?.reference_supported===false)))||(kind!=='background'&&!status.installed)} onClick={submit}>{busy?<LoaderCircle size={16} className="spin"/>:<Sparkles size={16}/>} {direct?'Xử lý ảnh nhập':uploaded?'Tạo bản nháp từ ảnh':'Tạo bản nháp'}</button>
      <button className="text-button" disabled={busy} onClick={()=>{lastRequest.current={signature:'',key:''};setMessage('Đã mở yêu cầu mới. Lần tạo tiếp theo sẽ tạo một biến thể khác.');}}>Tạo biến thể khác</button>
    </div>
    <p className="hint">{direct?'Ảnh nhập không gọi model.':`Dùng tài khoản ${status?.generation_provider==='codex-native'?'Codex ChatGPT':'9Router'} đã cấu hình, có tính vào hạn mức.`} Tư thế và biểu cảm được lưu thành ảnh riêng. Chế độ Kể chuyện 2D có thêm bộ miệng nói chờ duyệt. Chọn ảnh PNG chuẩn làm tham chiếu để tạo các tư thế tiếp theo.</p>
    {!direct&&status?.image_capability&&!status.image_capability.available&&<p className="hint">{status.image_capability.reason}</p>}
    {uploaded&&!direct&&status?.image_capability?.reference_supported===false&&<p className="hint">Model đang chọn chưa hỗ trợ ảnh tham chiếu. Chọn Dùng ảnh này để nhập trực tiếp.</p>}
    {status&&!status.installed&&<p className="hint">Cài công cụ bằng: <code>python scripts/setup_spritegen.py</code></p>}
    {jobs.length>0&&<div className="artwork-jobs">{jobs.filter(job=>!job.request.character_draft).map(job=>{
      const part=job.result&&parts.find(p=>p.id===job.result!.id&&p.version===job.result!.version);
      return <article className="artwork-job" key={job.id}>
        <div><strong>{job.request.name}</strong><span className="subtle"> · {({queued:'Trong hàng đợi',running:job.step==='process'?'Đang tách nền / chuẩn hóa':'Đang tạo ảnh',completed:'Chờ duyệt trong thư viện',failed:'Cần xử lý'} as Record<string,string>)[job.state]} · lần {job.attempts}</span></div>
        {job.error&&<p className="job-error">{job.error}</p>}
        {job.result&&<div className="artwork-comparison"><a href={`/api/artwork/jobs/${job.id}/source`} target="_blank" rel="noreferrer"><img src={`/api/artwork/jobs/${job.id}/source`} alt="Ảnh gốc"/><span>Ảnh gốc</span></a><a href={`/api/library/parts/${job.result.id}/${job.result.version}/preview`} target="_blank" rel="noreferrer"><img src={`/api/library/parts/${job.result.id}/${job.result.version}/preview`} alt="Tài nguyên đã xử lý"/><span>{job.result.id} · v{job.result.version}{part?.approved?' · Đã duyệt':' · Bản nháp'}</span></a></div>}
        {job.state==='failed'&&<button className="button small" disabled={busy} onClick={()=>retry(job.id)}><RefreshCw size={13}/>Thử lại</button>}
        {job.result&&<a className="text-button" href={`/api/artwork/jobs/${job.id}/provenance`}>Tải thông tin nguồn</a>}
      </article>;
    })}</div>}
    </>}
  </section>;
}

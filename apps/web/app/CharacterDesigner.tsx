'use client';

import React,{useCallback,useEffect,useRef,useState} from 'react';
import {Check,ChevronDown,LoaderCircle,RefreshCw,Sparkles} from 'lucide-react';
import {VisualStyleSelect} from './StorySettings';
import {ImageUploader,type UploadedImage} from './ImageUploader';
import type {ArtworkJob,AssetPart} from '@studio/contracts';

type ToolStatus={installed:boolean;generation_provider:string;image_capability?:{available:boolean;reason?:string;reference_supported?:boolean}};
type Design={id:string;name:string;description:string;count:number;drafts:ArtworkJob[];chosen:string|null;publication:ArtworkJob|null;approved:boolean;created_at:number;source_mode?:'reference'|'import';source_url?:string|null};
async function call<T>(path:string,body?:unknown):Promise<T>{
  const response=await fetch(`/api/artwork/${path}`,body===undefined?{cache:'no-store'}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  const value=await response.json();if(!response.ok)throw new Error(typeof value.detail==='string'?value.detail:'Chưa thực hiện được yêu cầu.');return value;
}

export function CharacterDesigner({parts,status,onChange}:{parts:AssetPart[];status:ToolStatus|null;onChange:()=>Promise<void>}){
  const [description,setDescription]=useState(''),[name,setName]=useState(''),[count,setCount]=useState(3),[reference,setReference]=useState(''),[keyColor,setKeyColor]=useState('magenta');
  const [groups,setGroups]=useState<Design[]>([]),[busy,setBusy]=useState(''),[error,setError]=useState(''),[message,setMessage]=useState('');
  const [uploaded,setUploaded]=useState<UploadedImage|null>(null),[uploadBusy,setUploadBusy]=useState(false),[sourceMode,setSourceMode]=useState<'reference'|'import'>('reference'),[referenceMode,setReferenceMode]=useState<'identity'|'style'>('identity');
  const [visualStyle,setVisualStyle]=useState('series');
  const direct=!!uploaded&&sourceMode==='import',effectiveCount=direct?1:count;
  const lastRequest=useRef({signature:'',key:''});
  const load=useCallback(async()=>{setGroups(await call<Design[]>('character-designs'));},[]);
  useEffect(()=>{void load().catch(e=>setError(e.message));const timer=setInterval(()=>{void load().catch(e=>setError(e.message));},5000);return()=>clearInterval(timer);},[load]);
  async function act(key:string,fn:()=>Promise<unknown>){setBusy(key);setError('');try{await fn();await load();await onChange();}catch(e){setError((e as Error).message);}finally{setBusy('');}}
  async function create(fresh=false){
    const [id,version]=reference.split('@');
    const brief=description.trim();
    const body={visual_style:visualStyle,description:brief.length>=10?brief:uploaded?(direct?'Nhập nhân vật từ ảnh đã tải lên. ':'Tạo nhân vật minh họa từ ảnh đã tải lên. ')+brief:brief,name:name.trim(),count:effectiveCount,reference:!uploaded&&reference?{id,version:Number(version)}:null,reference_upload:uploaded?.id??null,reference_mode:referenceMode,source_mode:direct?'import':'reference',key_color:keyColor};
    const signature=JSON.stringify(body);
    if(fresh||lastRequest.current.signature!==signature)lastRequest.current={signature,key:crypto.randomUUID()};
    await act('create',async()=>{await call('character-designs',{...body,request_key:lastRequest.current.key});setMessage(`Đã xếp ${effectiveCount} phương án. Bản nháp sẽ hiện bên dưới; chưa thêm nhân vật vào thư viện.`);});
  }
  const ready=direct||!!status?.image_capability?.available&&(!uploaded||status?.image_capability?.reference_supported!==false),valid=description.trim().length>=10||!!uploaded;
  return <div className="character-designer">
    <div className="character-design-intro"><h3>Bạn mô tả, xưởng đưa ra vài phương án</h3><p>Vai trò trong câu chuyện, độ tuổi, dáng người, gương mặt, tóc, trang phục, tính cách… Bạn có thể viết tự nhiên trong một đoạn.</p></div>
    {error&&<p className="error" role="alert">{error}</p>}{message&&<p className="character-design-message" role="status">{message}</p>}
    <VisualStyleSelect value={visualStyle} onChange={setVisualStyle} disabled={direct}/>
    <ImageUploader value={uploaded} onChange={setUploaded} onBusy={setUploadBusy} label="Tải ảnh nhân vật lên"/>
    {uploaded&&<div className="character-design-options"><label className="field"><span>Cách dùng ảnh</span><select value={sourceMode} onChange={e=>setSourceMode(e.target.value as typeof sourceMode)}><option value="reference">Tạo bản nháp từ ảnh</option><option value="import">Dùng ảnh này làm nhân vật</option></select></label>{!direct&&<label className="field"><span>Tham khảo từ ảnh</span><select value={referenceMode} onChange={e=>setReferenceMode(e.target.value as typeof referenceMode)}><option value="identity">Giữ ngoại hình, đổi theo mô tả</option><option value="style">Chỉ học nét vẽ, tạo ngoại hình mới</option></select></label>}</div>}
    <label className="field"><span>{uploaded?'Mô tả bổ sung (không bắt buộc)':'Mô tả nhân vật bạn muốn tạo'}</span><textarea rows={5} maxLength={4500} value={description} onChange={e=>setDescription(e.target.value)} placeholder="Ví dụ: Một cô giáo khoảng 30 tuổi, dáng nhỏ nhắn, mặt tròn, tóc đen ngang vai, đeo kính tròn và mặc áo dài xanh nhạt. Tính cách kiên nhẫn, hơi vụng về nhưng rất gần gũi. Nhân vật sẽ hướng dẫn các em nhỏ khám phá thiên nhiên."/></label>
    <div className="character-design-options"><label className="field"><span>Tên nhân vật (có thể đặt sau)</span><input value={name} maxLength={120} onChange={e=>setName(e.target.value)} placeholder="Chưa cần đặt tên"/></label><label className="field"><span>Số phương án</span><select value={effectiveCount} disabled={direct} onChange={e=>setCount(Number(e.target.value))}>{[1,2,3,4].map(n=><option key={n} value={n}>{n} bản nháp</option>)}</select></label></div>
    <details className="character-design-advanced"><summary><ChevronDown size={14}/>Tùy chọn phong cách</summary><div className="character-design-options"><label className="field"><span>Tham chiếu phong cách (không bắt buộc)</span><select value={uploaded?'':reference} disabled={!!uploaded} onChange={e=>setReference(e.target.value)}><option value="">Theo phong cách series, không dùng nhân vật mẫu</option>{parts.filter(p=>p.image&&p.kind==='sprite').map(p=><option key={`${p.id}@${p.version}`} value={`${p.id}@${p.version}`}>{p.name} · v{p.version}</option>)}</select><small>Chỉ học nét vẽ, màu sắc; tạo ngoại hình mới theo mô tả của bạn.</small></label><label className="field"><span>Nền để tách sau khi chọn mẫu</span><select value={keyColor} onChange={e=>setKeyColor(e.target.value)}><option value="magenta">Hồng magenta</option><option value="green">Xanh lá</option></select></label></div></details>
    <div className="artwork-submit"><button className="button primary" disabled={!!busy||uploadBusy||!ready||!valid} onClick={()=>{void create();}}>{busy==='create'?<LoaderCircle size={16} className="spin"/>:<Sparkles size={16}/>}{direct?'Nhập ảnh làm bản nháp':`Tạo ${effectiveCount} bản nháp`}</button>{lastRequest.current.key&&!direct&&<button className="text-button" disabled={!!busy||uploadBusy||!ready||!valid} onClick={()=>{void create(true);}}>Khám phá thêm phương án</button>}</div>
    <p className="hint">{direct?'Nhập chính ảnh đã tải lên, không gọi AI. Dùng PNG trong suốt hoặc ảnh nền màu phẳng để tách nền; chọn mẫu rồi kiểm tra trước khi duyệt.':<>Mỗi bản nháp là một lượt tạo ảnh qua {status?.generation_provider==='codex-native'?'Codex ChatGPT':'9Router'} đã cấu hình. Bạn chọn mẫu trước, xưởng mới tách nền và lưu nhân vật để duyệt.</>}</p>
    {status?.image_capability&&!ready&&!direct&&<p className="character-design-warning">{status.image_capability.reason||'Chưa kết nối được công cụ tạo ảnh.'}</p>}
    {uploaded&&!direct&&status?.image_capability?.reference_supported===false&&<p className="character-design-warning">Model đang chọn chưa hỗ trợ ảnh tham chiếu. Bạn có thể dùng ảnh trực tiếp hoặc chọn model hỗ trợ ảnh.</p>}
    {groups.map(group=><section className="character-design-group" key={group.id}>
      <div className="character-design-heading"><div><h3>{group.name}</h3><p>{group.description}</p></div><span>{group.approved?'Đã dùng trong thư viện':group.chosen?'Đã chọn mẫu':`${group.drafts.filter(j=>j.state==='completed').length}/${group.count} bản nháp sẵn sàng`}</span></div>
      {group.source_url&&<a className="character-design-source" href={group.source_url} target="_blank" rel="noreferrer"><img src={group.source_url} alt="Ảnh đầu vào của bộ nhân vật"/><span>{group.source_mode==='import'?'Ảnh nhập trực tiếp':'Ảnh tham chiếu'}</span></a>}
      <div className="character-design-grid">{group.drafts.map((job,index)=><article className={`character-design-card ${group.chosen===job.id?'selected':''}`} key={job.id}>
        <div className="character-design-image">{job.state==='completed'?<a href={`/api/artwork/jobs/${job.id}/source`} target="_blank" rel="noreferrer"><img src={`/api/artwork/jobs/${job.id}/source`} alt={`${group.name}, phương án ${index+1}`}/></a>:<div>{job.state==='failed'?<RefreshCw size={23}/>:<LoaderCircle size={23} className="spin"/>}<span>{job.state==='failed'?'Chưa tạo xong':job.state==='running'?'Đang phác thảo…':'Đang chờ xưởng…'}</span></div>}</div>
        <div className="character-design-card-body"><strong>Phương án {index+1}</strong>{job.error&&<p className="job-error">{job.error}</p>}
          {job.state==='completed'&&<button className={`button small ${group.chosen===job.id?'primary':''}`} disabled={!!busy||!!group.publication||(!!group.chosen&&group.chosen!==job.id)||!status?.installed} onClick={()=>act(`choose-${job.id}`,()=>call(`character-designs/${group.id}/select`,{job_id:job.id}))}>{group.chosen===job.id?<><Check size={13}/>Mẫu đã chọn</>:'Chọn mẫu này'}</button>}
          {job.state==='failed'&&<button className="button small" disabled={!!busy} onClick={()=>act(job.id,()=>call(`jobs/${job.id}/retry`,{}))}>Thử tạo lại bản này</button>}
        </div>
      </article>)}</div>
      {group.drafts.length<group.count&&<button className="button small" disabled={!!busy} onClick={()=>act(group.id,()=>call(`character-designs/${group.id}/prepare`,{}))}>Tiếp tục chuẩn bị bản nháp</button>}
      {!status?.installed&&group.drafts.some(j=>j.state==='completed')&&<p className="character-design-warning">Bản nháp đã được giữ. Cần hoàn tất cài công cụ tách nền trước khi lưu nhân vật đã chọn.</p>}
      {group.publication&&<div className="character-design-publication">{group.publication.result?<>
        <img src={`/api/library/parts/${group.publication.result.id}/${group.publication.result.version}/preview`} alt={`${group.name} đã tách nền`}/><div><h4>{group.approved?'Nhân vật đã sẵn sàng':'Xem ảnh đã tách nền trước khi dùng'}</h4><p>{group.approved?'Bạn có thể dùng nhân vật này cho các tập phim và tạo thêm tư thế.':'Mẫu được lưu thành nhân vật mới, chờ bạn kiểm tra đường viền và duyệt.'}</p>{!group.approved&&<button className="button primary" disabled={!!busy} onClick={()=>act(`approve-${group.id}`,()=>call(`character-designs/${group.id}/approve`,{}))}><Check size={14}/>Duyệt và dùng nhân vật</button>}</div>
      </>:<><LoaderCircle size={18} className={group.publication.state==='failed'?'':'spin'}/><div><p>{group.publication.state==='failed'?group.publication.error:'Đang tách nền mẫu bạn chọn. Không tạo ảnh lại.'}</p>{group.publication.state==='failed'&&<button className="button small" disabled={!!busy} onClick={()=>act(group.id,()=>call(`jobs/${group.publication!.id}/retry`,{}))}>Thử lại tách nền</button>}</div></>}</div>}
    </section>)}
  </div>;
}

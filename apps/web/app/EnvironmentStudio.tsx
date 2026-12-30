'use client';
import React,{useCallback,useEffect,useRef,useState} from 'react';
import {EnvironmentRenderRequests} from './environmentRenderRequests';

type Phase={id:string;agent:string;version:number;stale:boolean};
type Environment={brief:{id:string;name:string;region:string;period:string};phases:Phase[];render_jobs:{id:string;state:string;request:{asset_id:string;tags:string[]}}[];gate:{score:number|null;passed:boolean;blockers:string[];repairs:{phase:string;description:string}[]}};
type Preview={asset:{id:string;version:number};camera_id:string;variant_id:string};
type Design={cameras:{id:string;description:string}[];variants:{id:string;time_of_day:string}[]};
const names:Record<string,string>={'visual-research':'Nghiên cứu tư liệu','world-building':'Thế giới và địa điểm','art-direction':'Định hướng mỹ thuật','environment-design':'Không gian và góc máy','prop-design':'Đạo cụ','image-generation':'Ảnh bối cảnh','visual-continuity':'Nhất quán hình ảnh','visual-qa':'Kiểm tra chất lượng'};
async function request<T>(path:string,body?:unknown):Promise<T>{
  const response=await fetch(`/api/environments${path}`,body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  const value=await response.json();
  if(!response.ok)throw new Error(typeof value.detail==='string'?value.detail:JSON.stringify(value.detail));
  return value;
}

export function EnvironmentStudio(){
  const [items,setItems]=useState<Environment[]>([]),[selected,setSelected]=useState(''),[assets,setAssets]=useState<Preview[]>([]);
  const [id,setId]=useState(''),[name,setName]=useState(''),[brief,setBrief]=useState(''),[region,setRegion]=useState(''),[period,setPeriod]=useState('');
  const [error,setError]=useState(''),[message,setMessage]=useState(''),[busy,setBusy]=useState(false),[viewed,setViewed]=useState(false),[note,setNote]=useState('');
  const [design,setDesign]=useState<Design|null>(null),[camera,setCamera]=useState(''),[variant,setVariant]=useState(''),[backgroundId,setBackgroundId]=useState('');
  const [detailsLoading,setDetailsLoading]=useState(false);
  const renderRequests=useRef<EnvironmentRenderRequests|null>(null);
  const load=useCallback(async()=>{setItems(await request<Environment[]>(''));},[]);
  useEffect(()=>{load().catch(e=>setError(e.message));},[load]);
  useEffect(()=>{
    setAssets([]);setViewed(false);
    if(!selected){setDesign(null);setDetailsLoading(false);return;}
    let active=true;
    setDetailsLoading(true);
    Promise.all([
      request<{payload:{assets:Preview[]}}>(`/${selected}/phases/image-generation`).catch(()=>null),
      request<{payload:Design}>(`/${selected}/phases/environment-design`).catch(()=>null),
    ]).then(([images,layout])=>{
      if(!active)return;
      setAssets(images?.payload.assets??[]);setDesign(layout?.payload??null);
      if(layout){setCamera(previous=>layout.payload.cameras.some(c=>c.id===previous)?previous:layout.payload.cameras[0].id);setVariant(previous=>layout.payload.variants.some(c=>c.id===previous)?previous:layout.payload.variants[0].id);}
      setDetailsLoading(false);
    });
    return()=>{active=false;};
  },[selected,items]);
  const current=items.find(item=>item.brief.id===selected);
  const hasPending=Boolean(current?.render_jobs.some(job=>['queued','running'].includes(job.state)));
  const hasPendingTarget=Boolean(current?.render_jobs.some(job=>['queued','running'].includes(job.state)&&job.request.asset_id===backgroundId&&job.request.tags.includes(camera)&&job.request.tags.includes(variant)));
  useEffect(()=>{if(!hasPending)return;const timer=setInterval(()=>load().catch(e=>setError(e.message)),5000);return()=>clearInterval(timer);},[hasPending,load]);
  async function act(action:()=>Promise<unknown>,success:string){setBusy(true);setError('');try{await action();await load();setMessage(success);}catch(e){setError((e as Error).message);}finally{setBusy(false);}}
  async function create(){await act(()=>request('',{id,name,brief,region,period,constraints:[]}), 'Đã tạo hồ sơ bối cảnh.');setSelected(id);}
  function renderPayload(){return {asset_id:backgroundId,name:`${current!.brief.name} - ${camera} - ${variant}`.slice(0,150),kind:'background',camera_id:camera,variant_id:variant,object_ids:[],reference:assets.find(a=>a.camera_id===camera)?.asset||null,correction:''};}
  function renderKey(payload:unknown,newVariation=false){
    if(!renderRequests.current){
      let storage:Storage|undefined;
      try{storage=window.sessionStorage;}catch{/* Browser storage may be disabled. */}
      renderRequests.current=new EnvironmentRenderRequests(undefined,storage);
    }
    return renderRequests.current.keyFor(selected,payload,newVariation);
  }
  async function renderBackground(){
    const payload=renderPayload(),request_key=renderKey(payload);
    await act(()=>request(`/${selected}/render`,{...payload,request_key}), 'Đã nhận yêu cầu ảnh. Bấm lại cùng đầu vào sẽ dùng lại công việc hiện có.');
  }
  function newVariation(){renderKey(renderPayload(),true);setMessage('Đã mở biến thể mới. Bấm Tạo ảnh bối cảnh để tiếp tục; lần tạo này sẽ dùng hạn mức.');}
  return <section className="panel environment-panel">
    <div className="section-heading"><div><h2>Thiết kế bối cảnh</h2><p>Nghiên cứu, khóa không gian và tái sử dụng cùng một địa điểm qua nhiều tập.</p></div><button className="text-button" onClick={()=>load().catch(e=>setError(e.message))}>Cập nhật</button></div>
    {error&&<p className="error" role="alert">{error}</p>}{message&&<p className="hint" role="status">{message}</p>}
    <details><summary>Thêm địa điểm</summary><div className="artwork-fields">
      <label className="field"><span>ID địa điểm cố định</span><input value={id} onChange={e=>setId(e.target.value)} placeholder="nha-bac-bo-01" maxLength={80}/></label>
      <label className="field"><span>Tên địa điểm</span><input value={name} onChange={e=>setName(e.target.value)} maxLength={150}/></label>
      <label className="field"><span>Vùng / địa phương</span><input value={region} onChange={e=>setRegion(e.target.value)} placeholder="Bắc Bộ, Việt Nam"/></label>
      <label className="field"><span>Thời kỳ</span><input value={period} onChange={e=>setPeriod(e.target.value)} placeholder="Khoảng năm 2000"/></label>
    </div><label className="field"><span>Yêu cầu bối cảnh</span><textarea value={brief} onChange={e=>setBrief(e.target.value)} rows={3}/></label>
      <button className="button" disabled={busy||!/^[A-Za-z0-9_-]{1,80}$/.test(id)||!name.trim()||!region.trim()||!period.trim()||brief.trim().length<10} onClick={create}>Tạo hồ sơ</button>
    </details>
    <label className="field"><span>Địa điểm trong series</span><select value={selected} onChange={e=>setSelected(e.target.value)}><option value="">Chọn địa điểm</option>{items.map(item=><option key={item.brief.id} value={item.brief.id}>{item.brief.name}</option>)}</select></label>
    {current&&<>
      <p className="hint">{current.brief.region} · {current.brief.period}</p>
      <div className="environment-phases">{current.phases.map((phase,index)=><article key={phase.id}>
        <strong>{index+1}. {names[phase.id]}</strong><span className="subtle">{phase.stale?'Đầu vào đã thay đổi':phase.version?`Bản ${phase.version}`:'Chưa thực hiện'}</span>
        {phase.id!=='image-generation'&&<button className="button small" disabled={busy} onClick={()=>act(()=>request(`/${selected}/phases/${phase.id}/run`,{expected_version:phase.version}), 'Đã lưu kết quả; cần xem và kiểm tra lại.')}>Chạy bước này</button>}
        {phase.id==='image-generation'&&<span className="hint">Chọn góc máy và ánh sáng bên dưới để tạo bản nháp.</span>}
      </article>)}</div>
      {design&&<div className="artwork-fields">
        <label className="field"><span>Góc máy cần tạo</span><select value={camera} onChange={e=>setCamera(e.target.value)}>{design.cameras.map(c=><option value={c.id} key={c.id}>{c.description}</option>)}</select></label>
        <label className="field"><span>Ánh sáng / thời tiết</span><select value={variant} onChange={e=>setVariant(e.target.value)}>{design.variants.map(v=><option value={v.id} key={v.id}>{v.id} · {v.time_of_day}</option>)}</select></label>
        <label className="field"><span>ID tài nguyên bối cảnh</span><input value={backgroundId} placeholder="nha-01-goc-chinh" onChange={e=>setBackgroundId(e.target.value)} maxLength={80}/></label>
        <button className="button" disabled={busy||detailsLoading||hasPendingTarget||!/^[A-Za-z0-9_-]{1,80}$/.test(backgroundId)} onClick={renderBackground}>Tạo ảnh bối cảnh</button>
        <button className="text-button" disabled={busy||detailsLoading||hasPending||!/^[A-Za-z0-9_-]{1,80}$/.test(backgroundId)} onClick={newVariation}>Tạo biến thể khác</button>
      </div>}
      {current.render_jobs.map(job=><p className="hint" key={job.id}>{job.state==='completed'?'Ảnh đã xử lý':job.state==='failed'?'Yêu cầu ảnh cần kiểm tra':'Đang tạo ảnh'} · {job.id.slice(0,8)} {job.state==='completed'&&<button className="button small" disabled={busy} onClick={()=>act(()=>request(`/${selected}/collect`,{job_ids:[job.id],expected_version:current.phases.find(p=>p.id==='image-generation')?.version}), 'Đã gắn ảnh thực vào hồ sơ; tiếp tục kiểm tra và duyệt tài nguyên.')}>Gắn ảnh vào hồ sơ</button>}</p>)}
      {assets.length>0&&<div className="artwork-comparison">{assets.map(asset=><a key={`${asset.asset.id}-${asset.asset.version}-${asset.camera_id}`} href={`/api/library/parts/${asset.asset.id}/${asset.asset.version}/preview`} target="_blank" rel="noreferrer"><img src={`/api/library/parts/${asset.asset.id}/${asset.asset.version}/preview`} alt={`${asset.camera_id} · ${asset.variant_id}`}/><span>{asset.camera_id} · {asset.variant_id} · v{asset.asset.version}</span></a>)}</div>}
      <p>Điểm hỗ trợ đánh giá: <strong>{current.gate.score===null?'Chưa có ảnh được kiểm tra':`${current.gate.score}/100`}</strong>. Ngưỡng 85, luôn cần người duyệt.</p>
      {current.gate.blockers.length>0&&<ul>{current.gate.blockers.map((blocker,index)=><li key={index}>{blocker}</li>)}</ul>}
      {current.gate.repairs.map((repair,index)=><p className="hint" key={index}>Sửa tại {names[repair.phase]}: {repair.description}</p>)}
      <label className="checkbox"><input type="checkbox" checked={viewed} onChange={e=>setViewed(e.target.checked)}/>Tôi đã xem ảnh, đối chiếu nguồn và kiểm tra các góc máy trong hồ sơ.</label>
      <label className="field"><span>Ghi chú duyệt</span><input value={note} onChange={e=>setNote(e.target.value)} maxLength={2000}/></label>
      <button className="button primary" disabled={busy||!current.gate.passed||!viewed||note.trim().length<5} onClick={()=>act(()=>request(`/${selected}/review`,{expected_version:current.phases.find(p=>p.id==='visual-qa')?.version,reviewer:'Người dùng studio',decision:'approve',note}), 'Đã lưu phê duyệt cho đúng snapshot bối cảnh.')}>Duyệt bối cảnh</button>
    </>}
  </section>;
}

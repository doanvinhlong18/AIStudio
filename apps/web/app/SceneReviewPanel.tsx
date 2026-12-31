'use client';
import {useState} from 'react';
import type {EpisodeSpec} from '@studio/contracts';

async function send(path:string,body:unknown){
  const response=await fetch(`/api/${path}`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  const value=await response.json();
  if(!response.ok)throw new Error(typeof value.detail==='string'?value.detail:'Chưa xử lý được cảnh. Hãy mở lại bản mới nhất.');
}
const stamp=(seconds:number)=>`${Math.floor(seconds/60)}:${String(Math.floor(seconds%60)).padStart(2,'0')}`;

export function SceneReviewPanel({episode:e,busy=false,refresh,onEdit}:{episode:EpisodeSpec;busy?:boolean;refresh:()=>Promise<void>;onEdit?:()=>void}){
  const [working,setWorking]=useState(''),[error,setError]=useState(''),[page,setPage]=useState(0);
  if(!e.review_scenes||!e.timeline)return null;
  const scenes=e.timeline.scenes,previews=e.scene_previews??{},approved=scenes.filter(s=>previews[s.id]?.approved).length;
  const reviewing=e.status==='scene_review',disabled=busy||!!working||e.status==='running';
  const pages=Math.ceil(scenes.length/6),current=Math.min(page,Math.max(0,pages-1));
  let cursor=0;
  const ordered=scenes.map((scene,index)=>{const start=cursor;cursor+=scene.duration_frames/e.timeline!.fps;return {scene,index,start};});
  async function act(key:string,path:string,body:unknown){
    setWorking(key);setError('');
    try{await send(path,body);await refresh();}catch(err){setError((err as Error).message);}finally{setWorking('');}
  }
  const content=<div>
    <p className="hint">Mỗi cảnh là một clip riêng. Xem và duyệt từng cảnh, sửa cảnh chưa đạt rồi mới ghép video. Cảnh không đổi được giữ lại.</p>
    {error&&<p className="error" role="alert">{error}</p>}
    <div className="scene-review-grid">{ordered.slice(current*6,current*6+6).map(({scene,index,start})=>{
      const preview=previews[scene.id],script=e.script?.scenes.find(s=>s.id===scene.id);
      return <article className="scene-review-card" key={`${scene.id}-${preview?.path??'pending'}`}>
        <div className="section-heading"><strong>Cảnh {index+1}</strong><span className="subtle">{stamp(start)}–{stamp(start+scene.duration_frames/e.timeline!.fps)}</span></div>
        {preview?<video controls preload="none" style={{aspectRatio:`${e.timeline!.width} / ${e.timeline!.height}`}} src={`/api/files/${preview.path}`}/>:<div className="empty">{e.status==='running'?'Đang chuẩn bị clip…':'Cảnh cần dựng lại'}</div>}
        {script&&<details><summary>Lời nói & mô tả cảnh</summary><p>{script.speech?.length?script.speech.map(t=>`${t.speaker_id===null?'Người dẫn truyện':e.script?.cast.find(r=>r.character.id===t.speaker_id)?.name??t.speaker_id}: ${t.text}`).join('\n'):script.narration||script.dialogue.map(t=>t.text).join('\n')}</p><small>{script.visual}</small></details>}
        <p className="hint">{preview?`${preview.duration.toFixed(1)} giây · ${preview.approved?'Đã duyệt':'Chờ xem và duyệt'}`:'Chưa có bản dựng'}</p>
        <div className="actions"><button className="button small primary" disabled={disabled||!reviewing||!preview||preview.approved} onClick={()=>act(`approve-${scene.id}`,`episodes/${e.id}/scenes/${scene.id}/approve`,{expected_revision:e.revision,source_key:preview!.source_key})}>{preview?.approved?'Đã duyệt cảnh':'Duyệt cảnh'}</button>
          <button className="button small" disabled={disabled||!e.script_approved||!e.assets_approved} onClick={()=>act(`render-${scene.id}`,`episodes/${e.id}/scenes/${scene.id}/render`,{expected_revision:e.revision})}>{working===`render-${scene.id}`?'Đang xếp hàng…':'Dựng lại cảnh'}</button>
          {preview&&<a className="text-button" href={`/api/files/${preview.path}?download=true`}>Tải clip</a>}</div>
      </article>;
    })}</div>
    {pages>1&&<div className="actions"><button className="button small" disabled={current===0} onClick={()=>setPage(current-1)}>Cảnh trước</button><span>{current+1}/{pages}</span><button className="button small" disabled={current+1===pages} onClick={()=>setPage(current+1)}>Cảnh tiếp</button></div>}
    <div className="actions scene-review-footer">{reviewing&&<button className="button primary" disabled={disabled||approved!==scenes.length} onClick={()=>act('assemble',`episodes/${e.id}/actions`,{action:'assemble',expected_revision:e.revision})}>Ghép {scenes.length} cảnh thành video</button>}
      {onEdit?<button className="text-button" onClick={onEdit}>Sửa nội dung / hình ảnh từng cảnh</button>:<a className="text-button" href="#scene-editors">Sửa nội dung / hình ảnh từng cảnh</a>}</div>
  </div>;
  return <section className="scene-review-panel"><h3>Duyệt từng cảnh <span className="subtle">{approved}/{scenes.length} cảnh đã duyệt</span></h3>{reviewing||e.status==='running'?content:<details><summary>Xem các clip của tập</summary>{content}</details>}</section>;
}

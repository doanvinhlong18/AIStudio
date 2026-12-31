'use client';
import {NarratorVoiceSettings} from './NarratorVoiceSettings';

import React,{useEffect,useRef,useState} from 'react';
import {ArrowDownToLine,ArrowUp,Check,ChevronRight,Flower2,LoaderCircle,Pause,Play,Plus,Sparkles} from 'lucide-react';
import type {AssetPart,ArtworkJob,CharacterDefinition,CharacterIdentity,EpisodeSpec,Job,Series,StudioAssetReview,StudioRequest} from '@studio/contracts';
import {CharacterCast} from './CharacterCast';
import {StoryCast} from './StoryCast';
import {storyName} from './storyNames';
import {SceneReviewPanel} from './SceneReviewPanel';
import {QARecovery} from './QARecovery';

type Health={worker_online:boolean;router_configured:boolean;runtime:string;voice_installed:boolean};
type Props={series:Series;health:Health;characters:CharacterDefinition[];identities:CharacterIdentity[];parts:AssetPart[];characterVersions:CharacterDefinition[];episodes:EpisodeSpec[];jobs:Job[];requests:StudioRequest[];artworkJobs:ArtworkJob[];selected:string|null;onSelect:(id:string|null)=>void;onAdvanced:(tab:string,id?:string)=>void;refresh:()=>Promise<void>};
const file=(path:string)=>`/api/files/${path}`;
async function call<T=unknown>(path:string,body?:unknown,method='POST'):Promise<T>{
  const response=await fetch(`/api/${path}`,body===undefined?{}:{method,headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  const value=await response.json().catch(()=>({detail:'Studio chưa phản hồi. Bạn có thể gửi lại yêu cầu.'}));
  if(!response.ok)throw new Error(typeof value.detail==='string'?value.detail:JSON.stringify(value.detail));
  return value;
}

export function StudioWorkspace(props:Props){
  const {series,health,characters,episodes,requests,selected,onSelect,onAdvanced,refresh}=props;
  const [text,setText]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState('');
  const [voiceSample,setVoiceSample]=useState(''),[heard,setHeard]=useState(false),[viewed,setViewed]=useState(false);
  const [characterId,setCharacterId]=useState<string|null>(null),[castOpen,setCastOpen]=useState(!requests.length);
  const character=characters.find(c=>c.id===characterId)??characters[0];
  const characterName=props.identities.find(c=>c.id===character?.id)?.name??character?.name??'nhân vật bạn chọn';
  const submission=useRef<{signature:string;key:string}|null>(null),followed=useRef<string|null>(null),input=useRef<HTMLTextAreaElement>(null),bottom=useRef<HTMLDivElement>(null);
  const stayAtBottom=useRef(true);
  const episode=episodes.find(e=>e.id===selected),connected=health.runtime==='native'||health.router_configured;
  useEffect(()=>{
    const latest=requests.at(-1);
    if(latest?.state==='completed'&&latest.episode_id&&followed.current!==latest.id){followed.current=latest.id;onSelect(latest.episode_id);}
  },[requests,onSelect]);
  const latestState=requests.at(-1)?.state;
  const artworkState=requests.at(-1)?.artwork_job_ids.map(id=>props.artworkJobs.find(j=>j.id===id)?.state).join(',');
  useEffect(()=>{if(requests.length&&stayAtBottom.current)bottom.current?.scrollIntoView({block:'nearest',behavior:'smooth'});},[requests.length,latestState,artworkState]);
  async function act(work:()=>Promise<unknown>){
    setBusy(true);setError('');
    try{await work();await refresh();}catch(e){setError((e as Error).message);}finally{setBusy(false);}
  }
  async function send(){
    if(busy||text.trim().length<2)return;
    const body={text:text.trim(),episode_id:selected,expected_revision:episode?.revision??null,character_id:character?.id??null};
    const signature=JSON.stringify(body);
    if(submission.current?.signature!==signature)submission.current={signature,key:crypto.randomUUID()};
    const request_key=submission.current.key;
    stayAtBottom.current=true;
    await act(async()=>{await call('studio/requests',{...body,request_key});setText('');setCastOpen(false);submission.current=null;});
  }
  const actions=(e:EpisodeSpec,name:string)=>act(()=>call(`episodes/${e.id}/actions`,{action:name,expected_revision:e.revision}));
  function suggest(value:string){setText(value);input.current?.focus();}
  const pending=requests.some(r=>r.state==='queued'||r.state==='running');
  return <div className="studio-workspace">
    <div className="studio-heading"><div><div className="eyebrow">CÙNG BẠN LÀM NÊN CÂU CHUYỆN</div><h1>Bạn muốn làm gì hôm nay?</h1><p>Kể ý tưởng, xem bản nháp, chọn điều bạn thích. Mầm lo các bước còn lại.</p></div><button className="button" onClick={()=>{onSelect(null);setText('');input.current?.focus();}}><Plus size={16}/>Ý tưởng mới</button></div>
    {!connected&&<div className="studio-notice"><Sparkles size={18}/><span>Kết nối trợ lý một lần để bắt đầu nhận yêu cầu.</span><button className="text-button" onClick={()=>onAdvanced('series')}>Thiết lập kết nối <ChevronRight size={15}/></button></div>}
    {((series.cast_mode!=='story'&&!series.artwork_approved)||(series.speech_mode==='narration'&&!series.voice_approved))&&<section className="studio-preparation panel">
      <h2>Chọn một lần, dùng cho nhiều tập</h2>
      {series.cast_mode!=='story'&&!series.artwork_approved&&<div><p>Đây là bộ hình sẵn có để bắt đầu. Bạn xem nhân vật và các hình trong bộ trước khi chọn nhé.</p><div className="studio-seed-gallery">{characters.map(c=><figure key={c.id}><img src={`/api/characters/${c.id}/${c.version}/preview`} alt={c.name}/><figcaption>{c.name}</figcaption></figure>)}</div><details><summary>Xem các hình đi cùng</summary><div className="studio-assets-grid">{props.parts.map(p=><figure key={`${p.id}-${p.version}`}><img src={`/api/library/parts/${p.id}/${p.version}/preview`} alt={p.name}/><figcaption>{p.name}</figcaption></figure>)}</div></details><label className="checkbox"><input type="checkbox" checked={viewed} onChange={e=>setViewed(e.target.checked)}/>Tôi đã xem bộ hình.</label><button className="button primary" disabled={busy||!viewed} onClick={()=>act(()=>call('library/approve-seed',{}))}><Check size={15}/>Dùng bộ hình này</button></div>}
      {series.speech_mode==='narration'&&!series.voice_approved&&<div><p>Nghe thử giọng trước khi dùng cho series.</p><div className="actions"><button className="button" disabled={busy||!health.voice_installed} onClick={()=>act(async()=>{const s=await call<{path:string}>('voice/sample',{});setVoiceSample(s.path);setHeard(false);})}><Play size={15}/>Nghe giọng kể</button><button className="text-button" onClick={()=>onAdvanced('series')}>Chọn giọng khác</button></div>{voiceSample&&<audio controls src={file(voiceSample)} onEnded={()=>setHeard(true)}/>}<button className="button primary" disabled={busy||!heard} onClick={()=>act(()=>call('series/approve-voice',{}))}>Dùng giọng này</button></div>}
    </section>}
    {(series.speech_mode==='mixed'||episode?.speech_mode==='mixed')&&<NarratorVoiceSettings/>}
    {error&&<div className="error" role="alert">{error}</div>}
    <div className={`studio-columns ${episode?'with-review':''}`}>
      <section className="studio-conversation" aria-label="Trò chuyện với studio">
        {!requests.length&&<div className="studio-welcome"><span className="studio-welcome-icon"><Flower2 size={34}/></span><h2>Một câu yêu cầu là đủ để bắt đầu.</h2><p>Bạn có thể tạo tập phim, thêm nhân vật, tạo tư thế hoặc nhờ sửa một cảnh. Bản nháp sẽ trở lại ngay trong màn hình này.</p><div className="studio-suggestions"><button onClick={()=>suggest('Kể lại một truyện cổ tích Việt Nam quen thuộc với thời lượng đã chọn cho series. Tự chọn mẫu phù hợp trong thư viện và gán tên vai theo truyện, giữ nguyên hình và giọng.')}>Kể truyện cổ tích <ChevronRight size={15}/></button><button onClick={()=>suggest(`Làm một tập theo thời lượng series về ${characterName} học cách kiên nhẫn khi chăm cây.`)}>Làm một tập phim <ChevronRight size={15}/></button><button onClick={()=>suggest('Tạo thêm hai nhân vật mới, một nam một nữ, cùng phong cách đang có. Chưa cần đặt danh tính.')}>Tạo thêm nhân vật <ChevronRight size={15}/></button><button disabled={!character} onClick={()=>suggest(`Tạo một tư thế ngạc nhiên, chỉ tay cho ${characterName}, giữ nguyên ngoại hình.`)}>Tạo tư thế cho {characterName} <ChevronRight size={15}/></button></div></div>}
        <div className="studio-messages" aria-live="polite" onScroll={e=>{const node=e.currentTarget;stayAtBottom.current=node.scrollHeight-node.scrollTop-node.clientHeight<120;}}>{requests.map(r=><article className="studio-turn" key={r.id}>
          <div className="studio-user-message">{r.text}</div>
          <div className={`studio-assistant-message ${r.state==='attention'?'needs-help':''}`}>
            <Flower2 size={18}/><div>{r.state==='queued'||r.state==='running'?<p className="studio-working"><LoaderCircle size={15} className="spin"/>{!health.worker_online?'Yêu cầu đã lưu, đang chờ xưởng mở.':r.state==='queued'?'Mình đã nhận yêu cầu…':'Mình đang chuẩn bị…'}</p>:<p>{r.message}</p>}
            {r.state==='attention'&&<div className="actions"><button className="button small" disabled={busy} onClick={()=>act(()=>call(`studio/requests/${r.id}/retry`,{}))}>Thử lại</button><button className="text-button" onClick={()=>onAdvanced('series')}>Xem thiết lập</button></div>}
            {r.episode_id&&<button className="text-button" onClick={()=>onSelect(r.episode_id)}>Xem bản nháp <ChevronRight size={14}/></button>}
            {r.artwork_job_ids.map(id=><ArtworkResult key={id} job={props.artworkJobs.find(j=>j.id===id)} parts={props.parts} characters={props.characterVersions} busy={busy} act={act}/>)}
            </div>
          </div>
        </article>)}<div ref={bottom}/></div>
        {!!characters.length&&<CharacterCast characters={characters} identities={props.identities} selectedId={character?.id} onSelect={setCharacterId} busy={busy} open={castOpen} onOpen={setCastOpen} act={act} rename={(id,name,revision)=>call(`characters/${id}/name`,{name,expected_revision:revision},'PATCH')}/>}
        <div className="studio-composer">
          {episode&&<div className="studio-context"><span>Đang nói về: <strong>{episode.script?.title||episode.idea}</strong></span><button onClick={()=>onSelect(null)} aria-label="Bỏ chọn tập">×</button></div>}
          <label className="sr-only" htmlFor="studio-message">Yêu cầu của bạn</label><textarea id="studio-message" ref={input} rows={3} maxLength={4000} value={text} disabled={busy} onChange={e=>setText(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();void send();}}} placeholder={episode?'Ví dụ: Sửa cảnh 2 ngắn hơn, cho nhân vật ngạc nhiên hơn…':`Ví dụ: Tạo một tập vui về ${characterName} và chiếc hộp bí mật…`}/>
          <div className="studio-composer-foot"><span>{pending?'Studio tiếp tục xử lý khi bạn đóng trang.':'Enter để gửi · Shift + Enter để xuống dòng'}</span><button className="studio-send" aria-label="Gửi yêu cầu" disabled={busy||!connected||text.trim().length<2} onClick={send}>{busy?<LoaderCircle size={18} className="spin"/>:<ArrowUp size={19}/>}</button></div>
        </div>
        {!!episodes.length&&<details className="studio-recent"><summary>Tiếp tục câu chuyện trước</summary>{episodes.slice(0,8).map(e=><button key={e.id} onClick={()=>onSelect(e.id)}><span>{e.script?.title||e.cast_blueprint?.title||e.idea}</span><ChevronRight size={14}/></button>)}</details>}
      </section>
      {episode&&<EpisodeReview refresh={refresh} episode={episode} jobs={props.jobs} characters={props.characterVersions} busy={busy} act={act} action={name=>actions(episode,name)} edit={()=>{suggest('Sửa cảnh ');input.current?.focus();}} advanced={()=>onAdvanced('episodes',episode.id)} assets={()=>onAdvanced('library')}/>}
    </div>
  </div>;
}

type Act=(work:()=>Promise<unknown>)=>Promise<void>;
function ArtworkResult({job,parts,characters,busy,act}:{job?:ArtworkJob;parts:AssetPart[];characters:CharacterDefinition[];busy:boolean;act:Act}){
  if(!job)return null;
  const part=job.result?parts.find(p=>p.id===job.result!.id&&p.version===job.result!.version):null;
  const char=part?.sprite?characters.find(c=>c.id===part.sprite!.character.id&&c.version===part.sprite!.character.version):null;
  const approved=!!part?.approved&&(!job.request.new_character||!!char?.approved);
  return <section className="studio-artwork-result"><h3>{job.request.name}</h3>
    {job.state==='completed'&&job.result?<><a href={`/api/library/parts/${job.result.id}/${job.result.version}/preview`} target="_blank" rel="noreferrer"><img src={`/api/library/parts/${job.result.id}/${job.result.version}/preview`} alt={job.request.name}/></a>{approved?<span className="tiny-status approved">Đã chọn, có thể dùng cho các tập sau</span>:<button className="button primary small" disabled={busy} onClick={()=>act(()=>call('studio/artwork/approve',{job_ids:[job.id],assets:[job.result]}))}><Check size={14}/>Giữ mẫu này</button>}</>:job.state==='failed'?<><p>{job.error||'Mẫu hình chưa tạo xong.'}</p><button className="button small" disabled={busy} onClick={()=>act(()=>call(`artwork/jobs/${job.id}/retry`,{}))}>Thử lại tạo hình</button></>:<p className="studio-working"><LoaderCircle size={15} className="spin"/>Đang chuẩn bị mẫu hình…</p>}
  </section>;
}

function EpisodeReview({episode:e,jobs,characters,busy,act,action,edit,advanced,assets,refresh}:{episode:EpisodeSpec;jobs:Job[];characters:CharacterDefinition[];busy:boolean;act:Act;action:(name:string)=>Promise<void>;edit:()=>void;advanced:()=>void;assets:()=>void;refresh:()=>Promise<void>}){
  const stage=jobs.find(j=>j.episode_id===e.id&&j.state==='running')?.stage;
  const progress:Record<string,string>={story_cast:'Mình đang thiết kế đúng dàn vai theo truyện, kiểm tra từng hình và tự sửa vai chưa đạt.',assemble:'Mình đang ghép các cảnh bạn đã duyệt.',scene_render:'Mình đang dựng lại cảnh đã chọn, giữ các cảnh khác.',performance:'Mình đang chuẩn bị ảnh miệng nói và miệng nghỉ để bạn duyệt.',creative:'Mình đang viết và đọc thử lời thoại.',art:'Mình đang ghép nhân vật và bối cảnh.',production:'Mình đang chuẩn bị bản dựng.',render:'Mình đang dựng clip riêng cho từng cảnh.',qa:'Mình đang kiểm tra bản xem thử.',qa_repair:'Mình đang đọc báo cáo QA và tìm cách sửa.',auto_assets:'Mình đang tìm nguồn tham chiếu và tạo những hình còn thiếu. Bộ hình mới sẽ hiện ở đây để bạn chọn.'};
  return <aside className="studio-review panel" aria-label="Bản nháp của bạn">
    <div className="studio-review-heading"><span className="round-icon"><Sparkles size={19}/></span><div><span className="eyebrow">BẢN NHÁP CỦA BẠN</span><h2>{e.script?.title||e.cast_blueprint?.title||'Câu chuyện đang thành hình'}</h2></div></div>
    {e.duration>0&&<p className="studio-duration">{e.duration.toFixed(0)} giây · {e.video_format==='landscape'?'Video ngang':'Video dọc'}</p>}
    {e.script&&e.checkpoint!=='story_cast_ready'&&<StoryCast script={e.script} busy={busy} onRebuild={e.status!=='running'&&e.checkpoint!=='story_cast_ready'?()=>{void action('rebuild_cast');}:undefined}/>}
    {e.checkpoint==='story_cast_pending'&&e.cast_blueprint&&<section className="studio-story-cast"><h3>Dàn vai đang chuẩn bị</h3><p>{e.cast_blueprint.world}</p><div>{e.cast_blueprint.roles.map(role=>{const ready=e.prepared_cast.find(r=>r.name===role.name);return <figure key={role.key}>{ready?<img src={`/api/characters/${ready.character.id}/${ready.character.version}/preview`} alt={role.name}/>:<LoaderCircle size={28} className="spin"/>}<figcaption>{role.name}</figcaption><small>{ready?'Đã kiểm tra hình':'Đang chuẩn bị'}</small></figure>;})}</div><p>Bộ hình và mẫu giọng sẽ có nút duyệt khi hoàn tất.</p></section>}
    {e.status==='running'&&<div className="studio-running"><LoaderCircle className="spin" size={22}/><p>{progress[stage||'creative']||'Mình đang chuẩn bị bản nháp.'}</p><button className="text-button" disabled={busy} onClick={()=>action('pause')}><Pause size={14}/>Tạm dừng</button></div>}
    {e.status==='draft'&&<><p>{e.idea}</p><button className="button primary" disabled={busy} onClick={()=>action('run')}><Play size={15}/>Làm bản nháp</button></>}
    {e.status==='paused'&&<><p>Bản nháp đã được giữ lại.</p><button className="button primary" disabled={busy} onClick={()=>action('resume')}><Play size={15}/>Tiếp tục</button></>}
    {e.status==='attention'&&<QARecovery episode={e} busy={busy} retry={()=>{void action('retry');}} assets={assets} edit={edit}/>}
    {e.status==='script_review'&&e.script&&<><p>Xem lời thoại trước khi mình dựng nhé. Bạn có thể nhắn để sửa một cảnh.</p><div className="studio-script">{e.script.scenes.map((scene,i)=><section key={scene.id}><h3>Cảnh {i+1}</h3>{scene.speech?.length?scene.speech.map((t,n)=><p key={n}><strong>{t.speaker_id===null?'Người dẫn truyện':storyName(e,characters,t.speaker_id)}:</strong> {t.text}</p>):scene.dialogue.length?scene.dialogue.map((t,n)=><p key={n}><strong>{storyName(e,characters,t.speaker_id)}:</strong> {t.text}</p>):<p>{scene.narration}</p>}<small>{scene.visual}</small></section>)}</div><div className="studio-review-actions"><button className="button primary" disabled={busy} onClick={()=>action('approve_script')}><Check size={15}/>{e.script.cast?.length?'Dùng kịch bản và dàn vai':'Dùng kịch bản, làm tiếp'}</button><button className="text-button" onClick={edit}>Nhắn yêu cầu sửa</button></div></>}
    {e.status==='asset_review'&&<AssetReview episode={e} busy={busy} act={act}/>}
    {e.cast_preview&&<div><p className="hint">Đoạn mẫu hình và giọng · Chưa duyệt sản xuất</p><video controls preload="none" className="studio-film" src={file(e.cast_preview)}/></div>}
    <SceneReviewPanel episode={e} busy={busy} refresh={refresh} onEdit={advanced}/>
    {e.artifacts.video&&<video controls preload="metadata" className="studio-film" src={file(e.artifacts.video)} poster={e.artifacts.thumbnail?file(e.artifacts.thumbnail):undefined}/>}
    {e.status==='video_review'&&<div className="studio-review-actions"><p>Đây là bản xem thử. Xem rồi chọn giữ bản này hoặc nhắn phần muốn sửa nhé.</p><button className="button primary" disabled={busy||!e.qa?.passed} onClick={()=>action('approve_video')}><Check size={15}/>Giữ bản video này</button><button className="text-button" onClick={edit}>Nhắn yêu cầu sửa</button></div>}
    {e.status==='approved'&&<><p className="studio-complete"><Check size={16}/>Video đã được bạn chọn.</p><div className="download-row">{Object.entries(e.artifacts).filter(([name])=>['video','subtitles','thumbnail'].includes(name)).map(([name,path])=><a key={name} className="button small" href={`${file(path)}?download=true`}><ArrowDownToLine size={14}/>{{video:'Video MP4',subtitles:'Phụ đề',thumbnail:'Ảnh bìa'}[name]}</a>)}</div></>}
    <button className="text-button studio-detail-link" onClick={advanced}>Mở chỉnh sửa chi tiết <ChevronRight size={14}/></button>
  </aside>;
}

function AssetReview({episode,busy,act}:{episode:EpisodeSpec;busy:boolean;act:Act}){
  const [review,setReview]=useState<StudioAssetReview|null>(null),[error,setError]=useState('');
  useEffect(()=>{let active=true;setReview(null);setError('');call<StudioAssetReview>(`studio/episodes/${episode.id}/review`).then(v=>{if(active)setReview(v);}).catch(e=>{if(active)setError(e.message);});return()=>{active=false;};},[episode.id,episode.revision]);
  if(error)return <p role="alert">{error}</p>;
  if(!review)return <p className="studio-working"><LoaderCircle size={15} className="spin"/>Đang mở bản hình…</p>;
  const pending=review.parts.filter(p=>!p.approved),shown=pending.length?pending:review.parts;
  return <div>{review.cast_blueprint?<><h3>{review.cast_blueprint.title}</h3><p>{review.cast_blueprint.world}</p><p className="hint">Bảng màu: {review.cast_blueprint.palette}</p><p>Xem đúng tuổi, trang phục và đặc điểm từng vai. Hình đạt QA vẫn chờ bạn chọn.</p></>:<p>Đây là những hình sẽ dùng trong tập. Kiểm tra nét vẽ và độ khớp của bộ miệng nói trước khi chọn.</p>}<div className="studio-assets-grid">{shown.map(p=><figure key={`${p.id}-${p.version}`}><a href={`/api/library/parts/${p.id}/${p.version}/preview`} target="_blank" rel="noreferrer"><img src={`/api/library/parts/${p.id}/${p.version}/preview`} alt={p.name}/></a><figcaption>{p.name}</figcaption>{review.cast_blueprint?.roles.find(r=>r.name===p.name)?.design.requirements.map(v=><small style={{display:'block'}} key={v}>{v}</small>)}</figure>)}</div>{review.voice_samples?.map(sample=><div key={sample.cache_key}><p>Nghe giọng {review.characters.find(c=>c.id===sample.speaker_id)?.name}</p><audio controls preload="none" src={file(sample.path)}/></div>)}<button className="button primary" disabled={busy} onClick={()=>act(()=>call(`studio/episodes/${episode.id}/approve-assets`,{revision:review.revision,snapshot:review.snapshot}))}><Check size={15}/>{review.voice_samples?.length?'Tôi đã xem hình, nghe giọng và chọn bộ này':review.cast_blueprint?'Dùng dàn nhân vật này, viết tiếp kịch bản':'Dùng các hình này, dựng tiếp'}</button></div>;
}

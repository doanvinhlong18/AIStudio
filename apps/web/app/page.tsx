'use client';
import React,{useCallback,useEffect,useRef,useState} from 'react';
import {ArrowDownToLine,ArrowRight,AudioLines,Check,ChevronRight,Clapperboard,Clock3,Film,Flower2,FolderHeart,Layers3,LayoutDashboard,LoaderCircle,Pause,Play,Plus,RefreshCw,Search,Settings2,Sparkles,X} from 'lucide-react';
import type {AssetPart,CharacterDefinition,EpisodeSpec,Job,Series} from '@studio/contracts';

type Health={worker_online:boolean;router_configured:boolean;runtime:string;model:string;voice_installed:boolean;vision:boolean;cache:{items:number;hits:number}};
type Preview={id:string;duration:number;artifacts:Record<string,string>;human_approved:boolean};
type Metrics={agents:{role:string;calls:number;seconds:number;input_tokens:number;output_tokens:number;cached_tokens:number}[];stages:{stage:string;calls:number;seconds:number}[]};
type Data={series:Series;health:Health;parts:AssetPart[];characters:CharacterDefinition[];episodes:EpisodeSpec[];jobs:Job[];previews:Preview[];metrics:Metrics};
const labels:Record<string,string>={draft:'Bản nháp',running:'Đang sản xuất',script_review:'Duyệt kịch bản',asset_review:'Duyệt tài nguyên',video_review:'Duyệt video',approved:'Hoàn thành',paused:'Tạm dừng',attention:'Cần xử lý',queued:'Trong hàng đợi',completed:'Đã xong',failed:'Gặp lỗi',cancelled:'Đã bỏ qua'};
const stages:Record<string,string>={creative:'Kịch bản & giọng kể',art:'Storyboard & tài nguyên',production:'Kế hoạch dựng',render:'Dựng video',qa:'Kiểm tra chất lượng'};
const fileUrl=(path:string,download=false)=>`/api/files/${path}${download?'?download=true':''}`;
function latestVersions<T extends {id:string;version:number}>(values:T[]):T[]{
  const latest=new Map<string,T>();
  for(const value of values){if(!latest.has(value.id)||latest.get(value.id)!.version<value.version)latest.set(value.id,value);}
  return [...latest.values()];
}
async function api<T>(path:string,method='GET',body?:unknown):Promise<T>{
  const response=await fetch(`/api/${path}`,{method,headers:body===undefined?{}:{'Content-Type':'application/json'},body:body===undefined?undefined:JSON.stringify(body)});
  if(!response.ok){const error=await response.json().catch(()=>({detail:response.statusText}));throw new Error(typeof error.detail==='string'?error.detail:JSON.stringify(error.detail));}
  return response.json();
}
function Badge({status}:{status:string}){return <span className={`badge ${status}`}><i/>{labels[status]||status}</span>;}
function Empty({children}:{children:React.ReactNode}){return <div className="empty"><Flower2 size={34}/><p>{children}</p></div>;}

export default function Studio(){
  const [data,setData]=useState<Data|null>(null),[tab,setTab]=useState('overview'),[error,setError]=useState(''),[busy,setBusy]=useState(''),[query,setQuery]=useState(''),[kind,setKind]=useState(''),[idea,setIdea]=useState(''),[selected,setSelected]=useState<string|null>(null),[seriesForm,setSeriesForm]=useState<Series|null>(null),[sample,setSample]=useState(''),[viewed,setViewed]=useState(false),[expression,setExpression]=useState('neutral'),[progress,setProgress]=useState<Record<string,number>>({});
  const refresh=useCallback(async()=>{
    try{
      const [series,health,parts,characters,episodes,jobs,previews,metrics]=await Promise.all([api<Series>('series'),api<Health>('health'),api<AssetPart[]>('library/parts'),api<CharacterDefinition[]>('characters'),api<EpisodeSpec[]>('episodes'),api<Job[]>('jobs'),api<Preview[]>('previews'),api<Metrics>('metrics')]);
      setData({series,health,parts:latestVersions(parts),characters:latestVersions(characters),episodes,jobs,previews,metrics});setSeriesForm(old=>old||series);
    }catch(e){setError((e as Error).message);}
  },[]);
  const refreshTimer=useRef<ReturnType<typeof setTimeout>|null>(null);
  useEffect(()=>{
    refresh();const interval=setInterval(refresh,10000),events=new EventSource('/api/events');
    events.onmessage=event=>{
      const value=JSON.parse(event.data);
      if(value.kind==='render.progress')setProgress(p=>({...p,[value.episode_id]:value.data.progress}));
      if(!refreshTimer.current)refreshTimer.current=setTimeout(()=>{refreshTimer.current=null;refresh();},800);
    };
    return()=>{clearInterval(interval);events.close();if(refreshTimer.current)clearTimeout(refreshTimer.current);};
  },[refresh]);
  async function act(key:string,fn:()=>Promise<unknown>){setBusy(key);setError('');try{await fn();await refresh();}catch(e){setError((e as Error).message);}finally{setBusy('');}}
  const episode=data?.episodes.find(e=>e.id===selected);
  const pending=data?.episodes.filter(e=>e.status.endsWith('review')).length||0;
  const running=data?.episodes.filter(e=>e.status==='running').length||0;
  const done=data?.episodes.filter(e=>e.status==='approved').length||0;
  const nav=[{id:'overview',name:'Tổng quan',icon:LayoutDashboard},{id:'episodes',name:'Tập phim',icon:Clapperboard},{id:'library',name:'Thư viện',icon:FolderHeart},{id:'production',name:'Sản xuất',icon:Layers3},{id:'results',name:'Kết quả',icon:Film},{id:'series',name:'Series & giọng kể',icon:Settings2}];
  const goEpisode=(id:string)=>{setSelected(id);setTab('episodes');};
  const action=(id:string,name:string)=>act(`${id}-${name}`,()=>api(`episodes/${id}/actions`,'POST',{action:name}));
  function episodeButtons(e:EpisodeSpec){
    const map:Record<string,[string,string]>={draft:['run','Bắt đầu sản xuất'],paused:['resume','Tiếp tục'],attention:['retry','Thử lại'],script_review:['approve_script','Duyệt kịch bản'],asset_review:['approve_assets','Tiếp tục với tài nguyên đã duyệt'],video_review:['approve_video','Duyệt video cuối']};
    const entry=map[e.status];
    return <div className="actions">{entry&&<button className="button primary" disabled={!!busy} onClick={()=>action(e.id,entry[0])}>{e.status.endsWith('review')?<Check size={16}/>:<Play size={16}/>} {entry[1]}</button>}{e.status==='running'&&<button className="button" disabled={!!busy} onClick={()=>action(e.id,'pause')}><Pause size={16}/>Tạm dừng</button>}</div>;
  }
  function episodeRows(episodes:EpisodeSpec[]){return episodes.length?<div className="episode-list">{episodes.map((e,i)=><button className="episode-row" key={e.id} onClick={()=>goEpisode(e.id)}><div className={`episode-thumb thumb-${i%3}`}>{e.artifacts.thumbnail?<img src={fileUrl(e.artifacts.thumbnail)} alt="Ảnh tập phim"/>:<Film size={24}/>}</div><div className="episode-copy"><strong>{e.script?.title||e.idea}</strong><span>{new Date(e.created_at*1000).toLocaleDateString('vi-VN')} · {e.duration?`${e.duration.toFixed(0)} giây`:'Chưa dựng'} · v{e.revision}</span></div><Badge status={e.status}/><ChevronRight size={17}/></button>)}</div>:<Empty>Tập phim đầu tiên đang chờ ý tưởng của bạn.</Empty>;}

  return <div className="shell">
    <aside className="sidebar"><a className="brand" href="/"><span className="brand-symbol"><Flower2 size={27}/></span><span>Mầm<span className="brand-small">ANIMATION STUDIO</span></span></a>
      <div className="workspace"><span className="workspace-avatar">M</span><div><strong>Xưởng của bạn</strong><small>Không gian cá nhân</small></div><span className="local-pill">LOCAL</span></div>
      <div className="nav-label">KHÔNG GIAN SÁNG TẠO</div>
      <nav>{nav.map(item=><button key={item.id} className={tab===item.id?'nav-item active':'nav-item'} onClick={()=>setTab(item.id)}><item.icon size={19}/><span>{item.name}</span>{item.id==='production'&&running>0&&<b>{running}</b>}</button>)}</nav>
      <div className="sidebar-note"><Sparkles size={19}/><strong>Một thư viện, nhiều câu chuyện.</strong><p>Giữ nhân vật thân quen. Dành thêm chỗ cho những ý tưởng mới.</p></div>
      <div className="sidebar-bottom"><span className={`connection-dot ${data?.health.worker_online?'online':''}`}/><div><strong>{data?.health.worker_online?'Worker đang hoạt động':'Worker chưa kết nối'}</strong><small>Dữ liệu lưu trên máy của bạn</small></div></div>
    </aside>
    <main className="main">
      <header className="topbar"><div className="breadcrumb">Không gian cá nhân <ChevronRight size={13}/><span>{nav.find(n=>n.id===tab)?.name}</span></div><div className="topbar-right"><span className="codex-label"><span/>Codex · {data?.health.runtime==='native'?'Đăng nhập trực tiếp':'9Router'}</span><button className="icon-button" title="Làm mới" onClick={refresh}><RefreshCw size={17}/></button><div className="user-avatar">B</div></div></header>
      <div className="content">
        {error&&<div className="error" role="alert"><span>{error}</span><button onClick={()=>setError('')} aria-label="Đóng thông báo"><X size={17}/></button></div>}
        {!data?<div className="loading"><LoaderCircle className="spin"/> Đang mở xưởng sáng tạo…</div>:<>
        {(!data.series.voice_approved||!data.series.artwork_approved)&&tab!=='series'&&<button className="setup-banner" onClick={()=>setTab('series')}><Sparkles size={18}/><span>Chuẩn bị xưởng: nghe giọng kể và duyệt bộ nhân vật đầu tiên.</span><ArrowRight size={17}/></button>}
        {tab==='overview'&&<>
          <div className="page-heading"><div className="eyebrow">MỖI Ý TƯỞNG LÀ MỘT KHỞI ĐẦU</div><h1>Hôm nay, mình kể chuyện gì?</h1><p>Từ một ý tưởng nhỏ đến một thế giới chuyển động.</p></div>
          <section className="hero"><div className="hero-copy"><span className="hero-label"><span/> XƯỞNG HOẠT HÌNH CỦA BẠN</span><h2>Câu chuyện mới.<br/>Những người bạn quen.</h2><p>Lắp ghép nhân vật từ thư viện, thêm một chút sáng tạo.<br/>Để Codex cùng bạn làm phần còn lại.</p><button className="button dark" onClick={()=>{setTab('episodes');setSelected(null);}}><Plus size={17}/> Tạo tập phim mới <ArrowRight size={17}/></button><div className="hero-foot"><span>✧ 2D chibi</span><span>◷ 60–90 giây</span><span>▯ 9:16</span></div></div><div className="hero-art"><div className="art-orbit one"/><div className="art-orbit two"/><span className="art-star star-one">✳</span><span className="art-star star-two">✧</span><img className="hero-character first" src={`/api/characters/an/${data.characters.find(c=>c.id==='an')?.version||1}/preview?expression=happy`} alt="Nhân vật An"/><img className="hero-character second" src={`/api/characters/binh/${data.characters.find(c=>c.id==='binh')?.version||1}/preview?expression=happy`} alt="Nhân vật Bình"/><span className="floating-label"><Check size={13}/> Cùng một nhân vật, muôn câu chuyện</span></div></section>
          <div className="stats"><Stat icon={<Film/>} label="Tập phim" value={data.episodes.length} detail={`${done} tập đã hoàn thành`}/><Stat icon={<Layers3/>} label="Đang sản xuất" value={running} detail="Pipeline đang thực hiện"/><Stat icon={<Clock3/>} label="Chờ bạn duyệt" value={pending} detail="Một chút dấu ấn của bạn"/><Stat icon={<FolderHeart/>} label="Tài nguyên" value={data.parts.length} detail={`${data.characters.length} nhân vật · ${data.health.cache.hits} lượt dùng cache`}/></div>
          <div className="section-heading"><div><h2>Câu chuyện gần đây</h2><p>Tiếp tục từ nơi cảm hứng đang chờ.</p></div><button className="text-button" onClick={()=>setTab('episodes')}>Xem tất cả <ArrowRight size={15}/></button></div>
          <section className="panel">{episodeRows(data.episodes.slice(0,4))}</section>
          <div className="section-heading"><div><h2>Dàn nhân vật của bạn</h2><p>Thân quen trong từng khung hình.</p></div><button className="text-button" onClick={()=>setTab('library')}>Mở thư viện <ArrowRight size={15}/></button></div>
          <div className="character-grid">{data.characters.map((c,i)=><div className={`character-card character-${i%3}`} key={`${c.id}-${c.version}`}><div className="character-art"><img src={`/api/characters/${c.id}/${c.version}/preview?expression=happy`} alt={c.name}/><span className="version">v{c.version}</span></div><div className="character-info"><div><strong>{c.name}</strong><p>Rig chính diện · SVG module</p></div><span className={c.approved?'tiny-status approved':'tiny-status'}>{c.approved?'Đã duyệt':'Chờ duyệt'}</span></div></div>)}<button className="new-character" onClick={()=>setTab('library')}><span><Plus size={23}/></span><strong>Khám phá thư viện</strong><p>Tóc, trang phục và biểu cảm<br/>cho những người bạn mới.</p></button></div>
        </>}
        {tab==='episodes'&&<>
          <div className="page-heading"><div className="eyebrow">TỪ Ý TƯỞNG ĐẾN KHUNG HÌNH</div><h1>{episode?episode.script?.title||'Chi tiết tập phim':'Những câu chuyện của bạn'}</h1><p>Mỗi bước đều được lưu để bạn có thể tiếp tục bất cứ lúc nào.</p></div>
          {episode?<>
            <button className="text-button back" onClick={()=>setSelected(null)}>← Tất cả tập phim</button>
            <section className="panel episode-detail"><div className="section-heading"><div><Badge status={episode.status}/><p>Phiên bản {episode.revision} · {episode.duration.toFixed(1)} giây</p></div>{episodeButtons(episode)}</div><p className="idea-text">{episode.idea}</p>{episode.error&&<div className="error">{episode.error}</div>}
              {episode.status==='running'&&<div className="progress-line"><LoaderCircle size={17} className="spin"/><span>Đang thực hiện: {stages[data.jobs.find(j=>j.episode_id===episode.id&&j.state==='running')?.stage||'creative']}{progress[episode.id]!==undefined?` · ${progress[episode.id]}%`:''}</span></div>}
              {episode.artifacts.video&&<video className="video-preview" controls src={fileUrl(episode.artifacts.video)} poster={fileUrl(episode.artifacts.thumbnail)}/>}
              {episode.qa&&<div className="qa-box"><h3>{episode.qa.passed?'✓ Kiểm tra chất lượng đạt':'Cần kiểm tra lại'}</h3>{[...episode.qa.issues,...episode.qa.notes].map((n,i)=><p key={i}>{n}</p>)}</div>}
              {Object.keys(episode.artifacts).length>0&&<div className="download-row">{Object.entries(episode.artifacts).map(([name,path])=><a className="button" key={name} href={fileUrl(path,true)}><ArrowDownToLine size={15}/>{({video:'Video MP4',thumbnail:'Thumbnail',subtitles:'Phụ đề SRT',metadata:'Metadata',timeline:'Timeline'} as Record<string,string>)[name]||name}</a>)}</div>}
            </section>
            {episode.script&&<><div className="section-heading"><div><h2>Kịch bản & storyboard</h2><p>Sửa từng cảnh; các tài nguyên không đổi sẽ được dùng lại từ cache.</p></div></div><div className="scene-list">{episode.script.scenes.map((scene,i)=><SceneEditor key={`${episode.revision}-${scene.id}`} scene={scene} index={i} episode={episode} busy={!!busy} save={value=>act(`edit-${scene.id}`,()=>api(`episodes/${episode.id}/scenes/${scene.id}`,'PATCH',value))}/>)}</div></>}
          </>:<><section className="panel create-panel"><span className="round-icon"><Sparkles size={23}/></span><h2>Một ý tưởng nhỏ cũng đủ để bắt đầu.</h2><p>Kể về điều bạn muốn nhân vật trải qua. Codex sẽ giúp phát triển thành câu chuyện.</p><textarea value={idea} onChange={e=>setIdea(e.target.value)} placeholder="Ví dụ: An luôn muốn làm mọi việc thật nhanh, cho đến khi cùng Bình chăm một chậu cây nhỏ…" rows={4}/><div className="create-footer"><span>Giọng Việt · 60–90 giây · Video dọc</span><button className="button primary" disabled={!!busy||idea.trim().length<5} onClick={()=>act('create',async()=>{const e=await api<EpisodeSpec>('episodes','POST',{idea});setIdea('');setSelected(e.id);})}><Plus size={16}/>Tạo bản nháp</button></div></section><section className="panel">{episodeRows(data.episodes)}</section></>}
        </>}
        {tab==='library'&&<>
          <div className="page-heading"><div className="eyebrow">TẠO MỘT LẦN, KỂ NHIỀU LẦN</div><h1>Những mảnh ghép thân quen</h1><p>Phiên bản đã duyệt được giữ cố định trong từng tập phim.</p></div>
          <div className="library-tools"><label className="search"><Search size={17}/><input placeholder="Tìm tóc, trang phục, bối cảnh…" value={query} onChange={e=>setQuery(e.target.value)}/></label><select value={kind} onChange={e=>setKind(e.target.value)}><option value="">Tất cả chi tiết</option>{Object.entries({body:'Cơ thể',hair:'Tóc',outfit:'Trang phục',expression:'Biểu cảm',background:'Bối cảnh',prop:'Đạo cụ'}).map(([v,n])=><option key={v} value={v}>{n}</option>)}</select></div>
          <div className="parts-grid">{data.parts.filter(p=>(!kind||p.kind===kind)&&JSON.stringify([p.name,p.tags]).toLowerCase().includes(query.toLowerCase())).map(p=><div className="part-card" key={`${p.id}-${p.version}`}><div className="part-preview"><img src={`/api/library/parts/${p.id}/${p.version}/preview`} alt={p.name}/></div><div className="part-info"><strong>{p.name}</strong><span>{p.id} · v{p.version}</span>{p.approved?<span className="tiny-status approved">Đã duyệt</span>:<button className="button small" disabled={!!busy} onClick={()=>act(`part-${p.id}`,()=>api(`library/parts/${p.id}/${p.version}/approve`,'POST'))}><Check size={13}/>Duyệt chi tiết</button>}</div></div>)}</div>
          <div className="section-heading"><div><h2>Nhân vật & biểu cảm</h2></div><select value={expression} onChange={e=>setExpression(e.target.value)}>{['neutral','happy','sad','angry','surprised','thinking'].map(e=><option key={e}>{e}</option>)}</select></div><div className="character-grid">{data.characters.map(c=><div className="character-card character-0" key={`${c.id}-${c.version}`}><div className="character-art"><img src={`/api/characters/${c.id}/${c.version}/preview?expression=${expression}`} alt={c.name}/></div><div className="character-info"><strong>{c.name} · v{c.version}</strong>{!c.approved&&<button className="button small" disabled={!!busy} onClick={()=>act(`char-${c.id}`,()=>api(`characters/${c.id}/${c.version}/approve`,'POST'))}>Duyệt nhân vật</button>}</div></div>)}</div>
        </>}
        {tab==='results'&&<>
          <div className="page-heading"><div className="eyebrow">NHỮNG CÂU CHUYỆN ĐÃ THÀNH HÌNH</div><h1>Góc chiếu phim nhỏ</h1><p>Xem lại video và tải bộ file để lưu trữ hoặc đăng kênh thủ công.</p></div>
          <section className="panel">{episodeRows(data.episodes.filter(e=>!!e.artifacts.video))}</section>
          {data.previews.length>0&&<><div className="section-heading"><div><h2>Video kiểm thử kỹ thuật</h2><p>Truyện mẫu gốc kiểm tra TTS, hoạt hình và phụ đề. Các mẫu này chưa được người dùng duyệt.</p></div></div><div className="preview-grid">{data.previews.map(p=><section className="panel fixture-card" key={p.id}><video controls preload="metadata" src={fileUrl(p.artifacts.video)} poster={fileUrl(p.artifacts.thumbnail)}/><h3>{p.id}</h3><p>{p.duration.toFixed(2)} giây · 1080×1920 · 30 fps</p><span className="tiny-status">Video kiểm thử · Chưa duyệt</span><div className="download-row">{Object.entries(p.artifacts).map(([name,path])=><a className="button small" key={name} href={fileUrl(path,true)}><ArrowDownToLine size={13}/>{name}</a>)}</div></section>)}</div></>}
        </>}
        {tab==='production'&&<>
          <div className="page-heading"><div className="eyebrow">THEO DÕI TỪNG BƯỚC</div><h1>Xưởng đang chuyển động</h1><p>Công việc tiếp tục ở worker riêng khi bạn đóng dashboard.</p></div>
          <div className="stats"><Stat icon={<Play/>} label="Worker" value={data.health.worker_online?'Online':'Offline'} detail="Chạy scripts/start.ps1 để khởi động"/><Stat icon={<Sparkles/>} label="Model" value={data.health.model||'Chưa chọn'} detail={data.health.runtime}/><Stat icon={<RefreshCw/>} label="Cache" value={data.health.cache.hits} detail={`${data.health.cache.items} kết quả được lưu`}/></div>
          <section className="panel jobs-panel"><div className="section-heading"><h2>Hàng đợi công việc</h2><span className="subtle">2 Codex · 1 TTS · 1 Render</span></div>{data.jobs.length?<div className="table-scroll"><table><thead><tr><th>Công đoạn</th><th>Tập phim</th><th>Trạng thái</th><th>Lần chạy</th><th>Cập nhật</th></tr></thead><tbody>{data.jobs.map(j=><tr key={j.id} onClick={()=>goEpisode(j.episode_id)}><td><strong>{stages[j.stage]||j.stage}</strong>{j.error&&<small className="job-error">{j.error.slice(0,180)}</small>}</td><td>{j.episode_id}</td><td><Badge status={j.state}/></td><td>{j.attempts}</td><td>{new Date(j.updated_at*1000).toLocaleTimeString('vi-VN')}</td></tr>)}</tbody></table></div>:<Empty>Chưa có công việc trong hàng đợi.</Empty>}</section>
          <section className="panel jobs-panel"><div className="section-heading"><h2>Sử dụng Codex</h2><span className="subtle">Số liệu gateway cung cấp · Chưa quy đổi chi phí</span></div>{data.metrics.agents.length?<div className="table-scroll"><table><thead><tr><th>Vai trò</th><th>Lượt gọi</th><th>Thời gian</th><th>Input tokens</th><th>Output tokens</th><th>Cached tokens</th></tr></thead><tbody>{data.metrics.agents.map(m=><tr key={m.role}><td>{m.role}</td><td>{m.calls}</td><td>{m.seconds.toFixed(1)}s</td><td>{m.input_tokens.toLocaleString('vi-VN')}</td><td>{m.output_tokens.toLocaleString('vi-VN')}</td><td>{m.cached_tokens.toLocaleString('vi-VN')}</td></tr>)}</tbody></table></div>:<Empty>Số liệu xuất hiện sau khi Codex hoàn tất tác vụ.</Empty>}</section>
          {data.metrics.stages.length>0&&<section className="panel jobs-panel"><div className="section-heading"><h2>Thời gian công đoạn</h2></div><table><thead><tr><th>Công đoạn</th><th>Số lần hoàn tất</th><th>Tổng thời gian</th></tr></thead><tbody>{data.metrics.stages.map(s=><tr key={s.stage}><td>{stages[s.stage]||s.stage}</td><td>{s.calls}</td><td>{s.seconds.toFixed(1)}s</td></tr>)}</tbody></table></section>}
        </>}
        {tab==='series'&&seriesForm&&<>
          <div className="page-heading"><div className="eyebrow">CHUẨN BỊ CHO NHỮNG CÂU CHUYỆN</div><h1>Thế giới nhỏ của bạn</h1><p>Một phong cách, một giọng kể và những nhân vật nhất quán.</p></div>
          <div className="settings-grid"><section className="panel settings-panel"><h2>Thông tin series</h2>{([{key:'name',label:'Tên series'},{key:'audience',label:'Đối tượng xem'},{key:'style',label:'Phong cách'},{key:'rules',label:'Quy tắc nội dung'}] as const).map(f=><label className="field" key={f.key}><span>{f.label}</span><textarea rows={f.key==='rules'?3:2} value={seriesForm[f.key]} onChange={e=>setSeriesForm({...seriesForm,[f.key]:e.target.value})}/></label>)}<button className="button primary" disabled={!!busy} onClick={()=>act('series',()=>api('series','PUT',seriesForm))}>Lưu thay đổi</button></section>
          <div><section className="panel settings-panel"><span className="round-icon peach"><AudioLines/></span><h2>Giọng kể tiếng Việt</h2><p>Piper · VAIS-1000 · Một giọng kể local</p><button className="button" disabled={!!busy||!data.health.voice_installed} onClick={()=>act('voice',async()=>{const s=await api<{path:string}>('voice/sample','POST');setSample(s.path);})}>{busy==='voice'?<LoaderCircle className="spin" size={16}/>:<Play size={16}/>}Tạo mẫu để nghe</button>{sample&&<audio controls src={fileUrl(sample)}/>}<div className="approval-line">{data.series.voice_approved?<span className="tiny-status approved">Giọng kể đã được duyệt</span>:<button className="button primary" disabled={!!busy||!sample} onClick={()=>act('approve-voice',()=>api('series/approve-voice','POST'))}><Check size={15}/>Tôi đã nghe và duyệt giọng</button>}</div>{!data.health.voice_installed&&<p className="hint">Chạy scripts/download_voice.py để cài giọng kể.</p>}</section>
          <section className="panel settings-panel"><h2>Duyệt bộ khởi tạo</h2><div className="mini-cast">{data.characters.map(c=><img key={c.id} src={`/api/characters/${c.id}/${c.version}/preview?expression=happy`} alt={c.name}/>)}</div><button className="text-button" onClick={()=>setTab('library')}>Xem toàn bộ chi tiết <ArrowRight size={15}/></button>{data.series.artwork_approved?<p className="tiny-status approved">Bộ khởi tạo đã được duyệt</p>:<><label className="checkbox"><input type="checkbox" checked={viewed} onChange={e=>setViewed(e.target.checked)}/>Tôi đã xem nhân vật và các chi tiết trong thư viện.</label><button className="button primary" disabled={!viewed||!!busy} onClick={()=>act('approve-art',()=>api('library/approve-seed','POST'))}><Check size={15}/>Duyệt bộ khởi tạo</button></>}</section>
          <section className="panel settings-panel"><h3>Kết nối Codex</h3><p>{data.health.router_configured?'Đã cấu hình 9Router.':data.health.runtime==='native'?'Đang dùng đăng nhập Codex trực tiếp.':'Điền STUDIO_ROUTER_KEY và STUDIO_CODEX_MODEL trong .env.'}</p><p className="hint">Chạy doctor --live để kiểm tra JSON, công cụ và khả năng nhận ảnh. Khóa truy cập được giữ ở backend.</p></section></div></div>
        </>}
        <footer className="footer"><span><Flower2 size={14}/> Mầm Studio</span><span>Ý tưởng của bạn. Nhân vật của bạn. Câu chuyện của bạn.</span></footer>
        </>}
      </div>
    </main>
  </div>;
}
function Stat({icon,label,value,detail}:{icon:React.ReactNode;label:string;value:string|number;detail:string}){return <div className="stat"><div className="stat-head"><span>{label}</span><span className="stat-icon">{icon}</span></div><strong>{value}</strong><p>{detail}</p></div>;}
function SceneEditor({scene,index,episode,busy,save}:{scene:{id:string;narration:string;visual:string};index:number;episode:EpisodeSpec;busy:boolean;save:(value:unknown)=>Promise<void>}){
  const [narration,setNarration]=useState(scene.narration),[visual,setVisual]=useState(scene.visual);
  const art=episode.art?.scenes.find(s=>s.id===scene.id),[motion,setMotion]=useState(art?.actors[0]?.motion||'idle'),[expression,setExpression]=useState(art?.actors[0]?.expression||'neutral'),[camera,setCamera]=useState(episode.production?.scenes.find(s=>s.id===scene.id)?.camera||'static');
  const editable=episode.status!=='running';
  return <section className="panel scene-card"><div className="scene-number">{String(index+1).padStart(2,'0')}</div><div className="scene-body"><h3>Cảnh {index+1}<span>{scene.id}</span></h3><label className="field"><span>Lời kể</span><textarea disabled={!editable} rows={3} value={narration} onChange={e=>setNarration(e.target.value)}/></label><label className="field"><span>Mô tả hình ảnh</span><textarea disabled={!editable} rows={2} value={visual} onChange={e=>setVisual(e.target.value)}/></label>
    {art&&<div className="scene-controls"><label>Động tác<select value={motion} disabled={!editable} onChange={e=>setMotion(e.target.value as typeof motion)}>{['idle','nod','wave','point','walk','sit'].map(m=><option key={m}>{m}</option>)}</select></label><label>Biểu cảm<select value={expression} disabled={!editable} onChange={e=>setExpression(e.target.value as typeof expression)}>{['neutral','happy','sad','angry','surprised','thinking'].map(m=><option key={m}>{m}</option>)}</select></label><label>Camera<select value={camera} disabled={!editable} onChange={e=>setCamera(e.target.value as typeof camera)}>{['static','push','pan'].map(m=><option key={m}>{m}</option>)}</select></label></div>}
    <button className="button small" disabled={busy||!editable} onClick={()=>save(narration!==scene.narration||visual!==scene.visual?{narration,visual}:{motion,expression,camera})}>Lưu thay đổi cảnh</button>{!editable&&<span className="hint">Tạm dừng để chỉnh sửa.</span>}
  </div></section>;
}

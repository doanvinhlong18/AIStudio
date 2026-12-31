'use client';

import React,{useCallback,useEffect,useRef,useState} from 'react';
import {ArrowDownToLine,Check,Cloud,Copy,ExternalLink,Film,LoaderCircle,RefreshCw,Search,Upload} from 'lucide-react';
import type {EpisodeSpec} from '@studio/contracts';

type StoredFile={state:'uploaded'|'pending'|'retrying'|'local';bytes:number;local_url:string|null;r2_url:string|null;error:string|null};
type Video={id:string;episode_id:string;revision:number;title:string;status:string;duration:number;created_at:number;on_machine:boolean;artifacts:Record<string,StoredFile>;uploaded_files:number;total_files:number};
type Catalogue={enabled:boolean;videos:Video[];cloud_error:string|null;cloud_checked_at:number|null;has_more:boolean};
const fileLabels:Record<string,string>={video:'MP4',thumbnail:'Ảnh bìa',subtitles:'Phụ đề',metadata:'Metadata',timeline:'Timeline'};
const storageLabels={uploaded:'Đã lưu R2',pending:'Chờ tải lên R2',retrying:'Đang thử lại',local:'Chỉ trên máy'};

async function request<T>(url:string,method='GET'):Promise<T>{
  const response=await fetch(url,{method,cache:'no-store'});
  if(!response.ok){const body=await response.json().catch(()=>({detail:'Không kết nối được với studio.'}));throw new Error(typeof body.detail==='string'?body.detail:'Không thực hiện được yêu cầu.');}
  return response.json();
}

function size(bytes:number){return bytes>=1024**3?`${(bytes/1024**3).toFixed(1)} GB`:bytes>=1024**2?`${(bytes/1024**2).toFixed(1)} MB`:`${Math.max(1,Math.round(bytes/1024))} KB`;}

export function LegacyVideoLibrary({episodes,onOpenEpisode}:{episodes:EpisodeSpec[];onOpenEpisode:(id:string)=>void}){
  const [data,setData]=useState<Catalogue|null>(null),[error,setError]=useState(''),[loadingCloud,setLoadingCloud]=useState(false);
  const [query,setQuery]=useState(''),[filter,setFilter]=useState('all');
  const cloudBusy=useRef(false),limit=useRef(100),started=useRef(false),alive=useRef(true);
  const reload=useCallback(async(cloud=false)=>{
    if(cloudBusy.current)return;
    if(cloud){cloudBusy.current=true;setLoadingCloud(true);}
    try{
      const value=await request<Catalogue>(`/api/storage/r2/videos?refresh=${cloud}&limit=${limit.current}`);
      if(alive.current){setData(value);setError('');}
    }catch(e){if(alive.current)setError((e as Error).message);}
    finally{if(cloud){cloudBusy.current=false;if(alive.current)setLoadingCloud(false);}}
  },[]);
  useEffect(()=>{alive.current=true;return()=>{alive.current=false;};},[]);
  useEffect(()=>{
    if(!started.current){started.current=true;void (async()=>{await reload();if(alive.current)await reload(true);})();}
    else void reload();
  },[episodes,reload]);

  const videos=(data?.videos??[]).filter(v=>!!v.artifacts.video?.r2_url),saved=videos.filter(v=>v.artifacts.video?.r2_url).length;
  const pending=videos.filter(v=>['pending','retrying'].includes(v.artifacts.video?.state)).length;
  const shown=videos.filter(v=>{
    const state=v.artifacts.video?.state;
    return `${v.title} ${v.episode_id}`.toLocaleLowerCase('vi-VN').includes(query.trim().toLocaleLowerCase('vi-VN'))&&
      (filter==='all'||filter==='saved'&&state==='uploaded'||filter==='pending'&&['pending','retrying'].includes(state)||filter==='local'&&state==='local'||filter==='cloud'&&!v.on_machine);
  });
  return <div className="video-library">
    <div className="video-storage-summary">
      <div><Cloud size={19}/><span><strong>{saved}</strong> video đã lưu R2 <span className="subtle">· {pending} chờ tải</span></span></div>
      <div className="video-cloud-controls">
        {data&&!data.enabled&&<span className="subtle">Tự lưu đang tắt</span>}
        <button className="button small" disabled={loadingCloud} onClick={()=>{void reload(true);}}>{loadingCloud?<LoaderCircle size={14} className="spin"/>:<RefreshCw size={14}/>}Làm mới R2</button>
      </div>
    </div>
    {data?.cloud_checked_at&&<p className="video-updated">Đã đọc R2 lúc {new Date(data.cloud_checked_at*1000).toLocaleTimeString('vi-VN')}</p>}
    {(error||data?.cloud_error)&&<div className="error" role="alert">{error||data?.cloud_error}</div>}
    {loadingCloud&&<p className="video-loading" role="status"><LoaderCircle size={14} className="spin"/>Đang đọc danh sách video trên R2…</p>}
    <div className="video-library-toolbar">
      <label className="video-search"><Search size={16}/><input aria-label="Tìm video" value={query} onChange={e=>setQuery(e.target.value)} placeholder="Tìm video theo tên…"/></label>
      <select aria-label="Lọc nơi lưu video" value={filter} onChange={e=>setFilter(e.target.value)}><option value="all">Tất cả video</option><option value="saved">Đã lưu R2</option><option value="pending">Chờ tải / thử lại</option><option value="local">Chỉ trên máy</option><option value="cloud">Từ R2, chưa có trên máy</option></select>
    </div>
    {!data&&!error?<div className="empty"><LoaderCircle size={22} className="spin"/><p>Đang tải video…</p></div>:shown.length?<div className="video-library-grid">{shown.map(video=><VideoCard key={video.id} video={video} enabled={!!data?.enabled} onOpenEpisode={onOpenEpisode} refresh={()=>reload()}/>)}</div>:<div className="panel empty"><Film size={30}/><p>{videos.length?'Không có video khớp bộ lọc.':'Chưa có video. Video đã dựng hoặc đã lưu R2 sẽ xuất hiện tại đây.'}</p></div>}
    {data?.has_more&&limit.current<1000&&<button className="button video-load-more" disabled={loadingCloud} onClick={()=>{limit.current+=100;void reload(true);}}>Xem thêm video trên R2</button>}
  </div>;
}

function VideoCard({video:v,enabled,onOpenEpisode,refresh}:{video:Video;enabled:boolean;onOpenEpisode:(id:string)=>void;refresh:()=>Promise<void>}){
  const film=v.artifacts.video,ready=!!film?.r2_url,local=!!film?.local_url;
  const [source,setSource]=useState<'r2'|'local'>(ready?'r2':'local'),[busy,setBusy]=useState(false),[message,setMessage]=useState(''),[error,setError]=useState(''),[playError,setPlayError]=useState(false);
  useEffect(()=>{if(!local&&ready)setSource('r2');},[local,ready]);
  const useR2=source==='r2'&&ready,src=useR2?film.r2_url:film?.local_url;
  const thumbnail=v.artifacts.thumbnail,poster=(useR2?thumbnail?.r2_url:thumbnail?.local_url)||undefined;
  async function upload(){
    setBusy(true);setError('');setMessage('');
    try{await request(`/api/storage/r2/episodes/${encodeURIComponent(v.episode_id)}/sync`,'POST');setMessage('Đã đưa vào hàng đợi lưu R2.');await refresh();}
    catch(e){setError((e as Error).message);}finally{setBusy(false);}
  }
  async function copyLink(){
    setBusy(true);setError('');setMessage('');
    try{const link=await request<{url:string}>(`/api/storage/r2/videos/${v.id}/link/video`);await navigator.clipboard.writeText(link.url);setMessage('Đã sao chép link R2, dùng được trong 15 phút.');}
    catch(e){setError((e as Error).message);}finally{setBusy(false);}
  }
  function choose(value:'r2'|'local'){setSource(value);setPlayError(false);}
  return <section className="panel video-library-card">
    <div className="video-library-player">{src?<video key={source} controls preload="metadata" src={src} poster={poster} onError={()=>setPlayError(true)} aria-label={`Xem ${v.title}`}/>:<div className="empty"><Film size={30}/><p>Video không còn trên máy và chưa có bản R2.</p></div>}</div>
    <div className="video-library-details">
      <div className="video-card-heading"><h2>{v.title}</h2><span className={`video-storage-badge ${film?.state??'local'}`}><Cloud size={12}/>{storageLabels[film?.state??'local']}</span></div>
      <p className="video-card-meta">Bản {v.revision}{v.duration>0?` · ${v.duration.toFixed(0)} giây`:''}{v.created_at>0?` · ${new Date(v.created_at*1000).toLocaleDateString('vi-VN')}`:''}{film?.bytes>0?` · ${size(film.bytes)}`:''}{v.status==='approved'?' · Đã duyệt':''}</p>
      <div className="video-source-selector" aria-label="Nguồn phát video"><span>Phát từ</span><button className={useR2?'selected':''} disabled={!ready} aria-pressed={useR2} onClick={()=>choose('r2')}><Cloud size={13}/>R2</button><button className={!useR2?'selected':''} disabled={!local} aria-pressed={!useR2} onClick={()=>choose('local')}>Máy này</button></div>
      <p className="video-upload-detail">{v.uploaded_files}/{v.total_files} file đã lưu R2{!v.on_machine?' · Bản lưu từ R2':''}</p>
      {film?.error&&<p className="video-card-warning">{film.error}</p>}
      {playError&&<p className="video-card-warning" role="alert">Chưa phát được video từ {useR2?'R2':'máy này'}.{useR2&&local?' Bạn có thể chuyển sang Máy này.':' Hãy làm mới danh sách hoặc thử lại.'}</p>}
      <div className="download-row">{Object.entries(v.artifacts).map(([name,file])=>{
        const remote=useR2&&!!file.r2_url,href=remote?file.r2_url:file.local_url;
        return href?<a className="button small" key={name} href={`${href}?download=true`}><ArrowDownToLine size={13}/>{fileLabels[name]||name} · {remote?'R2':'Máy'}</a>:null;
      })}</div>
      <div className="video-card-actions">
        {ready&&<><a className="text-button" href={film.r2_url!} target="_blank" rel="noreferrer"><ExternalLink size={13}/>Mở bản R2</a><button className="text-button" disabled={busy} onClick={()=>{void copyLink();}}><Copy size={13}/>Sao chép link R2</button></>}
        {v.on_machine&&local&&v.uploaded_files<v.total_files&&<button className="button small" disabled={busy||!enabled} onClick={()=>{void upload();}}>{busy?<LoaderCircle size={13} className="spin"/>:<Upload size={13}/>} {film?.state==='retrying'?'Thử tải lại':'Lưu lên R2'}</button>}
        {v.on_machine&&<button className="text-button" onClick={()=>onOpenEpisode(v.episode_id)}>Mở tập phim</button>}
      </div>
      {message&&<p className="video-card-message" role="status"><Check size={13}/>{message}</p>}
      {error&&<p className="video-card-warning" role="alert">{error}</p>}
    </div>
  </section>;
}

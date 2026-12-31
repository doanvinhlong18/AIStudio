'use client';
import {useCallback,useEffect,useState} from 'react';
import {ArrowDownToLine,Cloud,Film,LoaderCircle,Play,RefreshCw,Search,Trash2,X} from 'lucide-react';
import type {R2Status,VideoLibraryItem} from '@studio/contracts';
import {videoApi} from './videoApi';

const states:Record<VideoLibraryItem['state'],string>={waiting_connection:'Chờ kết nối R2',queued:'Chờ tải lên',uploading:'Đang tải lên',ready:'Đã lưu trên R2',deleting:'Đang xóa trên R2',deleted:'Đã xóa',error:'Cần thử lại'};
const roles:Record<string,string>={video:'Video MP4',thumbnail:'Thumbnail',subtitles:'Phụ đề SRT',metadata:'Metadata',timeline:'Timeline'};
const url=(id:string,role:string,download=false)=>`/api/video-library/${id}/files/${role}${download?'?download=true':''}`;

export function VideoLibrary({onSettings}:{onSettings:()=>void}){
  const [items,setItems]=useState<VideoLibraryItem[]>([]),[status,setStatus]=useState<R2Status|null>(null),[selected,setSelected]=useState(''),[query,setQuery]=useState(''),[error,setError]=useState(''),[busy,setBusy]=useState(''),[remove,setRemove]=useState<VideoLibraryItem|null>(null),[loading,setLoading]=useState(true);
  const refresh=useCallback(async()=>{try{const [videos,connection]=await Promise.all([videoApi<VideoLibraryItem[]>('video-library'),videoApi<R2Status>('storage/r2')]);setItems(videos);setStatus(connection);}catch(e){setError((e as Error).message);}finally{setLoading(false);}},[]);
  useEffect(()=>{refresh();const timer=setInterval(refresh,3000);return()=>clearInterval(timer);},[refresh]);
  async function act(key:string,fn:()=>Promise<unknown>){setBusy(key);setError('');try{await fn();await refresh();}catch(e){setError((e as Error).message);}finally{setBusy('');}}
  const video=items.find(v=>v.id===selected),visible=items.filter(v=>v.title.toLocaleLowerCase('vi').includes(query.toLocaleLowerCase('vi')));
  const canView=(v:VideoLibraryItem)=>!v.deletion_requested&&(v.local_available||v.remote_available);
  return <>
    <div className="page-heading"><div className="eyebrow">NHỮNG CÂU CHUYỆN ĐÃ THÀNH HÌNH</div><h1>Kho video</h1><p>Giữ video trên R2, xem khi cần và tải về máy khi bạn chọn.</p></div>
    <section className="panel vault-toolbar"><div><Cloud size={22}/><span>{status?.configured?`${status.bucket} · ${status.enabled?'Tự tải lên đang bật':'Tự tải lên đang tắt'}`:'Chưa kết nối kho R2'}</span></div><div className="actions"><button className="button" onClick={onSettings}>Thiết lập R2</button><button className="button" disabled={!!busy||!status?.configured} onClick={()=>act('sync',()=>videoApi('video-library/sync','POST'))}>{busy==='sync'?<LoaderCircle className="spin" size={16}/>:<RefreshCw size={16}/>} Đồng bộ kho</button></div></section>
    {!status?.configured&&!loading&&<p className="hint">Nhập cặp khóa trong Thiết lập R2. Video local được giữ nguyên trong lúc chờ kết nối.</p>}
    {error&&<div className="error" role="alert">{error}</div>}
    <label className="search vault-search"><Search size={17}/><input aria-label="Tìm video" placeholder="Tìm câu chuyện…" value={query} onChange={e=>setQuery(e.target.value)}/></label>
    {video&&canView(video)&&<section className="panel vault-player"><button className="icon-button vault-close" aria-label="Đóng video" onClick={()=>setSelected('')}><X size={18}/></button><video key={video.id} controls preload="none" src={url(video.id,'video')} poster={video.files.some(f=>f.role==='thumbnail')?url(video.id,'thumbnail'):undefined}/><div><h2>{video.title}</h2><p>{video.human_approved?'Đã duyệt cuối':'Bản đạt QA · Chờ bạn duyệt cuối'} · v{video.revision}</p><div className="download-row">{video.files.map(file=><a className="button small" href={url(video.id,file.role,true)} key={file.role}><ArrowDownToLine size={15}/>{roles[file.role]}</a>)}</div></div></section>}
    {loading?<p className="loading"><LoaderCircle className="spin"/> Đang mở kho…</p>:visible.length?<div className="vault-grid">{visible.map(item=><section className="panel vault-card" key={item.id}>
      <button className="vault-poster" disabled={!canView(item)} onClick={()=>setSelected(item.id)} aria-label={`Xem ${item.title}`}>{canView(item)&&item.files.some(f=>f.role==='thumbnail')?<img loading="lazy" src={url(item.id,'thumbnail')} alt={item.title}/>:<Film size={36}/>}<span><Play size={18}/>{item.duration.toFixed(0)} giây</span></button>
      <div className="vault-card-copy"><h3>{item.title}</h3><p>v{item.revision} · {new Date(item.created_at*1000).toLocaleDateString('vi-VN')} · {(item.files.find(f=>f.role==='video')!.size/1024/1024).toFixed(1)} MB</p><span className={`tiny-status ${item.state==='ready'?'approved':''}`}>{states[item.state]}{item.state==='uploading'?` · ${item.progress}%`:''}</span><p className="hint">{item.human_approved?'Đã duyệt cuối':'Chờ duyệt video cuối'}</p>
      {(item.state==='uploading'||item.state==='deleting')&&<progress max={100} value={item.state==='uploading'?item.progress:undefined} aria-label={states[item.state]}/>}
      {item.error&&<p className="error" role="alert">{item.error}</p>}
      <div className="actions">{canView(item)&&<a className="button small" href={url(item.id,'video',true)}><ArrowDownToLine size={15}/>Tải MP4</a>}{item.state==='error'&&<button className="button small" disabled={!!busy} onClick={()=>act(item.id,()=>videoApi(`video-library/${item.id}/retry`,'POST'))}><RefreshCw size={14}/>Thử lại</button>}<button className="button small danger" disabled={!!busy||item.state==='deleting'} onClick={()=>setRemove(item)}><Trash2 size={14}/>Xóa</button></div></div>
    </section>)}</div>:<div className="empty"><Film size={34}/><p>{query?'Không tìm thấy video.':'Video đạt QA sẽ tự xuất hiện ở đây. Máy mới dùng Đồng bộ kho sau khi kết nối R2.'}</p></div>}
    {remove&&<div className="vault-modal-backdrop"><section className="panel vault-modal" role="dialog" aria-modal="true" aria-labelledby="delete-video-title"><h2 id="delete-video-title">Xóa “{remove.title}”?</h2><p>Xóa vĩnh viễn video, thumbnail, phụ đề và file xuất đi kèm trên R2 cùng bản xuất local. Kịch bản và tài nguyên nhân vật vẫn được giữ.</p><div className="actions"><button autoFocus className="button" disabled={!!busy} onClick={()=>setRemove(null)}>Giữ video</button><button className="button danger" disabled={!!busy} onClick={()=>act('delete',async()=>{await videoApi(`video-library/${remove.id}`,'DELETE');setRemove(null);if(selected===remove.id)setSelected('');})}>Xóa khỏi kho và R2</button></div></section></div>}
  </>;
}

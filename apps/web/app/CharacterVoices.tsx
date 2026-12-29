'use client';
import React,{useEffect,useState} from 'react';
import type {CharacterDefinition,CharacterVoice} from '@studio/contracts';

type Catalog={installed:boolean;presets:{id:string;label:string}[]};
async function request<T>(path:string,method='GET',body?:unknown):Promise<T>{
  const response=await fetch(`/api/${path}`,{method,headers:body?{'Content-Type':'application/json'}:{},body:body?JSON.stringify(body):undefined});
  const value=await response.json();
  if(!response.ok)throw new Error(typeof value.detail==='string'?value.detail:JSON.stringify(value.detail));
  return value;
}

export function CharacterVoices({characters}:{characters:CharacterDefinition[]}){
  const [catalog,setCatalog]=useState<Catalog|null>(null),[profiles,setProfiles]=useState<CharacterVoice[]>([]);
  const [selected,setSelected]=useState<Record<string,string>>({}),[samples,setSamples]=useState<Record<string,string>>({});
  const [listened,setListened]=useState<Record<string,boolean>>({}),[busy,setBusy]=useState(''),[error,setError]=useState('');
  async function load(){const [c,p]=await Promise.all([request<Catalog>('voices/catalog'),request<CharacterVoice[]>('character-voices')]);setCatalog(c);setProfiles(p);}
  useEffect(()=>{load().catch(e=>setError(e.message));},[]);
  async function act(id:string,fn:()=>Promise<void>){setBusy(id);setError('');try{await fn();await load();}catch(e){setError((e as Error).message);}finally{setBusy('');}}
  return <section className="panel settings-panel character-voices">
    <h2>Giọng cố định của nhân vật</h2>
    <p>Mỗi nhân vật giữ một giọng qua các tập. Đổi giọng tạo phiên bản mới; tập đã tạo vẫn giữ bản cũ đến khi bạn chủ động cập nhật.</p>
    {error&&<div className="error">{error}</div>}
    {catalog&&!catalog.installed&&<p className="hint">Chạy <code>.venv/Scripts/python.exe scripts/setup_vieneu.py</code> để cài giọng local.</p>}
    <div className="voice-cast-grid">{characters.map(char=>{
      const profile=profiles.find(p=>p.id===char.id),preset=selected[char.id]??profile?.preset??'';
      const key=`${char.id}@${profile?.version??0}`;
      return <div className="voice-character" key={char.id}>
        <div className="voice-character-heading"><img src={`/api/characters/${char.id}/${char.version}/preview`} alt={char.name}/><div><strong>{char.name}</strong><p>{profile?`${profile.preset} · Giọng v${profile.version}`:'Chưa gán giọng'}</p><span className={profile?.approved?'tiny-status approved':'tiny-status'}>{profile?.approved?'Đã khóa giọng':'Chờ nghe duyệt'}</span></div></div>
        <label className="field"><span>Preset giọng</span><select aria-label={`Giọng của ${char.name}`} value={preset} disabled={!!busy} onChange={e=>setSelected(v=>({...v,[char.id]:e.target.value}))}><option value="">Chọn giọng cho nhân vật</option>{catalog?.presets.map(p=><option key={p.id} value={p.id}>{p.label}</option>)}</select></label>
        <div className="actions"><button className="button small" disabled={!!busy||!preset||preset===profile?.preset} onClick={()=>act(char.id,async()=>{await request(`characters/${char.id}/voice`,'PUT',{preset,expected_version:profile?.version??0});})}>Lưu phiên bản giọng</button>
        {profile&&<button className="button small" disabled={!!busy||!catalog?.installed} onClick={()=>act(char.id,async()=>{const sample=await request<{path:string}>(`character-voices/${char.id}/${profile.version}/sample`,'POST');setSamples(v=>({...v,[key]:sample.path}));setListened(v=>({...v,[key]:false}));})}>{busy===char.id?'Đang xử lý…':'Tạo mẫu để nghe'}</button>}</div>
        {samples[key]&&<audio controls preload="metadata" src={`/api/files/${samples[key]}`} onEnded={()=>setListened(v=>({...v,[key]:true}))}/>}
        {profile&&!profile.approved&&<button className="button primary small" disabled={!!busy||!listened[key]} onClick={()=>act(char.id,async()=>{await request(`character-voices/${char.id}/${profile.version}/approve`,'POST');})}>Đã nghe, khóa giọng này</button>}
      </div>;
    })}</div>
  </section>;
}

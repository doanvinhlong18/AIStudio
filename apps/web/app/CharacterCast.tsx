'use client';

import {useState} from 'react';
import {Check,Pencil,X} from 'lucide-react';
import type {CharacterDefinition,CharacterIdentity} from '@studio/contracts';

type Props={
  characters:CharacterDefinition[];identities:CharacterIdentity[];selectedId?:string;
  onSelect:(id:string)=>void;busy:boolean;open:boolean;onOpen:(open:boolean)=>void;
  act:(work:()=>Promise<unknown>)=>Promise<void>;
  rename:(id:string,name:string,revision:number)=>Promise<unknown>;
};

export function CharacterCast({characters,identities,selectedId,onSelect,busy,open,onOpen,act,rename}:Props){
  const [editing,setEditing]=useState<{id:string;name:string;revision:number}|null>(null);
  const selected=identities.find(c=>c.id===selectedId);
  return <details className="studio-cast" open={open} onToggle={e=>onOpen(e.currentTarget.open)}>
    <summary>Nhân vật{selected?` · ${selected.name}`:''}</summary>
    <p>Chọn nhân vật để dùng trong yêu cầu. Bấm bút chì để đặt tên riêng.</p>
    <div className="studio-cast-grid">{characters.map(c=>{
      const identity=identities.find(p=>p.id===c.id);
      const name=identity?.name??c.name;
      return <div key={c.id} className={`studio-cast-card ${selectedId===c.id?'selected':''}`}>
        <button className="studio-cast-select" disabled={busy} aria-pressed={selectedId===c.id} aria-label={`Chọn ${name}`} onClick={()=>{setEditing(null);onSelect(c.id);}}>
          <img src={`/api/characters/${c.id}/${c.version}/preview`} alt={name}/>
          <span>{name}</span>
        </button>
        <button className="studio-cast-edit" disabled={busy||!identity} title={`Đổi tên ${name}`} aria-label={`Đổi tên ${name}`} onClick={()=>{onSelect(c.id);setEditing({id:c.id,name,revision:identity!.revision});}}><Pencil size={13}/></button>
      </div>;
    })}</div>
    {editing&&<form className="studio-name-editor" onSubmit={e=>{e.preventDefault();if(!busy&&editing.name.trim())void act(async()=>{await rename(editing.id,editing.name,editing.revision);setEditing(null);});}}>
      <label htmlFor="character-name">Tên nhân vật</label>
      <div><input id="character-name" autoFocus maxLength={150} value={editing.name} disabled={busy} onChange={e=>setEditing({...editing,name:e.target.value})}/>
        <button className="button primary small" type="submit" disabled={busy||!editing.name.trim()}><Check size={14}/>Lưu tên</button>
        <button className="button small" type="button" disabled={busy} onClick={()=>setEditing(null)}><X size={14}/>Hủy</button>
      </div>
      <small>Tên mới dùng cho yêu cầu tiếp theo. Hình, giọng và các video đã làm vẫn được giữ nguyên.</small>
    </form>}
  </details>;
}

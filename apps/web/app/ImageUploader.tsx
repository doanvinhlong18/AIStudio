'use client';

import React,{useEffect,useRef,useState} from 'react';
import {ImagePlus,LoaderCircle,X} from 'lucide-react';

export type UploadedImage={id:string;url:string;width:number;height:number;bytes:number;name:string};

export function ImageUploader({value,onChange,onBusy,label='Tải ảnh lên'}:{value:UploadedImage|null;onChange:(value:UploadedImage|null)=>void;onBusy:(busy:boolean)=>void;label?:string}){
  const [busy,setBusy]=useState(false),[error,setError]=useState('');
  const sequence=useRef(0),input=useRef<HTMLInputElement>(null),active=useRef(true),callback=useRef(onBusy);
  callback.current=onBusy;
  useEffect(()=>{active.current=true;return()=>{active.current=false;sequence.current++;callback.current(false);};},[]);
  async function select(file?:File){
    if(!file)return;
    const ticket=++sequence.current;
    setError('');
    if(file.size>18_000_000){setError('Ảnh tối đa 18 MB.');return;}
    if(!['image/png','image/jpeg','image/webp'].includes(file.type)){setError('Chọn ảnh PNG, JPEG hoặc WebP.');return;}
    setBusy(true);onBusy(true);
    try{
      const raw=await new Promise<string>((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(String(reader.result).split(',')[1]);reader.onerror=()=>reject(new Error('Không đọc được ảnh.'));reader.readAsDataURL(file);});
      const response=await fetch('/api/artwork/uploads',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({image_base64:raw})});
      const body=await response.json();
      if(!response.ok)throw new Error(typeof body.detail==='string'?body.detail:'Không tải được ảnh.');
      if(active.current&&ticket===sequence.current)onChange({...body,name:file.name});
    }catch(e){if(active.current&&ticket===sequence.current)setError((e as Error).message);}
    finally{if(active.current&&ticket===sequence.current){setBusy(false);onBusy(false);}}
  }
  return <div className="image-upload-box">
    <div className="image-upload-actions"><label className="button"><input ref={input} aria-label={label} type="file" accept="image/png,image/jpeg,image/webp" disabled={busy} onChange={e=>{void select(e.target.files?.[0]);e.target.value='';}}/>{busy?<LoaderCircle size={16} className="spin"/>:<ImagePlus size={16}/>} {busy?'Đang tải ảnh…':value?'Đổi ảnh':label}</label><span>PNG, JPEG, WebP · tối đa 18 MB</span></div>
    {value&&<div className="image-upload-preview"><img src={value.url} alt={`Ảnh đã tải lên: ${value.name}`}/><div><strong>{value.name}</strong><p>{value.width} × {value.height} px</p><button className="text-button" disabled={busy} onClick={()=>{sequence.current++;onChange(null);setError('');}}><X size={13}/>Bỏ ảnh</button></div></div>}
    {error&&<p className="image-upload-error" role="alert">{error}</p>}
  </div>;
}

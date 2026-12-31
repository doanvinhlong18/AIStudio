'use client';
import {useEffect,useState} from 'react';
import {Cloud,LoaderCircle} from 'lucide-react';
import type {R2Status} from '@studio/contracts';
import {videoApi} from './videoApi';

export function R2Settings(){
  const [form,setForm]=useState<R2Status|null>(null),[access,setAccess]=useState(''),[secret,setSecret]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState(''),[saved,setSaved]=useState(false);
  useEffect(()=>{videoApi<R2Status>('storage/r2').then(setForm).catch(e=>setError(e.message));},[]);
  async function save(event:React.FormEvent){
    event.preventDefault();if(!form)return;setBusy(true);setError('');setSaved(false);
    try{
      const value=await videoApi<R2Status>('storage/r2','PUT',{account_id:form.account_id,bucket:form.bucket,prefix:form.prefix,access_key_id:access||null,secret_access_key:secret||null,enabled:form.enabled,prune_local:form.prune_local});
      setForm(value);setAccess('');setSecret('');setSaved(true);
    }catch(e){setError((e as Error).message);}finally{setBusy(false);}
  }
  return <section className="panel settings-panel r2-settings" id="r2-settings"><span className="round-icon"><Cloud/></span><h2>Lưu trữ R2</h2><p>Video đã đạt QA được tự đưa vào kho. Khóa truy cập chỉ lưu ở backend trên máy này.</p>
    {error&&<p className="error" role="alert">{error}</p>}
    {form&&<form onSubmit={save}>
      <div className="r2-fields">{([{key:'account_id',label:'Cloudflare Account ID'},{key:'bucket',label:'Tên bucket'},{key:'prefix',label:'Thư mục trong bucket'}] as const).map(field=><label className="field" key={field.key}><span>{field.label}</span><input required value={form[field.key]} onChange={e=>{setSaved(false);setForm({...form,[field.key]:e.target.value});}} spellCheck={false}/></label>)}</div>
      <div className="r2-fields"><label className="field"><span>Access Key ID</span><input type="password" autoComplete="off" value={access} onChange={e=>setAccess(e.target.value)} placeholder={form.configured?'Để trống để giữ khóa hiện tại':'Nhập Access Key ID'} spellCheck={false}/></label><label className="field"><span>Secret Access Key</span><input type="password" autoComplete="new-password" value={secret} onChange={e=>setSecret(e.target.value)} placeholder={form.configured?'Để trống để giữ khóa hiện tại':'Nhập Secret Access Key'} spellCheck={false}/></label></div>
      <label className="checkbox"><input type="checkbox" checked={form.enabled} onChange={e=>setForm({...form,enabled:e.target.checked})}/>Tự tải video hoàn tất lên R2</label>
      <label className="checkbox"><input type="checkbox" checked={form.prune_local} onChange={e=>setForm({...form,prune_local:e.target.checked})}/>Dọn bản xuất media trên máy sau khi xác minh tải lên thành công</label>
      <p className="hint">Giữ dữ liệu tập phim, metadata, timeline và cache để chỉnh sửa. Tải video về máy bằng nút tải trong Kho video.</p>
      <button className="button primary" type="submit" disabled={busy}>{busy?<LoaderCircle size={16} className="spin"/>:<Cloud size={16}/>} {busy?'Đang kiểm tra đọc, ghi và xóa…':'Lưu và kiểm tra kết nối'}</button>
      {saved&&<p role="status" className="tiny-status approved">Đã kiểm tra thành công quyền ghi, đọc và xóa trên R2.</p>}
      {form.configured&&!saved&&<p className="hint">Đã lưu kết nối{form.checked_at?` · Kiểm tra ${new Date(form.checked_at*1000).toLocaleString('vi-VN')}`:''}.</p>}
    </form>}
    <p className="hint">Dùng cặp S3 Access Key của R2 có quyền Object Read & Write cho bucket này. <a href="https://developers.cloudflare.com/r2/api/tokens/" target="_blank" rel="noreferrer">Hướng dẫn tạo khóa</a></p>
  </section>;
}

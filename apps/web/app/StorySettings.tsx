'use client';
import type {Series} from '@studio/contracts';

export function VisualStyleSelect({value,onChange,disabled=false}:{value:string;onChange:(value:string)=>void;disabled?:boolean}){
  return <label className="field"><span>Nét vẽ</span><select value={value} disabled={disabled} onChange={e=>onChange(e.target.value)}><option value="series">Theo cấu hình series</option><option value="flat_2d">Hoạt hình 2D · viền đen, màu phẳng</option><option value="sticker">Sticker · viền kem, màu ấm</option></select></label>;
}

export function StorySettings({value,onChange,onSave,busy}:{value:Series;onChange:(series:Series)=>void;onSave:()=>void;busy:boolean}){
  return <section className="panel settings-panel"><h2>Hình ảnh & cách dựng</h2>
    <button className="button" type="button" onClick={()=>onChange({...value,cast_mode:'story',speech_mode:'mixed',visual_style:'flat_2d',video_format:'landscape',animation_mode:'limited_2d',target_seconds:300,show_captions:true,review_scenes:true})}>Chọn mẫu Kể chuyện 2D</button>
    <label className="field"><span>Dàn nhân vật cho tập mới</span><select value={value.cast_mode??'library'} onChange={e=>onChange({...value,cast_mode:e.target.value as Series['cast_mode']})}><option value="story">Thiết kế theo truyện · tuổi, trang phục và thời kỳ phù hợp</option><option value="library">Dùng nguyên dàn nhân vật trong thư viện</option></select></label>
    <p className="hint">Mẫu 5 phút, khung ngang, nét viền đen và diễn xuất nhẹ. Bạn có thể chỉnh thời lượng bên dưới.</p>
    <VisualStyleSelect value={value.visual_style??'series'} onChange={v=>onChange({...value,visual_style:v as Series['visual_style']})}/>
    <label className="field"><span>Khung hình</span><select value={value.video_format??'portrait'} onChange={e=>onChange({...value,video_format:e.target.value as Series['video_format']})}><option value="portrait">Dọc 9:16 · 1080 × 1920</option><option value="landscape">Ngang 16:9 · 1920 × 1080</option></select></label>
    <label className="field"><span>Diễn xuất</span><select value={value.animation_mode??'still'} onChange={e=>onChange({...value,animation_mode:e.target.value as Series['animation_mode']})}><option value="still">Tư thế tĩnh</option><option value="limited_2d">2D tiết chế · miệng nói và cử động nhẹ</option></select></label>
    <label className="field"><span>Thời lượng mục tiêu (giây)</span><input style={{display:'block',width:'100%',maxWidth:200}} type="number" min={60} max={1800} step={15} value={value.target_seconds??75} onChange={e=>onChange({...value,target_seconds:Number(e.target.value)})}/><small style={{display:'block',marginTop:8}}>Từ 1 đến 30 phút. Hệ thống đo lại bằng giọng thật; video dài cần thêm thời gian tạo.</small></label>
    <label className="checkbox"><input type="checkbox" checked={value.show_captions??true} onChange={e=>onChange({...value,show_captions:e.target.checked})}/>Hiện phụ đề trong video</label>
    <label className="checkbox"><input type="checkbox" checked={value.review_scenes??true} onChange={e=>onChange({...value,review_scenes:e.target.checked})}/>Xem và duyệt từng cảnh trước khi ghép video</label>
    <p className="hint">Ảnh nói và ảnh nghỉ được tạo từ đúng tư thế nhân vật, chờ bạn duyệt. Miệng đổi theo vùng có tiếng trong file giọng; chưa hỗ trợ khớp từng âm vị hay hoạt hình tay chân liên tục. Tập cũ giữ cấu hình đã lưu.</p>
    <button className="button primary" disabled={busy||!Number.isFinite(value.target_seconds)||value.target_seconds<60||value.target_seconds>1800} onClick={onSave}>Lưu cách dựng cho tập mới</button>
  </section>;
}

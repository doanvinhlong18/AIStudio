import type {EpisodeSpec} from '@studio/contracts';

export function QARecovery({episode:e,busy,retry,assets,edit}:{episode:EpisodeSpec;busy:boolean;retry:()=>void;assets:()=>void;edit:()=>void}){
  const blocked=e.checkpoint==='qa_repair_blocked'&&e.qa_repair;
  const failed=!!e.qa&&!e.qa.passed;
  const automatic=!!blocked&&e.qa_repair!.action==='needs_assets'&&e.auto_repair;
  const report=e.qa??e.qa_feedback;
  return <div className="studio-qa-recovery">
    <p>{blocked?(e.qa_repair!.action==='needs_assets'?'Truyện còn thiếu hình phù hợp. Studio có thể tự tìm nguồn, tạo hình và đưa cả bộ cho bạn duyệt.':'Có phần chưa thể sửa tự động. Xem mô tả bên dưới rồi nhắn điều bạn muốn thay đổi.'):failed?'Bản xem thử còn lỗi QA. Studio sẽ phân tích phần cần sửa và giữ lại những cảnh đã ổn.':e.error||'Có một phần cần bạn xem lại.'}</p>
    {blocked&&<ul>{e.qa_repair!.blockers.map((text,i)=><li key={i}>{text}</li>)}</ul>}
    {report&&!report.passed&&<details><summary>{e.qa?'Xem các lỗi QA':'Lỗi QA của bản dựng trước'}</summary><ul>{report.issues.map((text,i)=><li key={i}>{text}</li>)}</ul></details>}
    <div className="actions">
      {blocked&&<button className="button primary small" disabled={busy} onClick={automatic?retry:e.qa_repair!.action==='needs_assets'?assets:edit}>{automatic?'Để studio tự bổ sung':e.qa_repair!.action==='needs_assets'?'Bổ sung hình cho truyện':'Nhắn yêu cầu sửa'}</button>}
      {!automatic&&<button className="button" disabled={busy} onClick={retry}>{blocked?'Kiểm tra lại sau khi bổ sung':failed?'Phân tích và sửa lỗi':'Thử lại'}</button>}
    </div>
  </div>;
}

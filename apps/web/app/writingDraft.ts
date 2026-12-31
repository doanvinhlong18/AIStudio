import type {Screenplay,WritingScene,WritingRole,WritingLocation,WritingTurn,WritingSpeech} from '@studio/contracts';
export type DraftScene=Omit<WritingScene,'dialogue'|'speech'>&{dialogue:WritingTurn[];speech:WritingSpeech[]};
export type Draft=Omit<Screenplay,'scenes'|'roles'|'locations'>&{scenes:DraftScene[];roles:WritingRole[];locations:WritingLocation[]};

export function spokenText(scene:DraftScene){return scene.speech?.length?scene.speech.map(t=>t.text).join(' '):scene.narration||scene.dialogue.map(t=>t.text).join(' ');}
export function toMixedDraft(draft:Draft):Draft{return {...draft,scenes:draft.scenes.map(s=>({...s,narration:'',dialogue:[],speech:s.speech?.length?s.speech:[...(s.narration.trim()?[{role_id:null,text:s.narration}]:[]),...s.dialogue.map(t=>({role_id:t.role_id,text:t.text}))]}))};}
export function wordCount(text:string){return text.trim()?text.trim().split(/\s+/u).length:0;}
export function estimatedSeconds(draft:Draft){return Math.round(draft.scenes.reduce((n,s)=>n+wordCount(spokenText(s))/3.8+0.25,0));}
export function writingIssues(draft:Draft,mode:string){
  const issues:string[]=[];
  if(!draft.title.trim())issues.push('Đặt tên cho kịch bản.');
  if(!draft.roles.length)issues.push('Thêm dàn vai để chuẩn bị nhân vật sau khi chốt.');
  if(draft.roles.length>8)issues.push('Bản sản xuất hiện hỗ trợ tối đa tám vai.');
  if(draft.roles.some(r=>!r.name.trim()))issues.push('Tên vai không được để trống.');
  if(new Set(draft.roles.map(r=>r.name.trim().toLocaleLowerCase('vi'))).size!==draft.roles.length)issues.push('Các vai cần tên riêng biệt.');
  draft.scenes.forEach((s,i)=>{
    if(!s.visual.trim())issues.push(`Cảnh ${i+1}: còn thiếu diễn biến hình ảnh.`);
    if(!spokenText(s).trim())issues.push(`Cảnh ${i+1}: chưa có ${mode==='dialogue'?'lời thoại':'lời kể'}.`);
    if(mode==='mixed'&&(!s.speech?.length||s.narration||s.dialogue.length||s.speech.some(t=>!t.text.trim())))issues.push(`Cảnh ${i+1}: hoàn thiện các đoạn dẫn/thoại theo thứ tự.`);
    if(mode==='narration'&&s.dialogue.length)issues.push(`Cảnh ${i+1}: đang có đối thoại trong bản lời kể.`);
    if(mode==='dialogue'&&(s.narration.trim()||s.dialogue.some(t=>!t.text.trim())))issues.push(`Cảnh ${i+1}: kiểm tra lại các lượt thoại.`);
    if(new Set((s.speech?.length?s.speech:s.dialogue).map(t=>t.role_id).filter(id=>id!==null)).size>2)issues.push(`Cảnh ${i+1}: tối đa hai nhân vật nói.`);
  });
  return issues;
}
export function moveScene(draft:Draft,id:string,offset:number):Draft{
  const scenes=[...draft.scenes],at=scenes.findIndex(s=>s.id===id),to=at+offset;
  if(at<0||to<0||to>=scenes.length)return draft;
  [scenes[at],scenes[to]]=[scenes[to],scenes[at]];
  return {...draft,scenes};
}
export function screenplayMarkdown(draft:Draft){
  const roles=new Map(draft.roles.map(r=>[r.id,r.name])),locations=new Map(draft.locations.map(l=>[l.id,l.name]));
  return [`# ${draft.title}`,draft.logline,draft.synopsis,'## Nhân vật',...draft.roles.map(r=>`- ${r.name}: ${r.description}`),'## Địa điểm',...draft.locations.map(l=>`- ${l.name}: ${l.description}`),...draft.scenes.map((s,i)=>`## Cảnh ${i+1} — ${locations.get(s.location_id)||s.location_id}\n\n${s.beat}\n\nHình ảnh: ${s.visual}\n\n${s.speech?.length?s.speech.map(t=>`${t.role_id===null?'Người dẫn truyện':roles.get(t.role_id)||t.role_id}: ${t.text}`).join('\n\n'):s.narration||s.dialogue.map(t=>`${roles.get(t.role_id)||t.role_id}: ${t.text}`).join('\n\n')}`)].join('\n\n');
}

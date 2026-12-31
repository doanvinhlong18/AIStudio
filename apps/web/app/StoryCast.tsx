import type {Script} from '@studio/contracts';

export function StoryCast({script,onRebuild,busy=false}:{script:Script;onRebuild?:()=>void;busy?:boolean}){
  if(!script.cast?.length)return null;
  return <section className="studio-story-cast" aria-label="Dàn vai trong truyện">
    <h3>Dàn vai trong truyện</h3>
    <p>Dàn vai của riêng truyện này. Bộ hình đã duyệt được dùng nhất quán trong các cảnh.</p>
    <div>{script.cast.map(role=><figure key={role.character.id}>
      <img src={`/api/characters/${role.character.id}/${role.character.version}/preview`} alt={role.name}/>
      <figcaption>{role.name}</figcaption>
    </figure>)}</div>
    {onRebuild&&<button className="button small" disabled={busy} onClick={onRebuild}>Thiết kế lại dàn vai theo bối cảnh truyện</button>}
  </section>;
}

import type {Script} from '@studio/contracts';

export function StoryCast({script}:{script:Script}){
  if(!script.cast?.length)return null;
  return <section className="studio-story-cast" aria-label="Dàn vai trong truyện">
    <h3>Dàn vai trong truyện</h3>
    <p>Tên vai dùng riêng cho tập này. Hình và giọng đã chọn được giữ nguyên.</p>
    <div>{script.cast.map(role=><figure key={role.character.id}>
      <img src={`/api/characters/${role.character.id}/${role.character.version}/preview`} alt={role.name}/>
      <figcaption>{role.name}</figcaption>
    </figure>)}</div>
  </section>;
}

import type {CharacterDefinition,EpisodeSpec} from '@studio/contracts';

export function storyName(episode:Pick<EpisodeSpec,'script'>,characters:Pick<CharacterDefinition,'id'|'name'>[],id:string):string{
  return episode.script?.cast?.find(role=>role.character.id===id)?.name??characters.find(c=>c.id===id)?.name??id;
}

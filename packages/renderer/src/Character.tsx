import React from 'react';

export const extract = (svg: string) => svg.slice(svg.indexOf('>') + 1, svg.lastIndexOf('</svg>'));
type Part = {id:string;version:number;svg:string};
type Ref = {id:string;version:number};
export type CharacterData = {id:string;version:number;body:Ref|null;hair:Ref|null;outfit:Ref|null;skin:string;scale:number};

export function Character({character, parts, expression, motion, frame, fps}: {
  character:CharacterData;parts:Part[];expression:string;motion:string;frame:number;fps:number;
}) {
  const t = frame / fps;
  const find = (r:Ref|null) => {
    if(!r)throw new Error('SVG rig requires a body, hair and outfit');
    const p = parts.find(p => p.id === r.id && p.version === r.version);
    if (!p) throw new Error(`Missing part ${r.id}@${r.version}`);
    return extract(p.svg).replaceAll('#f4c7ab',character.skin);
  };
  const arm = motion === 'wave' ? -115 + Math.sin(t * 9)*18 : motion === 'point' ? -90 : Math.sin(t*2)*2;
  const stride = motion === 'walk' ? Math.sin(t*8)*22 : 0;
  const body = find(character.body)
    .replace('data-joint="right-arm"',`transform="rotate(${arm} 635 526)"`)
    .replace('data-joint="left-leg"',`transform="rotate(${stride} 430 760)"`)
    .replace('data-joint="right-leg"',`transform="rotate(${-stride} 570 760)"`);
  const bob = motion === 'walk' ? Math.abs(Math.sin(t*8))*12 : Math.sin(t*2)*4;
  const nod = motion === 'nod' ? Math.sin(t*5)*4 : 0;
  const sitting = motion === 'sit' ? 'translate(0 115) scale(1 .87)' : '';
  const blink = frame % 110 < 4;
  const face = find({id:`expression-${expression}`,version:1});
  return <svg viewBox="0 0 1000 1000" style={{width:'100%',height:'100%',overflow:'visible'}}>
    <g transform={`translate(0 ${bob}) ${sitting}`}>
      <g dangerouslySetInnerHTML={{__html:body}} />
      <g dangerouslySetInnerHTML={{__html:find(character.outfit)}} />
      <g transform={`rotate(${nod} 500 430)`}>
        <g dangerouslySetInnerHTML={{__html:find(character.hair)}} />
        <g opacity={blink ? 0 : 1} dangerouslySetInnerHTML={{__html:face}} />
        {blink && <path d="M403 290 H443 M557 290 H597 M470 365 Q500 380 530 365" fill="none" stroke="#604451" strokeWidth="10" strokeLinecap="round"/>}
      </g>
    </g>
  </svg>;
}

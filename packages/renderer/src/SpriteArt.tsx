import React from 'react';
import {Img} from 'remotion';
import type {AssetPart} from '@studio/contracts';

export function SpriteArt({part,assetBase,frame,fps}:{part:AssetPart;assetBase:string;frame:number;fps:number}) {
  if(!part.image) throw new Error(`Sprite ${part.id} has no PNG`);
  // A generated pose is a still. Only a restrained breath is applied; no fake walk cycle.
  const breath = Math.sin(frame/fps*2.2)*0.003;
  return <Img src={`${assetBase}/${part.image.path}`} style={{width:'100%',height:'100%',objectFit:'contain',
    transform:`scale(${1-breath*0.4},${1+breath})`,transformOrigin:`${part.anchor[0]/10}% ${part.anchor[1]/10}%`}}/>;
}

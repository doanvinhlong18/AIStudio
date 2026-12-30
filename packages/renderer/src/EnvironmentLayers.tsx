import React from 'react';
import {Img} from 'remotion';
import type {AssetPart, EnvironmentLayer} from '@studio/contracts';

/** Layers share the scene camera; extra translation implements depth parallax. */
export function EnvironmentLayers({layers,parts,assetBase,pan}:{layers:EnvironmentLayer[];parts:AssetPart[];assetBase:string;pan:number}){
  return <>{layers.filter(layer=>layer.role!=='character').map(layer=>{
    const part=parts.find(p=>p.id===layer.asset?.id&&p.version===layer.asset.version);
    if(!part?.image)throw new Error(`Missing environment layer ${layer.id}`);
    const [width,height]=layer.size,[x,y]=layer.position,[ax,ay]=layer.anchor;
    return <Img key={layer.id} src={`${assetBase}/${part.image.path}`} style={{position:'absolute',
      width,height,left:x-width*ax,top:y-height*ay,zIndex:layer.z_index,
      transform:`translateX(${pan*(layer.parallax_factor-1)}px) scale(${layer.scale})`,
      transformOrigin:`${ax*100}% ${ay*100}%`,opacity:layer.opacity,mixBlendMode:layer.blend_mode,
      objectFit:'fill',pointerEvents:'none'}}/>;
  })}</>;
}

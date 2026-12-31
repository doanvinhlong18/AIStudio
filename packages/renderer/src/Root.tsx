import React from 'react';
import {AbsoluteFill, Audio, Composition, Img, Sequence, interpolate, registerRoot, useCurrentFrame, useVideoConfig} from 'remotion';
import type {Timeline, ScenePlan} from '@studio/contracts';
import {Character, extract} from './Character';
import {SpriteArt} from './SpriteArt';
import {EnvironmentLayers} from './EnvironmentLayers';
import {visibility,cameraZoom} from './timing';
import {isSpeaking,mouthAmount,performanceMotion,storyLayout,actorX,activeSpeaker,facingBlend,mirrorFor,speechActor} from './storyMotion';

export type Props = {timeline:Timeline;assetBase:string;sceneIndex?:number};
function Scene({scene,timeline,assetBase}:{scene:ScenePlan;timeline:Timeline;assetBase:string}) {
  const frame = useCurrentFrame();
  const {fps,width,height} = useVideoConfig();
  const layout=storyLayout(width,height),limited=timeline.animation_mode==='limited_2d';
  const background = timeline.parts.find(p=>p.id===scene.background.id && p.version===scene.background.version);
  if (!background) throw new Error(`Missing background ${scene.background.id}`);
  const zoom = cameraZoom(scene.camera,frame,scene.duration_frames);
  const pan = scene.camera === 'pan' ? interpolate(frame,[0,scene.duration_frames],[-20,20]) : 0;
  const opacity = scene.transition === 'fade' ? interpolate(frame,[0,10],[0,1],{extrapolateRight:'clamp'}) : 1;
  const cue = scene.cues.find(c=>frame/fps>=c.start && frame/fps<c.end);
  const characterLayer=scene.layers?.find(layer=>layer.role==='character');
  const focusWindows=scene.cues.some(c=>c.speaker_id)?scene.cues:(scene.speech_windows||[]);
  const speaker=activeSpeaker(focusWindows,frame,fps);
  const characterPlane:React.CSSProperties=characterLayer?{
    left:characterLayer.position[0]-characterLayer.size[0]*characterLayer.anchor[0],
    top:characterLayer.position[1]-characterLayer.size[1]*characterLayer.anchor[1],
    right:'auto',bottom:'auto',width:characterLayer.size[0],height:characterLayer.size[1],
    transform:`translateX(${pan*(characterLayer.parallax_factor-1)}px) scale(${characterLayer.scale})`,
    transformOrigin:`${characterLayer.anchor[0]*100}% ${characterLayer.anchor[1]*100}%`,
    opacity:characterLayer.opacity,mixBlendMode:characterLayer.blend_mode,
  }:{};
  let audioOffset = 0;
  return <AbsoluteFill style={{background:'#eee7e2',opacity}}>
    <AbsoluteFill style={{transform:`scale(${zoom}) translateX(${pan}px)`}}>
      {background.image?<Img src={`${assetBase}/${background.image.path}`} style={{position:'absolute',width:'100%',height:'100%',objectFit:'cover'}}/>:
        <svg viewBox="0 0 1000 1000" preserveAspectRatio="xMidYMid slice" style={{position:'absolute',width:'100%',height:'100%'}} dangerouslySetInnerHTML={{__html:extract(background.svg)}}/>}
      <EnvironmentLayers layers={scene.layers||[]} parts={timeline.parts} assetBase={assetBase} pan={pan}/>
      <div style={{position:'absolute',zIndex:90,top:layout.titleTop,left:width*0.05,right:width*0.05,fontSize:24,fontFamily:'Arial, sans-serif',letterSpacing:5,color:'#fff',fontWeight:700}}><span style={{display:'inline-block',background:'#302e40ee',padding:'12px 18px',borderRadius:12,lineHeight:1.5}}>{timeline.series_name.toLocaleUpperCase('vi')}</span></div>
      <AbsoluteFill style={{zIndex:50,...characterPlane}}>{scene.actors.map((actor,i)=>{
        const c=timeline.characters.find(c=>c.id===actor.character.id && c.version===actor.character.version);
        if (!c) throw new Error(`Missing character ${actor.character.id}`);
        const size=layout.actorSize*actor.scale*c.scale;
        const speakingActor=speechActor(actor,!!timeline.narrator_voice);
        const speaking=limited&&isSpeaking(speakingActor,scene.speech_windows||[],frame,fps);
        const opening=limited?mouthAmount(speakingActor,scene.speech_windows||[],frame,fps):0;
        const actorOpacity=visibility(actor,frame,scene.duration_frames);
        const stageX=actorX(actor,frame,scene.duration_frames)*width;
        const direction=facingBlend(actor,scene.actors,focusWindows,frame,fps,scene.duration_frames);
        const listening=!!speaker&&speaker!==actor.character.id&&scene.actors.some(a=>a.character.id===speaker);
        // Mount the resting body and the mouth composite for the entire scene.
        // Only mouth opacity changes; no swapping image URLs or body outlines per frame.
        const spriteRef=(limited?actor.rest_sprite:null)||actor.sprite || (c.render_mode==='sprite'?c.base_sprite:null);
        if(spriteRef){
          const sprite=timeline.parts.find(p=>p.id===spriteRef.id&&p.version===spriteRef.version);
          if(!sprite?.image)throw new Error(`Missing sprite ${spriteRef.id}`);
          const talking=limited&&actor.talking_sprite?timeline.parts.find(p=>p.id===actor.talking_sprite!.id&&p.version===actor.talking_sprite!.version):undefined;
          if(limited&&actor.talking_sprite&&!talking?.image)throw new Error(`Missing mouth sprite ${actor.talking_sprite.id}`);
          const patch=talking?.mouth_patch;
          const mouthClip=patch?`inset(${patch.y*100}% ${(1-patch.x-patch.width)*100}% ${(1-patch.y-patch.height)*100}% ${patch.x*100}%)`:undefined;
          const flip=mirrorFor(direction.current,sprite.sprite?.facing,sprite.sprite?.mirror_safe!==false);
          const oldFlip=mirrorFor(direction.previous,sprite.sprite?.facing,sprite.sprite?.mirror_safe!==false);
          const turning=flip!==oldFlip&&direction.mix<1;
          const drawing=(mirrored:boolean,alpha:number,key:string)=><div key={key} style={{position:'absolute',inset:0,opacity:alpha,transform:mirrored?'scaleX(-1)':'none',transformOrigin:`${sprite.anchor[0]/10}% ${sprite.anchor[1]/10}%`}}><SpriteArt part={sprite} assetBase={assetBase} frame={frame} fps={fps}/>{talking&&<div style={{position:'absolute',inset:0,opacity:opening,clipPath:mouthClip}}><SpriteArt part={talking} assetBase={assetBase} frame={frame} fps={fps}/></div>}</div>;
          return <React.Fragment key={i}>
            <div style={{position:'absolute',zIndex:50,width:size*0.48,height:30,opacity:actorOpacity,left:stageX-size*0.24,top:layout.foot-15,borderRadius:'50%',background:'#2e201c30',filter:'blur(12px)'}}/>
            <div data-character={actor.character.id} data-facing={direction.current} style={{position:'absolute',zIndex:50,width:size,height:size,opacity:actorOpacity,left:stageX-size*sprite.anchor[0]/1000,top:layout.foot-size*sprite.anchor[1]/1000,transform:limited?performanceMotion(actor.motion,frame,fps,speaking,listening):cue?.speaker_id===actor.character.id?'scale(1.025)':'scale(1)',transformOrigin:'bottom center'}}>
              {turning?drawing(oldFlip,1-direction.mix,'previous'):null}{drawing(flip,turning?direction.mix:1,'current')}
            </div>
          </React.Fragment>;
        }
        return <div key={i} style={{position:'absolute',zIndex:50,width:size,height:size,opacity:actorOpacity,left:stageX-size/2,top:layout.foot-size*0.975}}>
          <Character character={c} parts={timeline.parts} expression={actor.expression} motion={actor.motion} frame={frame} fps={fps}/>
        </div>;
      })}</AbsoluteFill>
      {scene.props.filter(ref=>!scene.layers?.some(layer=>layer.asset?.id===ref.id&&layer.asset.version===ref.version)).map((ref,i)=>{
        const part=timeline.parts.find(p=>p.id===ref.id && p.version===ref.version);
        if (!part) throw new Error(`Missing prop ${ref.id}`);
        return part.image?<Img key={i} src={`${assetBase}/${part.image.path}`} style={{position:'absolute',zIndex:55,width:layout.propSize,height:layout.propSize,left:width*0.075+i*layout.propSize*0.95,top:layout.propTop,objectFit:'contain'}}/>:
          <svg key={i} viewBox="0 0 1000 1000" style={{position:'absolute',zIndex:55,width:layout.propSize,height:layout.propSize,left:width*0.075+i*layout.propSize*0.95,top:layout.propTop}} dangerouslySetInnerHTML={{__html:extract(part.svg)}}/>;
      })}
      {(scene.prop_tracks||[]).map((track,i)=>{
        const part=timeline.parts.find(p=>p.id===track.asset.id&&p.version===track.asset.version);
        if(!part)throw new Error(`Missing prop track ${track.asset.id}`);
        const size=layout.propSize*track.scale,style:React.CSSProperties={position:'absolute',zIndex:55,width:size,height:size,left:track.x*width-size/2,top:track.y*height-size/2,opacity:visibility(track,frame,scene.duration_frames),objectFit:'contain'};
        return part.image?<Img key={`track-${i}`} src={`${assetBase}/${part.image.path}`} style={style}/>:<svg key={`track-${i}`} viewBox="0 0 1000 1000" style={style} dangerouslySetInnerHTML={{__html:extract(part.svg)}}/>;
      })}
    </AbsoluteFill>
    {scene.audio.map((audio,i)=>{
      const from=audioOffset;
      audioOffset+=Math.ceil(audio.duration*fps);
      return <Sequence key={i} from={from} durationInFrames={Math.max(1,Math.ceil(audio.duration*fps))} layout="none"><Audio src={`${assetBase}/${audio.path}`}/></Sequence>;
    })}
    {timeline.show_captions!==false&&cue && <div style={{position:'absolute',left:width*0.06,right:width*0.06,bottom:layout.captionBottom,textAlign:'center',display:'flex',justifyContent:'center'}}>
      <div style={{fontFamily:'Arial, sans-serif',fontWeight:700,fontSize:layout.captionFont,lineHeight:1.35,color:'#fff',background:'#302e40e8',padding:'22px 32px',borderRadius:26,whiteSpace:'pre-line',maxWidth:'100%',boxShadow:'0 8px 35px #20202a15'}}>{cue.text}</div>
    </div>}
  </AbsoluteFill>;
}
export function Film({timeline,assetBase,sceneIndex}:Props) {
  let cursor=0;
  const scenes=sceneIndex === undefined ? timeline.scenes : [timeline.scenes[sceneIndex]];
  return <AbsoluteFill>{scenes.map(scene=>{
    const from=cursor; cursor+=scene.duration_frames;
    return <Sequence key={scene.id} from={from} durationInFrames={scene.duration_frames}><Scene scene={scene} timeline={timeline} assetBase={assetBase}/></Sequence>;
  })}</AbsoluteFill>;
}
const defaults:Props={timeline:{animation_mode:'still',show_captions:true,series_name:'Chuyện nhỏ mỗi ngày',width:1080,height:1920,fps:30,scenes:[],parts:[],characters:[],voice_cast:{},narrator_voice:null,story_cast:[]},assetBase:''};
const Root=()=> <Composition id="Studio" component={Film} width={1080} height={1920} fps={30} durationInFrames={300} defaultProps={defaults}
  calculateMetadata={({props})=>({width:props.timeline.width,height:props.timeline.height,fps:props.timeline.fps,durationInFrames:Math.max(1,props.sceneIndex === undefined ? props.timeline.scenes.reduce((n,s)=>n+s.duration_frames,0) : props.timeline.scenes[props.sceneIndex].duration_frames)})}/>;
registerRoot(Root);

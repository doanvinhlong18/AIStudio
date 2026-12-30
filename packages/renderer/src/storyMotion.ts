type Window={start:number;end:number;speaker_id:string|null};
type Actor={character:{id:string};narrates?:boolean;motion:string};

export function isSpeaking(actor:Actor,windows:Window[],frame:number,fps:number){
  const seconds=frame/fps;
  return windows.some(w=>seconds>=w.start&&seconds<w.end&&(w.speaker_id===actor.character.id||w.speaker_id===null&&actor.narrates));
}

export function mouthOpen(speaking:boolean,frame:number,fps:number){
  // Two reviewed drawings driven by real speech activity. This is not phoneme alignment.
  return speaking&&Math.floor(frame/Math.max(1,Math.round(fps/10)))%2===0;
}

export function performanceMotion(motion:string,frame:number,fps:number,speaking:boolean){
  const t=frame/fps;
  const nod=motion==='nod'?Math.sin(t*5)*1.8:0;
  const sway=motion==='wave'||motion==='point'?Math.sin(t*2.4)*1.2:Math.sin(t*1.7)*0.35;
  const shift=motion==='walk'?Math.sin(t*1.3)*12:0;
  return `translate(${shift}px,${Math.sin(t*2)*2}px) rotate(${nod+sway}deg) scale(${speaking?1.012:1})`;
}

export function storyLayout(width:number,height:number){
  const horizontal=width>height;
  return {horizontal,foot:height*(horizontal?0.83:0.75),actorSize:horizontal?height*0.68:width*(800/1080),
    propSize:horizontal?height*0.23:300,propTop:horizontal?height*0.64:1160,
    captionBottom:horizontal?height*0.055:240,captionFont:horizontal?36:48,titleTop:horizontal?height*0.05:160};
}

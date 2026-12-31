type Window={start:number;end:number;speaker_id:string|null};
type Facing='left'|'right';
type Actor={character:{id:string};narrates?:boolean;motion:string;x?:number;facing?:'auto'|Facing;look_at?:string|null;view?:string;
  visible_from?:number;visible_until?:number;positions?:{at:number;x:number}[];gaze?:{at:number;facing:'auto'|Facing;look_at:string|null}[]};

export function isSpeaking(actor:Actor,windows:Window[],frame:number,fps:number){
  const seconds=frame/fps;
  return windows.some(w=>seconds>=w.start&&seconds<w.end&&(w.speaker_id===actor.character.id||w.speaker_id===null&&actor.narrates));
}

export function speechActor(actor:Actor,offscreenNarrator:boolean){return offscreenNarrator?{...actor,narrates:false}:actor;}

export function mouthOpen(speaking:boolean,frame:number,fps:number){
  // Compatibility helper: speech activity controls the mouth, never a fixed strobe.
  return speaking;
}

export function mouthAmount(actor:Actor,windows:Window[],frame:number,fps:number){
  const t=frame/fps,smooth=(x:number)=>{const p=Math.max(0,Math.min(1,x));return p*p*(3-2*p);};
  return windows.reduce((amount,w)=>{
    if(w.speaker_id!==actor.character.id&&!(w.speaker_id===null&&actor.narrates))return amount;
    const attack=smooth((t-w.start)/0.055),release=1-smooth((t-w.end)/0.09);
    return Math.max(amount,Math.min(attack,release));
  },0);
}

export function performanceMotion(motion:string,frame:number,fps:number,_speaking:boolean,listening=false){
  const t=frame/fps;
  const nod=motion==='nod'?Math.sin(t*5)*1.8:listening?Math.sin(t*3)*0.55:0;
  const sway=motion==='wave'||motion==='point'?Math.sin(t*2.4)*1.2:Math.sin(t*1.7)*0.35;
  const shift=motion==='walk'?Math.sin(t*1.3)*12:0;
  return `translate(${shift}px,${Math.sin(t*2)*2}px) rotate(${nod+sway}deg)`;
}

function fraction(frame:number,duration:number){return Math.max(0,Math.min(1,frame/Math.max(1,duration)));}

export function actorX(actor:Actor,frame:number,duration:number){
  const at=fraction(frame,duration),keys=actor.positions||[];
  if(!keys.length)return actor.x??0.5;
  let previous={at:0,x:actor.x??0.5};
  for(const next of keys){
    if(at<next.at){const p=Math.max(0,Math.min(1,(at-previous.at)/Math.max(1e-6,next.at-previous.at)));const ease=p*p*(3-2*p);return previous.x+(next.x-previous.x)*ease;}
    previous=next;
  }
  return previous.x;
}

export function activeSpeaker(windows:Window[],frame:number,fps:number){
  const seconds=frame/fps;
  const current=windows.find(w=>w.start<=seconds&&seconds<w.end);
  if(current?.speaker_id===null)return null;
  // Hold a speaker across the quiet gaps between words so listeners do not dart about.
  const spoken=windows.filter(w=>w.speaker_id!==null&&w.start<=seconds).sort((a,b)=>b.start-a.start);
  return spoken[0]?.speaker_id??windows.find(w=>w.speaker_id!==null)?.speaker_id??null;
}

export function actorFacing(actor:Actor,actors:Actor[],windows:Window[],frame:number,fps:number,duration:number):Facing{
  const at=fraction(frame,duration),gaze=[...(actor.gaze||[])].reverse().find(g=>g.at<=at);
  const fixed=gaze?.facing??actor.facing??'auto';
  if(fixed!=='auto')return fixed;
  const visible=actors.filter(other=>other.character.id!==actor.character.id&&at>=(other.visible_from??0)&&at<(other.visible_until??1));
  const explicit=gaze?gaze.look_at:actor.look_at;
  const speaker=activeSpeaker(windows,frame,fps);
  const target=visible.find(a=>a.character.id===explicit)||visible.find(a=>a.character.id===speaker)||
    [...visible].sort((a,b)=>Math.abs(actorX(a,frame,duration)-actorX(actor,frame,duration))-Math.abs(actorX(b,frame,duration)-actorX(actor,frame,duration)))[0];
  if(!target)return actor.facing==='left'?'left':'right';
  return actorX(target,frame,duration)<actorX(actor,frame,duration)?'left':'right';
}

export function facingBlend(actor:Actor,actors:Actor[],windows:Window[],frame:number,fps:number,duration:number){
  const current=actorFacing(actor,actors,windows,frame,fps,duration),span=Math.max(1,Math.round(fps*0.16));
  for(let t=frame;t>Math.max(0,frame-span);t--){
    const before=actorFacing(actor,actors,windows,t-1,fps,duration),after=actorFacing(actor,actors,windows,t,fps,duration);
    if(before!==after)return {previous:before,current,mix:Math.min(1,(frame-t)/span)};
  }
  return {previous:current,current,mix:1};
}

export function mirrorFor(facing:Facing,native?:string,mirrorSafe=true){
  if(!mirrorSafe||native==='front'||native==='back')return false;
  // Legacy PNG poses had no orientation metadata; the existing story drawings lean right.
  return facing!==(native==='left'?'left':'right');
}

export function storyLayout(width:number,height:number){
  const horizontal=width>height;
  return {horizontal,foot:height*(horizontal?0.83:0.75),actorSize:horizontal?height*0.68:width*(800/1080),
    propSize:horizontal?height*0.23:300,propTop:horizontal?height*0.64:1160,
    captionBottom:horizontal?height*0.055:240,captionFont:horizontal?36:48,titleTop:horizontal?height*0.05:160};
}

export type Window={visible_from?:number;visible_until?:number;fade_in?:number;fade_out?:number};
export function visibility(track:Window,frame:number,duration:number):number{
  const t=frame/Math.max(1,duration),start=track.visible_from??0,end=track.visible_until??1;
  if(t<start||t>=end)return 0;
  return Math.max(0,Math.min(1,track.fade_in?(t-start)/track.fade_in:1,track.fade_out?(end-t)/track.fade_out:1));
}
export function cameraZoom(camera:string,frame:number,duration:number):number{
  const t=Math.max(0,Math.min(1,frame/Math.max(1,duration)));
  return camera==='push'?1+0.1*t:camera==='pull'?1.1-0.1*t:1;
}

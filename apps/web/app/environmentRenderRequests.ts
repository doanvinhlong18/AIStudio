type KeyStorage = {getItem(key:string):string|null;setItem(key:string,value:string):void};

/** Keep retries idempotent, including after reload; a variation is an explicit action. */
export class EnvironmentRenderRequests {
  private keys=new Map<string,string>();
  private createKey:()=>string;
  private storage?:KeyStorage;

  constructor(createKey:()=>string=()=>crypto.randomUUID(),storage?:KeyStorage){
    this.createKey=createKey;
    this.storage=storage;
  }

  keyFor(environment:string,payload:unknown,newVariation=false):string{
    const signature=`studio.environment.render.v1:${JSON.stringify({environment,payload})}`;
    let key=newVariation?undefined:this.keys.get(signature);
    if(!key&&!newVariation){
      try{
        const saved=this.storage?.getItem(signature);
        if(saved&&/^[a-zA-Z0-9_-]{8,80}$/.test(saved))key=saved;
      }catch{/* Disabled/full session storage still allows in-memory retries. */}
    }
    if(!key)key=this.createKey();
    this.keys.set(signature,key);
    try{this.storage?.setItem(signature,key);}catch{/* Keep the in-memory key. */}
    return key;
  }
}

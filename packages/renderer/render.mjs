import {bundle} from '@remotion/bundler';
import {renderMedia, renderStill, selectComposition} from '@remotion/renderer';
import {createServer} from 'node:http';
import {readFile,stat,mkdir,rename} from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const here=path.dirname(fileURLToPath(import.meta.url));
const [input,output,dataDir,mode='video',sceneArg]=process.argv.slice(2);
if (!input || !output || !dataDir) throw new Error('render.mjs input.json output dataDir [video|still] [sceneIndex]');
const root=path.resolve(dataDir);
const server=createServer(async(req,res)=>{
  try {
    const target=path.resolve(root,'.'+decodeURIComponent(new URL(req.url,'http://localhost').pathname));
    if (!target.startsWith(root+path.sep)) {res.writeHead(403).end();return;}
    const info=await stat(target);
    const bytes=await readFile(target);
    const match=/bytes=(\d+)-(\d*)/.exec(req.headers.range || '');
    const headers={'Access-Control-Allow-Origin':'*','Accept-Ranges':'bytes','Content-Type':target.endsWith('.wav')?'audio/wav':target.endsWith('.png')?'image/png':'application/octet-stream'};
    if (match) {
      const start=Number(match[1]),end=Math.min(match[2]?Number(match[2]):info.size-1,info.size-1);
      res.writeHead(206,{...headers,'Content-Range':`bytes ${start}-${end}/${info.size}`,'Content-Length':end-start+1});res.end(bytes.subarray(start,end+1));
    } else {res.writeHead(200,{...headers,'Content-Length':info.size});res.end(bytes);}
  } catch {res.writeHead(404).end();}
});
await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
try {
  const port=server.address().port;
  const props={timeline:JSON.parse(await readFile(input,'utf8')),assetBase:`http://127.0.0.1:${port}`,...(sceneArg===undefined?{}:{sceneIndex:Number(sceneArg)})};
  const serveUrl=await bundle({entryPoint:path.join(here,'src/Root.tsx'),outDir:path.join(here,'../../.runtime/remotion-bundle'),enableCaching:true});
  const composition=await selectComposition({serveUrl,id:'Studio',inputProps:props});
  await mkdir(path.dirname(output),{recursive:true});
  const partial=output.replace(/(\.[^.]+)$/,'.partial$1');
  if (mode==='still') {
    await renderStill({serveUrl,composition,inputProps:props,output:partial,imageFormat:'png',frame:Math.min(30,composition.durationInFrames-1)});
  } else {
    await renderMedia({serveUrl,composition,inputProps:props,outputLocation:partial,codec:'h264',audioCodec:'aac',pixelFormat:'yuv420p',concurrency:2,crf:21,
      onProgress:({progress})=>process.stdout.write(JSON.stringify({kind:'render.progress',progress:Math.round(progress*100)})+'\n')});
  }
  await rename(partial,output);
} finally {server.close();}

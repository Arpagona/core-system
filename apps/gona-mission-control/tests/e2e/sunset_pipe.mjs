// Banc hors réseau. Seules les requêtes GET locales sont satisfaites, en mémoire.
// Les instantanés sont produits par le code Python de l'application.
import {spawn} from 'node:child_process';
import {readFileSync,writeFileSync,mkdtempSync,rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {extname} from 'node:path';
import {setTimeout as sleep} from 'node:timers/promises';
import assert from 'node:assert/strict';

export async function browser(snapshot,fixture=()=>null) {
  const dir=mkdtempSync(tmpdir()+'/sunset-');
  const proc=spawn(process.env.CHROME || 'google-chrome', [
    ...(process.env.FREE_RAF?['--disable-frame-rate-limit']:[]),
    '--headless=new','--remote-debugging-pipe','--user-data-dir='+dir,'--no-first-run',
    '--disable-background-networking','--use-gl=angle','--use-angle=swiftshader',
    '--enable-unsafe-swiftshader','--ignore-certificate-errors'
  ], {stdio:['ignore','ignore',process.env.DEBUG_PIPE?'inherit':'ignore','pipe','pipe']});
  let onFrame;
  let id=0, buf='', sessionId;
  const waiting=new Map(), errors=[], requests=[];
  function send(method,params={}) {
    if(process.env.DEBUG_PIPE)console.error(method);
    return new Promise((ok,ko)=>{
      waiting.set(++id,{ok,ko});
      proc.stdio[3].write(JSON.stringify({id,method,params,sessionId})+'\0');
    });
  }
  proc.on('exit',(code,signal)=>{for(const p of waiting.values())p.ko(Error('Chrome fermé '+(signal||code)))});
  const types={'.html':'text/html','.js':'text/javascript','.css':'text/css',
    '.png':'image/png','.webp':'image/webp','.svg':'image/svg+xml'};
  function respond({requestId,request}){
    const u=new URL(request.url), path=u.pathname;
    requests.push(request.method+' '+path);
    let data, type='application/json', responseCode=200;
    assert.equal(request.method,'GET');
    assert.equal(u.origin,'https://atelier.test');
    const local=fixture(u);
    if(local){
      type=local.type;data=local.data;responseCode=local.status||200;
    }else if(path==='/api/atelier/events'){
      type='text/event-stream';
      data='retry: 60000\n\n';
    } else if(path.startsWith('/api/')){
      const result=snapshot(path.split('/').pop(),u.searchParams);
      if(result===null)responseCode=503;
      data=JSON.stringify(result??{ok:false});
    } else {
      const file=path==='/atelier' ? (u.searchParams.get('vue')==='sunset'?'/sunset.html':'/atelier.html') : path;
      if(/^\/(vendor\/)?[a-z0-9._-]+$/i.test(file) && types[extname(file)]){
        data=readFileSync('web'+file);
        type=types[extname(file)];
      } else { responseCode=404; data=''; }
    }
    const headers={'Content-Type':type+'; charset=utf-8','Cache-Control':'no-store'};
    if(type==='text/html')headers['Content-Security-Policy']="default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self' 'unsafe-eval'; connect-src 'self'; font-src 'self'; frame-ancestors 'self'; base-uri 'none'; form-action 'self'";
    return send('Fetch.fulfillRequest',{requestId,responseCode,body:Buffer.from(data).toString('base64'),
      responseHeaders:Object.entries(headers).map(([name,value])=>({name,value}))});
  }
  proc.stdio[4].setEncoding('utf8').on('data',chunk=>{
    const messages=(buf+chunk).split('\0');buf=messages.pop();
    for(const line of messages){
      const m=JSON.parse(line);
      if(process.env.DEBUG_PIPE)console.error(m.id??m.method);
      if(m.id){
        const p=waiting.get(m.id);waiting.delete(m.id);
        if(m.error)p.ko(Error(m.error.message));else p.ok(m.result);
      }else if(m.method==='Page.screencastFrame'){
        const {metadata,data,sessionId:ack}=m.params;
        send('Page.screencastFrameAck',{sessionId:ack}).catch(()=>{});
        onFrame?.(metadata.timestamp*1000,Buffer.from(data,'base64'));
      }else if(m.method==='Fetch.requestPaused')respond(m.params).catch(()=>errors.push('requête abandonnée'));
      else if(m.method==='Runtime.exceptionThrown') {const d=m.params.exceptionDetails;errors.push([d.text,d.exception?.className,d.lineNumber+1,d.columnNumber+1,d.stackTrace?.callFrames[0]?.functionName].join(' '))};
    }
  });
  const {targetId}=await send('Target.createTarget',{url:'about:blank',enableBeginFrameControl:false});
  sessionId=(await send('Target.attachToTarget',{targetId,flatten:true})).sessionId;
  for(const name of ['Page','Runtime','Fetch']) await send(name+'.enable');
  async function evaluate(expression){
    const r=await send('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true});
    if(r.exceptionDetails)throw Error(r.exceptionDetails.text+' '+expression);
    return r.result.value;
  }
  async function wait(expression){
    for(let i=0;i<80;i++){if(await evaluate(expression))return;await sleep(100)}
    throw Error('Expiration '+expression+' '+errors.join(',')+' '+requests.slice(-10));
  }
  return {send,errors,requests,evaluate,wait,
    async record(options,callback){
      onFrame=callback;
      await send('Page.startScreencast',options);
    },
    async stop(){
      await send('Page.stopScreencast');onFrame=null;
    },
    resize:(width,height)=>send('Emulation.setDeviceMetricsOverride',{width,height,mobile:!process.env.PRINT_CDP&&width<800,deviceScaleFactor:1}),
    goto:query=>send('Page.navigate',{url:'https://atelier.test/atelier?'+query}),
    async click(selector){
      if(process.env.PRINT_CDP)return evaluate('document.querySelector('+JSON.stringify(selector)+').click()');
      const xy=await evaluate(`(()=>{const r=document.querySelector(${JSON.stringify(selector)}).getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()`);
      for(const type of ['mousePressed','mouseReleased'])await send('Input.dispatchMouseEvent',{type,...xy,button:'left',clickCount:1});
    },
    async shot(path){
      await sleep(220);
      if (process.env.PRINT_CDP) {
        const [w,h]=await evaluate('[innerWidth,innerHeight]');
        await send('Emulation.setEmulatedMedia',{media:'screen'});
        await evaluate('document.body.style.position="fixed";document.body.style.inset="0"');
        const {data}=await send('Page.printToPDF',{paperWidth:w/96,paperHeight:h/96,printBackground:true,marginTop:0,marginRight:0,marginBottom:0,marginLeft:0,pageRanges:'1'});
        writeFileSync(path+'.pdf',Buffer.from(data,'base64'));return;
      }
      const {data}=await send('Page.captureScreenshot',{format:'png'});
      writeFileSync(path,Buffer.from(data,'base64'));
    },
    async perf(selector){
      return evaluate(`new Promise(resolve=>{
        const el=document.querySelector('${selector}'), r=el.getBoundingClientRect();
        let start,n=0;
        function frame(t){
          start??=t;
          el.dispatchEvent(new WheelEvent('wheel',{clientX:r.x+r.width/2,clientY:r.y+r.height/2,deltaY:n%2?25:-25,bubbles:true}));
          if(t-start>=2000)resolve(Math.round(10000*n/(t-start))/10);
          else {n++; requestAnimationFrame(frame)}
        }
        requestAnimationFrame(frame)
      })`);
    },
    close(){proc.once('exit',()=>rmSync(dir,{recursive:true,force:true,maxRetries:3}));proc.stdio[3].destroy();proc.stdio[4].destroy();proc.kill('SIGKILL')}
  };
}
export const sizes=[['bureau',1440,900],['pliable',760,780],['mobile',390,844]];

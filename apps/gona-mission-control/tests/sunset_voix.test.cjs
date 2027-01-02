const fs=require("node:fs"), vm=require("node:vm"), test=require("node:test"), assert=require("node:assert/strict");
const read=name=>fs.readFileSync("web/"+name+".js","utf8");
const app=read("app");
const excerpt=app.slice(app.indexOf("const AtelierVoix ="),app.indexOf('$("atelier-chat-x").onclick'));
const tick=()=>new Promise(resolve=>setImmediate(resolve));
async function setup({fast=false, android=false, denied=false, blocked=false, noSignal=false, failRT=false, failStream=false}={}) {
  const responses=[], events={}, map=new Map(), frames=new Map(), sent=[], sources=[], native=[], micro={}, remote={};
  let timer=0, time=0, audio, ctx, proc, es, pc, requested=0, released=0, from, analyser, resolveMic;
  let amplitude=0, live=true, tts=[];
  const n=()=>({dataset:{},children:[],classList:{add(){},remove(){},toggle(){}},style:{setProperty(){}},
    setAttribute(){},removeAttribute(){},focus(){doc.activeElement=this},before(){},append(...nodes){this.children.push(...nodes)},appendChild(n){this.append(n)},contains(n){return this.children.includes(n)},remove(){this.removed=true},
    addEventListener(k,f){this[k]=f}});
  const $=id=>{if(!map.has(id))map.set(id,n());return map.get(id)};
  const origin="https://synthetique.invalid";
  const frame=$("atelier-frame").contentWindow={postMessage(v,dest){assert.equal(dest,origin);if(v.type==="sunset:voix")sent.push(v)}};
  $("app-view").dataset.view="atelier"; $("atelier-chat").hidden=true; $("view-chat").nextSibling=n(); $("view-chat").hidden=true;
  const doc={getElementById:$,documentElement:n(),activeElement:$("atelier-frame"),addEventListener(){}};
  micro.getTracks=()=>[{stop(){released++}}];
  const buffer=(level=.15)=>{const a=Float32Array.from({length:1600},(_,i)=>level*Math.sin(i/5));return {sampleRate:16000,duration:0.1,getChannelData(){return a}}};
  class AC {
    constructor(){ctx=this;this.currentTime=0;this.state="running";this.sampleRate=16000}
    async resume(){} close(){this.state="closed"}
    createMediaStreamSource(stream){return {disconnect(){},connect(x){if(x===analyser)from=stream}}}
    createGain(){return {gain:{},connect(){}}}
    createScriptProcessor(){return proc={connect(){},disconnect(){}}}
    createBufferSource(){let s={connect(){},start(at){this.at=at},stop(){this.stopped=true}};sources.push(s);return s}
    createBuffer(){return buffer(0)}
    createAnalyser(){if(noSignal)throw Error();return analyser={getFloatTimeDomainData(a){a.fill(amplitude)}}}
    async decodeAudioData(b){return b}
  }
  const w={document:doc, $, node:n, chatLog:n(), location:{origin}, MC:{session:()=>"test",refresh:async()=>{}},
    addEventListener(k,f){(events[k]??=[]).push(f)},performance:{now:()=>time},
    requestAnimationFrame(fn){frames.set(++timer,fn);return timer},cancelAnimationFrame(id){frames.delete(id)},
    crypto:{randomUUID:()=>"identifiant-prive"},setTimeout(){return 1},clearTimeout(){},Buffer,console,
    AudioContext:AC, Audio:class{constructor(){audio=this;this.volume=1;this.paused=false;this.readyState=4}pause(){this.paused=true}},
    RTCPeerConnection:class{
      constructor(){pc=this}addTrack(){}createDataChannel(){return this.dc={readyState:"open",send(x){responses.push(JSON.parse(x))},close(){}}}async createOffer(){return {sdp:"test"}}
      async setLocalDescription(x){this.localDescription=x}async setRemoteDescription(){this.ontrack({streams:[remote]});this.dc.onopen()} close(){}
    },
    EventSource:class{constructor(){if(failStream)throw Error();es=this}close(){}},
    navigator:{mediaDevices:{async getUserMedia(){requested++;if(denied)throw {name:"NotAllowedError"};if(blocked)return new Promise(r=>resolveMic=r);return micro}}},
    async fetch(path){return {ok:!failRT||!path.includes("offer"),json:async()=>({text:"question privée",live,live_fast:{available:fast,enabled:fast},sdp:"test"}),arrayBuffer:async()=>tts.shift() || buffer()}}
  };
  if(android){
    w.AndroidLiveCall={begin:()=>"ok",end(){},state(){},route(){return {actif:true,native:true,mode:"speaker"}},setEarpiece(){return {mode:"earpiece"}}};
    w.AndroidLiveSpeaker={open:()=>"ok",play(id){native.push(id);return "ok"},stop(){}};
  }
  const c=vm.createContext(w); w.window=w;
  for(const src of [excerpt,read("live-rt"),read("live")])vm.runInContext(src,c);
  await tick();
  return {escape(){vm.runInContext('AtelierVoix.raccrocher({key:"Escape",preventDefault(){},stopPropagation(){}})',c)},w,$,sent,sources,native,doc,frame,frames,micro,remote,tts,
    get ctx(){return ctx},get audio(){return audio},get from(){return from},get requested(){return requested},get released(){return released},
    get last(){return sent.at(-1)},set amp(v){amplitude=v},get resolveMic(){return resolveMic},
    message(e={}){for(const f of events.message)f({origin,source:frame,data:{type:"sunset:appeler"},...e})},
    async call(){this.message();await tick()},
    responses,
    stream(type,props={}){es.onmessage({data:JSON.stringify({type,...props})})},
    async question(){
      if(fast){
        this.rt("input_audio_buffer.speech_started");this.rt("input_audio_buffer.speech_stopped");
        this.rt("conversation.item.input_audio_transcription.completed",{item_id:"test",transcript:"question privée"});
        this.rt("response.done",{response:{output:[{type:"function_call",name:"delegate_to_hermes",call_id:"test"}]}});
      }else{
        this.interrupt();
        proc.onaudioprocess({inputBuffer:{getChannelData:()=>new Float32Array(16000)}});
      }
      await tick();
    },
    say(){es.onmessage({data:JSON.stringify({type:"control",prompt:{}})})},
    frameAt(ms){time=ms;ctx.currentTime=ms/1000;for(const [id,f] of [...frames]){frames.delete(id);f()}},
    interrupt(){proc.onaudioprocess({inputBuffer:{getChannelData:()=>new Float32Array(5600).fill(.25)}})},
    rt(type,props={}){w.MCLiveRT._event({type,...props})},hide(){events.pagehide.forEach(f=>f())},
    openChat(){vm.runInContext("AtelierChat.ouvrir()",c)},navigate(v){$("app-view").dataset.view=v;vm.runInContext("AtelierVoix.navigation()",c)},
    get toolbar(){return vm.runInContext("AtelierVoix.commandes",c)},
    verify(){
      assert(sent.length>=2);assert.equal(sent[0].appel,true);assert.equal(sent[0].ouverture,0);assert.equal(sent[0].etat,"écoute");
      sent.forEach((v,i)=>{assert.deepEqual(Object.keys(v).sort(),["appel","attente","consultation","etat","ouverture","seq","tour","type"]);assert.equal(v.type,"sunset:voix");assert(v.ouverture>=0&&v.ouverture<=1);assert.equal(v.appel,i<sent.length-1);assert(["écoute","reflexion","parole"].includes(v.etat));assert.equal(v.etat==="parole",v.ouverture>0);if(i)assert(v.seq>sent[i-1].seq)});
      for(const [i,v] of sent.entries()){
        assert.equal(typeof v.attente,"boolean");
        assert.equal(typeof v.consultation,"boolean");
        assert(Number.isSafeInteger(v.tour) && v.tour >= (sent[i-1]?.tour ?? 0));
      }
      assert.equal(this.last.consultation,false);
      assert.equal(this.last.ouverture,0);assert.equal(frames.size,0);assert(!w.MCLive.active());assert(!this.toolbar)
    }};
}
test("attente sans outil, coupure, récupération unique et retour audio",async()=>{
 const b=await setup();await b.call();const timers=[];
 b.w.setTimeout=(fn,ms)=>{if(ms===3500)timers.push(fn);return 1};
 const fetch=b.w.fetch;
 b.w.fetch=async(path,...args)=>path.startsWith('/api/channel/reply')?
  {ok:true,json:async()=>({state:'ready',detail:'done',voice_reply:'Une réponse.'})}:fetch(path,...args);
 await b.question();b.stream('writing');assert(b.last.attente);assert(!b.last.consultation);
 b.stream('snapshot',{running:true});b.stream('delta',{text:'Une réponse.'});
 await timers.shift()();await tick();assert.equal(b.sources.length,1);assert(!b.last.attente);
 b.stream('complete',{text:'Une réponse.'});await tick();assert.equal(b.sources.length,1);
 b.sources[0].onended();assert.equal(b.w.MCLive.state(),'listening');
 b.w.MCLive.stop();b.verify();
});
test("deux transcriptions concurrentes, une dictée dans l’ordre",async()=>{
 const b=await setup();await b.call();const pending=[],messages=[],fetch=b.w.fetch;
 b.w.fetch=async(path,opts)=>{
  if(path==='/api/live/stt')return new Promise(resolve=>pending.push(text=>resolve({ok:true,json:async()=>({text})})));
  if(path==='/api/chat')messages.push(JSON.parse(opts.body).text);
  return fetch(path,opts);
 };
 await b.question();await b.question();pending[1]('suite');await tick();assert.equal(messages.length,0);
 pending[0]('début');await tick();assert.deepEqual(messages,['début suite']);b.w.MCLive.stop();b.verify();
});
test("fenêtre, origine, rubrique, disponibilité et doublons",async()=>{
 const b=await setup(); b.message({origin:"https://autre.invalid"});b.message({source:{}});b.message({source:null});b.message({data:null});
 b.navigate("chat");b.message();b.navigate("atelier");assert.equal(b.sent.length,0);assert.equal(b.requested,0);
 b.$("livebtn").hidden=true;b.message();assert.equal(b.sent.shift().appel,false);b.$("livebtn").hidden=false;
 await b.call();await b.call();assert.equal(b.requested,1);assert(b.toolbar);assert(b.$("atelier-chat").hidden);
 b.doc.activeElement=b.$("live-end");b.$("live-end").click();assert.equal(b.doc.activeElement,b.$("atelier-frame"));b.verify()
});
test("Web Audio : départ programmé, silence, reprise, coupure VAD et purge",async()=>{
 const b=await setup();await b.call();b.say();b.say();await tick();assert.equal(b.sources.length,2);
 assert.equal(b.sources[0].at,.03);assert.equal(b.sources[1].at,.13);b.frameAt(29);assert.equal(b.last.ouverture,0);
 b.frameAt(31);assert(b.last.ouverture>0);b.sources[0].buffer.getChannelData().fill(0);b.frameAt(80);assert.equal(b.last.ouverture,0);
 b.sources[0].onended();b.frameAt(132);assert(b.last.ouverture>0);b.interrupt();assert.equal(b.last.ouverture,0);assert.equal(b.frames.size,0);assert(b.sources[1].stopped);
 b.frameAt(155);assert.equal(b.last.etat,"écoute");b.w.MCLive.stop();b.verify()
});
test("Web Audio suspendu, fin naturelle et pagehide",async()=>{
 const b=await setup();await b.call();b.say();await tick();b.ctx.state="suspended";b.frameAt(55);assert.equal(b.last.ouverture,0);
 b.ctx.state="running";b.frameAt(68);assert(b.last.ouverture>0);b.sources[0].onended();assert.equal(b.last.ouverture,0);b.hide();b.verify()
});
test("micro seul et synthèse tardive interrompue",async()=>{
 const b=await setup();await b.call();let done;b.tts.push(new Promise(r=>done=r));b.say();await tick();b.interrupt();done({});await tick();assert.equal(b.sources.length,0);assert(b.sent.every(x=>x.ouverture===0));b.w.MCLive.stop();b.verify()
});
test("Android : tête de file, fin réelle et interruption",async()=>{
 const b=await setup({android:true});await b.call();b.say();b.say();await tick();assert.equal(b.sources.length,0);assert.equal(b.native.length,2);
 b.frameAt(20);assert(b.last.ouverture>0);b.frameAt(140);assert.equal(b.last.ouverture,0);b.w.MCLiveSpk.onEnd(1);b.frameAt(162);assert(b.last.ouverture>0);
 b.interrupt();assert.equal(b.last.ouverture,0);b.w.MCLiveSpk.onEnd(2);assert.equal(b.w.MCLive.playing(),0);b.w.MCLive.stop();b.verify()
});
test("Android : changement de sortie",async()=>{
 const b=await setup({android:true});await b.call();b.say();await tick();b.frameAt(35);assert(b.last.ouverture>0);b.$("live-route").click();assert.equal(b.last.ouverture,0);assert.equal(b.w.MCLive.playing(),0);b.hide();b.verify()
});
test("WebRTC : piste distante, lecture effective, silence, interruption, reprise, repli",async()=>{
 const b=await setup({fast:true});await b.call();assert.equal(b.w.MCLive.mode(),"A");assert.equal(b.from,b.remote);assert.notEqual(b.from,b.micro);
 b.rt("input_audio_buffer.speech_stopped");assert.equal(b.last.etat,"reflexion");b.rt("output_audio_buffer.started");b.frameAt(10);assert.equal(b.last.ouverture,0);
 b.amp=.2;b.audio.paused=true;b.frameAt(30);assert.equal(b.last.ouverture,0);b.audio.paused=false;b.frameAt(55);assert(b.last.ouverture>0);
 b.rt("input_audio_buffer.speech_started");assert.equal(b.last.ouverture,0);assert.equal(b.frames.size,0);
 b.rt("output_audio_buffer.started");b.frameAt(75);assert(b.last.ouverture>0);b.rt("output_audio_buffer.cleared");assert.equal(b.last.ouverture,0);
 b.rt("output_audio_buffer.started");b.frameAt(98);b.rt("error",{error:{code:"quota"}});await tick();assert.equal(b.last.ouverture,0);assert.equal(b.w.MCLive.mode(),"B");
 b.say();await tick();b.frameAt(99);assert(b.last.ouverture>0);b.w.MCLive.stop();b.verify()
});
test("WebRTC sans analyseur, pas de signal inventé",async()=>{
 const b=await setup({fast:true,noSignal:true});await b.call();b.rt("output_audio_buffer.started");b.frameAt(20);assert.equal(b.last.ouverture,0);b.hide();b.verify()
});
test("échec de connexion A puis B, même appel",async()=>{
 const b=await setup({fast:true,failRT:true});await b.call();assert.equal(b.w.MCLive.mode(),"B");b.w.MCLive.stop();b.verify()
});
for(const fast of [true,false]){
 test("micro refusé, fast="+fast,async()=>{
  const b=await setup({fast,denied:true});await b.call();assert.equal(b.requested,1);b.verify()
 });
 test("micro obtenu après raccrochage, fast="+fast,async()=>{
  const b=await setup({fast,blocked:true});await b.call();b.w.MCLive.stop();b.resolveMic(b.micro);await tick();assert.equal(b.released,1);b.verify()
 });
}
test("échec de démarrage, restauration du chat",async()=>{
 const b=await setup({failStream:true});b.openChat();await b.call();assert.equal(b.$("atelier-chat").hidden,false);assert.equal(b.doc.activeElement,b.$("text"));b.verify()
});
test("navigation volontaire préservée",async()=>{
 const b=await setup();b.openChat();await b.call();assert(b.$("atelier-chat").hidden);b.navigate("chat");assert(!b.toolbar);b.w.MCLive.stop();assert(b.$("atelier-chat").hidden);assert.equal(b.$("app-view").dataset.view,"chat");b.verify()
});
test("micro indisponible : fermeture et retour", async()=>{
 const b=await setup();b.w.navigator.mediaDevices=null;await b.call();b.verify();assert.equal(b.w.MCLive.state(),"idle")
});
test("Échap dans le cadre et séquence sur deux appels",async()=>{
 const b=await setup();await b.call();b.escape();b.verify();const seq=b.last.seq;b.sent.length=0;await b.call();assert(b.last.seq>seq);b.hide();b.verify()
});
test("récepteur Sunset du lot 3D, deux prises de parole et repli",async()=>{
 const js=read("sunset3d");
 const receive=js.slice(js.indexOf("const libellesVoix ="),js.indexOf("const appeler = $('appeler')"));
 const fixture={document:{body:{dataset:{}}},$:()=>({}),voixAnimee:true,borne:(v,l,h)=>Math.max(l,Math.min(v,h)),
   encadre:true,appeler:{setAttribute(n,v){assert.equal(n,"aria-disabled");this.disabled=v}},reduit:{matches:false},panorama:true,
   voix:{seq:-1,appel:false},approche:null,retourAppel:null,quitterVisite(){},pause(){},contexteTravail:()=>({vue:{},scroll:151,refVue:"A"}),
   decalage:0,innerWidth:1440,fiche:{hidden:false},gona:{rotation:{},position:{clone(){return {add(){return this},clone(){return this}}}}},renderer:{shadowMap:{}},vec(){},vue(){return {}},direction:{poser(){}},
   t:0,dessiner(){},reel:true,suivi:"A",approcher(){zooms++},restaurer(r){assert.equal(r.scroll,151);assert.equal(r.refVue,"A");returns++}};
 let zooms=0,returns=0;vm.runInNewContext(receive,fixture);
 for(let i=0;i<3;i++){
  const b=await setup({fast:true});await b.call();b.amp=.2;b.rt("output_audio_buffer.started");b.frameAt(20);
  b.rt("input_audio_buffer.speech_started");b.rt("error",{error:{code:"quota"}});await tick();b.say();await tick();b.frameAt(45);b.escape();b.verify();
  fixture.voix={seq:-1,appel:false};
  for(const p of b.sent){
   assert.equal(fixture.recevoirVoix(p),true);
   assert.equal(fixture.appeler.disabled,String(p.appel));
  }
  assert.equal(fixture.recevoirVoix(b.sent[0]),false);assert.equal(zooms,i+1);assert.equal(returns,i+1)
 }
});

for(const fast of [false,true]){
 const mode=fast?"WebRTC":"standard";
 test(mode+" · consultation limitée aux lectures confirmées du tour vocal",async()=>{
  const b=await setup({fast});await b.call();
  const lecture={name:"read_file",preview:"contenu privé"};
  b.stream("tool",lecture);await b.question();
  const tour=b.last.tour;
  assert.equal(b.last.etat,"reflexion");
  b.stream("tool",lecture);
  b.stream("writing");
  for(const name of ["tool","delegate_to_hermes","write_file","terminal",null])b.stream("tool",{name,preview:"read_file"});
  assert(b.sent.every(v=>!v.consultation));
  b.stream("tool",lecture);assert.equal(b.last.consultation,true);assert.equal(b.last.tour,tour);
  b.stream("tool_done",{...lecture,is_error:true});assert.equal(b.last.consultation,false);
  b.stream("tool",{name:"web_search"});assert(b.last.consultation);
  b.stream("control",{prompt:{}});assert(!b.last.consultation);
  b.stream("tool",lecture);assert(!b.last.consultation);
  b.stream("control_settled");b.stream("tool",lecture);assert(b.last.consultation);
  b.stream("complete",{status:"error",text:"contenu privé"});assert(!b.last.consultation);
  b.stream("tool",lecture);assert(!b.last.consultation);
  await tick();b.hide();b.verify();
 });
 test(mode+" · interruption, ancien résultat, puis nouveau tour",async()=>{
  const b=await setup({fast});await b.call();await b.question();
  const lecture={name:"search"};
  b.stream("writing");b.stream("tool",lecture);assert(b.last.consultation);
  const tour=b.last.tour;
  await b.question();assert(b.last.tour>tour);assert(!b.last.consultation);
  b.stream("tool",lecture);assert(!b.last.consultation);
  b.stream("complete",{text:"Réponse tardive à ignorer."});await tick();
  assert.equal(b.sources.length,0);assert.equal(b.responses.length,0);
  b.stream("writing");b.stream("tool",lecture);assert(b.last.consultation);
  b.hide();b.stream("tool",lecture);b.stream("complete",{text:"Réponse tardive."});await tick();
  assert.equal(b.responses.length,0);b.verify();
 });
}

for(const cine of [false,true])test("Démo isolée · cine="+cine,async()=>{
 const script=fs.readFileSync("tests/e2e/preview_prod01.py","utf8").split("<script>")[1].split("</script>")[0];
 const nodes={},messages=[],sources=[];
 let timer;
 const page={location:{search:cine?"?cine=1":"",origin:"https://synthetique.invalid"},
  document:{getElementById:id=>nodes[id]??={}},addEventListener(){},
  requestAnimationFrame(){},cancelAnimationFrame(){},clearTimeout(){},
  setTimeout(fn,ms){timer={fn,ms}},fetch:async()=>({ok:true,arrayBuffer(){}}),
  AudioContext:class{
   createAnalyser(){return {connect(){},getFloatTimeDomainData(a){a.fill(.1)}}}
   createBufferSource(){const source={connect(){},start(){},stop(){},disconnect(){}};sources.push(source);return source}
   resume(){}decodeAudioData(){}close(){}
  }};
 page.window=page;vm.runInNewContext(script,page);
 nodes.villa.contentWindow={postMessage(v){messages.push(v)}};
 await nodes.appeler.onclick();sources[0].onended();
 assert.equal(timer.ms,cine?3000:1400);assert.equal(messages.at(-1).consultation,cine);
 assert.equal(messages.at(-1).ouverture,0);
 if(cine)assert.match(nodes.texte.textContent,/Simulation/);
 timer.fn();assert.equal(sources.length,2);assert.equal(messages.at(-1).consultation,false);
 sources[1].onended();nodes.fin.onclick();
 await nodes.appeler.onclick();sources[2].onended();nodes.pause.onclick();
 assert.equal(messages.at(-1).consultation,false);timer.fn();assert.equal(sources.length,3);
 nodes.fin.onclick();timer.fn();assert.equal(sources.length,3);
});

for(const fast of [true,false])test("Tour remplacé avant writing et reprise sans délai, fast="+fast,async()=>{
 const b=await setup({fast});await b.call();await b.question();await b.question();
 const lecture={name:"read_file",admission:"test",generation:2};
 b.stream("writing");b.stream("tool",lecture);b.stream("complete",{text:"Ancien résultat."});
 await tick();assert(!b.last.consultation);assert.equal(b.responses.length+b.sources.length,0);
 b.stream("writing",lecture);b.stream("tool",{...lecture,generation:1});assert(!b.last.consultation);
 b.stream("tool",lecture);assert(b.last.consultation);
 b.stream("complete",{generation:1,text:"Ancien résultat."});assert(b.last.consultation);
 b.stream("complete",{generation:2,text:"Voici le résultat de la recherche."});assert(!b.last.consultation);
 await tick();
 if(fast)assert.equal(b.responses.at(-1)?.type,"response.create");
 else assert.equal(b.sources.length,1);
 b.hide();b.verify();
});

test("Repli pendant la lecture, les événements WebRTC tardifs restent sans effet",async()=>{
 const b=await setup({fast:true});await b.call();await b.question();
 b.stream("writing");b.stream("tool",{name:"search"});assert(b.last.consultation);
 b.rt("error",{error:{code:"quota"}});await tick();
 assert.equal(b.w.MCLive.mode(),"B");assert(!b.last.consultation);
 b.rt("output_audio_buffer.started");b.stream("tool",{name:"search"});
 assert(!b.last.consultation);b.hide();b.verify();
});

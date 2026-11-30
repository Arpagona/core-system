const t = (await (await fetch("http://127.0.0.1:9444/json/list")).json()).find(x => x.type === "page");
const ws = new WebSocket(t.webSocketDebuggerUrl); await new Promise(r => ws.onopen = r);
let n=0; const w=new Map(); const logs=[];
ws.onmessage = e => { const m = JSON.parse(e.data); if (w.has(m.id)) { w.get(m.id)(m); w.delete(m.id);} if(m.method==="Runtime.consoleAPICalled") logs.push(m.params.args.map(a=>a.value??a.description).join(" ")); if(m.method==="Runtime.exceptionThrown") logs.push("EXC "+(m.params.exceptionDetails.exception?.description||m.params.exceptionDetails.text)); };
const cmd=(method,params={})=>new Promise(r=>{const id=++n;w.set(id,r);ws.send(JSON.stringify({id,method,params}));});
await cmd("Runtime.enable");
const ev = async x => { const r = await cmd("Runtime.evaluate",{expression:x,returnByValue:true,awaitPromise:true}); return r.result?.result?.value ?? r.result?.exceptionDetails?.exception?.description; };
console.log(t.url);
for (const x of process.argv.slice(2)) { console.log(">", x.slice(0,80)); console.log(JSON.stringify(await ev(x))); }
await new Promise(r=>setTimeout(r,+process.env.WAIT||0)); console.log(logs.join("\n")); process.exit(0);

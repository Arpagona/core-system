import { execFileSync } from "node:child_process"; import { writeFileSync } from "node:fs";
const t = (await (await fetch("http://127.0.0.1:9444/json/list")).json()).find(x => x.type === "page");
const ws = new WebSocket(t.webSocketDebuggerUrl); await new Promise(r => ws.onopen = r);
const ev = x => new Promise(r => { ws.onmessage = e => r(JSON.parse(e.data).result?.result?.value); ws.send(JSON.stringify({ id: 1, method: "Runtime.evaluate", params: { expression: x, returnByValue: true } })); });
console.log(await ev(`(()=>{document.getElementById("stop").hidden=true;const s=document.getElementById("send");s.disabled=false;const f=document.getElementById("chat-form").getBoundingClientRect();return [...document.querySelectorAll(".composer-actions .btn")].filter(b=>!b.hidden&&getComputedStyle(b).display!=="none").map(b=>{const r=b.getBoundingClientRect();return b.id+" "+Math.round(r.width)+"x"+Math.round(r.height)+(r.left>=f.left-1&&r.right<=f.right+1?" dans":" HORS")}).join(" | ")})()`));
await new Promise(r => setTimeout(r, 800));
writeFileSync(process.argv[2], execFileSync(process.env.HOME + "/Android/Sdk/platform-tools/adb", ["exec-out", "screencap", "-p"], { maxBuffer: 64e6 }));
await ev(`location.reload()`); process.exit(0);

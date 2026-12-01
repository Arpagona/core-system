// Le fil reste en bas après loadConversation (pastilles/fiches ajoutées après addMessage), (addMessage défile déjà à chaque message : le correctif ajoute le défilement final).
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('fs'),vm=require('vm');
const src=fs.readFileSync(__dirname+'/../../apps/mission-control-web/app.js','utf8');
const body=src.slice(src.indexOf('async function loadConversation'),src.indexOf('// --- tâches de fond'));
function run(startTop){
  const log={scrollTop:startTop,clientHeight:200,scrollHeight:1000,children:0,
    replaceChildren(){this.children=0;this.scrollHeight=0;this.scrollTop=0;},appendChild(){this.children++;this.scrollHeight+=300;}};
  const ctx={log,$:()=>log,show(){},setBusy(){},clearTimeout(){},setTimeout(){},convTimer:null,
    fetch:async()=>({status:200,json:async()=>({messages:[{role:'assistant',text:'q',status:'done',id:1,task:'t'}],tasks:[],queued:[]})}),
    addMessage(){log.appendChild();log.scrollTop=Math.max(0,log.scrollHeight-log.clientHeight);return {};},
    attachToTask(){log.scrollHeight+=51;},renderTasks(){log.scrollHeight+=40;},addReceipt(){},document:{createElement:()=>({})}};
  vm.createContext(ctx);vm.runInContext(body+';this.loadConversation=loadConversation;',ctx);
  return ctx.loadConversation().then(()=>log);
}
test('en bas avant le rechargement : en bas après (bouton Répondre visible)',async()=>{
  const l=await run(800);assert.ok(l.scrollTop+l.clientHeight>=l.scrollHeight);});

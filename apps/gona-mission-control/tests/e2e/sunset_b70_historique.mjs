// Démo isolée du comportement de l'ancienne annexe sur réponse HTTP absente puis valide.
import {browser} from './sunset_pipe.mjs';
import assert from 'node:assert/strict';
let valid=false;
const p=await browser(name=>name==='health'?{boards:['gona']}:name==='b70'?
  (valid?{ok:true,disponible:true,temperature:{courante_c:27},ventilateur:{rpm:145},etat:'inconnu'}:null):
  {ok:false});
try{
  await p.resize(1440,900);
  await p.goto('monde=reel&board=gona');
  await p.wait('window.AtelierB70?.etat().actif');
  await p.wait('AtelierB70.etat().erreur==="HTTP 503"');
  const label=()=>p.evaluate('AtelierB70.etat().afficheur');
  console.log('Premier affichage',await label());
  assert.equal((await label()).l2,'DONNÉES INDISPONIBLES');
  valid=true;
  await p.evaluate('AtelierB70.rafraichir()');
  await p.wait('AtelierB70.etat().frais && AtelierB70.etat().lecture.temp.includes("27")');
  console.log('Relevé accepté',await label(),p.requests.filter(r=>r.endsWith('/b70')).length,'GET B70');
  assert.match((await label()).l1,/27/);
}finally{p.close()}

const fs=require('fs'),assert=require('node:assert/strict'),{spawnSync}=require('child_process');
const {JSDOM}=require('jsdom'),path=require('path'),project=path.resolve(__dirname,'..');
function scenario(removeKitchen){
 const dom=new JSDOM('<div id="host"></div>',{runScripts:'dangerously',url:'https://week.invalid'}),w=dom.window;
 const root=w.document.querySelector('#host').attachShadow({mode:'open'});root.innerHTML=fs.readFileSync(project+'/ui.html','utf8');
 w.eval(fs.readFileSync(project+'/ui.js','utf8').replace('export default function','window.mount=function'));
 const script=`import json\nfrom backend import *;from tests.fixtures import envelope_demo_data,replacement_case_data\ns=envelope_demo_data()\ne=s['events'][0];e.update(startDate='2026-12-06',endDate='2026-12-06',completed=False)\ns['events']=[e];s['assignments']=[]\n${removeKitchen?"s['personnel']=[p for p in s['personnel'] if p['role']!='Cocina']":""}\nprint(json.dumps(dict(snapshot=s,revision=0,today='2026-12-05',initialPage='pagos',rates=PAY_RATES,mode='pruebas',reply=None)))`;
 const seed=spawnSync('python',['-c',script],{encoding:'utf8',env:{...process.env,PYTHONPATH:project}});assert.equal(seed.status,0,seed.stderr);
 let data=JSON.parse(seed.stdout),pending=[];
 function render(){w.mount({parentElement:root,data,setTriggerValue:(key,value)=>pending.push(value)});}
 render();root.querySelector('#oc-prepare-week').click();assert.ok(root.querySelector('#oc-prepare-result').textContent.includes('Preparando'));
 const rpc=spawnSync('python',[project+'/tests/rpc_runner.py'],{encoding:'utf8',input:JSON.stringify({state:data.snapshot,revision:0,command:pending[0],today:data.today,simulationDate:data.today}),env:{...process.env,PYTHONPATH:project}});assert.equal(rpc.status,0,rpc.stderr);
 const result=JSON.parse(rpc.stdout);data={...data,snapshot:result.state,revision:result.revision,reply:result.reply};render();
 if(removeKitchen){assert.equal(result.reply.ok,false);assert.ok(root.querySelector('#oc-prepare-result').textContent.includes('Cocina'));assert.equal(data.snapshot.assignments.length,0);}
 else{assert.equal(result.reply.ok,true);assert.equal(data.snapshot.assignments.length,12);assert.equal(root.querySelectorAll('.oc-casino-envelope-rows tr').length,12);
   assert.ok(root.querySelector('.oc-envelope-money').textContent.includes('Previsto'));
   assert.equal(root.querySelector('.oc-envelope-money button'),null);
   const filter=root.querySelector('#oc-ready-only');filter.checked=true;filter.dispatchEvent(new w.Event('change'));
   assert.equal(root.querySelectorAll('.oc-casino-envelope-rows tr').length,0);
   assert.ok(root.querySelector('#oc-envelopes-empty').textContent.includes('listos para entregar'));}
 w.close();
}
scenario(false);scenario(true);process.stdout.write('OK: evento mañana → equipo de esta semana → sobres previstos sin habilitar el pago futuro; falta de Cocina visible junto al botón, sin guardado parcial.\n');


function calendarAndReplacement(){
 const dom=new JSDOM('<div id="host"></div>',{runScripts:'dangerously',url:'https://week.invalid'}),w=dom.window;
 const root=w.document.querySelector('#host').attachShadow({mode:'open'});root.innerHTML=fs.readFileSync(project+'/ui.html','utf8');
 w.eval(fs.readFileSync(project+'/ui.js','utf8').replace('export default function','window.mount=function'));
 const seed=spawnSync('python',['-c',"import json;from backend import *;from tests.fixtures import envelope_demo_data,replacement_case_data;print(json.dumps(dict(snapshot=replacement_case_data(),revision=0,today='2026-12-08',initialPage='disponibilidad',rates=PAY_RATES)))"],{encoding:'utf8',env:{...process.env,PYTHONPATH:project}});
 assert.equal(seed.status,0,seed.stderr);
 let data=JSON.parse(seed.stdout),pending=[];
 const mount=()=>w.mount({parentElement:root,data,setTriggerValue:(_,command)=>pending.push(command)});
 mount();
 const sophia=root.querySelector('#oc-casino-2'),anakai=root.querySelector('#oc-casino-3');
 sophia.querySelector('[data-date="2026-12-10"]').click();
 assert.match(sophia.querySelector('.oc-selection').textContent,/día anterior.*Ocupado hasta las 1:30 a. m./);
 assert.equal(sophia.querySelectorAll('.oc-event-snippet').length,2);
 root.querySelector('[data-oc-page="eventos"]').click();
 assert.equal(sophia.querySelectorAll('.oc-event-result').length,1);
 assert.match(sophia.querySelector('.oc-event-result').textContent,/2:30 p. m. — 7:30 p. m./);
 anakai.querySelector('[data-date="2026-12-12"]').click();
 assert.equal(anakai.querySelectorAll('.oc-event-result').length,1);
 assert.match(anakai.querySelector('.oc-event-result').textContent,/4:30 p. m. — 9:30 p. m./);
 root.querySelector('[data-oc-page="disponibilidad"]').click();
 assert.match(anakai.querySelector('.oc-selection').textContent,/día anterior.*Ocupado hasta las 12:30 a. m./);
 assert.equal(pending.length,0);
 root.querySelector('[data-oc-page="personal"]').click();
 const form=root.querySelector('#oc-replacement-form');
 const pick=(select,value)=>{select.value=value;select.dispatchEvent(new w.Event('change'));};
 const titular=data.snapshot.personnel.find(p=>p.name==='Persona titular');
 const suplente=data.snapshot.personnel.find(p=>p.name==='Persona suplente');
 const shift=data.snapshot.assignments.find(a=>a.personId===titular.id&&a.eventId==='primer_evento');
 pick(form.elements.evento,shift.eventId);
 pick(form.elements.saliente,shift.id);
 assert.ok([...form.elements.reemplazo.options].some(o=>o.value===suplente.id));
 assert.ok(![...form.elements.reemplazo.options].some(o=>o.value===titular.id));
 pick(form.elements.reemplazo,suplente.id);
 assert.match(form.querySelector('textarea').value,/Persona suplente.*Sophia.*Limpieza/);
 assert.equal(pending.length,0);
 form.dispatchEvent(new w.Event('submit',{cancelable:true}));
 assert.equal(pending.length,1);
 const rpc=spawnSync('python',[project+'/tests/rpc_runner.py'],{encoding:'utf8',input:JSON.stringify({state:data.snapshot,revision:0,command:pending[0],today:data.today,simulationDate:data.today}),env:{...process.env,PYTHONPATH:project}});
 assert.equal(rpc.status,0,rpc.stderr);
 const response=JSON.parse(rpc.stdout);
 assert.equal(response.reply.ok,true,response.reply.message);
 data={...data,snapshot:response.state,revision:response.revision,reply:response.reply};mount();
 assert.equal(data.snapshot.assignments.find(a=>a.personId===suplente.id&&a.eventId===shift.eventId).payCents,shift.payCents);
 assert.ok(!data.snapshot.assignments.some(a=>a.personId===titular.id&&a.eventId===shift.eventId));
 assert.match(form.querySelector('textarea').value,/Te asignamos este turno/);
 w.close();
}
calendarAndReplacement();

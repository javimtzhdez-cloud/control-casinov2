const fs=require('fs'),assert=require('node:assert/strict'),{spawnSync}=require('child_process');
const {JSDOM}=require('jsdom'),path=require('path'),project=path.resolve(__dirname,'..');
function scenario(removePoli){
 const dom=new JSDOM('<div id="host"></div>',{runScripts:'dangerously',url:'https://week.invalid'}),w=dom.window;
 const root=w.document.querySelector('#host').attachShadow({mode:'open'});root.innerHTML=fs.readFileSync(project+'/ui.html','utf8');
 w.eval(fs.readFileSync(project+'/ui.js','utf8').replace('export default function','window.mount=function'));
 const script=`import json\nfrom backend import *\ns=envelope_demo_data()\ne=s['events'][0];e.update(startDate='2026-12-06',endDate='2026-12-06',completed=False)\ns['events']=[e];s['assignments']=[]\n${removePoli?"s['personnel']=[p for p in s['personnel'] if p['role']!='Poli']":""}\nprint(json.dumps(dict(snapshot=s,revision=0,today='2026-12-05',initialPage='pagos',rates=PAY_RATES,mode='pruebas',reply=None)))`;
 const seed=spawnSync('python',['-c',script],{encoding:'utf8',env:{...process.env,PYTHONPATH:project}});assert.equal(seed.status,0,seed.stderr);
 let data=JSON.parse(seed.stdout),pending=[];
 function render(){w.mount({parentElement:root,data,setTriggerValue:(key,value)=>pending.push(value)});}
 render();root.querySelector('#oc-prepare-week').click();assert.ok(root.querySelector('#oc-prepare-result').textContent.includes('Preparando'));
 const rpc=spawnSync('python',[project+'/tests/rpc_runner.py'],{encoding:'utf8',input:JSON.stringify({state:data.snapshot,revision:0,command:pending[0],today:data.today,simulationDate:data.today}),env:{...process.env,PYTHONPATH:project}});assert.equal(rpc.status,0,rpc.stderr);
 const result=JSON.parse(rpc.stdout);data={...data,snapshot:result.state,revision:result.revision,reply:result.reply};render();
 if(removePoli){assert.equal(result.reply.ok,false);assert.ok(root.querySelector('#oc-prepare-result').textContent.includes('Poli'));assert.equal(data.snapshot.assignments.length,0);}
 else{assert.equal(result.reply.ok,true);assert.equal(data.snapshot.assignments.length,12);assert.equal(root.querySelectorAll('.oc-casino-envelope-rows tr').length,12);
   assert.ok(root.querySelector('.oc-envelope-money').textContent.includes('Previsto'));
   assert.equal(root.querySelector('.oc-envelope-money button'),null);
   const filter=root.querySelector('#oc-ready-only');filter.checked=true;filter.dispatchEvent(new w.Event('change'));
   assert.equal(root.querySelectorAll('.oc-casino-envelope-rows tr').length,0);
   assert.ok(root.querySelector('#oc-envelopes-empty').textContent.includes('listos para entregar'));}
 w.close();
}
scenario(false);scenario(true);process.stdout.write('OK: evento mañana → equipo de esta semana → sobres previstos sin habilitar el pago futuro; falta de Poli visible junto al botón, sin guardado parcial.\n');

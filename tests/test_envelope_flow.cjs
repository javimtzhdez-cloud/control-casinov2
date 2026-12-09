const fs=require('fs'),assert=require('node:assert/strict'),{spawnSync}=require('child_process');
const {JSDOM,VirtualConsole}=require('jsdom');const path=require('path'),project=path.resolve(__dirname,'..');
const errors=[],vc=new VirtualConsole();vc.on('jsdomError',e=>errors.push(e.message));
const dom=new JSDOM('<div id="host"></div>',{runScripts:'dangerously',url:'https://demo.invalid',virtualConsole:vc});const w=dom.window;
const root=w.document.querySelector('#host').attachShadow({mode:'open'});root.innerHTML=fs.readFileSync(project+'/ui.html','utf8');
w.eval(fs.readFileSync(project+'/ui.js','utf8').replace('export default function','window.mount=function'));
const seed=spawnSync('python',['-c',"import json;from backend import *;from tests.fixtures import envelope_demo_data,replacement_case_data;print(json.dumps(dict(snapshot=envelope_demo_data(),revision=0,today='2026-12-05',now='2026-12-05T23:59:59',initialPage='pagos',rates=PAY_RATES,mode='pruebas',reply=None)))"],{encoding:'utf8',env:{...process.env,PYTHONPATH:project}});assert.equal(seed.status,0,seed.stderr);
let data=JSON.parse(seed.stdout),pending=[];const before=JSON.parse(JSON.stringify(data.snapshot));
function render(){w.mount({parentElement:root,data,setTriggerValue:(k,v)=>{assert.equal(k,'command');pending.push(v);}});}
function flush(){assert.equal(pending.length,1);const cmd=pending.shift();assert.equal(cmd.type,'prepare_envelopes');const rpc=spawnSync('python',[project+'/tests/rpc_runner.py'],{input:JSON.stringify({state:data.snapshot,revision:data.revision,command:cmd,today:data.today,simulationDate:data.today}),encoding:'utf8',env:{...process.env,PYTHONPATH:project}});assert.equal(rpc.status,0,rpc.stderr);const response=JSON.parse(rpc.stdout);assert.equal(response.reply.ok,true,response.reply.message);data={...data,snapshot:response.state,revision:response.revision,reply:response.reply};render();}
render();assert.equal(root.querySelector('[data-oc-panel=pagos]').hidden,false);assert.equal(pending.length,0);
assert.equal(root.querySelectorAll('.oc-casino-envelope-rows tr').length,12);assert.equal(data.snapshot.assignments.length,12);
root.querySelector('#oc-prepare-week').click();flush();assert.equal(data.snapshot.assignments.length,38);
assert.deepEqual(data.snapshot.events[0],before.events[0]);assert.deepEqual(data.snapshot.assignments.filter(a=>a.eventId===before.events[0].id),before.assignments);
const master=data.snapshot.personnel.find(p=>p.role==='Maestro de ceremonias');const row=root.querySelector('[data-envelope-person="'+master.id+'"]');assert.ok(row);
assert.ok(row.querySelector('.oc-envelope-money').textContent.includes('$500.00 · 1 turno'));assert.ok(row.querySelector('.oc-envelope-event-count').textContent.includes('Esmeralda'));assert.equal(row.querySelectorAll('.oc-envelope-next').length,1);assert.ok(row.textContent.includes('Anakai'));assert.ok(row.textContent.includes('12'));assert.ok(row.textContent.includes('5:00 p. m.'));assert.ok(row.textContent.includes('Citación:'));assert.ok(row.textContent.includes('Maestro de ceremonias'));
assert.equal(root.querySelectorAll('[data-envelope-casino]').length,4);assert.equal(root.querySelector('[data-envelope-casino="1"]').querySelectorAll('tbody tr').length,12);
assert.ok(root.querySelector('#oc-envelopes-total').textContent.includes('4,060.00'));
assert.ok(root.querySelector('#oc-only-notify-list').children.length>0);assert.ok(root.querySelector('#oc-prepare-result').textContent);
const prepared=JSON.parse(JSON.stringify(data.snapshot));root.querySelector('#oc-prepare-week').click();flush();assert.deepEqual(data.snapshot,prepared);
root.querySelector('.oc-nav [data-oc-page=equipo]').click();
const djInputs=[...root.querySelectorAll('#oc-weekly-plans input[name=count2]')];assert.equal(djInputs.length,2);
assert.ok(djInputs.every(input=>input.value==='0'&&input.disabled));
root.querySelector('.oc-nav [data-oc-page=personal]').click();
const notices=root.querySelector('#oc-notify-list');assert.ok(notices.children.length>0);assert.equal(notices.textContent.includes(master.name),false);assert.equal(errors.length,0,errors.join('\n'));
process.stdout.write('OK: demo 5/12 → preparar → asignación automática 12/12 y 13/12 → sobres sólo semana 1 → repetición sin duplicados.\n');w.close();

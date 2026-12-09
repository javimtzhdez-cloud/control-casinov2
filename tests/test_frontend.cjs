const fs=require('fs'),assert=require('node:assert/strict'),{spawnSync}=require('child_process');
const {JSDOM,VirtualConsole}=require('jsdom');
const path=require('path'),project=path.resolve(__dirname,'..');
const errors=[];const vc=new VirtualConsole();vc.on('jsdomError',e=>errors.push(e.message));
const dom=new JSDOM('<div id="host"></div>',{runScripts:'dangerously',url:'https://tests.invalid',virtualConsole:vc});const w=dom.window;
const root=w.document.querySelector('#host').attachShadow({mode:'open'});root.innerHTML=fs.readFileSync(project+'/ui.html','utf8');
w.eval(fs.readFileSync(project+'/ui.js','utf8').replace('export default function','window.mount = function'));
const seed=`import json,backend
from backend import *
backend.today=lambda:date(2026,11,19)
s=empty_state()
for role,count in {'Mesero':4,'Maestro de ceremonias':4,'DJ':4,'Cocina':8,'Baños':4,'Poli':4,'Puerta':4,'Barra':8,'Garrotero':4}.items():
 for i in range(count):s['personnel'].append(dict(id=uid(),name=f'Personal {role} {i}',role=role,casino=CASINOS[i%4]))
for day,done in [('2026-11-17',True),('2026-11-24',False)]:
 for cid in range(1,5):
  end,hour=schedule(day,'20:00');e=dict(id=uid(),casinoId=cid,name='Evento '+str(cid),type='Boda',startDate=day,startTime='20:00',endDate=end,endTime=hour,details=dict(personas='20',precioPersona='250',carne='Lomo natural'),payments=[],completed=False,staffing=[dict(role=r,count=(0 if r=='Garrotero' else 1),payCents=50000) for r in ROLES]);s['events'].append(e)
  if done:
   for r in [r for r in ROLES if r!='Garrotero']:s=assign_auto(s,e['id'],r,2 if r=='Cocina' else FIXED_STAFF.get(r,1),50000)
   next(x for x in s['events'] if x['id']==e['id'])['completed']=True
print(json.dumps(dict(snapshot=validate(s),revision=0,today='2026-11-19',mode='pruebas',rates=PAY_RATES,reply=None)))`;

let data=JSON.parse(spawnSync('python',['-c',seed],{encoding:'utf8',env:{...process.env,PYTHONPATH:project}}).stdout);let pending=[];
function emit(key,value){assert.equal(key,'command');pending.push(value);}
function render(){w.mount({parentElement:root,data,setTriggerValue:emit});}
function flush(){assert.equal(pending.length,1);const cmd=pending.shift();const rpc=spawnSync('python',[project+'/tests/rpc_runner.py'],{input:JSON.stringify({state:data.snapshot,revision:data.revision,command:cmd,today:data.today}),encoding:'utf8',env:{...process.env,PYTHONPATH:project}});assert.equal(rpc.status,0,rpc.stderr);const response=JSON.parse(rpc.stdout);data={...data,snapshot:response.state,revision:response.revision,reply:response.reply};render();return response.reply;}
function change(el,value,event='change'){el.value=value;el.dispatchEvent(new w.Event(event,{bubbles:true}));}
function submit(form){form.dispatchEvent(new w.Event('submit',{bubbles:true,cancelable:true}));}
function nav(page){root.querySelector('.oc-nav [data-oc-page='+page+']').click();}
async function run(){
render();assert.equal(errors.length,0,errors.join('\n'));
nav('personal');assert.equal(root.querySelectorAll('#oc-personnel-rows tr').length,44);
root.querySelector('#oc-add-personnel').click();let pf=root.querySelector('#oc-personnel-form');pf.elements.nombre.value='Nueva persona';pf.elements.rol.value='Mesero';pf.elements.casino.value='Regina';submit(pf);assert.equal(flush().ok,true);assert.equal(data.snapshot.personnel.length,45);
nav('eventos');const future=data.snapshot.events.find(e=>!e.completed&&e.casinoId===1);const card=root.querySelector('#oc-casino-1');card.querySelector('.oc-month').value=String(Number(future.startDate.slice(5,7))-1);card.querySelector('.oc-month').dispatchEvent(new w.Event('change'));card.querySelector('[data-date="'+future.startDate+'"]').click();card.querySelector('.oc-event-result').click();
assert.equal(root.querySelector('[data-config-tab=equipo]'),null);
let form=root.querySelector('#oc-contract');change(form.elements.personas,'45','input');assert.ok(root.querySelector('#oc-required-staff').textContent.includes('2 meseros para 5 mesas'));change(form.elements.personas,'101','input');assert.match(root.querySelector('#oc-required-staff').textContent,/1 en Cocina por coincidir tres o más eventos.*2 Garrotero/);change(form.elements.personas,'20','input');form.elements.contratante.value='Cliente de prueba';change(form.elements.precioPersona,'300.15','input');change(form.elements.carne,'Pollo Florentina (+$15.00 extra)');
form.elements.contratante.focus();
change(form.elements.contratante,'Cliente de','input');
await new Promise(resolve=>setTimeout(resolve,1000));
assert.equal(pending.length,0);
change(form.elements.contratante,'Cliente de prueba','input');
form.elements.precioPersona.focus();
await new Promise(resolve=>setTimeout(resolve,400));
assert.equal(pending.length,0);
form.elements.precioPersona.blur();
await new Promise(resolve=>setTimeout(resolve,400));
assert.equal(pending[0]?.type,'save_event');
assert.equal(pending[0].event.details.contratante,'Cliente de prueba');
assert.equal(flush().ok,true);
assert.match(root.querySelector('#oc-contract-status').textContent,/Cambios guardados/);
assert.equal(data.snapshot.events.find(e=>e.id===future.id).totalCents,630300);
// Editing the schedule must enforce closing time and cleaning on both date and time changes.
change(form.elements.inicio,'22:01','input');
assert.match(root.querySelector('#oc-config-schedule').textContent,/3:00 a. m./);
submit(form);assert.equal(pending.length,0);
assert.match(root.querySelector('#oc-contract-status').textContent,/3:00 a. m./);
change(form.elements.inicio,'22:00','input');
submit(form);assert.equal(flush().ok,true);
assert.equal(data.snapshot.events.find(e=>e.id===future.id).endTime,'03:00');
change(form.elements.inicio,'06:59','input');
change(form.elements.fecha,'2026-11-18','input');
assert.match(root.querySelector('#oc-config-schedule').textContent,/6 horas.*Evento 1/);
submit(form);assert.equal(pending.length,0);
assert.match(root.querySelector('#oc-contract-status').textContent,/6 horas/);
change(form.elements.inicio,'07:00','input');
submit(form);assert.equal(flush().ok,true);
assert.equal(data.snapshot.events.find(e=>e.id===future.id).startTime,'07:00');
change(form.elements.staffingMode,'none','change');submit(form);assert.equal(flush().ok,true);
assert.equal(data.snapshot.events.find(e=>e.id===future.id).details.staffingMode,'none');
assert.ok(root.querySelector('#oc-required-staff').textContent.includes('sin generar turnos'));
change(form.elements.staffingMode,'automatic','change');submit(form);assert.equal(flush().ok,true);
assert.equal(data.snapshot.events.find(e=>e.id===future.id).details.staffingMode,undefined);
change(form.elements.fecha,'2026-11-24','input');change(form.elements.inicio,'20:00','input');
submit(form);assert.equal(flush().ok,true);
root.querySelector('[data-config-tab=cobros]').click();const pay=root.querySelector('#oc-event-payment');pay.elements.importe.value='1000.25';submit(pay);assert.equal(flush().ok,true);assert.equal(data.snapshot.events.find(e=>e.id===future.id).payments[0].amount,100025);
root.querySelector('[data-config-tab=datos]').click();root.querySelector('#oc-download-contract').click();const contract=flush();assert.equal(contract.ok,true);assert.ok(contract.contractPdf.startsWith('JVBER'));assert.equal(root.querySelector('#oc-ready-contract').hidden,false);
nav('pagos');assert.equal(pending.length,0);assert.equal(root.querySelector('#oc-prepare-week').textContent,'Preparar sobres de esta semana');root.querySelector('#oc-prepare-week').click();assert.equal(pending[0].type,'prepare_envelopes');assert.equal(flush().ok,true);assert.equal(data.snapshot.assignments.length,76);assert.equal(root.querySelector('#oc-pay-friday'),null);assert.equal(root.querySelectorAll('[data-envelope-casino]').length,4);assert.equal(root.querySelector('[data-oc-panel=pagos]').querySelectorAll('details').length,5);assert.equal(root.querySelectorAll('.oc-casino-envelope-rows tr').length,40);assert.equal(root.querySelector('#oc-export-labels').hidden,false);assert.equal(root.querySelector('[data-oc-panel=pagos] #oc-weekly-plans'),null);assert.equal(root.querySelector('[data-oc-panel=pagos] #oc-notify-panel'),null);assert.equal(root.querySelector('#oc-older-balances'),null);assert.equal(root.querySelector('[data-oc-panel=pagos] .oc-register-envelope-payment'),null);assert.ok(root.querySelector('[data-envelope-casino=\"1\"]').textContent.includes('Esmeralda'));
const firstEnvelope=root.querySelector('.oc-casino-envelope-rows tr');assert.equal(firstEnvelope.children.length,4);assert.ok(firstEnvelope.querySelector('.oc-envelope-event-count').textContent.includes('·'));const mesero=data.snapshot.assignments.find(a=>a.role==='Mesero'&&!data.snapshot.events.find(e=>e.id===a.eventId).completed);assert.equal(mesero.payCents,32000);nav('personal');assert.ok([...pf.elements.rol.options].some(o=>o.value==='Garrotero'));nav('equipo');const plan=root.querySelector('#oc-weekly-plans [data-event-id="'+future.id+'"] form');
assert.equal(plan.elements.mode.value,'automatic');
assert.equal(plan.elements.count7.disabled,true);
change(plan.elements.mode,'custom');assert.equal(plan.elements.count7.disabled,false);
plan.elements.count7.value='1';submit(plan);assert.equal(flush().ok,true);
const savedPlan=data.snapshot.events.find(event=>event.id===future.id);
assert.equal(savedPlan.details.staffingMode,'custom');
assert.equal(savedPlan.staffing.find(need=>need.role==='Barra').count,1);
const savedForm=root.querySelector('#oc-weekly-plans [data-event-id="'+future.id+'"] form');
change(savedForm.elements.mode,'automatic');submit(savedForm);assert.equal(flush().ok,true);
assert.equal(data.snapshot.events.find(event=>event.id===future.id).details.staffingMode,undefined);
nav('pagos');root.querySelector('#oc-prepare-week').click();assert.equal(pending[0].type,'prepare_envelopes');assert.equal(flush().ok,true);assert.equal(data.snapshot.assignments.length,76);assert.equal(root.querySelectorAll('.oc-casino-envelope-rows tr').length,40);nav('personal');assert.equal(root.querySelector('#oc-envelope-delivery'),null);
const newId=data.snapshot.personnel.find(p=>p.name==='Nueva persona').id;root.querySelector('[data-person-id="'+newId+'"] [data-action=edit]').click();pf.elements.nombre.value='Persona editada';pf.elements.rol.value='DJ';pf.querySelector('input[name=rolesExtra][value=Baños]').checked=true;submit(pf);assert.equal(flush().ok,true);assert.equal(data.snapshot.personnel.find(p=>p.id===newId).role,'DJ');assert.deepEqual(data.snapshot.personnel.find(p=>p.id===newId).roles,['DJ','Baños']);assert.ok(root.querySelector('[data-person-id="'+newId+'"]').textContent.includes('Limpieza / Baños (L)'));
w.confirm=()=>true;root.querySelector('[data-person-id="'+newId+'"] [data-action=delete]').click();assert.equal(flush().ok,true);assert.equal(data.snapshot.personnel.length,44);
// Deleting a person with history preserves payroll and releases future unpaid shifts.
const oldId=data.snapshot.personnel[0].id;root.querySelector('[data-person-id="'+oldId+'"] [data-action=delete]').click();assert.equal(flush().ok,true);assert.equal(data.snapshot.personnel.find(p=>p.id===oldId).active,false);assert.equal(root.querySelectorAll('#oc-personnel-rows tr').length,43);
// Simulate another browser winning a revision: rejected local data must be replaced by server data.
root.querySelector('#oc-add-personnel').click();pf=root.querySelector('#oc-personnel-form');pf.elements.nombre.value='No debe persistir';pf.elements.rol.value='DJ';pf.elements.casino.value='Anakai';submit(pf);data.revision+=1;assert.equal(flush().ok,false);assert.equal(data.snapshot.personnel.length,44);
assert.equal(root.querySelectorAll('#oc-personnel-rows tr').length,43);assert.equal(errors.length,0,errors.join('\n'));
nav('disponibilidad');
const bookingCalendar=root.querySelector('#oc-casino-1');
change(bookingCalendar.querySelector('.oc-month'),'11');
bookingCalendar.querySelector('[data-date="2026-12-30"]').click();
bookingCalendar.querySelector('.oc-selection > button').click();
const booking=bookingCalendar.querySelector('.oc-booking');
booking.elements.name.value='Evento ficticio publicado';
assert.equal(booking.querySelector('button[type=submit]').textContent,'Publicar evento');
submit(booking);
assert.equal(pending.length,1);
assert.equal(flush().ok,true);
assert.ok(data.snapshot.events.some(e=>e.name==='Evento ficticio publicado'&&e.startDate==='2026-12-30'));
assert.equal(pending.length,0);
process.stdout.write('OK: interfaz → Python → confirmación: alta, edición y baja, precio, extras, cobro, contrato, asignación semanal, eventos ya trabajados, sobres por casino y conflicto entre sesiones.\n');w.close();

}
run().catch(error=>{console.error(error);w.close();process.exitCode=1;});

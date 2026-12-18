export default function({parentElement,data,setTriggerValue}) {
const root=parentElement.querySelector('#calderon-design');
  if(root.__calderon){root.__calderon.receive(data,setTriggerValue);return;}
  const bridge={data,emit:setTriggerValue,today:data.today,revision:data.revision,pending:null,receivedAt:performance.now()};
  const assignments=[];const staffPayments=[];let preparedEnvelopes;let envelopesPreparedWeek;let envelopesPreparedBlock;let eventAutosave=null;
  let displayedEnvelopeBlock, envelopeRolloverTimer;
  function nextKey(){return globalThis.crypto?.randomUUID?.()||Date.now().toString(36)+'_'+Math.random().toString(36).slice(2);}
  const syncbar=document.createElement('div');syncbar.className='oc-syncbar';
  syncbar.innerHTML='<span id="oc-sync-status" role="status">Datos cargados</span><button type="button" class="cursor-interaction">Actualizar</button>';
  root.prepend(syncbar);
  function status(message,error=false){const node=root.querySelector('#oc-sync-status');node.textContent=message;node.classList.toggle('oc-sync-error',error);}
  function snapshot(){return {version:2,personnel:JSON.parse(JSON.stringify(personnel)),events:states.flatMap(s=>s.events.map(e=>({...e,casinoId:s.id}))),assignments:JSON.parse(JSON.stringify(assignments)),staffPayments:JSON.parse(JSON.stringify(staffPayments)),...(preparedEnvelopes?{preparedEnvelopes}:{}),...(envelopesPreparedWeek?{envelopesPreparedWeek}:{}),...(envelopesPreparedBlock?{envelopesPreparedBlock}:{})};}
  function command(type,extra={}){
    if(bridge.pending)return;
    const id=nextKey();bridge.pending=id;bridge.pendingType=type;bridge.pendingLabel=extra.label;status('Guardando…');if(type==='prepare_envelopes'){root.querySelector('#oc-prepare-result').textContent='Preparando personal y sobres…';}root.setAttribute('aria-busy','true');
    root.querySelectorAll('main, .oc-header').forEach(el=>{el.inert=true;});
    bridge.emit('command',{id,revision:bridge.revision,type,...extra});
  }
  function commit(label){command('save',{snapshot:snapshot(),label});}
  syncbar.querySelector('button').addEventListener('click',()=>command('refresh'));
  function hydrate(saved){
    const old=new Map(states.flatMap(s=>s.events).map(e=>[String(e.id),e]));
    states.forEach(state=>{state.events=saved.events.filter(e=>e.casinoId===state.id).map(e=>{
      const prior=old.get(String(e.id));return prior?Object.assign(prior,e):JSON.parse(JSON.stringify(e));
    });});
    personnel.splice(0,personnel.length,...saved.personnel.map(p=>({...p})));
    assignments.splice(0,assignments.length,...saved.assignments.map(a=>({...a})));
    staffPayments.splice(0,staffPayments.length,...saved.staffPayments.map(p=>({...p})));
    preparedEnvelopes=saved.preparedEnvelopes;
    envelopesPreparedWeek=saved.envelopesPreparedWeek;
    envelopesPreparedBlock=saved.envelopesPreparedBlock;
    if(currentEvent){const found=states.flatMap(s=>s.events).find(e=>String(e.id)===String(currentEvent.id));currentEvent=found||null;}
  }
  function receive(update,emit){
    const envelopesVisible=!root.querySelector('[data-oc-panel=pagos]').hidden;
    bridge.emit=emit;bridge.today=update.today;bridge.revision=update.revision;bridge.data=update;bridge.receivedAt=performance.now();
    const reply=update.reply;
    if(!reply||reply.id!==bridge.pending){
      if(envelopesVisible&&!bridge.pending){hydrate(update.snapshot);renderEnvelopes();}
      return;
    }
    bridge.pending=null;root.removeAttribute('aria-busy');root.querySelectorAll('main, .oc-header').forEach(el=>{el.inert=false;});
    const savedEvent=bridge.pendingType==='save_event';
    if(savedEvent)eventAutosave?.settle(reply);
    const savedNotice=bridge.pendingType==='replace_staff'&&reply.ok?replacementMessage.value:'';
    hydrate(update.snapshot);
    states.forEach(state=>{renderMonth(state);if(state.selected)showDay(state,state.selected);});
    renderPersonnel();
    if(!currentEvent&&!root.querySelector('[data-oc-panel=configurar]').hidden)openPage('eventos');
    if(currentEvent&&root.querySelector('[data-oc-panel=configurar]').hidden===false){
      if((!reply.ok&&!savedEvent)||reply.refresh)openEvent(currentEventState,currentEvent);
      else{
        if(savedEvent&&reply.ok){titleHeader();renderPayments();}
        renderStaff();
      }
    }
    if(envelopesVisible)renderEnvelopes();
    if(!root.querySelector('[data-oc-panel=personal]').hidden)renderStaffTools();
    if(!root.querySelector('[data-oc-panel=equipo]').hidden&&reply.ok)renderWeeklyPlans();
    if(bridge.pendingType==='save_staffing_plan'){
      const result=root.querySelector('#oc-staffing-result');
      result.textContent=reply.message;
      result.classList.toggle('oc-sync-error',!reply.ok);
    }
    if(bridge.pendingType==='replace_staff'){
      root.querySelector('#oc-replacement-status').textContent=reply.message;
      if(savedNotice)renderReplacementNotice(savedNotice.replace('¿Puedes cubrir este turno?', 'Te asignamos este turno.'));
    }
    root.querySelector('#oc-ready-pdf').hidden=true;
    root.querySelector('#oc-ready-contract')?.setAttribute('hidden','');
    if(reply.pdf&&reply.week===envelopePeriod()?.start){
      const a=root.querySelector('#oc-ready-pdf');a.href='data:application/pdf;base64,'+reply.pdf;a.download=reply.filename;a.hidden=false;
    }
    if(reply.contractPdf){const a=root.querySelector('#oc-ready-contract');if(a){a.href='data:application/pdf;base64,'+reply.contractPdf;a.download=reply.filename;a.hidden=false;}}
    status(reply.ok?(reply.message||'Guardado'):reply.message,true===!reply.ok);
    if(bridge.pendingType==='prepare_envelopes'){const result=root.querySelector('#oc-prepare-result');result.textContent=reply.message||'Preparación terminada.';result.classList.toggle('oc-sync-error',!reply.ok);}
  }
  root.__calderon={receive};

  let calendarMode='disponibilidad';
  const panels=Array.from(root.querySelectorAll('[data-oc-panel]'));
  const menu=root.querySelector('.oc-nav');
  const routes=[['disponibilidad','Verificar disponibilidad'],['eventos','Lista de eventos'],['personal','Personal'],['equipo','Personal por evento'],['pagos','Sobres']];
  function openPage(page){
    if(page!=='configurar'&&!root.querySelector('[data-oc-panel=configurar]').hidden)eventAutosave?.flush();
    if(root.querySelector('.oc-day-popover'))hideDayPopover();
    panels.forEach(panel=>{panel.hidden=panel.dataset.ocPanel!==page;});
    const activeRoute=page==='configurar'?'eventos':page;
    if(page==='pagos')renderEnvelopes();
    else clearTimeout(envelopeRolloverTimer);
    if(page==='personal')renderStaffTools();
    if(page==='equipo')renderWeeklyPlans();
    if(page==='disponibilidad'||page==='eventos'){
      calendarMode=page;
      const mount=root.querySelector(page==='eventos'?'#oc-events-calendar-mount':'#oc-availability-calendar-mount');
      mount.append(root.querySelector('#oc-calendar-module'));
      states.forEach(state=>{renderMonth(state);if(state.selected)showDay(state,state.selected);});
    }
    menu.replaceChildren();
    routes.forEach(([key,label])=>{
      const button=document.createElement('button');
      button.type='button';button.className='cursor-interaction';
      button.dataset.ocPage=key===activeRoute?'inicio':key;
      button.textContent=key===activeRoute?'Inicio':label;
      menu.append(button);
    });
  }
  root.addEventListener('click',event=>{
    const button=event.target.closest('[data-oc-page]');
    if(button&&root.contains(button))openPage(button.dataset.ocPage);
  });
  const popover=document.createElement('div');
  popover.id='oc-minimal-day-info';popover.className='oc-day-popover';
  popover.setAttribute('role','tooltip');popover.hidden=true;root.append(popover);
  let hoverAnchor=null;
  function hideDayPopover(){
    if(hoverAnchor)hoverAnchor.removeAttribute('aria-describedby');
    hoverAnchor=null;popover.hidden=true;
  }
  function showDayPopover(anchor,date,events){
    hideDayPopover();hoverAnchor=anchor;
    const [y,m,d]=date.split('-').map(Number);
    const day=new Intl.DateTimeFormat('es-MX',{weekday:'long',day:'numeric',month:'long'}).format(new Date(y,m-1,d,12));
    popover.innerHTML='<p class="oc-popover-date">'+safe(day)+'</p>'+(events.length?events.map(e=>
      '<div class="oc-popover-event"><p class="oc-popover-title">'+safe(e.name.replace(/\s*· ejemplo$/,''))+'</p>'+
      (e.startDate<date
        ? '<div class="oc-popover-hours"><div><span>Evento del día anterior · Ocupado hasta</span><p>'+hourLabel(e.endTime)+'</p></div></div>'
        : '<div class="oc-popover-hours"><div><span>Inicio</span><p>'+hourLabel(e.startTime)+'</p></div><div><span>Fin'+(e.endDate!==date?' al día siguiente':'')+'</span><p>'+hourLabel(e.endTime)+'</p></div></div>')+
      '</div>'
    ).join(''):calendarMode==='eventos'?'<p class="oc-popover-free">No comienza ningún evento</p>':'<p class="oc-popover-free">Disponible</p>');
    popover.hidden=false;
    const a=anchor.getBoundingClientRect(),r=root.getBoundingClientRect();
    const left=Math.max(12,Math.min(a.left-r.left+a.width/2-popover.offsetWidth/2,r.width-popover.offsetWidth-12));
    let top=a.top-r.top-popover.offsetHeight-10;
    if(top<12)top=a.bottom-r.top+10;
    popover.style.left=left+'px';popover.style.top=top+'px';
    anchor.setAttribute('aria-describedby',popover.id);
  }
  root.addEventListener('keydown',event=>{if(event.key==='Escape')hideDayPopover();});

  function eventSchedule(startTime,duration=5){
    if(!/^([01]\d|2[0-3]):[0-5]\d$/.test(startTime))throw new Error('Selecciona una hora de inicio válida.');
    const [hours,minutes]=startTime.split(':').map(Number);
    const startMinutes=hours*60+minutes;
    if(startMinutes>(27-duration)*60)throw new Error('Ajusta el inicio para terminar a más tardar a las 3:00 a. m.');
    const endMinutes=startMinutes+duration*60;
    return {endTime:String(Math.floor(endMinutes/60)%24).padStart(2,'0')+':'+String(endMinutes%60).padStart(2,'0'),nextDay:endMinutes>=24*60};
  }

  const months=['Enero','Febrero','Marzo','Abril','Mayo','Junio','Julio','Agosto','Septiembre','Octubre','Noviembre','Diciembre'];
  const weekdays=['LUN','MAR','MIÉ','JUE','VIE','SÁB','DOM'];
  const states=Array.from({length:4},(_,i)=>({id:i+1,name:['Esmeralda','Sophia','Anakai','Regina'][i],year:Number(bridge.today.slice(0,4)),month:Number(bridge.today.slice(5,7))-1,selected:null,events:[]}));
  let nextId=100;
  function isoDate(y,m,d){const v=new Date(y,m,d,12);return String(v.getFullYear()).padStart(4,'0')+'-'+String(v.getMonth()+1).padStart(2,'0')+'-'+String(v.getDate()).padStart(2,'0');}
  function nextDay(iso){const [y,m,d]=iso.split('-').map(Number);return isoDate(y,m-1,d+1);}
  function dateLabel(iso){const [y,m,d]=iso.split('-').map(Number);return new Intl.DateTimeFormat('es-MX',{day:'numeric',month:'long',year:'numeric'}).format(new Date(y,m-1,d,12));}
  function fullLabel(iso){const [y,m,d]=iso.split('-').map(Number);return new Intl.DateTimeFormat('es-MX',{weekday:'long',day:'numeric',month:'long',year:'numeric'}).format(new Date(y,m-1,d,12));}
  function safe(value){return String(value).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
  function onDate(state,iso){return state.events.filter(e=>e.startDate<=iso&&(e.endDate>iso||(e.endDate===iso&&e.endTime>'00:00'))).sort((a,b)=>(a.startDate+'T'+a.startTime).localeCompare(b.startDate+'T'+b.startTime));}
  function displayedEvents(state,date){
    const events=onDate(state,date);
    return calendarMode==='eventos'?events.filter(e=>e.startDate===date):events;
  }
  function hourLabel(value){const [h,m]=value.split(':').map(Number);return String(h%12||12)+':'+String(m).padStart(2,'0')+(h<12?' a. m.':' p. m.');}
  function timing(e){return 'Inicio: '+dateLabel(e.startDate)+', '+hourLabel(e.startTime)+' · Fin: '+dateLabel(e.endDate)+', '+hourLabel(e.endTime);}
  const grid=root.querySelector('#oc-calendars');
  states.forEach(state=>{
    const article=document.createElement('article');article.className='oc-casino';article.id='oc-casino-'+state.id;
    article.innerHTML='<div class="oc-casino-heading"><h3>'+state.name+'</h3><span class="oc-casino-code">CALENDARIO</span></div>'+
      '<div class="oc-calendar-nav"><button type="button" class="oc-arrow cursor-interaction" data-shift="-1" aria-label="Mes anterior de '+state.name+'"><span aria-hidden="true">‹</span></button>'+
      '<label><span class="oc-visually-hidden">Mes de '+state.name+'</span><select class="oc-month">'+months.map((m,i)=>'<option value="'+i+'">'+m+'</option>').join('')+'</select></label>'+
      '<label><span class="oc-visually-hidden">Año de '+state.name+'</span><input class="oc-year" type="number" min="1900" max="9999" step="1" value="2026" aria-label="Año de '+state.name+'"></label>'+
      '<button type="button" class="oc-arrow cursor-interaction" data-shift="1" aria-label="Mes siguiente de '+state.name+'"><span aria-hidden="true">›</span></button></div>'+
      '<div class="oc-weekdays" aria-hidden="true">'+weekdays.map(w=>'<span>'+w+'</span>').join('')+'</div>'+
      '<div class="oc-days" role="group" aria-label="Días de '+state.name+'"></div>'+
      '<p class="oc-calendar-hint">Pasa el cursor o toca un día para ver sus horarios.</p><div class="oc-selection" data-empty="true" aria-live="polite"><span>Selecciona una fecha en el calendario.</span></div>';
    grid.append(article);state.element=article;
    const select=article.querySelector('.oc-month');
    const year=article.querySelector('.oc-year');
    select.addEventListener('change',()=>{state.month=Number(select.value);renderMonth(state);});
    year.addEventListener('change',()=>{
      const value=Number(year.value);
      if(!Number.isInteger(value)||value<1900||value>9999){year.value=state.year;return;}
      state.year=value;renderMonth(state);
    });
    article.querySelectorAll('[data-shift]').forEach(b=>b.addEventListener('click',()=>{
      const dt=new Date(state.year,state.month+Number(b.dataset.shift),1,12);
      if(dt.getFullYear()<1900||dt.getFullYear()>9999)return;
      state.year=dt.getFullYear();state.month=dt.getMonth();renderMonth(state);
    }));
    renderMonth(state);
  });
  function renderMonth(state){
    const article=state.element;
    hideDayPopover();
    if(state.selected&&!state.selected.startsWith(isoDate(state.year,state.month,1).slice(0,7))){
      state.selected=null;article.querySelector('.oc-selection').textContent='Selecciona una fecha en el calendario.';article.querySelector('.oc-selection').dataset.empty='true';
    }
    article.querySelector('.oc-month').value=String(state.month);
    article.querySelector('.oc-year').value=String(state.year);
    const days=article.querySelector('.oc-days');days.replaceChildren();
    const first=(new Date(state.year,state.month,1,12).getDay()+6)%7;
    const count=new Date(state.year,state.month+1,0,12).getDate();
    const cells=Math.ceil((first+count)/7)*7;
    for(let i=0;i<cells;i++){
      const day=i-first+1;
      if(day<1||day>count){const gap=document.createElement('span');gap.setAttribute('aria-hidden','true');days.append(gap);continue;}
      const date=isoDate(state.year,state.month,day);
      const events=displayedEvents(state,date);
      const tooltip=fullLabel(date)+' · '+(events.length?events.map(e=>e.name+' · '+
        (e.startDate<date?'Evento del día anterior · Ocupado hasta '+hourLabel(e.endTime):timing(e))).join(' | '):
        calendarMode==='eventos'?'No comienza ningún evento':'Disponible · sin eventos registrados');
      const b=document.createElement('button');b.type='button';b.className='oc-day cursor-interaction'+(events.length?' is-busy':'')+(date===bridge.today?' is-today':'');
      b.dataset.date=date;b.setAttribute('aria-label',tooltip);
      b.addEventListener('mouseenter',()=>showDayPopover(b,date,events));
      b.addEventListener('mouseleave',hideDayPopover);
      b.addEventListener('focus',()=>showDayPopover(b,date,events));
      b.addEventListener('blur',hideDayPopover);
      b.setAttribute('aria-pressed',String(state.selected===date));
      b.innerHTML='<span>'+day+'</span><span class="oc-day-marker" aria-hidden="true"></span>';
      b.addEventListener('click',()=>{
        hideDayPopover();
        state.selected=date;
        days.querySelectorAll('button').forEach(el=>el.setAttribute('aria-pressed',String(el===b)));
        showDay(state,date);
      });
      days.append(b);
    }
  }
  function showDay(state,date){
    const area=state.element.querySelector('.oc-selection');
    area.dataset.empty='false';
    const events=displayedEvents(state,date);
    area.innerHTML='<p class="oc-selected-date">'+safe(fullLabel(date))+'</p>';
    if(calendarMode==='eventos'){
      if(!events.length)area.insertAdjacentHTML('beforeend','<p class="oc-config-help">No hay eventos para esta fecha.</p>');
      events.forEach(event=>{
        const button=document.createElement('button');button.type='button';button.className='oc-event-result cursor-interaction';
        button.innerHTML='<span class="oc-event-link">'+safe(event.name.replace(/\s*· ejemplo$/,''))+' ↗</span><span>'+hourLabel(event.startTime)+' — '+hourLabel(event.endTime)+(event.endDate!==event.startDate?' del día siguiente':'')+'</span>';
        button.addEventListener('click',()=>openEvent(state,event));area.append(button);
      });
      return;
    }
    if(!events.length){area.insertAdjacentHTML('beforeend','<p class="oc-available">Disponible · no hay eventos registrados.</p>');}
    events.forEach(e=>{
      const entry=document.createElement('div');entry.className='oc-event-snippet';
      const timeDescription=e.startDate<date
        ? 'Evento del día anterior ('+safe(dateLabel(e.startDate))+')<br>Ocupado hasta las '+hourLabel(e.endTime)
        : 'Inicio: '+safe(dateLabel(e.startDate))+' · '+hourLabel(e.startTime)+'<br>Fin: '+safe(dateLabel(e.endDate))+' · '+hourLabel(e.endTime);
      entry.innerHTML='<p class="oc-event-name">'+safe(e.name)+'</p><p class="oc-event-time">'+timeDescription+'</p><button type="button" class="oc-text-button cursor-interaction">Consultar evento</button><div class="oc-inset-detail" hidden></div>';
      const button=entry.querySelector('button');const detail=entry.querySelector('.oc-inset-detail');button.setAttribute('aria-expanded','false');
      detail.textContent=state.name+' · '+e.type+'. '+timing(e)+'. Evento de esta vista previa.';
      button.addEventListener('click',()=>openEvent(state,e));
      area.append(entry);
    });
    const add=document.createElement('button');add.type='button';add.className='oc-primary oc-small-primary cursor-interaction';
    add.textContent=events.length?'Consultar otro horario de este día':'Agendar este día';
    add.addEventListener('click',()=>showBooking(state,date,area,add));area.append(add);
  }
  function showBooking(state,date,area,trigger){
    trigger.hidden=true;
    const form=document.createElement('form');form.className='oc-booking';
    form.innerHTML='<label>Nombre del evento<input name="name" type="text" maxlength="120" required placeholder="Nombre del evento"></label>'+
      '<div class="oc-booking-times"><label>Hora de inicio<input name="start" type="time" value="18:00" max="22:00" required></label><label>Hora de fin<input name="end" type="time" value="23:00" readonly required></label></div>'+
      '<label class="oc-nextday"><input name="nextday" type="checkbox" disabled>Termina al día siguiente</label>'+
      '<p class="oc-calendar-hint" style="margin:0">Duración: 5 horas · Cierre máximo: 3:00 a. m.</p><p class="oc-booking-error" role="alert" hidden></p><div class="oc-booking-actions"><button class="oc-primary oc-small-primary cursor-interaction" type="submit">Publicar evento</button><button class="oc-text-button cursor-interaction" type="button">Cancelar</button></div>';
    const startField=form.querySelector('input[name=start]');
    const endField=form.querySelector('input[name=end]');
    const nextDayField=form.querySelector('input[name=nextday]');
    function updateEndTime(){
      const error=form.querySelector('.oc-booking-error');
      startField.setCustomValidity('');error.hidden=true;
      if(!startField.value){endField.value='';nextDayField.checked=false;return;}
      try{
        const schedule=eventSchedule(startField.value);
        endField.value=schedule.endTime;nextDayField.checked=schedule.nextDay;
      }catch(exc){
        endField.value='';nextDayField.checked=false;
        startField.setCustomValidity(exc.message);error.textContent=exc.message;error.hidden=false;
      }
    }
    startField.addEventListener('input',updateEndTime);
    startField.addEventListener('change',updateEndTime);
    updateEndTime();
    form.querySelector('button[type=button]').addEventListener('click',()=>{form.remove();trigger.hidden=false;});
    form.addEventListener('submit',event=>{
      event.preventDefault();const data=new FormData(form);
      const name=String(data.get('name')||'').trim();const startTime=startField.value;
      const error=form.querySelector('.oc-booking-error');
      let schedule;
      try{schedule=eventSchedule(startTime);}catch(exc){error.textContent=exc.message;error.hidden=false;return;}
      const endTime=schedule.endTime;const endDate=schedule.nextDay?nextDay(date):date;
      const start=date+'T'+startTime;const end=endDate+'T'+endTime;
      let message='';
      if(!name)message='Escribe el nombre del evento.';
      else if(end>nextDay(date)+'T03:00')message='El evento debe terminar a más tardar a las 3:00 a. m.';
      else if(state.events.some(e=>spacingConflict(e,start,end)))message='Debe haber al menos 6 horas libres entre el fin de un evento y el inicio del siguiente.';
      if(message){error.textContent=message;error.hidden=false;return;}
      state.events.push({id:nextKey(),name,type:'Evento',startDate:date,startTime,endDate,endTime});
      renderMonth(state);showDay(state,date);commit('Publicar evento');
    });
    area.append(form);
  }
  const mobilePicker=root.querySelector('.oc-mobile-casinos');
  function selectMobileCasino(id){
    hideDayPopover();
    states.forEach(state=>state.element.classList.toggle('oc-mobile-off',state.id!==id));
    mobilePicker.querySelectorAll('button').forEach(button=>button.setAttribute('aria-pressed',String(Number(button.dataset.casinoId)===id)));
  }
  states.forEach(state=>{
    const button=document.createElement('button');button.type='button';button.className='cursor-interaction';
    button.textContent=state.name;button.dataset.casinoId=String(state.id);
    button.setAttribute('aria-controls',state.element.id);button.setAttribute('aria-pressed',String(state.id===1));
    button.addEventListener('click',()=>selectMobileCasino(state.id));mobilePicker.append(button);
  });
  selectMobileCasino(1);
  window.addEventListener('resize',hideDayPopover);
  let currentEvent=null;
  let currentEventState=null;
  let configTab='datos';
  const menuOptions={
    carne:['Lomo natural','Lomo mechado','Pastel de carne','Pollo Florentina (+$15.00 extra)','Pollo con vegetales (+$15.00 extra)'],
    salsa:['Greiby de champiñón','Crema de almendras','Crema de poblano','Salsa de almendras','Salsa chipotle','Salsa Teriyaki'],
    espagueti:['Blanco','Verde','Rojo'],
    guarnicion:['Verduras al vapor','Puré de papa','Ensalada española','Ensalada mediterránea'],
    mesa:['Redonda','Cuadrada'],silla:['Acojinada','Tiffany'],
    cubremantel:['Encaje','Morado','Beige','Dorado con negro'],
    cubresilla:['Blanco','Negro'],plato:['Madera','Acero inox.'],centro:['1','2','3']
  };
  function currency(value){return new Intl.NumberFormat('es-MX',{style:'currency',currency:'MXN'}).format(value/100);}
  function toCents(value){
    const text=String(value).trim();
    if(!/^\d+(\.\d{1,2})?$/.test(text))throw new Error('Escribe un importe no negativo, con máximo dos decimales.');
    const [whole,fraction='']=text.split('.');const number=Number(whole)*100+Number(fraction.padEnd(2,'0'));
    if(!Number.isSafeInteger(number)||number>100000000000)throw new Error('El importe es demasiado grande.');
    return number;
  }
  function pricingFor(data){
    const count=Number(data.personas);
    if(!Number.isInteger(count)||count<1||count>10000)throw new Error('Indica el número de personas para calcular el total.');
    if(String(data.precioPersona??'').trim()==='')throw new Error('Indica el precio por persona para calcular el total.');
    const unit=toCents(data.precioPersona);
    const premium=new Set(['Pollo Florentina (+$15.00 extra)','Pollo con vegetales (+$15.00 extra)']);
    const chosen=[data.carne];if(data.combinar&&count>=200)chosen.push(data.carne2);
    const extras=[];
    if(chosen.some(option=>premium.has(option)))extras.push({name:'Pollo con costo extra',unit:1500});
    if(data.extraGuarnicion)extras.push({name:'Guarnición extra',unit:1000});
    const extraUnit=extras.reduce((sum,item)=>sum+item.unit,0);
    const base=unit*count,extra=extraUnit*count,total=base+extra;
    if(!Number.isSafeInteger(total)||total>100000000000)throw new Error('El total calculado es demasiado grande.');
    return {count,unit,extras,extraUnit,base,extra,total};
  }

  function paidTotal(event){return (event.payments||[]).reduce((sum,p)=>sum+p.amount,0);}
  function inputField(label,name,type,value,attrs=''){
    return '<label>'+safe(label)+'<input name="'+name+'" type="'+type+'" value="'+safe(value??'')+'" '+attrs+'></label>';
  }
  function selectField(label,name,options,value){
    return '<label>'+safe(label)+'<select name="'+name+'"><option value="">Por definir</option>'+options.map(option=>'<option'+(option===value?' selected':'')+'>'+safe(option)+'</option>').join('')+'</select></label>';
  }
  function titleHeader(){
    root.querySelector('#oc-event-heading').textContent=currentEvent.name.replace(/\s*· ejemplo$/,'');
    root.querySelector('#oc-event-venue').textContent=currentEventState.name;
    root.querySelector('#oc-event-when').textContent=dateLabel(currentEvent.startDate)+' · '+hourLabel(currentEvent.startTime)+' — '+hourLabel(currentEvent.endTime)+(currentEvent.endDate!==currentEvent.startDate?' del día siguiente':'');
  }
  function setConfigTab(tab){
    configTab=tab;
    root.querySelectorAll('[data-config-tab]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.configTab===tab)));
    root.querySelectorAll('[data-config-pane]').forEach(pane=>{pane.hidden=pane.dataset.configPane!==tab;});
    const bottom=root.querySelector('.oc-contract-actions');if(bottom)bottom.hidden=!['datos','menu','mobiliario'].includes(tab);
    if(tab==='resumen')renderContractSummary();
  }
  root.querySelectorAll('[data-config-tab]').forEach(b=>b.addEventListener('click',()=>setConfigTab(b.dataset.configTab)));
  function openEvent(state,event){
    eventAutosave?.cancel();
    currentEventState=state;currentEvent=event;event.details=event.details||{};event.payments=event.payments||[];event.totalCents=event.totalCents||0;
    const d=event.details;
    const duration=event.durationHours||5;
    const content=root.querySelector('#oc-event-config-content');
    content.innerHTML='<form id="oc-contract" novalidate>'+ 
      '<div data-config-pane="datos"><div class="oc-config-grid">'+
        inputField('Título del evento','titulo','text',event.name.replace(/\s*· ejemplo$/,''),'maxlength="120" required')+
        inputField('Tipo de evento','tipoEvento','text',event.type,'maxlength="80" required')+inputField('Nombre del contratante','contratante','text',d.contratante,'maxlength="120"')+
        inputField('Domicilio del contratante','domicilioCliente','text',d.domicilioCliente)+inputField('Contacto del contratante','contactoCliente','text',d.contactoCliente)+inputField('Prestador: nombre o razón social','proveedor','text',d.proveedor)+inputField('Domicilio del prestador','domicilioProveedor','text',d.domicilioProveedor)+inputField('Contacto para aclaraciones','contactoProveedor','text',d.contactoProveedor)+inputField('Domicilio del salón','domicilioSalon','text',d.domicilioSalon)+inputField('Condiciones adicionales acordadas','condiciones','text',d.condiciones,'maxlength="1500"')+inputField('Fecha del evento','fecha','date',event.startDate,'required')+
        inputField('Número de personas','personas','number',d.personas,'min="1" max="10000" step="1" required')+
        inputField('Precio por persona (MXN)','precioPersona','number',d.precioPersona,'min="0" step="0.01" required')+
        inputField('Total acordado del evento · automático','totalCalculado','number',(event.totalCents/100).toFixed(2),'readonly id="oc-config-total"')+
        inputField('Hora de inicio','inicio','time',event.startTime,'max="'+(27-duration)+':00" required')+
        inputField('Hora de fin · automática','fin','time',event.endTime,'readonly')+
        '<label>Equipo del evento<select name="staffingMode"'+(event.completed?' disabled':'')+'>'+
          [['automatic','Automático'],['custom','Personalizado'],['none','Sin personal']].map(([value,label])=>
            '<option value="'+value+'"'+((d.staffingMode||'automatic')===value?' selected':'')+'>'+label+'</option>').join('')+
        '</select></label>'+
      '</div><p class="oc-config-help" id="oc-live-price" role="status"></p><p class="oc-config-help" id="oc-config-schedule" aria-live="polite"></p></div>'+
      '<div data-config-pane="menu" hidden><div class="oc-config-grid">'+
        selectField('Carne','carne',menuOptions.carne,d.carne)+selectField('Greiby / salsa','salsa',menuOptions.salsa,d.salsa)+
        selectField('Espagueti','espagueti',menuOptions.espagueti,d.espagueti)+selectField('Guarnición','guarnicion',menuOptions.guarnicion,d.guarnicion)+
      '</div><div class="oc-config-note oc-config-help">Los pollos con costo extra suman $15.00 por persona. La guarnición extra suma $10.00 por persona. Se incluyen automáticamente en el total.</div>'+
      '<div class="oc-config-note oc-config-help">Se puede combinar carne y greiby a partir de 200 personas. Si la combinación incluye pollo con costo extra, el suplemento de $15.00 por persona se aplica una sola vez.</div>'+
      '<div class="oc-config-note"><label class="oc-nextday"><input name="combinar" type="checkbox"'+(d.combinar?' checked':'')+'>Combinar dos carnes y dos salsas</label></div>'+
      '<div class="oc-config-grid" id="oc-combination" hidden>'+selectField('Segunda carne','carne2',menuOptions.carne,d.carne2)+selectField('Segunda salsa','salsa2',menuOptions.salsa,d.salsa2)+'</div>'+
      '<div class="oc-config-note"><label class="oc-nextday"><input name="extraGuarnicion" type="checkbox"'+(d.extraGuarnicion?' checked':'')+'>Guarnición extra · $10.00 por persona</label></div>'+
      '<div class="oc-config-grid" id="oc-extra-garnish" hidden>'+selectField('Guarnición adicional','guarnicion2',menuOptions.guarnicion,d.guarnicion2)+'</div>'+
      '<div class="oc-config-grid" style="margin-top:16px"><label class="oc-wide-field">Otros<input name="otros" type="text" maxlength="300" value="'+safe(d.otros||'')+'"></label></div></div>'+
      '<div data-config-pane="mobiliario" hidden><div class="oc-config-grid">'+
        selectField('Mesa','mesa',menuOptions.mesa,d.mesa)+selectField('Silla','silla',menuOptions.silla,d.silla)+
        inputField('Color del mantel','mantel','text',d.mantel,'maxlength="80"')+selectField('Cubre mantel','cubremantel',menuOptions.cubremantel,d.cubremantel)+
        inputField('Color de caminos','caminos','text',d.caminos,'maxlength="80"')+selectField('Cubre silla','cubresilla',menuOptions.cubresilla,d.cubresilla)+
        inputField('Banda de silla','banda','text',d.banda,'maxlength="80"')+inputField('Servilletas','servilletas','text',d.servilletas,'maxlength="80"')+
        selectField('Plato base','plato',menuOptions.plato,d.plato)+selectField('Centro de mesa','centro',menuOptions.centro,d.centro)+
        '<label class="oc-wide-field">Sugerencias<textarea name="sugerencias" maxlength="1500">'+safe(d.sugerencias||'')+'</textarea></label></div></div>'+
      '<div class="oc-config-bottom oc-contract-actions"><p class="oc-config-message" id="oc-contract-status" role="status">Los cambios se guardan al salir de los campos de edición.</p></div></form>'+
      '<div data-config-pane="cobros" hidden><div class="oc-config-grid">'+inputField('Total acordado del evento (MXN)','total','number',(event.totalCents/100).toFixed(2),'readonly id="oc-event-total"')+'</div><div id="oc-price-breakdown" class="oc-config-help" aria-live="polite"></div>'+
      '<div class="oc-payment-summary"><div><span>Total</span><strong id="oc-total-value"></strong></div><div><span>Pagado</span><strong id="oc-paid-value"></strong></div><div><span>Saldo pendiente</span><strong id="oc-balance-value"></strong></div></div>'+
      '<p class="oc-payment-caption" id="oc-deposit-value"></p><h3 class="oc-payment-heading">Registrar pago</h3>'+
      '<form id="oc-event-payment"><div class="oc-config-grid">'+inputField('Fecha de pago','fechaPago','date',bridge.today,'required max="'+bridge.today+'"')+
        selectField('Concepto','concepto',['Apartado','Abono','Liquidación'],event.payments.length?'Abono':'Apartado')+
        inputField('Importe (MXN)','importe','number','','min="0.01" step="0.01" required')+selectField('Método','metodo',['Efectivo','Transferencia','Tarjeta'],'Efectivo')+
        inputField('Referencia o nota (opcional)','nota','text','','maxlength="200"')+'</div><div class="oc-config-bottom"><button type="submit" class="oc-primary oc-small-primary cursor-interaction">Guardar cobro</button><p class="oc-config-message" id="oc-payment-status" role="status"></p></div></form>'+
      '<h3 class="oc-payment-heading">Historial de pagos</h3><ul class="oc-payment-list" id="oc-payment-history"></ul></div>'+
      '<div data-config-pane="resumen" hidden><div id="oc-contract-summary"></div></div>';
    const form=root.querySelector('#oc-contract');
    const get=name=>form.elements.namedItem(name);
    let pricingValid=false;
    function pricingData(){
      const data=Object.fromEntries(new FormData(form).entries());
      data.combinar=get('combinar').checked&&!get('combinar').disabled;
      data.extraGuarnicion=get('extraGuarnicion').checked;
      return data;
    }
    function syncPricing(){
      pricingValid=false;
      const live=root.querySelector('#oc-live-price');const breakdown=root.querySelector('#oc-price-breakdown');
      const totalField=root.querySelector('#oc-event-total');const configTotal=root.querySelector('#oc-config-total');
      try{
        const data=pricingData();const price=pricingFor(data);
        totalField.value=(price.total/100).toFixed(2);configTotal.value=totalField.value;
        let html='<div>'+price.count+' personas × '+currency(price.unit)+' = '+currency(price.base)+'</div>';
        price.extras.forEach(extra=>{html+='<div>'+safe(extra.name)+': '+price.count+' × '+currency(extra.unit)+' = '+currency(extra.unit*price.count)+'</div>';});
        if(!price.extras.length)html+='<div>Sin extras seleccionados.</div>';
        html+='<div><strong>Total calculado: '+currency(price.total)+'</strong></div>';
        breakdown.innerHTML=html;
        if(price.total<paidTotal(event))throw new Error('El nuevo total es menor que lo pagado. Ajusta el número de personas, el precio o los extras antes de guardar.');
        pricingValid=true;live.classList.remove('oc-price-error');
        live.textContent='Base: '+currency(price.base)+' · Extras: '+currency(price.extra)+' · Total: '+currency(price.total);
        root.querySelector('#oc-event-payment button[type=submit]').disabled=price.total===paidTotal(event);
      }catch(error){
        live.textContent=error.message;live.classList.add('oc-price-error');
        root.querySelector('#oc-event-payment button[type=submit]').disabled=true;
        totalField.value='';configTotal.value='';breakdown.textContent=error.message;
      }
      renderPayments();
    }
    function editedSchedule(date,time){
      if(!/^\d{4}-\d{2}-\d{2}$/.test(date||''))throw new Error('Selecciona la fecha del evento.');
      const [y,m,d]=date.split('-').map(Number);
      if(y<1900||y>9999||isoDate(y,m-1,d)!==date)throw new Error('La fecha no es válida.');
      const schedule=eventSchedule(time,duration);
      const endDate=schedule.nextDay?nextDay(date):date;
      const conflict=state.events.find(e=>e.id!==event.id&&spacingConflict(e,date+'T'+time,endDate+'T'+schedule.endTime));
      return {...schedule,endDate,conflict};
    }
    function scheduleConflictMessage(event){
      return 'Deja al menos 6 horas para limpieza y montaje. El horario se cruza con '+event.name+
        ' ('+dateLabel(event.startDate)+' a las '+hourLabel(event.startTime)+').';
    }
    function syncContractTimes(){
      const note=root.querySelector('#oc-config-schedule');
      try{
        const schedule=editedSchedule(get('fecha').value,get('inicio').value);
        get('fin').value=schedule.endTime;
        note.textContent=schedule.conflict?scheduleConflictMessage(schedule.conflict):
          'Fin automático: '+hourLabel(schedule.endTime)+(schedule.nextDay?' del día siguiente':'')+' · Duración: '+duration+' horas.';
        note.style.color=schedule.conflict?'#a13e30':'';
      }catch(error){
        get('fin').value='';note.textContent=error.message;note.style.color='#a13e30';
      }
    }
    ['inicio','fecha'].forEach(name=>['input','change'].forEach(type=>get(name).addEventListener(type,syncContractTimes)));
    syncContractTimes();
    function menuConditions(){
      const enough=Number(get('personas').value)>=200;
      get('combinar').disabled=!enough;
      if(!enough)get('combinar').checked=false;
      root.querySelector('#oc-combination').hidden=!get('combinar').checked;
      root.querySelector('#oc-extra-garnish').hidden=!get('extraGuarnicion').checked;
      syncPricing();
    }
    ['personas','combinar','extraGuarnicion'].forEach(name=>get(name).addEventListener('change',menuConditions));
    get('personas').addEventListener('input',menuConditions);
    get('precioPersona').addEventListener('input',syncPricing);
    ['precioPersona','carne','carne2','guarnicion','guarnicion2','salsa','salsa2'].forEach(name=>get(name).addEventListener('change',syncPricing));
    menuConditions();
    const saveStatus=root.querySelector('#oc-contract-status');
    let saveTimer,dirty=false,blocked=false;
    function showSaveStatus(message,error=false){
      saveStatus.textContent=message;saveStatus.classList.toggle('is-error',error);
    }
    function cancelAutosave(){clearTimeout(saveTimer);}
    function saveDraft(){
      cancelAutosave();
      if(!dirty||blocked)return false;
      if(bridge.pending){
        saveTimer=setTimeout(saveDraft,250);
        return false;
      }
      try{
        const draft=pricingData();
        if(get('staffingMode').disabled&&event.details.staffingMode)draft.staffingMode=event.details.staffingMode;
        const name=String(draft.titulo||'').trim(),type=String(draft.tipoEvento||'').trim();
        if(!name)throw new Error('Escribe el título del evento.');
        const count=Number(draft.personas);
        if(draft.personas&&(!Number.isInteger(count)||count<1||count>10000))throw new Error('Indica entre 1 y 10,000 invitados.');
        if(draft.precioPersona)toCents(draft.precioPersona);
        const schedule=editedSchedule(draft.fecha,draft.inicio);
        if(schedule.conflict)throw new Error(scheduleConflictMessage(schedule.conflict));
        if(draft.combinar&&(!draft.carne||!draft.carne2||!draft.salsa||!draft.salsa2||count<200))throw new Error('Para combinar platillos, registra al menos 200 personas y elige las dos carnes y salsas.');
        if(draft.extraGuarnicion&&!draft.guarnicion2)throw new Error('Selecciona la guarnición extra.');
        const total=draft.personas&&draft.precioPersona?pricingFor(draft).total:0;
        if(total<paidTotal(event))throw new Error('El total no puede ser menor que lo ya pagado.');
        if(!draft.combinar){draft.carne2='';draft.salsa2='';}
        if(!draft.extraGuarnicion)draft.guarnicion2='';
        dirty=false;
        showSaveStatus('Guardando cambios…');
        command('save_event',{eventId:event.id,event:{name,type,startDate:draft.fecha,startTime:draft.inicio,
          endDate:schedule.endDate,endTime:schedule.endTime,details:draft}});
        return true;
      }catch(error){
        showSaveStatus('Sin guardar: '+error.message,true);
        return false;
      }
    }
    function editingField(element){
      return element?.matches&&form.contains(element)&&element.matches(
        'textarea:not([readonly]):not(:disabled), input:not([type=checkbox]):not([type=radio]):not([readonly]):not(:disabled)'
      );
    }
    function queueAutosave(){
      cancelAutosave();
      if(!dirty||blocked)return;
      saveTimer=setTimeout(()=>{
        if(!editingField(form.getRootNode().activeElement))saveDraft();
      },300);
    }
    function trackEdit(){
      dirty=true;
      showSaveStatus('Cambios pendientes…');
      queueAutosave();
    }
    eventAutosave={
      cancel:cancelAutosave,flush:saveDraft,
      permitAction(){
        if(dirty&&!saveDraft())return false;
        if(bridge.pending){status('Espera a que termine de guardarse la ficha.');return false;}
        return !blocked;
      },
      settle(reply){
        blocked=!reply.ok&&!!reply.conflict;
        showSaveStatus(reply.ok?'Cambios guardados.':'Sin guardar: '+reply.message,!reply.ok);
      },
    };
    form.addEventListener('input',trackEdit);
    form.addEventListener('change',trackEdit);
    form.addEventListener('focusout',evt=>{
      if(editingField(evt.target)&&!editingField(evt.relatedTarget))queueAutosave();
    });
    form.addEventListener('submit',evt=>{evt.preventDefault();saveDraft();});
    root.querySelector('#oc-event-payment').addEventListener('submit',evt=>{
      evt.preventDefault();if(!eventAutosave.permitAction())return;const paymentForm=evt.currentTarget;const status=root.querySelector('#oc-payment-status');
      try{
        const data=Object.fromEntries(new FormData(paymentForm).entries());
        const price=pricingFor(pricingData());
        if(!pricingValid||price.total<paidTotal(event))throw new Error('Revisa el cálculo del evento antes de registrar un pago.');
        const total=price.total;const amount=toCents(data.importe);const paid=paidTotal(event);const balance=total-paid;
        if(total<=0)throw new Error('Primero indica el total acordado del evento.');
        if(amount<=0||amount>balance)throw new Error('El importe debe ser mayor a cero y no superar el saldo.');
        if(!['Apartado','Abono','Liquidación'].includes(data.concepto)||!['Efectivo','Transferencia','Tarjeta'].includes(data.metodo))throw new Error('Selecciona concepto y método de pago.');
        if(data.concepto==='Apartado'&&event.payments.some(p=>p.concept==='Apartado'))throw new Error('El apartado ya se registró. Usa Abono para los siguientes pagos.');
        if(data.concepto==='Liquidación'&&amount!==balance)throw new Error('La liquidación debe cubrir exactamente el saldo pendiente.');
        if(!data.fechaPago||data.fechaPago>bridge.today)throw new Error('Selecciona una fecha de pago válida, sin fechas futuras.');
        event.totalCents=total;event.payments.push({id:nextKey(),date:data.fechaPago,concept:data.concepto,amount,method:data.metodo,note:data.nota.trim()});
        paymentForm.elements.importe.value='';paymentForm.elements.concepto.value='Abono';paymentForm.elements.nota.value='';
        status.classList.remove('is-error');status.textContent='Pago enviado para guardar.';syncPricing();commit('Registrar cobro de cliente');
      }catch(error){status.classList.add('is-error');status.textContent=error.message;}
    });
    titleHeader();renderPayments();mountStaff();mountDelete();setConfigTab('datos');openPage('configurar');
  }
  function renderPayments(){
    const event=currentEvent;const paid=paidTotal(event);
    let price=null;try{price=pricingFor(Object.fromEntries(new FormData(root.querySelector('#oc-contract')).entries()));}catch{}
    const total=price?price.total:0;const balance=total-paid;
    root.querySelector('#oc-total-value').textContent=price?currency(total):'Por definir';
    root.querySelector('#oc-paid-value').textContent=currency(paid);
    root.querySelector('#oc-balance-value').textContent=price?currency(balance):'—';
    const deposit=event.payments.filter(p=>p.concept==='Apartado').reduce((s,p)=>s+p.amount,0);
    root.querySelector('#oc-deposit-value').textContent='Apartado: '+currency(deposit)+' · '+(total===0?'Total por definir':balance===0?'Liquidado':paid===0?'Pendiente':'Pago parcial');
    const list=root.querySelector('#oc-payment-history');list.innerHTML='';
    if(!event.payments.length){const empty=document.createElement('li');empty.className='oc-config-help';empty.textContent='Aún no hay pagos registrados.';list.append(empty);}
    event.payments.forEach(p=>{
      const li=document.createElement('li');li.className='oc-payment-row';
      li.innerHTML='<div><strong>'+safe(p.concept)+'</strong><span>'+safe(dateLabel(p.date))+' · '+safe(p.method)+'</span>'+(p.note?'<br><span>'+safe(p.note)+'</span>':'')+'</div><span class="oc-payment-money">'+currency(p.amount)+'</span>';
      list.append(li);
    });
  }
  function renderContractSummary(){
    if(!currentEvent)return;
    const form=root.querySelector('#oc-contract');const d=Object.fromEntries(new FormData(form).entries());
    function line(label,value){return '<div class="oc-summary-line"><dt>'+safe(label)+'</dt><dd>'+safe(value||'Por definir')+'</dd></div>';}
    let unitText='';try{if(String(d.precioPersona??'')!=='')unitText=currency(toCents(d.precioPersona));}catch{}
    let html='<h3 class="oc-summary-heading">Ficha del evento</h3><dl class="oc-contract-summary">'+line('Evento',d.titulo)+line('Salón',currentEventState.name)+line('Contratante',d.contratante)+line('Fecha',d.fecha?dateLabel(d.fecha):'')+line('Personas',d.personas)+line('Precio por persona',unitText)+line('Horario',d.inicio&&d.fin?hourLabel(d.inicio)+' — '+hourLabel(d.fin):'')+'</dl>';
    html+='<h3 class="oc-summary-heading">Menú</h3><dl class="oc-contract-summary">'+line('Carne',[d.carne,d.combinar?d.carne2:''].filter(Boolean).join(' / '))+line('Greiby / salsa',[d.salsa,d.combinar?d.salsa2:''].filter(Boolean).join(' / '))+line('Espagueti',d.espagueti)+line('Guarnición',d.guarnicion)+(d.extraGuarnicion?line('Guarnición extra',d.guarnicion2+' · $10.00 por persona'):'')+line('Otros',d.otros)+'</dl>';
    html+='<h3 class="oc-summary-heading">Mobiliario</h3><dl class="oc-contract-summary">';
    [['Mesa','mesa'],['Silla','silla'],['Mantel','mantel'],['Cubre mantel','cubremantel'],['Caminos','caminos'],['Cubre silla','cubresilla'],['Banda de silla','banda'],['Servilletas','servilletas'],['Plato base','plato'],['Centro de mesa','centro'],['Sugerencias','sugerencias']].forEach(([label,key])=>html+=line(label,d[key]));
    let summaryPrice=null;try{summaryPrice=pricingFor(d);}catch{}
    html+='</dl><h3 class="oc-summary-heading">Pagos del evento</h3><dl class="oc-contract-summary">'+line('Costo base',summaryPrice?currency(summaryPrice.base):'')+line('Extras',summaryPrice?currency(summaryPrice.extra):'')+line('Total',summaryPrice?currency(summaryPrice.total):'')+line('Pagado',currency(paidTotal(currentEvent)))+line('Saldo',summaryPrice?currency(summaryPrice.total-paidTotal(currentEvent)):'')+'</dl>';
    root.querySelector('#oc-contract-summary').innerHTML=html;
  }

  const personnel=[];
  const personnelRoles=['Mesero','Maestro de ceremonias','DJ','Cocina','Baños','Poli','Puerta','Barra','Garrotero'];
  const roleLabels=data.roleLabels||{'Baños':'Limpieza / Baños (L)','Barra':'Barra (B)','Puerta':'Puerta (P)','Poli':'Vigilante / Poli (V)','DJ':'Sonido / DJ (S)'};
  function roleLabel(role){return roleLabels[role]||role;}
  function staffCall(event){const [y,m,d]=event.startDate.split('-').map(Number);const [h,mi]=event.startTime.split(':').map(Number);const call=new Date(Date.UTC(y,m-1,d,h,mi-90));return {date:call.toISOString().slice(0,10),time:call.toISOString().slice(11,16)};}
  function staffNotice(event){const call=staffCall(event);return 'Citación: '+dateLabel(call.date)+' · '+hourLabel(call.time)+' · '+states[event.casinoId-1].name+(event.assignedRole?' · '+roleLabel(event.assignedRole):'')+(call.date!==event.startDate?' (evento '+dateLabel(event.startDate)+')':'');}
  const personnelForm=root.querySelector('#oc-personnel-form'),personnelArea=root.querySelector('#oc-personnel-form-area'),addPersonnel=root.querySelector('#oc-add-personnel'),personnelError=root.querySelector('#oc-personnel-error');
  let editingPerson=null;
  personnelRoles.forEach(role=>{const option=document.createElement('option');option.value=role;option.textContent=roleLabel(role);personnelForm.elements.namedItem('rol').append(option);});
  const extraRoles=root.querySelector('#oc-person-extra-roles');personnelRoles.forEach(role=>{const label=document.createElement('label');label.className='oc-extra-role';const input=document.createElement('input');input.type='checkbox';input.name='rolesExtra';input.value=role;label.append(input,document.createTextNode(roleLabel(role)));extraRoles.append(label);});
  states.forEach(state=>{const option=document.createElement('option');option.value=state.name;option.textContent=state.name;personnelForm.elements.namedItem('casino').append(option);});
  function togglePersonnelForm(show){personnelArea.hidden=!show;addPersonnel.setAttribute('aria-expanded',String(show));personnelError.hidden=true;if(show){root.querySelector('#oc-personnel-status').textContent='';root.querySelector('#oc-person-name').focus();}else{editingPerson=null;personnelForm.reset();addPersonnel.focus();}}
  addPersonnel.addEventListener('click',()=>{editingPerson=null;personnelForm.reset();personnelArea.querySelector('h3').textContent='Agregar personal';togglePersonnelForm(personnelArea.hidden);});
  root.querySelector('#oc-cancel-personnel').addEventListener('click',()=>togglePersonnelForm(false));
  function renderPersonnel(){
    const rows=root.querySelector('#oc-personnel-rows');rows.replaceChildren();const active=personnel.filter(p=>p.active!==false);
    [...active].sort((a,b)=>a.name.localeCompare(b.name,'es')).forEach(person=>{
      const tr=document.createElement('tr');tr.dataset.personId=person.id;
      [[person.name,'Nombre'],[(person.roles||[person.role]).map(roleLabel).join(', '),'Roles'],[person.casino,'Casino habitual']].forEach(([text,label])=>{const td=document.createElement('td');td.textContent=text;td.dataset.label=label;tr.append(td);});
      const actions=document.createElement('td');actions.dataset.label='Acciones';
      const edit=document.createElement('button');edit.type='button';edit.className='oc-text-button';edit.textContent='Editar';edit.dataset.action='edit';edit.addEventListener('click',()=>{editingPerson=person.id;personnelArea.querySelector('h3').textContent='Editar personal';personnelForm.elements.nombre.value=person.name;personnelForm.elements.rol.value=person.role;personnelForm.elements.casino.value=person.casino;extraRoles.querySelectorAll('input').forEach(input=>{input.checked=input.value!==person.role&&(person.roles||[person.role]).includes(input.value);});togglePersonnelForm(true);});
      const remove=document.createElement('button');remove.type='button';remove.className='oc-text-button';remove.textContent='Eliminar';remove.dataset.action='delete';remove.addEventListener('click',()=>{
        const linked=assignments.filter(a=>String(a.personId)===String(person.id));
        if(!window.confirm('¿Eliminar a '+person.name+' del personal activo? Se conservarán sus turnos y pagos anteriores. Las asignaciones futuras pendientes se liberarán.'))return;
        // Retain worked history; release future unpaid turns so weekly preparation can replace them.
        for(let i=assignments.length-1;i>=0;i--){const a=assignments[i],event=eventById(a.eventId);if(String(a.personId)===String(person.id)&&!event.completed&&event.startDate>=bridge.today&&!staffPayments.some(p=>String(p.assignmentId)===String(a.id)))assignments.splice(i,1);}
        const hasHistory=assignments.some(a=>String(a.personId)===String(person.id));
        if(hasHistory)person.active=false;else personnel.splice(personnel.indexOf(person),1);
        togglePersonnelForm(false);commit('Eliminar personal');
      });
      actions.append(edit,document.createTextNode(' · '),remove);tr.append(actions);rows.append(tr);
    });
    root.querySelector('#oc-personnel-count').textContent=active.length+(active.length===1?' persona':' personas');root.querySelector('#oc-personnel-empty').hidden=active.length>0;root.querySelector('#oc-personnel-table').hidden=active.length===0;
  }
  personnelForm.addEventListener('submit',event=>{event.preventDefault();const data=new FormData(personnelForm);const name=String(data.get('nombre')||'').trim().replace(/\s+/g,' '),role=String(data.get('rol')||''),casino=String(data.get('casino')||'');let error='';
    if(!name||name.length>100)error='Escribe un nombre de hasta 100 caracteres.';else if(!personnelRoles.includes(role)||!states.some(s=>s.name===casino))error='Selecciona un rol y casino válidos.';else if(personnel.some(p=>p.active!==false&&p.id!==editingPerson&&p.name.toLocaleLowerCase('es')===name.toLocaleLowerCase('es')&&p.role===role&&p.casino===casino))error='Esta persona ya está registrada.';
    if(error){personnelError.textContent=error;personnelError.hidden=false;return;}
    if(editingPerson){const person=personnel.find(p=>p.id===editingPerson);Object.assign(person,{name,role,roles:[...new Set([role,...data.getAll('rolesExtra')])],casino});}else personnel.push({id:nextKey(),name,role,roles:[...new Set([role,...data.getAll('rolesExtra')])],casino,active:true});
    renderPersonnel();togglePersonnelForm(false);commit('Guardar personal');
  });
  renderPersonnel();
  function eventById(id){return states.flatMap(s=>s.events).find(e=>String(e.id)===String(id));}
  function staffPaid(id,cutoff=bridge.today){return staffPayments.filter(p=>String(p.assignmentId)===String(id)&&p.date<=cutoff).reduce((sum,p)=>sum+p.amount,0);}
  function weekDates(reference=bridge.today){const [y,m,d]=reference.split('-').map(Number);const day=new Date(y,m-1,d,12);const monday=d-(day.getDay()+6)%7;return {start:isoDate(y,m-1,monday),next:isoDate(y,m-1,monday+7),end:isoDate(y,m-1,monday+14)};}
  function shiftEnvelopeDate(day,offset){
    const [year,month,date]=day.split('-').map(Number);
    return isoDate(year,month-1,date+offset);
  }
  function envelopePeriod(){
    // El servidor envía la hora de Ciudad de México.
    const time=Date.parse(bridge.data.now+'Z')+performance.now()-bridge.receivedAt;
    const today=Number.isFinite(time)?new Date(time).toISOString().slice(0,10):bridge.today;
    const dates=new Map();
    states.flatMap(state=>state.events).forEach(event=>{
      const end=dates.get(event.startDate)||event.startDate;
      dates.set(event.startDate,event.endDate>end?event.endDate:end);
    });
    const blocks=[];
    for(const [day,through] of [...dates].sort(([a],[b])=>a.localeCompare(b))){
      const last=blocks.at(-1),end=shiftEnvelopeDate(day,1);
      if(last?.end===day){
        last.end=end;
        if(through>last.through)last.through=through;
      }else blocks.push({start:day,end,through});
    }
    const index=blocks.findIndex(block=>block.through>=today);
    if(index<0)return null;
    const block=blocks[index],following=blocks[index+1];
    const rollover=shiftEnvelopeDate(block.through,1);
    return {...block,next:following?.start||block.end,nextEnd:following?.end||block.end,
      rolloverDelay:Date.parse(rollover+'T00:00:00Z')-time};
  }
  function preparedBlockKey(period){
    if(envelopesPreparedBlock)return envelopesPreparedBlock===period.start?period.start:null;
    const week=weekDates(period.start);
    if(period.end>week.next)return null;
    const prepared=envelopesPreparedWeek?envelopesPreparedWeek===week.start:
      preparedEnvelopes?.some(row=>row.week===week.start);
    return prepared?week.start:null;
  }
  function spacingConflict(e,start,end){
    const gap=6*3600000;
    const wallTime=value=>Date.parse(value+'Z');
    return wallTime(start)<wallTime(e.endDate+'T'+e.endTime)+gap&&
      wallTime(end)+gap>wallTime(e.startDate+'T'+e.startTime);
  }
  function renderStaff(){
    const done=root.querySelector('#oc-mark-completed');if(!done||!currentEvent)return;
    done.disabled=currentEvent.completed||(currentEvent.endDate+'T'+currentEvent.endTime)>(bridge.data.now||bridge.today+'T00:00');
    done.textContent=currentEvent.completed?'Evento realizado':'Confirmar evento realizado';
    root.querySelector('#oc-change-event-staff').hidden=currentEvent.completed||currentEvent.details?.staffingMode==='none';
  }
  function mountStaff(){
    const pane=root.querySelector('[data-config-pane=datos]');
    const box=document.createElement('div');box.className='oc-config-note';
    box.innerHTML='<button type="button" id="oc-download-contract" class="oc-primary oc-small-primary">Descargar contrato PDF</button> <a id="oc-ready-contract" hidden class="oc-text-button">Descargar contrato preparado</a><p class="oc-config-help">El PDF usa la ficha guardada, el menú, mobiliario, total y apartado registrados. Los cambios válidos de la ficha se guardan automáticamente. Incluye condiciones para revisar y completar antes de firmar.</p><button type="button" id="oc-change-event-staff" class="oc-text-button">Cambiar personal</button> <button type="button" id="oc-mark-completed" class="oc-text-button">Confirmar evento realizado</button><p class="oc-config-help">Marca el evento como realizado al terminar. Se pagan automáticamente los turnos del equipo asignado.</p>';
    const staffingInfo=document.createElement('p');staffingInfo.id='oc-required-staff';staffingInfo.className='oc-config-help';const guestsField=root.querySelector('#oc-contract').elements.personas;
    function updateStaffingInfo(){
      const form=root.querySelector('#oc-contract');
      const mode=form.elements.staffingMode.value;
      if(mode!=='automatic'){
        staffingInfo.textContent=mode==='none'?'Este evento se conserva en la agenda sin generar turnos ni sobres.':
          'Abre Personal por evento para indicar las cantidades de este evento.';
        return;
      }
      const day=form.elements.fecha.value,time=form.elements.inicio.value,end=form.elements.fin.value;
      const preview=day&&time&&end?{...currentEvent,startDate:day,startTime:time,
        endDate:end<time?nextDay(day):day,endTime:end}:currentEvent;
      const req=requiredStaff({...preview,details:{personas:guestsField.value}});
      const kitchen=req.Cocina+' en Cocina'+(req.Cocina===1?' por coincidir tres o más eventos':'');
      staffingInfo.textContent=Number(guestsField.value)>0?
        'Equipo obligatorio: '+kitchen+' · '+req.Barra+' Barra · '+req.Garrotero+' Garrotero(s)'+(req.DJ?' · 1 DJ':'')+' · 1 Maestro de ceremonias · '+req.Mesero+
        ' meseros para '+req.tables+' mesas de hasta 10 personas. Máximo 3 mesas por mesero.':
        'Captura el número de personas para calcular meseros y garroteros. Para este horario se requieren '+kitchen+'.';
    }
    const timingForm=root.querySelector('#oc-contract');
    ['personas','fecha','inicio','staffingMode'].forEach(name=>['input','change'].forEach(type=>timingForm.elements[name].addEventListener(type,updateStaffingInfo)));
    updateStaffingInfo();pane.append(staffingInfo);
    pane.append(box);box.querySelector('#oc-download-contract').addEventListener('click',()=>{if(eventAutosave.permitAction())command('contract',{eventId:currentEvent.id});});
    box.querySelector('#oc-change-event-staff').addEventListener('click',()=>{
      const id=String(currentEvent.id);
      openPage('personal');
      replacementPanel.open=true;
      replacementEvent.value=id;
      refreshReplacementPeople();
      replacementEvent.focus();
    });
    box.querySelector('#oc-mark-completed').addEventListener('click',()=>{
      if(eventAutosave.permitAction()){currentEvent.completed=true;commit('Confirmar evento realizado');}
    });renderStaff();
  }
  const replacementPanel=root.querySelector('#oc-replacement');
  const replacementForm=root.querySelector('#oc-replacement-form');
  const replacementEvent=replacementForm.elements.evento;
  const replacementOutgoing=replacementForm.elements.saliente;
  const replacementIncoming=replacementForm.elements.reemplazo;
  const replacementNotice=root.querySelector('#oc-replacement-notice');
  const replacementStatus=root.querySelector('#oc-replacement-status');
  const replacementButton=replacementForm.querySelector('button[type="submit"]');
  const replacementMessage=replacementNotice.querySelector('textarea');

  function setReplacementOptions(select,placeholder,options){
    const previous=select.value;
    select.replaceChildren(new Option(placeholder,''));
    options.forEach(([id,label])=>select.add(new Option(label,id)));
    if(options.some(([id])=>String(id)===previous))select.value=previous;
    select.disabled=!options.length;
  }
  function replacementAvailable(person,event){
    const call=staffCall(event);
    const start=call.date+'T'+call.time,end=event.endDate+'T'+event.endTime;
    return !assignments.some(a=>{
      if(String(a.personId)!==String(person.id))return false;
      const other=eventById(a.eventId),otherCall=staffCall(other);
      return event.startDate===other.startDate||
        (start<other.endDate+'T'+other.endTime&&otherCall.date+'T'+otherCall.time<end);
    });
  }
  function currentReplacement(){
    return {
      event:eventById(replacementEvent.value),
      shift:assignments.find(a=>String(a.id)===replacementOutgoing.value),
      person:personnel.find(p=>String(p.id)===replacementIncoming.value),
    };
  }
  function renderReplacementNotice(message){
    replacementMessage.value=message;
    replacementNotice.hidden=!message;
    if(message)root.querySelector('#oc-whatsapp-replacement').href='https://wa.me/?text='+encodeURIComponent(message);
  }
  function previewReplacement(){
    const {event,shift,person}=currentReplacement();
    replacementButton.disabled=!event||!shift||!person;
    if(replacementButton.disabled){renderReplacementNotice('');return;}
    const notice=staffNotice({...event,assignedRole:shift.role});
    renderReplacementNotice('Hola, '+person.name+'. ¿Puedes cubrir este turno? '+event.name+' · '+notice+
      ' · Fin: '+hourLabel(event.endTime)+(event.endDate!==event.startDate?' del día siguiente':'')+'. Por favor confirma si puedes asistir.');
  }
  function refreshReplacementCandidates(){
    const {event,shift}=currentReplacement();
    const candidates=event&&shift?personnel.filter(person=>person.active!==false&&
      String(person.id)!==String(shift.personId)&&(person.roles||[person.role]).includes(shift.role)&&replacementAvailable(person,event)):[];
    candidates.sort((a,b)=>a.name.localeCompare(b.name,'es'));
    setReplacementOptions(replacementIncoming,shift&&!candidates.length?'No hay reemplazos libres para este puesto':'Elige un reemplazo',
      candidates.map(p=>[p.id,p.name+' · '+p.casino+(p.role!==shift.role?' · Rol extra':'')]));
    previewReplacement();
  }
  function refreshReplacementPeople(){
    const {event}=currentReplacement();
    const eventShifts=event?assignments.filter(a=>String(a.eventId)===String(event.id)&&!staffPayments.some(p=>String(p.assignmentId)===String(a.id))):[];
    const names=new Map(personnel.map(p=>[String(p.id),p.name]));
    const options=eventShifts.map(a=>[a.id,names.get(String(a.personId))+' · '+roleLabel(a.role)]).sort((a,b)=>a[1].localeCompare(b[1],'es'));
    setReplacementOptions(replacementOutgoing,event&&!options.length?'No hay turnos disponibles para cambiar':'Elige a quien falta',options);
    refreshReplacementCandidates();
  }
  function renderReplacement(){
    const options=states.flatMap(s=>s.events.filter(e=>!e.completed&&e.endDate>=bridge.today).map(e=>
      [e,e.name+' · '+s.name+' · '+dateLabel(e.startDate)+' · '+hourLabel(e.startTime)]))
      .sort((a,b)=>(a[0].startDate+a[0].startTime).localeCompare(b[0].startDate+b[0].startTime));
    setReplacementOptions(replacementEvent,options.length?'Elige un evento':'No hay eventos por realizar',options.map(([e,label])=>[e.id,label]));
    refreshReplacementPeople();
  }
  replacementEvent.addEventListener('change',()=>{replacementStatus.textContent='';refreshReplacementPeople();});
  replacementOutgoing.addEventListener('change',()=>{replacementStatus.textContent='';refreshReplacementCandidates();});
  replacementIncoming.addEventListener('change',()=>{replacementStatus.textContent='';previewReplacement();});
  replacementForm.addEventListener('submit',e=>{
    e.preventDefault();
    const {event,shift,person}=currentReplacement();
    if(!event||!shift||!person)return;
    command('replace_staff',{eventId:event.id,assignmentId:shift.id,personId:person.id});
  });
  root.querySelector('#oc-copy-replacement').addEventListener('click',async()=>{
    try{await navigator.clipboard.writeText(replacementMessage.value);replacementStatus.textContent='Aviso copiado.';}
    catch{replacementMessage.select();replacementStatus.textContent='Seleccioné el aviso para que puedas copiarlo.';}
  });
  function envelopeRows(period){
    if(!period)return [];
    const {start,end,next:nextStart,nextEnd}=period;
    const preparedKey=preparedBlockKey(period);
    const paid=new Map();
    staffPayments.forEach(p=>paid.set(String(p.assignmentId),(paid.get(String(p.assignmentId))||0)+p.amount));
    const dateOrder=(a,b)=>(a.startDate+a.startTime).localeCompare(b.startDate+b.startTime);
    return personnel.map(person=>{
      const jobs=[],future=[],absences=[];
      const saved=preparedEnvelopes?.find(r=>String(r.personId)===String(person.id)&&r.week===preparedKey);
      if(saved){
        assignments.filter(a=>a.replacedPersonIds?.includes(String(person.id))).forEach(a=>{
          const event=eventById(a.eventId);
          if(event.startDate>=start&&event.startDate<end)absences.push(event);
        });
      }
      assignments.filter(a=>String(a.personId)===String(person.id)).forEach(a=>{
        const event=eventById(a.eventId);
        if(event.startDate>=start&&event.startDate<end){
          if(a.attended===false)absences.push(event);
          else jobs.push({assignment:a,event,balance:Math.max(0,a.payCents-(paid.get(String(a.id))||0))});
        }
        if(!event.completed&&event.startDate>=nextStart&&event.startDate<nextEnd)future.push({...event,assignedRole:a.role||person.role});
      });
      future.sort(dateOrder);
      jobs.sort((a,b)=>(a.event.endDate+a.event.endTime).localeCompare(b.event.endDate+b.event.endTime));
      const next=future[0]||null;
      const deliveryEvent=jobs.at(-1)?.event||absences.sort(dateOrder).at(-1);
      const signature=JSON.stringify([jobs.map(j=>[j.assignment.id,j.assignment.role,j.balance,
        j.event.endDate,j.event.endTime,j.event.casinoId]).sort((a,b)=>a[0]<b[0]?-1:a[0]>b[0]?1:0),
        next?[next.id,next.startDate,next.startTime,next.casinoId,next.assignedRole]:null]);
      return {person,week:start,amount:jobs.reduce((s,j)=>s+j.balance,0),jobs,future,next,
        absent:absences.length>0,changed:!!saved&&saved.signature!==signature,
        ready:jobs.length>0&&jobs.every(j=>j.event.completed),delivery:deliveryEvent?.endDate,deliveryEvent,deliveryCasinoId:deliveryEvent?.casinoId};
    });
  }
  function requiredStaff(event){
    const people=Number(event.details?.personas)||0,tables=Math.ceil(people/10);
    const start=e=>e.startDate+'T'+e.startTime,end=e=>e.endDate+'T'+e.endTime;
    const earlier=start(event),later=end(event);
    const overlap=states.flatMap(state=>state.events).filter(other=>
      other.id!==event.id&&other.details?.staffingMode!=='none'&&start(other)<later&&earlier<end(other));
    const starts=[earlier,...overlap.map(start).filter(time=>time>earlier)];
    const shared=starts.some(time=>overlap.filter(e=>start(e)<=time&&time<end(e)).length>=2);
    return {tables,Mesero:people?Math.max(1,Math.floor(people/20),Math.ceil(tables/3)):0,
      Baños:0,Barra:[3,4].includes(event.casinoId)?1:2,'Maestro de ceremonias':1,Poli:0,Puerta:0,Cocina:shared?1:2,DJ:[3,4].includes(event.casinoId)?0:1,Garrotero:Math.max(1,Math.ceil(people/150))};
  }
  function renderWeeklyPlans(){
    const host=root.querySelector('#oc-weekly-plans');
    const opened=new Set([...host.querySelectorAll('details[open]')].map(section=>section.dataset.eventId));
    host.replaceChildren();
    const upcoming=states.flatMap(state=>state.events)
      .filter(event=>event.startDate>=bridge.today&&!event.completed)
      .sort((a,b)=>(a.startDate+a.startTime).localeCompare(b.startDate+b.startTime));
    if(!upcoming.length){host.textContent='No hay eventos pendientes.';return;}
    for(const event of upcoming){
      const details=document.createElement('details');
      details.className='oc-weekly-settings';
      details.dataset.eventId=event.id;
      details.open=opened.has(event.id);
      const title=document.createElement('summary');
      const mode=event.details?.staffingMode||'automatic';
      const modeLabels={automatic:'Automático',custom:'Personalizado',none:'Sin personal'};
      const date=document.createElement('strong');
      date.textContent=dateLabel(event.startDate);
      title.append(date,' · '+[hourLabel(event.startTime),event.name,
        states[event.casinoId-1].name,modeLabels[mode]].join(' · '));
      details.append(title);
      const form=document.createElement('form');
      form.className='oc-booking';
      form.innerHTML='<label>Equipo del evento<select name="mode">'+
        Object.entries(modeLabels).map(([value,label])=>
          '<option value="'+value+'"'+(value===mode?' selected':'')+'>'+label+'</option>').join('')+
        '</select></label><div data-staffing-counts hidden></div>'+
        '<p class="oc-config-help" role="status"></p>'+
        '<button class="oc-primary oc-small-primary" type="submit">Guardar equipo de este evento</button>';
      const counts=form.querySelector('[data-staffing-counts]');
      const hint=form.querySelector('p');
      const required=requiredStaff(event);
      counts.innerHTML=personnelRoles.map((role,index)=>{
        const saved=event.staffing?.find(need=>need.role===role)?.count;
        const suggested=['Baños','Puerta','Poli'].includes(role)?1:required[role]||0;
        const count=mode==='custom'?saved??0:suggested;
        return '<label class="oc-plan-row">'+safe(roleLabel(role))+
          '<input type="number" min="0" max="1000" step="1" name="count'+index+'" value="'+count+'" required></label>';
      }).join('');
      function showMode(){
        const selected=form.elements.mode.value;
        counts.hidden=selected!=='custom';
        counts.querySelectorAll('input').forEach(input=>{input.disabled=counts.hidden;});
        hint.textContent=selected==='custom'?'Usa 0 para los puestos que el evento no necesita.':
          selected==='none'?'Este evento queda fuera de la asignación de personal y sobres.':
          'Se aplicarán las reglas automáticas del salón al preparar sobres.';
      }
      form.elements.mode.addEventListener('change',showMode);
      form.addEventListener('submit',e=>{
        e.preventDefault();
        const selected=form.elements.mode.value;
        const quantities=selected==='custom'?Object.fromEntries(personnelRoles.map((role,index)=>
          [role,form.elements['count'+index].valueAsNumber])):{};
        command('save_staffing_plan',{eventId:event.id,mode:selected,quantities});
      });
      showMode();
      details.append(form);host.append(details);
    }
  }
  function renderEnvelopes(){
    const period=envelopePeriod();
    clearTimeout(envelopeRolloverTimer);
    if(Number.isFinite(period?.rolloverDelay)){
      envelopeRolloverTimer=setTimeout(()=>{
        if(root.isConnected&&!root.querySelector('[data-oc-panel=pagos]').hidden)renderEnvelopes();
      },Math.min(Math.max(period.rolloverDelay+50,50),86_400_000));
    }
    const readyFilter=root.querySelector('#oc-ready-only');
    if(displayedEnvelopeBlock!==period?.start){
      readyFilter.checked=false;
      root.querySelector('#oc-prepare-result').textContent='';
      root.querySelector('#oc-ready-pdf').hidden=true;
      displayedEnvelopeBlock=period?.start;
    }
    const lastDay=period?shiftEnvelopeDate(period.end,-1):null;
    root.querySelector('#oc-week-range').textContent=period?'Eventos del bloque: '+dateLabel(period.start)+
      (lastDay===period.start?'':' al '+dateLabel(lastDay))+'.':'';
    const host=root.querySelector('#oc-casino-envelopes');const opened=new Set([...host.querySelectorAll('details[data-envelope-casino][open]')].map(d=>d.dataset.envelopeCasino));const first=!host.children.length;host.replaceChildren();
    const prepared=!!(period&&preparedBlockKey(period));
    const empty=root.querySelector('#oc-envelopes-empty');
    root.querySelector('#oc-prepare-week').disabled=!period;
    root.querySelector('#oc-export-labels').hidden=!prepared;
    root.querySelector('#oc-only-notify-panel').hidden=!prepared;
    root.querySelector('.oc-envelope-controls').querySelector('label').hidden=!prepared;
    root.querySelector('.oc-envelopes-subheading').hidden=!prepared;
    root.querySelector('#oc-envelopes-note').hidden=!prepared;
    root.querySelector('#oc-envelopes-demo').hidden=true;
    if(!prepared){
      empty.hidden=false;
      empty.textContent=period?'Pulsa «Preparar sobres» para empezar este bloque.':'No hay eventos para preparar sobres.';
      return;
    }
    const readyOnly=readyFilter.checked;
    const envelopes=envelopeRows(period).filter(e=>e.deliveryEvent&&(!readyOnly||(e.ready&&e.amount>0)))
      .sort((a,b)=>(a.delivery+a.deliveryEvent.endTime).localeCompare(b.delivery+b.deliveryEvent.endTime)||a.person.name.localeCompare(b.person.name,'es'));
    states.forEach(state=>{
      const group=envelopes.filter(e=>e.deliveryCasinoId===state.id);const subtotal=group.reduce((sum,e)=>sum+e.amount,0);const section=document.createElement('details');section.className='oc-casino-envelopes';section.dataset.envelopeCasino=String(state.id);section.open=opened.has(String(state.id))||(first&&group.length>0);
      const summary=document.createElement('summary');const name=document.createElement('strong');name.textContent=state.name;const count=document.createElement('span');count.textContent=group.length+' '+(group.length===1?'sobre':'sobres')+' · '+currency(subtotal);summary.append(name,count);section.append(summary);
      if(!group.length){const empty=document.createElement('p');empty.className='oc-casino-envelope-empty';empty.textContent='No hay sobres para entregar en este salón.';section.append(empty);}
      else{const table=document.createElement('table');table.className='oc-envelopes-table';table.innerHTML='<caption class="oc-visually-hidden">Sobres para '+safe(state.name)+'</caption><thead><tr><th scope="col">Empleado</th><th scope="col">Próximo turno</th><th scope="col">Entrega al terminar</th><th scope="col">Monto y estado</th></tr></thead>';const body=document.createElement('tbody');body.className='oc-casino-envelope-rows';
        group.forEach(e=>{const tr=document.createElement('tr');tr.dataset.envelopePerson=e.person.id;
          const name=document.createElement('td');name.dataset.label='Empleado';name.textContent=e.person.name;
          const future=document.createElement('td');future.dataset.label='Próximo turno';e.future.slice(0,1).forEach(n=>{const item=document.createElement('div');item.className='oc-envelope-next';const title=document.createElement('span');title.textContent=n.name;const when=document.createElement('span');when.className='oc-envelope-date';when.textContent=staffNotice(n);item.append(title,when);future.append(item);});if(!e.future.length)future.setAttribute('aria-label','Sin próximos eventos; escribir sólo el nombre');
          const events=document.createElement('td');events.dataset.label='Entrega al terminar';events.className='oc-envelope-event-count';
          events.textContent=dateLabel(e.delivery)+' · '+hourLabel(e.deliveryEvent.endTime)+' · '+e.deliveryEvent.name;
          const amount=document.createElement('td');amount.dataset.label='Monto y estado';amount.className='oc-envelope-money';
          const state=document.createElement('div');
          if(e.absent&&!e.jobs.length){state.textContent='Cancelar el sobre · Sin turnos a pagar';}
          else if(e.ready&&!e.amount){state.textContent='Entregado · Sin saldo pendiente';}
          else{
            amount.append(document.createTextNode(currency(e.amount)+' · '+e.jobs.length+' '+(e.jobs.length===1?'turno':'turnos')));
            state.textContent=(e.changed?'Revisa el sobre impreso · ':e.absent?'Revisar: hubo faltas · ':'')+(e.ready?'Listo para entregar':'Previsto · falta cerrar el evento');
            if(e.ready&&e.amount){
              const pay=document.createElement('button');pay.type='button';pay.className='oc-text-button';pay.textContent='Marcar entregado';
              pay.addEventListener('click',()=>{if(window.confirm('¿Confirmas que entregaste '+currency(e.amount)+' a '+e.person.name+'?'))
                command('deliver_envelope',{personId:e.person.id,week:e.week});});amount.append(pay);
            }
          }
          amount.append(state);tr.append(name,future,events,amount);body.append(tr);
        });table.append(body);section.append(table);
      }host.append(section);
    });
    const unsettled=envelopes.filter(e=>e.amount>0);
    root.querySelector('#oc-envelopes-count').textContent=unsettled.length+' sobres pendientes';
    root.querySelector('#oc-envelopes-total').textContent='Total pendiente: '+currency(unsettled.reduce((sum,e)=>sum+e.amount,0));
    empty.hidden=envelopes.length>0;
    empty.textContent=readyOnly?'Todavía no hay sobres listos para entregar.':'No hay sobres para este bloque.';
    root.querySelector('#oc-envelopes-note').textContent='Prepara los sobres antes de los eventos. La entrega es al terminar el último turno de cada persona. Marca el evento como realizado al terminar. Si alguien falta, cambia el personal antes de cerrarlo.';
    renderOnlyNotices(period);
  }
  function onlyNoticeRows(period=envelopePeriod()){
    return envelopeRows(period).filter(e=>!e.jobs.length&&e.future.length);
  }
  function renderNoticeList(host,rows){
    host.replaceChildren();if(!rows.length){host.textContent='No hay personal por avisar. Primero prepara la asignación; si falta algún rol, corrígelo en Personal.';return;}
    rows.forEach(e=>{const row=document.createElement('div');row.className='oc-payment-row';const name=document.createElement('strong');name.textContent=e.person.name;row.append(name);e.future.forEach(n=>{const when=document.createElement('p');when.textContent=n.name+' · '+staffNotice(n);row.append(when);});host.append(row);});
  }
  function renderOnlyNotices(week){const rows=onlyNoticeRows(week);root.querySelector('#oc-only-notify-panel summary').textContent='Sólo avisar · '+rows.length+' personas';renderNoticeList(root.querySelector('#oc-only-notify-list'),rows);}
  function renderStaffTools(){
    renderReplacement();const rows=onlyNoticeRows();root.querySelector('#oc-notify-panel summary').textContent='Personal por avisar · '+rows.length+' personas';renderNoticeList(root.querySelector('#oc-notify-list'),rows);
  }
  function mountDelete(){
    const pane=root.querySelector('[data-config-pane=datos]');const button=document.createElement('button');button.type='button';button.className='oc-text-button';button.textContent='Eliminar evento capturado por error';
    button.addEventListener('click',()=>{const ids=assignments.filter(a=>String(a.eventId)===String(currentEvent.id)).map(a=>String(a.id));if(currentEvent.payments.length||staffPayments.some(p=>ids.includes(String(p.assignmentId)))){status('Este evento tiene pagos registrados y no puede eliminarse.',true);return;}if(!window.confirm('¿Eliminar este evento y sus asignaciones?'))return;const id=currentEvent.id;currentEventState.events=currentEventState.events.filter(e=>e.id!==id);for(let i=assignments.length-1;i>=0;i--)if(String(assignments[i].eventId)===String(id))assignments.splice(i,1);currentEvent=null;openPage('eventos');commit('Eliminar evento erróneo');});pane.append(button);
  }

  root.querySelector('#oc-ready-only').addEventListener('change',renderEnvelopes);
  root.querySelector('#oc-export-labels').addEventListener('click',()=>command('pdf'));
  root.querySelector('#oc-prepare-week').addEventListener('click',()=>command('prepare_envelopes'));
  hydrate(data.snapshot);states.forEach(renderMonth);renderPersonnel();
  openPage(data.initialPage||'inicio');

  
}

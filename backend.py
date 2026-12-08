"""Reglas verificadas en servidor. Importes en centavos, horarios en México."""
from __future__ import annotations
from copy import deepcopy
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo
from uuid import uuid4
import json
import re

CASINOS=['Esmeralda','Sophia','Anakai','Regina']
ROLES=['Mesero','Maestro de ceremonias','DJ','Cocina','Baños','Poli','Puerta','Barra','Garrotero']
ROLE_LABELS={'Baños':'Limpieza / Baños (L)','Barra':'Barra (B)','Puerta':'Puerta (P)','Poli':'Vigilante / Poli (V)','DJ':'Sonido / DJ (S)'}

MEATS=['Lomo natural','Lomo mechado','Pastel de carne','Pollo Florentina (+$15.00 extra)','Pollo con vegetales (+$15.00 extra)']
SALSA=['Greiby de champiñón','Crema de almendras','Crema de poblano','Salsa de almendras','Salsa chipotle','Salsa Teriyaki']
PREMIUM=set(MEATS[3:])
METHODS=['Efectivo','Transferencia','Tarjeta']
FIELDS={'carne':MEATS,'carne2':MEATS,'salsa':SALSA,'salsa2':SALSA,'espagueti':['Blanco','Verde','Rojo'],
 'guarnicion':['Verduras al vapor','Puré de papa','Ensalada española','Ensalada mediterránea'],
 'guarnicion2':['Verduras al vapor','Puré de papa','Ensalada española','Ensalada mediterránea'],
 'mesa':['Redonda','Cuadrada'],'silla':['Acojinada','Tiffany'],'cubremantel':['Encaje','Morado','Beige','Dorado con negro'],
 'cubresilla':['Blanco','Negro'],'plato':['Madera','Acero inox.'],'centro':['1','2','3']}

_SIMULATED_DAY=ContextVar('calderon_simulated_day',default=None)

@contextmanager
def simulation_clock(day=None):
    day=date.fromisoformat(day) if isinstance(day,str) else day
    token=_SIMULATED_DAY.set(day)
    try: yield
    finally: _SIMULATED_DAY.reset(token)

def today(): return _SIMULATED_DAY.get() or datetime.now(ZoneInfo('America/Mexico_City')).date()
def uid(): return uuid4().hex

def text(value, maximum=1500):
    if not isinstance(value,str) or len(value)>maximum: raise ValueError('Texto inválido o demasiado largo.')
    return value.strip()

def identifier(value):
    if not isinstance(value,(int,str)) or isinstance(value,bool): raise ValueError('Identificador inválido.')
    result=str(value)
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',result): raise ValueError('Identificador inválido.')
    return result

def integer(value,low=0,high=100000000000):
    if isinstance(value,bool): raise ValueError('Importe o cantidad inválida.')
    try: d=Decimal(str(value))
    except InvalidOperation: raise ValueError('Importe o cantidad inválida.')
    if not d.is_finite() or d!=d.to_integral_value() or not low<=d<=high: raise ValueError('Importe o cantidad fuera de rango.')
    return int(d)

def cents(value):
    if not re.fullmatch(r'\d+(?:\.\d{1,2})?',str(value)): raise ValueError('Usa pesos con un máximo de dos decimales.')
    return integer(Decimal(str(value))*100)

def iso(value):
    s=text(value,10)
    if date.fromisoformat(s).isoformat()!=s: raise ValueError('Fecha inválida.')
    return s

def schedule(day,start,duration=5):
    day=iso(day)
    if not re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d',str(start)): raise ValueError('Hora inválida.')
    duration=integer(duration,5,6)
    if start>('22:00' if duration==5 else '21:00'):
        raise ValueError('El evento debe comenzar como máximo a las 10:00 p. m.' if duration==5
                         else 'El evento debe terminar como máximo a las 3:00 a. m.')
    begin=datetime.fromisoformat(day+'T'+start);end=begin+timedelta(hours=duration)
    return end.date().isoformat(),end.strftime('%H:%M')

def reporting_time(event):
    call=datetime.fromisoformat(event['startDate']+'T'+event['startTime'])-timedelta(minutes=90)
    return {'date':call.date().isoformat(),'time':call.strftime('%H:%M')}

def pricing(details):
    if not details.get('personas') or str(details.get('precioPersona',''))=='': return None
    count=integer(details['personas'],1,10000);unit=cents(details['precioPersona'])
    combine=bool(details.get('combinar'))
    if combine and count<200: raise ValueError('Combinar platillos requiere al menos 200 personas.')
    meat=[details.get('carne')]+([details.get('carne2')] if combine else [])
    extra=(1500 if any(m in PREMIUM for m in meat) else 0)+(1000 if details.get('extraGuarnicion') else 0)
    return {'count':count,'unit':unit,'base':integer(count*unit),'extraUnit':extra,'extra':integer(count*extra),'total':integer(count*(unit+extra))}

PAY_RATES={'Mesero':32000,'Garrotero':27000,'Baños':25000,'Cocina':30000,'DJ':50000,'Maestro de ceremonias':50000,'Puerta':30000,'Barra':35000,'Poli':30000}

FIXED_STAFF={'Barra':2,'Maestro de ceremonias':1,'Cocina':1,'DJ':1,'Garrotero':1}
OPTIONAL_STAFF={'Baños':1,'Puerta':1,'Poli':1}

def staffing_requirements(personas):
    guests=integer(personas,1,10000)
    tables=(guests+9)//10
    return {'tables':tables,'preferredWaiters':max(1,guests//20,(tables+2)//3),'minimumWaiters':(tables+2)//3,**FIXED_STAFF}

class InsufficientStaff(ValueError):
    def __init__(self,role,event_id,message):
        super().__init__(message);self.role=role;self.event_id=str(event_id)

def empty_state(): return {'version':2,'personnel':[],'events':[],'assignments':[],'staffPayments':[]}

def validate(raw, now=None):
    supplied_now=now or _SIMULATED_DAY.get()
    now=supplied_now or today()
    clock=datetime.combine(now,datetime.max.time()) if supplied_now else datetime.now(ZoneInfo('America/Mexico_City')).replace(tzinfo=None)
    if not isinstance(raw,dict) or raw.get('version')!=2: raise ValueError('Respaldo incompatible: se necesita la versión Calderón 2.')
    if len(json.dumps(raw,ensure_ascii=False))>8_000_000: raise ValueError('Datos demasiado grandes.')
    out=empty_state();seen=set()
    def take_id(row):
        i=identifier(row.get('id'))
        if i in seen: raise ValueError('Hay identificadores duplicados.')
        seen.add(i);return i
    for collection in ['personnel','events','assignments','staffPayments']:
        if not isinstance(raw.get(collection),list) or len(raw[collection])>20000: raise ValueError('Colección inválida: '+collection)
    for p in raw['personnel']:
        if not isinstance(p,dict): raise ValueError('Personal inválido.')
        name=text(p.get('name'),100)
        if not name or p.get('role') not in ROLES or p.get('casino') not in CASINOS: raise ValueError('Nombre, rol o casino de personal inválido.')
        if not isinstance(p.get('active',True),bool): raise ValueError('Estatus de personal inválido.')
        roles=p.get('roles',[p['role']])
        if not isinstance(roles,list) or not roles or len(roles)>len(ROLES) or any(r not in ROLES for r in roles) or len(set(roles))!=len(roles) or p['role'] not in roles: raise ValueError('Roles del personal inválidos.')
        out['personnel'].append({'id':take_id(p),'name':name,'role':p['role'],'roles':roles[:],'casino':p['casino'],'active':p.get('active',True)})
    people={p['id']:p for p in out['personnel']}
    for e in raw['events']:
        if not isinstance(e,dict): raise ValueError('Evento inválido.')
        eid=take_id(e);name=text(e.get('name'),120);casino=integer(e.get('casinoId'),1,4)
        if not name: raise ValueError('El evento necesita un nombre.')
        day=iso(e.get('startDate'));start=text(e.get('startTime'),5);duration=integer(e.get('durationHours',5),5,6)
        end_day,end_time=schedule(day,start,duration)
        if e.get('endDate')!=end_day or e.get('endTime')!=end_time: raise ValueError('El fin no coincide con la duración del evento.')
        details=e.get('details') or {}
        if not isinstance(details,dict): raise ValueError('Ficha inválida.')
        d={}
        for k,v in details.items():
            if k in ['combinar','extraGuarnicion']:
                if not isinstance(v,bool): raise ValueError('Opción inválida: '+k)
                d[k]=v
            elif k in FIELDS:
                val=text(v,120)
                if val and val not in FIELDS[k]: raise ValueError('Opción no reconocida: '+k)
                d[k]=val
            elif k in ['personas','precioPersona','titulo','contratante','fecha','inicio','fin','totalCalculado','otros','mantel','caminos','banda','servilletas','sugerencias','proveedor','domicilioProveedor','contactoProveedor','domicilioCliente','contactoCliente','domicilioSalon','condiciones']:
                d[k]=text(str(v),1500)
        if d.get('personas'): integer(d['personas'],1,10000)
        if d.get('precioPersona') not in [None,'']: cents(d['precioPersona'])
        price=pricing(d);total=price['total'] if price else 0
        payments=[];deposit=False
        for p in e.get('payments',[]):
            amount=integer(p.get('amount'),1);pay_day=iso(p.get('date'));concept=p.get('concept');method=p.get('method')
            if pay_day>str(now) or concept not in ['Apartado','Abono','Liquidación'] or method not in METHODS: raise ValueError('Fecha, concepto o método de cobro inválido.')
            if concept=='Apartado':
                if deposit: raise ValueError('El apartado del cliente ya está registrado.')
                deposit=True
            remaining=total-sum(x['amount'] for x in payments)
            if amount>remaining: raise ValueError('El cobro supera el saldo del evento.')
            if concept=='Liquidación' and amount!=remaining: raise ValueError('La liquidación debe cubrir el saldo exacto.')
            payments.append({'id':take_id(p),'date':pay_day,'concept':concept,'amount':amount,'method':method,'note':text(p.get('note',''),200)})
        completed=e.get('completed',False)
        if not isinstance(completed,bool): raise ValueError('Estatus de evento inválido.')
        if completed and datetime.fromisoformat(end_day+'T'+end_time)>clock: raise ValueError('No puedes confirmar un evento futuro como realizado.')
        plan=e.get('staffing',[])
        if not isinstance(plan,list) or len(plan)>len(ROLES): raise ValueError('Plan de personal inválido.')
        staffing=[];roles=set()
        for need in plan:
            role=need.get('role')
            if role not in ROLES or role in roles: raise ValueError('Rol duplicado o inválido en el plan.')
            roles.add(role);staffing.append({'role':role,'count':integer(need.get('count'),0,1000),'payCents':integer(need.get('payCents'),0)})
        out['events'].append({'id':eid,'casinoId':casino,'name':name,'type':text(e.get('type','Evento'),80),
            'startDate':day,'startTime':start,'endDate':end_day,'endTime':end_time,'details':d,
            'totalCents':total,'payments':payments,'completed':completed,'staffing':staffing})
        if duration!=5: out['events'][-1]['durationHours']=duration
    events={e['id']:e for e in out['events']}
    for cid in range(1,5):
        ordered=sorted([e for e in out['events'] if e['casinoId']==cid],key=lambda e:e['startDate']+'T'+e['startTime'])
        for a,b in zip(ordered,ordered[1:]):
            end=datetime.fromisoformat(a['endDate']+'T'+a['endTime'])
            start=datetime.fromisoformat(b['startDate']+'T'+b['startTime'])
            if start<end+timedelta(hours=6): raise ValueError('Deja al menos 6 horas entre el fin de un evento y el inicio del siguiente en el mismo casino.')
    assigned=set()
    for a in raw['assignments']:
        aid=take_id(a);pid=identifier(a.get('personId'));eid=identifier(a.get('eventId'))
        if pid not in people or eid not in events: raise ValueError('Asignación con personal o evento inexistente.')
        key=(pid,events[eid]['startDate'])
        if key in assigned: raise ValueError('Una persona no puede trabajar en dos eventos el mismo día.')
        assigned.add(key)
        role=a.get('role',people[pid]['role'])
        if role not in ROLES: raise ValueError('Rol de turno inválido.')
        attended=a.get('attended',True)
        if not isinstance(attended,bool) or (not attended and not events[eid]['completed']):
            raise ValueError('La asistencia sólo se confirma al terminar el evento.')
        out['assignments'].append({'id':aid,'personId':pid,'eventId':eid,'payCents':integer(a.get('payCents'),0),'role':role})
        if not attended: out['assignments'][-1]['attended']=False
        replaced=a.get('replacedPersonIds',[])
        if not isinstance(replaced,list) or len(replaced)>1200:
            raise ValueError('Historial de reemplazos inválido.')
        if replaced:
            out['assignments'][-1]['replacedPersonIds']=list(dict.fromkeys(identifier(p) for p in replaced if p!=pid))
    for pid in people:
        shifts=sorted([events[a['eventId']] for a in out['assignments'] if a['personId']==pid],key=lambda e:e['startDate']+'T'+e['startTime'])
        for first,second in zip(shifts,shifts[1:]):
            if first['endDate']+'T'+first['endTime']>second['startDate']+'T'+second['startTime']: raise ValueError('Los turnos de una persona se cruzan durante la madrugada.')
    assignments={a['id']:a for a in out['assignments']};paid={} 
    for p in raw['staffPayments']:
        sid=take_id(p);aid=identifier(p.get('assignmentId'));pay_day=iso(p.get('date'));amount=integer(p.get('amount'),1)
        if aid not in assignments or pay_day>str(now) or p.get('method') not in METHODS: raise ValueError('Pago al personal inválido.')
        paid[aid]=paid.get(aid,0)+amount
        if paid[aid]>assignments[aid]['payCents']: raise ValueError('El pago al trabajador supera el importe de su turno.')
        out['staffPayments'].append({'id':sid,'assignmentId':aid,'date':pay_day,'amount':amount,'method':p['method']})
    if 'preparedEnvelopes' in raw:
        prepared=raw['preparedEnvelopes']
        if not isinstance(prepared,list) or len(prepared)>4000: raise ValueError('Preparación de sobres inválida.')
        out['preparedEnvelopes']=[{'personId':identifier(item['personId']),'week':iso(item['week']),
            'signature':text(item['signature'],3000)} for item in prepared]
    return out

def replace_staff(snapshot,event_id,assignment_id,person_id):
    data=validate(snapshot)
    event_id,assignment_id,person_id=map(identifier,(event_id,assignment_id,person_id))
    events={e['id']:e for e in data['events']}
    event=events.get(event_id)
    if not event or event['completed'] or event['endDate']<str(today()):
        raise ValueError('Selecciona un evento de hoy o posterior que todavía esté abierto.')
    previous=next((a for a in data['assignments'] if a['id']==assignment_id and a['eventId']==event_id),None)
    if not previous: raise ValueError('Ese turno ya cambió. Selecciona a quien está asignado ahora.')
    if any(p['assignmentId']==assignment_id for p in data['staffPayments']):
        raise ValueError('Este turno ya tiene un pago registrado y no se puede reasignar.')
    person=next((p for p in data['personnel'] if p['id']==person_id),None)
    if not person or not person['active'] or person_id==previous['personId']:
        raise ValueError('Selecciona a otra persona activa.')
    if previous['role'] not in person['roles']:
        raise ValueError('La persona elegida no puede cubrir este puesto.')
    def intervals(event):
        call=reporting_time(event)
        return call['date']+'T'+call['time'],event['endDate']+'T'+event['endTime']
    start,end=intervals(event)
    for assignment in data['assignments']:
        if assignment['personId']!=person_id: continue
        other=events[assignment['eventId']]
        other_start,other_end=intervals(other)
        if other['startDate']==event['startDate'] or (start<other_end and other_start<end):
            raise ValueError('La persona elegida ya tiene un turno ese día o se cruza con su horario de citación.')
    replaced=[p for p in previous.get('replacedPersonIds',[]) if p!=person_id]
    previous.update(id=uid(),personId=person_id,replacedPersonIds=[*replaced,previous['personId']])
    return validate(data)


def assign_auto(snapshot,event_id,role,count,pay):
    data=deepcopy(snapshot);count=integer(count,1,1000);pay=integer(pay)
    event=next((e for e in data['events'] if str(e['id'])==str(event_id)),None)
    if not event or event.get('completed'): raise ValueError('Selecciona un evento programado.')
    if role not in ROLES: raise ValueError('Rol inválido.')
    event_map={str(e['id']):e for e in data['events']}
    busy={str(a['personId']) for a in data['assignments'] if event_map[str(a['eventId'])]['startDate']==event['startDate']}
    def rank(person):
        cutoff=str(date.fromisoformat(event['startDate'])-timedelta(days=14))
        history=[event_map[str(a['eventId'])] for a in data['assignments'] if str(a['personId'])==str(person['id']) and cutoff<=event_map[str(a['eventId'])]['startDate']<event['startDate']]
        if event['casinoId']==3:
            return (person['casino']=='Anakai',sum(e['casinoId']==3 for e in history),len(history),person['role']!=role,len(person.get('roles',[person['role']])),person['name'].casefold())
        return (person['casino']!=CASINOS[event['casinoId']-1],len(history),person['role']!=role,len(person.get('roles',[person['role']])),person['name'].casefold())
    begin=datetime.fromisoformat(event['startDate']+'T'+event['startTime'])-timedelta(minutes=90);end=datetime.fromisoformat(event['endDate']+'T'+event['endTime'])
    for a in data['assignments']:
        shift=event_map[str(a['eventId'])]
        if begin<datetime.fromisoformat(shift['endDate']+'T'+shift['endTime']) and end>datetime.fromisoformat(shift['startDate']+'T'+shift['startTime'])-timedelta(minutes=90): busy.add(str(a['personId']))
    available=sorted([p for p in data['personnel'] if p.get('active',True) and role in p.get('roles',[p['role']]) and str(p['id']) not in busy],key=rank)
    if len(available)<count: raise InsufficientStaff(role,event_id,f'Faltan {count-len(available)} personas disponibles para {role}. No se asignó nadie.')
    for p in available[:count]: data['assignments'].append({'id':uid(),'personId':str(p['id']),'eventId':str(event_id),'payCents':pay,'role':role})
    return validate(data)

def week_window(reference=None):
    reference=date.fromisoformat(reference) if isinstance(reference,str) else reference or today()
    monday=reference-timedelta(days=reference.weekday())
    return monday,monday+timedelta(days=7),monday+timedelta(days=14)

def prepare_week(snapshot,reference=None,week_offset=1,event_ids=None,preserve_existing=False,minimum_only=False):
    """Completa planes de la próxima semana sin duplicar; todo o ningún cambio."""
    data=deepcopy(snapshot);monday,_,_=week_window(reference)
    start=monday+timedelta(days=7*week_offset);end=start+timedelta(days=7)
    events=sorted([e for e in data['events'] if str(start)<=e['startDate']<str(end) and not e['completed'] and (event_ids is None or str(e['id']) in event_ids)],key=lambda e:(e['startDate'],e['startTime'],e['casinoId']))
    for event in events:
        assigned=[a for a in data['assignments'] if str(a['eventId'])==str(event['id'])]
        people={str(p['id']):p for p in data['personnel']}
        for need in event.get('staffing',[]):
            role=need['role']
            if minimum_only and role in OPTIONAL_STAFF: continue
            target=FIXED_STAFF.get(role,need['count']) if minimum_only else need['count']
            matching=[a for a in data['assignments'] if str(a['eventId'])==str(event['id']) and a.get('role',people[str(a['personId'])]['role'])==need['role']]
            def paid(a): return sum(p['amount'] for p in data['staffPayments'] if str(p['assignmentId'])==str(a['id']))
            excess=len(matching)-need['count']
            if excess>0 and not preserve_existing:
                removable=[a for a in reversed(matching) if not paid(a)]
                if len(removable)<excess: raise ValueError(f"{event['name']}: hay turnos con anticipos; no se pueden quitar. No se guardó ningún cambio semanal.")
                remove={a['id'] for a in removable[:excess]}
                data['assignments']=[a for a in data['assignments'] if a['id'] not in remove]
                matching=[a for a in matching if a['id'] not in remove]
            for assignment in matching:
                if preserve_existing: continue
                if assignment['payCents']>0 and paid(assignment)>=assignment['payCents']: continue
                if need['payCents']<paid(assignment): raise ValueError('La nueva paga sería menor que los anticipos entregados. No se guardó ningún cambio semanal.')
                assignment['payCents']=need['payCents']
            missing=target-len(matching)
            if missing>0:
                try: data=assign_auto(data,event['id'],need['role'],missing,need['payCents'])
                except ValueError as error: raise ValueError(f"{event['name']} ({event['startDate']}): {error} No se guardó ningún cambio semanal.") from error
    return validate(data)

def prepare_envelopes(snapshot,reference=None):
    """Exige puestos mínimos y reparte meseros sin exceder tres mesas por persona."""
    original=validate(snapshot);_,start,end=week_window(reference)
    reference=date.fromisoformat(reference) if isinstance(reference,str) else reference or today()
    targets=[e for e in original['events'] if str(reference)<=e['startDate']<str(end) and not e['completed']]
    people={str(p['id']):p for p in original['personnel']}
    requirements={};plans={}
    for event in targets:
        if not event.get('details',{}).get('personas'):
            raise ValueError(f"{event['name']}: captura el número de personas antes de preparar los sobres. No se guardó ningún cambio semanal.")
        req=staffing_requirements(event['details']['personas']);requirements[event['id']]=req
        old={n['role']:n for n in event.get('staffing',[])}
        shifts=[a for a in original['assignments'] if str(a['eventId'])==str(event['id'])]
        plan=[]
        for role in ROLES:
            default_pay=next((a['payCents'] for a in shifts if a.get('role',people[str(a['personId'])]['role'])==role),50000)
            need=old.get(role,{})
            existing=sum(a.get('role',people[str(a['personId'])]['role'])==role for a in shifts)
            default_count=max(existing,OPTIONAL_STAFF.get(role,0))
            count=req['preferredWaiters'] if role=='Mesero' else max(FIXED_STAFF.get(role,0),need.get('count',default_count))
            if event['startDate']<str(start):
                count=max(count,existing)
            plan.append({'role':role,'count':count,'payCents':PAY_RATES.get(role,need.get('payCents',default_pay))})
        plans[event['id']]=plan
    reduced=set();trimmed=set()
    # Primero se intenta el servicio normal. Si falta personal, se reduce sólo
    # la fecha afectada. Se reservan los mínimos de todos sus eventos.
    for _ in range(2*len(targets)+1):
        data=deepcopy(original)
        for event in data['events']:
            if event['id'] not in plans: continue
            event['staffing']=deepcopy(plans[event['id']])
            if event['startDate'] in reduced:
                existing=sum(str(a['eventId'])==str(event['id']) and a.get('role',people[str(a['personId'])]['role'])=='Mesero' for a in original['assignments'])
                req=requirements[event['id']]
                count=req['minimumWaiters'] if event['startDate'] in trimmed else max(req['minimumWaiters'],min(existing,req['preferredWaiters']))
                if event['startDate']<str(start): count=max(count,existing)
                next(n for n in event['staffing'] if n['role']=='Mesero')['count']=count
        try:
            ids={str(e['id']) for e in targets}
            data=prepare_week(data,reference,week_offset=0,event_ids=ids,preserve_existing=True,minimum_only=True)
            data=prepare_week(data,reference,event_ids=ids,minimum_only=True)
            break
        except ValueError as error:
            cause=error
            while cause.__cause__ is not None: cause=cause.__cause__
            if not isinstance(cause,InsufficientStaff) or cause.role!='Mesero': raise
            event=next(e for e in targets if str(e['id'])==cause.event_id)
            day=event['startDate']
            if day not in reduced: reduced.add(day)
            elif day not in trimmed: trimmed.add(day)
            else: raise ValueError(str(error)+' No hay suficientes meseros ni atendiendo hasta 3 mesas por persona.') from error
    else: raise ValueError('No se pudo completar el equipo sin exceder tres mesas por mesero.')
    # Si hay algún mesero libre tras cubrir los mínimos de todos los eventos,
    # se agrega de forma gradual para acercarse al reparto de dos mesas.
    candidates=sorted([e for e in targets if e['startDate'] in reduced],key=lambda e:(e['startDate'],e['startTime'],e['casinoId']))
    changed=True
    while changed:
        changed=False
        for event in candidates:
            current=next(e for e in data['events'] if e['id']==event['id'])
            need=next(n for n in current['staffing'] if n['role']=='Mesero')
            if need['count']>=requirements[event['id']]['preferredWaiters']: continue
            try: extra=assign_auto(data,event['id'],'Mesero',1,need['payCents'])
            except InsufficientStaff: continue
            data=extra
            next(n for e in data['events'] if e['id']==event['id'] for n in e['staffing'] if n['role']=='Mesero')['count']+=1
            changed=True
    # Sólo después de cubrir los mínimos se intentan los puestos y refuerzos flexibles.
    for event in sorted(targets,key=lambda e:(e['startDate'],e['startTime'],e['casinoId'])):
        plan=next(e['staffing'] for e in data['events'] if e['id']==event['id'])
        for need in plan:
            role=need['role']
            if role=='Mesero': continue
            missing=need['count']-sum(a['eventId']==event['id'] and a['role']==role for a in data['assignments'])
            for _ in range(missing):
                try: data=assign_auto(data,event['id'],role,1,need['payCents'])
                except InsufficientStaff: break
    return validate(data)

def weekly_notices(data,reference=None):
    reference=date.fromisoformat(reference) if isinstance(reference,str) else reference or today()
    end=week_window(reference)[2]
    events={str(e['id']):e for e in data['events']}
    rows=[]
    for row in envelopes(data,reference):
        if row['jobs']: continue
        upcoming=[]
        for assignment in data['assignments']:
            if str(assignment['personId'])!=str(row['person']['id']): continue
            event=events[str(assignment['eventId'])]
            if event['completed'] or not str(reference)<=event['startDate']<str(end): continue
            call=reporting_time(event)
            upcoming.append({**event,'callDate':call['date'],'callTime':call['time'],
                'assignedRole':assignment.get('role',row['person']['role'])})
        if upcoming:
            upcoming.sort(key=lambda e:e['startDate']+'T'+e['startTime'])
            rows.append({**row,'upcoming':upcoming,'next':upcoming[0]})
    return rows

def envelopes(data,reference=None):
    reference=date.fromisoformat(reference) if isinstance(reference,str) else reference or today()
    start,next_start,next_end=week_window(reference)
    events={str(e['id']):e for e in data['events']};result=[]
    for person in sorted(data['personnel'],key=lambda p:(CASINOS.index(p['casino']),p['name'].casefold())):
        jobs=[];upcoming=[];this_week=[]
        for a in data['assignments']:
            if str(a['personId'])!=str(person['id']): continue
            e=events[str(a['eventId'])]
            if str(start)<=e['startDate']<str(next_start):
                this_week.append(e)
                if e['completed'] and a.get('attended',True):
                    amount=PAY_RATES.get(a.get('role',person['role']),a['payCents'])
                    jobs.append({'assignment':a,'event':e,'earnedCents':amount,'balance':amount})
            if not e['completed'] and str(next_start)<=e['startDate']<str(next_end):
                call=reporting_time(e)
                upcoming.append({**e,'callDate':call['date'],'callTime':call['time'],'assignedRole':a.get('role',person['role'])})
        upcoming.sort(key=lambda e:e['startDate']+'T'+e['startTime'])
        last=max(this_week,key=lambda e:(e['startDate'],e['startTime']),default=None)
        masters=[]
        if last:
            for shift in data['assignments']:
                if str(shift['eventId'])!=str(last['id']): continue
                worker=next(p for p in data['personnel'] if str(p['id'])==str(shift['personId']))
                if shift.get('role',worker['role'])=='Maestro de ceremonias': masters.append(worker['name'])
        if person.get('active',True) or jobs or upcoming:
            result.append({'person':person,'amount':sum(j['balance'] for j in jobs),'jobs':jobs,'eventCount':len(jobs),'next':upcoming[0] if upcoming else None,'upcoming':upcoming,'delivery':last['endDate'] if last else None,'deliveryEvent':last,'deliveryCasinoId':last['casinoId'] if last else None,'masters':masters})
    return result

def payment_envelopes(data, reference=None, include_previous=False):
    """Vista de preparación y entrega. El saldo usa la paga guardada de cada turno."""
    start,_,_=week_window(reference)
    events={e['id']:e for e in data['events']}
    paid={}
    for payment in data['staffPayments']:
        key=payment['assignmentId']
        paid[key]=paid.get(key,0)+payment['amount']
    weeks=[start]
    if include_previous:
        weeks.insert(0,start-timedelta(days=7))
    rows=[]
    for week in weeks:
        end=week+timedelta(days=7)
        for row in envelopes(data,week):
            jobs=[]
            absent=False
            for assignment in data['assignments']:
                if assignment['personId']!=row['person']['id']: continue
                event=events[assignment['eventId']]
                if not str(week)<=event['startDate']<str(end): continue
                if not assignment.get('attended',True):
                    absent=True
                    continue
                balance=max(0,assignment['payCents']-paid.get(assignment['id'],0))
                jobs.append({'assignment':assignment,'event':event,'balance':balance})
            if not jobs: continue
            jobs.sort(key=lambda job:(job['event']['endDate'],job['event']['endTime']))
            last=jobs[-1]['event']
            amount=sum(job['balance'] for job in jobs)
            ready=all(job['event']['completed'] for job in jobs)
            if week!=start and not amount: continue
            rows.append({**row,'week':str(week),'jobs':jobs,'amount':amount,
                'ready':ready,'absent':absent,'deliveryEvent':last,
                'delivery':last['endDate'],'deliveryCasinoId':last['casinoId']})
    return sorted(rows,key=lambda row:(row['delivery'],row['deliveryEvent']['endTime'],row['person']['name'].casefold()))


def remember_prepared_envelopes(data, reference=None):
    start,_,_=week_window(reference)
    previous=str(start-timedelta(days=7))
    saved=[item for item in data.get('preparedEnvelopes',[]) if item['week']==previous]
    for row in payment_envelopes(data,reference):
        if not row['amount']: continue
        jobs=[[j['assignment']['id'],j['assignment']['role'],j['balance'],
               j['event']['endDate'],j['event']['endTime'],j['event']['casinoId']] for j in row['jobs']]
        jobs.sort(key=lambda job:job[0])
        next_event=row['next']
        notice=[next_event[key] for key in ('id','startDate','startTime','casinoId','assignedRole')] if next_event else None
        signature=json.dumps([jobs,notice],ensure_ascii=False,separators=(',',':'))
        saved.append({'personId':row['person']['id'],'week':row['week'],'signature':signature})
    if not saved and 'preparedEnvelopes' not in data: return data
    return {**data,'preparedEnvelopes':saved}


def deliver_envelope(snapshot, person_id, week, reference=None):
    data=validate(snapshot)
    reference=reference or today()
    week=iso(week)
    row=next((row for row in payment_envelopes(data,reference,include_previous=True)
        if row['person']['id']==identifier(person_id) and row['week']==week),None)
    if not row or not row['amount']: raise ValueError('El sobre ya se entregó o no tiene saldo.')
    if not row['ready']: raise ValueError('Confirma los eventos trabajados antes de entregar el sobre.')
    for job in row['jobs']:
        if job['balance']:
            data['staffPayments'].append({'id':uid(),'assignmentId':job['assignment']['id'],
                'date':str(reference),'amount':job['balance'],'method':'Efectivo'})
    return validate(data)


def envelope_groups(data,reference=None):
    """Un solo sobre por persona: último salón donde trabaja esta semana."""
    start,end,_=week_window(reference)
    rows=envelopes(data,reference)
    return [{'id':cid,'name':name,'events':[e for e in data['events'] if e['casinoId']==cid and str(start)<=e['startDate']<str(end)],'envelopes':[row for row in rows if row['jobs'] and row['deliveryEvent'] is not None and row['deliveryCasinoId']==cid]} for cid,name in enumerate(CASINOS,1)]

# Directorio solicitado a partir de la hoja. Las claves de turno S y V se
# normalizan a DJ y Poli; L corresponde al mismo puesto que Baños.
DEFAULT_PERSONNEL = [('Raul Mercado', 'Esmeralda', ['Maestro de ceremonias']),
 ('Benito Marquez', 'Esmeralda', ['Maestro de ceremonias']),
 ('Diego Ramirez', 'Sophia', ['Maestro de ceremonias']),
 ('Alicia Comparan', 'Esmeralda', ['Puerta']),
 ('Oscar Figueroa', 'Esmeralda', ['Puerta']),
 ('Cesar Diaz', 'Esmeralda', ['DJ']),
 ('Andres Roman', 'Esmeralda', ['DJ']),
 ('Lola Gamez', 'Esmeralda', ['Cocina']),
 ('Elizabeth Martinez', 'Sophia', ['Cocina']),
 ('Paloma Gamez', 'Sophia', ['Cocina']),
 ('Fernanda Gamez', 'Esmeralda', ['Cocina']),
 ('Arnulfo Gonzalez', 'Esmeralda', ['Barra']),
 ('Matias', 'Esmeralda', ['Barra']),
 ('David', 'Sophia', ['Barra']),
 ('Viky', 'Esmeralda', ['Mesero', 'Barra']),
 ('Ernesto Gonzalez', 'Sophia', ['Baños']),
 ('Javier Martinez', 'Esmeralda', ['Baños', 'Barra']),
 ('Juan Carlos', 'Sophia', ['Poli']),
 ('Alejandro', 'Esmeralda', ['Poli']),
 ('Oswaldo Gomez', 'Sophia', ['Mesero']),
 ('Luis Real', 'Sophia', ['Mesero']),
 ('Omar Ramirez', 'Esmeralda', ['Mesero']),
 ('Luis Gutierrez', 'Sophia', ['Mesero']),
 ('Osvaldo Fernandez', 'Esmeralda', ['Mesero']),
 ('Daira Ramirez', 'Esmeralda', ['Mesero']),
 ('Monica Mancillas', 'Sophia', ['Mesero']),
 ('Daniela Gamez', 'Sophia', ['Mesero']),
 ('Fatima Diaz', 'Sophia', ['Mesero']),
 ('Ximena Cruz', 'Esmeralda', ['Mesero']),
 ('David Gutierrez', 'Esmeralda', ['Mesero']),
 ('Jorge', 'Sophia', ['Mesero']),
 ('Jesus Alejandro', 'Esmeralda', ['Mesero']),
 ('Ivan', 'Sophia', ['Mesero']),
 ('Fernando', 'Esmeralda', ['Mesero']),
 ('Miroslava', 'Esmeralda', ['Mesero']),
 ('Anahi Espinoza', 'Esmeralda', ['Mesero']),
 ('Carlos Gamboa', 'Sophia', ['Mesero']),
 ('Jacki Diaz', 'Esmeralda', ['Mesero']),
 ('Manuel Rodriguez', 'Esmeralda', ['Mesero']),
 ('Mary', 'Sophia', ['Mesero']),
 ('Flor Mancillas', 'Esmeralda', ['Mesero']),
 ('Felix', 'Esmeralda', ['Mesero']),
 ('Dylan Ulloa', 'Esmeralda', ['Garrotero']),
 ('Aaron Moreno', 'Esmeralda', ['Mesero']),
 ('Ailin Segura', 'Esmeralda', ['Mesero']),
 ('Ana Tellez', 'Esmeralda', ['Mesero']),
 ('Romina', 'Esmeralda', ['Garrotero']),
 ('Joshua', 'Esmeralda', ['Garrotero']),
 ('Paul', 'Sophia', ['Mesero']),
 ('Marlene', 'Sophia', ['Barra']),
 ('Mariana', 'Sophia', ['Puerta'])]

def default_data():
    """Sesión nueva con personal de la hoja, sin inventar eventos ni pagos."""
    data=empty_state()
    for index,(name,casino,roles) in enumerate(DEFAULT_PERSONNEL,1):
        data['personnel'].append({'id':f'calderon_personal_{index:03d}','name':name,
            'role':roles[0],'roles':roles[:],'casino':casino,'active':True})
    return validate(data)


def correct_vigilante_roles(snapshot):
    """Corrige únicamente las dos fichas predefinidas que tenían V como Puerta."""
    data=deepcopy(snapshot)
    corrections={f'calderon_personal_{i:03d}':name for i,(name,_,_) in enumerate(DEFAULT_PERSONNEL,1)
        if name in {'Juan Carlos','Alejandro'}}
    for person in data['personnel']:
        if corrections.get(str(person['id']))!=person['name']: continue
        if person['role']=='Puerta' and person.get('roles',['Puerta'])==['Puerta']:
            person.update(role='Poli',roles=['Poli'])
    return validate(data)


def demo_data(now=None):
    now=now or today();data=empty_state()
    for i in range(40):
        data['personnel'].append({'id':uid(),'name':f'Personal de prueba {i+1:02d}','role':ROLES[i%len(ROLES)],'casino':CASINOS[(i//len(ROLES))%4]})
    past=now-timedelta(days=8+(now.weekday()-5)%7)
    future=now+timedelta(days=(5-now.weekday())%7 or 7)
    for when,done in [(past,False),(future,False)]:
        for cid in range(1,5):
            end_day,end_time=schedule(str(when),'20:00')
            details={'personas':'100','precioPersona':'250.00','carne':'Lomo natural','salsa':'Salsa chipotle','espagueti':'Blanco','guarnicion':'Puré de papa','combinar':False,'extraGuarnicion':False}
            eid=uid()
            data['events'].append({'id':eid,'casinoId':cid,'name':'Evento de prueba · '+CASINOS[cid-1], 'type':'Boda', 'startDate':str(when),'startTime':'20:00','endDate':end_day,'endTime':end_time,'details':details,'payments':[],'completed':False,'staffing':[{'role':r,'count':1,'payCents':PAY_RATES.get(r,50000)} for r in ROLES]})
            # Selección determinista y sin dobles turnos para esta fecha.
            for role in ROLES:
                busy={a['personId'] for a in data['assignments'] if next(e for e in data['events'] if e['id']==a['eventId'])['startDate']==str(when)}
                p=next(p for p in data['personnel'] if p['role']==role and p['id'] not in busy)
                data['assignments'].append({'id':uid(),'personId':p['id'],'eventId':eid,'payCents':PAY_RATES.get(role,50000)})
            if when==past: data['events'][-1]['completed']=True
    data['staffPayments'].append({'id':uid(),'assignmentId':data['assignments'][0]['id'],'date':str(now),'amount':10000,'method':'Efectivo'})
    return validate(data,now)


ENVELOPE_DEMO_DAY=date(2026,12,5)

def envelope_demo_data(reference=ENVELOPE_DEMO_DAY):
    """Ejemplo aislado al cierre del sábado: un evento trabajado y dos futuros sin asignar."""
    reference=date.fromisoformat(reference) if isinstance(reference,str) else reference
    with simulation_clock(reference):
        data=empty_state()
        counts={'Mesero':8,'Maestro de ceremonias':1,'DJ':2,'Cocina':6,'Baños':3,'Poli':3,'Puerta':3,'Barra':6,'Garrotero':8}
        for role in ROLES:
            for index in range(counts[role]):
                data['personnel'].append({'id':uid(),'name':f'Prueba {role} {index+1:02d}','role':role,'casino':CASINOS[index%4]})
        week_one=reference;_,next_monday,_=week_window(reference)
        dates=[(week_one,1,'18:00',45,'PRUEBA · Semana 1 · Esmeralda'),(next_monday+timedelta(days=5),3,'18:30',100,'PRUEBA · Semana 2 · Sábado Anakai'),(next_monday+timedelta(days=6),3,'17:30',100,'PRUEBA · Semana 2 · Domingo Anakai')]
        for day,cid,hour,guests,title in dates:
            end,end_time=schedule(str(day),hour)
            req=staffing_requirements(guests)
            plan=[{'role':r,'count':(req['preferredWaiters'] if r=='Mesero' else {**FIXED_STAFF,**OPTIONAL_STAFF,'Cocina':2}.get(r,0)),'payCents':PAY_RATES[r]} for r in ROLES]
            event={'id':uid(),'casinoId':cid,'name':title,'type':'Boda','startDate':str(day),'startTime':hour,'endDate':end,'endTime':end_time,'details':{'personas':str(guests),'precioPersona':'250','contratante':'Cliente ficticio de prueba','carne':'Lomo natural'},'payments':[],'completed':False,'staffing':plan}
            data['events'].append(event)
            if day==week_one:
                for need in plan:
                    if need['count']: data=assign_auto(data,event['id'],need['role'],need['count'],need['payCents'])
                next(e for e in data['events'] if e['id']==event['id'])['completed']=True
        return validate(data)


ROSTER_DEMO_DAY=date(2026,12,8)

def roster_demo_data():
    """Hoja del 9 al 13 de diciembre y cinco eventos ficticios del 14 al 20."""
    with simulation_clock(ROSTER_DEMO_DAY):
        data=default_data()
        # Refuerzos ficticios para los cuatro eventos simultáneos de la hoja.
        for role,count in [('Maestro de ceremonias',1),('Baños',2),('Barra',5),
                           ('Cocina',4),('Poli',2),('Puerta',1),('Mesero',7),('DJ',2),('Garrotero',2)]:
            for i in range(count):
                data['personnel'].append({'id':uid(),'name':f'Refuerzo de prueba · {role} {i+1}',
                    'role':role,'casino':CASINOS[i%4]})
        rows=[
            (9,2,'21:00',180,'Posada'),(10,2,'15:00',350,'Posada'),
            (11,2,'20:00',200,'XV años'),(12,2,'19:00',200,'XV años'),
            (13,2,'18:00',145,'Boda'),(11,1,'15:00',300,'Posada'),
            (10,3,'19:00',80,'Posada'),(11,3,'21:00',100,'Posada'),
            (12,3,'16:00',140,'Posada'),(11,4,'19:00',25,'Posada'),
            (13,4,'15:00',100,'Baby shower'),
            (16,2,'18:00',100,'Posada'),(17,1,'19:00',90,'Posada'),
            (18,3,'19:00',120,'Posada'),(19,2,'20:00',150,'XV años'),
            (20,1,'16:00',100,'Boda'),
        ]
        for index,(day,cid,hour,guests,kind) in enumerate(rows,1):
            start=f'2026-12-{day:02d}'
            duration=6 if index==3 else 5
            end,end_time=schedule(start,hour,duration)
            data['events'].append({'durationHours':duration,'id':f'roster_demo_{index:02d}','casinoId':cid,
                'name':f'{kind} · {CASINOS[cid-1]}'+(' (prueba)' if day>=16 else ''),
                'type':kind,'startDate':start,'startTime':hour,'endDate':end,'endTime':end_time,
                'details':{'personas':str(guests)},'payments':[],'completed':False,'staffing':[]})
            if index<=11:
                copas='No' if index in {3,11} else 'Sí'
                martinis='No' if index in {3,7,10,11} else 'Sí'
                data['events'][-1]['details']['otros']=f'Copeado: {copas}. Barra de martinis: {martinis}. Show: No.'
        javier=next(p for p in data['personnel'] if p['name']=='Javier Martinez')
        for index,role in [(1,'Baños'),(2,'Barra'),(6,'Baños'),(9,'Baños'),(13,'Baños')]:
            data['assignments'].append({'id':uid(),'personId':javier['id'],
                'eventId':f'roster_demo_{index:02d}','role':role,'payCents':PAY_RATES[role]})
        # Este turno permite probar una entrega desde la primera noche.
        data['personnel'].append({'id':'roster_demo_solo','name':'Prueba · Sólo primer evento',
            'role':'DJ','casino':'Sophia','active':False})
        data['assignments'].append({'id':uid(),'personId':'roster_demo_solo',
            'eventId':'roster_demo_01','role':'DJ','payCents':PAY_RATES['DJ']})
        # La hoja termina el 12 para Javier. El resto del reparto es simulado.
        javier['active']=False
        data=prepare_envelopes(data)
        for p in data['personnel']:
            if p['id'] in {javier['id'],'roster_demo_solo'}: p['active']=True
        return validate(data)

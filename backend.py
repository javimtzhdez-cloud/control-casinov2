"""Reglas verificadas en servidor. Importes en centavos, horarios en México."""
from __future__ import annotations
from copy import deepcopy
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo
from uuid import uuid4
from unicodedata import normalize, combining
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

FIXED_STAFF={'Barra':2,'Maestro de ceremonias':1,'Cocina':2,'DJ':1,'Garrotero':1}
OPTIONAL_STAFF={'Baños':1,'Puerta':1,'Poli':1}
STAFFING_PRIORITY=('Maestro de ceremonias','DJ','Barra','Mesero','Garrotero','Cocina','Poli','Puerta','Baños')


def staff_pay_rates(data):
    return {**PAY_RATES,**data.get('payRates',{})}


def update_staff_pay_rates(data, rates):
    if not isinstance(rates,dict) or set(rates)-PAY_RATES.keys():
        raise ValueError('Selecciona un puesto válido para la tarifa.')
    changed=deepcopy(data)
    changed['payRates']={**staff_pay_rates(data),**{role:integer(amount,0) for role,amount in rates.items()}}
    return validate(changed)


def staffing_requirements(personas, shared_kitchen=False, *, casino_id=None):
    guests=integer(personas,1,10000)
    tables=(guests+9)//10
    return {**FIXED_STAFF,'tables':tables,'preferredWaiters':max(1,guests//20,(tables+2)//3),
        'minimumWaiters':(tables+2)//3,'Garrotero':(guests+149)//150,
        'Barra':1 if casino_id in (3,4) else FIXED_STAFF['Barra'],
        'Cocina':1 if shared_kitchen else FIXED_STAFF['Cocina'],
        'DJ':0 if casino_id in (3,4) else FIXED_STAFF['DJ']}


def events_sharing_kitchen(events):
    points=[]
    for event in events:
        points.append((event['startDate']+'T'+event['startTime'],1,event['id']))
        points.append((event['endDate']+'T'+event['endTime'],0,event['id']))
    active=set()
    shared=set()
    for _,start,event_id in sorted(points):
        if start:
            active.add(event_id)
            if len(active)>=3: shared.update(active)
        else:
            active.discard(event_id)
    return shared

class InsufficientStaff(ValueError):
    def __init__(self,role,event_id,message):
        super().__init__(message);self.role=role;self.event_id=str(event_id)

STATE_CHARACTER_LIMIT=8_000_000


def state_character_count(data):
    return len(json.dumps(data,ensure_ascii=False))


def empty_state(): return {'version':2,'personnel':[],'events':[],'assignments':[],'staffPayments':[]}

def validate(raw, now=None):
    supplied_now=now or _SIMULATED_DAY.get()
    now=supplied_now or today()
    clock=datetime.combine(now,datetime.max.time()) if supplied_now else datetime.now(ZoneInfo('America/Mexico_City')).replace(tzinfo=None)
    if not isinstance(raw,dict) or raw.get('version')!=2: raise ValueError('Respaldo incompatible: se necesita la versión Calderón 2.')
    if state_character_count(raw)>STATE_CHARACTER_LIMIT: raise ValueError('Datos demasiado grandes.')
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
            if k=='staffingMode':
                if v not in ('automatic','custom','none'): raise ValueError('Modo de equipo inválido.')
                if v!='automatic': d[k]=v
            elif k in ['combinar','extraGuarnicion']:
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
        if events[eid]['details'].get('staffingMode')=='none':
            raise ValueError('El evento ya tiene turnos asignados. Revisa esos turnos antes de marcarlo sin personal.')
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
    if 'payRates' in raw:
        rates=raw['payRates']
        if not isinstance(rates,dict) or set(rates)-PAY_RATES.keys():
            raise ValueError('Tarifas por puesto inválidas.')
        overrides={role:integer(amount,0) for role,amount in rates.items() if amount!=PAY_RATES[role]}
        if overrides: out['payRates']=overrides
    if 'archiveEnabled' in raw:
        if not isinstance(raw['archiveEnabled'],bool): raise ValueError('Ajuste de archivo inválido.')
        if raw['archiveEnabled']: out['archiveEnabled']=True
    if 'preparedEnvelopes' in raw:
        prepared=raw['preparedEnvelopes']
        if not isinstance(prepared,list) or len(prepared)>4000: raise ValueError('Preparación de sobres inválida.')
        out['preparedEnvelopes']=[{'personId':identifier(item['personId']),'week':iso(item['week']),
            'signature':text(item['signature'],3000)} for item in prepared]
    if 'envelopesPreparedWeek' in raw:
        week=iso(raw['envelopesPreparedWeek'])
        if date.fromisoformat(week).weekday()!=0:
            raise ValueError('Inicio de semana de sobres inválido.')
        out['envelopesPreparedWeek']=week
    if 'envelopesPreparedBlock' in raw:
        out['envelopesPreparedBlock']=iso(raw['envelopesPreparedBlock'])
    return out


def apply_event_edit(event, draft):
    if not isinstance(draft,dict) or not isinstance(draft.get('details'),dict):
        raise ValueError('Ficha de evento inválida.')
    if draft['details'].get('staffingMode','automatic')!=event['details'].get('staffingMode','automatic'):
        event['staffing']=[]
    for field in ('name','type','startDate','startTime','endDate','endTime','details'):
        event[field]=draft[field]


def update_event_staffing(snapshot,event_id,mode,quantities):
    data=validate(snapshot)
    event_id=identifier(event_id)
    event=next((entry for entry in data['events'] if entry['id']==event_id),None)
    if event is None or event['completed'] or event['startDate']<str(today()):
        raise ValueError('Elige un evento pendiente de realizar.')
    if mode not in ('automatic','custom','none'):
        raise ValueError('Selecciona un modo de equipo válido.')
    if mode=='automatic':
        if event['details'].pop('staffingMode',None):
            event['staffing']=[]
        return validate(data)
    if mode=='custom':
        if not isinstance(quantities,dict) or quantities.keys()!=set(ROLES):
            raise ValueError('Indica una cantidad por puesto.')
        counts={role:integer(quantities[role],0,1000) for role in ROLES}
    else:
        counts=dict.fromkeys(ROLES,0)

    clock=datetime.now(ZoneInfo('America/Mexico_City'))
    call=reporting_time(event)
    started=(call['date'],call['time'])<=(str(today()),clock.strftime('%H:%M'))
    paid={payment['assignmentId'] for payment in data['staffPayments']}
    remove=set()
    for role,count in counts.items():
        shifts=[shift for shift in data['assignments']
                if shift['eventId']==event_id and shift['role']==role]
        excess=len(shifts)-count
        if excess<=0: continue
        removable=[shift['id'] for shift in reversed(shifts) if shift['id'] not in paid]
        if started or len(removable)<excess:
            raise ValueError(f'No se puede reducir {role}. Hay turnos con pagos o la citación ya pasó.')
        remove.update(removable[:excess])
    data['assignments']=[shift for shift in data['assignments'] if shift['id'] not in remove]
    event['details']['staffingMode']=mode
    rates=staff_pay_rates(data)
    event['staffing']=[{'role':role,'count':count,'payCents':rates[role]} for role,count in counts.items()] if mode=='custom' else []
    return validate(data)


def prepare_directory_import(snapshot, raw_import):
    """Previsualiza una carga aditiva de personal y eventos, sin cambiar registros existentes."""
    data=validate(snapshot)
    incoming=validate(raw_import)
    if incoming['assignments'] or incoming['staffPayments'] or any(e['payments'] or e['completed'] for e in incoming['events']):
        raise ValueError('Esta carga sólo acepta personal y eventos sin turnos ni pagos. Usa Importar respaldo para restaurar el historial.')
    def name_key(value):
        return tuple(re.findall(r'[^\W_]+',''.join(c for c in normalize('NFKD',value.casefold()) if not combining(c))))
    def abbreviated(key):
        return re.sub(r'(.)\1+',r'\1',key[0]) if key else ''
    def schedule_key(event):
        return (event['casinoId'],event['startDate'],event['startTime'],event['endDate'],event['endTime'])
    def conflicts(a,b):
        if a['casinoId']!=b['casinoId']:return False
        begin=lambda event:datetime.fromisoformat(event['startDate']+'T'+event['startTime'])
        end=lambda event:datetime.fromisoformat(event['endDate']+'T'+event['endTime'])
        gap=timedelta(hours=6)
        return begin(a)<end(b)+gap and begin(b)<end(a)+gap

    result={'personnelAdded':0,'eventsAdded':0,'review':[]}
    existing_ids={person['id'] for person in data['personnel']}
    for person in incoming['personnel']:
        key=name_key(person['name'])
        matching=[]
        for existing in data['personnel']:
            other=name_key(existing['name'])
            if key==other or (existing['id'] in existing_ids and key and other
                              and (len(key)==1 or len(other)==1) and abbreviated(key)==abbreviated(other)):
                matching.append(existing['name'])
        if matching:
            result['review'].append({'Registro':person['name'],'Motivo':'Ya registrado o posible coincidencia: '+', '.join(matching)})
        else:
            data['personnel'].append({**person,'id':uid()})
            result['personnelAdded']+=1

    for event in sorted(incoming['events'],key=schedule_key):
        title=f"{event['name']} ({event['startDate']} {event['startTime']})"
        same=next((e for e in data['events'] if schedule_key(e)==schedule_key(event)),None)
        if same:
            result['review'].append({'Registro':title,'Motivo':'Ese salón y horario ya existen: '+same['name']})
            continue
        clash=next((e for e in data['events'] if conflicts(e,event)),None)
        if clash:
            result['review'].append({'Registro':title,'Motivo':f"No deja 6 horas de separación con {clash['name']} ({clash['startDate']} {clash['startTime']})."})
            continue
        data['events'].append({**event,'id':uid()})
        result['eventsAdded']+=1
    return validate(data),result

def prepare_directory_replacement(snapshot, raw_import):
    """Prepara el nuevo calendario y directorio, conservando la configuración de la app."""
    incoming=validate(raw_import)
    if not incoming['events'] or not incoming['personnel'] or incoming.get('preparedEnvelopes'):
        raise ValueError('La nueva agenda necesita eventos y personal, sin sobres preparados.')
    _,summary=prepare_directory_import(empty_state(),incoming)
    if summary['review']:
        raise ValueError('El archivo contiene duplicados o cruces: '+summary['review'][0]['Motivo'])
    settings={key:snapshot[key] for key in ('payRates','archiveEnabled') if key in snapshot}
    return validate({**empty_state(),'events':incoming['events'],'personnel':incoming['personnel'],**settings})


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


def assign_auto(snapshot,event_id,role,count,pay, *, allow_runners=False):
    data=deepcopy(snapshot);count=integer(count,1,1000);pay=integer(pay)
    event=next((e for e in data['events'] if str(e['id'])==str(event_id)),None)
    if not event or event.get('completed'): raise ValueError('Selecciona un evento programado.')
    if role not in ROLES: raise ValueError('Rol inválido.')
    if event['details'].get('staffingMode')=='none': raise ValueError('Este evento está marcado sin personal.')
    event_map={str(e['id']):e for e in data['events']}
    busy={str(a['personId']) for a in data['assignments'] if event_map[str(a['eventId'])]['startDate']==event['startDate']}
    def rank(person):
        cutoff=str(date.fromisoformat(event['startDate'])-timedelta(days=14))
        history=[event_map[str(a['eventId'])] for a in data['assignments'] if str(a['personId'])==str(person['id']) and cutoff<=event_map[str(a['eventId'])]['startDate']<event['startDate']]
        secondary=person['role']!=role
        if event['casinoId']==3:
            return (secondary,person['casino']=='Anakai',sum(e['casinoId']==3 for e in history),len(history),len(person.get('roles',[person['role']])),person['name'].casefold())
        return (secondary,person['casino']!=CASINOS[event['casinoId']-1],len(history),len(person.get('roles',[person['role']])),person['name'].casefold())
    begin=datetime.fromisoformat(event['startDate']+'T'+event['startTime'])-timedelta(minutes=90);end=datetime.fromisoformat(event['endDate']+'T'+event['endTime'])
    for a in data['assignments']:
        shift=event_map[str(a['eventId'])]
        if begin<datetime.fromisoformat(shift['endDate']+'T'+shift['endTime']) and end>datetime.fromisoformat(shift['startDate']+'T'+shift['startTime'])-timedelta(minutes=90): busy.add(str(a['personId']))
    def qualified(person):
        return role in person.get('roles',[person['role']]) or (
            allow_runners and role=='Mesero' and person['role']=='Garrotero')
    available=sorted([p for p in data['personnel'] if p.get('active',True) and qualified(p) and str(p['id']) not in busy],key=rank)
    if len(available)<count: raise InsufficientStaff(role,event_id,f'Faltan {count-len(available)} personas disponibles para {role}. No se asignó nadie.')
    for p in available[:count]: data['assignments'].append({'id':uid(),'personId':str(p['id']),'eventId':str(event_id),'payCents':pay,'role':role})
    return validate(data)

def week_window(reference=None):
    reference=date.fromisoformat(reference) if isinstance(reference,str) else reference or today()
    monday=reference-timedelta(days=reference.weekday())
    return monday,monday+timedelta(days=7),monday+timedelta(days=14)


def envelope_blocks(data):
    """Agrupa por fecha de inicio y conserva la madrugada en el bloque que la originó."""
    starts={}
    for event in data['events']:
        day=date.fromisoformat(event['startDate'])
        ends=date.fromisoformat(event['endDate'])
        starts[day]=max(starts.get(day,day),ends)
    blocks=[]
    for day,through in sorted(starts.items()):
        end=day+timedelta(days=1)
        if blocks and blocks[-1][1]==day:
            start,_,previous_through=blocks[-1]
            blocks[-1]=(start,end,max(previous_through,through))
        else:
            blocks.append((day,end,through))
    return blocks


def envelope_period(data, reference=None):
    """Devuelve los rangos semiabiertos del bloque vigente y del siguiente."""
    reference=date.fromisoformat(reference) if isinstance(reference,str) else reference or today()
    blocks=envelope_blocks(data)
    for index,(start,end,through) in enumerate(blocks):
        if through>=reference:
            next_start,next_end,_=blocks[index+1] if index+1<len(blocks) else (end,end,end)
            return start,end,next_start,next_end
    return None


def prepare_week(snapshot,reference=None,week_offset=1,event_ids=None,preserve_existing=False,minimum_by_event=None,preserve_rates=False, *, runner_fallback=frozenset(), waived_runners=frozenset(), event_window=None):
    """Completa planes de la próxima semana sin duplicar; todo o ningún cambio."""
    data=deepcopy(snapshot);monday,_,_=week_window(reference)
    start=monday+timedelta(days=7*week_offset);end=start+timedelta(days=7)
    if event_window is not None:
        start,end=event_window
    events=sorted([e for e in data['events'] if str(start)<=e['startDate']<str(end) and not e['completed'] and (event_ids is None or str(e['id']) in event_ids)],key=lambda e:(e['startDate'],e['startTime'],e['casinoId']))
    duties=[(event,need) for event in events for need in event.get('staffing',[])]
    if minimum_by_event is not None:
        duties.sort(key=lambda duty:(duty[0]['startDate'],STAFFING_PRIORITY.index(duty[1]['role'])))
    people={str(p['id']):p for p in data['personnel']}
    same_day={}
    for event in events:
        same_day.setdefault(event['startDate'],set()).add(event['id'])
    for event,need in duties:
        role=need['role']
        if minimum_by_event is not None and role in OPTIONAL_STAFF: continue
        target=(minimum_by_event or {}).get(event['id'],{}).get(role,need['count'])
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
            if preserve_existing or preserve_rates: continue
            if assignment['payCents']>0 and paid(assignment)>=assignment['payCents']: continue
            if need['payCents']<paid(assignment): raise ValueError('La nueva paga sería menor que los anticipos entregados. No se guardó ningún cambio semanal.')
            assignment['payCents']=need['payCents']
        missing=target-len(matching)
        if role=='Garrotero' and missing>0:
            date=event['startDate']
            if date in (runner_fallback | waived_runners) and any(
                shift['role']=='Mesero' and people[shift['personId']]['role']=='Garrotero'
                and shift['eventId'] in same_day[event['startDate']]
                for shift in data['assignments']
            ): continue
        if missing>0:
            try: data=assign_auto(data,event['id'],need['role'],missing,need['payCents'],
                                 allow_runners=event['startDate'] in runner_fallback)
            except ValueError as error: raise ValueError(f"{event['name']} ({event['startDate']}): {error} No se guardó ningún cambio semanal.") from error
    return validate(data)

def prepare_envelopes(snapshot,reference=None, *, current_week_only=False, period=None):
    """Exige puestos mínimos y reparte meseros sin exceder tres mesas por persona."""
    original=validate(snapshot)
    week_start,boundary,following=week_window(reference)
    current_start,current_end,next_start,next_end=period or (week_start,boundary,boundary,following)
    reference=date.fromisoformat(reference) if isinstance(reference,str) else reference or today()
    limit=current_end if current_week_only else next_end
    targets=[e for e in original['events'] if str(max(reference,current_start))<=e['startDate']<str(limit) and not e['completed'] and e['details'].get('staffingMode')!='none']
    people={str(p['id']):p for p in original['personnel']}
    rates=staff_pay_rates(original)
    requirements={};plans={}
    shared=events_sharing_kitchen([event for event in original['events'] if event['details'].get('staffingMode')!='none'])
    custom_ids={event['id'] for event in targets if event['details'].get('staffingMode')=='custom'}
    for event in targets:
        custom=event['id'] in custom_ids
        if not custom and not event['details'].get('personas'):
            raise ValueError(f"{event['name']}: captura el número de personas antes de preparar los sobres. No se guardó ningún cambio semanal.")
        old={n['role']:n for n in event.get('staffing',[])}
        if custom:
            req={role:old.get(role,{}).get('count',0) for role in ROLES if role not in OPTIONAL_STAFF}
        else:
            req=staffing_requirements(event['details']['personas'],event['id'] in shared,casino_id=event['casinoId'])
        requirements[event['id']]=req
        shifts=[a for a in original['assignments'] if str(a['eventId'])==str(event['id'])]
        plan=[]
        for role in ROLES:
            need=old.get(role,{})
            existing=sum(a.get('role',people[str(a['personId'])]['role'])==role for a in shifts)
            default_count=max(existing,OPTIONAL_STAFF.get(role,0))
            if custom: count=max(need.get('count',0),existing)
            elif role=='Mesero': count=req['preferredWaiters']
            elif role in {'Garrotero','Cocina'} or (role=='Barra' and event['casinoId'] in (3,4)): count=max(req[role],existing)
            elif role=='DJ' and not req['DJ']: count=existing
            else: count=max(req.get(role,0),need.get('count',default_count))
            if event['startDate']<str(current_end):
                count=max(count,existing)
            plan.append({'role':role,'count':count,'payCents':rates[role]})
        plans[event['id']]=plan
    reduced=set();trimmed=set();released=set();runner_fallback=set();waived_runners=set()
    target_by_id={event['id']:event for event in targets}
    paid_shifts={payment['assignmentId'] for payment in original['staffPayments']}
    current_time=datetime.now(ZoneInfo('America/Mexico_City')).strftime('%H:%M')
    now=(str(reference),current_time if reference==today() else '00:00')
    # Primero se intenta el servicio normal. Si falta personal, se reduce sólo
    # la fecha afectada. Se reservan los mínimos de todos sus eventos.
    for _ in range(4*len(targets)+len(original['assignments'])+1):
        data=deepcopy(original)
        data['assignments']=[shift for shift in data['assignments'] if shift['id'] not in released]
        for event in data['events']:
            if event['id'] not in plans: continue
            event['staffing']=deepcopy(plans[event['id']])
            if event['startDate'] in reduced and event['id'] not in custom_ids:
                existing=sum(str(a['eventId'])==str(event['id']) and a.get('role',people[str(a['personId'])]['role'])=='Mesero' for a in original['assignments'])
                req=requirements[event['id']]
                count=req['minimumWaiters'] if event['startDate'] in trimmed else max(req['minimumWaiters'],min(existing,req['preferredWaiters']))
                if event['startDate']<str(current_end): count=max(count,existing)
                next(n for n in event['staffing'] if n['role']=='Mesero')['count']=count
        try:
            ids={str(e['id']) for e in targets}
            data=prepare_week(data,reference,event_ids=ids,preserve_existing=True,minimum_by_event=requirements,runner_fallback=runner_fallback,waived_runners=waived_runners,event_window=(current_start,current_end))
            data=prepare_week(data,reference,event_ids=ids,minimum_by_event=requirements,preserve_rates=True,runner_fallback=runner_fallback,waived_runners=waived_runners,event_window=(next_start,next_end))
            break
        except ValueError as error:
            cause=error
            while cause.__cause__ is not None: cause=cause.__cause__
            if not isinstance(cause,InsufficientStaff): raise
            event=target_by_id[cause.event_id]
            day=event['startDate']
            if cause.role in STAFFING_PRIORITY[:5]:
                substitute=next((shift for shift in original['assignments']
                    if shift['role']=='Baños' and shift['id'] not in released and shift['id'] not in paid_shifts
                    and shift['eventId'] in target_by_id and target_by_id[shift['eventId']]['startDate']==day
                    and tuple(reporting_time(target_by_id[shift['eventId']])[key] for key in ('date','time'))>now
                    and people[shift['personId']]['active'] and cause.role in people[shift['personId']]['roles']),None)
                if substitute is not None:
                    released.add(substitute['id'])
                    continue
            if cause.role=='Garrotero' and day not in waived_runners:
                waived_runners.add(day)
                continue
            if cause.role!='Mesero' or cause.event_id in custom_ids: raise
            if day not in reduced: reduced.add(day)
            elif day not in trimmed: trimmed.add(day)
            elif day not in runner_fallback: runner_fallback.add(day)
            else:
                substitute=next((shift for shift in original['assignments']
                    if shift['role']=='Garrotero' and shift['id'] not in released and shift['id'] not in paid_shifts
                    and shift['eventId'] in target_by_id and target_by_id[shift['eventId']]['startDate']==day
                    and tuple(reporting_time(target_by_id[shift['eventId']])[key] for key in ('date','time'))>now
                    and people[shift['personId']]['active']),None)
                if substitute is None:
                    raise ValueError(str(error)+' No hay suficientes meseros ni atendiendo hasta 3 mesas por persona.') from error
                released.add(substitute['id'])
    else: raise ValueError('No se pudo completar el equipo sin exceder tres mesas por mesero.')
    # Si hay algún mesero libre tras cubrir los mínimos de todos los eventos,
    # se agrega de forma gradual para acercarse al reparto de dos mesas.
    candidates=sorted([e for e in targets if e['startDate'] in reduced and e['id'] not in custom_ids],key=lambda e:(e['startDate'],e['startTime'],e['casinoId']))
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
    # Se intenta cubrir Puerta y Poli antes de asignar otros puestos opcionales.
    upcoming=sorted(targets,key=lambda e:(e['startDate'],e['startTime'],e['casinoId']))
    for event in upcoming:
        event_id=event['id']
        planned=next(e['staffing'] for e in data['events'] if e['id']==event_id)
        covered={a['role'] for a in data['assignments'] if a['eventId']==event_id}
        security=[need for need in planned if need['role'] in {'Puerta','Poli'} and need['count'] and need['role'] not in covered]
        best=data
        for order in (security,security[::-1]) if len(security)==2 else (security,):
            attempt=data
            for need in order:
                try: attempt=assign_auto(attempt,event_id,need['role'],1,need['payCents'])
                except InsufficientStaff: continue
            if len(attempt['assignments'])>len(best['assignments']):
                best=attempt
            if len(best['assignments'])-len(data['assignments'])==len(security):
                break
        data=best

    # Los demás puestos opcionales y refuerzos se asignan si queda personal.
    for role in STAFFING_PRIORITY:
        if role=='Mesero': continue
        for event in upcoming:
            plan=next(e['staffing'] for e in data['events'] if e['id']==event['id'])
            need=next(need for need in plan if need['role']==role)
            missing=need['count']-sum(a['eventId']==event['id'] and a['role']==role for a in data['assignments'])
            for _ in range(missing):
                try: data=assign_auto(data,event['id'],role,1,need['payCents'])
                except InsufficientStaff: break
    return validate(data)

def prepare_envelopes_for_payment(snapshot,reference=None, *, period=None):
    """Prepara los sobres del periodo aunque el próximo equipo quede pendiente."""
    try:
        return prepare_envelopes(snapshot,reference,period=period),None
    except ValueError as error:
        next_week,following_week=period[2:] if period else week_window(reference)[1:]
        has_future_team=any(str(next_week)<=event['startDate']<str(following_week)
                            and not event.get('completed')
                            and event.get('details',{}).get('staffingMode')!='none'
                            for event in snapshot['events'])
        if not has_future_team:
            raise
        current=prepare_envelopes(snapshot,reference,current_week_only=True,period=period)
        warning=str(error).removesuffix(' No se guardó ningún cambio semanal.')
        return current,warning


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

def envelopes(data,reference=None, *, period=None):
    reference=date.fromisoformat(reference) if isinstance(reference,str) else reference or today()
    week_start,boundary,following=week_window(reference)
    start,end,next_start,next_end=period or (week_start,boundary,boundary,following)
    events={str(e['id']):e for e in data['events']};result=[]
    for person in sorted(data['personnel'],key=lambda p:(CASINOS.index(p['casino']),p['name'].casefold())):
        jobs=[];upcoming=[];this_week=[]
        for a in data['assignments']:
            if str(a['personId'])!=str(person['id']): continue
            e=events[str(a['eventId'])]
            if str(start)<=e['startDate']<str(end):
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

def payment_envelopes(data, reference=None, include_previous=False, *, period=None):
    """Vista de preparación y entrega. El saldo usa la paga guardada de cada turno."""
    start=period[0] if period else week_window(reference)[0]
    events={e['id']:e for e in data['events']}
    paid={}
    for payment in data['staffPayments']:
        key=payment['assignmentId']
        paid[key]=paid.get(key,0)+payment['amount']
    weeks=[start]
    if include_previous and not period:
        weeks.insert(0,start-timedelta(days=7))
    rows=[]
    for week in weeks:
        end=period[1] if period else week+timedelta(days=7)
        for row in envelopes(data,week,period=period):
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


def remember_prepared_envelopes(data, reference=None, *, period=None):
    start=period[0] if period else week_window(reference)[0]
    previous=str(start-timedelta(days=7))
    saved=[] if period else [item for item in data.get('preparedEnvelopes',[]) if item['week']==previous]
    for row in payment_envelopes(data,reference,period=period):
        if not row['amount']: continue
        jobs=[[j['assignment']['id'],j['assignment']['role'],j['balance'],
               j['event']['endDate'],j['event']['endTime'],j['event']['casinoId']] for j in row['jobs']]
        jobs.sort(key=lambda job:job[0])
        next_event=row['next']
        notice=[next_event[key] for key in ('id','startDate','startTime','casinoId','assignedRole')] if next_event else None
        signature=json.dumps([jobs,notice],ensure_ascii=False,separators=(',',':'))
        saved.append({'personId':row['person']['id'],'week':row['week'],'signature':signature})
    key='envelopesPreparedBlock' if period else 'envelopesPreparedWeek'
    return {**data,'preparedEnvelopes':saved,key:str(start)}


def envelopes_are_prepared(data, reference=None, *, period=None):
    if period:
        if 'envelopesPreparedBlock' in data:
            return data['envelopesPreparedBlock']==str(period[0])
        # A previously prepared calendar week cannot confirm a cross-week block.
        monday,boundary,_=week_window(period[0])
        return period[1]<=boundary and envelopes_are_prepared(data,monday)
    week=str(week_window(reference)[0])
    if 'envelopesPreparedWeek' in data:
        return data['envelopesPreparedWeek']==week
    return any(item['week']==week for item in data.get('preparedEnvelopes',[]))


def deliver_envelope(snapshot, person_id, week, reference=None, *, period=None):
    data=validate(snapshot)
    reference=reference or today()
    week=iso(week)
    row=next((row for row in payment_envelopes(data,reference,include_previous=True,period=period)
        if row['person']['id']==identifier(person_id) and row['week']==week),None)
    if not row or not row['amount']: raise ValueError('El sobre ya se entregó o no tiene saldo.')
    if not row['ready']: raise ValueError('Confirma los eventos trabajados antes de entregar el sobre.')
    for job in row['jobs']:
        if job['balance']:
            data['staffPayments'].append({'id':uid(),'assignmentId':job['assignment']['id'],
                'date':str(reference),'amount':job['balance'],'method':'Efectivo'})
    return validate(data)



def closed_events_export(data, reference=None):
    """Respaldo Calderón 2 de eventos antiguos liquidados y sus registros asociados."""
    cutoff=(reference or today())-timedelta(days=30)
    paid={}
    for payment in data['staffPayments']:
        key=payment['assignmentId']
        paid[key]=paid.get(key,0)+payment['amount']
    unpaid_events={shift['eventId'] for shift in data['assignments']
        if shift.get('attended',True) and shift['payCents']>paid.get(shift['id'],0)}
    result=empty_state()
    for event in data['events']:
        if not event['completed'] or event['endDate']>str(cutoff) or event['id'] in unpaid_events:
            continue
        price=pricing(event['details'])
        if price is None or price['total']!=sum(payment['amount'] for payment in event['payments']):
            continue
        result['events'].append(event)
    event_ids={event['id'] for event in result['events']}
    result['assignments']=[shift for shift in data['assignments'] if shift['eventId'] in event_ids]
    shift_ids={shift['id'] for shift in result['assignments']}
    person_ids={shift['personId'] for shift in result['assignments']}
    person_ids.update(person for shift in result['assignments'] for person in shift.get('replacedPersonIds',[]))
    result['personnel']=[person for person in data['personnel'] if person['id'] in person_ids]
    result['staffPayments']=[payment for payment in data['staffPayments'] if payment['assignmentId'] in shift_ids]
    return deepcopy(result)


def extract_closed_events(data, reference=None):
    archive=closed_events_export(data,reference)
    if not archive['events']: return data,archive
    event_ids={e['id'] for e in archive['events']}
    shift_ids={a['id'] for a in archive['assignments']}
    active={
        **data,
        'events':[e for e in data['events'] if e['id'] not in event_ids],
        'assignments':[a for a in data['assignments'] if a['id'] not in shift_ids],
        'staffPayments':[p for p in data['staffPayments'] if p['assignmentId'] not in shift_ids],
    }
    return active,archive

def envelope_groups(data,reference=None):
    """Un solo sobre por persona: último salón donde trabaja esta semana."""
    start,end,_=week_window(reference)
    rows=envelopes(data,reference)
    return [{'id':cid,'name':name,'events':[e for e in data['events'] if e['casinoId']==cid and str(start)<=e['startDate']<str(end)],'envelopes':[row for row in rows if row['jobs'] and row['deliveryEvent'] is not None and row['deliveryCasinoId']==cid]} for cid,name in enumerate(CASINOS,1)]

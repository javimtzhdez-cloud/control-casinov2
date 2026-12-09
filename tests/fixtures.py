"""Datos ficticios que se crean únicamente al ejecutar las pruebas."""
from datetime import date, timedelta

from backend import (
    CASINOS, FIXED_STAFF, OPTIONAL_STAFF, PAY_RATES, ROLES, assign_auto,
    empty_state, schedule, simulation_clock, staffing_requirements, today, uid,
    validate, week_window,
)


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


def replacement_case_data():
    """Escenario ficticio para cruces de madrugada, reemplazos y sobres."""
    data=empty_state()
    for key,name,role,casino in [
        ('titular','Persona titular','Baños','Esmeralda'),
        ('suplente','Persona suplente','Baños','Sophia'),
        ('cocina','Prueba Cocina','Cocina','Sophia'),
        ('barra','Prueba Barra','Barra','Sophia'),
        ('primer_turno','Prueba de un turno','DJ','Sophia'),
    ]:
        data['personnel'].append({'id':key,'name':name,'role':role,'casino':casino})
    for key,day,cid,hour in [
        ('primer_evento','2026-12-09',2,'20:30'),('segundo_evento','2026-12-10',2,'14:30'),
        ('tercer_evento','2026-12-11',1,'14:30'),('anakai_noche','2026-12-11',3,'19:30'),
        ('ultimo_evento','2026-12-12',3,'16:30'),('siguiente_evento','2026-12-17',1,'18:30'),
    ]:
        end,finish=schedule(day,hour)
        data['events'].append({'id':key,'casinoId':cid,'name':'Evento ficticio · '+CASINOS[cid-1],
            'type':'Posada','startDate':day,'startTime':hour,'endDate':end,'endTime':finish,
            'details':{'personas':'60'},'payments':[],'completed':False,'staffing':[]})
    for person,event,role in [
        ('titular','primer_evento','Baños'),('titular','segundo_evento','Barra'),
        ('titular','tercer_evento','Baños'),('titular','ultimo_evento','Baños'),
        ('titular','siguiente_evento','Baños'),('cocina','primer_evento','Cocina'),
        ('barra','primer_evento','Barra'),('primer_turno','primer_evento','DJ'),
    ]:
        data['assignments'].append({'id':uid(),'personId':person,'eventId':event,
            'role':role,'payCents':PAY_RATES[role]})
    return validate(data)

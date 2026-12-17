"""Adaptador de pruebas: ejecuta las mismas reglas Python que recibe la interfaz."""
import json
import sys
from backend import update_event_staffing,apply_event_edit,validate,assign_auto,envelopes,prepare_week,prepare_envelopes,remember_prepared_envelopes,deliver_envelope,replace_staff,envelopes_are_prepared,week_window
from printing import envelope_pdf,contract_pdf
import base64
req=json.load(sys.stdin);
if req.get('today'):
    import backend
    from datetime import date
    backend.today=lambda:date.fromisoformat(req['today'])
state=req['state'];rev=req['revision'];cmd=req['command']
from backend import simulation_clock
with simulation_clock(req.get('simulationDate')):
    try:
        if cmd['revision']!=rev:raise ValueError('Conflicto de revisión')
        if cmd['type']=='save':state=validate(cmd['snapshot']);rev+=1
        elif cmd['type']=='save_event':
            candidate=json.loads(json.dumps(state))
            event=next(e for e in candidate['events'] if e['id']==cmd['eventId'])
            apply_event_edit(event,cmd['event'])
            state=validate(candidate);rev+=1
        elif cmd['type']=='auto_assign':state=assign_auto(state,cmd['eventId'],cmd['role'],cmd['count'],cmd['payCents']);rev+=1
        elif cmd['type']=='save_staffing_plan':state=update_event_staffing(state,cmd['eventId'],cmd['mode'],cmd['quantities']);rev+=1
        elif cmd['type']=='prepare_envelopes':state=remember_prepared_envelopes(prepare_envelopes(state));rev+=1
        elif cmd['type']=='replace_staff':state=replace_staff(state,cmd['eventId'],cmd['assignmentId'],cmd['personId']);rev+=1
        elif cmd['type']=='deliver_envelope':state=deliver_envelope(state,cmd['personId'],cmd['week']);rev+=1
        elif cmd['type']=='prepare_week':state=prepare_week(state);rev+=1
        elif cmd['type']=='contract':
            pdf=contract_pdf(state,cmd['eventId'])
            print(json.dumps({'state':state,'revision':rev,'reply':{'id':cmd['id'],'ok':True,'contractPdf':base64.b64encode(pdf).decode(),'filename':'contrato.pdf'}}));sys.exit()
        elif cmd['type']=='pdf':
            if not envelopes_are_prepared(state):raise ValueError('Primero prepara los sobres de esta semana.')
            pdf=envelope_pdf(state)
            print(json.dumps({'state':state,'revision':rev,'reply':{'id':cmd['id'],'ok':True,'pdf':base64.b64encode(pdf).decode(),'filename':'sobres.pdf','week':str(week_window()[0])}}));sys.exit()
        print(json.dumps({'state':state,'revision':rev,'reply':{'id':cmd['id'],'ok':True,'message':'Guardado'}}))
    except (ValueError,TypeError,KeyError) as e:
        print(json.dumps({'state':state,'revision':rev,'reply':{'id':cmd['id'],'ok':False,'message':str(e)}}))

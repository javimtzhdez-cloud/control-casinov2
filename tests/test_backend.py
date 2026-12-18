import json
from copy import deepcopy
from datetime import date,timedelta
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import pytest
from pypdf import PdfReader
from backend import *
from storage import MemoryStore,Conflict
from printing import envelope_pdf


from tests.fixtures import demo_data, envelope_demo_data, replacement_case_data, ENVELOPE_DEMO_DAY

def fixture_state(): return demo_data()

def test_demo_validates_and_uses_all_casinos():
    s=fixture_state();assert len(s['personnel'])==40 and len(s['events'])==8
    assert {p['casino'] for p in s['personnel']}==set(CASINOS)
    assert validate(s)==s

@pytest.mark.parametrize('start,end,extra',[('18:00','23:00',0),('19:00','00:00',1),('22:00','03:00',1)])
def test_schedule(start,end,extra):
    d,t=schedule('2026-12-31',start);assert t==end and d==str(date(2026,12,31)+timedelta(days=extra))

@pytest.mark.parametrize('start',['22:01','23:59','24:00','wrong'])
def test_reject_late_times(start):
    with pytest.raises(ValueError):schedule('2026-11-28',start)

def test_prices_extras_and_exact_cents():
    d={'personas':'200','precioPersona':'300.15','carne':MEATS[3],'carne2':MEATS[4],'combinar':True,'extraGuarnicion':True}
    p=pricing(d);assert p['total']==6503000 and p['extra']==500000
    d['combinar']=False;d['carne']='Lomo natural';assert pricing(d)['total']==6203000
    with pytest.raises(ValueError):pricing(dict(d,precioPersona='1.999'))
    with pytest.raises(ValueError):pricing(dict(d,combinar=True,personas='199'))

def test_server_recomputes_tampered_total():
    s=fixture_state();s['events'][0]['totalCents']=1
    assert validate(s)['events'][0]['totalCents']==2500000

def test_client_payments_cannot_exceed_balance():
    s=fixture_state();e=s['events'][0]
    e['payments']=[{'id':uid(),'date':str(today()),'concept':'Apartado','amount':10000,'method':'Efectivo','note':''}]
    e['payments'].append({'id':uid(),'date':str(today()),'concept':'Abono','amount':e['totalCents'],'method':'Tarjeta','note':''})
    with pytest.raises(ValueError): validate(s)

def test_payroll_never_uses_customer_collections():
    s=fixture_state();f=today()+timedelta(days=(4-today().weekday())%7)
    before=sum(e['amount'] for e in envelopes(s,str(f)))
    s['events'][0]['payments']=[{'id':uid(),'date':str(today()),'concept':'Apartado','amount':100000,'method':'Tarjeta','note':''}]
    assert sum(e['amount'] for e in envelopes(validate(s),str(f)))==before

def test_duplicate_person_same_day_is_rejected():
    s=fixture_state();a=deepcopy(s['assignments'][0]);a['id']=uid();s['assignments'].append(a)
    with pytest.raises(ValueError,match='dos eventos'):validate(s)

def test_auto_assign_base_and_no_partial_insufficiency():
    s=empty_state();day=today()+timedelta(days=(5-today().weekday())%7 or 7);end,hour=schedule(str(day),'20:00')
    for i,casino in enumerate(CASINOS):s['personnel'].append({'id':uid(),'name':f'Test {i}','role':'Mesero','casino':casino})
    e={'id':uid(),'casinoId':2,'name':'Prueba','type':'Boda','startDate':str(day),'startTime':'20:00','endDate':end,'endTime':hour,'details':{},'payments':[],'completed':False}
    s['events'].append(e);s=validate(s)
    assigned=assign_auto(s,e['id'],'Mesero',1,50000);p=next(p for p in assigned['personnel'] if p['id']==assigned['assignments'][0]['personId']);assert p['casino']=='Sophia'
    before=deepcopy(s)
    with pytest.raises(ValueError): assign_auto(s,e['id'],'Mesero',8,50000)
    assert s==before

def test_legacy_payments_do_not_change_worked_event_pay_and_overpay_is_rejected():
    s=fixture_state();f=today()+timedelta(days=(4-today().weekday())%7)
    reference=s['events'][0]['startDate'];s['staffPayments'][0]['date']=reference
    row=next(r for r in envelopes(s,reference) if r['person']['id']==s['assignments'][0]['personId'])
    assert row['amount']==32000
    s['staffPayments'].append({'id':uid(),'assignmentId':s['assignments'][0]['id'],'date':str(today()),'amount':40001,'method':'Efectivo'})
    with pytest.raises(ValueError,match='supera'):validate(s)

def test_store_rollback_revision_and_idempotency():
    store=MemoryStore();s,rev=store.read();s['personnel'].append({'id':uid(),'name':'Ana','role':'DJ','casino':'Regina'})
    saved,new_rev=store.save(s,rev,'one');assert new_rev==1
    assert store.save(s,rev,'one')[1]==1
    with pytest.raises(Conflict):store.save(s,0,'two')
    bad=deepcopy(saved);bad['personnel'][0]['casino']='Unknown'
    with pytest.raises(ValueError):store.save(bad,1,'bad')
    assert store.read()[1]==1

def test_two_sessions_cannot_overwrite_each_other():
    store=MemoryStore();a,_=store.read();b,_=store.read()
    a['personnel'].append({'id':uid(),'name':'Ana','role':'DJ','casino':'Regina'})
    b['personnel'].append({'id':uid(),'name':'Beto','role':'Barra','casino':'Anakai'})
    def save(item):
        data,key=item
        try:store.save(data,0,key);return 1
        except Conflict:return 0
    with ThreadPoolExecutor(max_workers=2) as pool:assert sum(pool.map(save,[(a,'a'),(b,'b')]))==1
    assert len(store.read()[0]['personnel'])==1

def test_pdf_40_labels_and_backup_roundtrip():
    s=fixture_state();f=today()+timedelta(days=(4-today().weekday())%7)
    pdf=envelope_pdf(s,str(f));reader=PdfReader(BytesIO(pdf));assert len(reader.pages)>=4
    assert tuple(float(x) for x in reader.pages[0].mediabox)==(0,0,612,792)
    content=''.join(p.extract_text() for p in reader.pages)
    from backend import payment_envelopes
    expected={r['person']['name'] for r in payment_envelopes(s,f) if r['amount']}
    for person in s['personnel']:
        assert (person['name'] in content)==(person['name'] in expected)
    assert validate(json.loads(json.dumps(s)))==s

def test_week_is_monday_to_sunday():
    assert week_window('2026-12-31')==(date(2026,12,28),date(2027,1,4),date(2027,1,11))
    assert len(envelopes(fixture_state(),'2026-11-24'))==40


def test_new_week_requires_preparation_and_its_pdf_excludes_old_balances():
    data=remember_prepared_envelopes(prepare_envelopes(envelope_demo_data(),ENVELOPE_DEMO_DAY),ENVELOPE_DEMO_DAY)
    assert envelopes_are_prepared(data,ENVELOPE_DEMO_DAY)
    monday='2026-12-07'
    assert not envelopes_are_prepared(data,monday)
    assert any(row['amount'] for row in payment_envelopes(data,monday,include_previous=True) if row['week']!=monday)
    new_week=validate(remember_prepared_envelopes(data,monday),now=ENVELOPE_DEMO_DAY)
    assert envelopes_are_prepared(new_week,monday)
    content=''.join(page.extract_text() for page in PdfReader(BytesIO(envelope_pdf(new_week,monday))).pages)
    assert 'Semana 2' in content and 'Semana 1' not in content


def event_on(day,start='20:00',casino=1,name='Evento'):
    end,hour=schedule(day,start)
    return dict(id=uid(),casinoId=casino,name=name,type='Boda',startDate=day,startTime=start,endDate=end,endTime=hour,details={},payments=[],completed=False,staffing=[])


def test_envelope_block_crosses_monday_and_pays_after_each_persons_final_turn():
    saturday,sunday,monday,tuesday,thursday=(
        event_on(f'2026-12-{day}',name=name) for day,name in (
            ('12','Sábado'),('13','Domingo'),('14','Lunes'),('15','Martes'),('17','Jueves')))
    data=empty_state()
    data['events']=[saturday,sunday,monday,tuesday,thursday]
    data['personnel']=[
        dict(id='grupo',name='Varios turnos',casino='Esmeralda',role='Baños'),
        dict(id='solo',name='Un solo turno',casino='Esmeralda',role='Barra'),
    ]
    for person_id,role,events in (
        ('grupo','Baños',[saturday,sunday,tuesday,thursday]),
        ('solo','Barra',[saturday])):
        for event in events:
            data['assignments'].append(dict(id=uid(),personId=person_id,eventId=event['id'],role=role,payCents=25000))
    period=envelope_period(data,'2026-12-12')
    assert period==tuple(date(2026,12,day) for day in (12,16,17,18))
    assert envelope_period(data,'2026-12-14')==period
    assert envelope_period(data,'2026-12-16')==period  # El turno del martes termina de madrugada.
    assert envelope_period(data,'2026-12-17')[0]==date(2026,12,17)
    with simulation_clock('2026-12-13'):
        saturday['completed']=True
        data=remember_prepared_envelopes(validate(data),period=period)
        rows={row['person']['id']:row for row in payment_envelopes(data,period=period)}
        assert rows['grupo']['amount']==75000
        assert rows['grupo']['deliveryEvent']['id']==tuesday['id']
        assert rows['grupo']['next']['id']==thursday['id']
        assert rows['solo']['ready'] and not rows['grupo']['ready']
        with pytest.raises(ValueError,match='Confirma'):
            deliver_envelope(data,'grupo','2026-12-12',period=period)
        data=deliver_envelope(data,'solo','2026-12-12',period=period)
    with simulation_clock('2026-12-16'):
        for event in data['events']:
            if event['id'] in {sunday['id'],tuesday['id']}:
                event['completed']=True
        paid=deliver_envelope(data,'grupo','2026-12-12',period=period)
        assert sum(p['amount'] for p in paid['staffPayments'])==100000
    assert not envelopes_are_prepared(paid,period=envelope_period(paid,'2026-12-17'))

@pytest.mark.parametrize('second,allowed',[('08:59',False),('09:00',True),('09:01',True)])
def test_cleaning_gap_across_midnight(second,allowed):
    s=empty_state();s['events']=[event_on('2026-12-31','22:00'),event_on('2027-01-01',second)]
    if allowed: assert len(validate(s)['events'])==2
    else:
        with pytest.raises(ValueError,match='6 horas'):validate(s)

@pytest.mark.parametrize('second,allowed',[('16:59',False),('17:00',True)])
def test_cleaning_gap_same_day(second,allowed):
    s=empty_state();s['events']=[event_on('2027-01-01','06:00'),event_on('2027-01-01',second)]
    if allowed:validate(s)
    else:
        with pytest.raises(ValueError,match='6 horas'):validate(s)

def test_different_casinos_do_not_require_gap():
    s=empty_state();s['events']=[event_on('2027-01-01'),event_on('2027-01-01',casino=2)];validate(s)

def weekly_fixture():
    s=empty_state();s['personnel']=[dict(id='ana',name='Ana',role='Mesero',casino='Esmeralda')]
    for day in ['2026-11-10','2026-11-17','2026-11-20','2026-11-24','2026-12-01']:
        e=event_on(day);e['completed']=day<'2026-11-19';s['events'].append(e)
        s['assignments'].append(dict(id=uid(),eventId=e['id'],personId='ana',payCents=50000))
    s['staffPayments']=[dict(id=uid(),assignmentId=s['assignments'][1]['id'],date='2026-11-18',amount=12500,method='Efectivo')]
    return validate(s)

def test_weekly_envelope_pays_only_completed_week_one_and_lists_week_two():
    s=weekly_fixture();row=envelopes(s,'2026-11-19')[0]
    assert row['amount']==32000
    assert [j['event']['startDate'] for j in row['jobs']]==['2026-11-17']
    assert [e['startDate'] for e in row['upcoming']]==['2026-11-24']
    assert row['delivery']=='2026-11-21'

def test_weekly_preparation_is_idempotent_and_excludes_current_week():
    s=weekly_fixture();s['assignments']=[];s['staffPayments']=[]
    for e in s['events']:e['staffing']=[dict(role='Mesero',count=1,payCents=60000)]
    before=deepcopy(s);changed=prepare_week(s,'2026-11-19')
    assert s==before and len(changed['assignments'])==1
    assert changed['assignments'][0]['eventId']==s['events'][3]['id']
    assert prepare_week(changed,'2026-11-19')==changed

def test_weekly_preparation_rolls_back_if_second_event_lacks_staff():
    s=empty_state();s['personnel']=[dict(id='ana',name='Ana',role='Mesero',casino='Esmeralda')]
    for cid in [1,2]:
        e=event_on('2026-11-24',casino=cid);e['staffing']=[dict(role='Mesero',count=1,payCents=50000)];s['events'].append(e)
    before=deepcopy(s)
    with pytest.raises(ValueError,match='ningún cambio semanal'):prepare_week(s,'2026-11-19')
    assert s==before

def test_archived_people_keep_balances_and_are_not_auto_assigned():
    s=weekly_fixture();s['personnel'][0]['active']=False
    assert envelopes(validate(s),'2026-11-19')[0]['amount']==32000
    s['assignments']=s['assignments'][:2]
    with pytest.raises(ValueError,match='Faltan'):assign_auto(s,s['events'][3]['id'],'Mesero',1,50000)
    s['personnel']=[]
    with pytest.raises(ValueError,match='inexistente'):validate(s)

def test_edit_role_preserves_original_shift_role_and_pay():
    s=weekly_fixture();s['personnel'][0].update(name='Ana editada',role='DJ',roles=['DJ'],casino='Regina')
    changed=validate(s)
    assert changed['assignments'][0]['role']=='Mesero' and changed['assignments'][0]['payCents']==50000
    assert changed['personnel'][0]['name']=='Ana editada'

def test_contract_contains_saved_event_deposit_and_terms():
    from printing import contract_pdf
    s=fixture_state();e=s['events'][0];e['details']['contratante']='Cliente de prueba';e['details']['proveedor']='Prestador de prueba'
    e['payments']=[dict(id=uid(),date=str(today()),concept='Apartado',amount=100000,method='Efectivo',note='Recibo 1')]
    content=''.join(page.extract_text() for page in PdfReader(BytesIO(contract_pdf(validate(s),e['id']))).pages)
    for expected in ['Cliente de prueba','Esmeralda','Boda',e['startDate'],'8:00 p. m.','1:00 a. m.','Apartado recibido','$1,000.00','Cancelación','BORRADOR']:
        assert expected.casefold() in content.casefold()


def test_weekly_plan_updates_future_rate_but_preserves_paid_history():
    s=weekly_fixture();e=s['events'][3];e['staffing']=[dict(role='Mesero',count=1,payCents=70000)]
    out=prepare_week(s,'2026-11-19')
    assert out['assignments'][1]['payCents']==50000
    assert next(a for a in out['assignments'] if a['eventId']==e['id'])['payCents']==70000
    e['staffing'][0]['count']=0
    assert not any(a['eventId']==e['id'] for a in prepare_week(s,'2026-11-19')['assignments'])


def test_casino_handoff_uses_last_shift_not_base_and_no_duplicate_envelope():
    s=weekly_fixture();person=s['personnel'][0];person['casino']='Regina'
    s['assignments']=[a for a in s['assignments'] if a['eventId']!=s['events'][2]['id']]
    event=event_on('2026-11-18',casino=2);event['completed']=True;s['events'].append(event)
    s['assignments'].append(dict(id=uid(),eventId=event['id'],personId='ana',payCents=45000))
    s['personnel'].append(dict(id='mc',name='Maestro Sophia',role='Maestro de ceremonias',casino='Sophia'))
    s['assignments'].append(dict(id=uid(),eventId=event['id'],personId='mc',payCents=10000))
    groups=envelope_groups(validate(s),'2026-11-19')
    assert [g['name'] for g in groups]==CASINOS
    rows=[(g['id'],r) for g in groups for r in g['envelopes'] if r['person']['id']=='ana']
    assert len(rows)==1 and rows[0][0]==2
    row=rows[0][1];assert row['amount']==64000 and row['masters']==['Maestro Sophia']
    assert row['upcoming'][0]['startDate']=='2026-11-24'


def test_casino_lists_only_include_people_with_worked_week_one_events():
    s=weekly_fixture();job=s['assignments'][1]
    s['staffPayments'].append(dict(id=uid(),assignmentId=job['id'],date='2026-11-19',amount=37500,method='Efectivo'))
    groups=envelope_groups(validate(s),'2026-11-19')
    assert len(groups)==4
    assert sum(r['amount'] for g in groups for r in g['envelopes'])==32000
    assert any(g['events'] for g in groups)
    assert not any(g['events'] for g in envelope_groups(empty_state(),'2026-11-19'))


def test_prepare_button_on_tuesday_does_not_pay_scheduled_weekend_work():
    s=empty_state();s['personnel']=[dict(id='ana',name='Ana',role='Mesero',casino='Esmeralda'),dict(id='beto',name='Beto',role='DJ',casino='Sophia')]
    for day,role,cid in [('2026-11-20','Mesero',1),('2026-11-21','Mesero',1),('2026-11-27','Mesero',1),('2026-11-28','DJ',2)]:
        e=event_on(day,casino=cid);e['staffing']=[dict(role=role,count=1,payCents=50000)];s['events'].append(e)
    for e in s['events']:e['details']['personas']='20'
    add_fixed_team(s)
    for event in list(s['events']):
        if event['startDate'] in ['2026-11-20','2026-11-21']:
            for role,count in {**FIXED_STAFF,'Mesero':1}.items():s=assign_auto(s,event['id'],role,count,PAY_RATES[role])
    before=deepcopy(s);prepared=prepare_envelopes(s,'2026-11-17')
    assert s==before and len(prepared['assignments'])==32
    assert prepared['staffPayments']==[] and not any(e['completed'] for e in prepared['events'])
    ana=next(r for r in envelopes(prepared,'2026-11-17') if r['person']['id']=='ana')
    assert ana['amount']==0 and len(ana['jobs'])==0 and len(ana['upcoming'])==2
    assert ana['deliveryEvent']['startDate']=='2026-11-21'
    notice_ids={r['person']['id'] for r in weekly_notices(prepared,'2026-11-17')}
    assert {'ana','beto'}<=notice_ids
    assert all(not r['jobs'] for r in weekly_notices(prepared,'2026-11-17'))
    assert prepare_envelopes(prepared,'2026-11-17')==prepared
    assert sum(len(g['envelopes']) for g in envelope_groups(prepared,'2026-11-17'))==0
    for event in prepared['events']:
        if event['startDate'] in ['2026-11-20','2026-11-21']:event['completed']=True
    ana=next(r for r in envelopes(prepared,'2026-11-21') if r['person']['id']=='ana')
    assert ana['amount']==64000 and ana['eventCount']==2


def test_prepare_button_keeps_name_only_when_no_next_week_work():
    s=weekly_fixture();s['assignments']=[a for a in s['assignments'] if a['eventId']!=s['events'][3]['id']]
    row=next(r for g in envelope_groups(s,'2026-11-17') for r in g['envelopes'])
    assert row['upcoming']==[] and row['amount']==32000


def test_rotation_ignores_history_older_than_two_weeks():
    s=empty_state();s['personnel']=[dict(id='ana',name='Ana',role='Mesero',casino='Esmeralda'),dict(id='beto',name='Beto',role='Mesero',casino='Esmeralda')]
    for day,pid in [('2026-10-10','ana'),('2026-10-17','ana'),('2026-11-20','beto')]:
        e=event_on(day);s['events'].append(e);s['assignments'].append(dict(id=uid(),eventId=e['id'],personId=pid,payCents=50000))
    event=event_on('2026-11-27');s['events'].append(event)
    assigned=assign_auto(validate(s),event['id'],'Mesero',1,50000)
    assert assigned['assignments'][-1]['personId']=='ana'


def test_preparing_current_and_next_week_is_atomic_when_next_week_fails():
    s=empty_state();s['personnel']=[dict(id='ana',name='Ana',role='Mesero',casino='Esmeralda')]
    for day,role in [('2026-11-20','Mesero'),('2026-11-27','DJ')]:
        e=event_on(day);e['details']['personas']='20';e['staffing']=[dict(role=role,count=1,payCents=50000)];s['events'].append(e)
    add_fixed_team(s,2)
    s['personnel'].append(dict(id='ana2',name='Ana 2',role='Mesero',casino='Sophia'))
    djs=[p for p in s['personnel'] if p['role']=='DJ']
    s['personnel'].remove(djs[-1])
    extra=event_on('2026-11-27',casino=2);extra['details']['personas']='20';s['events'].append(extra)
    before=deepcopy(s)
    with pytest.raises(ValueError,match='DJ'):prepare_envelopes(s,'2026-11-17')
    assert s==before


def add_fixed_team(state,multiplier=1):
    for role,count in FIXED_STAFF.items():
        for i in range(count*multiplier):
            state['personnel'].append(dict(id=uid(),name=f'{role} {i}',role=role,casino='Esmeralda'))


@pytest.mark.parametrize('guests,tables,normal,minimum',[(10,1,1,1),(19,2,1,1),(30,3,1,1),(39,4,2,2),(45,5,2,2),(55,6,2,2),(60,6,3,2),(70,7,3,3),(75,8,3,3),(80,8,4,3),(100,10,5,4)])
def test_waiters_usually_two_tables_with_an_odd_table_and_cap_three(guests,tables,normal,minimum):
    req=staffing_requirements(guests)
    assert (req['tables'],req['preferredWaiters'],req['minimumWaiters'])==(tables,normal,minimum)
    assert req['Barra']==2 and req['Cocina']==2
    assert req['Maestro de ceremonias']==req['DJ']==req['Garrotero']==1
    assert not {'Baños','Poli','Puerta'}&req.keys()


def staff_scenario(guests,waiters,casinos=1):
    s=empty_state();add_fixed_team(s,casinos)
    for i in range(waiters):s['personnel'].append(dict(id=uid(),name=f'Mesero {i}',role='Mesero',casino=CASINOS[i%4]))
    for cid in range(1,casinos+1):
        e=event_on('2026-11-27',casino=cid);e['details']['personas']=str(guests)
        # A plan with zero staff must never bypass mandatory counts.
        e['staffing']=[dict(role=r,count=0,payCents=60000) for r in ROLES];s['events'].append(e)
    return s


def test_required_positions_override_a_plan_with_zero_staff():
    s=staff_scenario(45,2);out=prepare_envelopes(s,'2026-11-17')
    counts={r:sum(a['role']==r for a in out['assignments']) for r in ROLES}
    assert counts=={'Mesero':2,'Maestro de ceremonias':1,'DJ':1,'Cocina':2,'Baños':0,'Poli':0,'Puerta':0,'Barra':2,'Garrotero':1}
    assert all(a['payCents']==PAY_RATES[a['role']] for a in out['assignments'])
    assert prepare_envelopes(out,'2026-11-17')==out


def test_waiter_shortage_falls_back_to_three_tables_per_person():
    s=staff_scenario(60,2);out=prepare_envelopes(s,'2026-11-17')
    assert sum(a['role']=='Mesero' for a in out['assignments'])==2
    assert next(n for n in out['events'][0]['staffing'] if n['role']=='Mesero')['count']==2
    assert prepare_envelopes(out,'2026-11-17')==out


def test_shortage_does_not_exceed_three_tables_or_save_partial_work():
    s=staff_scenario(45,1)
    s['personnel']=[person for person in s['personnel'] if person['role']!='Garrotero']
    before=deepcopy(s)
    with pytest.raises(ValueError,match='3 mesas'):prepare_envelopes(s,'2026-11-17')
    assert s==before


def test_reduces_a_day_to_cover_both_casinos_before_adding_extra_waiters():
    s=staff_scenario(60,4,casinos=2);out=prepare_envelopes(s,'2026-11-17')
    for event in out['events']:
        assert sum(a['role']=='Mesero' and a['eventId']==event['id'] for a in out['assignments'])==2
    assert prepare_envelopes(out,'2026-11-17')==out


def test_allocates_remaining_waiters_without_stealing_another_casinos_minimum():
    s=staff_scenario(60,7,casinos=3);out=prepare_envelopes(s,'2026-11-17')
    counts=[sum(a['role']=='Mesero' and a['eventId']==e['id'] for a in out['assignments']) for e in out['events']]
    assert sorted(counts)==[2,2,3]
    assert prepare_envelopes(out,'2026-11-17')==out


@pytest.mark.parametrize('missing',['Cocina','Barra','Garrotero','DJ','Maestro de ceremonias'])
def test_missing_fixed_role_never_uses_waiter_fallback_to_ignore_it(missing):
    s=staff_scenario(60,3);s['personnel']=[p for p in s['personnel'] if p['role']!=missing]
    before=deepcopy(s)
    with pytest.raises(ValueError,match=missing):prepare_envelopes(s,'2026-11-17')
    assert s==before


def test_event_requires_guest_count_before_automatic_staffing():
    s=staff_scenario(45,2);s['events'][0]['details']={}
    with pytest.raises(ValueError,match='número de personas'):prepare_envelopes(s,'2026-11-17')


def test_fixed_rates_for_every_role_and_garrotero_is_supported():
    s=staff_scenario(20,1)
    for role in ['Baños','Poli','Puerta']:
        s['personnel'].append(dict(id=uid(),name=role+' de prueba',role=role,casino='Esmeralda'))
        next(n for n in s['events'][0]['staffing'] if n['role']==role)['count']=1
    prepared=prepare_envelopes(s,'2026-11-17')
    assert len(prepared['assignments'])==11
    assert {a['role'] for a in prepared['assignments']}==set(ROLES)
    for shift in prepared['assignments']:assert shift['payCents']==PAY_RATES[shift['role']]
    assert sum(a['payCents'] for a in prepared['assignments'])==374000
    assert all(row['eventCount']==0 for row in envelopes(prepared,'2026-11-27'))
    prepared['events'][0]['completed']=True
    assert all(row['eventCount']==1 for row in envelopes(prepared,'2026-11-27'))


def test_worked_week_one_amount_ignores_legacy_advances_and_preserves_history():
    s=weekly_fixture();add_fixed_team(s)
    for event in s['events']:event['details']['personas']='20'
    payments=deepcopy(s['staffPayments'])
    old_turn=deepcopy(s['assignments'][0])
    prepared=prepare_envelopes(s,'2026-11-19')
    row=next(r for r in envelopes(prepared,'2026-11-19') if r['person']['id']=='ana')
    assert row['amount']==32000 and row['eventCount']==1
    assert [j['earnedCents'] for j in row['jobs']]==[32000]
    assert prepared['staffPayments']==payments
    assert prepared['assignments'][0]==old_turn
    assert prepare_envelopes(prepared,'2026-11-19')==prepared


def test_new_rates_preserve_already_delivered_payments():
    s=weekly_fixture();add_fixed_team(s)
    for event in s['events']:event['details']['personas']='20'
    shift=s['assignments'][1]
    s['staffPayments'].append(dict(id=uid(),assignmentId=shift['id'],date='2026-11-19',amount=37500,method='Efectivo'))
    prepared=prepare_envelopes(s,'2026-11-19')
    assert next(a for a in prepared['assignments'] if a['id']==shift['id'])['payCents']==50000
    row=next(r for r in envelopes(prepared,'2026-11-19') if r['person']['id']=='ana')
    assert row['amount']==32000 and row['eventCount']==1
    assert len(prepared['staffPayments'])==2


def test_worksheet_leaves_legacy_staff_payment_records_unchanged():
    s=weekly_fixture();add_fixed_team(s)
    for event in s['events']:event['details']['personas']='20'
    s['staffPayments'][0]['amount']=40000
    before=deepcopy(s)
    prepared=prepare_envelopes(s,'2026-11-19')
    assert prepared['staffPayments']==before['staffPayments']
    assert next(r for r in envelopes(prepared,'2026-11-19') if r['person']['id']=='ana')['amount']==32000
    assert s==before


def real_envelope_example():
    s=empty_state();s['personnel']=[dict(id='javi',name='Javi',role='Mesero',casino='Esmeralda')]
    for day,casino,done in [('2026-11-07',4,True),('2026-11-14',2,True),('2026-11-15',2,True),('2026-11-21',3,False),('2026-11-22',3,False)]:
        e=event_on(day,casino=casino);e['details']=dict(personas='20',precioPersona='250');e['completed']=done;s['events'].append(e)
        s['assignments'].append(dict(id=uid(),personId='javi',eventId=e['id'],payCents=32000))
    return validate(s)


def test_user_example_week_one_pays_640_and_week_two_is_only_instructions():
    s=real_envelope_example();row=envelopes(s,'2026-11-15')[0]
    assert row['amount']==64000 and row['eventCount']==2
    assert [j['event']['startDate'] for j in row['jobs']]==['2026-11-14','2026-11-15']
    assert [(e['startDate'],e['casinoId']) for e in row['upcoming']]==[('2026-11-21',3),('2026-11-22',3)]
    assert row['deliveryCasinoId']==2
    for event in s['events']:
        if event['startDate'] in ['2026-11-21','2026-11-22']:event['completed']=True
    next_week=envelopes(validate(s),'2026-11-22')[0]
    assert next_week['amount']==64000 and next_week['eventCount']==2
    assert next_week['deliveryCasinoId']==3 and next_week['upcoming']==[]


def test_clients_deposits_and_settlements_never_change_staff_envelope():
    s=real_envelope_example();before=envelopes(s,'2026-11-15')[0]['amount']
    first=s['events'][1];second=s['events'][2]
    first['payments']=[dict(id=uid(),date='2026-11-14',concept='Apartado',amount=100000,method='Transferencia',note='Pago del cliente')]
    second['payments']=[dict(id=uid(),date='2026-11-15',concept='Liquidación',amount=500000,method='Efectivo',note='Pago del cliente')]
    assert envelopes(validate(s),'2026-11-15')[0]['amount']==before==64000


def test_saturday_demo_starts_with_week_one_and_unassigned_next_week():
    data=envelope_demo_data()
    assert len(data['personnel'])==40 and len(data['events'])==3
    current=data['events'][0]
    assert current['startDate']=='2026-12-05' and current['casinoId']==1 and current['completed']
    assert [e['startDate'] for e in data['events'][1:]]==['2026-12-12','2026-12-13']
    assert not any(a['eventId'] in {e['id'] for e in data['events'][1:]} for a in data['assignments'])
    groups=envelope_groups(data,'2026-12-05')
    assert [len(g['envelopes']) for g in groups]==[12,0,0,0]
    assert sum(r['amount'] for g in groups for r in g['envelopes'])==406000


def test_demo_button_assigns_only_week_two_and_preserves_week_one():
    original=envelope_demo_data();current=original['events'][0];event_before=deepcopy(current)
    shifts_before=deepcopy(original['assignments'])
    with simulation_clock(ENVELOPE_DEMO_DAY):
        prepared=prepare_envelopes(original)
        assert len(prepared['assignments'])==38
        assert prepared['events'][0]==event_before
        assert [a for a in prepared['assignments'] if a['eventId']==current['id']]==shifts_before
        for event in prepared['events'][1:]:
            counts={r:sum(a['eventId']==event['id'] and a['role']==r for a in prepared['assignments']) for r in ROLES}
            assert counts=={'Mesero':5,'Maestro de ceremonias':1,'DJ':0,'Cocina':2,'Baños':1,'Poli':1,'Puerta':1,'Barra':1,'Garrotero':1}
        rows=envelopes(prepared)
        mc=next(r for r in rows if r['person']['role']=='Maestro de ceremonias')
        assert mc['amount']==50000 and mc['eventCount']==1 and len(mc['upcoming'])==2
        assert weekly_notices(prepared)
        assert all(not row['jobs'] for row in weekly_notices(prepared))
        assert prepare_envelopes(prepared)==prepared


def test_simulation_clock_is_scoped_and_does_not_weaken_normal_future_guard():
    from storage import MemoryStore
    actual=today();future=actual+timedelta(days=30)
    s=empty_state();event=event_on(str(future),start='18:00');event['completed']=True;s['events'].append(event)
    with simulation_clock(future):
        assert today()==future
        validate(s)
    assert today()==actual
    with pytest.raises(ValueError,match='futuro'):validate(s)
    simulated=MemoryStore(s,simulation_date=future)
    assert simulated.read()[0]['events'][0]['completed']
    with pytest.raises(ValueError,match='futuro'):MemoryStore(s)


@pytest.mark.parametrize('day,hour,expected',[
 ('2026-12-12','18:30',{'date':'2026-12-12','time':'17:00'}),
 ('2027-01-01','00:30',{'date':'2026-12-31','time':'23:00'})])
def test_reporting_time_uses_citation_and_keeps_event(day,hour,expected):
    event={'startDate':day,'startTime':hour};before=deepcopy(event)
    assert reporting_time(event)==expected
    assert event==before

def test_multiple_roles_legacy_validation_and_per_shift_wages():
    with simulation_clock(ENVELOPE_DEMO_DAY):
        s=envelope_demo_data();person=s['personnel'][0]
        person['role']='Barra';person['roles']=['Barra','Baños']
        s['assignments']=[];s['events']=[s['events'][0]]
        first=s['events'][0];first['completed']=False
        second=deepcopy(first);second.update(id=uid(),startDate='2026-12-04',endDate='2026-12-04')
        s['events'].append(second)
        for other in s['personnel']:
            if other['id']!=person['id']: other['active']=False
        s=assign_auto(validate(s),first['id'],'Barra',1,35000)
        # Only the same employee can cover this second role.
        for other in s['personnel']:
            if other['id']!=person['id']: other['active']=False
        s=assign_auto(s,second['id'],'Baños',1,25000)
        for e in s['events']: e['completed']=True
        row=next(r for r in envelopes(validate(s),'2026-12-05') if r['person']['id']==person['id'])
        assert row['amount']==60000 and row['eventCount']==2
        assert {j['assignment']['role'] for j in row['jobs']}=={'Barra','Baños'}
        legacy=deepcopy(s);legacy['personnel'][0].pop('roles')
        assert validate(legacy)['personnel'][0]['roles']==['Barra']
        s['personnel'][0]['roles']=['Barra','Limpieza']
        with pytest.raises(ValueError,match='Roles'): validate(s)

def test_upcoming_notices_have_citation_and_actual_assigned_role():
    with simulation_clock(ENVELOPE_DEMO_DAY):
        s=prepare_envelopes(envelope_demo_data(),'2026-12-05')
        row=next(r for r in envelopes(s,'2026-12-05') if r['person']['role']=='Maestro de ceremonias')
        assert [e['callTime'] for e in row['upcoming']]==['17:00','16:00']
        assert all(e['assignedRole']=='Maestro de ceremonias' for e in row['upcoming'])


def test_prepare_includes_tomorrow_current_week_and_notices_without_future_pay():
    with simulation_clock('2026-12-05'):
        s=envelope_demo_data();event=s['events'][0]
        event.update(startDate='2026-12-06',endDate='2026-12-06',completed=False)
        s['events']=[event];s['assignments']=[];before=deepcopy(s)
        out=prepare_envelopes(s,'2026-12-05')
        assert len(out['assignments'])==12 and s==before
        assert prepare_envelopes(out,'2026-12-05')==out
        assert not any(r['jobs'] for r in envelopes(out,'2026-12-05'))
        notices=weekly_notices(out,'2026-12-05')
        assert len(notices)==12
        assert all(r['upcoming'][0]['callTime']=='16:30' for r in notices)
    with simulation_clock('2026-12-06'):
        out['events'][0]['completed']=True
        assert sum(r['amount'] for r in envelopes(out,'2026-12-06'))==406000
        assert not weekly_notices(out,'2026-12-06')


def test_current_week_existing_turn_is_kept_and_past_unconfirmed_is_not_assigned():
    with simulation_clock('2026-12-05'):
        s=envelope_demo_data();event=s['events'][0]
        event.update(startDate='2026-12-06',endDate='2026-12-06',completed=False)
        s['events']=[event];shifts=deepcopy(s['assignments'])
        old=deepcopy(event);old.update(id=uid(),startDate='2026-12-04',endDate='2026-12-04')
        s['events'].append(old)
        out=prepare_envelopes(s,'2026-12-05')
        assert out['assignments']==shifts
        assert not any(a['eventId']==old['id'] for a in out['assignments'])


def test_optional_staff_can_be_missing_even_when_requested():
    source=staff_scenario(20,1)
    for need in source['events'][0]['staffing']:
        if need['role'] in {'Baños','Poli','Puerta'}: need['count']=2
    result=prepare_envelopes(source,'2026-11-17')
    roles=[a['role'] for a in result['assignments']]
    assert roles.count('Cocina')==2
    assert not {'Baños','Poli','Puerta'}&set(roles)
    assert prepare_envelopes(result,'2026-11-17')==result


@pytest.mark.parametrize('guests,garroteros',[(1,1),(100,1),(150,1),(151,2),(200,2),(300,2),(301,3)])
def test_one_garrotero_per_150_guests(guests,garroteros):
    assert staffing_requirements(guests)['Garrotero']==garroteros
    if guests==151:
        source=staff_scenario(guests,7)
        source['personnel'].append(dict(id=uid(),name='Refuerzo garrotero',role='Garrotero',casino='Sophia'))
        assigned=prepare_envelopes(source,'2026-11-17')
        assert sum(a['role']=='Garrotero' for a in assigned['assignments'])==2


@pytest.mark.parametrize('casinos,cooks',[(1,2),(2,2),(3,1),(4,1)])
def test_kitchen_allocation_by_simultaneous_events(casinos,cooks):
    source=staff_scenario(20,casinos,casinos)
    cook_ids=set([p['id'] for p in source['personnel'] if p['role']=='Cocina'][:casinos*cooks])
    source['personnel']=[p for p in source['personnel'] if p['role']!='Cocina' or p['id'] in cook_ids]
    assigned=prepare_envelopes(source,'2026-11-17')
    for event in assigned['events']:
        assert sum(a['role']=='Cocina' and a['eventId']==event['id'] for a in assigned['assignments'])==cooks
    assert prepare_envelopes(assigned,'2026-11-17')==assigned


def test_kitchen_overlap_is_actual_time_across_midnight():
    from backend import events_sharing_kitchen
    a=event_on('2026-11-26','22:00',1)
    b=event_on('2026-11-27','01:00',2)
    adjacent=event_on('2026-11-27','03:00',3)
    common=event_on('2026-11-27','02:59',4)
    assert events_sharing_kitchen([a,b,adjacent])==set()
    assert events_sharing_kitchen([a,b,common])=={e['id'] for e in (a,b,common)}


def test_envelope_pays_after_last_shift_and_respects_attendance():
    from backend import payment_envelopes, deliver_envelope, remember_prepared_envelopes, simulation_clock
    data=replacement_case_data()
    data=remember_prepared_envelopes(data,'2026-12-08')
    javier=next(p for p in data['personnel'] if p['name']=='Persona titular')
    def envelope(snapshot):
        return next(r for r in payment_envelopes(snapshot,'2026-12-12') if r['person']['id']==javier['id'])
    row=envelope(data)
    assert (row['amount'],row['delivery'],row['deliveryEvent']['endTime'],row['deliveryCasinoId'])==(110000,'2026-12-12','21:30',3)
    assert [j['assignment']['role'] for j in row['jobs']]==['Baños','Barra','Baños','Baños']
    assert row['next']['startDate']=='2026-12-17'
    assert not row['ready']
    first=next(r for r in payment_envelopes(data,'2026-12-08') if r['person']['id']=='primer_turno')
    assert (len(first['jobs']),first['amount'],first['delivery'],first['deliveryEvent']['endTime'])==(1,50000,'2026-12-10','01:30')
    assert not first['ready']
    with simulation_clock('2026-12-11'):
        with pytest.raises(ValueError,match='Confirma'):deliver_envelope(data,javier['id'],row['week'])
    with simulation_clock('2026-12-12'):
        job_ids={j['event']['id'] for j in row['jobs']}
        for event in data['events']:
            if event['id'] in job_ids:event['completed']=True
        row['jobs'][1]['assignment']['attended']=False
        ready=envelope(validate(data))
        assert ready['ready'] and ready['amount']==75000
        paid=deliver_envelope(data,javier['id'],row['week'])
        assert sum(p['amount'] for p in paid['staffPayments'])==75000
        assert envelope(paid)['amount']==0
        with pytest.raises(ValueError,match='ya se entregó'):deliver_envelope(paid,javier['id'],row['week'])


def test_replace_staff_preserves_role_and_recalculates_envelopes_without_attendance():
    from backend import replace_staff, payment_envelopes, simulation_clock
    with simulation_clock('2026-12-08'):
        data=replacement_case_data()
        javier=next(p for p in data['personnel'] if p['name']=='Persona titular')
        ernesto=next(p for p in data['personnel'] if p['name']=='Persona suplente')
        shift=next(a for a in data['assignments'] if a['personId']==javier['id'])
        wrong_role=next(p for p in data['personnel'] if p['role']=='Cocina')
        with pytest.raises(ValueError,match='cubrir este puesto'):
            replace_staff(data,shift['eventId'],shift['id'],wrong_role['id'])
        occupied=next(a for a in data['assignments'] if a['eventId']==shift['eventId'] and a['role']=='Barra')
        busy=next(p for p in data['personnel'] if p['id']==occupied['personId'])
        busy['roles']=list(set(busy['roles']+[shift['role']]))
        with pytest.raises(ValueError,match='ya tiene un turno'):
            replace_staff(data,shift['eventId'],shift['id'],occupied['personId'])
        changed=replace_staff(data,shift['eventId'],shift['id'],ernesto['id'])
        rows={r['person']['id']:r for r in payment_envelopes(changed)}
        assert rows[javier['id']]['amount']==85000
        replacement=next(j for j in rows[ernesto['id']]['jobs'] if j['event']['id']==shift['eventId'])
        assert replacement['balance']==25000 and replacement['assignment']['role']=='Baños'
        assert replacement['assignment']['replacedPersonIds']==[javier['id']]
        assert 'attended' not in replacement['assignment']


def test_closed_events_export_keeps_only_old_settled_events_and_linked_records():
    from backend import closed_events_export, state_character_count, STATE_CHARACTER_LIMIT

    reference=date(2026,12,9)
    cutoff=str(reference-timedelta(days=30))
    state=empty_state()
    state['personnel']=[dict(id='paid_worker',name='Trabajador ficticio',role='Mesero',casino='Esmeralda'),
                        dict(id='unused_worker',name='Sin turnos',role='Mesero',casino='Sophia')]
    cases=[
        ('eligible',cutoff,True,'100',10000,'fully_paid','12:00'),
        ('open','2026-11-03',False,'100',10000,'no_shift','12:00'),
        ('recent','2026-11-25',True,'100',10000,'no_shift','12:00'),
        ('client_unpaid','2026-11-04',True,'100',5000,'no_shift','12:00'),
        ('staff_unpaid','2026-11-05',True,'100',10000,'partially_paid','12:00'),
        ('unknown_price','2026-11-06',True,'',0,'no_shift','12:00'),
        ('ends_after_cutoff',cutoff,True,'0',0,'no_shift','22:00'),
    ]
    for name,day,done,price,paid,staff,start in cases:
        e=event_on(day,start=start,casino=2 if name=='ends_after_cutoff' else 1,name=name)
        e.update(completed=done,details=dict(personas='1',precioPersona=price))
        if paid:
            e['payments']=[dict(id=uid(),date=day,concept='Abono',amount=paid,method='Efectivo')]
        state['events'].append(e)
        if staff!='no_shift':
            shift_id=uid()
            state['assignments'].append(dict(id=shift_id,eventId=e['id'],personId='paid_worker',role='Mesero',payCents=32000))
            state['staffPayments'].append(dict(id=uid(),assignmentId=shift_id,date=day,
                amount=32000 if staff=='fully_paid' else 10000,method='Efectivo'))
    with simulation_clock(reference):
        snapshot=validate(state)
        before=deepcopy(snapshot)
        exported=closed_events_export(snapshot)
        assert [event['name'] for event in exported['events']]==['eligible']
        assert [person['id'] for person in exported['personnel']]==['paid_worker']
        assert [payment['amount'] for payment in exported['staffPayments']]==[32000]
        assert validate(exported)==exported and snapshot==before
        assert 0<state_character_count(exported)<state_character_count(snapshot)<STATE_CHARACTER_LIMIT
        from storage import MemoryStore
        store=MemoryStore(snapshot,simulation_date=reference)
        assert store.archive_closed_events(0,'admin')==(snapshot,0)
        assert not store.list_archives()
        enabled,revision=store.save({**snapshot,'archiveEnabled':True},0,'enable_archives','admin')
        assert store.archive_closed_events(0,'encargado1')==(enabled,revision)
        active,new_revision=store.archive_closed_events(revision,'encargado1')
        assert new_revision==revision+1
        assert {event['name'] for event in active['events']}=={case[0] for case in cases if case[0]!='eligible'}
        assert active['personnel']==enabled['personnel']
        assert [p['amount'] for p in active['staffPayments']]==[10000]
        assert state_character_count(active)<state_character_count(enabled)
        (archive_id,archive_day,count),=store.list_archives()
        assert (archive_day,count)==(str(reference),1)
        assert store.read_archive(archive_id)==exported
        assert store.archive_closed_events(new_revision,'admin')==(active,new_revision)
        assert len(store.list_archives())==1



def test_configured_role_rates_apply_only_to_new_shifts_and_survive_a_replacement():
    from backend import replace_staff, staff_pay_rates, update_staff_pay_rates, payment_envelopes

    future=staff_scenario(20,1)
    with simulation_clock('2026-11-17'):
        existing=prepare_envelopes(future)
        first_event=existing['events'][0]['id']
        old=next(a for a in existing['assignments'] if a['eventId']==first_event and a['role']=='Mesero')
        second=event_on('2026-11-28',name='Evento ficticio sin asignar')
        second['details']['personas']='20'
        existing['events'].append(second)
        updated=update_staff_pay_rates(existing,{'Mesero':40550})
        repeated=prepare_envelopes(updated)
        assert staff_pay_rates(repeated)['Mesero']==40550
        assert next(a for a in repeated['assignments'] if a['id']==old['id'])['payCents']==32000
        assert next(a for a in repeated['assignments'] if a['eventId']==second['id'] and a['role']=='Mesero')['payCents']==40550
        assert prepare_envelopes(repeated)==repeated
        with pytest.raises(ValueError):update_staff_pay_rates(repeated,{'Mesero':-1})
    with simulation_clock('2026-12-08'):
        data=update_staff_pay_rates(replacement_case_data(),{'Baños':45000})
        first=next(a for a in data['assignments'] if a['personId']=='titular')
        changed=replace_staff(data,first['eventId'],first['id'],'suplente')
        row=next(r for r in payment_envelopes(changed) if r['person']['id']=='suplente')
        assert row['amount']==25000


def test_directory_import_preserves_existing_records_and_skips_duplicates_and_conflicts():
    from backend import prepare_directory_import
    existing=empty_state()
    existing['personnel']=[dict(id='staff_1',name='Áron',role='Garrotero',casino='Esmeralda')]
    existing['events']=[event_on('2026-12-11','18:00',1,name='Reserva vigente')]
    incoming=empty_state()
    incoming['personnel']=[dict(id='other_1',name='Aaron Pérez',role='Mesero',casino='Regina'),
                          dict(id='other_2',name='Rosa Núñez',role='Cocina',casino='Sophia')]
    incoming['events']=[event_on('2026-12-11','15:00',1,name='Posada en conflicto'),
                        event_on('2026-12-11','20:00',2,name='Evento nuevo')]
    existing=validate(existing)
    before=deepcopy(existing)
    merged,report=prepare_directory_import(existing,incoming)
    assert existing==before
    assert report['eventsAdded']==report['personnelAdded']==1
    assert len(report['review'])==2
    assert merged['personnel'][0]==before['personnel'][0]
    assert merged['events'][0]==before['events'][0]
    assert {event['name'] for event in merged['events']}=={'Reserva vigente','Evento nuevo'}
    repeated,report=prepare_directory_import(merged,incoming)
    assert repeated==merged
    assert report['eventsAdded']==report['personnelAdded']==0



def test_directory_replacement_keeps_settings_and_rejects_a_conflicting_batch():
    from backend import prepare_directory_replacement
    old=empty_state()
    old['personnel']=[dict(id='old_person',name='Ana Torres',role='Cocina',casino='Regina')]
    old['events']=[event_on('2026-12-11','18:00',1,name='Evento anterior')]
    old['payRates']={'Cocina':80000}
    old['archiveEnabled']=True
    batch=empty_state()
    batch['personnel']=[dict(id='new_person',name='Ana Torres',role='DJ',casino='Sophia'),
                        dict(id='new_short',name='Ana',role='Cocina',casino='Sophia')]
    batch['events']=[event_on('2026-12-11','15:00',1,name='Posada')]
    replacement=prepare_directory_replacement(old,batch)
    assert [event['name'] for event in replacement['events']]==['Posada']
    assert [person['role'] for person in replacement['personnel']]==['DJ','Cocina']
    assert replacement['payRates']==old['payRates']
    assert replacement['archiveEnabled']
    assert old['events'][0]['name']=='Evento anterior'
    batch['events'].append(event_on('2026-12-11','18:00',1,name='En conflicto'))
    with pytest.raises(ValueError,match='6 horas'):
        prepare_directory_replacement(old,batch)


@pytest.mark.parametrize('casino_id',[3,4])
@pytest.mark.parametrize('reference',['2026-11-17','2026-11-23'])
def test_anakai_and_regina_ignore_old_dj_staffing_targets(casino_id,reference):
    state=staff_scenario(20,1)
    event=state['events'][0]
    event['casinoId']=casino_id
    next(need for need in event['staffing'] if need['role']=='DJ')['count']=1
    prepared=prepare_envelopes(state,reference)
    assert not any(shift['role']=='DJ' for shift in prepared['assignments'])
    assert next(need for need in prepared['events'][0]['staffing'] if need['role']=='DJ')['count']==0


def test_regina_keeps_an_existing_dj_shift_and_its_rate():
    state=staff_scenario(20,1)
    event=state['events'][0]
    event['casinoId']=4
    state=assign_auto(state,event['id'],'DJ',1,45000)
    existing=next(shift for shift in state['assignments'] if shift['role']=='DJ')
    prepared=prepare_envelopes(state,'2026-11-17')
    assert [shift for shift in prepared['assignments'] if shift['role']=='DJ']==[existing]


@pytest.mark.parametrize('role',['Puerta','Poli'])
def test_one_available_security_role_is_enough(role):
    state=staff_scenario(20,1)
    state['events'][0]['staffing']=[]
    state['personnel'].append(dict(id=uid(),name='Personal de seguridad',role=role,casino='Esmeralda'))
    prepared=prepare_envelopes(state,'2026-11-17')
    assert [shift['role'] for shift in prepared['assignments'] if shift['role'] in {'Puerta','Poli'}]==[role]


def test_security_uses_both_roles_when_a_flexible_worker_can_fill_the_gap():
    state=staff_scenario(20,1)
    state['events'][0]['staffing']=[]
    state['personnel'].extend([
        dict(id='flexible',name='Ana',role='Poli',roles=['Poli','Puerta'],casino='Esmeralda'),
        dict(id='vigilante',name='Bruno',role='Poli',casino='Sophia'),
    ])
    prepared=prepare_envelopes(state,'2026-11-17')
    assert {shift['role']:shift['personId'] for shift in prepared['assignments'] if shift['role'] in {'Puerta','Poli'}}=={
        'Puerta':'flexible','Poli':'vigilante',
    }


def test_envelopes_skip_an_event_without_venue_staff_but_prepare_the_other_events():
    state=staff_scenario(20,1)
    exempt=event_on('2026-11-27',casino=2,name='Evento con equipo externo')
    exempt['details']['staffingMode']='none'
    state['events'].append(exempt)
    prepared=prepare_envelopes(state,'2026-11-17')
    assert {shift['eventId'] for shift in prepared['assignments']}=={state['events'][0]['id']}
    assert next(event for event in prepared['events'] if event['id']==exempt['id'])['details']['staffingMode']=='none'
    with pytest.raises(ValueError,match='marcado sin personal'):
        assign_auto(prepared,exempt['id'],'DJ',1,50000)


def test_custom_staffing_assigns_only_the_requested_roles_without_automatic_minimums():
    state=staff_scenario(200,0)
    event=state['events'][0]
    event['details']['staffingMode']='custom'
    next(need for need in event['staffing'] if need['role']=='Barra')['count']=1
    prepared=prepare_envelopes(state,'2026-11-23')
    assert [shift['role'] for shift in prepared['assignments']]==['Barra']
    assert prepare_envelopes(prepared,'2026-11-23')==prepared


def test_cannot_disable_staffing_when_the_event_already_has_a_shift():
    state=staff_scenario(20,1)
    event_id=state['events'][0]['id']
    state=assign_auto(state,event_id,'Mesero',1,32000)
    state['events'][0]['details']['staffingMode']='none'
    with pytest.raises(ValueError,match='ya tiene turnos asignados'):
        validate(state)


def test_switching_event_staffing_mode_resets_the_plan_but_keeps_existing_turns():
    from backend import apply_event_edit
    state=staff_scenario(20,1)
    event_id=state['events'][0]['id']
    state=assign_auto(state,event_id,'Mesero',1,32000)
    event=state['events'][0]
    draft={**event,'details':{**event['details'],'staffingMode':'custom'}}
    apply_event_edit(event,draft)
    validated=validate(state)
    assert validated['events'][0]['staffing']==[]
    assert validated['assignments']==state['assignments']


def test_staffing_prioritizes_three_specialists_then_bar_and_cleaning_backups():
    state=staff_scenario(20,4,casinos=4)
    masters=[person for person in state['personnel'] if person['role']=='Maestro de ceremonias']
    state['personnel'].remove(masters.pop())
    bar=next(person for person in state['personnel'] if person['role']=='Barra')
    bar['roles']=['Barra','Maestro de ceremonias']
    extras=[person for person in state['personnel'] if person['role']=='Barra' and person is not bar][-2:]
    for person in extras: state['personnel'].remove(person)
    cleaning=dict(id='cleaning_backup',name='Personal flexible',role='Baños',roles=['Baños','Barra'],casino='Regina')
    state['personnel'].append(cleaning)
    for event in state['events']:
        next(need for need in event['staffing'] if need['role']=='Baños')['count']=1
    early_cleaning_event=state['events'][0]['id']
    state=assign_auto(state,early_cleaning_event,'Baños',1,PAY_RATES['Baños'])
    prepared=prepare_envelopes(state,'2026-11-23')
    shifts=prepared['assignments']
    assert {shift['personId'] for shift in shifts if shift['role']=='Maestro de ceremonias'}=={
        bar['id'],*(person['id'] for person in masters),
    }
    assert sum(shift['role']=='Barra' for shift in shifts)==6
    assert [shift['role'] for shift in shifts if shift['personId']==cleaning['id']]==['Barra']
    assert len({shift['personId'] for shift in shifts})==len(shifts)
    assert prepare_envelopes(prepared,'2026-11-23')==prepared


@pytest.mark.parametrize('casino_id',[3,4])
def test_anakai_and_regina_use_one_bar_even_with_old_staffing_plan(casino_id):
    state=staff_scenario(20,1)
    event=state['events'][0]
    event['casinoId']=casino_id
    next(need for need in event['staffing'] if need['role']=='Barra')['count']=2
    prepared=prepare_envelopes(state,'2026-11-17')
    assert sum(shift['role']=='Barra' for shift in prepared['assignments'])==1


@pytest.mark.parametrize('existing_runner',[False,True])
def test_garrotero_can_cover_tables_and_leave_his_position_open(existing_runner):
    state=staff_scenario(45,1)
    event_id=state['events'][0]['id']
    runner=next(person for person in state['personnel'] if person['role']=='Garrotero')
    if existing_runner:
        state=assign_auto(state,event_id,'Garrotero',1,PAY_RATES['Garrotero'])
    prepared=prepare_envelopes(state,'2026-11-17')
    shifts=prepared['assignments']
    borrowed=next(shift for shift in shifts if shift['personId']==runner['id'])
    assert borrowed['role']=='Mesero' and borrowed['payCents']==PAY_RATES['Mesero']
    assert sum(shift['role']=='Mesero' for shift in shifts)==2
    assert all(shift['role']!='Garrotero' for shift in shifts)
    assert prepare_envelopes(prepared,'2026-11-17')==prepared


def test_event_tab_customizes_one_event_and_keeps_automatic_neighbors():
    from backend import update_event_staffing
    state=staff_scenario(20,2,casinos=2)
    event,neighbor=state['events']
    counts=dict.fromkeys(ROLES,0)
    counts['Barra']=1
    state=assign_auto(state,event['id'],'Barra',2,PAY_RATES['Barra'])
    with simulation_clock(date(2026,11,23)):
        changed=update_event_staffing(state,event['id'],'custom',counts)
        assert changed['events'][0]['details']['staffingMode']=='custom'
        assert 'staffingMode' not in changed['events'][1]['details']
        prepared=prepare_envelopes(changed)
    assert [shift['role'] for shift in prepared['assignments'] if shift['eventId']==event['id']]==['Barra']
    assert sum(shift['role']=='Barra' for shift in prepared['assignments'] if shift['eventId']==neighbor['id'])==2


def test_next_week_shortage_does_not_block_current_envelopes():
    from backend import prepare_envelopes_for_payment
    state=staff_scenario(20,1)
    current=state['events'][0]
    current.update(event_on('2026-11-20',name='Esta semana'))
    current['details']['personas']='20'
    future=event_on('2026-11-27',name='Próxima semana')
    future['details']['staffingMode']='custom'
    future['staffing']=[dict(role='Garrotero',count=2,payCents=PAY_RATES['Garrotero'])]
    state['events'].append(future)
    prepared,warning=prepare_envelopes_for_payment(state,'2026-11-17')
    assert 'Garrotero' in warning and 'Próxima semana' in warning
    assert {shift['eventId'] for shift in prepared['assignments']}=={current['id']}
    assert any(row['amount'] for row in payment_envelopes(prepared,'2026-11-17'))
    assert not state['assignments']

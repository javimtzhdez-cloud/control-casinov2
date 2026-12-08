from pathlib import Path
from streamlit.testing.v1 import AppTest
from backend import uid

ROOT=Path(__file__).resolve().parents[1]

def test_app_boots_and_saves_component_request():
    at=AppTest.from_file(str(ROOT/'app.py'),default_timeout=30).run()
    assert not at.exception and len(at.get('bidi_component'))==1
    store=at.session_state['test_store'];snapshot,rev=store.read()
    assert len(snapshot['personnel'])==51
    assert any(p['name']=='Luis Real' and p['role']=='Mesero' and p['casino']=='Sophia' for p in snapshot['personnel'])
    assert not snapshot['events'] and not snapshot['assignments']
    snapshot['personnel'].append({'id':uid(),'name':'Alta de prueba','role':'DJ','casino':'Regina'})
    key='calderon-ui-pruebas-pruebas-0'
    at.session_state[key]={'command':{'id':uid(),'revision':rev,'type':'save','snapshot':snapshot,'label':'Agregar personal'}}
    at.run()
    assert not at.exception
    saved,revision=at.session_state['test_store'].read()
    assert len(saved['personnel'])==52 and revision==1
    assert at.session_state['reply']['ok'] is True

def test_app_rejects_invalid_component_request():
    at=AppTest.from_file(str(ROOT/'app.py'),default_timeout=30).run()
    snapshot,rev=at.session_state['test_store'].read();snapshot['personnel'][0]['casino']='Inventado'
    at.session_state['calderon-ui-pruebas-pruebas-0']={'command':{'id':uid(),'revision':rev,'type':'save','snapshot':snapshot}}
    at.run();assert not at.exception
    assert at.session_state['test_store'].read()[1]==0
    assert at.session_state['reply']['ok'] is False


def test_app_weekly_assignment_and_contract_download_commands():
    from backend import empty_state,week_window,schedule,FIXED_STAFF
    from storage import MemoryStore
    s=empty_state();s['personnel']=[dict(id='dj',name='DJ de prueba',role='DJ',casino='Regina')]
    for role,count in {**FIXED_STAFF,'Mesero':5}.items():
        for i in range(count):s['personnel'].append(dict(id=uid(),name=f'{role} {i}',role=role,casino='Regina'))
    day=str(week_window()[1]);end,hour=schedule(day,'20:00')
    s['events']=[dict(id='fiesta',casinoId=4,name='Fiesta de prueba',type='Boda',startDate=day,startTime='20:00',endDate=end,endTime=hour,details=dict(contratante='Cliente de prueba',personas='100',precioPersona='250'),payments=[],completed=False,staffing=[dict(role='DJ',count=1,payCents=60000)])]
    at=AppTest.from_file(str(ROOT/'app.py'),default_timeout=30).run();at.session_state['test_store']=MemoryStore(s)
    key='calderon-ui-pruebas-pruebas-0'
    at.session_state[key]={'command':dict(id=uid(),revision=0,type='prepare_envelopes')};at.run()
    assert not at.exception and at.session_state['reply']['ok']
    saved,revision=at.session_state['test_store'].read();assert len(saved['assignments'])==14
    at.session_state[key]={'command':dict(id=uid(),revision=revision,type='contract',eventId='fiesta')};at.run()
    assert not at.exception and at.session_state['reply'].get('contractPdf','').startswith('JVBER'),at.session_state['reply']


def test_app_boots_with_stale_backend_cached_in_python(monkeypatch):
    import sys
    from types import ModuleType
    stale=ModuleType('backend')
    stale.today=lambda:None
    monkeypatch.setitem(sys.modules,'backend',stale)
    at=AppTest.from_file(str(ROOT/'app.py'),default_timeout=30).run()
    assert not at.exception
    assert len(at.session_state['test_store'].read()[0]['personnel'])==51


def test_sobres_demo_toggle_prepares_next_week_without_replacing_original_session():
    at=AppTest.from_file(str(ROOT/'app.py'),default_timeout=30).run()
    original=at.session_state['test_store'].read()
    at.toggle[0].set_value(True).run()
    assert not at.exception
    assert len(at.session_state['roster_demo_store'].read()[0]['events'])==16
    at.selectbox[0].select('Ejemplo anterior del sábado 5').run()
    demo,revision=at.session_state['envelope_demo_store'].read()
    assert len(demo['events'])==3 and len(demo['assignments'])==12
    assert demo['events'][0]['startDate']=='2026-12-05'
    key='calderon-ui-pruebas-demo_sobres-0'
    at.session_state[key]={'command':dict(id=uid(),revision=revision,type='prepare_envelopes')};at.run()
    assert not at.exception and at.session_state['reply']['ok']
    prepared,_=at.session_state['envelope_demo_store'].read()
    assert len(prepared['assignments'])==42
    assert at.session_state['test_store'].read()==original
    at.toggle[0].set_value(False).run()
    assert not at.exception and at.session_state['test_store'].read()==original

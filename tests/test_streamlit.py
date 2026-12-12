from pathlib import Path
from streamlit.testing.v1 import AppTest
from backend import uid

ROOT=Path(__file__).resolve().parents[1]

def test_app_boots_and_saves_component_request():
    at=AppTest.from_file(str(ROOT/'app.py'),default_timeout=30).run()
    assert not at.exception and len(at.get('bidi_component'))==1
    store=at.session_state['test_store'];snapshot,rev=store.read()
    assert not snapshot['personnel'] and not snapshot['staffPayments']
    assert not snapshot['events'] and not snapshot['assignments']
    snapshot['personnel'].append({'id':uid(),'name':'Alta de prueba','role':'DJ','casino':'Regina'})
    key='calderon-ui-pruebas-pruebas-0'
    at.session_state[key]={'command':{'id':uid(),'revision':rev,'type':'save','snapshot':snapshot,'label':'Agregar personal'}}
    at.run()
    assert not at.exception
    saved,revision=at.session_state['test_store'].read()
    assert len(saved['personnel'])==1 and revision==1
    assert at.session_state['reply']['ok'] is True

def test_app_rejects_invalid_component_request():
    at=AppTest.from_file(str(ROOT/'app.py'),default_timeout=30).run()
    snapshot,rev=at.session_state['test_store'].read();snapshot['personnel'].append(dict(id=uid(),name='Prueba',role='DJ',casino='Inventado'))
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
    saved,revision=at.session_state['test_store'].read();assert len(saved['assignments'])==10
    assert all(shift['role']!='DJ' for shift in saved['assignments'])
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
    assert not at.session_state['test_store'].read()[0]['personnel']


def test_fresh_session_does_not_offer_seeded_events_or_personnel():
    from backend import empty_state
    at=AppTest.from_file(str(ROOT/'app.py'),default_timeout=30).run()
    assert not at.exception and len(at.toggle)==0
    assert at.session_state['test_store'].read()==(empty_state(),0)


def test_event_autosave_updates_only_the_event_and_rejects_old_revision():
    from datetime import timedelta
    from backend import empty_state,today,schedule
    from storage import MemoryStore
    state=empty_state()
    first=str(today()+timedelta(days=2))
    end,hour=schedule(first,'20:00')
    state['events']=[dict(id='fiesta',casinoId=4,name='Evento ficticio',type='Evento',
        startDate=first,startTime='20:00',endDate=end,endTime=hour,details={})]
    at=AppTest.from_file(str(ROOT/'app.py'),default_timeout=30).run()
    at.session_state['test_store']=MemoryStore(state)
    key='calderon-ui-pruebas-pruebas-0'
    draft={**state['events'][0],'name':'Título nuevo','casinoId':1}
    at.session_state[key]={'command':dict(id=uid(),revision=0,type='save_event',eventId='fiesta',event=draft)}
    at.run()
    assert not at.exception and at.session_state['reply']['ok']
    saved,revision=at.session_state['test_store'].read()
    assert saved['events'][0]['name']=='Título nuevo' and saved['events'][0]['casinoId']==4
    stale={**draft,'name':'Cambio de una versión vieja'}
    at.session_state[key]={'command':dict(id=uid(),revision=0,type='save_event',eventId='fiesta',event=stale)}
    at.run()
    assert at.session_state['reply']['conflict']
    assert at.session_state['test_store'].read()==(saved,revision)


def test_individual_accounts_and_admin_backups(monkeypatch):
    from types import SimpleNamespace
    import calderon_runtime
    from datetime import datetime, timezone
    from storage import BACKUP_FORMAT, MemoryStore, validate_backup
    from backend import empty_state

    live_runtime=calderon_runtime.load_runtime(ROOT)
    class TestPostgres(MemoryStore):
        def __init__(self,config): super().__init__()
        def initialize(self): pass
        def list_recovery_backups(self): return [('prueba',datetime(2026,12,12,9,tzinfo=timezone.utc))]
        def read_recovery_backup(self,key):
            return {'format':BACKUP_FORMAT,'exportedAt':'2026-12-12T09:00:00Z',
                    'active':{'id':1,'revision':0,'payload':empty_state()},'archive':[]}
        def restore_backup(self,backup,expected,request_id,actor):
            return self.save(backup['active']['payload'],expected,request_id,actor)

    storage=SimpleNamespace(MemoryStore=MemoryStore,PostgresStore=TestPostgres,
                            Conflict=live_runtime.storage.Conflict,validate_backup=validate_backup)
    monkeypatch.setattr(calderon_runtime,'load_runtime',lambda root:SimpleNamespace(
        backend=live_runtime.backend,printing=live_runtime.printing,storage=storage,version='test_accounts'))

    at=AppTest.from_file(str(ROOT/'app.py'),default_timeout=30)
    at.secrets['app']={'modo':'compartido'}
    at.secrets['database']={'host':'db.test.invalid'}
    users={name:{'nombre':name,'clave':f'Ficticia-{name}-2026','rol':'admin' if name=='admin' else 'encargado'}
           for name in ('uno','dos','tres','admin')}
    at.secrets['usuarios']=users
    at.run()
    assert not at.exception and not at.get('bidi_component')
    def enter(name,password):
        at.text_input[0].set_value(name)
        at.text_input[1].set_value(password)
        at.button[0].click().run()
    enter('uno',users['dos']['clave'])
    assert not at.get('bidi_component')
    for username in users:
        enter(username,users[username]['clave'])
        assert not at.exception and at.session_state['calderon_auth']['user']==username
        assert bool(at.get('file_uploader'))==(username=='admin')
        assert bool(at.get('download_button'))==(username=='admin')
        assert bool(at.get('progress'))==(username=='admin')
        assert any(expander.label=='Administración' for expander in at.expander)==(username=='admin')
        assert [tab.label for tab in at.tabs] == (
            ['Respaldos','Historial','Carga de registros','Pagas por puesto'] if username=='admin' else [])
        assert any(button.label=='Guardar regla de archivo' for button in at.button)==(username=='admin')
        assert bool(at.number_input)==(username=='admin')
        if username=='admin':
            next(field for field in at.number_input if field.label=='Mesero').set_value(420.50)
            next(button for button in at.button if button.label=='Guardar pagas').click().run()
            assert not at.exception and any(message.value=='Pagas guardadas.' for message in at.success)
            assert next(field for field in at.number_input if field.label=='Mesero').value==420.50
            next(field for field in at.selectbox if field.label=='Copia para restaurar').select('prueba').run()
            restore_label='Restaurar copia seleccionada'
            next(button for button in at.button if button.label==restore_label).click().run()
            assert any('Marca la confirmación' in message.value for message in at.info)
            next(field for field in at.checkbox if field.label.startswith('Confirmo que quiero restaurar')).check()
            next(button for button in at.button if button.label==restore_label).click().run()
            assert not at.exception and any('Copia restaurada' in message.value for message in at.success)

        next(button for button in at.button if button.label=='Cerrar sesión').click().run()
        assert not at.get('bidi_component')

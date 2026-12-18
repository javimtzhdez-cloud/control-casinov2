"""Organización Calderón. Punto de entrada para Streamlit Cloud."""
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
import base64
import hashlib
import hmac
import json
import re
import threading
import time
import streamlit as st
from calderon_runtime import load_runtime

ROOT=Path(__file__).resolve().parent
runtime=load_runtime(ROOT)
rules=runtime.backend
today,empty_state,assign_auto=(
    getattr(rules,name) for name in ('today','empty_state','assign_auto'))
MemoryStore,PostgresStore,Conflict=runtime.storage.MemoryStore,runtime.storage.PostgresStore,runtime.storage.Conflict
envelope_pdf,contract_pdf=runtime.printing.envelope_pdf,runtime.printing.contract_pdf
st.set_page_config(page_title='Organización Calderón',page_icon='🎟️',layout='wide',initial_sidebar_state='collapsed')
st.markdown('<style>.block-container{max-width:1100px;padding:0.8rem 0.6rem 1rem} [data-testid="stHeader"]{background:transparent} [data-testid="stToolbar"]{opacity:.5}</style>',unsafe_allow_html=True)

@st.cache_resource
def login_attempts(): return {},threading.Lock()

def login(users):
    token=st.session_state.get('calderon_auth',{})
    user=users.get(token.get('user'),{})
    key=hashlib.sha256(str(user.get('clave','')).encode()).hexdigest()
    if user and time.time()-token.get('at',0)<8*3600 and hmac.compare_digest(key,token.get('key','')): return token['user']
    with st.form('calderon_access_form'):
        st.subheader('Organización Calderón · Acceso')
        name=st.text_input('Usuario').strip().lower();password=st.text_input('Contraseña',type='password')
        submitted=st.form_submit_button('Entrar')
    if submitted:
        attempts,lock=login_attempts();now=time.time();bucket=name if name in users else '__otro__'
        with lock:
            recent=[t for t in attempts.get(bucket,[]) if t>now-60]
            allowed=len(recent)<5;attempts[bucket]=recent+[now] if allowed else recent
        candidate=users.get(name,{})
        if allowed and candidate and hmac.compare_digest(password.encode(),str(candidate.get('clave','')).encode()):
            st.session_state['calderon_auth']={'user':name,'at':now,'key':hashlib.sha256(candidate['clave'].encode()).hexdigest()};st.rerun()
        st.error('Datos incorrectos. Después de cinco intentos, espera un minuto.')
    st.stop()

@st.cache_resource
def shared_store(config,runtime_version):
    result=PostgresStore(config);result.initialize();return result


def render_backup_recovery(store, revision, actor):
    timezone = ZoneInfo('America/Mexico_City')
    with st.container(border=True):
        st.subheader('Recuperación de respaldos')
        if message := st.session_state.pop('recovery_result', None):
            st.success(message)
        st.markdown('**1. Cargar una copia de Google Drive**')
        st.caption('Descarga las copias de la carpeta de respaldos en Drive. Puedes cargar varias para comparar sus fechas.')
        files = st.file_uploader('Archivos de respaldo (.json.gz)', type=['gz'],
                                 accept_multiple_files=True, key='recovery_files')
        options = {}
        for file in files:
            try:
                compressed = file.getvalue()
                _, exported_at = runtime.storage.read_drive_backup(compressed)
                digest = hashlib.sha256(compressed).hexdigest()
                options['drive_' + digest] = (exported_at, file.name, file)
            except ValueError:
                st.warning(f'No se pudo validar «{file.name}» como copia de Control Casino.')
        try:
            for key, created_at in store.list_recovery_backups():
                options[key] = (created_at, f'Copia guardada antes de restaurar · {key[-8:]}', None)
        except Exception:
            st.warning('No se pudieron consultar las copias guardadas antes de restauraciones anteriores.')
        st.divider()
        st.markdown('**2. Elegir y revisar una copia**')
        if not options:
            st.caption('Las copias aparecerán aquí después de cargar un archivo válido.')
            return
        st.caption('Fechas y horas de Ciudad de México. Las copias previas a otra restauración también aparecen aquí.')
        selected = st.selectbox(
            'Copia para restaurar', sorted(options, key=lambda key: options[key][0], reverse=True),
            index=None, placeholder='Elige una copia por fecha',
            format_func=lambda key: (
                f'{options[key][0].astimezone(timezone):%d/%m/%Y %H:%M:%S} · '
                f'{"Drive · " if options[key][2] is not None else ""}{options[key][1]}'))
        if selected is None:
            return
        _, _, file = options[selected]
        try:
            if file is None:
                backup, _ = runtime.storage.validate_backup(store.read_recovery_backup(selected))
            else:
                backup, _ = runtime.storage.read_drive_backup(file.getvalue())
        except Exception:
            st.error('No se pudo abrir la copia seleccionada.')
            return
        data = backup['active']['payload']
        history = sum(lot['event_count'] for lot in backup['archive'])
        customer_payments = sum(len(event.get('payments', [])) for event in data['events'])
        active_column, history_column = st.columns(2, gap='medium')
        with active_column:
            st.markdown(f"""**Datos activos en la copia**

- Eventos · {len(data['events'])}
- Personas · {len(data['personnel'])}
- Turnos · {len(data['assignments'])}
- Cobros a clientes · {customer_payments}
- Pagos al personal · {len(data['staffPayments'])}""")
        with history_column:
            st.markdown(f"""**Historial en la copia**

- Registros de eventos archivados · {history}""")
        st.divider()
        st.markdown('**3. Confirmar la restauración**')
        st.warning('La copia elegida reemplaza los datos activos y el historial. La app guarda primero una copia del estado actual. '
                   'Puedes elegir esa copia en el paso 2 si necesitas volver atrás.')
        with st.form('confirm_recovery_' + str(revision) + '_' + selected, clear_on_submit=True):
            confirmed = st.checkbox('Confirmo que quiero restaurar esta copia completa')
            submitted = st.form_submit_button('Restaurar copia seleccionada')
        if submitted:
            if not confirmed:
                st.info('Marca la confirmación antes de restaurar.')
                return
            try:
                store.restore_backup(backup, revision, 'restauracion_' + rules.uid(), actor)
            except Conflict:
                st.error('Otra sesión guardó cambios. Recarga y revisa la copia antes de confirmar nuevamente.')
                return
            except Exception:
                st.error('No se pudo confirmar la restauración. Actualiza y revisa los datos antes de repetir.')
                return
            st.session_state['ui_epoch'] = st.session_state.get('ui_epoch', 0) + 1
            st.session_state.pop('reply', None)
            st.session_state['recovery_result'] = 'Copia restaurada. El estado anterior está disponible en el selector.'
            st.rerun()


def render_staff_pay_rates(store, snapshot, revision, actor):
    st.subheader('Tarifas del personal')
    st.caption('Importes en pesos mexicanos por turno nuevo. Los turnos ya asignados conservan su paga.')
    rates=rules.staff_pay_rates(snapshot)
    with st.form('staff_pay_rates'):
        left,right=st.columns(2)
        fields={}
        for index,role in enumerate(rules.ROLES):
            fields[role]=(left if index%2==0 else right).number_input(
                rules.ROLE_LABELS.get(role,role),min_value=0.0,max_value=1_000_000_000.0,
                value=rates[role]/100,step=0.01,format='%.2f',key=f'staff_pay_{index}')
        save_rates=st.form_submit_button('Guardar pagas')
    if save_rates:
        try:
            changed=rules.update_staff_pay_rates(snapshot,{role:rules.cents(str(value)) for role,value in fields.items()})
            if changed!=snapshot:
                store.save(changed,revision,'rates_'+rules.uid(),actor)
                st.session_state['staff_pay_saved']=True
                st.rerun()
            st.success('Pagas guardadas.')
        except Conflict:
            st.error('Otra sesión guardó cambios. Revisa las tarifas actuales antes de intentar de nuevo.')
        except ValueError as error: st.error(str(error))
        except Exception: st.error('No se pudo confirmar el guardado de las tarifas.')
    elif st.session_state.pop('staff_pay_saved',False):
        st.success('Pagas guardadas.')


def render_event_history(store, snapshot, revision, actor):
    st.subheader('Archivo automático')
    with st.form('event_archive_settings'):
        enabled=st.checkbox('Archivar automáticamente los eventos cerrados después de 30 días',
            value=snapshot.get('archiveEnabled',False))
        st.caption('Los eventos realizados y liquidados salen del calendario activo y quedan disponibles en el historial.')
        save_archive=st.form_submit_button('Guardar regla de archivo')
    if save_archive:
        try:
            new_settings={**snapshot,'archiveEnabled':enabled}
            store.save(new_settings,revision,'archivo_regla_'+rules.uid(),actor)
            st.rerun()
        except Conflict:
            st.error('Otra sesión guardó cambios. Revisa la configuración e intenta de nuevo.')
        except Exception:
            st.error('No se pudo guardar la regla de archivo.')
    st.divider()
    st.subheader('Descargar del historial')
    try:
        archives=store.list_archives()
        if archives:
            choice=st.selectbox('Archivo histórico',range(len(archives)),
                format_func=lambda i:f'{archives[i][1]} · {archives[i][2]} eventos · {archives[i][0][-8:]}',
                index=None,placeholder='Elige un lote para descargar')
            if choice is not None:
                archive_id,day,_=archives[choice]
                historic=store.read_archive(archive_id)
                if historic is not None:
                    st.download_button('Descargar archivo histórico',json.dumps(historic,ensure_ascii=False,indent=2),
                        file_name=f'calderon-historico-{day}-{archive_id[-8:]}.json',mime='application/json')
        else:
            st.caption('Todavía no hay lotes archivados.')
    except Exception:
        st.warning('No se pudo cargar el historial de archivos.')
    st.divider()
    st.subheader('Exportar eventos cerrados del calendario')
    archive=rules.closed_events_export(snapshot)
    count=len(archive['events'])
    st.caption(f'{count} eventos para exportar. Incluye eventos realizados y liquidados que terminaron hace al menos 30 días.')
    if count:
        st.download_button('Exportar eventos cerrados',json.dumps(archive,ensure_ascii=False,indent=2),
            file_name=f'calderon-eventos-cerrados-{today()}.json',mime='application/json')


def render_directory_import(store, snapshot, revision, actor):
    st.subheader('Importar eventos y personal')
    st.caption('Por defecto, se agregan registros nuevos y se omiten coincidencias y cruces de horario.')
    replace=st.checkbox('Sustituir los eventos y el personal activos',key='replace_directory')
    if replace:
        st.warning('Los eventos, el personal, los turnos y los pagos activos pasarán al historial. Las tarifas y la configuración se conservan.')
    batch=st.file_uploader('Archivo JSON de eventos y personal',type=['json'],key='directory_import_file')
    if batch is not None:
        try:
            batch_data=json.loads(batch.getvalue())
            if replace:
                candidate=rules.prepare_directory_replacement(snapshot,batch_data)
                events,people=len(candidate['events']),len(candidate['personnel'])
                st.write(f'Quedarán activos **{events} eventos** y **{people} personas**.')
                st.write(f'Pasarán al respaldo **{len(snapshot["events"])} eventos** y **{len(snapshot["personnel"])} personas**, con sus turnos y pagos.')
                confirmed=st.checkbox('Confirmo la sustitución y el respaldo de los registros anteriores',
                                     key='confirm_directory_'+str(revision)+'_'+hashlib.sha256(batch.getvalue()).hexdigest())
                if st.button('Respaldar y sustituir registros',disabled=not confirmed or candidate==snapshot):
                    store.replace_directory(batch_data,revision,'sustituir_'+str(revision)+'_'+hashlib.sha256(batch.getvalue()).hexdigest(),actor)
                    st.session_state['ui_epoch']=st.session_state.get('ui_epoch',0)+1
                    st.session_state['directory_import_result']=f'Quedaron activos {events} eventos y {people} personas. Los registros anteriores se conservaron en el Archivo histórico.'
                    st.rerun()
            else:
                candidate,summary=rules.prepare_directory_import(snapshot,batch_data)
                events,people=summary['eventsAdded'],summary['personnelAdded']
                st.write(f'Listos para agregar: **{events} eventos** y **{people} personas**.')
                if summary['review']:
                    st.caption('Estos registros se omitirán. Puedes revisar las coincidencias en el directorio o calendario.')
                    st.dataframe(summary['review'],hide_index=True)
                if st.button('Agregar registros nuevos',disabled=not (events or people)):
                    store.save(candidate,revision,'directory_import_'+rules.uid(),actor)
                    st.session_state['directory_import_result']=f'Se agregaron {events} eventos y {people} personas.'
                    st.rerun()
        except Conflict:
            st.error('La base cambió en otra sesión. Revisa la lista antes de volver a intentar.')
        except (ValueError,TypeError,KeyError) as error:
            st.error(str(error) if isinstance(error,ValueError) else 'Usa un archivo JSON de Calderón sin asignaciones ni pagos.')
        except Exception:
            st.error('No se pudo confirmar la carga. Actualiza y revisa los registros antes de repetir.')
    if saved_import:=st.session_state.pop('directory_import_result',None):st.success(saved_import)


def render_manual_backup(store, snapshot, revision, actor):
    st.caption('Incluye los datos activos. Usa la copia completa de Drive para recuperar también el historial.')
    st.download_button('Descargar respaldo JSON',json.dumps(snapshot,ensure_ascii=False,indent=2),file_name='calderon-respaldo.json',mime='application/json')
    st.divider()
    uploaded=st.file_uploader('Importar respaldo Calderón 2 a una base vacía',type=['json'])
    if uploaded is not None and st.button('Importar respaldo'):
        try:
            if any(snapshot[k] for k in ['events','personnel','assignments','staffPayments']):raise ValueError('Sólo se importa a una base vacía.')
            restored=json.loads(uploaded.getvalue())
            if isinstance(restored,dict): restored.pop('archiveEnabled',None)
            store.save(restored,revision,'restore_'+hashlib.sha256(uploaded.getvalue()).hexdigest(),actor)
            st.session_state['ui_epoch']=st.session_state.get('ui_epoch',0)+1;st.rerun()
        except Exception as error: st.error(str(error) if isinstance(error,ValueError) else 'No se pudo confirmar la importación.')


try: settings=dict(st.secrets)
except (FileNotFoundError,st.errors.StreamlitSecretNotFoundError): settings={}
mode=settings.get('app',{}).get('modo','pruebas')
if mode not in ['pruebas','compartido']:
    st.error('app.modo debe ser "pruebas" o "compartido".');st.stop()
if mode=='compartido':
    users=settings.get('usuarios',{})
    passwords=[v.get('clave','') for v in users.values()]
    if not users or any(not isinstance(p,str) or len(p)<12 or p.startswith('CAMBIA_') for p in passwords):
        st.info('Completa usuarios y contraseñas de al menos 12 caracteres en Settings → Secrets. Usa secrets-compartido.ejemplo.toml como guía.');st.stop()
    if len(set(passwords))!=len(passwords):
        st.error('Cada cuenta debe tener su propia contraseña en Settings → Secrets.');st.stop()
    if any(not re.fullmatch(r'[a-z0-9][a-z0-9_.-]*',key) or account.get('rol','encargado') not in {'encargado','admin'}
           for key,account in users.items()):
        st.error('Usa nombres de usuario en minúsculas y rol encargado o admin en Settings → Secrets.');st.stop()
    actor=login(users)
    account=users[actor]
    is_admin=account.get('rol','encargado')=='admin'
    try: store=shared_store(dict(settings['database']),runtime.version)
    except Exception:
        st.error('No se pudo conectar. Revisa host, user, password y que Supabase esté activo. No se cambió a modo pruebas.');st.stop()
    c1,c2=st.columns([5,1])
    c1.caption('Modo compartido · '+str(account.get('nombre',actor))+' · '+('Administrador' if is_admin else 'Encargado'))
    if c2.button('Cerrar sesión'):
        st.session_state.clear();st.rerun()
    if is_admin:
        admin_panel = st.container()
else:
    actor='pruebas'
    is_admin=False
    st.info('MODO PRUEBAS · Los cambios viven sólo en esta sesión. Para conservar datos reales entre sesiones, activa el modo compartido.')
    if 'test_store' not in st.session_state: st.session_state['test_store']=MemoryStore()
    store=st.session_state['test_store']

try:
    snapshot,revision=store.read()
except Exception:
    st.error('La base no está disponible. Recarga cuando se restablezca; no se borraron registros.');st.stop()

if mode=='compartido' and snapshot.get('archiveEnabled'):
    try:
        if rules.closed_events_export(snapshot)['events']:
            snapshot,revision=store.archive_closed_events(revision,actor)
    except Exception:
        st.warning('No se pudo confirmar el archivo automático. Actualiza para revisar el calendario y el historial.')

@st.cache_resource
def ui_component(ui_version):
    return st.components.v2.component('calderon_v2_'+ui_version[:12],html=(ROOT/'ui.html').read_text(),css=(ROOT/'ui.css').read_text(),js=(ROOT/'ui.js').read_text(),isolate_styles=True)

ui_version=hashlib.sha256(b'\0'.join((ROOT/name).read_bytes() for name in ['ui.html','ui.css','ui.js'])).hexdigest()
result=ui_component(ui_version)(key='calderon-ui-'+mode+'-'+actor+'-'+str(st.session_state.get('ui_epoch',0)),data={'snapshot':snapshot,'revision':revision,'today':str(today()),'now':datetime.now(ZoneInfo('America/Mexico_City')).strftime('%Y-%m-%dT%H:%M:%S'),'mode':mode,'initialPage':'inicio','rates':rules.staff_pay_rates(snapshot),'roleLabels':rules.ROLE_LABELS,'reply':st.session_state.get('reply')},on_command_change=lambda:None,height='content')
command=result.command
if command and command.get('id')!=st.session_state.get('last_request'):
    request_id=command.get('id','');reply={'id':request_id,'ok':False}
    try:
        kind=command.get('type');base=command.get('revision')
        if kind=='save':
            draft=command.get('snapshot')
            if not isinstance(draft,dict): raise ValueError('Datos inválidos.')
            managed_keys={'payRates','archiveEnabled','envelopesPreparedWeek','envelopesPreparedBlock'}
            draft={key:value for key,value in draft.items() if key not in managed_keys}
            draft.update({key:snapshot[key] for key in managed_keys if key in snapshot})
            snapshot,revision=store.save(draft,base,request_id,actor)
            reply.update(ok=True,message='Guardado')
        elif kind=='save_event':
            current,current_rev=store.read()
            if base!=current_rev: raise Conflict('Los datos cambiaron en otra sesión. Actualiza antes de volver a editar.')
            event=next((e for e in current['events'] if e['id']==command.get('eventId')),None)
            if event is None: raise ValueError('El evento ya no está disponible.')
            rules.apply_event_edit(event,command.get('event'))
            snapshot,revision=store.save(current,base,request_id,actor)
            reply.update(ok=True,message='Cambios guardados.')
        elif kind=='auto_assign':
            current,current_rev=store.read()
            if base!=current_rev: raise Conflict('Otra persona actualizó los datos. Revisa la asignación actual y vuelve a intentarlo.')
            role=command.get('role')
            rates=rules.staff_pay_rates(current)
            if role not in rates: raise ValueError('Selecciona un puesto válido.')
            changed=assign_auto(current,command.get('eventId'),role,command.get('count'),rates[role])
            snapshot,revision=store.save(changed,base,request_id,actor)
            reply.update(ok=True,message='Personal asignado y guardado')
        elif kind=='replace_staff':
            current,current_rev=store.read()
            if base!=current_rev: raise Conflict('El equipo cambió en otra sesión. Revisa las opciones antes de guardar.')
            changed=rules.replace_staff(current,command.get('eventId'),command.get('assignmentId'),command.get('personId'))
            snapshot,revision=store.save(changed,base,request_id,actor)
            reply.update(ok=True,message='Reemplazo guardado.')
        elif kind=='save_staffing_plan':
            current,current_rev=store.read()
            if base!=current_rev: raise Conflict('Otra persona cambió los datos. Actualiza antes de guardar el equipo.')
            changed=rules.update_event_staffing(current,command.get('eventId'),command.get('mode'),command.get('quantities'))
            snapshot,revision=store.save(changed,base,request_id,actor)
            reply.update(ok=True,message='Equipo del evento guardado.')
        elif kind=='refresh': reply.update(ok=True,message='Datos actualizados',refresh=True)
        elif kind in ['prepare_week','prepare_envelopes']:
            current,current_rev=store.read()
            if base!=current_rev: raise Conflict('Otra persona actualizó los datos. Pulsa Actualizar y vuelve a entrar a Sobres.')
            period=rules.envelope_period(current)
            if not period: raise ValueError('No hay eventos para preparar sobres.')
            prepared,next_warning=rules.prepare_envelopes_for_payment(current,period=period)
            changed=rules.remember_prepared_envelopes(prepared,period=period)
            if changed!=current: snapshot,revision=store.save(changed,base,request_id,actor)
            rows=rules.payment_envelopes(changed,period=period)
            total=sum(bool(r['amount']) for r in rows)
            ready=sum(r['ready'] and bool(r['amount']) for r in rows)
            added=len(changed['assignments'])-len(current['assignments'])
            message=f'{total} sobres preparados · {ready} listos para entregar · {added} turnos nuevos. Confirma los eventos al terminar antes de pagar.'
            if next_warning:
                message+=' Los turnos del siguiente bloque quedaron pendientes. '+next_warning
            reply.update(ok=True,message=message)
        elif kind=='deliver_envelope':
            current,current_rev=store.read()
            if base!=current_rev: raise Conflict('Otra persona actualizó los datos. Revisa el sobre antes de pagar.')
            period=rules.envelope_period(current)
            if not period or not rules.envelopes_are_prepared(current,period=period):
                raise ValueError('Prepara los sobres del bloque actual antes de registrar la entrega.')
            changed=rules.deliver_envelope(current,command.get('personId'),command.get('week'),period=period)
            snapshot,revision=store.save(changed,base,request_id,actor)
            reply.update(ok=True,message='Sobre marcado como entregado.')
        elif kind=='pdf':
            if base!=revision: raise Conflict('Actualiza los datos antes de preparar el PDF.')
            period=rules.envelope_period(snapshot)
            if not period or not rules.envelopes_are_prepared(snapshot,period=period):
                raise ValueError('Primero prepara los sobres del bloque actual.')
            pdf=envelope_pdf(snapshot,period=period)
            start=str(period[0])
            reply.update(ok=True,message='PDF preparado. Pulsa Descargar PDF preparado.',pdf=base64.b64encode(pdf).decode(),filename='sobres_'+start+'.pdf',week=start)
        elif kind=='contract':
            if base!=revision: raise Conflict('Actualiza la ficha antes de descargar el contrato.')
            pdf=contract_pdf(snapshot,command.get('eventId'))
            reply.update(ok=True,message='Contrato preparado con los datos guardados.',contractPdf=base64.b64encode(pdf).decode(),filename='contrato_'+str(command.get('eventId'))+'.pdf')
        else: raise ValueError('Operación no reconocida.')
    except Conflict as error: reply.update(message=str(error),conflict=True)
    except (ValueError,TypeError,KeyError) as error:
        reply['message']=str(error)
    except Exception: reply['message']='No se pudo confirmar el guardado. Pulsa Actualizar y verifica los datos antes de repetir.'
    st.session_state['reply']=reply;st.session_state['last_request']=request_id;st.rerun()

last_pdf=st.session_state.get('reply',{})
if last_pdf.get('contractPdf'):
    st.download_button('Descargar contrato PDF',base64.b64decode(last_pdf['contractPdf']),file_name=last_pdf['filename'],mime='application/pdf')

if is_admin:
    with admin_panel, st.expander('Administración', expanded='recovery_result' in st.session_state):
        backup_tab, history_tab, import_tab, pay_tab = st.tabs(
            ['Respaldos', 'Historial', 'Carga de registros', 'Pagas por puesto'])
        with backup_tab:
            render_backup_recovery(store, revision, actor)
            with st.expander('Copia manual de los datos activos (.json)'):
                render_manual_backup(store, snapshot, revision, actor)
            with st.expander('Espacio de los datos activos'):
                used = rules.state_character_count(snapshot)
                limit = rules.STATE_CHARACTER_LIMIT
                st.progress(min(used/limit,1.0), text=f'{used:,} de {limit:,} caracteres del límite de la app')
                st.caption('Mide los registros activos que gestiona la app. El almacenamiento total se consulta en Supabase.')
                if used >= 0.8*limit:
                    st.warning('Los registros activos se están acercando al límite de la app.')
        with history_tab:
            render_event_history(store, snapshot, revision, actor)
        with import_tab:
            render_directory_import(store, snapshot, revision, actor)
        with pay_tab:
            render_staff_pay_rates(store, snapshot, revision, actor)
elif mode == 'pruebas':
    with st.expander('Pagas por puesto'):
        render_staff_pay_rates(store, snapshot, revision, actor)
    with st.expander('Respaldo y pruebas'):
        render_manual_backup(store, snapshot, revision, actor)
        confirm=st.checkbox('Confirmo que quiero vaciar sólo esta sesión de pruebas')
        if st.button('Vaciar pruebas',disabled=not confirm):
            st.session_state['ui_epoch']=st.session_state.get('ui_epoch',0)+1;st.session_state['test_store']=MemoryStore();st.session_state.pop('reply',None);st.session_state.pop('last_request',None);st.rerun()

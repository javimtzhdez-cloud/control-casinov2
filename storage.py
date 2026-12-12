"""Almacenamiento con control de revisión y solicitudes idempotentes."""
from copy import deepcopy
from threading import RLock
from contextlib import contextmanager
from datetime import date, datetime
import gzip
from io import BytesIO
import json
import zlib
if __package__:
    from .backend import empty_state, validate, assign_auto, uid, extract_closed_events, prepare_directory_replacement, today
else:
    from backend import empty_state, validate, assign_auto, uid, extract_closed_events, prepare_directory_replacement, today

class Conflict(ValueError): pass


BACKUP_FORMAT = 'calderon-backup-v1'
MAX_BACKUP_BYTES = 64 * 1024 * 1024


def read_drive_backup(compressed):
    try:
        with gzip.GzipFile(fileobj=BytesIO(compressed)) as stream:
            raw = stream.read(MAX_BACKUP_BYTES + 1)
        if len(raw) > MAX_BACKUP_BYTES:
            raise ValueError('La copia supera 64 MB descomprimida.')
        return validate_backup(json.loads(raw))
    except (OSError, EOFError, UnicodeError, json.JSONDecodeError, RecursionError, zlib.error) as error:
        raise ValueError('El archivo no contiene un respaldo comprimido legible.') from error


def validate_backup(backup):
    try:
        if not isinstance(backup, dict) or backup.get('format') != BACKUP_FORMAT:
            raise ValueError('Formato de respaldo incompatible.')
        exported_at = datetime.fromisoformat(backup['exportedAt'].replace('Z', '+00:00'))
        if exported_at.utcoffset() is None:
            raise ValueError('El respaldo no tiene una fecha de exportación con zona horaria.')
        active, archive = backup['active'], backup['archive']
        if (type(active['id']) is not int or active['id'] != 1 or type(active['revision']) is not int
                or not 0 <= active['revision'] < 2**63 or not isinstance(archive, list)):
            raise ValueError('Los datos activos o el historial de la copia son inválidos.')
        validate(active['payload'])
        archive_ids = set()
        for lot in archive:
            key = lot['id']
            if not isinstance(key, str) or not 0 < len(key) <= 100 or '\x00' in key or key in archive_ids:
                raise ValueError('El historial contiene un identificador inválido o duplicado.')
            archive_ids.add(key)
            if date.fromisoformat(lot['archived_on']).isoformat() != lot['archived_on']:
                raise ValueError('El historial contiene una fecha inválida.')
            snapshot = validate(lot['payload'])
            if type(lot['event_count']) is not int or lot['event_count'] != len(snapshot['events']):
                raise ValueError('El conteo de eventos del historial no coincide con la copia.')
    except (AttributeError, KeyError, TypeError, RecursionError) as error:
        raise ValueError('Faltan datos requeridos o la estructura del respaldo es inválida.') from error
    return backup, exported_at

class MemoryStore:
    def __init__(self,initial=None,simulation_date=None):
        self.simulation_date=simulation_date
        self.data=validate(initial or empty_state(),now=simulation_date);self.revision=0;self.seen=set();self.lock=RLock()
        self.archives={}

    def read(self):
        with self.lock:return deepcopy(self.data),self.revision
    def save(self,raw,expected,request_id,actor='pruebas'):
        with self.lock:
            if request_id in self.seen:return self.read()
            if expected!=self.revision:raise Conflict('Otro cambio ya se guardó. Se cargaron los datos actuales; vuelve a intentar tu operación.')
            new=validate(raw,now=self.simulation_date);self.data=new;self.revision+=1;self.seen.add(request_id)
            return self.read()

    def archive_closed_events(self, expected, actor):
        with self.lock:
            if expected!=self.revision:return self.read()
            if not self.data.get('archiveEnabled'):return self.read()
            day=self.simulation_date or today()
            active,archive=extract_closed_events(self.data,day)
            if archive['events']:
                valid=validate(active,now=self.simulation_date)
                self.archives[uid()]={'date':str(day),'data':archive}
                self.data=valid
                self.revision+=1
            return self.read()

    def list_archives(self):
        with self.lock:
            return [(key,row['date'],len(row['data']['events'])) for key,row in reversed(list(self.archives.items()))]

    def read_archive(self,key):
        with self.lock:
            row=self.archives.get(key)
            return deepcopy(row['data']) if row else None

class PostgresStore:
    def __init__(self,config): self.config=dict(config)
    def connect(self):
        import psycopg
        cfg=self.config
        params=dict(connect_timeout=10,prepare_threshold=None,options='-c statement_timeout=15000 -c lock_timeout=10000')
        if cfg.get('url'):
            from psycopg.conninfo import conninfo_to_dict
            params.update(conninfo_to_dict(cfg['url']))
        else:
            params.update({k:cfg[k] for k in ['host','user','password']})
            params.update(port=int(cfg.get('port',5432)),dbname=cfg.get('dbname','postgres'))
        params.setdefault('sslmode','require')
        if params['sslmode'] not in ['require','verify-ca','verify-full']:raise ValueError('La base debe usar una conexión cifrada.')
        return psycopg.connect(**params)
    def initialize(self):
        from psycopg.types.json import Jsonb
        with self.connect() as c:
            c.execute('SELECT pg_advisory_xact_lock(746102852)')
            c.execute('CREATE SCHEMA IF NOT EXISTS calderon_v2')
            c.execute('CREATE TABLE IF NOT EXISTS calderon_v2.state (id int PRIMARY KEY CHECK(id=1), revision bigint NOT NULL, payload jsonb NOT NULL)')
            c.execute('CREATE TABLE IF NOT EXISTS calderon_v2.requests (id text PRIMARY KEY, actor text NOT NULL, revision bigint NOT NULL, at timestamptz DEFAULT now())')
            c.execute('CREATE TABLE IF NOT EXISTS calderon_v2.event_archive (id text PRIMARY KEY, archived_on date NOT NULL, event_count int NOT NULL, payload jsonb NOT NULL)')
            c.execute('CREATE TABLE IF NOT EXISTS calderon_v2.recovery_backups (id text PRIMARY KEY, created_at timestamptz NOT NULL, backup jsonb NOT NULL)')
            c.execute('REVOKE ALL ON SCHEMA calderon_v2 FROM PUBLIC')
            c.execute('REVOKE ALL ON ALL TABLES IN SCHEMA calderon_v2 FROM PUBLIC')
            c.execute('INSERT INTO calderon_v2.state VALUES (1,0,%s) ON CONFLICT DO NOTHING',(Jsonb(empty_state()),))
    def read(self):
        with self.connect() as c:
            row=c.execute('SELECT payload,revision FROM calderon_v2.state WHERE id=1').fetchone()
            return row[0],row[1]
    def save(self,raw,expected,request_id,actor):
        from psycopg.types.json import Jsonb
        with self.connect() as c:
            current=c.execute('SELECT payload,revision FROM calderon_v2.state WHERE id=1 FOR UPDATE').fetchone()
            if c.execute('SELECT 1 FROM calderon_v2.requests WHERE id=%s',(request_id,)).fetchone():return current[0],current[1]
            if expected!=current[1]:raise Conflict('Otro usuario cambió los datos. Se cargó la última revisión; repite tu operación.')
            new=validate(raw);revision=current[1]+1
            c.execute('UPDATE calderon_v2.state SET payload=%s,revision=%s WHERE id=1',(Jsonb(new),revision))
            c.execute('INSERT INTO calderon_v2.requests(id,actor,revision) VALUES (%s,%s,%s)',(request_id,actor,revision))
        return new,revision


    def archive_closed_events(self, expected, actor):
        from psycopg.types.json import Jsonb
        with self.connect() as c:
            data,revision=c.execute('SELECT payload,revision FROM calderon_v2.state WHERE id=1 FOR UPDATE').fetchone()
            if expected!=revision or not data.get('archiveEnabled'): return data,revision
            day=today()
            active,archive=extract_closed_events(data,day)
            if not archive['events']: return data,revision
            active=validate(active)
            key=uid()
            c.execute('INSERT INTO calderon_v2.event_archive(id,archived_on,event_count,payload) VALUES (%s,%s,%s,%s)',
                      (key,day,len(archive['events']),Jsonb(archive)))
            c.execute('UPDATE calderon_v2.state SET payload=%s,revision=%s WHERE id=1',(Jsonb(active),revision+1))
            c.execute('INSERT INTO calderon_v2.requests(id,actor,revision) VALUES (%s,%s,%s)',('archivo_'+key,actor,revision+1))
            return active,revision+1

    def replace_directory(self, raw, expected, request_id, actor):
        from psycopg.types.json import Jsonb
        with self.connect() as c:
            current,revision=c.execute('SELECT payload,revision FROM calderon_v2.state WHERE id=1 FOR UPDATE').fetchone()
            if c.execute('SELECT 1 FROM calderon_v2.requests WHERE id=%s',(request_id,)).fetchone():
                return current,revision
            if expected!=revision:
                raise Conflict('La base cambió antes de poder sustituir los registros.')
            candidate=prepare_directory_replacement(current,raw)
            if candidate==current:
                return current,revision
            backup_id='sustitucion_'+uid()
            c.execute('INSERT INTO calderon_v2.event_archive(id,archived_on,event_count,payload) VALUES (%s,%s,%s,%s)',
                      (backup_id,today(),len(current['events']),Jsonb(current)))
            c.execute('UPDATE calderon_v2.state SET payload=%s,revision=%s WHERE id=1',(Jsonb(candidate),revision+1))
            c.execute('INSERT INTO calderon_v2.requests(id,actor,revision) VALUES (%s,%s,%s)',(request_id,actor,revision+1))
        return candidate,revision+1

    def list_archives(self):
        with self.connect() as c:
            rows=c.execute('SELECT id,archived_on,event_count FROM calderon_v2.event_archive ORDER BY archived_on DESC, id').fetchall()
            return [(key,str(day),count) for key,day,count in rows]

    def list_recovery_backups(self):
        with self.connect() as c:
            return c.execute('SELECT id, created_at FROM calderon_v2.recovery_backups ORDER BY created_at DESC, id').fetchall()

    def read_recovery_backup(self, key):
        with self.connect() as c:
            row = c.execute('SELECT backup FROM calderon_v2.recovery_backups WHERE id=%s', (key,)).fetchone()
            if row is None:
                raise ValueError('La copia anterior ya no está disponible.')
            return row[0]

    def restore_backup(self, backup, expected, request_id, actor):
        from psycopg.types.json import Jsonb

        backup, _ = validate_backup(backup)
        active = backup['active']
        with self.connect() as c:
            current, revision = c.execute(
                'SELECT payload,revision FROM calderon_v2.state WHERE id=1 FOR UPDATE').fetchone()
            if c.execute('SELECT 1 FROM calderon_v2.requests WHERE id=%s', (request_id,)).fetchone():
                return
            if expected != revision:
                raise Conflict('La base cambió. Revisa los datos actuales y confirma nuevamente.')
            next_revision = revision + 1
            c.execute('LOCK TABLE calderon_v2.event_archive IN SHARE ROW EXCLUSIVE MODE')
            c.execute(
                """INSERT INTO calderon_v2.recovery_backups(id,created_at,backup)
                   SELECT %s, statement_timestamp(), jsonb_build_object(
                       'format', %s::text, 'exportedAt', statement_timestamp(),
                       'active', to_jsonb(state), 'archive', coalesce(
                           (SELECT jsonb_agg(to_jsonb(archive) ORDER BY archive.id)
                            FROM calderon_v2.event_archive AS archive), '[]'::jsonb))
                   FROM calderon_v2.state AS state WHERE state.id=1""",
                (request_id, BACKUP_FORMAT))
            c.execute('DELETE FROM calderon_v2.event_archive')
            with c.cursor() as cursor:
                if backup['archive']:
                    cursor.executemany(
                        'INSERT INTO calderon_v2.event_archive(id,archived_on,event_count,payload) VALUES (%s,%s,%s,%s)',
                        [(lot['id'], lot['archived_on'], lot['event_count'], Jsonb(lot['payload'])) for lot in backup['archive']])
            c.execute('UPDATE calderon_v2.state SET payload=%s,revision=%s WHERE id=1', (Jsonb(active['payload']), next_revision))
            c.execute('INSERT INTO calderon_v2.requests(id,actor,revision) VALUES (%s,%s,%s)', (request_id, actor, next_revision))

    def read_archive(self,key):
        with self.connect() as c:
            row=c.execute('SELECT payload FROM calderon_v2.event_archive WHERE id=%s',(key,)).fetchone()
            return row[0] if row else None

"""Read-side scope checks for conversations and current knowledge evidence."""
import re
from psycopg.types.json import Jsonb
from uuid import uuid4

from fastapi import HTTPException

from backend.app.async_tasks.service import connect

SCOPE = """lab_id=%s AND ((%s::uuid IS NOT NULL AND device_id=%s) OR device_id IS NULL)"""
FIELDS = 'id AS chunk_id,material_id,version,location,content'
LEXICAL_SQL = f'''SELECT {FIELDS} FROM searchable_chunks
            CROSS JOIN LATERAL (SELECT count(*) AS matches FROM unnest(%s::text[]) AS terms(word)
                WHERE strpos(lower(content), terms.word)>0) AS scored
            WHERE {SCOPE} AND search_grams && %s::text[] AND scored.matches>0
            ORDER BY scored.matches DESC, id LIMIT 8'''



def new_conversation(actor, key, agent_id=None):
    with connect() as db:
        identity = (actor['lab_id'], actor['id'], key)
        db.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,975))',(':'.join(map(str,identity)),))
        existing=db.execute('SELECT id AS conversation_id,agent_id FROM conversations WHERE lab_id=%s AND user_id=%s AND request_key=%s',identity).fetchone()
        if existing:
            if str(existing['agent_id'])!=str(agent_id):
                raise HTTPException(409,'idempotency_conflict')
            return existing
        if agent_id is None:
            if db.execute('SELECT 1 FROM tutor_agents WHERE lab_id=%s LIMIT 1',(actor['lab_id'],)).fetchone():
                raise HTTPException(404,'agent_required')
        elif not db.execute('SELECT 1 FROM tutor_agents WHERE id=%s AND lab_id=%s AND enabled',
                            (agent_id,actor['lab_id'])).fetchone():
            raise HTTPException(404,'not_found')
        db.execute('''INSERT INTO conversations (lab_id,user_id,request_key,agent_id) VALUES (%s,%s,%s,%s)
            ON CONFLICT (lab_id,user_id,request_key) DO NOTHING''', (*identity,agent_id))
        return db.execute('''SELECT id AS conversation_id,agent_id FROM conversations
            WHERE lab_id=%s AND user_id=%s AND request_key=%s''', identity).fetchone()


def authorize(actor, conversation, device):
    with connect() as db:
        found = db.execute('SELECT 1 FROM conversations WHERE id=%s AND lab_id=%s AND user_id=%s',
                           (conversation, actor['lab_id'], actor['id'])).fetchone()
        if not found:
            raise HTTPException(404, 'not_found')
        if device and not db.execute('SELECT 1 FROM devices WHERE id=%s AND lab_id=%s AND NOT EXISTS (SELECT 1 FROM device_details WHERE device_id=devices.id AND deleted_at IS NOT NULL)',
                                     (device, actor['lab_id'])).fetchone():
            raise HTTPException(404, 'not_found')


def keywords(question):
    words = []
    for token in re.findall(r'[a-zA-Z0-9]{2,}|[\u3400-\u9fff]+', question):
        if token.isascii():
            words.append(token.lower())
        else:
            words.extend(token[i:i + 2] for i in range(len(token) - 1))
    return list(dict.fromkeys(words))[:24]


def retrieve(actor, device, question, vector):
    scope = (actor['lab_id'], device, device)
    with connect() as db:
        db.execute("SET LOCAL statement_timeout = '5s'")
        lexical = db.execute(LEXICAL_SQL, (keywords(question), *scope,
                                          [term[:2] for term in keywords(question)])).fetchall()
        if vector is None:
            return lexical
        model, dims, values = vector
        semantic = db.execute(f'''WITH scoped AS MATERIALIZED (
            SELECT {FIELDS}, embedding FROM searchable_chunks WHERE {SCOPE}
            AND embedding_model=%s AND embedding_dimensions=%s AND vector_dims(embedding)=%s)
            SELECT chunk_id, material_id, version, location, content FROM (
                SELECT *, embedding <=> %s::vector AS distance FROM scoped
            ) ranked WHERE distance <= 0.35 ORDER BY distance, chunk_id LIMIT 8''',
            (*scope, model, dims, dims, values)).fetchall()
    ranked = {}
    for rows in (lexical, semantic):
        for index, row in enumerate(rows, start=1):
            key = row['chunk_id']
            score = ranked.get(key, (0, None))[0] + 1 / (20 + index)
            ranked[key] = (score, row)
    return [row for _, row in sorted(ranked.values(), key=lambda pair: -pair[0])[:8]]


def current(actor, device, chunk_ids):
    with connect() as db:
        db.execute("SET LOCAL statement_timeout = '5s'")
        return {row['id'] for row in db.execute(f'''SELECT id FROM searchable_chunks
            WHERE {SCOPE} AND id=ANY(%s)''', (actor['lab_id'], device, device, chunk_ids))}


def save_turn(actor, conversation, query, sections, citations, status, turn_id=None, metadata=None):
    metadata=metadata or {}
    # Reauthorize at write time; a disconnected turn is never marked answered.
    with connect() as db:
        db.execute("SET LOCAL statement_timeout = '5s'")
        found = db.execute("""SELECT 1 FROM conversations
            WHERE id=%s AND lab_id=%s AND user_id=%s FOR SHARE""",
            (conversation, actor['lab_id'], actor['id'])).fetchone()
        if not found:
            raise HTTPException(404, 'not_found')
        db.execute("""INSERT INTO conversation_turns
            (id,conversation_id,device_id,question,answer,citations,status,skill,selected_skill_id,skill_name,prompt_version,agent_version)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(id) DO NOTHING""",
            (turn_id or uuid4(), conversation, query.device_id, query.question,
             '\n\n'.join(sections), Jsonb(citations), status, query.skill,metadata.get('skill_id'),metadata.get('skill_name'),metadata.get('prompt_version'),metadata.get('agent_version')))


def history(actor, conversation, limit):
    authorize(actor, conversation, None)
    with connect() as db:
        return db.execute("""SELECT t.id,t.device_id,t.question,t.answer,t.citations,t.status,t.created_at,t.skill,t.selected_skill_id,t.skill_name,t.prompt_version,t.agent_version
            FROM conversation_turns t JOIN conversations c ON c.id=t.conversation_id
            WHERE c.id=%s AND c.lab_id=%s AND c.user_id=%s
            ORDER BY t.created_at DESC,t.id DESC LIMIT %s""",
            (conversation, actor['lab_id'], actor['id'], limit)).fetchall()


def conversations(actor, limit):
    with connect() as db:
        return db.execute("""SELECT id AS conversation_id,created_at,agent_id FROM conversations
            WHERE lab_id=%s AND user_id=%s ORDER BY created_at DESC,id DESC LIMIT %s""",
            (actor['lab_id'], actor['id'], limit)).fetchall()


def authorize_device(actor, device):
    with connect() as db:
        if not db.execute('SELECT 1 FROM devices WHERE id=%s AND lab_id=%s AND NOT EXISTS (SELECT 1 FROM device_details WHERE device_id=devices.id AND deleted_at IS NOT NULL)',
                          (device, actor['lab_id'])).fetchone():
            raise HTTPException(404, 'not_found')


def retrieve_bound(actor,device,question,vector,material_ids):
    if not material_ids:
        return []
    scope=(actor['lab_id'],device,device,material_ids)
    bound=SCOPE+' AND material_id=ANY(%s)'
    with connect() as db:
        db.execute("SET LOCAL statement_timeout='5s'")
        lexical=db.execute(LEXICAL_SQL.replace(SCOPE,bound),
            (keywords(question),*scope,[w[:2] for w in keywords(question)])).fetchall()
        if vector is None:
            return lexical[:4]
        model,dims,values=vector
        semantic=db.execute(f'''SELECT {FIELDS} FROM searchable_chunks WHERE {bound}
            AND embedding_model=%s AND embedding_dimensions=%s AND vector_dims(embedding)=%s
            AND (embedding <=> %s::vector)<=0.35
            ORDER BY embedding <=> %s::vector,id LIMIT 4''',(*scope,model,dims,dims,values,values)).fetchall()
    result={r['chunk_id']:r for r in lexical}
    for row in semantic:
        result.setdefault(row['chunk_id'],row)
    return list(result.values())[:4]


def conversation_detail(actor,conversation):
    with connect() as db:
        row=db.execute('SELECT id AS conversation_id,agent_id,created_at FROM conversations WHERE id=%s AND lab_id=%s AND user_id=%s',
                       (conversation,actor['lab_id'],actor['id'])).fetchone()
        if not row:
            raise HTTPException(404,'not_found')
        return row

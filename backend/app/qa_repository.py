"""Read-side scope checks for conversations and current knowledge evidence."""
import re

from fastapi import HTTPException

from backend.app.async_tasks.service import connect

SCOPE = """lab_id=%s AND (%s::uuid IS NULL OR device_id=%s OR device_id IS NULL)"""
FIELDS = 'id AS chunk_id,material_id,version,location,content'


def new_conversation(actor, key):
    with connect() as db:
        identity = (actor['lab_id'], actor['id'], key)
        db.execute('''INSERT INTO conversations (lab_id,user_id,request_key) VALUES (%s,%s,%s)
            ON CONFLICT (lab_id,user_id,request_key) DO NOTHING''', identity)
        return db.execute('''SELECT id AS conversation_id FROM conversations
            WHERE lab_id=%s AND user_id=%s AND request_key=%s''', identity).fetchone()


def authorize(actor, conversation, device):
    with connect() as db:
        found = db.execute('SELECT 1 FROM conversations WHERE id=%s AND lab_id=%s AND user_id=%s',
                           (conversation, actor['lab_id'], actor['id'])).fetchone()
        if not found:
            raise HTTPException(404, 'not_found')
        if device and not db.execute('SELECT 1 FROM devices WHERE id=%s AND lab_id=%s',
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
        lexical = db.execute(f'''SELECT {FIELDS} FROM searchable_chunks
            CROSS JOIN LATERAL (SELECT count(*) AS matches FROM unnest(%s::text[]) AS terms(word)
                WHERE strpos(lower(content), terms.word)>0) AS scored
            WHERE {SCOPE} AND scored.matches>0
            ORDER BY scored.matches DESC, id LIMIT 8''', (keywords(question), *scope)).fetchall()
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

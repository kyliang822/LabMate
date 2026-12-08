from uuid import uuid4

import pytest

from backend.app import qa_repository
from backend.app.async_tasks.service import connect, submit
from worker import tasks


@pytest.mark.parametrize('question',['calibration','设备说明','设备 calibration','missingterm'])
def test_indexed_candidates_preserve_exact_lexical_results(setup,monkeypatch,question):
    tokens, _, _, users=setup
    monkeypatch.setattr(tasks,'embed_chunks',lambda chunks: ('fixture',2,[[1.,0.] for _ in chunks]))
    with connect() as db:
        actor=db.execute('SELECT * FROM app_users WHERE id=%s',(users[0],)).fetchone()
        foreign=db.execute('SELECT * FROM app_users WHERE id=%s',(users[1],)).fetchone()
    for owner,text in [(actor,'calibration 设备说明：蓝色指示灯'),(actor,'设备说明：查看状态'),
                       (actor,'calibrated fixture'),(foreign,'calibration 设备说明：foreign fixture')]:
        task=submit(owner,None,uuid4().hex,text.encode(),'.txt',uuid4())
        assert tasks.process_material(task)=='ready'
    words=qa_repository.keywords(question)
    with connect() as db:
        baseline=db.execute('''SELECT id AS chunk_id FROM searchable_chunks
            CROSS JOIN LATERAL(SELECT count(*) AS matches FROM unnest(%s::text[]) AS terms(word)
                WHERE strpos(lower(content),terms.word)>0) AS scored
            WHERE lab_id=%s AND device_id IS NULL AND scored.matches>0
            ORDER BY scored.matches DESC,id LIMIT 8''',(words,actor['lab_id'])).fetchall()
    optimized=qa_repository.retrieve(actor,None,question,None)
    assert [r['chunk_id'] for r in optimized]==[r['chunk_id'] for r in baseline]
    assert all('foreign' not in row['content'] for row in optimized)

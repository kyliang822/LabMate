"""Compare identical authorized lexical queries on synthetic data, rolled back afterward."""
import argparse
import json
import math
import statistics
import time
from pathlib import Path
from uuid import uuid4

from backend.app.async_tasks.service import connect
from backend.app.qa_repository import LEXICAL_SQL


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    if args.output.exists():
        parser.error('output must be unused')
    optimized=LEXICAL_SQL
    baseline=optimized.replace(' AND search_grams && %s::text[]','')
    with connect() as db:
        database=db.execute('SELECT current_database() AS name').fetchone()['name']
        if 'test' not in database:
            parser.error('isolated test database required')
        try:
            labs=[uuid4(),uuid4()]
            for lab in labs:
                user, material, version=uuid4(),uuid4(),uuid4()
                db.execute('INSERT INTO labs VALUES (%s,%s)',(lab,'synthetic benchmark lab'))
                db.execute("INSERT INTO app_users(id,lab_id,role) VALUES (%s,%s,'admin')",(user,lab))
                db.execute('INSERT INTO materials(id,lab_id,owner_id) VALUES (%s,%s,%s)',(material,lab,user))
                db.execute('''INSERT INTO material_versions
                    (id,lab_id,owner_id,storage_key,sha256,media_type,material_id,ready_at,embedding_model,embedding_dimensions,chunk_strategy)
                    VALUES (%s,%s,%s,%s,%s,'txt',%s,now(),'fixture',2,'fixture')''',
                    (version,lab,user,uuid4().hex,'0'*64,material))
                db.execute('''INSERT INTO material_chunks(id,version_id,chunk_index,content,location,embedding)
                    SELECT gen_random_uuid(),%s,i,
                    CASE WHEN i %% 500=0 THEN 'calibration blue indicator fixture '
                    ELSE 'routine equipment documentation safe checks fixture ' END || i::text,
                    'fixture:' || i::text,'[1,0]'::vector FROM generate_series(1,15000) AS n(i)''',(version,))
                db.execute('UPDATE materials SET current_version_id=%s WHERE id=%s',(version,material))
            # Only the isolated test database is analyzed; all synthetic rows roll back.
            db.execute('ANALYZE material_chunks')
            db.execute('ANALYZE material_versions')
            db.execute('ANALYZE materials')
            params=(['calibration'],labs[0],None,None)
            variants=[('baseline',baseline,params),('indexed',optimized,(*params,['ca']))]
            samples={name:[] for name,_,_ in variants}
            expected=None
            for iteration in range(35):
                # Alternate order to reduce warm-cache ordering bias; discard warmups.
                for name,query,values in variants[::1 if iteration%2 else -1]:
                    began=time.perf_counter()
                    rows=db.execute(query,values).fetchall()
                    elapsed=(time.perf_counter()-began)*1000
                    ids=[str(r['chunk_id']) for r in rows]
                    if expected is None:
                        expected=ids
                    assert ids==expected and len(rows)==8
                    if iteration>=5:
                        samples[name].append(elapsed)
            plans={}
            for name,query,values in variants:
                plans[name]=db.execute('EXPLAIN (ANALYZE,BUFFERS,FORMAT JSON) '+query,values).fetchone()['QUERY PLAN']
            report={'dataset':'synthetic-lexical-v1','rows':30000,'labs':2,'rows_per_lab':15000,
                    'query':'calibration','returned':8,'samples_per_variant':30,'warmups':5,
                    'same_results':True,'scope':'one authorized lab, general materials only',
                    'metrics':{name:{'median_ms':statistics.median(values),
                        'p95_ms':sorted(values)[math.ceil(.95*len(values))-1],'samples_ms':values}
                        for name,values in samples.items()},'plans':plans,
                    'limits':'Synthetic single-client lexical query, not an HTTP throughput or vector benchmark.'}
            args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
            print(json.dumps({name:{k:v for k,v in values.items() if k!='samples_ms'}
                              for name,values in report['metrics'].items()}))
        finally:
            db.rollback()


if __name__=='__main__':
    main()

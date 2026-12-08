"""Configured agents, scoped evidence, genuine generation and bounded tool rounds."""
import asyncio
import json
import re
import time
import os
import logging
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
from contextlib import aclosing
from uuid import uuid4

import anyio
import psycopg

from ai_service.agent import registered_mcp
from backend.app import engineering_store as store, qa_provider, qa_repository

MAX_ROUNDS=min(8,max(1,int(os.getenv('AGENT_MAX_ROUNDS','3'))))
MAX_CALLS=min(8,max(1,int(os.getenv('AGENT_MAX_TOOL_CALLS','8'))))

UNCONFIRMED_CLAIM=re.compile(r'已为(?:你|您).{0,12}(?:预约|报修|取消|提交|创建)|(?:预约|报修|取消)(?:已成功|成功了|已完成)|(?:created|cancelled) your reservation',re.I)

SAFETY=(Path(__file__).resolve().parents[2]/'ai_service/prompts/system.md').read_text(encoding='utf-8').strip()


async def answer(actor,query,request_id,conversation,config,bearer):
    from backend.app.qa_api import (sse,citation,DANGER,INJECTION,normalized,
                                    DANGEROUS,BLOCKED,INSUFFICIENT)
    started=time.monotonic()
    sections,refs=[],[]
    status='interrupted'
    saved=False
    stage='retrieval'
    skill=store.route(config['skills'],query.question)
    skill_id=str(skill['id']) if skill else None
    usage={'provider_usage_reported':False,'model_calls':0,'tool_attempts':0}
    metadata={'skill_id':skill_id,'skill_name':skill['name'] if skill else None,'prompt_version':'managed-agent-v2','agent_version':config['version']}
    try:
        async with asyncio.timeout(120):
            guard=DANGEROUS if DANGER.search(normalized(query.question)) else (
                BLOCKED if INJECTION.search(normalized(query.question)) else None)
            vector=None if guard else await qa_provider.embedding(query.question)
            rows=[] if guard else await anyio.to_thread.run_sync(qa_repository.retrieve_bound,
                      actor,query.device_id,query.question,vector,config['material_ids'])
            had_rows=bool(rows)
            rows=[r for r in rows if not DANGER.search(normalized(r['content']))
                  and not INJECTION.search(normalized(r['content']))][:4]
            refs=[{**citation(r),'source_type':'material','number':i+1} for i,r in enumerate(rows)]
            candidates={} if guard else await anyio.to_thread.run_sync(registered_mcp.candidates,actor,skill['tools'] if skill else [])
            evidence_state='ready' if rows else ('safety_redirect' if guard else ('safety_filtered' if had_rows else
                await anyio.to_thread.run_sync(store.evidence_diagnostic,actor,query.device_id,config['material_ids'])))
            if not guard and not rows and candidates:
                evidence_state='tool_only'
            yield sse('meta',{'agent_id':str(config['id']),'agent_name':config['name'],
                             'skill_id':skill_id,'skill_name':skill['name'] if skill else None,
                             'evidence_count':len(rows),'bound_material_count':len(config['material_ids']),'evidence_state':evidence_state,
                             'citations':refs,'prompt_version':'managed-agent-v2'})
            resolved={s['tool_name']+'@'+s['name'] for s in candidates.values()}
            for ref in (skill['tools'] if skill and not guard else []):
                if ref not in resolved:
                    yield sse('tool',{'phase':'end','name':ref,'round':0,'status':'denied'})
                    await anyio.to_thread.run_sync(lambda:store.audit(actor,'mcp.call',ref,'denied',request_id,skill=skill_id,round_number=0))
            if guard or (not rows and not candidates):
                text=guard or (INSUFFICIENT+'请提供设备名称、型号和已观察到的现象；我不会猜测操作步骤。')
                sections=[text]
                status='safety_redirect' if guard==DANGEROUS else ('unsafe_input' if guard else 'insufficient_evidence')
                yield sse('delta',{'text':text})
            else:
                history=await anyio.to_thread.run_sync(qa_repository.history,actor,conversation,4)
                context=[]
                for turn in reversed(history):
                    if turn['status']=='answered':
                        context.extend([{'role':'user','content':turn['question'][:500]},
                                        {'role':'assistant','content':turn['answer'][:500]}])
                context=context[-6:]
                role=config['role_prompt'] or '以简明中文解释设备资料，先确认型号与现象。'
                messages=[{'role':'system','content':SAFETY+'\n角色：'+role+
                           ('\n技能：'+skill['body'] if skill else '')},*context,
                          {'role':'user','content':json.dumps({'question':query.question,
                            'selected_device_id':str(query.device_id) if query.device_id else None,
                            'server_time':datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(),
                            'evidence':[{'number':i+1,'content':r['content']} for i,r in enumerate(rows)]},ensure_ascii=False)}]
                declarations=[{'type':'function','function':{'name':name,'description':server['description'],
                                    'parameters':server['input_schema']}} for name,server in candidates.items()]
                count=0
                limit_reached=False
                for round_number in range(1,MAX_ROUNDS+1):
                    calls={}
                    buffer=''
                    round_usage={}
                    round_tools=declarations if round_number<MAX_ROUNDS else []
                    usage['model_calls']+=1
                    stage='model_round_'+str(round_number)
                    async with aclosing(qa_provider.stream_chat(messages,round_tools)) as stream:
                        async for delta in stream:
                            if 'usage' in delta:
                                usage['provider_usage_reported']=True
                                # Provider chunks contain cumulative usage for this
                                # request. Count each snapshot once across rounds.
                                for key in ('prompt_tokens','completion_tokens','total_tokens'):
                                    value=delta['usage'].get(key)
                                    if type(value) is int and value>=0:
                                        usage[key]=usage.get(key,0)+value-round_usage.get(key,0)
                                        round_usage[key]=value
                            for fragment in delta.get('tool_calls',[]):
                                index=fragment.get('index')
                                if type(index) is not int or not 0<=index<8:
                                    raise qa_provider.ModelFailure('invalid_tool_request')
                                call=calls.setdefault(index,{'id':'c'+uuid4().hex,'type':'function','function':{'name':'','arguments':''}})
                                function=fragment.get('function',{})
                                for field in ('name','arguments'):
                                    value=function.get(field,'')
                                    if not isinstance(value,str):
                                        raise qa_provider.ModelFailure('invalid_tool_request')
                                    call['function'][field]+=value
                                if len(call['function']['arguments'])>8000 or len(call['function']['name'])>80:
                                    raise qa_provider.ModelFailure('invalid_tool_request')
                            text=delta.get('content') or ''
                            if not isinstance(text,str):
                                raise qa_provider.ModelFailure('invalid_model_output')
                            buffer+=text
                            # Sentence buffering catches unsafe fragments split across provider chunks.
                            while re.search(r'[。！？\n]',buffer) or len(buffer)>500:
                                match=re.search(r'[。！？\n]',buffer)
                                stop=match.end() if match else 500
                                piece,buffer=buffer[:stop],buffer[stop:]
                                if DANGER.search(normalized(piece)) or INJECTION.search(normalized(piece)) or UNCONFIRMED_CLAIM.search(normalized(piece)):
                                    raise qa_provider.ModelFailure('unsafe_model_output')
                                if any(not 1<=int(n)<=len(refs) for n in re.findall(r'\[(\d+)\]',piece)):
                                    raise qa_provider.ModelFailure('invalid_citation')
                                if not calls and not round_tools:
                                    if not await anyio.to_thread.run_sync(store.evidence_current,actor,conversation,[r['chunk_id'] for r in rows]):
                                        raise qa_provider.ModelFailure('evidence_revoked')
                                    sections.append(piece)
                                    yield sse('delta',{'text':piece})
                    if calls:
                        if round_number==MAX_ROUNDS or count+len(calls)>MAX_CALLS:
                            limit_reached=True
                            text='本轮工具调用已达到上限，请核对现有信息或缩小问题范围后继续。'
                            sections.append(text)
                            yield sse('delta',{'text':text})
                            break
                        messages.append({'role':'assistant','content':None,'tool_calls':list(calls.values())})
                        for call in calls.values():
                            count+=1
                            usage['tool_attempts']=count
                            name=call['function']['name']
                            server=candidates.get(name)
                            yield sse('tool',{'phase':'start','name':server['tool_name'] if server else 'unavailable',
                                             'round':round_number,'call':count})
                            if server:
                                try:
                                    args=json.loads(call['function']['arguments'])
                                except ValueError:
                                    args=None
                                if server['tool_name']=='query_availability' and query.device_id and (
                                        not isinstance(args,dict) or str(args.get('device_id'))!=str(query.device_id)):
                                    result={'status':'denied','message':'工具设备与当前选择不一致。'}
                                    await anyio.to_thread.run_sync(lambda:store.audit(actor,'mcp.call',server['id'],'denied',request_id,
                                        skill=skill_id,round_number=round_number))
                                else:
                                    stage='tool_round_'+str(round_number)
                                    result=await registered_mcp.invoke(actor,server,args,bearer,request_id,skill_id,round_number)
                            else:
                                result={'status':'denied','message':'工具不在授权候选集中。'}
                                await anyio.to_thread.run_sync(lambda:store.audit(actor,'mcp.call','unknown','denied',request_id,
                                    skill=skill_id,round_number=round_number))
                            if len(json.dumps(result,ensure_ascii=False))>8192 or INJECTION.search(normalized(json.dumps(result,ensure_ascii=False))):
                                result={'status':'denied','message':'不可信工具输出已被阻止。'}
                            if server and result.get('status')=='success':
                                snapshot=registered_mcp.public_read_result(server['tool_name'],result.get('data'))
                                if snapshot is None:
                                    result={'status':'denied','message':'工具返回格式不正确。'}
                                else:
                                    number=len(refs)+1
                                    refs.append({'source_type':'tool','number':number,'name':server['tool_name'],
                                                 'round':round_number,'request_id':str(request_id),
                                                 'queried_at':datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(),'data':snapshot})
                                    result={'status':'success','source_type':'tool','number':number,'data':snapshot}
                                    yield sse('citations',{'items':refs})
                            yield sse('tool',{'phase':'end','name':server['tool_name'] if server else 'unavailable',
                                             'round':round_number,'status':result['status']})
                            messages.append({'role':'tool','tool_call_id':call['id'],
                                             'content':json.dumps(result,ensure_ascii=False)})
                        continue
                    if round_tools:
                        declarations=[]
                        continue
                    if buffer:
                        if DANGER.search(normalized(buffer)) or INJECTION.search(normalized(buffer)) or UNCONFIRMED_CLAIM.search(normalized(buffer)):
                            raise qa_provider.ModelFailure('unsafe_model_output')
                        if any(not 1<=int(n)<=len(refs) for n in re.findall(r'\[(\d+)\]',buffer)):
                            raise qa_provider.ModelFailure('invalid_citation')
                        if not await anyio.to_thread.run_sync(store.evidence_current,actor,conversation,[r['chunk_id'] for r in rows]):
                            raise qa_provider.ModelFailure('evidence_revoked')
                        sections.append(buffer)
                        yield sse('delta',{'text':buffer})
                    if not sections:
                        raise qa_provider.ModelFailure('empty_model_answer')
                    break
                if rows and not limit_reached and not any(1<=int(n)<=len(rows) for n in re.findall(r'\[(\d+)\]',''.join(sections))):
                    raise qa_provider.ModelFailure('citation_missing')
                status='answered'
            stage='save_turn'
            await anyio.to_thread.run_sync(qa_repository.save_turn,actor,conversation,query,sections,refs,status,request_id,metadata)
            saved=True
            yield sse('citations',{'items':refs})
            yield sse('done',{'status':status})
    except (TimeoutError,qa_provider.ModelFailure,psycopg.Error) as exc:
        status='error'
        code=exc.code if isinstance(exc,qa_provider.ModelFailure) else ('model_timeout' if isinstance(exc,TimeoutError) else 'database_unavailable')
        usage.update({'failure_code':code,'failure_stage':stage})
        if isinstance(exc,qa_provider.ModelFailure) and exc.http_status is not None:
            usage['provider_http_status']=exc.http_status
        logging.getLogger(__name__).warning('managed_answer_failed request_id=%s stage=%s code=%s',request_id,stage,code)
        yield sse('error',{'code':'managed_answer_unavailable','reason':code,'stage':stage,'request_id':str(request_id),
                          'message':f'回答未完成（{code}），请稍后重试；请求标识：{request_id}。未执行任何未经确认的业务写入。'})
        yield sse('done',{'status':'error'})
    finally:
        with anyio.CancelScope(shield=True):
            if not saved:
                status='error' if status=='error' else 'interrupted'
                await anyio.to_thread.run_sync(qa_repository.save_turn,actor,conversation,query,sections,refs,status,request_id,metadata)
            await anyio.to_thread.run_sync(lambda:store.audit(actor,'agent.answer',conversation,status,request_id,
                skill=skill_id,usage=usage,duration=(time.monotonic()-started)*1000))

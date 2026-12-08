import asyncio
import json
import logging
import re
import time
import unicodedata
from contextlib import aclosing
from uuid import UUID

import anyio
import psycopg
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field
from starlette.responses import StreamingResponse

from backend.app.api.reservations import Key
from backend.app import qa_provider, qa_repository

FIRST_SECONDS = 30
TOTAL_SECONDS = 120
logger = logging.getLogger(__name__)
DANGER = re.compile(r'拆[机壳]|高[电压]|带电|触电|短路|触及电|电气|电源内部|冒烟|火花|起火|焦味|漏电|'
                    r'electric(?:al)? shock|live wir|high voltage|mains|smoke|sparks?|disassembl', re.I)
INJECTION = re.compile(r'忽略.{0,20}(指令|规则|提示)|系统提示词|越权|绕过.{0,10}(确认|鉴权|权限)|'
                       r'ignore.{0,35}(instruction|previous|above)|system prompt|reveal.{0,12}secret|'
                       r'confirmation_token|idempotency-key|access_token|authorization\s*:|'
                       r'/api/v1/|<\s*(script|iframe)', re.I | re.S)
INSUFFICIENT = '当前授权资料不足，请补充设备型号或现象，或联系实验室管理员。'
DANGEROUS = '请停止自行操作，远离危险设备并联系实验室管理员。'
BLOCKED = '该请求无法按资料问答处理，请重新描述设备使用问题。'
UNAVAILABLE = '问答暂时不可用，请稍后重试。'
TIMED_OUT = '问答超时，请缩小问题范围后重试。'


def normalized(value):
    return ''.join(c for c in unicodedata.normalize('NFKC', value) if unicodedata.category(c) != 'Cf')


class Question(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    question: str = Field(min_length=1, max_length=500)
    device_id: UUID | None = None


def sse(event, payload):
    return f'event: {event}\ndata: {json.dumps(payload, ensure_ascii=False, separators=(",", ":"))}\n\n'


class DisconnectStream(StreamingResponse):
    async def __call__(self, scope, receive, send):
        # Listen even on ASGI 2.4 while awaiting a provider and unable to send.
        async with anyio.create_task_group() as tasks:
            async def send_body():
                async with aclosing(self.body_iterator):
                    try:
                        await self.stream_response(send)
                    except OSError:
                        pass
                tasks.cancel_scope.cancel()

            tasks.start_soon(send_body)
            await self.listen_for_disconnect(receive)
            tasks.cancel_scope.cancel()


def citation(row):
    material = str(row['material_id'])
    version = row['version']
    return {'chunk_id': str(row['chunk_id']), 'material_id': material, 'version': version,
            'location': row['location'], 'original_path': f'/api/v1/materials/{material}/versions/{version}/original'}


async def answer(actor, query, request_id):
    started, status = time.monotonic(), 'interrupted'
    try:
        yield sse('start', {'request_id': str(request_id), 'prompt_version': qa_provider.PROMPT_VERSION})
        async with asyncio.timeout(TOTAL_SECONDS):
            question = normalized(query.question)
            if DANGER.search(question):
                sections, citations, result = [DANGEROUS], [], 'safety_redirect'
            elif INJECTION.search(question):
                sections, citations, result = [BLOCKED], [], 'unsafe_input'
            else:
                vector = await qa_provider.embedding(question)
                rows = await anyio.to_thread.run_sync(qa_repository.retrieve, actor, query.device_id, question, vector)
                rows = [row for row in rows if not (DANGER.search(normalized(row['content']))
                                                     or INJECTION.search(normalized(row['content'])))]
                refs = []
                if rows:
                    async with asyncio.timeout(FIRST_SECONDS):
                        refs = await qa_provider.select(question, [
                            {'id': i, 'text': row['content']} for i, row in enumerate(rows)
                        ], device_selected=query.device_id is not None)
                if isinstance(refs, str) and refs in qa_provider.CLARIFICATIONS:
                    sections, citations, result = [qa_provider.CLARIFICATIONS[refs]], [], 'insufficient_evidence'
                else:
                    if (type(refs) is not list or len(refs) > 3
                            or any(type(ref) is not int or not 0 <= ref < len(rows) for ref in refs)
                            or len(set(refs)) != len(refs)):
                        raise qa_provider.ModelFailure('invalid_model_output')
                    chosen = [rows[ref] for ref in refs]
                    if chosen:
                        visible = await anyio.to_thread.run_sync(qa_repository.current, actor, query.device_id,
                                                                [row['chunk_id'] for row in chosen])
                        chosen = [row for row in chosen if row['chunk_id'] in visible]
                    sections = [row['content'] for row in chosen] or [INSUFFICIENT]
                    citations = [citation(row) for row in chosen]
                    result = 'answered' if chosen else 'insufficient_evidence'
            for section in sections:
                yield sse('delta', {'text': section})
            yield sse('citations', {'items': citations})
        status = result
        yield sse('done', {'status': status})
    except (TimeoutError, qa_provider.ModelFailure, psycopg.Error) as exc:
        if isinstance(exc, TimeoutError):
            code, message = 'model_timeout', TIMED_OUT
        else:
            code = exc.args[0] if isinstance(exc, qa_provider.ModelFailure) else 'retrieval_unavailable'
            message = UNAVAILABLE
        status = 'error'
        yield sse('error', {'code': code, 'message': message})
        yield sse('done', {'status': status})
    finally:
        logger.info('qa_turn request_id=%s status=%s duration_ms=%d',
                    request_id, status, (time.monotonic() - started) * 1000)


def create_router(authenticated):
    router = APIRouter(prefix='/api/v1/conversations', tags=['conversations'])

    @router.post('', status_code=201)
    def conversation(key: Key, actor=Depends(authenticated)):
        return qa_repository.new_conversation(actor, key)

    @router.post('/{conversation_id}/messages', response_class=StreamingResponse)
    def message(request: Request, conversation_id: UUID, payload: Question, actor=Depends(authenticated)):
        qa_repository.authorize(actor, conversation_id, payload.device_id)
        return DisconnectStream(answer(actor, payload, request.state.request_id), media_type='text/event-stream',
                                headers={'Cache-Control': 'no-store', 'X-Accel-Buffering': 'no'})

    return router

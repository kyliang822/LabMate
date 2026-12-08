import asyncio
import json

import httpx
import pytest

from backend.app import qa_provider


def test_provider_yields_before_stream_finishes_and_sends_stream_true(monkeypatch):
    async def run():
        gate=asyncio.Event()
        original=httpx.AsyncClient
        requests=[]

        class Body(httpx.AsyncByteStream):
            async def __aiter__(self):
                yield b'data: {"choices":[{"delta":{"content":"first."}}]}\n\n'
                await gate.wait()
                yield b'data: {"choices":[{"delta":{"content":"second."},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n'

        async def receive(request):
            requests.append(json.loads(request.content))
            return httpx.Response(200,stream=Body(),headers={'content-type':'text/event-stream'})

        monkeypatch.setattr(qa_provider,'configuration',lambda _: ('https://fixture.invalid/v1','fixture','not-a-real-key'))
        monkeypatch.setattr(httpx,'AsyncClient',lambda **kwargs:original(**kwargs,transport=httpx.MockTransport(receive)))
        stream=qa_provider.stream_chat([{'role':'user','content':'test'}],[])
        assert (await asyncio.wait_for(stream.__anext__(),1))['content']=='first.'
        next_event=asyncio.create_task(stream.__anext__())
        await asyncio.sleep(.01)
        assert not next_event.done()
        gate.set()
        assert (await next_event)['content']=='second.'
        assert [e async for e in stream]==[]
        assert requests[0]['stream'] is True and 'tools' not in requests[0]
    asyncio.run(run())


def test_provider_truncated_stream_is_not_success(monkeypatch):
    async def run():
        original=httpx.AsyncClient
        async def receive(request):
            return httpx.Response(200,content=b'data: {"choices":[{"delta":{"content":"partial"}}]}\n\n')
        monkeypatch.setattr(qa_provider,'configuration',lambda _:('https://fixture.invalid','fixture','fixture'))
        monkeypatch.setattr(httpx,'AsyncClient',lambda **kwargs:original(**kwargs,transport=httpx.MockTransport(receive)))
        with pytest.raises(qa_provider.ModelFailure,match='model_stream_interrupted'):
            async for _ in qa_provider.stream_chat([],[]):
                pass
    asyncio.run(run())


def test_provider_http_failure_preserves_only_safe_status(monkeypatch):
    async def run():
        original=httpx.AsyncClient
        async def receive(request):
            return httpx.Response(400,json={'error':'private provider diagnostics must not escape'})
        monkeypatch.setattr(qa_provider,'configuration',lambda _:('https://fixture.invalid','fixture','fixture'))
        monkeypatch.setattr(httpx,'AsyncClient',lambda **kwargs:original(**kwargs,transport=httpx.MockTransport(receive)))
        with pytest.raises(qa_provider.ModelFailure) as caught:
            async for _ in qa_provider.stream_chat([],[]):
                pass
        assert caught.value.code=='model_http_error' and caught.value.http_status==400
        assert 'private' not in str(caught.value)
    asyncio.run(run())


def test_tool_snapshot_excludes_undeclared_metadata():
    from ai_service.agent.registered_mcp import public_read_result
    assert public_read_result('query_availability',{'available':True,'api_key':'must-not-escape'})=={'available':True}
    assert public_read_result('query_availability',{'available':'yes'}) is None
    assert public_read_result('query_devices',{'items':'not-a-list'}) is None


def test_sse_envelope_overhead_does_not_count_as_generated_text(monkeypatch):
    async def run():
        original=httpx.AsyncClient
        # 300KB of repeated gateway metadata, only 1100 bytes of generated text.
        frame='data: '+json.dumps({'choices':[{'delta':{'content':'a'}}],'gateway_padding':'x'*250})+'\n\n'
        async def receive(request):
            return httpx.Response(200,content=(frame*1100+'data: [DONE]\n\n').encode())
        monkeypatch.setattr(qa_provider,'configuration',lambda _:('https://fixture.invalid','fixture','fixture'))
        monkeypatch.setattr(httpx,'AsyncClient',lambda **kwargs:original(**kwargs,transport=httpx.MockTransport(receive)))
        assert len([d async for d in qa_provider.stream_chat([],[])])==1100
    asyncio.run(run())


def test_large_generated_content_is_still_rejected(monkeypatch):
    async def run():
        original=httpx.AsyncClient
        frame='data: '+json.dumps({'choices':[{'delta':{'content':'a'*10000}}]})+'\n\n'
        async def receive(request):
            return httpx.Response(200,content=(frame*7+'data: [DONE]\n\n').encode())
        monkeypatch.setattr(qa_provider,'configuration',lambda _:('https://fixture.invalid','fixture','fixture'))
        monkeypatch.setattr(httpx,'AsyncClient',lambda **kwargs:original(**kwargs,transport=httpx.MockTransport(receive)))
        with pytest.raises(qa_provider.ModelFailure,match='model_output_limit'):
            async for _ in qa_provider.stream_chat([],[]):
                pass
    asyncio.run(run())

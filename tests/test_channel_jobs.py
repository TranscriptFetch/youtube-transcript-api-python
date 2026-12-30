"""Channel jobs, listing options, search transcripts and the other 2.6.0 parts."""

from __future__ import annotations

import inspect
import json
from typing import Any

import httpx
import pytest

from transcriptfetch import (
    APIError,
    APITimeoutError,
    AsyncTranscriptFetch,
    IdempotencyConflictError,
    TranscriptFetch,
)

BASE = "https://example.test"
JOB = {"kind": "channel_job", "id": "cjob_1", "status": "running", "channel": "@c"}


@pytest.fixture(params=[False, True], ids=["sync", "async"])
def asynchronous(request: Any) -> bool:
    return bool(request.param)


def setup(asynchronous: bool, *replies: Any) -> tuple[Any, list[httpx.Request]]:
    """A client that answers with `replies` in order (a dict is the data block)."""
    requests: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        reply = replies[min(len(requests), len(replies)) - 1]
        if isinstance(reply, httpx.Response):
            return reply
        return httpx.Response(200, json={"ok": True, "data": reply})

    transport = httpx.MockTransport(handle)
    http: Any = (httpx.AsyncClient if asynchronous else httpx.Client)(
        base_url=BASE, transport=transport
    )
    client_class: Any = AsyncTranscriptFetch if asynchronous else TranscriptFetch
    return client_class(api_key="test-only", max_retries=0, http_client=http), requests


async def resolve(value: Any) -> Any:
    return await value if inspect.isawaitable(value) else value


async def collect(value: Any) -> list[Any]:
    if hasattr(value, "__aiter__"):
        return [item async for item in value]
    return list(value)


async def test_create(asynchronous: bool) -> None:
    client, requests = setup(
        asynchronous, {**JOB, "status": "queued", "webhook_secret": "whsec_x", "new": 1}
    )
    job = await resolve(
        client.channel_jobs.create(
            "@c", max_videos=500, transcripts={"timestamps": False, "chunks": True}
        )
    )
    assert (job.id, job.status, job.webhook_secret) == ("cjob_1", "queued", "whsec_x")
    assert "whsec_x" not in repr(job)
    assert requests[0].headers["idempotency-key"]
    assert json.loads(requests[0].content) == {
        "channel": "@c",
        "max_videos": 500,
        "transcripts": {"timestamps": False, "chunks": True},
    }


async def test_create_job_limit_is_not_an_idempotency_conflict(asynchronous: bool) -> None:
    error = {"code": "job_limit_reached", "number": 2004, "message": "Too many jobs."}
    client, _ = setup(asynchronous, httpx.Response(409, json={"ok": False, "error": error}))
    with pytest.raises(APIError) as caught:
        await resolve(client.channel_jobs.create("@c"))
    assert caught.value.code == "job_limit_reached"
    assert not isinstance(caught.value, IdempotencyConflictError)


async def test_wait_polls_until_the_job_ends(asynchronous: bool) -> None:
    failed = {**JOB, "status": "failed", "error": {"code": "not_found", "message": "Gone."}}
    client, requests = setup(asynchronous, JOB, {**failed, "results": [], "next_cursor": None})
    job = await resolve(client.channel_jobs.wait("cjob_1", poll_interval=0))
    assert job.status == "failed" and job.error.code == "not_found"
    assert job.results is None
    assert [r.url.params["limit"] for r in requests] == ["1", "1"]


async def test_wait_times_out(asynchronous: bool) -> None:
    client, _ = setup(asynchronous, JOB)
    with pytest.raises(APITimeoutError, match="still running"):
        await resolve(client.channel_jobs.wait("cjob_1", timeout=0))


async def test_results_reads_every_page(asynchronous: bool) -> None:
    first = [{"video_id": "a", "outcome": "ok", "text": "hi"}, {"video_id": "b",
             "outcome": "ok", "text": "", "expired": True}]
    second = [{"video_id": "c", "outcome": "pending"}]
    client, requests = setup(
        asynchronous,
        {**JOB, "results": first, "next_cursor": "2"},
        {**JOB, "results": second, "next_cursor": None},
    )
    results = await collect(client.channel_jobs.results("cjob_1", limit=2))
    assert [(r.video_id, r.outcome, r.expired) for r in results] == [
        ("a", "ok", False), ("b", "ok", True), ("c", "pending", False)
    ]
    assert dict(requests[1].url.params) == {"cursor": "2", "limit": "2"}


async def test_list_and_cancel(asynchronous: bool) -> None:
    client, requests = setup(
        asynchronous,
        {"kind": "channel_job_list", "jobs": [JOB]},
        {**JOB, "status": "cancelled"},
    )
    listed = await resolve(client.channel_jobs.list())
    assert listed.jobs[0].id == "cjob_1"
    cancelled = await resolve(client.channel_jobs.cancel("cjob_1"))
    assert cancelled.status == "cancelled"
    assert requests[1].method == "DELETE"


async def test_channel_playlists_and_typed_search(asynchronous: bool) -> None:
    details = {"channelId": "UC1", "url": "u", "title": "C", "videoCount": 3}
    client, requests = setup(
        asynchronous,
        {
            "kind": "playlist_list",
            "channel": details,
            "playlists": [{"playlistId": "PL1", "url": "u", "videoCount": 2}],
        },
        {"kind": "channel_list", "channels": [{"channelId": "UC1", "subscribers": 5}]},
        {"kind": "playlist_list", "playlists": [{"playlistId": "PL2"}]},
        {"kind": "video_list", "videos": [], "channel": details, "notice": "No Live tab."},
    )
    tf = client.transcripts
    playlists = await resolve(tf.channel_playlists("@c"))
    assert playlists.playlists[0].playlist_id == "PL1" and playlists.channel.video_count == 3
    assert (await resolve(tf.search_channels("q"))).channels[0].subscribers == 5
    assert (await resolve(tf.search_playlists("q"))).playlists[0].playlist_id == "PL2"
    videos = await resolve(tf.channel("@c", tab="live"))
    assert videos.notice == "No Live tab." and videos.channel.channel_id == "UC1"
    assert [json.loads(r.content) for r in requests[:3]] == [
        {"channel": "@c", "tab": "playlists"},
        {"query": "q", "type": "channel"},
        {"query": "q", "type": "playlist"},
    ]


async def test_search_with_transcripts(asynchronous: bool) -> None:
    row = {"videoId": "a", "transcript": {"outcome": "ok", "text": "hi"}}
    client, requests = setup(
        asynchronous, {"kind": "video_list", "videos": [row], "next_cursor": None}
    )
    [video] = await collect(
        client.transcripts.iter_search(
            "q", platform="youtube", captions=True, transcripts=True, limit=10
        )
    )
    assert video.transcript.outcome == "ok" and video.transcript.text == "hi"
    assert json.loads(requests[0].content) == {
        "query": "q", "platform": "youtube", "captions": True, "transcripts": True, "limit": 10
    }


async def test_word_times_and_job_progress(asynchronous: bool) -> None:
    transcript = {
        "video_id": "a",
        "word_timestamps": True,
        "segments": [{"text": "hi there", "words": [{"text": "hi", "start": 0.5},
                                                    {"text": "there", "start": None}]}],
    }
    processing = httpx.Response(
        200,
        json={"ok": True, "status": "processing", "job_id": "asr_1", "data": None,
              "progress": {"stage": "transcribing", "percent": 40}},
    )
    client, _ = setup(asynchronous, transcript, processing)
    t = await resolve(client.transcripts.video("a", timestamps="word"))
    assert t.word_timestamps is True
    assert [w.start for w in t.segments[0].words] == [0.5, None]
    job = await resolve(client.transcripts.job("asr_1"))
    assert job.progress.stage == "transcribing" and job.progress.percent == 40


async def test_close(asynchronous: bool) -> None:
    client, _ = setup(asynchronous, {})
    await resolve(client.close())

"""api-coverage.json lists what the SDK can send. Call every operation in it with
every argument set and check that exactly those fields reach the wire."""

from __future__ import annotations

import inspect
import json
import re
from pathlib import Path
from typing import Any, Callable

import httpx
import pytest

from transcriptfetch import AsyncTranscriptFetch, TranscriptFetch

COVERS: dict[str, list[str]] = json.loads(
    Path(__file__).parent.parent.joinpath("api-coverage.json").read_text()
)["covers"]

OPTIONS: Any = {"mode": "auto", "language": "en"}

CALLS: dict[str, Any] = {
    "POST /api/v2/transcripts/video": lambda tf: tf.transcripts.video(
        "v", mode="auto", language="en", timestamps="word", markdown=True, chunks=True,
        callback_url="https://example.test/hook",
    ),
    "POST /api/v2/transcripts/channel": [
        lambda tf: tf.transcripts.channel(
            "@c", tab="videos", sort="newest", query="q", since_video_id="v", limit=1, cursor="c"
        ),
        lambda tf: tf.transcripts.channel_playlists("@c", tab="podcasts", limit=1, cursor="c"),
    ],
    "POST /api/v2/transcripts/playlist": lambda tf: tf.transcripts.playlist(
        "PL1", limit=1, cursor="c"
    ),
    "POST /api/v2/transcripts/search": [
        lambda tf: tf.transcripts.search(
            "q", platform="youtube", upload_date="week", duration="long",
            sort="views", captions=True, transcripts=OPTIONS, limit=1, cursor="c",
        ),
        lambda tf: tf.transcripts.search_channels(
            "q", platform="youtube", sort="views", limit=1, cursor="c"
        ),
        lambda tf: tf.transcripts.search_playlists(
            "q", platform="youtube", sort="views", limit=1, cursor="c"
        ),
    ],
    "POST /api/v2/transcripts/batch": lambda tf: tf.transcripts.batch(
        ["v"], mode="auto", language="en", markdown=True, chunks=True
    ),
    "GET /api/v2/transcripts/jobs/{jobId}": lambda tf: tf.transcripts.job("x"),
    "POST /api/v2/monitors": lambda tf: tf.monitors.create(
        "@c", type="channel", platform="youtube", tab="videos",
        webhook_url="https://example.test/hook", interval_minutes=60, transcripts=True,
        markdown=True, chunks=True, name="n",
    ),
    "GET /api/v2/monitors": lambda tf: tf.monitors.list(since="mev_abcdef"),
    "GET /api/v2/monitors/{monitorId}": lambda tf: tf.monitors.get("x", since="mev_abcdef"),
    "PATCH /api/v2/monitors/{monitorId}": lambda tf: tf.monitors.update(
        "x", webhook_url=None, interval_minutes=60, transcripts=True, markdown=False,
        chunks=False, name=None, status="paused",
    ),
    "DELETE /api/v2/monitors/{monitorId}": lambda tf: tf.monitors.delete("x"),
    "GET /api/v2/monitors/{monitorId}/events": lambda tf: tf.monitors.events(
        "x", limit=1, cursor="c", since="mev_abcdef"
    ),
    "POST /api/v2/monitors/{monitorId}/check": lambda tf: tf.monitors.check("x"),
    "POST /api/v2/jobs/channel": lambda tf: tf.channel_jobs.create(
        "@c", platform="youtube", tab="videos", sort="newest", since_video_id="v",
        max_videos=1, transcripts=OPTIONS, webhook_url="https://example.test/hook",
    ),
    "GET /api/v2/jobs/channel": lambda tf: tf.channel_jobs.list(),
    "GET /api/v2/jobs/channel/{channelJobId}": lambda tf: tf.channel_jobs.get(
        "x", cursor="c", limit=1
    ),
    "DELETE /api/v2/jobs/channel/{channelJobId}": lambda tf: tf.channel_jobs.cancel("x"),
    "GET /api/v2/me": lambda tf: tf.me(),
    "GET /api/v2/health": lambda tf: tf.health(),
}

# Enough of every response for its model to parse.
REPLY = {"ok": True, "data": {"id": "x", "monitor_id": "x", "monitor": {"id": "x"}}}


def test_every_covered_operation_has_a_call() -> None:
    assert set(CALLS) == set(COVERS)


@pytest.mark.parametrize("asynchronous", [False, True], ids=["sync", "async"])
@pytest.mark.parametrize("operation", list(COVERS))
async def test_sends_exactly_what_is_covered(operation: str, asynchronous: bool) -> None:
    requests: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=REPLY)

    transport = httpx.MockTransport(handle)
    client_class: Any = AsyncTranscriptFetch if asynchronous else TranscriptFetch
    http: Any = (httpx.AsyncClient if asynchronous else httpx.Client)(
        base_url="https://example.test", transport=transport
    )
    client = client_class(api_key="test-only", http_client=http)
    calls: list[Callable[[Any], Any]] = CALLS[operation]
    if not isinstance(calls, list):
        calls = [calls]
    for call in calls:
        result = call(client)
        if inspect.isawaitable(result):
            await result

    assert len(requests) == len(calls)
    method, path = operation.split(" ")
    sent: set[str] = set()
    for request in requests:
        assert request.method == method
        assert re.fullmatch(re.sub(r"\{\w+\}", "x", path), request.url.path)
        body = json.loads(request.content) if request.content else {}
        sent.update(body, request.url.params.keys())
    assert sorted(sent) == sorted(COVERS[operation])

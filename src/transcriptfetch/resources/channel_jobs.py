"""Channel jobs (beta): a channel's or profile's transcripts as one background job.
Sync and async share the request and response helpers."""

from __future__ import annotations

import asyncio
import time
from typing import Any, AsyncIterator, Iterator, Literal, Optional
from urllib.parse import quote, urlencode

from ..errors import APITimeoutError
from ..models import ChannelJob, ChannelJobList, ChannelJobResult
from .transcripts import SearchTranscripts, _AsyncRequester, _options, _set, _SyncRequester

_BASE = "/api/v2/jobs/channel"
_FINISHED = ("completed", "failed", "cancelled")


def _path(job_id: str) -> str:
    return f"{_BASE}/{quote(job_id, safe='')}"


def _page(job_id: str, cursor: Optional[str], limit: Optional[int]) -> str:
    query = urlencode(_set(cursor=cursor, limit=limit))
    return _path(job_id) + (f"?{query}" if query else "")


def _job(env: dict[str, Any]) -> ChannelJob:
    return ChannelJob.model_validate(env["data"])


def _finished(job: ChannelJob) -> Optional[ChannelJob]:
    if job.status not in _FINISHED:
        return None
    # The poll read one result only; results() reads them all.
    job.results, job.next_cursor = None, None
    return job


def _pause(job: ChannelJob, deadline: Optional[float], poll_interval: float) -> float:
    if deadline is None:
        return poll_interval
    left = deadline - time.monotonic()
    if left <= 0:
        raise APITimeoutError(f"Channel job {job.id} is still {job.status}")
    return min(poll_interval, left)


class ChannelJobs:
    def __init__(self, client: _SyncRequester) -> None:
        self._c = client

    def create(
        self,
        channel: str,
        *,
        platform: Optional[Literal["youtube", "tiktok", "instagram"]] = None,
        tab: Optional[Literal["videos", "shorts", "live"]] = None,
        sort: Optional[Literal["newest", "popular", "oldest"]] = None,
        since_video_id: Optional[str] = None,
        max_videos: Optional[int] = None,
        transcripts: Optional[SearchTranscripts] = None,
        webhook_url: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> ChannelJob:
        """Start a job (beta). It answers at once, with the job ``queued``.

        ``channel`` is what :meth:`~Transcripts.channel` takes. ``tab`` and
        ``sort`` are YouTube only. ``transcripts`` defaults to caption
        transcripts with timestamps; ``{"mode": "auto"}`` also transcribes
        videos without captions from audio.

        Starting is free. The job is billed as it goes: 1 credit per listing
        page with videos and 1 per caption transcript delivered, audio
        transcription at its usual rate. With ``webhook_url``, save
        ``webhook_secret``: it is only returned here.
        """
        body = _set(
            channel=channel,
            platform=platform,
            tab=tab,
            sort=sort,
            since_video_id=since_video_id,
            max_videos=max_videos,
            transcripts=_options(transcripts),
            webhook_url=webhook_url,
        )
        env = self._c._request(
            "POST", _BASE, body=body, idempotent=True, idempotency_key=idempotency_key
        )
        return _job(env)

    def get(
        self, job_id: str, *, cursor: Optional[str] = None, limit: Optional[int] = None
    ) -> ChannelJob:
        """Progress and one page of results (25 by default, at most 50). Free."""
        return _job(self._c._request("GET", _page(job_id, cursor, limit)))

    def list(self) -> ChannelJobList:
        """The account's 20 most recent jobs, without results. Free."""
        return ChannelJobList.model_validate(self._c._request("GET", _BASE)["data"])

    def cancel(self, job_id: str) -> ChannelJob:
        """Stop a queued or running job. Results fetched so far stay readable. Free."""
        return _job(self._c._request("DELETE", _path(job_id)))

    def wait(
        self, job_id: str, *, timeout: Optional[float] = None, poll_interval: float = 5.0
    ) -> ChannelJob:
        """Poll until the job is ``completed``, ``failed`` or ``cancelled``.

        A failed job is returned, not raised: check ``status`` and ``error``.
        ``timeout`` and ``poll_interval`` are in seconds; with no ``timeout`` it
        waits as long as the job runs. When the time is up it raises
        :class:`~transcriptfetch.APITimeoutError` and the job keeps running.
        """
        deadline = None if timeout is None else time.monotonic() + timeout
        while True:
            job = self.get(job_id, limit=1)
            done = _finished(job)
            if done:
                return done
            time.sleep(_pause(job, deadline, poll_interval))

    def results(self, job_id: str, *, limit: Optional[int] = None) -> Iterator[ChannelJobResult]:
        """Every result in listing order, across pages. ``limit`` is the page size.

        On a job that is still running this stops at what it has listed so far,
        and some results may be ``pending``; call :meth:`wait` first for all of them.
        """
        cursor: Optional[str] = None
        while True:
            page = self.get(job_id, cursor=cursor, limit=limit)
            yield from page.results or []
            if not page.next_cursor:
                return
            cursor = page.next_cursor


class AsyncChannelJobs:
    def __init__(self, client: _AsyncRequester) -> None:
        self._c = client

    async def create(
        self,
        channel: str,
        *,
        platform: Optional[Literal["youtube", "tiktok", "instagram"]] = None,
        tab: Optional[Literal["videos", "shorts", "live"]] = None,
        sort: Optional[Literal["newest", "popular", "oldest"]] = None,
        since_video_id: Optional[str] = None,
        max_videos: Optional[int] = None,
        transcripts: Optional[SearchTranscripts] = None,
        webhook_url: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> ChannelJob:
        """Start a job (beta). See :meth:`ChannelJobs.create`."""
        body = _set(
            channel=channel,
            platform=platform,
            tab=tab,
            sort=sort,
            since_video_id=since_video_id,
            max_videos=max_videos,
            transcripts=_options(transcripts),
            webhook_url=webhook_url,
        )
        env = await self._c._request(
            "POST", _BASE, body=body, idempotent=True, idempotency_key=idempotency_key
        )
        return _job(env)

    async def get(
        self, job_id: str, *, cursor: Optional[str] = None, limit: Optional[int] = None
    ) -> ChannelJob:
        """Progress and one page of results. See :meth:`ChannelJobs.get`."""
        return _job(await self._c._request("GET", _page(job_id, cursor, limit)))

    async def list(self) -> ChannelJobList:
        """The account's 20 most recent jobs, without results. Free."""
        env = await self._c._request("GET", _BASE)
        return ChannelJobList.model_validate(env["data"])

    async def cancel(self, job_id: str) -> ChannelJob:
        """Stop a queued or running job. See :meth:`ChannelJobs.cancel`."""
        return _job(await self._c._request("DELETE", _path(job_id)))

    async def wait(
        self, job_id: str, *, timeout: Optional[float] = None, poll_interval: float = 5.0
    ) -> ChannelJob:
        """Poll until the job ends. See :meth:`ChannelJobs.wait`."""
        deadline = None if timeout is None else time.monotonic() + timeout
        while True:
            job = await self.get(job_id, limit=1)
            done = _finished(job)
            if done:
                return done
            await asyncio.sleep(_pause(job, deadline, poll_interval))

    async def results(
        self, job_id: str, *, limit: Optional[int] = None
    ) -> AsyncIterator[ChannelJobResult]:
        """Every result across pages. See :meth:`ChannelJobs.results`."""
        cursor: Optional[str] = None
        while True:
            page = await self.get(job_id, cursor=cursor, limit=limit)
            for result in page.results or []:
                yield result
            if not page.next_cursor:
                return
            cursor = page.next_cursor

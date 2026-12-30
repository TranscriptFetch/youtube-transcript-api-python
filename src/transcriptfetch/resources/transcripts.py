"""The ``transcripts`` resource: video / channel / playlist / search / batch /
job, plus auto-paginating iterators. Sync (:class:`Transcripts`) and async
(:class:`AsyncTranscripts`) variants share the parsing helpers below.

``video`` and ``batch`` take any supported source (YouTube, TikTok, Instagram,
or a direct media file URL). ``channel`` and ``playlist`` take a YouTube,
TikTok or Instagram URL and detect the platform from it; ``search`` searches
YouTube unless ``platform`` says otherwise. Every listed row carries a ``url``
that ``video``/``batch`` accept as-is.
"""

from __future__ import annotations

from typing import (
    Any,
    AsyncIterator,
    Iterable,
    Iterator,
    Literal,
    Optional,
    Protocol,
    TypedDict,
    Union,
)

from .._transport import parse_usage as _usage
from ..models import (
    ApiErrorBlock,
    BatchResponse,
    ChannelList,
    JobProgress,
    PlaylistList,
    Transcript,
    VideoList,
)

# ── Paths ────────────────────────────────────────────────────────────────────
_VIDEO = "/api/v2/transcripts/video"
_CHANNEL = "/api/v2/transcripts/channel"
_PLAYLIST = "/api/v2/transcripts/playlist"
_SEARCH = "/api/v2/transcripts/search"
_BATCH = "/api/v2/transcripts/batch"
_JOB = "/api/v2/transcripts/jobs/{job_id}"


class ChunkOptions(TypedDict, total=False):
    """Sizes for ``chunks=``: ``max_tokens`` 100 to 2000 (default 500) and
    ``overlap_tokens`` 0 to 200, smaller than ``max_tokens`` (default 50)."""

    max_tokens: int
    overlap_tokens: int


Chunks = Union[bool, ChunkOptions]


class TranscriptOptions(TypedDict, total=False):
    """What each transcript carries, for ``transcripts=`` on ``search()`` and
    ``channel_jobs.create()``. ``mode`` is ``"captions"`` unless set."""

    mode: Literal["captions", "auto"]
    timestamps: bool
    markdown: bool
    chunks: Chunks
    language: str


SearchTranscripts = Union[bool, TranscriptOptions]


def _formats(markdown: Optional[bool], chunks: Optional[Chunks]) -> dict[str, Any]:
    """The LLM-ready output options, only the ones set. Both are free."""
    out: dict[str, Any] = {}
    if markdown is not None:
        out["markdown"] = markdown
    if chunks is not None and chunks is not False:
        out["chunks"] = dict(chunks) if isinstance(chunks, dict) else True
    return out


# ── Requester protocols (avoid importing the client → no circular import) ─────
class _SyncRequester(Protocol):
    def _request(
        self,
        method: str,
        path: str,
        *,
        body: Optional[dict[str, Any]] = ...,
        idempotency_key: Optional[str] = ...,
        auth: bool = ...,
        idempotent: bool = ...,
    ) -> dict[str, Any]: ...


class _AsyncRequester(Protocol):
    async def _request(
        self,
        method: str,
        path: str,
        *,
        body: Optional[dict[str, Any]] = ...,
        idempotency_key: Optional[str] = ...,
        auth: bool = ...,
        idempotent: bool = ...,
    ) -> dict[str, Any]: ...


# ── Shared parsing ────────────────────────────────────────────────────────────
def _parse_transcript(env: dict[str, Any]) -> Transcript:
    # ``data`` is null while an async transcription job is still processing, so
    # fall back to {} rather than letting None reach the validator.
    model = Transcript.model_validate(env.get("data") or {})
    model.usage = _usage(env)
    for field in ("status", "job_id", "poll_url"):
        value = env.get(field)
        if isinstance(value, str):
            setattr(model, field, value)
    # A failed job answers 200 with ok:false and the error block beside data.
    progress = env.get("progress")
    if isinstance(progress, dict):
        model.progress = JobProgress.model_validate(progress)
    raw_error = env.get("error")
    if isinstance(raw_error, dict):
        model.error = ApiErrorBlock.model_validate(raw_error)
    return model


def _parse_videolist(env: dict[str, Any]) -> VideoList:
    model = VideoList.model_validate(env.get("data", {}))
    model.usage = _usage(env)
    return model


def _parse_batch(env: dict[str, Any]) -> BatchResponse:
    model = BatchResponse.model_validate(env.get("data", {}))
    model.usage = _usage(env)
    return model


def _set(**values: Any) -> dict[str, Any]:
    """The fields that were given, as a request body."""
    return {key: value for key, value in values.items() if value is not None}


def _options(value: Optional[SearchTranscripts]) -> Any:
    return dict(value) if isinstance(value, dict) else value


def _parse_playlistlist(env: dict[str, Any]) -> PlaylistList:
    model = PlaylistList.model_validate(env.get("data", {}))
    model.usage = _usage(env)
    return model


def _parse_channellist(env: dict[str, Any]) -> ChannelList:
    model = ChannelList.model_validate(env.get("data", {}))
    model.usage = _usage(env)
    return model


# ── Sync ──────────────────────────────────────────────────────────────────────
class Transcripts:
    def __init__(self, client: _SyncRequester) -> None:
        self._c = client

    def video(
        self,
        video: str,
        *,
        mode: Optional[Literal["auto", "captions", "audio"]] = None,
        language: Optional[str] = None,
        timestamps: Union[bool, Literal["none", "segment", "word"], None] = None,
        markdown: Optional[bool] = None,
        chunks: Optional[Chunks] = None,
        callback_url: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> Transcript:
        """Fetch a single transcript (text + timestamped segments).

        ``video`` is a YouTube, TikTok or Instagram URL, a direct media file
        URL, or a bare YouTube ID.

        ``language`` (YouTube and TikTok) picks the caption track: a code such
        as ``"en"``, or ``"original"`` for the spoken language. A video with no
        track in it raises :class:`~transcriptfetch.UnprocessableInputError`
        with code ``language_unavailable``. ``timestamps="word"`` adds a start
        time to each word, where the transcript has them.

        ``markdown=True`` adds :attr:`~transcriptfetch.Transcript.markdown`;
        ``chunks=True`` (or ``{"max_tokens": 800, "overlap_tokens": 80}``)
        adds :attr:`~transcriptfetch.Transcript.chunks`, pieces sized for an
        embedding model with a link to the moment each one starts. Both are
        free, and an audio-transcription job delivers them too.

        When the source has no captions the API transcribes its audio and
        answers with a job instead: the returned
        :class:`~transcriptfetch.Transcript` then has ``status ==
        "processing"`` and a ``job_id`` to pass to :meth:`job`.
        """
        env = self._c._request(
            "POST",
            _VIDEO,
            body=_set(
                video=video,
                mode=mode,
                language=language,
                timestamps=timestamps,
                callback_url=callback_url,
            )
            | _formats(markdown, chunks),
            idempotent=True,
            idempotency_key=idempotency_key,
        )
        return _parse_transcript(env)

    def channel(
        self,
        channel: str,
        *,
        tab: Optional[Literal["videos", "shorts", "live"]] = None,
        sort: Optional[Literal["newest", "popular", "oldest"]] = None,
        query: Optional[str] = None,
        since_video_id: Optional[str] = None,
        limit: Optional[int] = None,
        cursor: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> VideoList:
        """List a channel's or profile's videos (metadata only), one page.

        ``tab``, ``sort`` and ``query`` (search inside the channel) are YouTube
        only; for the playlists and podcasts tabs use
        :meth:`channel_playlists`. ``since_video_id`` returns only videos newer
        than the one given; such a check costs 1 credit, found or not.
        """
        env = self._c._request(
            "POST",
            _CHANNEL,
            body=_set(
                channel=channel,
                tab=tab,
                sort=sort,
                query=query,
                since_video_id=since_video_id,
                limit=limit,
                cursor=cursor,
            ),
            idempotent=True,
            idempotency_key=idempotency_key,
        )
        return _parse_videolist(env)

    def playlist(
        self,
        playlist: str,
        *,
        limit: Optional[int] = None,
        cursor: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> VideoList:
        """List a YouTube playlist's videos (metadata only), one page."""
        env = self._c._request(
            "POST",
            _PLAYLIST,
            body=_set(playlist=playlist, limit=limit, cursor=cursor),
            idempotent=True,
            idempotency_key=idempotency_key,
        )
        return _parse_videolist(env)

    def search(
        self,
        query: str,
        *,
        platform: Optional[str] = None,
        upload_date: Optional[Literal["hour", "today", "week", "month", "year"]] = None,
        duration: Optional[Literal["short", "medium", "long"]] = None,
        sort: Optional[Literal["relevance", "views"]] = None,
        captions: Optional[bool] = None,
        transcripts: Optional[SearchTranscripts] = None,
        limit: Optional[int] = None,
        cursor: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> VideoList:
        """Keyword search, one page of results (metadata only).

        YouTube by default; pass ``platform`` ("tiktok" or "instagram") to
        search elsewhere. Every result's ``url`` is accepted by ``video()`` as-is.

        ``upload_date``, ``duration``, ``sort`` and ``captions`` search YouTube
        only. To find channels or playlists use :meth:`search_channels` or
        :meth:`search_playlists`.

        ``transcripts`` (beta, ``limit`` at most 10) adds a
        ``transcript`` to every video: ``True``, or
        :class:`~transcriptfetch.TranscriptOptions`. It costs the page's credit
        plus 1 credit per caption transcript delivered. It can take longer than
        a plain search, so consider a longer client ``timeout``.
        """
        env = self._c._request(
            "POST",
            _SEARCH,
            body=_set(
                query=query,
                platform=platform,
                upload_date=upload_date,
                duration=duration,
                sort=sort,
                captions=captions,
                transcripts=_options(transcripts),
                limit=limit,
                cursor=cursor,
            ),
            idempotent=True,
            idempotency_key=idempotency_key,
        )
        return _parse_videolist(env)

    def channel_playlists(
        self,
        channel: str,
        *,
        tab: Literal["playlists", "podcasts"] = "playlists",
        limit: Optional[int] = None,
        cursor: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> PlaylistList:
        """A YouTube channel's playlists or podcasts, one page."""
        env = self._c._request(
            "POST",
            _CHANNEL,
            body=_set(channel=channel, tab=tab, limit=limit, cursor=cursor),
            idempotent=True,
            idempotency_key=idempotency_key,
        )
        return _parse_playlistlist(env)

    def search_channels(
        self,
        query: str,
        *,
        platform: Optional[Literal["youtube"]] = None,
        sort: Optional[Literal["relevance", "views"]] = None,
        limit: Optional[int] = None,
        cursor: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> ChannelList:
        """Find YouTube channels by keyword, one page."""
        env = self._c._request(
            "POST",
            _SEARCH,
            body=_set(
                query=query,
                type="channel",
                platform=platform,
                sort=sort,
                limit=limit,
                cursor=cursor,
            ),
            idempotent=True,
            idempotency_key=idempotency_key,
        )
        return _parse_channellist(env)

    def search_playlists(
        self,
        query: str,
        *,
        platform: Optional[Literal["youtube"]] = None,
        sort: Optional[Literal["relevance", "views"]] = None,
        limit: Optional[int] = None,
        cursor: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> PlaylistList:
        """Find YouTube playlists by keyword, one page."""
        env = self._c._request(
            "POST",
            _SEARCH,
            body=_set(
                query=query,
                type="playlist",
                platform=platform,
                sort=sort,
                limit=limit,
                cursor=cursor,
            ),
            idempotent=True,
            idempotency_key=idempotency_key,
        )
        return _parse_playlistlist(env)

    def batch(
        self,
        video_ids: Iterable[str],
        *,
        mode: Optional[str] = None,
        language: Optional[str] = None,
        markdown: Optional[bool] = None,
        chunks: Optional[Chunks] = None,
        idempotency_key: Optional[str] = None,
    ) -> BatchResponse:
        """Fetch up to 50 transcripts in one call (same inputs as :meth:`video`).

        ``mode`` controls where each entry's text may come from:

        - ``"auto"`` (the default) reads captions and transcribes the audio
          when there are none. Captionless entries come back with ``outcome ==
          "processing"`` and a ``job_id``, cost nothing on this call, and are
          charged on delivery at the audio rate. Re-send the same batch once
          they have finished and the text is returned normally — or poll each
          ``job_id`` via :meth:`job`.
        - ``"captions"`` reads an existing caption track only, so a captionless
          video fails as ``no_transcript`` — the behaviour batch had before
          audio fallback existed.

        (``"audio"`` is not accepted on batch.)
        """
        body = _set(video_ids=list(video_ids), mode=mode, language=language)
        body.update(_formats(markdown, chunks))
        env = self._c._request(
            "POST",
            _BATCH,
            body=body,
            idempotent=True,
            idempotency_key=idempotency_key,
        )
        return _parse_batch(env)

    def job(self, job_id: str) -> Transcript:
        """Poll an audio-transcription job started by :meth:`video`.

        Free to call. Returns a transcript whose ``status`` is ``"processing"``
        (``text`` still empty) or ``"completed"``. A job that failed comes back
        as an error envelope, so it raises :class:`~transcriptfetch.APIError`
        rather than returning a transcript you would have to inspect.
        """
        env = self._c._request("GET", _JOB.format(job_id=job_id))
        return _parse_transcript(env)

    # Auto-paginating iterators ------------------------------------------------
    def iter_channel(
        self,
        channel: str,
        *,
        limit: Optional[int] = None,
        tab: Optional[Literal["videos", "shorts", "live"]] = None,
        sort: Optional[Literal["newest", "popular", "oldest"]] = None,
        query: Optional[str] = None,
        since_video_id: Optional[str] = None,
    ) -> Iterator[Any]:
        """Every video of a channel listing, across pages. ``limit`` is the page size."""
        return self._iter(
            self.channel, channel, limit,
            tab=tab, sort=sort, query=query, since_video_id=since_video_id,
        )

    def iter_playlist(self, playlist: str, *, limit: Optional[int] = None) -> Iterator[Any]:
        return self._iter(self.playlist, playlist, limit)

    def iter_search(
        self,
        query: str,
        *,
        platform: Optional[str] = None,
        limit: Optional[int] = None,
        upload_date: Optional[Literal["hour", "today", "week", "month", "year"]] = None,
        duration: Optional[Literal["short", "medium", "long"]] = None,
        sort: Optional[Literal["relevance", "views"]] = None,
        captions: Optional[bool] = None,
        transcripts: Optional[SearchTranscripts] = None,
    ) -> Iterator[Any]:
        """Every search result, across pages. ``limit`` is the page size."""
        return self._iter(
            self.search,
            query,
            limit,
            platform=platform,
            upload_date=upload_date,
            duration=duration,
            sort=sort,
            captions=captions,
            transcripts=transcripts,
        )

    def _iter(self, method: Any, value: str, limit: Optional[int], **extra: Any) -> Iterator[Any]:
        cursor: Optional[str] = None
        while True:
            page: VideoList = method(value, limit=limit, cursor=cursor, **extra)
            yield from page.videos
            if not page.next_cursor:
                return
            cursor = page.next_cursor


# ── Async ─────────────────────────────────────────────────────────────────────
class AsyncTranscripts:
    def __init__(self, client: _AsyncRequester) -> None:
        self._c = client

    async def video(
        self,
        video: str,
        *,
        mode: Optional[Literal["auto", "captions", "audio"]] = None,
        language: Optional[str] = None,
        timestamps: Union[bool, Literal["none", "segment", "word"], None] = None,
        markdown: Optional[bool] = None,
        chunks: Optional[Chunks] = None,
        callback_url: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> Transcript:
        """Fetch a single transcript. See :meth:`Transcripts.video`."""
        env = await self._c._request(
            "POST",
            _VIDEO,
            body=_set(
                video=video,
                mode=mode,
                language=language,
                timestamps=timestamps,
                callback_url=callback_url,
            )
            | _formats(markdown, chunks),
            idempotent=True,
            idempotency_key=idempotency_key,
        )
        return _parse_transcript(env)

    async def channel(
        self,
        channel: str,
        *,
        tab: Optional[Literal["videos", "shorts", "live"]] = None,
        sort: Optional[Literal["newest", "popular", "oldest"]] = None,
        query: Optional[str] = None,
        since_video_id: Optional[str] = None,
        limit: Optional[int] = None,
        cursor: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> VideoList:
        env = await self._c._request(
            "POST",
            _CHANNEL,
            body=_set(
                channel=channel,
                tab=tab,
                sort=sort,
                query=query,
                since_video_id=since_video_id,
                limit=limit,
                cursor=cursor,
            ),
            idempotent=True,
            idempotency_key=idempotency_key,
        )
        return _parse_videolist(env)

    async def playlist(
        self,
        playlist: str,
        *,
        limit: Optional[int] = None,
        cursor: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> VideoList:
        env = await self._c._request(
            "POST",
            _PLAYLIST,
            body=_set(playlist=playlist, limit=limit, cursor=cursor),
            idempotent=True,
            idempotency_key=idempotency_key,
        )
        return _parse_videolist(env)

    async def search(
        self,
        query: str,
        *,
        platform: Optional[str] = None,
        upload_date: Optional[Literal["hour", "today", "week", "month", "year"]] = None,
        duration: Optional[Literal["short", "medium", "long"]] = None,
        sort: Optional[Literal["relevance", "views"]] = None,
        captions: Optional[bool] = None,
        transcripts: Optional[SearchTranscripts] = None,
        limit: Optional[int] = None,
        cursor: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> VideoList:
        env = await self._c._request(
            "POST",
            _SEARCH,
            body=_set(
                query=query,
                platform=platform,
                upload_date=upload_date,
                duration=duration,
                sort=sort,
                captions=captions,
                transcripts=_options(transcripts),
                limit=limit,
                cursor=cursor,
            ),
            idempotent=True,
            idempotency_key=idempotency_key,
        )
        return _parse_videolist(env)

    async def channel_playlists(
        self,
        channel: str,
        *,
        tab: Literal["playlists", "podcasts"] = "playlists",
        limit: Optional[int] = None,
        cursor: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> PlaylistList:
        """A YouTube channel's playlists or podcasts, one page."""
        env = await self._c._request(
            "POST",
            _CHANNEL,
            body=_set(channel=channel, tab=tab, limit=limit, cursor=cursor),
            idempotent=True,
            idempotency_key=idempotency_key,
        )
        return _parse_playlistlist(env)

    async def search_channels(
        self,
        query: str,
        *,
        platform: Optional[Literal["youtube"]] = None,
        sort: Optional[Literal["relevance", "views"]] = None,
        limit: Optional[int] = None,
        cursor: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> ChannelList:
        """Find YouTube channels by keyword, one page."""
        env = await self._c._request(
            "POST",
            _SEARCH,
            body=_set(
                query=query,
                type="channel",
                platform=platform,
                sort=sort,
                limit=limit,
                cursor=cursor,
            ),
            idempotent=True,
            idempotency_key=idempotency_key,
        )
        return _parse_channellist(env)

    async def search_playlists(
        self,
        query: str,
        *,
        platform: Optional[Literal["youtube"]] = None,
        sort: Optional[Literal["relevance", "views"]] = None,
        limit: Optional[int] = None,
        cursor: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> PlaylistList:
        """Find YouTube playlists by keyword, one page."""
        env = await self._c._request(
            "POST",
            _SEARCH,
            body=_set(
                query=query,
                type="playlist",
                platform=platform,
                sort=sort,
                limit=limit,
                cursor=cursor,
            ),
            idempotent=True,
            idempotency_key=idempotency_key,
        )
        return _parse_playlistlist(env)

    async def batch(
        self,
        video_ids: Iterable[str],
        *,
        mode: Optional[str] = None,
        language: Optional[str] = None,
        markdown: Optional[bool] = None,
        chunks: Optional[Chunks] = None,
        idempotency_key: Optional[str] = None,
    ) -> BatchResponse:
        """Fetch up to 50 transcripts in one call. See :meth:`Transcripts.batch`
        for the ``mode`` semantics (``"auto"`` transcribes captionless entries
        from audio and returns them as ``outcome == "processing"`` jobs;
        ``"captions"`` keeps the old captions-only behaviour)."""
        body = _set(video_ids=list(video_ids), mode=mode, language=language)
        body.update(_formats(markdown, chunks))
        env = await self._c._request(
            "POST",
            _BATCH,
            body=body,
            idempotent=True,
            idempotency_key=idempotency_key,
        )
        return _parse_batch(env)

    async def job(self, job_id: str) -> Transcript:
        """Poll an audio-transcription job. See :meth:`Transcripts.job`."""
        env = await self._c._request("GET", _JOB.format(job_id=job_id))
        return _parse_transcript(env)

    async def iter_channel(
        self,
        channel: str,
        *,
        limit: Optional[int] = None,
        tab: Optional[Literal["videos", "shorts", "live"]] = None,
        sort: Optional[Literal["newest", "popular", "oldest"]] = None,
        query: Optional[str] = None,
        since_video_id: Optional[str] = None,
    ) -> AsyncIterator[Any]:
        """Every video of a channel listing, across pages. ``limit`` is the page size."""
        async for v in self._iter(
            self.channel, channel, limit,
            tab=tab, sort=sort, query=query, since_video_id=since_video_id,
        ):
            yield v

    async def iter_playlist(
        self, playlist: str, *, limit: Optional[int] = None
    ) -> AsyncIterator[Any]:
        async for v in self._iter(self.playlist, playlist, limit):
            yield v

    async def iter_search(
        self,
        query: str,
        *,
        platform: Optional[str] = None,
        limit: Optional[int] = None,
        upload_date: Optional[Literal["hour", "today", "week", "month", "year"]] = None,
        duration: Optional[Literal["short", "medium", "long"]] = None,
        sort: Optional[Literal["relevance", "views"]] = None,
        captions: Optional[bool] = None,
        transcripts: Optional[SearchTranscripts] = None,
    ) -> AsyncIterator[Any]:
        """Every search result, across pages. ``limit`` is the page size."""
        async for v in self._iter(
            self.search,
            query,
            limit,
            platform=platform,
            upload_date=upload_date,
            duration=duration,
            sort=sort,
            captions=captions,
            transcripts=transcripts,
        ):
            yield v

    async def _iter(
        self, method: Any, value: str, limit: Optional[int], **extra: Any
    ) -> AsyncIterator[Any]:
        cursor: Optional[str] = None
        while True:
            page: VideoList = await method(value, limit=limit, cursor=cursor, **extra)
            for v in page.videos:
                yield v
            if not page.next_cursor:
                return
            cursor = page.next_cursor

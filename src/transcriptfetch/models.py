"""Typed response models (Pydantic v2), matching the TranscriptFetch API schemas.

The API mixes snake_case (transcript/list envelopes) and camelCase (video list
items). We normalize everything to snake_case attributes via field aliases, while
still accepting the wire names on input.
"""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator


class _Model(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="allow")


class Usage(_Model):
    """Credit + byte accounting returned alongside every successful response."""

    credits_spent: int = 0
    balance: Optional[int] = None  # null for unlimited (admin) accounts
    bytes: int = 0


class Word(_Model):
    """One word of a segment (``timestamps="word"``). ``start`` is in seconds, on
    the same clock as the segment, and ``None`` when the word could not be timed."""

    text: str = ""
    start: Optional[float] = None


class Segment(_Model):
    """A single timestamped caption cue.

    ``speaker`` is set only when the API ran speaker diarization on an audio
    transcription: a small integer (0, 1, …) identifying who is talking. The
    ids are hints from voice separation, not named identification.
    """

    start: float = 0.0
    duration: float = 0.0
    text: str = ""
    speaker: Optional[int] = None
    words: Optional[List[Word]] = None
    """Set when the request asked for ``timestamps="word"`` and the transcript
    has word times (``Transcript.word_timestamps``)."""


class JobProgress(_Model):
    """Where a processing transcription job is. ``stage`` is ``queued``,
    ``starting``, ``audio``, ``transcribing`` or ``finishing``."""

    stage: str = ""
    percent: int = 0
    queue_position: Optional[int] = None
    pieces_done: Optional[int] = None
    pieces_total: Optional[int] = None
    bytes_downloaded: Optional[int] = None
    bytes_total: Optional[int] = None


class Chunk(_Model):
    """One embedding-sized piece of a transcript (``chunks=`` on a request).

    Pieces break between caption lines, never mid-word, and overlap the
    previous piece slightly. ``start``/``end`` are seconds (``None`` when the
    transcript has no timings); ``url`` opens the video at ``start`` on
    YouTube and is the item's own link elsewhere; ``tokens`` is the piece's
    size in OpenAI's o200k_base encoding.
    """

    index: int = 0
    text: str = ""
    start: Optional[float] = None
    end: Optional[float] = None
    url: Optional[str] = None
    tokens: Optional[int] = None


class Transcript(_Model):
    """A single video's transcript, from any supported source.

    Also covers the "not ready yet" case. When a video has no captions the API
    transcribes the audio and answers 202 with ``kind == "transcript_job"``,
    which is why ``kind`` is a plain ``str``: pinning it to a literal would turn
    a 202 into a validation error instead of a pollable job. In that case
    ``text``/``segments`` are empty and ``status``/``job_id`` are set, so pass
    ``job_id`` to ``transcripts.job()`` until ``status == "completed"``.

    Every metadata field (``video_id``, ``url``, ``platform``, ``title``,
    ``channel``, ``duration``, ``language``, ``thumbnail_url``, ``source``) is
    present on every transcript, whichever platform or path served it; ``None``
    means the API could not determine it, never that it was left out (API
    contract of 2026-09-15).
    """

    kind: str = "transcript"
    video_id: str = ""
    platform: Optional[str] = None  # youtube | tiktok | instagram | file
    title: Optional[str] = None
    url: Optional[str] = None
    """Canonical URL of the item, when known. Accepted as-is by ``transcripts.video()``."""
    channel: Optional[str] = None
    """The creator, as the platform names them: a YouTube channel name, a TikTok
    @handle, an Instagram username, the uploader for a file."""
    duration: Optional[float] = None
    """Media length in seconds, when the source reports it."""
    language: Optional[str] = None
    """The caption track's language code, or the language detected during AI transcription."""
    thumbnail_url: Optional[str] = Field(default=None, alias="thumbnailUrl")
    """Poster image. TikTok and Instagram serve signed, expiring URLs, so copy
    the image rather than hotlinking it."""
    source: Optional[str] = None  # "captions" | "audio" (AI transcription); None on a 202
    text: Optional[str] = None
    segments: List[Segment] = Field(default_factory=list)
    word_timestamps: Optional[bool] = None
    """Set only when the request asked for ``timestamps="word"``: ``True`` when
    the segments carry ``words``."""
    markdown: Optional[str] = None
    """Set when the request asked for ``markdown=True``: title, channel, length
    and link, then paragraphs that each open with a timestamp link."""
    chunks: List[Chunk] = Field(default_factory=list)
    """Set when the request asked for ``chunks``: the transcript in
    embedding-sized pieces (see :class:`Chunk`). Empty otherwise."""
    usage: Optional[Usage] = None
    # Envelope-level fields, lifted onto the model so an async job round-trips
    # as one object (the API returns them beside ``data``, not inside it).
    status: Optional[str] = None  # "processing" | "completed" | "failed", async jobs only
    job_id: Optional[str] = None
    poll_url: Optional[str] = None
    progress: Optional[JobProgress] = None
    """Set while a polled job is processing."""
    error: Optional["ApiErrorBlock"] = None
    """Why a job failed. Set only when ``status == "failed"``."""

    @field_validator("segments", "chunks", mode="before")
    @classmethod
    def _null_segments_to_list(cls, v: Any) -> Any:
        return v or []


class Account(_Model):
    """The calling key's account (``kind == "me"``): identity + credit balance."""

    kind: Literal["me"] = "me"
    user_id: str = ""
    credits: Optional[int] = None  # null for unlimited (admin) accounts
    usage: Optional[Usage] = None


class VideoStats(_Model):
    """Engagement counts on a list row, where the source exposes them."""

    plays: Optional[int] = None


class Video(_Model):
    """A video reference from a channel/playlist/search list (metadata only).

    ``url`` is accepted as-is by ``transcripts.video()`` and ``batch()``,
    whatever the platform. The platform is not repeated per row:
    ``VideoList.platform`` says it. ``published_at`` is exact for TikTok,
    Instagram and approximate on YouTube, whose listings only
    say "2 days ago" (exact to the day for recent videos, up to a year off
    for old ones). ``thumbnail_url`` is always ``None`` on v2: the API stopped
    sending poster images on 2026-09-08.
    """

    video_id: str = Field(alias="videoId")
    url: Optional[str] = None
    title: Optional[str] = None
    thumbnail_url: Optional[str] = Field(default=None, alias="thumbnailUrl")
    duration: Optional[float] = None
    channel: Optional[str] = None
    published_at: Optional[str] = Field(default=None, alias="publishedAt")
    stats: Optional[VideoStats] = None
    transcript: Optional["BatchResult"] = None
    """Set on a search that asked for ``transcripts``: a batch entry without
    ``video_id`` (beta)."""


class Playlist(_Model):
    """A playlist row. ``url`` is accepted as-is by ``transcripts.playlist()``."""

    playlist_id: str = Field(default="", alias="playlistId")
    url: Optional[str] = None
    title: Optional[str] = None
    channel: Optional[str] = None
    video_count: Optional[int] = Field(default=None, alias="videoCount")


class Channel(_Model):
    """A channel search row. ``url`` is accepted as-is by ``transcripts.channel()``."""

    channel_id: str = Field(default="", alias="channelId")
    url: Optional[str] = None
    handle: Optional[str] = None
    title: Optional[str] = None
    subscribers: Optional[int] = None
    video_count: Optional[int] = Field(default=None, alias="videoCount")
    description: Optional[str] = None


class ChannelDetails(Channel):
    """The channel a listing is of (first page of a YouTube channel)."""

    avatar_url: Optional[str] = Field(default=None, alias="avatarUrl")


class VideoList(_Model):
    """A paginated list of videos (``kind == "video_list"``).

    ``platform`` is where the rows came from: the ``platform`` argument on
    search, the platform detected from the URL on channel and playlist.
    """

    kind: Literal["video_list"] = "video_list"
    source: str = ""
    platform: Optional[str] = None  # youtube | tiktok | instagram
    videos: List[Video] = Field(default_factory=list)
    channel: Optional[ChannelDetails] = None
    """The channel itself, on the first page of a YouTube channel's listing."""
    notice: Optional[str] = None
    """Why a page is empty or may be incomplete."""
    next_cursor: Optional[str] = None
    usage: Optional[Usage] = None


class PlaylistList(_Model):
    """A page of playlists (``kind == "playlist_list"``), from
    ``channel_playlists()`` or ``search_playlists()``."""

    kind: Literal["playlist_list"] = "playlist_list"
    source: str = ""
    platform: Optional[str] = None
    playlists: List[Playlist] = Field(default_factory=list)
    channel: Optional[ChannelDetails] = None
    notice: Optional[str] = None
    next_cursor: Optional[str] = None
    usage: Optional[Usage] = None


class ChannelList(_Model):
    """A page of channels (``kind == "channel_list"``), from ``search_channels()``."""

    kind: Literal["channel_list"] = "channel_list"
    source: str = ""
    platform: Optional[str] = None
    channels: List[Channel] = Field(default_factory=list)
    notice: Optional[str] = None
    next_cursor: Optional[str] = None
    usage: Optional[Usage] = None


class ApiErrorBlock(_Model):
    """The API's error block, as it appears on a failed batch entry or a
    failed job. Request-level failures raise :class:`APIError` with the same
    fields. ``number``'s thousands digit is the family; 5xxx means retry."""

    code: str = ""
    number: Optional[int] = None
    message: str = ""
    docs: Optional[str] = None
    retry_with: Optional[Dict[str, Any]] = None
    """The request change that would succeed, e.g. ``{"mode": "audio"}``."""
    details: Optional[Dict[str, Any]] = None


class BatchResult(_Model):
    """One video's result inside a batch response.

    Exactly three outcomes. ``"ok"`` carries the transcript (``text``,
    ``segments``, ``source``). ``"processing"`` carries the audio-transcription
    job started for a captionless entry (batch ``mode="auto"``): it costs
    nothing on that call and is charged on delivery at the audio rate; either
    re-send the same batch once the jobs have had time to finish or poll
    ``job_id`` via ``transcripts.job()``. ``"error"`` carries the same error
    block a request-level failure raises, in ``error``. Send
    ``mode="captions"`` to have captionless entries fail as ``"error"`` with
    code ``no_captions`` (and ``error.retry_with`` naming the audio mode).
    """

    video_id: str = ""
    outcome: str = "error"  # ok | processing | error
    error: Optional[ApiErrorBlock] = None
    title: Optional[str] = None
    url: Optional[str] = None
    """Canonical URL of the item, when known. Accepted as-is by ``transcripts.video()``."""
    channel: Optional[str] = None
    """The creator, as the platform names them: a YouTube channel name, a TikTok
    @handle, an Instagram username, the uploader for a file."""
    duration: Optional[float] = None
    """Media length in seconds, when the source reports it."""
    language: Optional[str] = None
    """The caption track's language code, or the language detected during AI transcription."""
    thumbnail_url: Optional[str] = Field(default=None, alias="thumbnailUrl")
    """Poster image. TikTok and Instagram serve signed, expiring URLs, so copy
    the image rather than hotlinking it."""
    source: Optional[str] = None  # "captions" | "audio" on outcome "ok"
    text: Optional[str] = None
    segments: Optional[List[Segment]] = None
    markdown: Optional[str] = None
    """Set on ``outcome == "ok"`` when the batch asked for ``markdown=True``."""
    chunks: Optional[List[Chunk]] = None
    """Set on ``outcome == "ok"`` when the batch asked for ``chunks``."""
    job_id: Optional[str] = None
    """Set when ``outcome == "processing"``: the audio-transcription job that
    will deliver this entry."""
    poll_url: Optional[str] = None
    bytes: int = 0


class ChannelJobResult(BatchResult):
    """One video of a channel job, in the shape of a batch entry.

    ``outcome`` is ``"pending"`` (listed, not fetched yet), ``"ok"``,
    ``"processing"`` or ``"error"``. ``expired`` is true on an ``"ok"`` result
    whose words are no longer kept.
    """

    expired: bool = False


class ChannelJob(_Model):
    """A channel job (``kind == "channel_job"``, beta): a channel's or profile's
    transcripts, fetched as one background job.

    ``status`` is ``queued``, ``running``, ``completed``, ``failed`` or
    ``cancelled``. ``results`` and ``next_cursor`` are set by
    ``channel_jobs.get()``. ``webhook_secret`` is only on the job returned by
    ``channel_jobs.create()`` with a ``webhook_url``.
    """

    kind: str = "channel_job"
    id: str
    status: str = "queued"
    channel: str = ""
    platform: Optional[str] = None
    options: Dict[str, Any] = Field(default_factory=dict)
    since_video_id: Optional[str] = None
    max_videos: Optional[int] = None
    transcripts: Dict[str, Any] = Field(default_factory=dict)
    webhook_url: Optional[str] = None
    listed: int = 0
    completed: int = 0
    failed: int = 0
    processing: int = 0
    credits_spent: int = 0
    error: Optional[ApiErrorBlock] = None
    created_at: Optional[str] = None
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    results_expire_at: Optional[str] = None
    poll_url: Optional[str] = None
    webhook_secret: Optional[str] = Field(default=None, repr=False)
    results: Optional[List[ChannelJobResult]] = None
    next_cursor: Optional[str] = None


class ChannelJobList(_Model):
    kind: str = "channel_job_list"
    jobs: List[ChannelJob] = Field(default_factory=list)


class BatchResponse(_Model):
    """Result of a batch fetch (``kind == "transcript_batch"``)."""

    kind: Literal["transcript_batch"] = "transcript_batch"
    results: List[BatchResult] = Field(default_factory=list)
    usage: Optional[Usage] = None


# Monitor response models -----------------------------------------------------
MonitorInterval = Literal[15, 60, 360, 1440]


class MonitorSnapshot(_Model):
    id: str
    name: Optional[str] = None
    type: str = "channel"
    platform: str = "youtube"
    target: str = ""


class MonitorLastError(ApiErrorBlock):
    at: Optional[str] = None


class Monitor(MonitorSnapshot):
    """A scheduled monitor. webhook_secret and baseline_count appear only on creation."""

    kind: str = "monitor"
    options: Dict[str, Any] = Field(default_factory=dict)
    status: str = "active"
    has_new: bool = False
    last_event_id: Optional[str] = None
    interval_minutes: int = 60
    transcripts: bool = False
    markdown: Optional[bool] = None
    chunks: Optional[Dict[str, int]] = None
    """The chunk sizes in effect, when the monitor's transcripts carry chunks."""
    webhook_url: Optional[str] = None
    next_check_at: Optional[str] = None
    last_checked_at: Optional[str] = None
    last_error: Optional[MonitorLastError] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None
    webhook_secret: Optional[str] = Field(default=None, repr=False)
    baseline_count: Optional[int] = None
    usage: Optional[Usage] = None


class MonitorLimits(_Model):
    max_monitors: Optional[int] = None
    min_interval_minutes: int = 60


class MonitorList(_Model):
    kind: str = "monitor_list"
    monitors: List[Monitor] = Field(default_factory=list)
    has_new: bool = False
    last_event_id: Optional[str] = None
    limits: MonitorLimits = Field(default_factory=MonitorLimits)


class MonitorDeleted(_Model):
    kind: str = "monitor_deleted"
    id: str


class MonitorDelivery(_Model):
    status: str = "none"
    attempts: int = 0
    last_attempt_at: Optional[str] = None
    next_attempt_at: Optional[str] = None
    last_error: Optional[str] = None
    delivered_at: Optional[str] = None


class MonitorTranscriptResult(_Model):
    job_id: Optional[str] = None
    video_id: str
    url: str = ""
    outcome: str
    transcript: Optional[Transcript] = None
    error: Optional[ApiErrorBlock] = None


class MonitorVideosData(_Model):
    videos: List[Video] = Field(default_factory=list)
    transcripts: Optional[List[MonitorTranscriptResult]] = None


class MonitorTranscriptData(MonitorTranscriptResult):
    videos_event_id: str


class MonitorVideosEvent(_Model):
    id: str
    type: Literal["monitor.videos"]
    created_at: str
    monitor: MonitorSnapshot
    credits_spent: int = 0
    data: MonitorVideosData
    delivery: Optional[MonitorDelivery] = None


class MonitorTranscriptEvent(_Model):
    id: str
    type: Literal["monitor.transcript"]
    created_at: str
    monitor: MonitorSnapshot
    credits_spent: int = 0
    data: MonitorTranscriptData
    delivery: Optional[MonitorDelivery] = None


MonitorEvent = Union[MonitorVideosEvent, MonitorTranscriptEvent]


class MonitorEventList(_Model):
    kind: str = "monitor_event_list"
    monitor_id: str
    events: List[MonitorEvent] = Field(default_factory=list)
    next_cursor: Optional[str] = None


class MonitorCheck(_Model):
    """A check may return HTTP 200 with error set when the listing failed."""

    kind: str = "monitor_check"
    monitor: Monitor
    new_videos: int = 0
    event: Optional[MonitorEvent] = None
    error: Optional[ApiErrorBlock] = None
    usage: Optional[Usage] = None

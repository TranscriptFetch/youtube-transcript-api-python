<p align="center">
  <img src="https://raw.githubusercontent.com/TranscriptFetch/youtube-transcript-api-python/main/assets/logo.png" alt="TranscriptFetch" width="84" height="84" />
</p>

# TranscriptFetch Python SDK

Official, typed Python client for the [TranscriptFetch](https://transcriptfetch.com/?utm_source=github&utm_medium=sdk&utm_campaign=transcript-api-python) API: fetch transcripts as clean, structured data, plus channel, playlist and search listings across YouTube, TikTok and Instagram. Sync + async, fully type-hinted.

Transcripts come from **YouTube, TikTok, Instagram, or a direct media file URL** (mp3/mp4/wav and friends). Channel and playlist take a URL from any of those platforms and detect it; search is YouTube by default, or any of them via `platform=`.

What each platform returns, with examples and pricing: [YouTube transcript API](https://transcriptfetch.com/youtube-transcript-api?utm_source=github&utm_medium=sdk&utm_campaign=transcript-api-python), [TikTok transcript API](https://transcriptfetch.com/tiktok-transcript-api?utm_source=github&utm_medium=sdk&utm_campaign=transcript-api-python) and [Instagram transcript API](https://transcriptfetch.com/instagram-transcript-api?utm_source=github&utm_medium=sdk&utm_campaign=transcript-api-python).

```bash
pip install transcriptfetch-sdk
```

## Quickstart

```python
from transcriptfetch import TranscriptFetch

# api_key falls back to the TRANSCRIPTFETCH_API_KEY env var
tf = TranscriptFetch(api_key="tf_live_...")

t = tf.transcripts.video("https://youtu.be/aircAruvnKk")   # or a TikTok / Instagram / file URL
print(t.title)
print(t.text)
for seg in t.segments:
    print(f"[{seg.start:.1f}] {seg.text}")

print("credits left:", t.usage.balance)
```

Every transcript carries the same metadata whichever platform served it:
`video_id`, `url`, `platform`, `title`, `channel` (the creator), `duration` in
seconds, `language`, `thumbnail_url` and `source` (`"captions"` or `"audio"`).
A value the API could not determine is `None`, never missing.

Get an API key (50 free credits at sign-up, once) at <https://transcriptfetch.com/app?utm_source=github&utm_medium=sdk&utm_campaign=transcript-api-python>. One credit per successful fetch; failed/blocked/no-transcript requests are free.

## Coming from youtube-transcript-api?

[`youtube-transcript-api`](https://github.com/jdepoix/youtube-transcript-api) is a great open-source library for local scripts, but YouTube blocks cloud and datacenter IPs, so on AWS, GCP or Vercel it starts raising [`RequestBlocked`](https://transcriptfetch.com/youtube-transcript-api/errors/request-blocked?utm_source=github&utm_medium=sdk&utm_campaign=transcript-api-python) or `IpBlocked`. This SDK calls TranscriptFetch's hosted API instead, which handles the blocking and transcribes the audio when a video has no captions:

```python
# youtube-transcript-api
from youtube_transcript_api import YouTubeTranscriptApi
YouTubeTranscriptApi().fetch("dQw4w9WgXcQ")

# TranscriptFetch
from transcriptfetch import TranscriptFetch
TranscriptFetch(api_key="tf_live_...").transcripts.video("dQw4w9WgXcQ")
```

This SDK is not affiliated with youtube-transcript-api. A captioned video costs 1 credit and failed fetches are free.

Every error that library raises, and what to do about each: [youtube-transcript-api errors](https://transcriptfetch.com/youtube-transcript-api/errors?utm_source=github&utm_medium=sdk&utm_campaign=transcript-api-python).

## Endpoints

```python
tf.transcripts.video(video)                        # single transcript (text + segments)
tf.transcripts.batch(video_ids, mode=, language=)  # up to 50 per call, 500 on Mega and Scale
tf.transcripts.channel(channel, limit=, cursor=)   # a channel's or creator's videos (metadata)
tf.transcripts.playlist(playlist, limit=, cursor=) # a playlist's videos
tf.transcripts.search(query, platform=, limit=, cursor=)  # keyword search, YouTube by default
tf.transcripts.job(job_id)                         # poll an audio-transcription job (free)
tf.channel_jobs.create(channel)                    # a whole channel's transcripts (beta)
tf.monitors.create(target)                         # watch a channel for new videos
tf.me()                                            # validate the key + read the balance (free)
tf.health()                                        # unauthenticated liveness probe
```

`video` and `batch` take a YouTube, TikTok or Instagram URL, a direct media file URL, or a bare YouTube ID. `channel`/`playlist` take a YouTube, TikTok or Instagram URL (or a YouTube `@handle` / `PL…` id) and detect the platform from it. `search` searches YouTube unless you pass `platform`:

```python
page = tf.transcripts.search("lofi hip hop", platform="tiktok", limit=10)
for v in page.videos:
    print(v.title, v.published_at, v.stats.plays if v.stats else None)
    t = tf.transcripts.video(v.url)
```

## Languages and word times

On YouTube and TikTok, `language` picks the caption track: a code such as `"en"` or `"es"`, or `"original"` for the spoken language. It works on `video()`, `batch()` and inside `transcripts`. When there is no track in that language the request fails, free, with `error.code == "language_unavailable"` and `error.details["available"]` listing what there is.

```python
t = tf.transcripts.video("dQw4w9WgXcQ", language="es")

t = tf.transcripts.video("dQw4w9WgXcQ", timestamps="word")
if t.word_timestamps:
    print(t.segments[0].words[0].text, t.segments[0].words[0].start)
```

## Channel options

```python
tf.transcripts.channel("@lexfridman", tab="shorts", sort="popular")   # YouTube only
tf.transcripts.channel("@lexfridman", query="robotics")               # search inside a channel
tf.transcripts.channel("@lexfridman", since_video_id="VIDEO_ID")      # only newer videos

page = tf.transcripts.channel_playlists("@lexfridman")                # or tab="podcasts"
for p in page.playlists:
    print(p.title, p.url)
```

A check with `since_video_id` costs 1 credit, found or not.

## Search filters and transcripts

```python
page = tf.transcripts.search(
    "how neural networks learn",
    captions=True, duration="long", upload_date="year", sort="views",   # YouTube only
)
tf.transcripts.search_channels("3blue1brown").channels
tf.transcripts.search_playlists("linear algebra").playlists
```

Beta: `transcripts=` gives every video in the results its transcript, so one call goes from a query to what the videos say.

```python
page = tf.transcripts.search("how neural networks learn", limit=10,   # at most 10
                             transcripts={"timestamps": False, "chunks": True})
for v in page.videos:
    if v.transcript and v.transcript.outcome == "ok":
        print(v.title, v.transcript.text[:200])
```

It takes `True`, or `mode`, `timestamps`, `markdown`, `chunks` and `language`. The mode is `"captions"` unless you send `"auto"`. It costs the page's credit plus 1 credit per caption transcript delivered; failures are free.

## Channel jobs (beta, 2.6.0+)

Fetch the transcripts of a whole YouTube channel or TikTok or Instagram profile as one background job.

```python
job = tf.channel_jobs.create("@3blue1brown", max_videos=500,
                             transcripts={"timestamps": False, "chunks": True})
job = tf.channel_jobs.wait(job.id, timeout=3600)     # completed, failed or cancelled
print(job.status, job.completed, job.failed, job.credits_spent)

for r in tf.channel_jobs.results(job.id):
    if r.outcome == "ok":
        print(r.video_id, r.title)

tf.channel_jobs.get(job.id, limit=10)   # progress and one page of results
tf.channel_jobs.list()                  # your recent jobs
tf.channel_jobs.cancel(job.id)
```

`create` also takes `platform`, `tab`, `sort`, `since_video_id` and `webhook_url`. A job costs 1 credit per listing page with videos, 1 per caption transcript delivered, and AI transcription at its usual rate with `mode="auto"`; failures are free. Results stay readable for 7 days after the job ends. Plan limits are in the [channel jobs docs](https://transcriptfetch.com/docs/channel-jobs?utm_source=github&utm_medium=sdk&utm_campaign=transcript-api-python).

## Sources without captions

When a source has no captions, the API transcribes its audio and answers with a job instead of a transcript. That comes back as a `Transcript` with `status == "processing"` and a `job_id`; poll it for free until it completes.

```python
import time

t = tf.transcripts.video("https://www.tiktok.com/@user/video/7137723462233555205")
while t.status == "processing":
    time.sleep(3)
    t = tf.transcripts.job(t.job_id)
print(t.text)
```

Batch works the same way by default (`mode="auto"`): entries with no caption track are transcribed from audio, come back with `outcome == "processing"` and a `job_id`, cost nothing on that call, and are charged on delivery at the audio rate. Re-send the same batch once the jobs have had time to finish and the text comes back normally — or poll each `job_id` with `tf.transcripts.job()`. Pass `mode="captions"` to read existing caption tracks only, in which case a captionless video fails as `outcome == "error"` with `error.code == "no_captions"` (and `error.retry_with` naming the audio mode):

```python
res = tf.transcripts.batch(ids)                    # captionless entries -> "processing" + job_id
pending = [r.job_id for r in res.results if r.outcome == "processing"]

res = tf.transcripts.batch(ids, mode="captions")   # captions only, no audio fallback
```

## Chunks and Markdown for RAG (2.5.0+)

```python
t = tf.transcripts.video("https://www.youtube.com/watch?v=aircAruvnKk", chunks=True, markdown=True)

for c in t.chunks:                # embedding-sized pieces, split between caption lines
    print(c.index, c.start, c.end, c.tokens, c.url)   # url opens the video at c.start
print(t.markdown)                 # title, channel, length, then timestamped paragraphs
```

`chunks=True` uses 500-token pieces with a 50-token overlap; pass `{"max_tokens": 800, "overlap_tokens": 80}` to change them (100 to 2000, overlap 0 to 200). Both options are free, work on `batch()` too, and an audio-transcription job delivers them when it finishes. For LangChain and LlamaIndex, use `langchain-transcriptfetch` and `llama-index-readers-transcriptfetch`, which are built on these.

## Monitors (2.4.0+)

Watch a YouTube channel or a TikTok/Instagram profile for new videos. Creation
reads the target once to record what is already there (existing videos are
skipped) and starts scheduled checks. Every check costs 1 credit whether or not
it finds new videos, and so does that first read; caption transcripts cost 1
credit more each when enabled. A check whose listing fails is free. See
[monitor docs](https://transcriptfetch.com/docs/monitors?utm_source=github&utm_medium=sdk&utm_campaign=transcript-api-python) for plan limits, audio
billing, retention and webhook verification.

```python
with TranscriptFetch(timeout=120) as tf:
    monitor = tf.monitors.create("@lexfridman", interval_minutes=60, transcripts=True)
    # Save monitor.webhook_secret securely: it is only returned on creation.
    # Optional webhook_url="https://your-app.com/hooks/transcriptfetch".
    # YouTube only: tab="shorts" (or "videos" / "live").
    # Beta: markdown=True and chunks=True shape the transcripts it delivers.
    all_monitors = tf.monitors.list()
    news = tf.monitors.list(since=all_monitors.last_event_id)
    current = tf.monitors.get(monitor.id)
    page = tf.monitors.events(monitor.id, limit=10)
    for event in tf.monitors.iter_events(monitor.id, since=current.last_event_id):
        print(event.type, event.data)
    tf.monitors.update(monitor.id, status="paused")
    tf.monitors.update(monitor.id, webhook_url=None, name=None, transcripts=False)
    # Omitted settings stay unchanged. None clears webhook_url/name.
    tf.monitors.update(monitor.id, status="active")
    checked = tf.monitors.check(monitor.id)  # 1 credit, found or not
    if checked.error:  # listing failure, even with HTTP 200
        print(checked.error)
    tf.monitors.delete(monitor.id)  # removes events too
```

`AsyncTranscriptFetch` exposes the same methods with `await`; use `async for`
with `tf.monitors.iter_events(...)`. Models use snake_case. `monitor.videos`
events carry `data.videos` and optional `data.transcripts` with `ok`, `processing`
or `error` outcomes. `monitor.transcript` events carry the follow-up result
in `data`, linked to the parent via `videos_event_id`. `delivery` describes
webhook attempts. Reading never marks events read: persist the latest event id
and pass it as `since`. Iteration preserves `since` across cursor pages.
Create/check accept `idempotency_key`; the generated key stays stable on retries.
Use a longer client timeout for creation/manual checks, which read the platform.

Single-video options are also supported:

```python
transcript = tf.transcripts.video("dQw4w9WgXcQ", mode="captions", timestamps=False)
```

## Pagination

List endpoints are cursor-paginated. Iterate every result without managing cursors:

```python
for video in tf.transcripts.iter_channel("@lexfridman", limit=10):
    print(video.video_id, video.title)
```

Or page manually via `page.next_cursor` and the `cursor=` argument.

## Async

```python
import asyncio
from transcriptfetch import AsyncTranscriptFetch

async def main():
    async with AsyncTranscriptFetch() as tf:
        t = await tf.transcripts.video("aircAruvnKk")
        print(t.text)
        async for v in tf.transcripts.iter_search("how transformers work", limit=10):
            print(v.title)

asyncio.run(main())
```

## Errors

All errors subclass `TranscriptFetchError`. API errors carry `.status`, `.code`, `.number` (the thousands digit is the family; 5xxx means retry), `.message`, `.docs`, `.retry_with` (the request change that would succeed, when there is one), `.details`, `.request_id`, and a `.retryable` property:

```python
from transcriptfetch import (
    AuthenticationError, InsufficientCreditsError, InvalidRequestError,
    RateLimitError, IdempotencyConflictError, UpstreamUnavailableError,
    InternalServerError, APIError, APIConnectionError, APITimeoutError,
)

try:
    tf.transcripts.video("bad")
except InsufficientCreditsError:
    ...                       # 402: top up at /pricing
except RateLimitError as e:
    print(e.retry_after)      # 429
except APIError as e:
    print(e.status, e.code, e.request_id)
```

## Reliability

- **Automatic retries** on `429` (honoring `Retry-After`) and `5xx`, with exponential backoff + jitter (`max_retries=2` by default).
- **Idempotency**: every write auto-sends an `Idempotency-Key` so a retried request is never double-charged. Override per call with `idempotency_key=...`.
- **Configurable:** `TranscriptFetch(api_key=..., base_url=..., timeout=30, max_retries=2)`. Both clients are context managers and accept a custom `http_client=` (httpx).

## Development

```bash
pip install -e ".[dev]"
ruff check . && mypy src && pytest
```

Tests are fully mocked (no network). MIT licensed.

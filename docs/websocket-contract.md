# WebSocket ASR contract v1

This is the wire contract used by `freeflow/asr/ws.py` and enforced by `freeflow/fake_ws.py` and `tests/test_ws_provider.py`. One WebSocket per dictation. Text frames, JSON UTF-8. No MessagePack in v1.

## Transport

| Item | Rule |
| --- | --- |
| Endpoint | UTF-8 WebSocket URL, for example `wss://host/v1/dictation` |
| Framing | JSON text frames. Binary frames are rejected with `INVALID_MESSAGE` |
| Session | Open the socket when recording starts. Close after `final` or on cancel |
| Max frame | 64 KB for client control frames; 2 MB for `append` |
| Max audio | 25 MB decoded or 360 s server side. Client stops at `max_record_seconds` (default 120 s) |
| Keepalive | Server pings every 20 s; client must answer in 5 s |

## Client to server

### 1. `auth` (must be first)

```json
{
  "type": "auth",
  "access_token": "<token>",
  "language": ["en"],
  "context": {
    "app": { "name": "Slack", "type": "other" },
    "dictionary_context": ["Kubernetes", "Postgres"],
    "textbox_contents": {
      "before_text": "Hi team, ",
      "selected_text": "",
      "after_text": ""
    }
  }
}
```

| Field | Type | Required | Rule |
| --- | --- | --- | --- |
| `type` | `"auth"` | yes | Must be the first message |
| `access_token` | string | yes | Wrong or missing token -> `AUTH_INVALID` |
| `language` | `string[]` | no | ISO 639-1. Max 10. No duplicates. One code forces that language |
| `context` | object | no | Optional. Total serialized frame max 32 KB |
| other fields | | no | Rejected with `INVALID_MESSAGE` |

`context` fields (all optional):

| Field | Rule |
| --- | --- |
| `app.name` | 1..100 chars |
| `app.type` | `email` \| `ai` \| `other` |
| `dictionary_context` | 1..1000 items, each 1..60 chars, no duplicates |
| `user_identifier` | max 256 chars |
| `user_first_name`, `user_last_name` | max 60 chars each |
| `textbox_contents.before_text` | max 200 chars |
| `textbox_contents.selected_text` | max 2000 chars |
| `textbox_contents.after_text` | max 100 chars |

FreeFlow sends only `app` (name/type) and `dictionary_context` in v0.1. Textbox and user fields are accepted by the contract for other clients.

### 2. `append` (audio packets)

```json
{
  "type": "append",
  "position": 0,
  "audio_packets": {
    "packets": ["<base64 WAV 1>", "<base64 WAV 2>"],
    "volumes": [0.21, 0.34],
    "packet_duration": 1.0,
    "audio_encoding": "wav",
    "byte_encoding": "base64"
  }
}
```

| Field | Type | Rule |
| --- | --- | --- |
| `position` | integer | Packets already sent. First is `0`. Gaps or overlaps -> `POSITION_MISMATCH` |
| `packets` | `Base64[]` | 1..10 items. Complete WAV files, 32044 bytes each |
| `volumes` | `number[]` | Same length as `packets`. Each 0.0..1.0 (RMS loudness). Mismatch -> `VOLUME_COUNT_MISMATCH` |
| `packet_duration` | number | Seconds. Must stay constant within ±0.001 s for the session. Change -> `CHUNK_DURATION_MISMATCH` |
| `audio_encoding` | `"wav"` | Anything else -> `INVALID_AUDIO_FORMAT` |
| `byte_encoding` | `"base64"` | `"binary"` in v1 -> `UNSUPPORTED_ENCODING` |

Packet format: RIFF/WAVE, PCM format tag 1, 1 channel, 16000 Hz, 16-bit little-endian, 44-byte header + 32000 data bytes = **32044 bytes**. The fake server checks the RIFF/WAVE/fmt/data markers, format tag, channel count, sample rate, bit depth and data size. Any other size or format -> `INVALID_AUDIO_FORMAT`. All-zero (silent) packets are valid.

A short final second is **padded with zeros** to a full 1.0 s packet so `packet_duration` never changes. Example: 2.4 s of audio -> 2 streamed packets + 1 padded packet -> `commit.total_packets = 3`.

### 3. `commit`

```json
{ "type": "commit", "total_packets": 3 }
```

| Field | Type | Rule |
| --- | --- | --- |
| `total_packets` | integer | Must equal packets received. Mismatch -> `COMMIT_COUNT_MISMATCH`. `0` -> `EMPTY_SESSION` |

No messages are allowed after `commit` except the server's `text` and `error` responses.

## Server to client

### `auth_ack`

```json
{ "status": "auth" }
```

Sent within the auth timeout. No other message may come first.

### `text`

```json
{
  "status": "text",
  "position": 2,
  "final": false,
  "body": { "text": "hello there", "detected_language": "en" }
}
```

| Field | Rule |
| --- | --- |
| `position` | Packets processed. Non-decreasing, 0..packets received |
| `final` | `false` = optional partial. `true` = final, exactly one per session, last message before close |
| `body.text` | Full text so far, not a delta. Final text may be empty for pure silence |
| `body.detected_language` | ISO 639-1 |

Partials are optional. The final message must arrive within the commit timeout (default 2000 ms) after `commit`.

### `error`

```json
{ "status": "error", "code": "AUTH_INVALID", "message": "Token rejected", "retryable": false }
```

| Code | Retryable | Meaning | Client action |
| --- | --- | --- | --- |
| `INVALID_MESSAGE` | no | Bad JSON, unknown type, missing field | Fail session |
| `AUTH_INVALID` | no | Token rejected | Fail, ask user to fix token |
| `AUTH_TIMEOUT` | yes | No auth acknowledgement in time | Fail, retry allowed |
| `POSITION_MISMATCH` | no | `append.position` wrong | Fail; client bug |
| `CHUNK_DURATION_MISMATCH` | no | `packet_duration` changed | Fail; client bug |
| `VOLUME_COUNT_MISMATCH` | no | `volumes` length differs from `packets` | Fail; client bug |
| `INVALID_AUDIO_FORMAT` | no | Bad packet bytes or encoding | Fail; client bug |
| `UNSUPPORTED_ENCODING` | no | Encoding not supported | Fail |
| `COMMIT_COUNT_MISMATCH` | no | `total_packets` wrong | Fail; client bug |
| `EMPTY_SESSION` | no | Commit with zero packets | Fail |
| `INTERNAL_ERROR` | yes | Server fault | Fail, retry allowed |
| `MODEL_TIMEOUT` | yes | Speech model timed out | Fail, retry allowed |
| `OVERLOADED` | yes | Busy / rate limited | Fail, retry later |
| `IDLE_TIMEOUT` | yes | No message for 10 s | Fail, retry allowed |

Client-only error codes raised locally by `WebSocketAsr`:

| Code | Retryable | Meaning |
| --- | --- | --- |
| `CONFIG_ERROR` | no | URL is empty |
| `CONNECTION_FAILED` | yes | Could not connect within connect timeout |
| `CONNECTION_CLOSED` | yes | Socket closed before final |
| `FINAL_TIMEOUT` | yes | No final within commit timeout |
| `CONTEXT_TOO_LARGE` | no | Auth frame bigger than 32 KB |
| `CLIENT_PROTOCOL_ERROR` | no | Local audio packet count mismatch |
| `INVALID_MESSAGE` | no | Server sent bad JSON or an unknown status |
| `AUTH_INVALID` | no | Server closed with code 4001 |
| `PROTOCOL_ERROR` | no | Server closed with code 4002 |
| `AUDIO_TOO_LARGE` | no | Server closed with code 4003 |

### Close codes

| Code | Meaning |
| --- | --- |
| 1000 | Normal close after `final`, or client cancel |
| 1011 | Server internal error (`CONNECTION_CLOSED`) |
| 4001 | Authentication failed (`AUTH_INVALID`) |
| 4002 | Protocol violation (`PROTOCOL_ERROR`; server usually sent `error` first) |
| 4003 | Audio too long or too large (`AUDIO_TOO_LARGE`) |

## Timeouts (defaults, configurable)

| Stage | Default | On timeout |
| --- | --- | --- |
| TCP/TLS/WebSocket connect | 1500 ms | `CONNECTION_FAILED`, no insert |
| Auth acknowledgement | 1000 ms | `AUTH_TIMEOUT` / `AUTH_TIMEOUT` error |
| Final after `commit` | 2000 ms | `FINAL_TIMEOUT`, socket closed |
| Server idle read | 10 s | server sends `IDLE_TIMEOUT` |
| LLM cleanup | 1500 ms | use rule-cleaned text |
| Short tap | 500 ms | discard, no insert |
| Cancel window after start | 1000 ms | another key cancels recording |

Pipeline behavior on any ASR error: emit an error notice, keep the previous clipboard, insert nothing, return to idle. Text is not inserted on error.

## Test cases

`tests/test_ws_provider.py` covers:

- Happy path with 2.4 s audio -> 3 packets, correct positions, auth context, partial preview, final transcript.
- Short audio (0.3 s) -> 1 padded packet; exact 1.0 s and 2.0 s -> no extra packet.
- 12.2 s audio -> 13 packets, batches <= 10, contiguous positions.
- `auth_error` -> `AUTH_INVALID` not retryable; close 4001 -> `AUTH_INVALID`.
- Commit error `MODEL_TIMEOUT` -> retryable; close 1011 on commit -> `CONNECTION_CLOSED`.
- Silent server -> `FINAL_TIMEOUT` within bound.
- Connection refused -> `CONNECTION_FAILED`; empty URL -> `CONFIG_ERROR`.
- Cancel before finish and during wait -> empty transcript, no insert, no commit after cancel.
- Zero audio -> empty transcript, no commit.
- Raw client checks: append before auth, position mismatch, chunk duration mismatch, volume count mismatch, bad packet size, correct size but bad WAV header, bad encoding, empty session, commit count mismatch, valid session with a real WAV packet.

Run the fake server for manual tests:

```bat
.venv\Scripts\python.exe -m freeflow fake-server --port 8765 --token test-token
```

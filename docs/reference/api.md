---
icon: lucide/api
---

# Data API

OpenFlight serves a read-only HTTP data API alongside the kiosk UI. It exists
so the range can be instrumented without the kiosk: phones, scorecards, and
analysis scripts read the same shot data the UI shows. Write endpoints exist
for kiosk operation (club selection, screen sleep, shutdown) but are not part
of the data API and are not documented as a public contract.

All endpoints live on the main server (`scripts/start-kiosk.sh`, default port
8080). There is no authentication — the API is meant for a trusted local
network.

## Shot stream (SSE)

`GET /api/shots/stream` streams every completed shot as Server-Sent Events.
This is the primary integration point; the companion phone app consumes it.

| Aspect | Behaviour |
| --- | --- |
| Schema | Version 2, the only supported version. `?schema=2` is accepted for clients that name it; anything else is a 400. |
| Events | One JSON object per event: `{"schema_version": 2, "type": ..., ...fields}` |
| Event types | `shot`, `shot_processing`, `profiles`, `power_status`, `session_cleared`, `shot_deleted`, `club_changed` |
| Resume | Send `Last-Event-ID` (or `?last_event_id=`). The stream seeds the client with the state and shots it missed, then goes live. Shot event ids are stable per shot. |
| Features | The `OpenFlight-Features` response header names the optional event types this server supports (`provisional_shots`, `shot_processing`, `profiles`, `power_status`, `shot_deleted`, `club`, `shot_catch_up`, `deletion_catch_up`). |
| Backpressure | If the subscriber pool is full the stream refuses the client with a 503 rather than slowing the measurement path. |

A `shot` event carries the full shot card: speeds, spin, angles, carry, and
enrichment state (`pending` / `complete` / `skipped` with a reason). The
durable record of the same shots is the session log — see
[session log schema](session-log.md).

## Camera endpoints

| Endpoint | Method | Returns |
| --- | --- | --- |
| `/api/camera/preview.jpg` | GET | A JPEG still from the main capture stream. 404 when capture is not enabled, 503 when it is not running. |
| `/api/camera/exposure-quality` | GET | Automatic exposure state derived from the latest impact-zone pixels: `sample_available`, `status`, and the `auto_exposure` block. |
| `/api/camera/replays/<replay_id>/prepare` | POST | Prepares (and caches) the MP4 for a shot's high-speed clip; returns its playback URL. 405 on GET — preparation only happens after an explicit replay interaction. |
| `/api/camera/replays/<replay_id>/video` | GET | The prepared MP4 byte stream. |

Replay ids come from the `camera_replay` block of a shot in the stream or
session log.

## Status endpoints

| Endpoint | Method | Returns |
| --- | --- | --- |
| `/api/club` | GET | The currently selected club (ClubType value, e.g. `7-iron`). |
| `/api/calibration/iwr6843/orientation` | GET | The installed IWR6843 mounting calibration. |

## Related

- [Session log schema](session-log.md) — the durable JSONL record every
  stream event also lands in.
- [iOS BLE protocol](../ios-ble.md) — the same schema 2 events over Bluetooth.
- [Cloud uploader contract](cloud-uploader-spec.md) — how completed session
  logs leave the unit.
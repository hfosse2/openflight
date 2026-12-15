"""SimConnector: pairs a codec with a TCP transport, and the codec registry.

A connector is the unit the server fans shots out to. Adding a new simulator
means writing a codec and registering it here — nothing else in the server or
transport changes.

Each connector owns a bounded send queue and a sender thread so a stalled peer
(TCP window full, laggy remote sim) can never block the shot pipeline or delay
delivery to other connectors (PR #115 review #2).
"""

import logging
import queue
import threading
from typing import Callable, List, Optional

from openflight.sim.config import ConnectorConfig
from openflight.sim.transport import DEFAULT_BACKOFF, Codec, TcpSimClient
from openflight.sim.types import InboundEvent, ResolvedShot, StatusEvent

logger = logging.getLogger(__name__)

# Shots buffered per connector before the oldest queued shot is dropped. A
# stalled sim degrades to "recent shots only"; the shot-number gap is visible
# to the simulator instead of silently piling up memory.
DEFAULT_SEND_QUEUE_SIZE = 64


class SimConnector:
    """One simulator endpoint: codec + transport + per-target callback routing.

    Callbacks are invoked as ``on_status(target, StatusEvent)`` and
    ``on_inbound(target, InboundEvent)`` so the server can multiplex several
    connectors through a single pair of handlers. ``on_send_failed(target,
    error)`` reports a queued send that failed on the sender thread.
    """

    def __init__(
        self,
        codec: Codec,
        host: str,
        port: int,
        heartbeat_interval_s: float = 5.0,
        on_status: Optional[Callable[[str, StatusEvent], None]] = None,
        on_inbound: Optional[Callable[[str, InboundEvent], None]] = None,
        backoff_seconds=DEFAULT_BACKOFF,
        on_send_failed: Optional[Callable[[str, OSError], None]] = None,
        send_queue_size: int = DEFAULT_SEND_QUEUE_SIZE,
    ):
        self.codec = codec
        self.name = codec.name
        self.host = host
        self.port = port
        self._on_status_user = on_status
        self._on_inbound_user = on_inbound
        self._on_send_failed = on_send_failed
        self._send_queue: "queue.Queue[bytes]" = queue.Queue(maxsize=send_queue_size)
        self._send_thread: Optional[threading.Thread] = None
        self._send_stop = threading.Event()
        self._client = TcpSimClient(
            host=host,
            port=port,
            codec=codec,
            heartbeat_interval_s=heartbeat_interval_s,
            name=codec.name,
            on_inbound=self._handle_inbound,
            on_status=self._handle_status,
            backoff_seconds=backoff_seconds,
        )

    def _handle_status(self, event: StatusEvent) -> None:
        if self._on_status_user is not None:
            self._on_status_user(self.name, event)

    def _handle_inbound(self, event: InboundEvent) -> None:
        if self._on_inbound_user is not None:
            self._on_inbound_user(self.name, event)

    def start(self) -> None:
        self._client.start()
        self._send_stop.clear()
        self._send_thread = threading.Thread(
            target=self._send_loop,
            name=f"{self.name}-send",
            daemon=True,
        )
        self._send_thread.start()

    def stop(self) -> None:
        self._send_stop.set()
        # Close the client first: it unblocks a sender stuck in sendall on a
        # stalled peer, and the _send_stop guard keeps shutdown from reporting
        # that interrupted write as a send failure.
        self._client.stop()
        sender = self._send_thread
        if sender is not None and sender.is_alive():
            sender.join(timeout=3.0)
        self._send_thread = None

    def is_connected(self) -> bool:
        return self._client.is_connected()

    @property
    def state(self):
        return self._client.state

    def send_shot(self, resolved: ResolvedShot) -> None:
        """Hand a resolved shot to this connector's send queue.

        Never blocks the caller on a stalled peer: the frame is serialized
        here (so codec errors surface synchronously, as before) and the write
        happens on the sender thread. When the queue is full the oldest queued
        shot is dropped in favour of the newest — a degraded sim shows a
        shot-number gap rather than accumulating stale backlog.

        Raises OSError only if serialization fails; a failed *write* is
        reported through ``on_send_failed`` instead.
        """
        frame = self.codec.build_shot(resolved)
        if self._send_queue.full():
            try:
                self._send_queue.get_nowait()
            except queue.Empty:  # pragma: no cover - raced drain by sender
                pass
            logger.warning(
                "[%s] send queue full; dropping oldest queued shot",
                self.name,
            )
        self._send_queue.put_nowait(frame)

    def _send_loop(self) -> None:
        while not self._send_stop.is_set():
            try:
                frame = self._send_queue.get(timeout=0.25)
            except queue.Empty:
                continue
            try:
                self._client.send_raw(frame)
            except OSError as e:
                if self._send_stop.is_set():
                    # Shutdown closed the socket mid-write; not a real failure.
                    return
                logger.warning("[%s] queued send failed: %s", self.name, e)
                if self._on_send_failed is not None:
                    try:
                        self._on_send_failed(self.name, e)
                    except Exception:  # pylint: disable=broad-except
                        logger.exception("[%s] send-failure callback raised", self.name)


def _codec_for(cfg: "ConnectorConfig") -> Codec:
    """Instantiate the codec for a connector type. Import is local to avoid an
    import cycle (the codec imports sim.types/resolver).

    The OpenConnect V1 codec is shared: GSPro uses it on 921; OpenGolfSim uses it
    through its OpenConnect plugin (also 921), named "opengolfsim" so
    the UI/logs/config say OpenGolfSim rather than GSPro; PAR-TEE listens for it
    on the phone's Wi-Fi address (921), named "partee" for the same reason.
    """
    if cfg.type not in ("gspro", "opengolfsim", "partee"):
        raise ValueError(f"unknown simulator connector type: {cfg.type!r}")
    from openflight.gspro.codec import GSProCodec  # pylint: disable=import-outside-toplevel

    return GSProCodec(device_id=cfg.device_id, units=cfg.units, name=cfg.type)


def build_connector(
    cfg: "ConnectorConfig",
    on_status: Optional[Callable[[str, StatusEvent], None]] = None,
    on_inbound: Optional[Callable[[str, InboundEvent], None]] = None,
    backoff_seconds=DEFAULT_BACKOFF,
    on_send_failed: Optional[Callable[[str, OSError], None]] = None,
) -> SimConnector:
    """Build a single connector from a resolved ConnectorConfig."""
    codec = _codec_for(cfg)
    return SimConnector(
        codec=codec,
        host=cfg.host,
        port=cfg.port,
        heartbeat_interval_s=cfg.heartbeat_interval_s,
        on_status=on_status,
        on_inbound=on_inbound,
        backoff_seconds=backoff_seconds,
        on_send_failed=on_send_failed,
    )


def build_connectors(
    cfgs: List["ConnectorConfig"],
    on_status: Optional[Callable[[str, StatusEvent], None]] = None,
    on_inbound: Optional[Callable[[str, InboundEvent], None]] = None,
    backoff_seconds=DEFAULT_BACKOFF,
    on_send_failed: Optional[Callable[[str, OSError], None]] = None,
) -> List[SimConnector]:
    """Build every connector in a resolved config list."""
    return [
        build_connector(
            cfg,
            on_status=on_status,
            on_inbound=on_inbound,
            backoff_seconds=backoff_seconds,
            on_send_failed=on_send_failed,
        )
        for cfg in cfgs
    ]

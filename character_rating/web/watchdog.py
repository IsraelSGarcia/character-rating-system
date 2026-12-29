"""Server watchdog for automatic lifecycle management and clean shutdown.

Monitors active browser tabs via periodic heartbeats. When all browser tabs
are closed (or after a network disconnect exceeding the grace period), the
watchdog cleanly shuts down the application server.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from typing import Dict, Set

logger = logging.getLogger(__name__)


class ServerWatchdog:
    """Monitors client heartbeats and terminates server when no browser tabs remain."""

    def __init__(
        self,
        grace_period_startup: float = 18.0,
        disconnect_timeout: float = 5.0,
        enabled: bool = True,
    ) -> None:
        self.grace_period_startup = grace_period_startup
        self.disconnect_timeout = disconnect_timeout
        self.enabled = enabled
        self.started_at = time.time()
        self.last_heartbeat = time.time()
        self.active_tabs: Set[str] = set()
        self._tab_last_seen: Dict[str, float] = {}
        self._lock = threading.Lock()
        self._running = False
        self._has_ever_connected = False
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        """Start the watchdog monitoring loop."""
        if not self.enabled or self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._monitor_loop, daemon=True, name="WatchdogThread")
        self._thread.start()
        logger.info("Watchdog started. Auto-shutdown active when browser tabs close.")

    def stop(self) -> None:
        """Stop the watchdog loop."""
        self._running = False

    def record_heartbeat(self, tab_id: str, closing: bool = False) -> None:
        """Record a heartbeat or tab closing event from the browser."""
        if not self.enabled:
            return
        now = time.time()
        with self._lock:
            self._has_ever_connected = True
            if closing:
                self.active_tabs.discard(tab_id)
                self._tab_last_seen.pop(tab_id, None)
                logger.debug(f"Tab '{tab_id}' explicitly closed. Remaining active tabs: {len(self.active_tabs)}")
            else:
                self.active_tabs.add(tab_id)
                self._tab_last_seen[tab_id] = now
                self.last_heartbeat = now

    def _monitor_loop(self) -> None:
        """Watchdog loop checking tab presence every 1.5 seconds."""
        while self._running:
            time.sleep(1.5)
            now = time.time()

            # Startup grace period: give the browser ample time to launch and establish first connection
            if now - self.started_at < self.grace_period_startup:
                continue

            with self._lock:
                # Expire stale tabs that haven't sent a heartbeat in 5 minutes (fallback for browser crashes;
                # normal tab close sends closing=True)
                stale_threshold = now - 300.0
                stale = [t for t, ts in self._tab_last_seen.items() if ts < stale_threshold]
                for t in stale:
                    self.active_tabs.discard(t)
                    self._tab_last_seen.pop(t, None)

                if self._has_ever_connected:
                    time_since_last_hb = now - self.last_heartbeat
                    # Condition A: No active tabs left and at least disconnect_timeout has passed
                    if len(self.active_tabs) == 0 and time_since_last_hb >= self.disconnect_timeout:
                        logger.info("All browser tabs closed. Automatically terminating server...")
                        os._exit(0)
                    # Condition B: Browser hung or network dropped without explicit unload
                    elif time_since_last_hb >= 300.0:
                        logger.info("Heartbeat lost. Automatically terminating server...")
                        os._exit(0)


# Global singleton instance
watchdog_instance = ServerWatchdog()

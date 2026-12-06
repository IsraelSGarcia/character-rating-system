"""Entry point to launch the Character Preference Rating System web application."""

import argparse
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

from character_rating.web.app import create_app


def is_port_in_use(host: str, port: int) -> bool:
    """Check if the given host and port are already accepting TCP connections."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        try:
            sock.connect((host, port))
            return True
        except (socket.error, OSError):
            return False


def _open_browser_when_ready(url: str, max_retries: int = 50, delay: float = 0.1) -> None:
    """Poll the local HTTP endpoint until responding, then open the default browser."""
    for _ in range(max_retries):
        time.sleep(delay)
        try:
            with urllib.request.urlopen(url, timeout=0.5) as resp:
                if resp.status == 200:
                    break
        except Exception:
            pass
    try:
        webbrowser.open(url)
    except Exception:
        pass


def main():
    parser = argparse.ArgumentParser(description="Run the Character Rating System Web App")
    parser.add_argument("--port", type=int, default=5050, help="HTTP port to bind (default: 5050)")
    parser.add_argument("--host", default="127.0.0.1", help="Host interface (default: 127.0.0.1)")
    parser.add_argument("--db", default="data/characters.db", help="Path to SQLite database")
    parser.add_argument("--no-auto-shutdown", action="store_true", help="Disable auto-shutdown on browser close")
    parser.add_argument(
        "--open-browser",
        action="store_true",
        default=True,
        help="Automatically open default browser once server is ready (default: True)",
    )
    parser.add_argument(
        "--no-browser",
        dest="open_browser",
        action="store_false",
        help="Do not automatically open default browser",
    )
    args = parser.parse_args()

    url = f"http://{args.host}:{args.port}/"

    # If server is already running, open the browser directly and exit cleanly
    if is_port_in_use(args.host, args.port):
        if args.open_browser:
            webbrowser.open(url)
        sys.exit(0)

    # Ensure data directory exists
    Path(args.db).parent.mkdir(parents=True, exist_ok=True)

    app = create_app(db_path=args.db)
    service = app.config["RATING_SERVICE"]

    # Pre-cache and resolve missing character portraits in the background
    service.start_background_image_sync()

    # Start server watchdog to auto-close server when browser tab is closed
    if not args.no_auto_shutdown:
        from character_rating.web.watchdog import watchdog_instance

        watchdog_instance.start()

    # Launch browser automatically in the background once server starts accepting connections
    if args.open_browser:
        threading.Thread(target=_open_browser_when_ready, args=(url,), daemon=True).start()

    app.run(host=args.host, port=args.port, debug=False, threaded=True)


if __name__ == "__main__":
    main()

"""Start Parakh:  python run.py   then open http://localhost:8000"""
import argparse
import threading
import webbrowser

import uvicorn

if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--port", type=int, default=8000)
    a.add_argument("--share", action="store_true", help="let phones on the same Wi-Fi open it")
    a.add_argument("--no-browser", action="store_true")
    o = a.parse_args()
    if not o.no_browser:
        threading.Timer(2.5, lambda: webbrowser.open(f"http://localhost:{o.port}")).start()
    print(f"Parakh is starting on http://localhost:{o.port}  (press Ctrl+C to stop)")
    uvicorn.run("parakh.server:app", host="0.0.0.0" if o.share else "127.0.0.1", port=o.port, log_level="warning")

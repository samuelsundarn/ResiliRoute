"""ResiliRoute by Team Genesis - start the whole platform with:  python run.py

No packages to install. Needs Python 3.9 or newer.
Optional: copy .env.example to .env and add your free Gemini and OpenWeatherMap keys.
"""
import os
import sys
import threading
import time
import webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "backend"))

if sys.version_info < (3, 9):
    print("Python 3.9 or newer is required. You have %s." % sys.version.split()[0])
    sys.exit(1)

import config  # noqa: E402
from server import serve  # noqa: E402


def main():
    no_browser = "--no-browser" in sys.argv
    try:
        httpd = serve()
    except OSError:
        print("Ports %d-%d are all busy. Close old ResiliRoute terminals (Ctrl+C) and try again." % (config.PORT, config.PORT + 9))
        sys.exit(1)
    import server as _srv
    port = httpd.server_address[1]
    url = "http://localhost:%d" % port
    print("")
    print("  ResiliRoute - AI Disruption Recovery & Asset Response Orchestrator")
    print("  Team Genesis | Hexaware Mavericks Gen AI Designathon | build %s" % _srv.BUILD)
    print("  Running from     : %s" % HERE)
    if port != config.PORT:
        print("")
        print("  NOTE: port %d is still used by an OLD copy of the app. This new copy runs on port %d." % (config.PORT, port))
        print("  Use the address below (the browser opens it for you), or close the old terminal window.")
    print("  ------------------------------------------------------------------")
    print("  Landing page     : %s" % url)
    print("  Control room     : %s/console" % url)
    print("  Traveller app    : %s/traveller" % url)
    print("  Voice kiosk      : %s/kiosk" % url)
    print("  Gemini key       : %s" % ("found" if config.GEMINI_API_KEY else "not set (offline explainer will be used)"))
    print("  Weather key      : %s" % ("found" if config.OPENWEATHER_API_KEY else "not set (simulated weather)"))
    print("  Press Ctrl+C to stop.")
    print("")
    if not no_browser:
        threading.Thread(target=lambda: (time.sleep(1.0), webbrowser.open(url)), daemon=True).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("Stopped.")


if __name__ == "__main__":
    main()

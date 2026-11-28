"""Gemini key check. Run:  py check_gemini.py   (Mac: python3 check_gemini.py)
Prints exactly what Google returns so we can see why calls fail."""
import json
import os
import sys
import urllib.error
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "backend"))
import config  # noqa: E402  (reads .env)

try:
    import llm  # noqa: E402
    print("App code version :", "NEW (auto model discovery)" if hasattr(llm, "_discover") else "OLD - replace the backend folder")
except Exception as e:
    print("Could not load app code:", e)

key = config.GEMINI_API_KEY
print("Key found in .env:", bool(key), "| starts with:", key[:4] + "..." if key else "-", "| length:", len(key))
print("Model in .env    :", config.GEMINI_MODEL)
API = "https://generativelanguage.googleapis.com/v1beta"


def call(url, body=None, header=True):
    h = {"Content-Type": "application/json"}
    if header:
        h["x-goog-api-key"] = key
    else:
        url += ("&" if "?" in url else "?") + "key=" + key
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body else None, headers=h,
                                 method="POST" if body else "GET")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "ignore")
    except Exception as e:
        return "NETWORK ERROR", str(e)


print("\n1) Listing models your key can use...")
st, txt = call(API + "/models?pageSize=200")
print("   status:", st)
flash = []
if st == 200:
    for m in json.loads(txt).get("models", []):
        if "generateContent" in m.get("supportedGenerationMethods", []):
            flash.append(m["name"].replace("models/", ""))
    print("   models:", ", ".join(n for n in flash if "gemini" in n) or "(none)")
else:
    print("   reply:", txt[:600])

print("\n2) Trying a tiny request...")
body = {"contents": [{"role": "user", "parts": [{"text": "Say OK"}]}]}
import re  # noqa: E402
tries = [config.GEMINI_MODEL, "gemini-flash-latest"] + sorted(
    [n for n in flash if "flash" in n and not re.search(llm.SKIP, n)],
    key=lambda n: ("lite" not in n, llm._version(n)), reverse=True)
done = set()
for m in tries:
    if m in done:
        continue
    done.add(m)
    st, txt = call("%s/models/%s:generateContent" % (API, m), body)
    print("   %-28s -> %s %s" % (m, st, "OK" if st == 200 else txt[:300].replace("\n", " ")))
    if st == 200:
        print("\nWORKS with model:", m, "  Put this in .env as GEMINI_MODEL=" + m)
        break
else:
    st, txt = call("%s/models/%s:generateContent" % (API, config.GEMINI_MODEL), body, header=False)
    print("   (key in URL instead) ->", st, txt[:300].replace("\n", " "))
    print("\nNo model worked. Copy everything above and send it to Claude.")
input("\nPress Enter to close...")

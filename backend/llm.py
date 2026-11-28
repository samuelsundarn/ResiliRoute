"""Gemini + OpenWeatherMap clients using only the Python standard library.

Every call has a short timeout and returns None on failure so callers can fall back to
deterministic text. The demo never breaks because of the network or a missing key.
"""
import base64
import hashlib
import json
import re
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import config

_cache = {}
LIVE = {"on": True}  # runtime switch from the control room: off = demo mode (no external API calls)


def gemini_on():
    return LIVE["on"] and bool(config.GEMINI_API_KEY)


def weather_on():
    return LIVE["on"] and bool(config.OPENWEATHER_API_KEY)


def set_live(on):
    LIVE["on"] = bool(on)
    if LIVE["on"]:
        check_async()
_lock = threading.Lock()
STATUS = {"gemini": "offline", "gemini_model": None, "gemini_error": None, "weather": "simulated",
          "weather_error": None, "calls": 0}
DEFAULT_MODEL = "gemini-3.8-flash"
_MODELS = []
for m in (config.GEMINI_MODEL, DEFAULT_MODEL, "gemini-flash-latest"):
    if m and m not in _MODELS:
        _MODELS.append(m)
_discovered = {"done": False}
API = "https://generativelanguage.googleapis.com/v1beta"

try:
    _CTX = ssl.create_default_context()
except Exception:  # pragma: no cover
    _CTX = None


def _headers():
    return {"Content-Type": "application/json", "x-goog-api-key": config.GEMINI_API_KEY}


def _post(url, body, timeout):
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers=_headers(), method="POST")
    with urllib.request.urlopen(req, timeout=timeout, context=_CTX) as r:
        return json.loads(r.read().decode("utf-8"))


def _version(name):
    m = re.search(r"gemini-(\d+(?:\.\d+)?)", name)
    return float(m.group(1)) if m else 0.0


_busy = {}  # model -> time until which we skip it (503 / overloaded)
SKIP = r"image|tts|audio|live|embed|transcribe|robotics|computer|omni|nano|customtools|exp|8b|gemini-[12]\."


def _discover():
    """Ask the API which Flash models this key can use (newest first), so a retired or busy model never breaks the demo."""
    if _discovered["done"]:
        return _discovered.get("list", [])
    _discovered["done"] = True
    try:
        req = urllib.request.Request(API + "/models?pageSize=200", headers=_headers())
        with urllib.request.urlopen(req, timeout=10, context=_CTX) as r:
            data = json.loads(r.read().decode("utf-8"))
        names = []
        for mdl in data.get("models", []):
            n = mdl.get("name", "").replace("models/", "")
            if ("generateContent" in mdl.get("supportedGenerationMethods", []) and "flash" in n
                    and not re.search(SKIP, n)):
                names.append(n)
        # full models newest first, then the lite models newest first
        names.sort(key=lambda n: ("lite" not in n, _version(n), "preview" not in n), reverse=True)
        _discovered["list"] = [n for n in names if n not in _MODELS]
        return _discovered["list"]
    except Exception as e:
        STATUS["gemini_error"] = "Model list failed: %s" % str(e)[:150]
        return []


def _body(parts, want_json, model, temperature, thinking=True):
    gc = {}
    if _version(model) >= 3 or "latest" in model:
        if thinking:
            gc["thinkingConfig"] = {"thinkingLevel": "low"}  # fast answers; Gemini 3 keeps its default temperature
    else:
        gc["temperature"] = temperature
    if want_json:
        gc["responseMimeType"] = "application/json"
    return {"contents": [{"role": "user", "parts": parts}], "generationConfig": gc}


def gemini(prompt, want_json=True, image_b64=None, timeout=25, temperature=0.4, system=None):
    """Returns parsed JSON (or text) from Gemini, or None if unavailable."""
    if not gemini_on():
        return None
    key = hashlib.sha1((prompt + str(want_json) + (image_b64 or "")[:64] + (system or "")).encode("utf-8")).hexdigest()
    with _lock:
        if key in _cache:
            return _cache[key]
    parts = [{"text": prompt}]
    if image_b64:
        parts.append({"inline_data": {"mime_type": "image/jpeg", "data": image_b64}})
    tried = set()
    now = time.time()
    order = ([STATUS["gemini_model"]] if STATUS["gemini_model"] else []) + list(_MODELS) + _discover()
    queue_ = [m for m in order if _busy.get(m, 0) < now] or order  # skip models that were overloaded a moment ago
    busy_hits = 0
    while queue_:
        model = queue_.pop(0)
        if model in tried:
            continue
        tried.add(model)
        url = "%s/models/%s:generateContent" % (API, urllib.parse.quote(model))
        thinking = True
        for _attempt in range(2):
            try:
                bd = _body(parts, want_json, model, temperature, thinking)
                if system:
                    bd["systemInstruction"] = {"parts": [{"text": system}]}
                data = _post(url, bd, timeout)
                cand = data["candidates"][0]["content"]["parts"]
                text = "".join(p.get("text", "") for p in cand if not p.get("thought"))
                out = json.loads(_strip_fence(text)) if want_json else text.strip()
                STATUS.update(gemini="live", gemini_model=model, gemini_error=None)
                STATUS["calls"] += 1
                with _lock:
                    _cache[key] = out
                return out
            except urllib.error.HTTPError as e:
                msg = e.read().decode("utf-8", "ignore")[:300]
                STATUS["gemini_error"] = "%s: HTTP %s %s" % (model, e.code, msg)
                low = msg.lower()
                if e.code == 400 and thinking and "think" in low:
                    thinking = False  # model doesn't accept thinkingLevel: retry once without it
                    continue
                if e.code in (500, 502, 503, 504, 429) or "unavailable" in low or "high demand" in low:
                    _busy[model] = time.time() + 120  # overloaded or rate-limited: skip it for 2 minutes
                    busy_hits += 1
                    if busy_hits >= 6:
                        STATUS["gemini"] = "busy"
                        return None
                    break  # try the next model
                if e.code == 404 or (e.code in (400, 403) and ("model" in low or "not found" in low or "no longer" in low
                                                              or "modalit" in low)):
                    break  # retired or wrong model: try the next one
                STATUS["gemini"] = "error"
                return None
            except Exception as e:  # network, timeout, bad JSON
                STATUS["gemini_error"] = "%s: %s" % (model, str(e)[:200])
                STATUS["gemini"] = "error"
                return None
    STATUS["gemini"] = "error"
    return None


TTS_MODELS = ["gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts", "gemini-3.1-flash-tts-preview",
              "gemini-2.5-flash-preview-tts"]
_tts_cache = {}
LANG_NAME = {"en": "English (Indian accent)", "hi": "Hindi", "ta": "Tamil", "te": "Telugu"}


def _wav(pcm, rate=24000):
    import io
    import wave
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


def tts(text, lang="en"):
    """Speech for languages the browser can't voice (Tamil, Telugu...) via Gemini TTS. Returns WAV bytes or None."""
    if not gemini_on() or not text.strip():
        return None
    ck = (text, lang)
    if ck in _tts_cache:
        return _tts_cache[ck]
    # Only the words to be spoken go to the speech model: style instructions get read aloud by some TTS models.
    body = {"contents": [{"role": "user", "parts": [{"text": text}]}],
            "generationConfig": {"responseModalities": ["AUDIO"],
                                 "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": "Kore"}}}}}
    models = ([STATUS.get("tts_model")] if STATUS.get("tts_model") else []) + TTS_MODELS
    seen = set()
    for model in models:
        if model in seen or _busy.get(model, 0) > time.time():
            continue
        seen.add(model)
        try:
            data = _post("%s/models/%s:generateContent" % (API, urllib.parse.quote(model)), body, 40)
            part = next(p for p in data["candidates"][0]["content"]["parts"] if "inlineData" in p or "inline_data" in p)
            inline = part.get("inlineData") or part.get("inline_data")
            raw = base64.b64decode(inline["data"])
            mime = inline.get("mimeType") or inline.get("mime_type") or ""
            rate = int(re.search(r"rate=(\d+)", mime).group(1)) if "rate=" in mime else 24000
            wav = raw if raw[:4] == b"RIFF" else _wav(raw, rate)
            STATUS.update(tts_model=model, tts_error=None)
            if len(_tts_cache) > 200:
                _tts_cache.clear()
            _tts_cache[ck] = wav
            return wav
        except urllib.error.HTTPError as e:
            msg = e.read().decode("utf-8", "ignore")[:200]
            STATUS["tts_error"] = "%s: HTTP %s %s" % (model, e.code, msg)
            if e.code in (429, 500, 502, 503, 504):
                _busy[model] = time.time() + 120
            continue
        except Exception as e:
            STATUS["tts_error"] = "%s: %s" % (model, str(e)[:160])
            continue
    return None


def _strip_fence(t):
    t = t.strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1] if "\n" in t else t
        t = t.rsplit("```", 1)[0]
    return t


_weather = {"t": 0, "data": None}  # Delhi hub (shown in Live feeds)
_wcache = {}  # (lat, lon) -> (time, data) for every other city


def weather(lat=28.5562, lon=77.1, city="Delhi"):
    """Live current weather for a city (cached 10 min per city). None if no key/network or demo mode."""
    if not weather_on():
        return None
    k = (round(lat, 2), round(lon, 2))
    hit = _wcache.get(k)
    if hit and time.time() - hit[0] < 600:
        return hit[1]
    url = ("https://api.openweathermap.org/data/2.5/weather?lat=%s&lon=%s&units=metric&appid=%s" %
           (lat, lon, urllib.parse.quote(config.OPENWEATHER_API_KEY)))
    try:
        with urllib.request.urlopen(url, timeout=8, context=_CTX) as r:
            d = json.loads(r.read().decode("utf-8"))
        out = {"city": city, "temp": round(d["main"]["temp"]), "feels": round(d["main"]["feels_like"]),
               "humidity": d["main"]["humidity"], "wind_kmh": round(d["wind"]["speed"] * 3.6),
               "gust_kmh": round(d["wind"].get("gust", d["wind"]["speed"]) * 3.6),
               "visibility_km": round(d.get("visibility", 10000) / 1000, 1),
               "desc": d["weather"][0]["description"].capitalize(), "icon": d["weather"][0]["icon"],
               "source": "OpenWeatherMap (live)"}
        _wcache[k] = (time.time(), out)
        if city == "Delhi":
            _weather.update(t=time.time(), data=out)
        STATUS.update(weather="live", weather_error=None)
        return out
    except urllib.error.HTTPError as e:
        STATUS.update(weather="error", weather_error="HTTP %s (new keys can take up to 2 hours to activate)" % e.code)
    except Exception as e:
        STATUS.update(weather="error", weather_error=str(e)[:160])
    return None


def check_async():
    """Warm-up on server start so the console shows live/offline status immediately."""
    def run():
        weather()
        if gemini_on():
            gemini('Reply with JSON {"ok": true}', want_json=True, timeout=15)
    threading.Thread(target=run, daemon=True).start()


def b64_ok(s):
    try:
        base64.b64decode(s[:100] + "=" * (-len(s[:100]) % 4))
        return True
    except Exception:
        return False

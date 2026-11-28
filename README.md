# ResiliRoute — AI Disruption Recovery & Asset Response Orchestrator

**Team Genesis** — Syamsundar Nakkina, Teja Swaroopa Nandigam, Vishnu Koyyana
Hexaware Mavericks Gen AI Designathon

Five AI agents detect a disruption, simulate the cascade, propose recovery plans with trade-offs and
confidence scores, wait for a human controller to approve, then notify every traveller in their language.

---

## Run it (5 minutes)

1. **Install Python 3.10 or newer** from https://www.python.org/downloads/
   On Windows, tick **"Add python.exe to PATH"** on the first installer screen.
2. **Open this folder in VS Code** (File → Open Folder).
3. **Add your free keys** (optional, the app also runs without them):
   - Copy `.env.example` to a new file named `.env`.
   - Gemini key: https://aistudio.google.com/apikey → "Create API key".
   - OpenWeatherMap key: https://home.openweathermap.org/users/sign_up → "API keys" tab.
     New weather keys can take up to 2 hours to start working.
   - Paste both into `.env`.
4. **Start it**: in the VS Code terminal (Terminal → New Terminal) run
   - Windows: `py run.py`
   - Mac: `python3 run.py`

   Or double-click `start-windows.bat` / `start-mac.command`.
5. Your browser opens at http://localhost:8000. Press `Ctrl+C` in the terminal to stop.

No `pip install` and no `npm install` are needed. Everything uses Python's standard library.

| Page | URL | Who it's for |
|---|---|---|
| Landing page (scroll story) | http://localhost:8000 | Judges, first impression |
| Control room | http://localhost:8000/console | Operations controller |
| Traveller app | http://localhost:8000/traveller | Travellers (try it on a phone) |
| Voice kiosk | http://localhost:8000/kiosk | Terminal help point (use Chrome) |

The status pills in the control room's top bar show whether Gemini and the weather feed are live.
Without keys, the agents use a built-in explainer and templates, so the demo never breaks.

To open the traveller app on a phone, connect the phone to the same Wi-Fi and visit
`http://<your-laptop-IP>:8000/traveller`. Windows may ask to allow Python through the firewall.

---

## How it works

```
Feeds (weather nowcast, OpenWeatherMap, flight/train status, asset-health IoT)
   │
   ▼
Sentinel ──► Supervisor ──► Fixer (triage, work order, k-NN repair window)
                 │
                 ▼
             Ripple (slot-constrained schedule simulation, rotations, connections, crew duty limits)
                 │
                 ▼
             Pathfinder (3 options: Hold & Absorb / Thin & Protect / Multimodal Shift,
                         priority rebooking, confidence factors, Gemini explanation)
                 │
                 ▼
         Controller approval (override actions, reason, hold-to-approve, audit trail)
                 │
                 ▼
             Herald (multilingual notifications, Gemini personalisation, self-service, voice kiosk)
                 ▲
   New events (storm clears, repair slips, seats sell out) ─► automatic re-planning
```

* **The solver decides, the LLM explains.** Feasibility (runway slots, seats, 60-minute connections, rail transfers,
  crew duty limits) is computed deterministically. Gemini writes the trade-off explanation, work-order diagnosis,
  personalised messages, kiosk replies and vision estimates.
* **Nothing is pre-scripted.** Free-text reports and what-if questions are parsed (Gemini, with a rule-based
  fallback), checked against the real network, then solved. Unknown airports, routes or flights are rejected,
  so the LLM can't invent anything.
* **Confidence is explainable.** Each score starts at 93% and subtracts named uncertainties (storm timing, repair
  window spread, seat tightness, unresolved crew breaches).

### Folder map

```
run.py                 start here
backend/data.py        mock network: 80 flights, 20 trains, ~20k bookings, 105 crews, 6 assets
backend/sim.py         schedule simulation, impact, rebooking, options, confidence
backend/agents.py      Supervisor + Sentinel, Ripple, Pathfinder, Fixer, Herald, Vision
backend/nlp_ops.py     free-text disruption + what-if parser (Gemini, validated, rule fallback)
backend/llm.py         Gemini + OpenWeatherMap clients (with offline fallback)
backend/i18n.py        English / Hindi / Tamil / Telugu templates
backend/server.py      HTTP API + live Server-Sent Events stream
frontend/              landing, control room, traveller app, voice kiosk (no build step)
```

### Settings (`.env`)

| Name | Default | Meaning |
|---|---|---|
| `GEMINI_API_KEY` | empty | Google AI Studio key |
| `GEMINI_MODEL` | `gemini-3.8-flash` | If a model is retired, the app finds the newest available Flash model automatically |
| `OPENWEATHER_API_KEY` | empty | Live Delhi weather |
| `PORT` | `8000` | Change if 8000 is busy |
| `DEMO_SPEED` | `1.0` | `2` makes agent narration twice as fast |

All flights, trains, travellers and crews are simulated. Airline and train names are fictional.

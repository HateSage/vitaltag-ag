# VitalTag-AG

Livestock health monitoring from wearable telemetry, with graded alerts and
SMS alert text generation for Nigerian herds.

Independent prototype; not affiliated with any company of a similar name.

## What it does

- **Simulated telemetry generator** — seeded, reproducible hourly readings
  per animal: body temperature, activity steps, rumination minutes and
  heart rate, with a day/night rhythm. Cattle, goats and sheep are
  supported, each with its own normal ranges (for example cattle
  38.0–39.3°C, fever from 39.8°C).
- **Health rules + anomaly detection** — every reading is scored against
  absolute species thresholds (fever, critical temperature, high heart
  rate, collapsed activity, low rumination) and against the animal's own
  rolling 24-hour baseline, so a temperature several sigma above that
  animal's normal counts even before it crosses a hard threshold. Only
  healthy readings feed the baseline, so illness does not poison it.
- **Alert levels** — watch, warning and critical, each with the concrete
  reasons that produced the score.
- **Herd outbreak detection** — if more than a configurable share of the
  herd (default 15%) is febrile inside any sliding 12-hour window, an
  outbreak warning names the affected animals.
- **SMS alert texts** — one GSM-style message per alert, hard-capped at
  160 characters, in English and in a Pidgin variant. Text generation
  only; nothing is sent.

## Run it

```bash
python3 app.py
python3 -m unittest discover tests -v
```

Python 3 standard library only. No installs, no API keys, fully offline.

The demo follows 12 cattle over 48 hours (576 hourly readings). Two
animals develop a fever pattern — temperature climbing, activity and
rumination falling, heart rate rising — and the run prints the first and
worst alert per affected animal, the herd outbreak check, the English and
Pidgin SMS texts for the worst alerts, and a herd summary.

## Scope and limitations

- Telemetry is **simulated**. There is no collar, tag, gateway or sensor
  integration; the generator exists so the detection logic can be
  exercised and tested offline.
- Detection is **rules-based** (species thresholds plus baseline
  deviation). It is an early-warning aid, **not a veterinary diagnosis**,
  and the thresholds are typical published ranges, not a substitute for a
  vet's judgement on a specific herd.
- SMS output is **generated text only** — no messages are sent, and no
  telecom provider is integrated.
- Fever patterns in the simulation ramp over about 10 hours; real illness
  can present differently, and conditions that do not move temperature,
  activity, rumination or heart rate will not be caught.

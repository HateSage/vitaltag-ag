"""VitalTag-AG: livestock health monitoring from wearable telemetry.

Simulated hourly telemetry (temperature, activity, rumination, heart rate)
is scored against species rules and each animal's own rolling baseline.
Alerts are graded watch / warning / critical, a herd-level outbreak check
runs over a sliding window, and alert SMS texts (English + Pidgin, each
<=160 characters) are generated. Generation only -- nothing is sent.
Standard library only, fully offline.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from statistics import mean, pstdev


# ---------------------------------------------------------------- species
@dataclass(frozen=True)
class SpeciesProfile:
    name: str
    temp_low: float          # normal body temperature range, deg C
    temp_high: float
    fever: float             # at/above this is a fever
    critical_temp: float
    hr_low: int              # resting heart rate, bpm
    hr_high: int
    steps_per_hour: int      # typical activity
    rumination_min_per_hour: float  # typical rumination minutes/hour


SPECIES = {
    "cattle": SpeciesProfile("cattle", 38.0, 39.3, 39.8, 40.5, 48, 84, 420, 28.0),
    "goat": SpeciesProfile("goat", 38.5, 39.7, 40.2, 41.0, 70, 110, 650, 22.0),
    "sheep": SpeciesProfile("sheep", 38.3, 39.9, 40.4, 41.2, 70, 110, 600, 24.0),
}


@dataclass(frozen=True)
class Animal:
    tag_id: str
    species: str
    name: str = ""

    @property
    def profile(self) -> SpeciesProfile:
        return SPECIES[self.species]


@dataclass(frozen=True)
class Reading:
    tag_id: str
    hour: int                # hours since monitoring started
    temp_c: float
    steps: int
    rumination_min: float
    heart_rate: int


@dataclass
class Alert:
    tag_id: str
    hour: int
    level: str               # watch | warning | critical
    score: float             # deviation score, higher = worse
    reasons: list[str] = field(default_factory=list)

    def __str__(self) -> str:
        return (f"[h{self.hour:02d}] {self.tag_id} {self.level.upper()} "
                f"(score {self.score:.1f}): {'; '.join(self.reasons)}")


# ------------------------------------------------------------- simulation
def simulate(animals: list[Animal], hours: int = 48, seed: int = 7,
             fever_plan: dict[str, int] | None = None) -> list[Reading]:
    """Seeded hourly telemetry. fever_plan maps tag_id -> hour fever starts;
    from then temperature climbs, activity/rumination fall, heart rate rises.
    """
    rng = random.Random(seed)
    fever_plan = fever_plan or {}
    readings: list[Reading] = []
    for animal in animals:
        p = animal.profile
        base_temp = rng.uniform(p.temp_low + 0.2, p.temp_high - 0.2)
        base_steps = rng.uniform(0.8, 1.2) * p.steps_per_hour
        base_rum = rng.uniform(0.85, 1.15) * p.rumination_min_per_hour
        base_hr = rng.uniform(p.hr_low + 8, p.hr_high - 8)
        for hour in range(hours):
            # Diurnal rhythm: animals move less and ruminate more at night.
            night = hour % 24 < 6 or hour % 24 >= 20
            temp = base_temp + rng.gauss(0, 0.12) + (0.15 if not night else 0.0)
            steps = base_steps * (0.25 if night else 1.0) * rng.uniform(0.7, 1.3)
            rum = base_rum * (1.25 if night else 0.85) * rng.uniform(0.8, 1.2)
            hr = base_hr + rng.gauss(0, 4) + (6 if not night else 0)
            start = fever_plan.get(animal.tag_id)
            if start is not None and hour >= start:
                progress = min(1.0, (hour - start + 1) / 10.0)  # ~10h ramp
                temp += 1.7 * progress
                steps *= (1 - 0.65 * progress)
                rum *= (1 - 0.60 * progress)
                hr += 28 * progress
            readings.append(Reading(
                tag_id=animal.tag_id, hour=hour,
                temp_c=round(temp, 2), steps=max(0, int(steps)),
                rumination_min=round(min(60.0, max(0.0, rum)), 1),
                heart_rate=max(20, int(round(hr))),
            ))
    return readings


# --------------------------------------------------------------- detection
class Baseline:
    """Rolling baseline of an animal's own recent healthy readings."""

    def __init__(self, window: int = 24):
        self.window = window
        self.history: list[Reading] = []

    def add(self, reading: Reading) -> None:
        self.history.append(reading)
        self.history = self.history[-self.window:]

    # Floors stop a very steady animal's tiny sigma turning normal wobble
    # (e.g. +0.4C on a warm afternoon) into a multi-sigma "anomaly".
    SD_FLOORS = {"temp_c": 0.20, "steps": 60.0, "rumination_min": 4.0,
                 "heart_rate": 5.0}

    def _stats(self, attr: str) -> tuple[float, float] | None:
        if len(self.history) < 6:
            return None
        values = [getattr(r, attr) for r in self.history]
        return mean(values), max(pstdev(values), self.SD_FLOORS.get(attr, 1e-6))

    def zscore(self, attr: str, value: float) -> float | None:
        stats = self._stats(attr)
        if stats is None:
            return None
        mu, sd = stats
        return (value - mu) / sd


def evaluate(reading: Reading, animal: Animal,
             baseline: Baseline | None = None) -> Alert | None:
    """Score one reading: absolute species rules + deviation from baseline."""
    p = animal.profile
    score, reasons = 0.0, []

    if reading.temp_c >= p.critical_temp:
        score += 5; reasons.append(f"temp {reading.temp_c:.1f}C critical (>={p.critical_temp})")
    elif reading.temp_c >= p.fever:
        score += 3; reasons.append(f"fever {reading.temp_c:.1f}C (>={p.fever})")
    elif reading.temp_c > p.temp_high:
        score += 1.5; reasons.append(f"temp {reading.temp_c:.1f}C above normal {p.temp_high}")
    elif reading.temp_c < p.temp_low - 0.5:
        score += 2; reasons.append(f"temp {reading.temp_c:.1f}C abnormally low")

    if reading.heart_rate > p.hr_high + 15:
        score += 2; reasons.append(f"heart rate {reading.heart_rate}bpm high")
    elif reading.heart_rate > p.hr_high:
        score += 1; reasons.append(f"heart rate {reading.heart_rate}bpm above normal")

    # Activity/rumination only count in daytime; night readings are quiet.
    daytime = 6 <= reading.hour % 24 < 20
    if daytime:
        if reading.steps < 0.35 * p.steps_per_hour:
            score += 2; reasons.append(f"activity collapsed ({reading.steps} steps/h)")
        elif reading.steps < 0.55 * p.steps_per_hour:
            score += 1; reasons.append(f"low activity ({reading.steps} steps/h)")
        if reading.rumination_min < 0.4 * p.rumination_min_per_hour:
            score += 2; reasons.append(f"rumination low ({reading.rumination_min:.0f} min/h)")
        elif reading.rumination_min < 0.65 * p.rumination_min_per_hour:
            score += 1; reasons.append(f"rumination dropping ({reading.rumination_min:.0f} min/h)")

    if baseline is not None:
        z_temp = baseline.zscore("temp_c", reading.temp_c)
        if z_temp is not None and z_temp >= 3 and reading.temp_c > p.temp_high:
            score += 1.5
            reasons.append(f"temp {z_temp:.1f} sigma above own baseline")

    if score < 2:
        return None
    level = "critical" if score >= 7 else "warning" if score >= 4 else "watch"
    return Alert(reading.tag_id, reading.hour, level, round(score, 1), reasons)


def monitor(animals: list[Animal], readings: list[Reading]) -> list[Alert]:
    """Run detection over all readings in time order, per-animal baselines.
    Only non-alert readings feed the baseline, so illness does not poison it.
    """
    by_tag = {a.tag_id: a for a in animals}
    baselines = {a.tag_id: Baseline() for a in animals}
    alerts: list[Alert] = []
    for reading in sorted(readings, key=lambda r: (r.hour, r.tag_id)):
        animal = by_tag[reading.tag_id]
        alert = evaluate(reading, animal, baselines[reading.tag_id])
        if alert is None:
            baselines[reading.tag_id].add(reading)
        else:
            alerts.append(alert)
    return alerts


def outbreak_check(animals: list[Animal], readings: list[Reading],
                   window_hours: int = 12, threshold_pct: float = 15.0) -> dict | None:
    """Flag an outbreak if >threshold_pct of the herd is febrile in any
    sliding window. Returns the worst window found, or None."""
    by_tag = {a.tag_id: a for a in animals}
    if not animals or not readings:
        return None
    max_hour = max(r.hour for r in readings)
    worst: dict | None = None
    for start in range(0, max_hour + 1):
        febrile = {r.tag_id for r in readings
                   if start <= r.hour < start + window_hours
                   and r.temp_c >= by_tag[r.tag_id].profile.fever}
        pct = 100.0 * len(febrile) / len(animals)
        if worst is None or pct > worst["pct"]:
            worst = {"start_hour": start, "window_hours": window_hours,
                     "febrile": sorted(febrile), "pct": round(pct, 1),
                     "outbreak": pct > threshold_pct}
    return worst if worst and worst["outbreak"] else None


# --------------------------------------------------------------------- SMS
def sms_text(alert: Alert, animal: Animal, reading: Reading,
             lang: str = "en", farm: str = "VitalTag-AG") -> str:
    """One GSM-style SMS, hard-capped at 160 characters. Text only."""
    who = f"{animal.tag_id}" + (f" ({animal.name})" if animal.name else "")
    if lang == "pidgin":
        text = (f"{farm} ALERT: {who} {animal.species} body don hot "
                f"{reading.temp_c:.1f}C, heart {reading.heart_rate}bpm, "
                f"e no dey chop/chew well. Level: {alert.level}. "
                f"Abeg check am now, separate am if e bad.")
    else:
        text = (f"{farm} ALERT: {who} {animal.species} temp {reading.temp_c:.1f}C, "
                f"heart {reading.heart_rate}bpm, activity {reading.steps}/h, "
                f"rumination {reading.rumination_min:.0f}min/h. "
                f"Level: {alert.level}. Please inspect and isolate if needed.")
    return text[:160]


def herd_summary(animals: list[Animal], readings: list[Reading],
                 alerts: list[Alert]) -> dict:
    febrile = {r.tag_id for r in readings
               if r.temp_c >= {a.tag_id: a for a in animals}[r.tag_id].profile.fever}
    by_level = {lvl: sum(1 for a in alerts if a.level == lvl)
                for lvl in ("watch", "warning", "critical")}
    return {
        "animals": len(animals),
        "readings": len(readings),
        "hours": (max(r.hour for r in readings) + 1) if readings else 0,
        "alerts_by_level": by_level,
        "animals_ever_febrile": sorted(febrile),
        "animals_ever_alerted": sorted({a.tag_id for a in alerts}),
        "mean_temp_c": round(mean(r.temp_c for r in readings), 2) if readings else None,
    }


# -------------------------------------------------------------------- demo
def demo() -> None:
    names = ["Bala", "Zainab", "Kano", "Sokoto", "Amina", "Toro",
             "Ladi", "Bello", "Ngozi", "Haruna", "Fatima", "Jibril"]
    herd = [Animal(f"NG-C{i+1:03d}", "cattle", name) for i, name in enumerate(names)]
    # Bala sickens from hour 20, Haruna from hour 30; the other 10 stay well.
    readings = simulate(herd, hours=48, seed=7,
                        fever_plan={"NG-C001": 20, "NG-C010": 30})
    alerts = monitor(herd, readings)
    by_tag = {a.tag_id: a for a in herd}
    reading_at = {(r.tag_id, r.hour): r for r in readings}

    print("VitalTag-AG demo: 12 cattle, 48 hours of wearable telemetry")
    print(f"Readings processed: {len(readings)} "
          f"({len(herd)} animals x 48 hourly readings)\n")

    first: dict[str, Alert] = {}
    worst: dict[str, Alert] = {}
    for alert in alerts:
        first.setdefault(alert.tag_id, alert)
        if alert.tag_id not in worst or alert.score > worst[alert.tag_id].score:
            worst[alert.tag_id] = alert
    print("First alert per affected animal:")
    for tag in sorted(first):
        print(" ", first[tag])
    print("\nWorst alert per affected animal:")
    for tag in sorted(worst):
        print(" ", worst[tag])

    outbreak = outbreak_check(herd, readings, window_hours=12, threshold_pct=15.0)
    print()
    if outbreak:
        print(f"OUTBREAK WARNING: {len(outbreak['febrile'])}/{len(herd)} animals "
              f"({outbreak['pct']}%) febrile in the {outbreak['window_hours']}h window "
              f"starting hour {outbreak['start_hour']}: {', '.join(outbreak['febrile'])}")
    else:
        print("No herd outbreak: febrile share stayed at/below 15% in every 12h window.")

    print("\nSMS texts generated for the worst alert of each sick animal (not sent):")
    for tag in sorted(worst):
        alert = worst[tag]
        reading = reading_at[(tag, alert.hour)]
        for lang in ("en", "pidgin"):
            text = sms_text(alert, by_tag[tag], reading, lang=lang)
            print(f"  [{lang}] ({len(text)} chars) {text}")

    summary = herd_summary(herd, readings, alerts)
    print("\nHerd summary:")
    for key, value in summary.items():
        print(f"  {key}: {value}")
    healthy = len(herd) - len(summary["animals_ever_alerted"])
    print(f"\nHeadline: {len(summary['animals_ever_febrile'])} of 12 cattle turned "
          f"febrile, {summary['alerts_by_level']['critical']} critical alerts raised, "
          f"{healthy} animals never alerted in 48h.")


if __name__ == "__main__":
    demo()

"""Stochastic demand process for the fixed teaching city (standard library only).

Use incident_generator.py to create CSVs or release incidents to a simulator.
The generation rules are not permitted as an oracle for future incidents.
"""

HORIZON = 12 * 3600


TEMPLATES = [
    (("First aid",), 15, (360, 900), 0),
    (("Medical emergency",), 14, (600, 1200), 3),
    (("Life support",), 5, (900, 1500), 3),
    (("Medical emergency", "CPR"), 6, (720, 1320), 0),
    (("Medical emergency", "Rescue"), 4, (900, 1500), 4),
    (("Rescue",), 9, (600, 1200), 4),
    (("Fire suppression",), 7, (900, 1800), 4),
    (("Rescue", "Evacuation"), 7, (900, 1500), 5),
    (("Pumping operations", "Rescue"), 6, (1200, 2100), 5),
    (("Fire suppression", "Rescue"), 4, (900, 1800), 4),
    (("Traffic control",), 8, (420, 960), 1),
    (("Security",), 7, (600, 1200), 2),
    (("Law enforcement",), 5, (600, 1200), 2),
    (("Traffic control", "Evacuation"), 6, (720, 1320), 1),
    (("Security", "First aid"), 3, (540, 1080), 2),
]


def on_duty(responder_id, time, shifts):
    return any(start <= time < end for rid, start, end in shifts if rid == responder_id)


def make_phases(rng):
    """Two-hour demand districts; surge/recovery durations vary within each block."""
    phases = []
    for block in range(6):
        start = block * 7200
        normal_end = start + rng.randint(48, 68) * 60
        surge_end = normal_end + rng.randint(22, 34) * 60
        for kind, left, right, load in [
            ("normal", start, normal_end, rng.uniform(.60, .76)),
            ("surge", normal_end, surge_end, rng.uniform(1.04, 1.22)),
            ("recovery", surge_end, start + 7200, rng.uniform(.26, .40)),
        ]:
            phases.append(dict(start=left, end=right, kind=kind, target_load=load,
                               hotspot=block, demand_block=block))
    return phases


def make_incidents(rng, districts, responders, shifts, demand_scale):
    phases = make_phases(rng)
    incidents, time = [], 0.0
    # The same clock patterns recur, with noisy district choice and boundary jitter.
    district_orders = [[0, 3, 1, 4, 2, 5], [4, 5, 3, 0, 1, 2], [1, 2, 5, 4, 3, 0]]
    boundary_jitter = rng.randint(-600, 600)
    templates = list(TEMPLATES) + [(("First aid", "Rescue"), 5, (1200, 2100), 1)]
    while time < HORIZON:
        phase = next(p for p in phases if p['start'] <= time < p['end'])
        active = sum(on_duty(r[0], time, shifts) for r in responders)
        next_shift = min([e for _, _, e in shifts if e > time] +
                         [s for _, s, _ in shifts if s > time] + [HORIZON])
        boundary = min(phase['end'], next_shift)
        candidate = time + rng.expovariate(demand_scale * phase['target_load'] * active / 1500)
        if candidate >= boundary:
            time = float(boundary)
            continue
        time = candidate
        timestamp = int(time)
        available = [t for t in templates if any(set(t[0]) <= set(r[3].split(';'))
                     and on_duty(r[0], timestamp, shifts) for r in responders)]
        block = min(5, max(0, int((timestamp - boundary_jitter) // 7200)))
        favored = block % 3
        weights=[]
        for requirement, weight, _, _ in available:
            family = 0 if any(k in requirement for k in ('Medical emergency','CPR','Life support')) else (
                     1 if any(k in requirement for k in ('Rescue','Fire suppression','Pumping operations')) else 2)
            multiplier = 4.5 if family == favored else .75
            if requirement == ('First aid',):
                multiplier = 1.5
            weights.append(weight * multiplier)
        required, _, duration, preferred = rng.choices(available, weights=weights)[0]
        family = 0 if any(s in required for s in ('Medical emergency','First aid','CPR','Life support')) else (
                 1 if any(s in required for s in ('Rescue','Fire suppression','Pumping operations')) else 2)
        block = min(5, max(0, int((timestamp - boundary_jitter) // 7200)))
        district = district_orders[family][block] if rng.random() < .82 else rng.randrange(6)
        priority = rng.choices(['Critical','High','Medium','Low'], weights=([22,35,30,13] if len(required)>1 else [8,25,45,22]))[0]
        slack = {'Critical': (240,600), 'High': (480,1050), 'Medium': (900,1800), 'Low': (1500,2700)}[priority]
        incidents.append(('', rng.choice(districts[district]), priority,
                          timestamp + rng.randint(*slack), ';'.join(required), timestamp, rng.randint(*duration)))
    # Scarce-skill opportunities: routine work can compete with a later clinical
    # rescue. The higher-risk clock windows are imperfect, not an exact warning.
    for k in range(8):
        timestamp = int(600 + k * 5400 + rng.randint(-180, 180))
        if timestamp >= HORIZON - 1500:
            continue
        rare = [r for r in responders if {'Medical emergency','Rescue'} <= set(r[3].split(';'))
                and on_duty(r[0], timestamp, shifts)]
        if not rare:
            continue
        chosen = rng.choice(rare)
        # Station neighborhood, chosen before simulation and independent of policy.
        district = 1 if chosen[0] == 'R5' else 5
        location = rng.choice(districts[district])
        incidents.append(('', location, 'Medium', timestamp + rng.randint(540,840),
                          'First aid;Rescue', timestamp, rng.randint(1500,2400)))
        high_risk = (k % 2 == 0)
        if rng.random() < (.82 if high_risk else .20):
            release = timestamp + rng.randint(420,780)
            if any(on_duty(r[0], release, shifts) for r in rare):
                incidents.append(('', rng.choice(districts[district]), 'Critical',
                                  release + rng.randint(300,540), 'Medical emergency;Rescue',
                                  release, rng.randint(900,1500)))
    incidents.sort(key=lambda i: i[5])
    incidents = [(f'I{i+1}', *row[1:]) for i,row in enumerate(incidents)]
    return incidents, phases

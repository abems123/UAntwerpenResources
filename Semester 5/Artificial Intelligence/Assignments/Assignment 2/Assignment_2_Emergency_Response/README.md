# Assignment 2 · Emergency response

Start with the assignment brief for the requirements, report, oral defence and grading. Bring your Assignment 1 implementation. This pack supplies a fixed city, a responder shift roster and a generator for 12-hour incident days.

First adapt and test your existing model for multi-skill incidents, shifts and incident releases. This gives you the baseline. Then choose **one** course-based learning component that affects a decision in your simulator. For example, an RL policy could choose where an idle responder waits. A DL model could predict demand by district from recently released calls, and the planner could use that prediction to choose a waiting location. You can choose another decision or prediction and explain how it affects the system.

## Generate a first day

Extract the whole ZIP. Open a terminal in the folder containing this README. The generator uses Python 3.10 or later and the standard library. Generate a scenario for your Assignment 1 loader with the following command.

```sh
python incident_generator.py --seed 42 --output Quickstart/Scenario1
```

Each scenario contains a copy of the seven files in `city/` and a new `incidents.csv`. Use a new output directory for another run. Add `--overwrite` only when you intend to replace previously generated files.

## Read the scenario

| Supplied file | What it contains |
| --- | --- |
| `city/city_graph.json` | City nodes and road network |
| `city/responders.csv` | Responder capabilities, starting locations and initial availability |
| `city/shifts.csv` | Public on-duty intervals for each responder |
| `city/road_reports.csv` | Reports of road conditions |
| `city/observed_traffic.csv` | Traffic observations |
| `city/road_probabilities.json` | Road probability tables |
| `city/traffic_probabilities.json` | Traffic probability tables |
| `incident_generator.py` | Command-line generator and simulation release interface |
| `demand_process.py` | Demand-generation code used by the generator |

The generated incident columns are `incident_id,location,priority,deadline,required_capability,timestamp,time_required`. Times are in seconds from the start of the day. The deadline is the latest arrival time. The work duration is `time_required` seconds after arrival.

Split `required_capability` and responder `capabilities` on semicolons. Resolve an incident only when all required skills are on scene. Check duty and availability separately. A shift includes `shift_start` and ends just before `shift_end`. A responder may have several intervals.

## Generate training, validation and evaluation days

The example from the brief generates 96 training days and 24 validation days. You may justify a different number.

```sh
python incident_generator.py --seed 42 --training 96 --validation 24 --output Scenarios
```

This creates `Scenarios/Scenario1` through `Scenarios/Scenario120` plus `Scenarios/splits.csv`, which maps each folder to its split. City and road inputs stay fixed while incidents vary. The same seed, split, zero-based day index and demand scale reproduce a day. The default scale is 1.0. For a lighter debugging run, try `--demand-scale 0.7`.

Keep whole days together. Fit the learning component and any preprocessing on training days. Use validation days to select settings. For a frozen evaluation, generate held-out days in a separate directory, for example:

```sh
python incident_generator.py --seed 73 --evaluation 8 --output Evaluation
```

Run the baseline and the frozen model on the same evaluation days with the same workload, shifts and simulation rules. Save the chosen model weights or tables, configuration and any preprocessing. Record the seeds and commands needed to reproduce generation, training and evaluation. You can regenerate the scenario folders locally.

## Release incidents into the simulator

Create one generator per simulated day. The example releases incidents once per simulated minute. You can choose a timing resolution appropriate to your model.

```python
from incident_generator import IncidentGenerator

generator = IncidentGenerator(seed=42, split="training", day=0)
for t in range(0, 43201, 60):
    for incident in generator.release_until(t):
        print(incident)  # Add the newly released incident to your simulator here.
    # Run the planner for this time step.
```

`release_until(t)` returns each incident once, on the first call at or after its timestamp. Supply finite, nonnegative, nondecreasing times. When replaying a CSV, apply the same release rule.

For either learning option, build decision-time inputs from public information and incidents released so far. A historical training day can supply a later outcome as a prediction target. At the prediction time, the inputs must still be available to the planner. Keep seeds, scenario identifiers, hidden generator state and future incident rows out of model inputs.

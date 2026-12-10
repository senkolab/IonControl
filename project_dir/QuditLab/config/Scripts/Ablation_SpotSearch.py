#Ablation_SpotSearch.py created 2026-11-24
# Searches for one new ablation target spot near a start point and stops at the first good one.
# Each point: move the beam (Functions_AblationMotorControl.open_motors, which refuses anything outside the
# 2026-09-22 target outline), then fire a ~5 s, ~10 Hz burst of ablation pulses. One background is taken at the first point.
# A spot is a candidate when its mean peak is at least THRESHOLD_COUNTS above background (counts per 100 ms gate,
# the live-trace quantity). The beam is left parked on the candidate. Every measured point is appended to RECORD_FILE
# and skipped on later runs unless RETRY_ATTEMPTED = True.
# Needs: the two saved scans below, made in the GUI on Ablation_Fluorescence.ppp (experiments = 1, about 50 DummyVar
# points, WindowStartTime + DetectTime + PulseTime = 100 ms, shutters with every laser off except 554 nm; the
# background scan is the same with AblationPulse masked off); the Kinesis GUI closed for the two ablation controllers.
# Pulse energy is the operator's job: set it on the K10CR1 before starting (about 110 uJ, mean not above 120 uJ) and
# watch it live on the PM400 during the search. The script does not read or limit it.
# If stopped by hand: script calls do nothing after Stop, so set TrapRFEnable back to its old value (printed at the
# start), and check the ablation laser is no longer firing. The motors stay where they are; their position is in Kinesis.
import os
import sys
import time

import numpy as np

sys.path.append(r"C:\Users\ions\Documents\IonControl\project_dir\QuditLab\config\Scripts")
from Functions_Trap import SetGlobalLaserFreqs
from Functions_AblationMotorControl import open_motors, list_devices, inside_target, target_radius_fraction

script_functions = (getGlobal, setGlobal, setScan, startScan, stopScan, getAllData)

DRY_RUN = False  # check names and print the candidate list; no motion, no pulses, no globals changed

# Search area, in servo mm as read off Kinesis
# Left unset on purpose: the script refuses to run until they are filled in.
START_X_MM, START_Y_MM = 7.07 + 0.005, 6.04813
WIDTH_X_MM, WIDTH_Y_MM = 0.01, 0.00  # full width of the search box, centered on the start point
STEP_X_MM, STEP_Y_MM = 0.0001, 0.001  # manual searches have used 0.01 to 0.04 mm
SKIP_RADIUS_MM = 0.0001  # skip points within this distance of a recorded attempt
RETRY_ATTEMPTED = True  # True retries recorded points (motor hysteresis: same coordinates, maybe a different spot)

# Criterion
THRESHOLD_COUNTS = 20.0  # mean counts per 100 ms gate above background

# Names of the two saved scans (create them in the GUI, or change these to match)
MEASURE_SCAN = "AblationSpotSearch_Measure"
BACKGROUND_SCAN = "AblationSpotSearch_Background"
COUNTS_EVAL = "PMT Count"
X_SERIAL, Y_SERIAL = "27255859", "27255860"  # KDC101 controllers for the X and Y ablation mirror actuators
TRAP_RF_GLOBAL = "TrapRFEnable"
RECORD_FILE = r"Z:\Lab Data\Ablation Spot Search\attempted_spots.csv"
RECORD_HEADER = ("time,x_requested_mm,y_requested_mm,x_mm,y_mm,"
                 "bg_mean_counts,bg_std_counts,peak_mean_counts,above_bg_counts,n_pulses,verdict")


class StopSearch(Exception):
    pass


# Function read_record: (x, y) read-back coordinates of every fully measured point in the record file
def read_record():
    if not os.path.exists(RECORD_FILE):
        return []
    points = []
    with open(RECORD_FILE) as f:
        for line in f.readlines()[1:]:
            cols = line.strip().split(",")
            if len(cols) >= 11:
                points.append((float(cols[3]), float(cols[4])))
    return points


# Function append_record: add one row, creating the folder and header on first use; never overwrites
def append_record(row):
    os.makedirs(os.path.dirname(RECORD_FILE), exist_ok=True)
    new = not os.path.exists(RECORD_FILE)
    with open(RECORD_FILE, "a") as f:
        if new:
            f.write(RECORD_HEADER + "\n")
        f.write(",".join(str(v) for v in row) + "\n")


# Function candidate_points: grid inside the search box and the target outline, nearest to the start first
def candidate_points(attempted):
    nx, ny = int(round(WIDTH_X_MM / 2 / STEP_X_MM)), int(round(WIDTH_Y_MM / 2 / STEP_Y_MM))
    points, skipped = [], []
    for i in range(-nx, nx + 1):
        for j in range(-ny, ny + 1):
            x, y = round(START_X_MM + i * STEP_X_MM, 5), round(START_Y_MM + j * STEP_Y_MM, 5)
            if not inside_target(x, y):
                continue
            near = any(np.hypot(x - ax, y - ay) <= SKIP_RADIUS_MM for ax, ay in attempted)
            if near and not RETRY_ATTEMPTED:
                skipped.append((x, y))
            else:
                points.append((x, y))
    #points.sort(key=lambda p: np.hypot(p[0] - START_X_MM, p[1] - START_Y_MM))
    return points, skipped


# Function counts_per_gate: run a saved scan to completion; per-gate PMT counts as an array
def counts_per_gate(scan):
    setScan(scan)
    startScan(globalOverrides=list(), wait=True)
    data = getAllData()  # None after the Stop button
    stopScan()
    if scriptIsStopped():
        raise StopSearch("Stop pressed")
    counts = np.atleast_1d(np.array(data[COUNTS_EVAL][1], dtype=float))
    if not np.all(np.isfinite(counts)):  # Eval3 gives NaN when the scan's counter recorded nothing
        raise StopSearch(f"{scan} gave NaN counts; check DetectCounters and the evaluation in the saved scan")
    return counts


settings = (START_X_MM, START_Y_MM, WIDTH_X_MM, WIDTH_Y_MM, STEP_X_MM, STEP_Y_MM, SKIP_RADIUS_MM)
if any(v is None for v in settings):
    raise ValueError("Set the search area (START_*, WIDTH_*, STEP_*, SKIP_RADIUS_MM) at the top of the script")
attempted = read_record()
points, skipped = candidate_points(attempted)
print(f"{len(points)} points to try, {len(skipped)} skipped as already attempted, record {RECORD_FILE}")
for x, y in points:
    print(f"  ({x:0.5f}, {y:0.5f}) mm, outline fraction {target_radius_fraction(x, y):0.3f}")

found = list_devices()
missing = [s for s in (X_SERIAL, Y_SERIAL) if s not in found]
if missing:
    raise RuntimeError(f"Kinesis does not list controller(s) {missing}; close the Kinesis GUI for them and retry")
for name in (MEASURE_SCAN, BACKGROUND_SCAN):
    setScan(name)  # raises if the saved scan does not exist
rf_was_on = getGlobal(TRAP_RF_GLOBAL) == 1
print(f"{TRAP_RF_GLOBAL} before the search: {rf_was_on}")

if DRY_RUN:
    print("DRY_RUN: nothing moved or fired.")
else:
    candidate = None
    try:
        with open_motors(x_serial=X_SERIAL, y_serial=Y_SERIAL) as move:  # connect once, disconnect when the search ends
            for n, (x, y) in enumerate(points):
                if scriptIsStopped():
                    break
                x_mm, y_mm = move(x, y)  # refuses outside the outline
                if n == 0:  # motors checked by the first move, so RF and lasers change only after it
                    setGlobal(TRAP_RF_GLOBAL, False, "")
                    SetGlobalLaserFreqs("Ba138", script_functions)  # 554 nm on the 138Ba resonance (also sets 493/650/614 for 138Ba)
                    bg = counts_per_gate(BACKGROUND_SCAN)  # one background for the whole search
                    if len(bg) < 2 or np.std(bg) == 0:
                        raise StopSearch(f"background has no spread ({len(bg)} gates, std {np.std(bg):0.3f}); check the background scan")
                counts = counts_per_gate(MEASURE_SCAN)
                if scriptIsStopped():
                    break  # a burst cut short by Stop is not judged or recorded
                above = np.mean(counts) - np.mean(bg)
                verdict = "candidate" if above >= THRESHOLD_COUNTS else "below threshold"
                append_record((time.strftime("%Y-%m-%d %H:%M:%S"), x, y, x_mm, y_mm, round(np.mean(bg), 2), round(np.std(bg), 2),
                               round(np.mean(counts), 2), round(above, 2), len(counts), verdict))
                print(f"({x_mm:0.5f}, {y_mm:0.5f}) mm: {above:0.1f} counts above background -> {verdict}")
                if verdict == "candidate":
                    candidate = (x_mm, y_mm, above)
                    break
    except StopSearch as err:
        consolePrint(f"Search stopped: {err}", error=True)
    finally:
        if (getGlobal(TRAP_RF_GLOBAL) == 1) != rf_was_on:
            setGlobal(TRAP_RF_GLOBAL, rf_was_on, "")
    if candidate:
        os.system("C:/Users/ions/Documents/Beep.bat")
        print(f"Candidate spot at ({candidate[0]:0.5f}, {candidate[1]:0.5f}) mm, {candidate[2]:0.1f} counts / 100 ms above background. Beam left there.")
    else:
        print("No candidate found.")

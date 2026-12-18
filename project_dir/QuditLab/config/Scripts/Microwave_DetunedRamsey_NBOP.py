# Microwave_FrequencyScans_NBOP.py created 2026-08-13 11:08:33.276135

# Raman_FrequencyScan_NBOP.py created 2026-07-31 11:36:52.300832

# RFSoC_FrequencyScansPiTimeCalibrations_NBOP.py created 2025-09-26 19:55:38.769639
"""This script does frequency scans (and optionally pi-time calibrations) using RFSoC."""

import time
import json
import urllib.request

HOST = "pynq"
# HOST = "129.97.41.202"
PORT = 9009
URL = f"http://{HOST}:{PORT}/upload_rows"


def upload_rows(rows, time_unit="us"):
    payload = {"rows": rows, "time_unit": time_unit}
    data = json.dumps(payload).encode()
    req = urllib.request.Request(URL, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


import sys
import datetime
import numpy as np

sys.path.append(r"C:\Users\ions\Documents\IonControl\project_dir\QuditLab\config\Scripts")
from Functions_Data import *
from Functions_Measurement import *
from Functions_RFSoC_2ptRamseyCalibration_ms0 import *
from Functions_Microwave import get_transition_frequency_MW, get_pi_time_MW
import sys

sys.path.append(r"C:\Users\ions\Documents\IonControl\project_dir\QuditLab\config\Scripts")

from DSI_12000PRO_connet import set_DSI12000PRO

script_functions = (
    getGlobal,
    setGlobal,
    setScan,
    startScan,
    stopScan,
    getAllData,
    createTrace,
    closeTrace,
    plotPoint,
    scriptIsStopped,
)

dt_string = datetime.datetime.now().strftime("%Y%m%d_%H%M")

line_trigger = True

transition = ["S", 2, 1, "S", 1, 0]  # [S, F=2 mF, S, F=1 mF]
raman_wait_gate = 0  # 1 = Raman on during the Ramsey wait (RamanAOM1, DO channel 16), 0 = off

# pulse_program = "Microwave_Calibration_NBOP_Ba137"
pulse_program = "Microwave_DetunedRamsey_NBOP_Ba137"
f_offset = float(getGlobal("f_offset"))
f_upper = float(getGlobal("f_upper"))

pitime_n2 = float(getGlobal("pitime_n2"))  # 13.48#
pitime_n1 = float(getGlobal("pitime_n1"))
pitime_0 = float(getGlobal("pitime_0"))  # 23.734#
pitime_p1 = float(getGlobal("pitime_p1"))
pitime_p2 = float(getGlobal("pitime_p2"))
ref_pitimes_list = [pitime_n2, pitime_n1, pitime_0, pitime_p1, pitime_p2]

threshold = 11
F1PumpTime = 1.5
F1PumpReps = 35
InitReps = 0
fs = 4e9

# target_freq = 2.95073618 #in MHz [2,0,2.1]
# target_freq = 8034.80359 #in MHz [2,1,1,0]
# target_freq = 8043.64346 #in MHz [2,-1,1,-1]
# target_freq = 8046.58987 #in MHz [2,-2,1,-1]
# target_freq = 8028.89995 #in MHz [2,2,1,1]

# Reference calibrations for get_transition_frequency_MW, copied from Microwave_FrequencyPiTimeCalibration.py
fl, pi_time_l = 8029.019188, 27.98  # Lower transition, mF -1 to -2
fu, pi_time_u = 8046.471323, 16.9  # Upper transition, mF +1 to +2
f0, pi_time_0 = 8037.750920, 34.475  # Clock transition, mF 0 to 0
# Measured centres in MHz. Leave a transition out to use its predicted value.
# Use the light-shifted (Raman-on) centre when raman_wait_gate = 1.
frequency_overrides_mhz = {
    ("S", 2, 0, "S", 1, 0): 8037.750457,  # previous hard-coded clock centre
    ("S", 2, 1, "S", 1, 0): 8040.655893,
    ("S", 2, 2, "S", 1, 1): 8046.467337,
}
centre_freq = frequency_overrides_mhz.get(tuple(transition))
if centre_freq is None:
    centre_freq = get_transition_frequency_MW(transition, fu=fu, fl=fl, f0=f0)
detuning = 0.000_5 # MHz

set_freq = centre_freq - detuning

# Measured pi times in us. Leave a transition out to use its predicted value.
# latency-free expected pi time
pi_time_overrides_us = {
    ("S", 2, 0, "S", 1, 0): 47.466,  # previous hard-coded clock pi time
    ("S", 2, 1, "S", 1, 0): 34.582,
    ("S", 2, 2, "S", 1, 1): 23.084,  # from Microwave_FrequencyPiTimeCalibration.py
}
MicrowavePulseTime = pi_time_overrides_us.get(tuple(transition))  # in us
if MicrowavePulseTime is None:
    MicrowavePulseTime = get_pi_time_MW(transition, pi_time_0=pi_time_0, pi_time_u=pi_time_u, pi_time_l=pi_time_l)
# Dead time at the start of every microwave pulse: the drive reaches the ion this long after the pulse starts.
# Fitted start delay of the [S,2,2,S,1,1] pulse-time scan on 2026-12-03: 4.99 +/- 0.49 us (clock 2026-12-02: 5.2 us).
# Set to 0 to program pulses without the correction.
microwave_latency_us = 0.36
pi_over_2_time = MicrowavePulseTime / 2 + microwave_latency_us  # pi times above are drive rotation times, without latency
#pi_over_2_time = 25.1 # hack
# Shelving transitions are indexed by the F=2 mF plus two (from Microwave_FrequencyPiTimeCalibration.py)
list_of_shelving = [
    [[-2, 4, -4], [-2, 3, -3], [-2, 3, -2]],
    [[-1, 4, -3], [-1, 3, 0], [-1, 3, -1]],
    [[0, 2, 0], [0, 4, -2], [0, 3, 2]],
    [[1, 4, 1], [1, 4, -1], [1, 3, 3]],
    [[2, 4, 2], [2, 4, 3], [2, 4, 4]],
]
init_state = int(transition[2])
shelving_transition = list_of_shelving[init_state + 2]
transition_name = "[" + ", ".join(str(x) for x in transition) + "]"  # e.g. [S, 2, 0, S, 1, 0]
raman_name = "Raman_on" if raman_wait_gate else "Raman_off"

start_time = 0
stop_time = start_time + 10000
time_step = 150

f_offset_index = [0, 2, 0]
f_upper_index = [0, 4, -2]

dt_string = datetime.datetime.now().strftime("%Y%m%d_%H%M")
year = datetime.datetime.now().strftime("%Y")
month = datetime.datetime.now().strftime("%m")
day = datetime.datetime.now().strftime("%d")

list_of_inits = [
    [[-1, 3, -2], [0, 4, -2], [1, 4, 0], [2, 4, 2]],
    [[-2, 3, -1], [0, 3, 0], [1, 4, 0], [2, 4, 3]],
    [[-2, 2, -1], [-1, 3, 0], [1, 3, 2], [2, 4, 2]],
    [[-2, 3, -1], [-1, 3, 0], [0, 3, 2], [2, 4, 3]],
    [[-2, 2, -1], [-1, 3, 0], [0, 3, 2], [1, 3, 3]],
]

dt_string = datetime.datetime.now().strftime("%Y%m%d_%H%M")
year = datetime.datetime.now().strftime("%Y")
month = datetime.datetime.now().strftime("%m")
day = datetime.datetime.now().strftime("%d")

init_trans = list_of_inits[init_state + 2]

init_freqs_array = list(Get_1762_EOM_Freqs_an1an2(init_trans, f_offset, f_upper))
init_times_array = list(get_pi_times(init_trans, [pitime_n2, pitime_n1, pitime_0, pitime_p1, pitime_p2]))
init_pulse_time = sum(init_times_array)

shelving_freq = list(Get_1762_EOM_Freqs_an1an2(shelving_transition, f_offset, f_upper))
ShelvingPulseTime = list(get_pi_times(shelving_transition, [pitime_n2, pitime_n1, pitime_0, pitime_p1, pitime_p2]))

output_file_freqs = (
    rf"Z:\Lab Data\Microwave_Ramsey_Raw_data\MW_detuned_ramsey_{transition_name}_{raman_name}_{dt_string}.txt"
)

set_global_value("Microwave_Frequency", np.round(set_freq, 6), "MHz", script_functions)

set_global_value("Raman_Wait_Gate", int(raman_wait_gate), "", script_functions)  # Functions_Measurement

set_global_value("LineTriggerBoolean", int(line_trigger), "", script_functions)

set_global_value("F1_PumpTime", F1PumpTime, "us", script_functions)

set_global_value("OpticalPumpTimeGlobal", 0, "us", script_functions)

set_global_value("InitialisationReps", InitReps, "", script_functions)

set_global_value("F1_PumpReps", F1PumpReps, "", script_functions)

set_global_value("Microwave_Pulse_Time", pi_over_2_time, "us", script_functions)


def Detuned_Ramsey(start_time, stop_time, time_step, threshold, pulse_program, script_functions):
    (
        getGlobal,
        setGlobal,
        setScan,
        startScan,
        stopScan,
        getAllData,
        createTrace,
        closeTrace,
        plotPoint,
        scriptIsStopped,
    ) = script_functions
    createTrace("1762 nm pi-time scan", "Scan Data", xLabel=f"Pulse Time (us)")
    Wait_time = start_time
    fluor_ave = []
    Wait_time_list = []
    flour_exp = []
    while Wait_time <= stop_time:
        if scriptIsStopped():
            break
        # The second pulse's latency is free precession, so program the wait that much shorter.
        # Waits shorter than the latency cannot be shortened and are recorded as the latency.
        programmed_wait = max(Wait_time - microwave_latency_us, 0)
        precession_time = programmed_wait + microwave_latency_us
        set_global_value("Microwave_Wait_Time", programmed_wait, "us", script_functions)
        #time.sleep(1)

        setScan(pulse_program)
        startScan(globalOverrides=list(), wait=True)
        stopScan()
        data = getAllData()["PMT Count"]
        ydata = data[1]
        fluor_bool = np.array(ydata) < threshold
        PD = 1 - np.mean(fluor_bool)
        flour_exp.append(fluor_bool)

        fluor_ave.append(PD)
        Wait_time_list.append(precession_time)
        x = precession_time
        y = PD
        plotPoint(precession_time, PD, "1762 nm pi-time scan", plotStyle=0)

        Wait_time = Wait_time + time_step

        with open(output_file_freqs, "a") as file:
            file.write(f"{x},{y}\n")

    closeTrace("1762 nm pi-time scan")
    return Wait_time_list, fluor_ave


set_DSI12000PRO(set_freq, 0, True)
print(transition_name, raman_name, set_freq, "MHz, pi/2 time", pi_over_2_time, "us incl.", microwave_latency_us, "us latency")

init_row1 = [1, init_freqs_array, [0] * len(init_freqs_array), init_times_array, [0] * len(init_times_array), 0]

tot_init_time = np.sum(init_times_array)
set_global_value("Init_Shelving_Pulse_Time", tot_init_time, "us", script_functions)

set_global_value("Shelving_Pulse_Time", sum(ShelvingPulseTime), "us", script_functions)

dummy_row2 = [2, [800], [0], [0.01], [0], 0]
probe_row3 = [3, shelving_freq, [0] * len(shelving_freq), ShelvingPulseTime, [0] * len(shelving_freq), 1]
dummy_row4 = [4, [800], [0], [0.01], [0], 0]

rows = [init_row1, dummy_row2, probe_row3, dummy_row4]
resp = upload_rows(rows, time_unit="us")
print(json.dumps(resp, indent=2))

print("Uploaded Microwave successfully.")

setEvaluation("Eval3")

start_time_list = np.linspace(0e3, 100e3, 5)
stop_time_list = np.linspace(0e3, 100e3, 5) + 1000
for start_time, stop_time in zip(start_time_list, stop_time_list):
    output_file_freqs = rf"Z:\Lab Data\Microwave_Ramsey_Raw_data\MW_detuned_ramsey_{transition_name}_{raman_name}_{np.round(start_time)}-{np.round(stop_time)}_{dt_string}.txt"
    Wait_time_list, fluor_ave = Detuned_Ramsey(
        start_time, stop_time, time_step, threshold, pulse_program, script_functions
    )
    print(Wait_time_list, fluor_ave)
setEvaluation("Eval2")

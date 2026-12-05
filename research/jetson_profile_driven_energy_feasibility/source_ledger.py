"""Source-bound evidence ledger and independent device-rank diagnostics."""
import csv
import io
import subprocess
from hashlib import sha256

from lab import PROFILE_NAMES, SPEC, csvwrite, profile, read, write

ARCHIVE="research/jetson_task_profile_screening"
HAX="https://stacks.cdc.gov/view/cdc/207917/cdc_207917_DS1.pdf#page=7"
ARCHET="https://hal.science/hal-04186977"
AXONN="https://www.jrmcclurg.com/papers/dac_2022_paper.pdf"
BANG="https://www.cse.iitd.ac.in/~rijurekha/papers/acmsec_2023.pdf#page=6"
KIM="https://doi.org/10.1109/TC.2022.3218991"
EDGE="https://github.com/DependableSystemsLab/EdgeEngine/tree/"+SPEC["external_sources"]["edgeengine_ref"]
NVIDIA="https://github.com/NVIDIA/Deep-Learning-Accelerator-SW#orin-dla-performance"
FALLBACK="https://docs.nvidia.com/deeplearning/tensorrt/archives/tensorrt-861/pdf/TensorRT-Developer-Guide.pdf#page=125"


def older(path,files):
    path=f"{ARCHIVE}/{path}"
    # The historical archive is sparse in the working copy.
    raw=subprocess.check_output(["git","show",f"HEAD:{path}"])
    files.append({"path":path,"sha256":sha256(raw).hexdigest()})
    return list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))


def ledger():
    evidence,source=[],[]
    for x in older("sources/hax_conn_table_5.csv",source):
        for board,abbr in (("Jetson AGX Xavier 32 GB","xavier"),("Jetson AGX Orin","orin")):
            for device in ("GPU","DLA"):
                value=x[abbr+"_"+device.lower()+"_ms"]
                evidence.append({"source":"HaX-CoNN Table 5","url":HAX,"hardware":board,"task":x["network"],
                    "device":device,"precision":"Table 5 flags unreported","batch":"unreported",
                    "power_mode":"artifact MAXN, per-row Table 5 mode unverified","frequency_MHz":"",
                    "latency_ms":value,"boundary":"standalone reported runtime",
                    "task_power_kind":"unreported","power_W":"","idle_baseline_W":"",
                    "temperature_C":"","fallback":"Table 5 layer placement and flags unverified; blank path unadmitted",
                    "evidence_class":"direct timing only" if value else "not reported"})
    for x in older("results/archet_profiles.csv",source):
        if x["board"]!="AGX" or x["memory_gb"] not in ("32","64"):
            continue
        evidence.append({"source":"Archet Tables III-IV","url":ARCHET,"hardware":"Orin AGX emulated "+x["memory_gb"]+" GB",
             "task":x["network"],"device":x["target"],"precision":x["precision"],"batch":x["batch"],
             "power_mode":x["power_mode"],"latency_ms":x["latency_ms"],"boundary":x["power_boundary"],
             "task_power_kind":"estimated module-equivalent; no allocation to local active draw",
             "energy_mJ":x["module_equiv_mj"],"power_W":x["module_equiv_w"],"idle_baseline_W":"",
             "temperature_C":"","fallback":x["fallback"],"evidence_class":"reported timing; dimensional pipeline/module proxy"})
    for x in older("sources/axonn_network_fig1.csv",source):
        evidence.append({"source":"AxoNN Figure 1","url":AXONN,"hardware":"Jetson AGX Xavier","task":x["network"],
                         "device":x["placement"],"precision":"figure flags unreported","batch":"unreported",
                         "latency_ms":x["ms_per_image"],"energy_mJ":x["mj_per_image"],"boundary":x["scope"],
                         "task_power_kind":"pipeline energy only; rail and idle attribution unavailable",
                         "fallback":"Sec. 5 states selected six network paths did not fall back",
                         "evidence_class":"published joint pipeline latency/energy reading"})
    for x in older("sources/bang_xavier_energy.csv",source):
        evidence.append({"source":"Bang for the Buck Figure 4","url":BANG,"hardware":x["board"],"task":"source benchmark aggregate",
                    "device":"GPU and DLA-target","precision":x["precision"],"batch":"unreported",
                    "boundary":"normalized to Odroid-M1 NPU","evidence_class":"normalized aggregate",
                    "fallback":"DLA-target may use GPU fallback; do not treat as a DLA-only rail",
                    "value":f'GPU {x["gpu_energy_normalized"]}; DLA-target {x["dla_target_energy_normalized"]}'})
    for task in ("YOLOv2","YOLOv2-tiny","YOLOv3-tiny","YOLOv3"):
        evidence.append({"source":"Kim & Ha Sec. 5-6, Table 7","url":KIM,"hardware":"Jetson AGX Xavier",
            "task":task,"device":"CPU/GPU/DLA pipeline","precision":"FP16; COCO2017 val at 256x256","batch":1,
            "power_mode":"frequency exploration; not single nvpmodel point",
            "frequency_MHz":"GPU 675.75–1377, DLA 550.4–1395.2",
            "boundary":"tegrastats; fixed point idle measured with no applications; workload relative dynamic fit",
            "task_power_kind":"source method, matched per-task rail vector not available",
            "fallback":"DLA support checked by source; JEDI substitutions mean networks differ from original LeakyReLU graphs",
            "evidence_class":"methods/OPP ranges; no matching target numerical calibration"})
    for name,throughput in (("ResNet50",[2037,1948,1928,1072]),("SSD-MobileNetV1",[2664,2506,2472,1313])):
        for mode,rate in zip(("MAXN","50W","30W","15W"),throughput):
            evidence.append({"source":"NVIDIA Deep-Learning-Accelerator-SW dense table","url":NVIDIA,
                             "hardware":"Jetson AGX Orin 64 GB JetPack 5.1.1","task":name,"device":"two DLAs",
                             "precision":"dense table, consult pinned recipe for engine precision","batch":2,
                             "power_mode":mode,"images_per_s":rate,"latency_ms":"",
                             "boundary":"aggregate dual-DLA throughput",
                             "fallback":"no per-engine inspector supplied with table; GPU fallback unverified for each row",
                             "evidence_class":"published aggregate throughput only"})
    evidence.append({"source":"NVIDIA TensorRT 8.6.1 guide","url":FALLBACK,"hardware":"versioned driver behavior",
                    "task":"unsupported DLA layers","device":"DLA/GPU","boundary":"builder runtime support",
                    "fallback":"fallback can partition the graph and execute layers on GPU; require engine-inspector plus trace",
                    "evidence_class":"official software constraint"})
    src=read("source_diagnostic_summary.json")
    for task,data in src["by_model"].items():
        for k,v in data["rails"].items():
            evidence.append({"source":"EdgeEngine raw paired characterization","url":EDGE,"hardware":"Jetson TX2",
                 "task":task,"device":k,"precision":"unreported in raw rows","batch":"see extracted row",
                 "power_mode":"matched CPU/GPU/EMC tuple; use sample fields",
                 "frequency_MHz":"varying; see raw Hz fields","temperature_C":"25/70 ambient and observed GPU sensors",
                 "boundary":"measured inference-block rail or board; no matched off/idle",
                 "task_power_kind":"mixed loaded rail or platform draw; no DLA path",
                 "fallback":"TX2 contains no Xavier DLA path in this dataset",
                 "value":v["median_conditional_W_per_gpu_K"],"evidence_class":"direct within TX2, qualitative transfer only"})
    binding=[]
    for name in PROFILE_NAMES:
        prof=profile(name)
        ep=prof["E"]
        binding.append({"profile":name,"release_and_precision":"fixed service, FP16 batch one modeling contract",
                        "slot_tasks":ep["classes"],"gpu_duration_ticks":prof["GPU"].tolist(),"dla_duration_ticks":prof["DLA"].tolist(),
                        "actual_duration_unit":"0.1 ms ticks",
                        "synthetic_electrical":ep,
                        "proof":"one nonpreemptive GPU and one independent DLA in model; no unmodeled GPU execution",
                        "source_separation":"only standalone latency is anchored per task; all actuation, powers, leakage and CPU stages inherited from frozen synthetic assumptions",
                        "deployment_gate":"DLA with disabled fallback and TRT inspector unverified"})
    csvwrite("public_profile_evidence.csv",evidence)
    write("profile_bindings.json",binding)
    write("historical_source_hashes.json",source)

    # Opposite energy orderings from separate internally paired protocols.
    by={}
    for r in evidence:
        if r["source"]=="Archet Tables III-IV":
            key=(r["hardware"],r["task"],r["power_mode"])
            by.setdefault(key,{})[r["device"]]=r
    output=[]
    for k,condition in by.items():
        if set(condition)!={"DLA","GPU"}:
            continue
        a,b=condition["GPU"],condition["DLA"]
        g,h=float(a["energy_mJ"]),float(b["energy_mJ"])
        output.append({"study":"Archet module equivalent", "hardware":k[0],"task":k[1],"mode":k[2],
                       "gpu_energy_mJ":g,"dla_energy_mJ":h,"dla_over_gpu":h/g,
                       "winner":"DLA" if h<g else "GPU" if g<h else "tie"})
    output.append({"study":"AxoNN full pipeline","hardware":"Jetson AGX Xavier","task":"VGG-19","gpu_energy_mJ":205,
                   "dla_energy_mJ":139,"dla_over_gpu":139/205,"winner":"DLA"})
    csvwrite("source_device_orderings.csv",output)
    print("source evidence records",len(evidence),flush=True)


if __name__=="__main__":
    ledger()

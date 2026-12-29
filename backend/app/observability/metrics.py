"""Bounded process-local measurements, with fixed labels and no business data."""
from collections import Counter,deque
from dataclasses import dataclass,field
from math import ceil,isfinite
from threading import Lock

from app.assistant.contracts import ARGUMENTS

SAMPLE_WINDOW=128
STATUSES=("ANSWERED","PARTIAL","INSUFFICIENT_DATA","ERROR")


@dataclass
class Series:
    count:int=0
    errors:int=0
    samples:deque=field(default_factory=lambda:deque(maxlen=SAMPLE_WINDOW))

    def record(self,ms,failed):
        self.count+=1
        self.errors+=int(failed)
        if isfinite(ms) and ms>=0:
            self.samples.append(ms)

    def summary(self):
        ordered=sorted(self.samples)
        def percentile(q):
            return round(ordered[max(0,ceil(q*len(ordered))-1)],2) if ordered else None
        return {"count":self.count,"errors":self.errors,"sample_count":len(ordered),
                "p50_ms":percentile(.50),"p95_ms":percentile(.95)}


class MetricsRegistry:
    def __init__(self):
        self._lock=Lock()
        self._tools={name:Series() for name in (*ARGUMENTS,"unknown_tool")}
        self._runs=Series()
        self._statuses=Counter({s:0 for s in STATUSES})
        self._replays=0
        self._busy=0

    def record_tool(self,name,ms,failed):
        with self._lock:
            self._tools[name if name in ARGUMENTS else "unknown_tool"].record(ms,failed)

    def record_run(self,status,ms):
        with self._lock:
            safe=status if status in STATUSES else "ERROR"
            self._statuses[safe]+=1
            self._runs.record(ms,safe=="ERROR")

    def replay(self):
        with self._lock:
            self._replays+=1

    def busy(self):
        with self._lock:
            self._busy+=1

    def snapshot(self):
        with self._lock:
            return {"scope":"process_volatile","sample_window":SAMPLE_WINDOW,
                    "latency_method":"nearest_rank_last_128_per_series",
                    "tools":{name:series.summary() for name,series in self._tools.items()},
                    "assistant":self._runs.summary()|{"statuses":dict(self._statuses),
                        "replays":self._replays,"busy_rejections":self._busy},
                    "live_model_enabled":False}

"""One local Ollama model, serialized independent hypothesis requests, no execution authority."""
import json
import math
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from transport import request_json

BASE="http://127.0.0.1:11434"
MODELS=("qwen3:0.6b","gemma3:1b","qwen3:1.7b","qwen3.5:0.8b")
AGENTS=("A","B","C")
FAMILIES=("momentum","mean_reversion","breakout","skip")
SCHEMA={"type":"object","properties":{"family":{"type":"string","enum":list(FAMILIES)},
    "window":{"type":"integer","minimum":4,"maximum":30},"threshold_bps":{"type":"integer","minimum":20,"maximum":200},
    "rationale":{"type":"string","maxLength":240}},"required":["family","window","threshold_bps","rationale"],"additionalProperties":False}


def validate(value):
    if not isinstance(value,dict) or set(value)!=set(SCHEMA["required"]):raise ValueError("unexpected proposal fields")
    if value["family"] not in FAMILIES or type(value["window"]) is not int or not 4<=value["window"]<=30 or type(value["threshold_bps"]) is not int or not 20<=value["threshold_bps"]<=200:raise ValueError("invalid hypothesis")
    if not isinstance(value["rationale"],str) or not value["rationale"].strip() or len(value["rationale"])>240:raise ValueError("invalid rationale")
    return value


def features(report):
    # Send only bounded numeric fields and internal indices. Never token text/URLs or another agent's report.
    if not report or report.get("status") not in ("OK","PARTIAL") or time.time()-report.get("at",0)>90:return []
    out=[]
    for i,c in enumerate(report.get("candidates",[])[:8]):
        if time.time()-c.get("observed_at",0)>90:continue
        out.append({"id":i,"liquidity_usd":c["liquidity_usd"],"volume_24h_usd":c["volume_24h_usd"],
                    "pair_age_minutes":c["pair_age_minutes"],"promoted":"PROMOTED" in c["flags"]})
    return out


class LocalAI:
    def __init__(self,fetch=request_json):
        self.fetch=fetch;self.lock=threading.Lock()

    def health(self):
        try:
            data,_=self.fetch(BASE+"/api/tags",timeout=4)
            tags=[x.get("name",x.get("model")) for x in data.get("models",[]) if isinstance(x,dict)]
            loaded,_=self.fetch(BASE+"/api/ps",timeout=4)
            return {"status":"CONNECTED","installed":[m for m in MODELS if m in tags],
                    "loaded":[{k:v.get(k) for k in ("name","size","size_vram","context_length")} for v in loaded.get("models",[]) if isinstance(v,dict)]}
        except Exception as exc:return {"status":"UNAVAILABLE","error":type(exc).__name__,"installed":[],"loaded":[]}

    def propose(self,agent,model,report):
        if agent not in AGENTS or model not in MODELS:raise ValueError("invalid agent or local model")
        facts=features(report)
        if not facts:return {"agent":agent,"status":"SKIPPED_NO_FRESH_DATA","trade_allowed":False}
        started=time.monotonic()
        with self.lock:
            queue_ms=round((time.monotonic()-started)*1000,2)
            status=self.health()
            if model not in status["installed"]:return {"agent":agent,"model":model,"status":"MODEL_UNAVAILABLE","trade_allowed":False}
            body={"model":model,"stream":False,"think":False,"format":SCHEMA,"keep_alive":"2m",
                "options":{"num_ctx":2048,"num_predict":192,"temperature":0.25,"seed":100+AGENTS.index(agent)},
                "system":"Propose a bounded research hypothesis or skip. No trading, no claims of profit, no tools. The data has no time series. A hypothesis is not validated. Return only JSON matching schema.",
                "prompt":"Independent paper research. Numeric public market snapshot: "+json.dumps(facts,allow_nan=False)+"\nChoose a hypothesis to test later or skip. Explain uncertainty briefly. Schema: "+json.dumps(SCHEMA)}
            try:
                data,meta=self.fetch(BASE+"/api/generate",body,timeout=120,limit=500_000)
                if data.get("done") is not True or data.get("done_reason")=="length":raise ValueError("incomplete response")
                proposal=validate(json.loads(data["response"]))
                count=data.get("eval_count");duration=data.get("eval_duration")
                speed=round(count*1e9/duration,2) if type(count) is int and count>=0 and type(duration) is int and duration>0 else None
                return {"agent":agent,"model":model,"status":"UNVALIDATED_HYPOTHESIS","proposal":proposal,"tokens_per_sec":speed,
                        "queue_ms":queue_ms,"inference_ms":meta["latency_ms"],"response_sha256":meta["sha256"],"trade_allowed":False}
            except Exception as exc:return {"agent":agent,"model":model,"status":"INVALID_OR_UNAVAILABLE","error":type(exc).__name__,"trade_allowed":False}

    def propose_history(self,agent,model,facts):
        """Independent bounded hypothesis; training statistics only, never holdout."""
        if agent not in AGENTS or model not in MODELS:raise ValueError("invalid agent or local model")
        started=time.monotonic()
        with self.lock:
            queue_ms=round((time.monotonic()-started)*1000,2)
            status=self.health()
            if model not in status["installed"]:return {"agent":agent,"model":model,"status":"MODEL_UNAVAILABLE","trade_allowed":False}
            body={"model":model,"stream":False,"think":False,"format":SCHEMA,"keep_alive":"2m",
                  "options":{"num_ctx":2048,"num_predict":192,"temperature":0.25,"seed":410+AGENTS.index(agent)},
                  "system":"Research only. Choose momentum, mean_reversion, breakout, or skip. Window integer 4-30; threshold_bps integer 20-200. Rationale <=240 characters. No guarantee of profit. JSON only.",
                  "prompt":"Training data statistics only: "+json.dumps(facts,allow_nan=False)+". Propose ONE research hypothesis. Costs apply. You cannot trade."}
            try:
                data,meta=self.fetch(BASE+"/api/generate",body,timeout=120,limit=500_000)
                if data.get("done") is not True or data.get("done_reason")=="length":raise ValueError("incomplete response")
                proposal=validate(json.loads(data["response"]))
                count=data.get("eval_count");duration=data.get("eval_duration")
                speed=round(count*1e9/duration,2) if type(count) is int and count>=0 and type(duration) is int and duration>0 else None
                return {"agent":agent,"model":model,"status":"UNVALIDATED_HYPOTHESIS","proposal":proposal,
                        "tokens_per_sec":speed,"queue_ms":queue_ms,"inference_ms":meta["latency_ms"],
                        "response_sha256":meta["sha256"],"train_input_sha256":__import__("hashlib").sha256(json.dumps(facts,sort_keys=True).encode()).hexdigest(),"trade_allowed":False}
            except Exception as exc:return {"agent":agent,"model":model,"status":"INVALID_OR_UNAVAILABLE","error":type(exc).__name__,"trade_allowed":False}

    def three(self,model,report):
        # No history, context handle, peer outputs or secrets enter any model call.
        with ThreadPoolExecutor(max_workers=3) as ex:
            fs=[ex.submit(self.propose,a,model,report) for a in AGENTS]
            return [f.result() for f in fs]

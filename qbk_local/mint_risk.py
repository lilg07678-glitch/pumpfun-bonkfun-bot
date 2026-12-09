"""Read-only mint authority and extension assessment; no assertion of sellability."""
import re
import threading
import time
from urllib.error import HTTPError
from radar import valid_address,numeric
from transport import request_json

RPC="https://api.mainnet-beta.solana.com"
PROGRAMS={"TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA":"spl-token",
          "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb":"spl-token-2022"}
U64_MAX=2**64-1
EXTENSIONS={"transferfeeconfig":"TRANSFER_FEE_REVIEW","permanentdelegate":"PERMANENT_DELEGATE_REVIEW",
            "transferhook":"TRANSFER_HOOK_REVIEW","defaultaccountstate":"DEFAULT_STATE_REVIEW",
            "nontransferable":"NON_TRANSFERABLE","pausable":"PAUSABLE_REVIEW","mintcloseauthority":"MINT_CLOSE_AUTHORITY_REVIEW",
            "confidentialtransfermint":"CONFIDENTIAL_TRANSFER_REVIEW"}

def assess_account(payload,mint,candidate,meta):
    if not isinstance(payload,dict) or payload.get("id")!=1 or "error" in payload:raise ValueError("RPC returned error")
    result=payload["result"];slot=result["context"]["slot"];value=result["value"]
    if type(slot) is not int or slot<0 or not isinstance(value,dict):raise ValueError("mint missing")
    owner=value["owner"];data=value["data"]
    if owner not in PROGRAMS or value.get("executable") is not False or not isinstance(data,dict) or data.get("program")!=PROGRAMS[owner]:raise ValueError("unsupported or unparsed mint")
    parsed=data["parsed"];info=parsed["info"]
    if parsed.get("type")!="mint" or info.get("isInitialized") is not True:raise ValueError("not an initialized mint")
    supply=info["supply"];decimals=info["decimals"]
    if not isinstance(supply,str) or not re.fullmatch(r"[0-9]{1,20}",supply) or int(supply)>U64_MAX or type(decimals) is not int or not 0<=decimals<=255:raise ValueError("invalid mint supply")
    mint_auth=info["mintAuthority"];freeze_auth=info["freezeAuthority"]
    for x in (mint_auth,freeze_auth):
        if x is not None and not valid_address(x):raise ValueError("malformed authority")
    flags=["HOLDER_CONCENTRATION_UNKNOWN","EXIT_UNVERIFIED","MEME_UNVERIFIED"]
    if mint_auth is not None:flags.append("MINT_AUTHORITY_ACTIVE")
    if freeze_auth is not None:flags.append("FREEZE_AUTHORITY_ACTIVE")
    if int(supply)==0:flags.append("ZERO_SUPPLY")
    ext=[]
    if PROGRAMS[owner]=="spl-token-2022":
        flags.append("TOKEN_2022_REVIEW_REQUIRED")
        values=info.get("extensions")
        if not isinstance(values,list):flags.append("EXTENSIONS_UNKNOWN")
        else:
            for item in values:
                if not isinstance(item,dict) or not isinstance(item.get("extension"),str):
                    flags.append("EXTENSIONS_UNKNOWN");continue
                name=item["extension"][:80];ext.append(name)
                key=re.sub("[^a-z]","",name.lower())
                if key in EXTENSIONS:flags.append(EXTENSIONS[key])
                elif key not in {"tokenmetadata","metadatapointer"}:flags.append("UNREVIEWED_EXTENSION")
    liq=numeric(candidate.get("liquidity_usd")) if candidate else None
    observed=candidate.get("observed_at") if candidate else None
    if not isinstance(observed,(int,float)) or not 0<=time.time()-observed<=90:flags.append("MARKET_DATA_STALE_OR_MISSING")
    elif liq is None:flags.append("LIQUIDITY_UNKNOWN")
    elif liq<50000:flags.append("LOW_LIQUIDITY")
    return {"mint":mint,"status":"REVIEW_REQUIRED","trade_allowed":False,"token_program":PROGRAMS[owner],
            "supply_raw":supply,"decimals":decimals,"mint_authority":mint_auth,"freeze_authority":freeze_auth,
            "extensions":ext,"flags":sorted(set(flags)),"slot":slot,"commitment":"finalized","source":meta,
            "holder_status":"UNAVAILABLE_PUBLIC_RPC","exit_status":"UNVERIFIED","at":time.time()}

class RiskInspector:
    def __init__(self,fetch=request_json):
        self.fetch=fetch;self.lock=threading.Lock();self.next_allowed=0
    def inspect(self,mint,candidate=None):
        if not valid_address(mint):raise ValueError("invalid mint")
        with self.lock:
            if time.time()<self.next_allowed:return {"mint":mint,"status":"COOLDOWN","trade_allowed":False,"flags":["RISK_DATA_UNKNOWN"]}
            self.next_allowed=time.time()+10
            try:
                body={"jsonrpc":"2.0","id":1,"method":"getAccountInfo","params":[mint,{"encoding":"jsonParsed","commitment":"finalized"}]}
                payload,meta=self.fetch(RPC,body,timeout=15)
                return assess_account(payload,mint,candidate,meta)
            except HTTPError as exc:
                if exc.code==429:self.next_allowed=time.time()+max(60,number_delay(exc.headers))
                return {"mint":mint,"status":"UNAVAILABLE","flags":["RISK_DATA_UNKNOWN","EXIT_UNVERIFIED"],"error":"HTTP "+str(exc.code),"trade_allowed":False,"at":time.time()}
            except Exception as exc:
                return {"mint":mint,"status":"UNAVAILABLE","flags":["RISK_DATA_UNKNOWN","EXIT_UNVERIFIED"],"error":type(exc).__name__,"trade_allowed":False,"at":time.time()}

def number_delay(headers):
    value=numeric(headers.get("Retry-After")) if headers else None
    return value if value is not None else 60

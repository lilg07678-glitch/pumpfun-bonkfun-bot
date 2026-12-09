"""Finalized pool/vault evidence, never an executable quote or permission to trade.

Read one pool to discover addresses, then re-read pool, both vaults and both
mints in a single getMultipleAccounts response. Only pinned layouts supported.
PumpSwap reports physical balances and virtual quote separately, NOT a fee-net
reserve or executable price. CPMM subtracts recorded accrued fee counters.
"""
import base64
import json
import math
import threading
import time
from decimal import Decimal as D, localcontext
from email.utils import parsedate_to_datetime
from urllib.error import HTTPError
from protocol_events import SWAP,CPMM,canonical_pump,canonical_cpmm,pda,key_bytes,ROOT
from radar import valid_address,QUOTES
from mint_risk import PROGRAMS
from transport import request_json

RPC="https://api.mainnet-beta.solana.com"
SWAP_DISC=bytes(next(x["discriminator"] for x in json.loads((ROOT/"pump_swap_idl.json").read_text())["accounts"] if x["name"]=="Pool"))
CPMM_DISC=bytes(next(x["discriminator"] for x in json.loads((ROOT/"raydium_cpmm_idl.json").read_text())["accounts"] if x["name"]=="PoolState"))
class Unsupported(ValueError):pass

def need(ok,reason):
    if not ok:raise ValueError(reason)

def raw_account(account,expected=None):
    need(isinstance(account,dict),"missing account")
    owner=account.get("owner")
    need(valid_address(owner) and (expected is None or owner==expected),"unexpected account owner")
    need(account.get("executable",False) is False,"executable account")
    data=account.get("data")
    if isinstance(data,list):
        need(len(data)==2 and data[1]=="base64","unsupported encoding")
        data=data[0]
    need(isinstance(data,str) and len(data)<=90000,"invalid account data")
    return owner,base64.b64decode(data,validate=True)

def integer(data,offset,size,signed=False):
    need(len(data)>=offset+size,"short account layout")
    return int.from_bytes(data[offset:offset+size],"little",signed=signed)

def pub(data,offset):
    from solders.pubkey import Pubkey
    need(len(data)>=offset+32,"short pubkey")
    return str(Pubkey.from_bytes(data[offset:offset+32]))

def pool_layout(address,mint,account):
    need(valid_address(address) and valid_address(mint),"invalid address")
    owner,raw=raw_account(account)
    if owner==SWAP:
        need(raw.startswith(SWAP_DISC) and len(raw)>=261,"unsupported PumpSwap Pool layout")
        base,quote=pub(raw,43),pub(raw,75)
        need(base==mint and base!=quote and integer(raw,9,2)==0 and address==canonical_pump(base,quote),"not canonical PumpSwap pool for mint")
        need(pub(raw,11)==pda(__import__("protocol_events").PUMP,b"pool-authority",key_bytes(base)),"pool creator mismatch")
        result={"protocol":"PumpSwap","pool":address,"base_mint":base,"quote_mint":quote,
                "base_vault":pub(raw,139),"quote_vault":pub(raw,171),"vault_authority":address,
                "base_program":None,"quote_program":None,"base_decimals":None,"quote_decimals":None,
                "virtual_quote_raw":integer(raw,245,16,True),"base_accrued_fees_raw":None,"quote_accrued_fees_raw":None,
                "swap_disabled":None,"open_time":None}
    elif owner==CPMM:
        need(raw.startswith(CPMM_DISC) and len(raw)>=413,"unsupported CPMM PoolState layout")
        config=pub(raw,8);m0,m1=pub(raw,168),pub(raw,200)
        need(mint in (m0,m1) and m0!=m1 and key_bytes(m0)<key_bytes(m1),"CPMM mint mismatch")
        need(address==canonical_cpmm(config,m0,m1),"noncanonical CPMM pool")
        zero=mint==m0
        def pair(o0,o1,fn):return (fn(o0),fn(o1)) if zero else (fn(o1),fn(o0))
        bv,qv=pair(72,104,lambda o:pub(raw,o))
        bp,qp=pair(232,264,lambda o:pub(raw,o))
        bd,qd=pair(331,332,lambda o:integer(raw,o,1))
        fees0=sum(integer(raw,o,8) for o in (341,357,397))
        fees1=sum(integer(raw,o,8) for o in (349,365,405))
        bf,qf=(fees0,fees1) if zero else (fees1,fees0)
        result={"protocol":"Raydium CPMM","pool":address,"base_mint":mint,"quote_mint":m1 if zero else m0,
                "base_vault":bv,"quote_vault":qv,"vault_authority":pda(CPMM,b"vault_and_lp_mint_auth_seed"),
                "base_program":bp,"quote_program":qp,"base_decimals":bd,"quote_decimals":qd,
                "virtual_quote_raw":None,"base_accrued_fees_raw":bf,"quote_accrued_fees_raw":qf,
                "swap_disabled":bool(integer(raw,329,1)&4),"open_time":integer(raw,373,8),"amm_config":config}
    else:raise Unsupported("unsupported pool program")
    keys=[result[k] for k in ("pool","base_vault","quote_vault","base_mint","quote_mint")]
    need(len(set(keys))==5,"aliased pool accounts")
    return result

def read_vault(account,mint,authority,expected_program):
    owner,data=raw_account(account,expected_program)
    need(owner in PROGRAMS and len(data)>=165,"unsupported token vault")
    need(pub(data,0)==mint and pub(data,32)==authority,"vault mint or authority mismatch")
    state=integer(data,108,1)
    need(state in (1,2),"uninitialized vault")
    return {"program":owner,"amount":integer(data,64,8),"frozen":state==2,
            "delegate_present":integer(data,72,4)!=0,"extended":len(data)>165}

def mint_layout(account,program):
    owner,data=raw_account(account,program)
    need(owner in PROGRAMS and len(data)>=82 and integer(data,45,1)==1,"unsupported mint layout")
    a=integer(data,0,4);f=integer(data,46,4)
    need(a in (0,1) and f in (0,1),"invalid mint authority option")
    decimals=integer(data,44,1)
    need(decimals<=18,"unsupported decimal range")
    return {"decimals":decimals,"supply":integer(data,36,8),"mint_authority_active":bool(a),"freeze_authority_active":bool(f),
            "token2022":PROGRAMS[owner]=="spl-token-2022"}

def vault_evidence(layout,base_account,quote_account,base_mint=None,quote_mint=None):
    b=read_vault(base_account,layout["base_mint"],layout["vault_authority"],layout["base_program"])
    q=read_vault(quote_account,layout["quote_mint"],layout["vault_authority"],layout["quote_program"])
    flags=["EXIT_UNVERIFIED","HOLDER_CONCENTRATION_UNKNOWN"]
    if b["frozen"] or q["frozen"]:flags.append("FROZEN_VAULT")
    if b["delegate_present"] or q["delegate_present"]:flags.append("VAULT_DELEGATE_REVIEW")
    if not b["amount"] or not q["amount"]:flags.append("EMPTY_VAULT")
    if any(PROGRAMS[x["program"]]=="spl-token-2022" for x in (b,q)):flags.append("TOKEN_2022_REVIEW_REQUIRED")
    if layout["quote_mint"] not in QUOTES:flags.append("UNSUPPORTED_QUOTE_ASSET")
    if layout["swap_disabled"]:flags.append("SWAP_DISABLED")
    if layout["open_time"] is not None and layout["open_time"]>time.time():flags.append("POOL_NOT_OPEN")
    base,quote=None,None
    if layout["protocol"]=="Raydium CPMM":
        base=b["amount"]-layout["base_accrued_fees_raw"]
        quote=q["amount"]-layout["quote_accrued_fees_raw"]
        need(base>=0 and quote>=0,"accrued fees exceed vaults")
        if not base or not quote:flags.append("EMPTY_NET_RESERVES")
        mode="CPMM_FEE_COUNTER_NET_RESERVES"
    else:
        mode="PUMPSWAP_PHYSICAL_BALANCES_ONLY"
        flags.append("PUMPSWAP_FEE_AND_BOOST_REVIEW")
    decimals=None
    if base_mint is not None and quote_mint is not None:
        bm=mint_layout(base_mint,b["program"]);qm=mint_layout(quote_mint,q["program"])
        if layout["base_decimals"] is not None:
            need(bm["decimals"]==layout["base_decimals"] and qm["decimals"]==layout["quote_decimals"],"mint decimals mismatch")
        decimals=(bm["decimals"],qm["decimals"])
        if bm["mint_authority_active"]:flags.append("MINT_AUTHORITY_ACTIVE")
        if bm["freeze_authority_active"]:flags.append("FREEZE_AUTHORITY_ACTIVE")
        if not bm["supply"]:flags.append("ZERO_SUPPLY")
    else:flags.append("MINT_DECIMALS_NOT_READ")
    ratio=None
    if decimals and base and quote:
        with localcontext() as ctx:
            ctx.prec=40
            ratio=str((D(quote)/D(10)**decimals[1])/(D(base)/D(10)**decimals[0]))
    return {"status":"RESERVE_OBSERVED","mode":mode,"protocol":layout["protocol"],"pool":layout["pool"],
            "mint":layout["base_mint"],"quote_mint":layout["quote_mint"],"base_vault":layout["base_vault"],"quote_vault":layout["quote_vault"],
            "base_vault_raw":str(b["amount"]),"quote_vault_raw":str(q["amount"]),
            "base_accrued_fees_raw":str(layout["base_accrued_fees_raw"]) if base is not None else None,
            "quote_accrued_fees_raw":str(layout["quote_accrued_fees_raw"]) if quote is not None else None,
            "base_net_reserve_raw":str(base) if base is not None else None,
            "quote_net_reserve_raw":str(quote) if quote is not None else None,
            "virtual_quote_raw":str(layout["virtual_quote_raw"]) if layout["virtual_quote_raw"] is not None else None,
            "base_decimals":decimals[0] if decimals else None,"quote_decimals":decimals[1] if decimals else None,
            "reserve_ratio_quote_per_base":ratio,"flags":sorted(set(flags)),
            "trade_allowed":False,"forward_allowed":False,"exit_status":"UNVERIFIED",
            "holder_status":"UNKNOWN","quote_status":"NOT_EXECUTABLE_QUOTE"}

def rpc_value(payload,min_slot=0):
    need(isinstance(payload,dict) and payload.get("id")==1 and "error" not in payload,"RPC error")
    result=payload["result"];slot=result["context"]["slot"]
    need(type(slot) is int and slot>=min_slot,"stale context")
    return slot,result["value"]

def delay(headers):
    value=headers.get("Retry-After","60") if headers else "60"
    try:x=float(value)
    except (ValueError,TypeError):
        try:x=parsedate_to_datetime(value).timestamp()-time.time()
        except (ValueError,TypeError,OverflowError,AttributeError):x=60
    return max(60,x) if math.isfinite(x) else 60

class ReserveInspector:
    def __init__(self,fetch=request_json):
        self.fetch=fetch;self.lock=threading.Lock();self.next_allowed=0
    def inspect(self,candidate):
        mint,pool=candidate.get("mint"),candidate.get("pool")
        if not valid_address(mint) or not valid_address(pool):raise ValueError("invalid candidate")
        with self.lock:
            result={"mint":mint,"pool":pool,"trade_allowed":False,"forward_allowed":False,"exit_status":"UNVERIFIED","holder_status":"UNKNOWN","at":time.time()}
            if time.time()<self.next_allowed:return {**result,"status":"COOLDOWN","flags":["RESERVE_DATA_UNKNOWN"]}
            self.next_allowed=time.time()+10
            sources=[]
            def call(method,params):
                raw,source=self.fetch(RPC,{"jsonrpc":"2.0","id":1,"method":method,"params":params},timeout=12)
                sources.append(source)
                age=source.get("http_age")
                if age is not None:need(0<=float(age)<=30,"aged RPC response")
                return raw
            try:
                config={"encoding":"base64","commitment":"finalized"}
                first=call("getAccountInfo",[pool,config]);slot,account=rpc_value(first)
                layout=pool_layout(pool,mint,account)
                if candidate.get("quote_mint") is not None:need(layout["quote_mint"]==candidate["quote_mint"],"candidate quote mismatch")
                keys=[layout[k] for k in ("pool","base_vault","quote_vault","base_mint","quote_mint")]
                second=call("getMultipleAccounts",[keys,{**config,"minContextSlot":slot}])
                current_slot,values=rpc_value(second,slot)
                need(isinstance(values,list) and len(values)==5,"incomplete account batch")
                current=pool_layout(pool,mint,values[0])
                for k in ("protocol","pool","base_mint","quote_mint","base_vault","quote_vault","vault_authority","base_program","quote_program"):
                    need(current[k]==layout[k],"pool identity changed between reads")
                report=vault_evidence(current,*values[1:])
                return {**result,**report,"slot":current_slot,"discovery_slot":slot,"commitment":"finalized","sources":sources}
            except HTTPError as exc:
                if exc.code==429:self.next_allowed=time.time()+delay(exc.headers)
                error="HTTP "+str(exc.code);status="UNAVAILABLE"
            except Unsupported as exc:error=str(exc);status="UNSUPPORTED"
            except (KeyError,TypeError,ValueError,OverflowError) as exc:error=str(exc)[:180];status="UNAVAILABLE"
            except Exception as exc:error=type(exc).__name__;status="UNAVAILABLE"
            return {**result,"status":status,"error":error,"sources":sources,"flags":["RESERVE_DATA_UNKNOWN","EXIT_UNVERIFIED"]}

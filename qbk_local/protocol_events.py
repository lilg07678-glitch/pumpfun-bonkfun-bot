"""Read-only discovery decoders for successful confirmed transactions.

Pump.fun migration is an event CPI, not merely a Migrate log. LaunchLab
metadata is read from top-level initialize/migrate instructions by IDL names.
No trading, no private keys, no assertion that a pool is sellable.
"""
import hashlib
import json
import re
from pathlib import Path
from solders.pubkey import Pubkey
from solders.signature import Signature
from radar import ALPHABET, valid_address

ROOT=Path(__file__).resolve().parents[1]/"idl"
PUMP_IDL=json.loads((ROOT/"pump_fun_idl.json").read_text(encoding="utf-8"))
SWAP_IDL=json.loads((ROOT/"pump_swap_idl.json").read_text(encoding="utf-8"))
LAB_IDL=json.loads((ROOT/"raydium_launchlab_idl.json").read_text(encoding="utf-8"))
PUMP=PUMP_IDL["address"]
SWAP=SWAP_IDL["address"]
LAB=LAB_IDL["address"]
CPMM="CPMMoo8L3F4NbTegBCKVNunggL7H1ZpdTHKxQB5qKP1C"
RPC_HTTP="https://api.mainnet-beta.solana.com"
WSOL="So11111111111111111111111111111111111111112"
EVENT_CPI_TAG=bytes.fromhex("e445a52e51cb9a1d")
MIGRATION_EVENT=next(e for e in PUMP_IDL["events"] if e["name"]=="CompletePumpAmmMigrationEvent")
MIGRATION_PREFIX=EVENT_CPI_TAG+bytes(MIGRATION_EVENT["discriminator"])
FIELDS=next(t["type"]["fields"] for t in PUMP_IDL["types"] if t["name"]==MIGRATION_EVENT["name"])
SIZES={"pubkey":32,"u64":8,"i64":8}
OFFSETS={};end=16
for field in FIELDS:
    OFFSETS[field["name"]]=end
    end+=SIZES[field["type"]]
MIGRATION_LENGTH=end
PUMP_MIGRATE={bytes(ix["discriminator"]):ix for ix in PUMP_IDL["instructions"] if ix["name"] in {"migrate","migrate_v2"}}
LAB_INSTRUCTIONS={bytes(ix["discriminator"]):ix for ix in LAB_IDL["instructions"] if ix["name"] in {"initialize","initialize_v2","initialize_with_token_2022","migrate_to_cpswap"}}
MARKERS={
    PUMP:{"Program log: Instruction: Migrate","Program log: Instruction: MigrateV2"},
    LAB:{"Program log: Instruction: Initialize","Program log: Instruction: InitializeV2","Program log: Instruction: InitializeWithToken2022","Program log: Instruction: MigrateToCpswap"},
}
CREATE_MARKERS={"Program log: Instruction: Create","Program log: Instruction: CreateV2"}
INVOKE=re.compile(r"Program ([1-9A-HJ-NP-Za-km-z]+) invoke \[(\d+)\]")
END=re.compile(r"Program ([1-9A-HJ-NP-Za-km-z]+) (success|failed:.*)")
PLATFORMS={"5thqcDwKp5QQ8US4XRMoseGeGbmLKMmoKZmS6zHrQAsA":"letsbonk.fun",
    "4E876qZTE9FJMrBzgVtBrSrzz2TLivB5Y5QXPjB4gZL7":"StonkFun standard",
    "6BwHHDg3u1854jC8PDLXvR4spTcLNaoBxLJNGC4nTESt":"StonkFun reward"}

def decode58(value):
    if not isinstance(value,str) or not 1<=len(value)<=8192:raise ValueError("invalid instruction data length")
    n=0
    for c in value:n=n*58+ALPHABET.index(c)
    return b"\0"*(len(value)-len(value.lstrip("1")))+n.to_bytes((n.bit_length()+7)//8,"big")

def valid_signature(value):
    if not isinstance(value,str) or not 64<=len(value)<=88:return False
    try:return str(Signature.from_string(value))==value
    except (ValueError,TypeError):return False

def routed_markers(logs,program):
    """Routing only. Truncated log prefixes may trigger bounded RPC, never a fill."""
    wanted=MARKERS.get(program,set())
    if not any(isinstance(line,str) and line in wanted for line in logs):return set()
    stack=[];found=set()
    for line in logs:
        if not isinstance(line,str):return set()
        if line=="Log truncated":break
        i=INVOKE.fullmatch(line);e=END.fullmatch(line)
        if i:
            if int(i[2])!=len(stack)+1:return set()
            stack.append(i[1])
        elif e:
            if not stack or stack.pop()!=e[1]:return set()
        elif stack and stack[-1]==program and line in wanted:found.add(line)
    return found

def pda(program,*seeds):
    return str(Pubkey.find_program_address(list(seeds),Pubkey.from_string(program))[0])

def key_bytes(key):
    return bytes(Pubkey.from_string(key))

def canonical_pump(mint,quote):
    auth=pda(PUMP,b"pool-authority",key_bytes(mint))
    return pda(SWAP,b"pool",b"\0\0",key_bytes(auth),key_bytes(mint),key_bytes(quote))

def canonical_lab(mint,quote):
    return pda(LAB,b"pool",key_bytes(mint),key_bytes(quote))

def canonical_cpmm(config,mint,quote):
    a,b=sorted([key_bytes(mint),key_bytes(quote)])
    return pda(CPMM,b"pool",key_bytes(config),a,b)

def resolve_keys(tx):
    """RPC encoding=json includes static keys and separate loaded writable/readonly keys."""
    msg=tx["transaction"]["message"];meta=tx["meta"]
    static=msg["accountKeys"];loaded=meta.get("loadedAddresses") or {}
    if not isinstance(static,list) or not isinstance(loaded,dict):raise ValueError("unsupported account encoding")
    writable=loaded.get("writable",[]);readonly=loaded.get("readonly",[])
    if not isinstance(writable,list) or not isinstance(readonly,list):raise ValueError("invalid loaded keys")
    if msg.get("addressTableLookups") and not (writable or readonly):raise ValueError("missing loaded keys")
    keys=static+writable+readonly
    if not 0<len(keys)<=256 or not all(valid_address(x) for x in keys):raise ValueError("invalid account keys")
    return keys

def indexed(keys,index):
    if type(index) is not int or not 0<=index<len(keys):raise ValueError("bad account index")
    return keys[index]

def named_accounts(keys,ix,spec):
    indexes=ix["accounts"]
    if not isinstance(indexes,list) or len(indexes)<len(spec["accounts"]):raise ValueError("short instruction accounts")
    return {account["name"]:indexed(keys,indexes[i]) for i,account in enumerate(spec["accounts"])}

def migration_triple(data):
    if not data.startswith(MIGRATION_PREFIX) or len(data)<MIGRATION_LENGTH:return None
    def key(name):
        offset=OFFSETS[name]
        return str(Pubkey.from_bytes(data[offset:offset+32]))
    mint=key("mint");quote=key("quote_mint")
    if quote=="11111111111111111111111111111111":quote=WSOL
    pool=key("pool");curve=key("bonding_curve")
    if mint==quote or pool!=canonical_pump(mint,quote) or curve!=pda(PUMP,b"bonding-curve",key_bytes(mint)):return None
    return mint,quote,pool,curve

def pump_migrations(tx,keys):
    """Accept only canonical migration event CPI under the same top-level group as a real migrate instruction."""
    top=tx["transaction"]["message"]["instructions"]
    found=[]
    for group in tx["meta"].get("innerInstructions") or []:
        index=group["index"]
        if type(index) is not int or not 0<=index<len(top):continue
        inner=group["instructions"]
        # Resolve the parent's and inner migrate instructions separately from event payloads.
        candidates=set()
        for ix in [top[index],*inner]:
            if indexed(keys,ix["programIdIndex"])!=PUMP:continue
            data=decode58(ix["data"]);spec=PUMP_MIGRATE.get(data[:8])
            if spec is None:continue
            accounts=named_accounts(keys,ix,spec)
            mint=accounts.get("base_mint",accounts.get("mint"))
            quote=accounts.get("quote_mint",WSOL);pool=accounts["pool"]
            if accounts.get("pump_amm")==SWAP and pool==canonical_pump(mint,quote):
                candidates.add((mint,quote,pool,accounts["bonding_curve"]))
        for ix in inner:
            if indexed(keys,ix["programIdIndex"])!=PUMP:continue
            data=decode58(ix["data"]);triple=migration_triple(data)
            if triple is None or triple not in candidates:continue
            mint,quote,pool,curve=triple
            found.append({"classification":"PUMP_MIGRATION_EVENT","mint":mint,"quote_mint":quote,"pool":pool,
                          "bonding_curve":curve,"platform":"pump.fun","destination":"PumpSwap",
                          "event_sha256":hashlib.sha256(data).hexdigest(),"verification":"CANONICAL_EVENT_CPI"})
    return found

def lab_events(tx,keys,markers):
    """Top-level successful initialize or CPMM migration only; inner-only launches remain unsupported."""
    found=[]
    for ix in tx["transaction"]["message"]["instructions"]:
        if indexed(keys,ix["programIdIndex"])!=LAB:continue
        data=decode58(ix["data"]);spec=LAB_INSTRUCTIONS.get(data[:8])
        if spec is None:continue
        name=spec["name"];marker="Program log: Instruction: "+"".join(x.capitalize() for x in name.split("_"))
        # Anchor spells these names InitializeV2 and InitializeWithToken2022.
        if marker not in markers:continue
        accounts=named_accounts(keys,ix,spec)
        mint=accounts["base_mint"];quote=accounts["quote_mint"];curve=accounts["pool_state"]
        if mint==quote or curve!=canonical_lab(mint,quote):continue
        config=accounts["platform_config"]
        event={"mint":mint,"quote_mint":quote,"bonding_curve":curve,"platform_config":config,
               "platform":PLATFORMS.get(config,"LaunchLab (other)"),"curve_type":"UNVERIFIED",
               "event_sha256":hashlib.sha256(data).hexdigest(),"verification":"CANONICAL_TOP_LEVEL_INSTRUCTION"}
        if name=="migrate_to_cpswap":
            pool=accounts["cpswap_pool"]
            if accounts["cpswap_program"]!=CPMM or pool!=canonical_cpmm(accounts["cpswap_config"],mint,quote):continue
            event.update(classification="LAUNCHLAB_MIGRATION",pool=pool,destination="Raydium CPMM",amm_config=accounts["cpswap_config"])
        else:event.update(classification="LAUNCHLAB_CREATE",pool=curve,creator=accounts["creator"])
        found.append(event)
    return found

def decode_transaction(tx,signature,slot,program,received,source):
    """RPC result must match the confirmed notification. Reject failures and ambiguous envelopes."""
    if program not in MARKERS or not valid_signature(signature) or type(slot) is not int or slot<0:return []
    try:
        if not isinstance(tx,dict) or tx["slot"]!=slot or tx["meta"]["err"] is not None:return []
        if tx["transaction"]["signatures"][0]!=signature:return []
        logs=tx["meta"]["logMessages"]
        if not isinstance(logs,list) or len(logs)>2000:return []
        markers=routed_markers(logs,program)
        if not markers:return []
        keys=resolve_keys(tx)
        events=pump_migrations(tx,keys) if program==PUMP else lab_events(tx,keys,markers)
        unique={}
        for e in events:
            e.update(signature=signature,slot=slot,program=program,source=RPC_HTTP,source_evidence=source,
                     commitment="confirmed",received_unix=received,trade_allowed=False)
            unique[(e["classification"],e["mint"],e["pool"])]=e
        return list(unique.values())
    except (KeyError,TypeError,ValueError,IndexError,OverflowError):return []

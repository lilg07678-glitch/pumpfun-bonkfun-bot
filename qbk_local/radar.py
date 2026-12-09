"""Discovery of promoted/profiled Solana candidates and batched market snapshots."""
import json
from contextlib import contextmanager
import math
import re
import sqlite3
import threading
import time
from urllib.error import HTTPError
from pathlib import Path
from transport import request_json

BASE="https://api.dexscreener.com"
FEEDS={"profile":"/token-profiles/latest/v1","boost":"/token-boosts/latest/v1"}
ALPHABET="123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
ADDRESS=re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}\Z")
QUOTES={"So11111111111111111111111111111111111111112","EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"}


def valid_address(s):
    if not isinstance(s,str) or not ADDRESS.fullmatch(s):return False
    number=0
    for c in s:number=number*58+ALPHABET.index(c)
    return (number.bit_length()+7)//8+len(s)-len(s.lstrip("1"))==32


def numeric(v):
    try:
        x=float(v)
        return x if math.isfinite(x) and x>=0 else None
    except (TypeError,ValueError,OverflowError):return None


def short_text(v,n=40):
    return str(v or "")[:n]


def profile_rows(raw):
    if isinstance(raw,dict):raw=[raw]
    if not isinstance(raw,list):raise ValueError("unexpected discovery response")
    return [x["tokenAddress"] for x in raw if isinstance(x,dict) and x.get("chainId")=="solana" and valid_address(x.get("tokenAddress"))]


def normalize(row,expected,meta):
    if not isinstance(row,dict) or row.get("chainId")!="solana":return None
    base=row.get("baseToken") or {};quote=row.get("quoteToken") or {}
    if not isinstance(base,dict) or not isinstance(quote,dict):return None
    mint=base.get("address");pool=row.get("pairAddress")
    if mint not in expected or not valid_address(pool) or quote.get("address") not in QUOTES:return None
    liq=row.get("liquidity") or {};vol=row.get("volume") or {}
    if not isinstance(liq,dict) or not isinstance(vol,dict):return None
    price=numeric(row.get("priceUsd"));liquidity=numeric(liq.get("usd"))
    if not price or liquidity is None:return None
    created=numeric(row.get("pairCreatedAt"));age=None
    if created and created/1000<=meta["received_unix"]:age=round((meta["received_unix"]-created/1000)/60,2)
    flags=["MEME_UNVERIFIED","EXIT_UNVERIFIED"]
    if "boost" in expected[mint]:flags.append("PROMOTED")
    if liquidity<50000:flags.append("LOW_LIQUIDITY")
    if age is None:flags.append("PAIR_AGE_UNKNOWN")
    elif age<60:flags.append("NEW_PAIR")
    return {"mint":mint,"pool":pool,"quote_mint":quote["address"],"symbol":short_text(base.get("symbol")),"dex":short_text(row.get("dexId")),
            "price_usd":price,"liquidity_usd":liquidity,"volume_24h_usd":numeric(vol.get("h24")),
            "pair_age_minutes":age,"candidate_sources":sorted(expected[mint]),"flags":flags,
            "observed_at":meta["received_unix"],"payload_sha256":meta["sha256"],"source_url":meta["url"],
            "trade_allowed":False}


class Store:
    def __init__(self,path):
        self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True)
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("CREATE TABLE IF NOT EXISTS scans(id INTEGER PRIMARY KEY, at REAL NOT NULL, body TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS launches(signature TEXT NOT NULL,mint TEXT NOT NULL,at REAL NOT NULL,body TEXT NOT NULL,PRIMARY KEY(signature,mint))")
            db.execute("CREATE TABLE IF NOT EXISTS protocol_events(signature TEXT NOT NULL,mint TEXT NOT NULL,kind TEXT NOT NULL,pool TEXT NOT NULL,at REAL NOT NULL,body TEXT NOT NULL,PRIMARY KEY(signature,mint,kind,pool))")
            db.execute("CREATE TABLE IF NOT EXISTS stream_checkpoint(program TEXT PRIMARY KEY,last_slot INTEGER NOT NULL,at REAL NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS stream_gaps(id INTEGER PRIMARY KEY,program TEXT NOT NULL,reason TEXT NOT NULL,after_slot INTEGER,started_at REAL NOT NULL,resumed_slot INTEGER,resumed_at REAL)")

    @contextmanager
    def connect(self):
        db=sqlite3.connect(self.path,timeout=5)
        try:
            with db:yield db
        finally:db.close()

    def save(self,report):
        with self.connect() as db:
            db.execute("INSERT INTO scans(at,body) VALUES(?,?)",(report["at"],json.dumps(report,allow_nan=False,ensure_ascii=False)))
            db.execute("DELETE FROM scans WHERE id NOT IN (SELECT id FROM scans ORDER BY id DESC LIMIT 1440)")

    def latest(self):
        with self.connect() as db:row=db.execute("SELECT body FROM scans ORDER BY id DESC LIMIT 1").fetchone()
        return json.loads(row[0]) if row else None

    def add_launch(self,event):
        kind=event.get("classification","PUMP_CREATE_EVENT")
        with self.connect() as db:
            if kind=="PUMP_CREATE_EVENT":
                result=db.execute("INSERT OR IGNORE INTO launches VALUES(?,?,?,?)",(event["signature"],event["mint"],event["received_unix"],json.dumps(event,ensure_ascii=False,allow_nan=False)))
                db.execute("DELETE FROM launches WHERE rowid NOT IN (SELECT rowid FROM launches ORDER BY rowid DESC LIMIT 5000)")
            elif kind in {"PUMP_MIGRATION_EVENT","LAUNCHLAB_CREATE","LAUNCHLAB_MIGRATION"}:
                result=db.execute("INSERT OR IGNORE INTO protocol_events VALUES(?,?,?,?,?,?)",(event["signature"],event["mint"],kind,event["pool"],event["received_unix"],json.dumps(event,ensure_ascii=False,allow_nan=False)))
                db.execute("DELETE FROM protocol_events WHERE rowid NOT IN (SELECT rowid FROM protocol_events ORDER BY rowid DESC LIMIT 5000)")
            else:raise ValueError("unsupported event class")
            return result.rowcount==1

    def recent_launches(self,limit=30):
        with self.connect() as db:
            rows=db.execute("SELECT body FROM (SELECT at,body FROM launches UNION ALL SELECT at,body FROM protocol_events) ORDER BY at DESC LIMIT ?",(max(1,min(100,limit)),)).fetchall()
        return [json.loads(x[0]) for x in rows]

    def checkpoints(self):
        with self.connect() as db:
            return dict(db.execute("SELECT program,last_slot FROM stream_checkpoint").fetchall())

    def checkpoint(self,program,slot,at):
        with self.connect() as db:
            db.execute("INSERT INTO stream_checkpoint VALUES(?,?,?) ON CONFLICT(program) DO UPDATE SET last_slot=MAX(last_slot,excluded.last_slot),at=excluded.at",(program,slot,at))

    def begin_gap(self,program,reason,after_slot,at):
        with self.connect() as db:
            existing=db.execute("SELECT id FROM stream_gaps WHERE program=? AND resumed_at IS NULL",(program,)).fetchone()
            if existing:return existing[0]
            result=db.execute("INSERT INTO stream_gaps(program,reason,after_slot,started_at) VALUES(?,?,?,?)",(program,reason,after_slot,at))
            db.execute("DELETE FROM stream_gaps WHERE resumed_at IS NOT NULL AND id NOT IN (SELECT id FROM stream_gaps ORDER BY id DESC LIMIT 1000)")
            return result.lastrowid

    def resume_gap(self,program,slot,at):
        with self.connect() as db:
            db.execute("UPDATE stream_gaps SET resumed_slot=?,resumed_at=? WHERE program=? AND resumed_at IS NULL",(slot,at,program))

    def gaps(self,limit=20):
        with self.connect() as db:
            rows=db.execute("SELECT id,program,reason,after_slot,started_at,resumed_slot,resumed_at FROM stream_gaps ORDER BY id DESC LIMIT ?",(max(1,min(100,limit)),)).fetchall()
        names=("id","program","reason","after_slot","started_at","resumed_slot","resumed_at")
        return [{**dict(zip(names,row)),"coverage":"UNRECOVERED"} for row in rows]


class Radar:
    def __init__(self,store,fetch=request_json,clock=time.time):
        self.store=store;self.fetch=fetch;self.clock=clock
        self.lock=threading.Lock();self.next_scan=0;self.next_allowed=0

    def scan(self,launches=()):
        with self.lock:
            now=self.clock()
            if now<max(self.next_scan,self.next_allowed):
                return {"status":"CACHED_COOLDOWN","at":now,"cached":self.store.latest(),"next_scan_unix":max(self.next_scan,self.next_allowed)}
            self.next_scan=now+30
            sources=[];errors=[];mints={}
            def add(mint,origin):
                if valid_address(mint):mints.setdefault(mint,set()).add(origin)
            for item in launches:
                age=self.clock()-item.get("received_unix",0)
                kind=item.get("classification","PUMP_CREATE_EVENT")
                if 0<=age<=3600 and kind in {"PUMP_CREATE_EVENT","PUMP_MIGRATION_EVENT","LAUNCHLAB_CREATE","LAUNCHLAB_MIGRATION"}:add(item.get("mint"),kind.lower())
            def get(path):
                if self.clock()<self.next_allowed:raise RuntimeError("provider cooldown")
                try:
                    data,meta=self.fetch(BASE+path)
                    age=meta.get("http_age")
                    if age is not None and (not math.isfinite(float(age)) or float(age)>60):raise ValueError("aged upstream response")
                    sources.append(meta);return data,meta
                except HTTPError as exc:
                    if exc.code==429:
                        try:delay=float(exc.headers.get("Retry-After","60"))
                        except (ValueError,TypeError,AttributeError):delay=60
                        if not math.isfinite(delay):delay=60
                        self.next_allowed=self.clock()+max(60,delay)
                    raise
            for tag,path in FEEDS.items():
                try:
                    raw,_=get(path)
                    for mint in profile_rows(raw):add(mint,tag)
                except Exception as exc:errors.append({"phase":tag,"error":str(exc)[:160]})
            # Stable, bounded candidate universe. Launch events have first priority.
            mints=dict(list(mints.items())[:60]);addresses=list(mints);pools={}
            for i in range(0,len(addresses),30):
                batch=addresses[i:i+30];expected={mint:mints[mint] for mint in batch}
                try:
                    raw,meta=get("/tokens/v1/solana/"+",".join(batch))
                    if not isinstance(raw,list):raise ValueError("unexpected pair response")
                    for row in raw:
                        candidate=normalize(row,expected,meta)
                        if candidate is None:continue
                        mint=candidate["mint"]
                        if mint not in pools or candidate["liquidity_usd"]>pools[mint]["liquidity_usd"]:pools[mint]=candidate
                except Exception as exc:errors.append({"phase":"batch","error":str(exc)[:160]})
            report={"status":"OK" if pools and not errors else "PARTIAL" if pools else "NO_MARKET_DATA",
                    "at":self.clock(),"candidate_count":len(mints),"candidates":sorted(pools.values(),key=lambda x:x["liquidity_usd"],reverse=True),
                    "unpriced_count":len(mints)-len(pools),"sources":sources,"errors":errors,
                    "scope":"Solana profile/boost candidates and observed confirmed Pump.fun/LaunchLab creates and migrations; not exhaustive or verified meme coins",
                    "next_scan_unix":max(self.next_scan,self.next_allowed)}
            self.store.save(report)
            return report

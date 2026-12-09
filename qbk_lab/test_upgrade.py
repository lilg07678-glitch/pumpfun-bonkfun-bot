"""Offline verification of telemetry, persisted reports and event delivery."""
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from market_stream import LogMonitor
from dashboard import Supervisor
from worker import retry_after_seconds


def msg(sig,slot=100,sub=3):
    return {"method":"logsNotification","params":{"subscription":sub,"result":{"context":{"slot":slot},"value":{"signature":sig,"err":None}}}}


class Tests(unittest.TestCase):
    def test_stream_dedup_and_subscription(self):
        m=LogMonitor("1"*32)
        self.assertTrue(m.accept(msg("2"*64),3))
        self.assertFalse(m.accept(msg("2"*64),3))
        self.assertFalse(m.accept(msg("3"*64,sub=4),3))
        self.assertEqual(m.snapshot()["notifications"],1)
        self.assertEqual(m.snapshot()["duplicates"],1)

    def test_stream_throughput_synthetic(self):
        m=LogMonitor("1"*32);alphabet="123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
        start=time.perf_counter()
        for i in range(10000):
            sig="2"*61+alphabet[(i//3364)%58]+alphabet[(i//58)%58]+alphabet[i%58]
            self.assertTrue(m.accept(msg(sig),3))
        elapsed=time.perf_counter()-start
        print("QBK TELEMETRY BENCHMARK",round(10000/elapsed,1),"synthetic notifications/sec",flush=True)
        self.assertGreater(10000/elapsed,1000)
        self.assertEqual(m.snapshot()["notifications"],10000)
        self.assertLessEqual(len(m.seen),8192)

    def test_rate_limit_wait(self):
        self.assertEqual(retry_after_seconds(None),15)
        self.assertEqual(retry_after_seconds("25"),25)
        self.assertEqual(retry_after_seconds("120"),120)
        self.assertEqual(retry_after_seconds("invalid"),15)

    def test_recovery_and_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            run="20261209T000000Z-abcdef";root=Path(tmp);p=root/run;p.mkdir()
            (p/"A.jsonl").write_text(json.dumps({"agent":"A","kind":"complete","status":"COMPLETE","capital":"2000"})+"\n")
            (p/"B.jsonl").write_text(json.dumps({"agent":"B","kind":"start"})+"\n")
            s=Supervisor(tmp)
            self.assertEqual(s.status,"INTERRUPTED");self.assertEqual(s.states["A"],"COMPLETE");self.assertEqual(s.states["B"],"INTERRUPTED")
            self.assertEqual(s.archives(),[run]);self.assertEqual(len(s.read_archive(run)["A"]),1)
            with self.assertRaises(ValueError):s.read_archive("../outside")

    def test_long_poll_wakes_on_event(self):
        with tempfile.TemporaryDirectory() as tmp:
            s=Supervisor(tmp);s.run_id="20261209T000000Z-abcdef";(Path(tmp)/s.run_id).mkdir();s.status="RUNNING"
            t=threading.Timer(.05,lambda:s._record(s.run_id,"A",{"kind":"start"}));t.start()
            start=time.perf_counter()
            data=s.wait_view(s.run_id,{"A":0,"B":0,"C":0},2)
            t.join();self.assertEqual(data["agents"]["A"]["total"],1);self.assertLess(time.perf_counter()-start,.8)


if __name__=="__main__":unittest.main(verbosity=2)

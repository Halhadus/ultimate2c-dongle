import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'host'))
from runtime import Instrument
script='print("READY",flush=True);print("a55a",flush=True)'
with Instrument({'command':[sys.executable,'-c',script],'expect_hex':'a55a'}) as instrument:assert instrument.result()=='a55a'
try:
    with Instrument({'command':[sys.executable,'-c',script],'expect_hex':'a55b'}) as instrument:instrument.result()
except AssertionError:pass
else:raise AssertionError('Wrong instrument capture accepted')
try:
    with Instrument({'command':[sys.executable,'-c','print("NOT_READY",flush=True)'],'expect_hex':''}):pass
except RuntimeError:pass
else:raise AssertionError('Unarmed instrument accepted')
print('PASS: external instrument readiness, independent capture comparison, mismatch and unarmed rejection')

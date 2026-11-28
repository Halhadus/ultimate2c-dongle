import contextlib,io,json,sys,tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT));import exercise
from client import DeviceError,u32,words
names=[case['name'] for case in exercise.cases()]
exercise.check_fixture(u32(101,1,20),{'expect_words':[{'min':99,'max':103},1,{'min':1,'max':40}]})
exercise.check_fixture(u32(0xffffffff),{'expect_words':[{'min':-2,'max':-1,'signed':True}]})
try:exercise.check_fixture(u32(10),{'expect_words':[{'min':11,'max':12}]})
except AssertionError:pass
else:raise AssertionError('Out-of-range fixture measurement accepted')
assert len(names)==len(set(names)) and all(item['program'] in exercise.PROGRAMS for item in exercise.cases())
assert all(program is None or program in exercise.PROGRAMS for program,_,_ in exercise.EXTERNAL.values())
class Device:
    abi=7
    def __init__(self,*a,**kw):pass
    def __enter__(self):return self
    def __exit__(self,*a):pass
    def info(self):return {'abi':7}
    def wait_ready(self,seconds=10,require_empty=False):
        self.reconnect();info=self.info()
        if require_empty and words(self.request('native_info'))[3]!=0:raise TimeoutError('Reset was not observed')
        return info
    def request(self,*a):raise AssertionError('No external request may run without a fixture')
with tempfile.TemporaryDirectory() as directory:
    args=SimpleNamespace(no_base=True,external=None,port=None,report=Path(directory)/'report.json',case=list(exercise.EXTERNAL),reset_tests=False)
    with patch.object(exercise,'Client',Device),patch.object(exercise,'Program',side_effect=AssertionError('External program executed')),contextlib.redirect_stdout(io.StringIO()):assert exercise.run(args)==0
    rows=json.loads(args.report.read_text())['results'];assert len(rows)==len(exercise.EXTERNAL) and all(row['status']=='skipped' for row in rows)
    args.external=Path(directory)/'external.json';args.external.write_text(json.dumps({'uart.loopback':{'args':[]}}));args.case=['uart.loopback']
    with patch.object(exercise,'Client',Device),patch.object(exercise,'Program',side_effect=AssertionError('Unvalidated fixture executed')),contextlib.redirect_stdout(io.StringIO()):assert exercise.run(args)==1
    assert 'expect_hex' in json.loads(args.report.read_text())['results'][0]['error']
    class ResetDevice(Device):
        image_size=0
        def reconnect(self):pass
        def request(self,op,data=b''):
            if op in ('watchdog','reboot'):self.image_size=0;return b''
            if op=='native_info':return u32(0x6000,0x846000,4096,self.image_size)
            raise AssertionError(op)
    class ResetProgram:
        def __init__(self,client,folder):self.client=client
        def load(self):self.client.image_size=64;return self
    args.external=None;args.case=['reset.watchdog','reset.software'];args.reset_tests=True
    with patch.object(exercise,'Client',ResetDevice),patch.object(exercise,'Program',ResetProgram),contextlib.redirect_stdout(io.StringIO()):assert exercise.run(args)==0
    assert all(row['status']=='pass' for row in json.loads(args.report.read_text())['results'])
    class RejectedReset(ResetDevice):
        def request(self,op,data=b''):
            if op in ('watchdog','reboot'):raise RuntimeError('Request rejected')
            return super().request(op,data)
    with patch.object(exercise,'Client',RejectedReset),patch.object(exercise,'Program',ResetProgram),patch.object(exercise.time,'monotonic',side_effect=iter(range(0,100,11))),contextlib.redirect_stdout(io.StringIO()):assert exercise.run(args)==1
    assert all(row['status']=='fail' for row in json.loads(args.report.read_text())['results'])
    class SuspendDevice(ResetDevice):
        lost=True
        def request(self,op,data=b''):
            if op=='stats':return u32(16,1,0,0,0,0,0,0)
            return super().request(op,data)
        def wait_ready(self,seconds=10,require_empty=False):
            if self.lost:self.image_size=0
            return super().wait_ready(seconds,require_empty)
    class SuspendProgram(ResetProgram):
        calls=[]
        def call(self,arg,data=b''):
            self.calls.append(arg)
            if arg==10:raise TimeoutError('suspend reply missing')
            assert arg==11;return {'return':0,'data':u32(1,2,160000)}
    args.case=['power.suspend'];args.reset_tests=False
    with patch.object(exercise,'Client',SuspendDevice),patch.object(exercise,'Program',SuspendProgram),contextlib.redirect_stdout(io.StringIO()):assert exercise.run(args)==1
    row=json.loads(args.report.read_text())['results'][0]
    assert row['before_native'][3]==64 and row['after_native'][3]==0 and 'suspend reply missing' in row['call_error']
    assert 'preserve' in row['error'] and SuspendProgram.calls==[10]
    class RetainedSuspend(SuspendDevice):lost=False
    SuspendProgram.calls=[]
    with patch.object(exercise,'Client',RetainedSuspend),patch.object(exercise,'Program',SuspendProgram),contextlib.redirect_stdout(io.StringIO()):assert exercise.run(args)==0
    assert json.loads(args.report.read_text())['results'][0]['reply_recovered'] and SuspendProgram.calls==[10,11]
    class BadSuspendResult(ResetProgram):
        payload=u32(0,160000)
        def call(self,arg,data=b''):return {'return':0,'data':self.payload}
    for payload,reason in ((u32(0,160000),'timer-wakeup bit missing'),(u32(2,16),'elapsed_ticks=16 outside')):
        BadSuspendResult.payload=payload
        with patch.object(exercise,'Client',RetainedSuspend),patch.object(exercise,'Program',BadSuspendResult),contextlib.redirect_stdout(io.StringIO()):assert exercise.run(args)==1
        row=json.loads(args.report.read_text())['results'][0]
        assert row['data_hex']==payload.hex() and row['suspend']['elapsed_ticks']==words(payload)[1] and reason in row['error']
    class RefusedSuspend(SuspendProgram):
        def call(self,arg,data=b''):raise DeviceError('native_call',-6,b'')
    with patch.object(exercise,'Client',SuspendDevice),patch.object(exercise,'Program',RefusedSuspend),contextlib.redirect_stdout(io.StringIO()):assert exercise.run(args)==1
    row=json.loads(args.report.read_text())['results'][0];assert 'status -6' in row['error'] and 'call_error' not in row
    class PowerDevice(ResetDevice):
        marker=b'\x19';corrupt=False;trace=0x40
        def request(self,op,data=b''):
            if op=='analog_read':
                assert words(data)[1]==1;return self.marker if words(data)[0]==0x38 else bytes([self.trace])
            if op=='analog_write':
                if words(data[:4])==[0x38]:self.marker=data[4:]
                else:assert words(data[:4])==[0x3a];self.trace=data[4]
                return b''
            return super().request(op,data)
        def read_memory(self,address,size):
            assert (address,size)==(0x8477c0,32);return u32(0x31525055,123,124 if self.corrupt else 123,456,456,0,2,0)
    class PowerProgram(ResetProgram):
        def __init__(self,client,folder):super().__init__(client,folder);self.name=folder.name
        def call(self,arg=0,data=b''):
            if self.name=='power_status':return {'return':0,'data':u32(2,1,0,2)}
            assert self.name=='power_reset' and arg in (20,21,22)
            self.client.image_size=0;self.client.marker=b'\xa5';raise TimeoutError('sleep USB disconnect')
    args.case=['power.deep','power.retention32k'];args.reset_tests=True
    with patch.object(exercise,'Client',PowerDevice),patch.object(exercise,'Program',PowerProgram),contextlib.redirect_stdout(io.StringIO()):assert exercise.run(args)==0
    rows=json.loads(args.report.read_text())['results'];assert all(r['status']=='pass' and r['marker_before']=='19' and r['marker_after']=='a5' for r in rows)
    args.case=['power.retention-entry','power.retention32k']
    with patch.object(exercise,'Client',PowerDevice),patch.object(exercise,'Program',PowerProgram),contextlib.redirect_stdout(io.StringIO()):assert exercise.run(args)==0
    rows=json.loads(args.report.read_text())['results'];assert [r['name'] for r in rows]==['power.retention-entry','power.retention32k']
    class InterruptedWake(PowerDevice):marker=b'\x00';trace=0x20
    class FailedEntryProgram(PowerProgram):
        def call(self,arg=0,data=b''):
            if self.name=='power_status':return super().call(arg,data)
            self.client.image_size=0;self.client.marker=b'\x00';raise TimeoutError('watchdog reset')
    with patch.object(exercise,'Client',InterruptedWake),patch.object(exercise,'Program',FailedEntryProgram),contextlib.redirect_stdout(io.StringIO()):assert exercise.run(args)==1
    rows=json.loads(args.report.read_text())['results'];assert len(rows)==1 and rows[0]['wake_trace']['phase']=='C-handler' and 'reset before' in rows[0]['error']
    class CorruptRetention(PowerDevice):corrupt=True
    args.case=['power.retention32k']
    with patch.object(exercise,'Client',CorruptRetention),patch.object(exercise,'Program',PowerProgram),contextlib.redirect_stdout(io.StringIO()):assert exercise.run(args)==1
    row=json.loads(args.report.read_text())['results'][0];assert row['retention']['resident_crc_after']==124 and '123 != 124' in row['error']
with tempfile.TemporaryDirectory() as directory:
    args=SimpleNamespace(no_base=True,external=None,port=None,report=Path(directory)/'report.json',case=['power.suspned'],reset_tests=False)
    for selected,reset in ((['power.suspned'],False),(['power.deep'],False)):
        args.case=selected;args.reset_tests=reset
        with patch.object(exercise,'Client',side_effect=AssertionError('Invalid selection opened USB')):
            try:exercise.run(args)
            except ValueError:pass
            else:raise AssertionError('Invalid test selection accepted')
        assert not args.report.exists()
    args.case=['uart.loopback'];args.external=Path(directory)/'fixture.json';args.external.write_text('{"uart.typo": {}}')
    with patch.object(exercise,'Client',side_effect=AssertionError('Invalid fixture opened USB')):
        try:exercise.run(args)
        except ValueError:pass
        else:raise AssertionError('Unknown fixture key accepted')
print('PASS: complete program/test mapping, external hardware is skipped by default, missing fixture oracle fails before execution')

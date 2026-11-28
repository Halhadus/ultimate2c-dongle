import contextlib,io,json,sys,tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT));import lab

with tempfile.TemporaryDirectory() as directory:
    args=SimpleNamespace(port=None,report=Path(directory)/'report.json',clocks=False,rf_modes=False,pke=False,flash=False,tx=False)
    with patch.object(lab,'Client',side_effect=PermissionError('denied')) as mocked,contextlib.redirect_stdout(io.StringIO()):
        assert lab.selftest(args)==1 and mocked.call_count==1
    report=json.loads(args.report.read_text());assert len(report['results'])==1 and report['results'][0]['status']=='blocked'
    assert report['results'][0]['stage']=='transport' and report['remaining']==19
    class Interrupted:
        closed=False;info_retries=0
        def __init__(self,*a,**kw):pass
        def info(self):raise KeyboardInterrupt
        def close(self):Interrupted.closed=True
    with patch.object(lab,'Client',Interrupted),contextlib.redirect_stdout(io.StringIO()):assert lab.selftest(args)==130
    report=json.loads(args.report.read_text());assert report['results'][0]['status']=='interrupted' and Interrupted.closed
print('PASS: transport failure blocks peripheral tests, permission failure is immediate, interrupt saves report and closes CDC')

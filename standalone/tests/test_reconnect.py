import sys,termios
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'host'))
from client import Client,DeviceError,u32

class Receiver:
    wait_ready=Client.wait_ready
    def __init__(self,outcomes,sizes=()):self.timeout=4;self.outcomes=iter(outcomes);self.sizes=iter(sizes);self.attempts=0
    def reconnect(self):
        assert self.timeout==0.5;self.attempts+=1;value=next(self.outcomes)
        if isinstance(value,BaseException):raise value
    def info(self):return {'abi':7}
    def request(self,op):assert op=='native_info';return u32(0x6000,0x846000,4096,next(self.sizes))
with patch('client.time.sleep'):
    receiver=Receiver([RuntimeError('no port'),FileNotFoundError('port changing'),termios.error(5,'Input/output error'),None])
    assert receiver.wait_ready()=={'abi':7} and receiver.attempts==4 and receiver.timeout==4
    receiver=Receiver([None,None],[64,0]);assert receiver.wait_ready(require_empty=True)=={'abi':7} and receiver.attempts==2
    for error in (PermissionError('denied'),DeviceError('info',-5,b'')):
        receiver=Receiver([error,None])
        try:receiver.wait_ready()
        except type(error):pass
        else:raise AssertionError('Non-transient error was ignored')
        assert receiver.attempts==1 and receiver.timeout==4
    receiver=Receiver([RuntimeError('absent')])
    with patch('client.time.monotonic',side_effect=[0,0.25,11]):
        try:receiver.wait_ready(seconds=1)
        except TimeoutError:pass
        else:raise AssertionError('Reconnect deadline was ignored')
    assert receiver.timeout==4
client=Client.__new__(Client);client.fd=123456
with patch('client.ports',return_value=[]):
    try:client.__init__()
    except RuntimeError:pass
    else:raise AssertionError('Missing port accepted')
assert client.fd==-1;client.close()
try:client.request('info')
except RuntimeError as error:assert 'closed' in str(error)
else:raise AssertionError('Closed descriptor reached select')
print('PASS: delayed USB enumeration, changing device node, reset freshness, bounded retries, timeout restoration and stale-fd prevention')

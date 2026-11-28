import hashlib,json,os,select,subprocess,sys,time,zlib
from pathlib import Path
from client import u32,words

ROOT=Path(__file__).resolve().parents[1]

class Instrument:
    def __init__(self,spec):self.spec=spec;self.process=None
    def __enter__(self):
        command=self.spec['command']
        if not isinstance(command,list) or not command or any(not isinstance(x,str) for x in command):raise ValueError('Instrument command must be an argument array')
        self.process=subprocess.Popen(command,stdout=subprocess.PIPE,bufsize=0)
        try:
            deadline=time.monotonic()+5;line=bytearray()
            while not line.endswith(b'\n'):
                left=deadline-time.monotonic()
                if left<=0 or not select.select([self.process.stdout],[],[],left)[0]:raise TimeoutError('Instrument did not become ready')
                part=os.read(self.process.stdout.fileno(),1)
                if not part or len(line)>128:raise RuntimeError('Invalid instrument ready response')
                line.extend(part)
            if line!=b'READY\n':raise RuntimeError('Instrument must emit READY before capture')
            return self
        except BaseException:self.close();raise
    def result(self):
        try:out,_=self.process.communicate(timeout=5)
        except subprocess.TimeoutExpired:self.close();raise TimeoutError('Instrument capture timed out')
        if self.process.returncode:raise RuntimeError(f'Instrument exited with status {self.process.returncode}')
        observed=bytes.fromhex(out.decode().strip());expected=bytes.fromhex(self.spec['expect_hex'])
        if observed!=expected:raise AssertionError(f'Instrument capture {observed.hex()} != {expected.hex()}')
        return observed.hex()
    def close(self):
        if self.process is not None:
            if self.process.poll() is None:self.process.kill()
            self.process.communicate()
    def __exit__(self,*args):self.close()

class Program:
    def __init__(self,client,folder):
        self.client=client;self.folder=Path(folder);self.manifest=json.loads((self.folder/'manifest.json').read_text());self.image=(self.folder/'plugin.bin').read_bytes();self.loaded=False
        if not 4<=len(self.image)<=4096 or hashlib.sha256(self.image).hexdigest()!=self.manifest['sha256']: raise ValueError('Program binary does not match its manifest')
    def load(self):
        self.loaded=False
        c=self.client
        if c.abi<6: raise RuntimeError('SDK runtime programs require firmware interface 6')
        expected=self.manifest.get('firmware_sha256')
        if expected:
            # Resident imports contain absolute addresses. Verify the complete application bank before using them.
            observed=hashlib.sha256(c.read_flash(0x6000,0xa000)).hexdigest()
            if observed!=expected: raise RuntimeError(f'Program requires firmware {expected}; receiver has {observed}')
        for offset in range(0,len(self.image),240):
            end=offset+len(self.image[offset:offset+240])
            if words(c.request('native_load',u32(offset)+self.image[offset:end]))!=[end]: raise RuntimeError('Native upload offset mismatch')
        self.loaded=True;return self
    def call(self,arg=0,data=b''):
        if not self.loaded: raise RuntimeError('Load the program before calling it')
        if len(data)>244: raise ValueError('Program call data exceeds 244 bytes; use SRAM buffers for larger transfers')
        reply=self.client.request('native_call',u32(len(self.image),zlib.crc32(self.image),arg)+data)
        if len(reply)<8: raise RuntimeError('Truncated native result')
        return {'return':int.from_bytes(reply[:4],'little'),'ticks':int.from_bytes(reply[4:8],'little'),'data':reply[8:]}

def compile_program(source,output,defines=()):
    sys.path.insert(0,str(ROOT));from build import build
    build(Path(output),Path(source),quiet=True,defines=defines)
    return Path(output)

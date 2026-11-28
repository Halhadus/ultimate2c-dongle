import os, select, struct, termios, time, tty, zlib
from pathlib import Path

MAGIC=b'U2C!'; VERSION=1; MAX_DATA=256
OPS=dict(ping=1,info=2,stats=3,reboot=4,read=0x10,write=0x11,analog_read=0x12,analog_write=0x13,memtest=0x14,bench=0x15,delay=0x16,clock=0x17,timer=0x18,pwm=0x19,gpio=0x1a,power=0x1b,aes=0x20,aes_dma=0x21,random=0x22,adc=0x23,pke=0x24,aes_dma_arena=0x25,flash_info=0x30,flash_read=0x31,scratch_erase=0x32,scratch_write=0x33,rf_config=0x40,rf_rssi=0x41,rf_rx=0x42,rf_tx=0x43,rf_stop=0x44,rf_tone=0x45,native_load=0x50,native_call=0x51,native_info=0x52,update_begin=0x60,update_write=0x61,update_finish=0x62,watchdog=0x63)
PHY_NAMES=('ble-1m','ble-2m','ble-1m-no-pn','ble-2m-no-pn','ble-lr-500k','ble-lr-125k','private-250k','private-500k','private-1m','private-2m','zigbee-250k','hybee-500k','hybee-1m','hybee-2m','ant')
POWER_DBM=(-50,-30,-24.28,-18.4,-12.57,-6.83,-0.28,3.5,5.92,8.92,11.26)
TRANSPORT_ERRORS=(OSError,termios.error,RuntimeError,TimeoutError)
OPS['clock_probe']=0x1c;OPS['clock_result']=0x1d;OPS['update_status']=0x64
OPS['power_config']=0x1e

def u32(*values): return struct.pack('<'+'I'*len(values),*values)
def words(data):
    if len(data)%4: raise ValueError('Unaligned reply')
    return list(struct.unpack('<'+'I'*(len(data)//4),data))
def encode(op,seq,data):
    if len(data)>MAX_DATA+4: raise ValueError('Payload too large')
    prefix=struct.pack('<4sBBHHH',MAGIC,VERSION,0,op,seq,len(data))
    return prefix+u32(zlib.crc32(prefix+data))+data

def ports():
    result=[]
    for tty_node in Path('/sys/class/tty').glob('ttyACM*'):
        node=(tty_node/'device').resolve()
        for parent in (node,*node.parents):
            if not (parent/'idVendor').exists(): continue
            if (parent/'idVendor').read_text().strip()=='248a' and (parent/'idProduct').read_text().strip()=='8002': result.append('/dev/'+tty_node.name)
            break
    return sorted(result)

class DeviceError(RuntimeError):
    def __init__(self,op,status,data): self.op=op;self.status=status;self.data=data;super().__init__(f'{op}: firmware status {status}, data {data.hex()}')

class Client:
    def __init__(self,port=None,timeout=4):
        self.requested_port=port;self.abi=0;self.fd=-1
        found=ports()
        if port is None:
            if len(found)!=1: raise RuntimeError(f'Expected one Lab CDC port, found {found}; specify --port')
            port=found[0]
        self.port=port;self.timeout=timeout;self.seq=int.from_bytes(os.urandom(2),'little');self.buffer=bytearray();self.fd=os.open(port,os.O_RDWR|os.O_NOCTTY|os.O_NONBLOCK);self.last_reply=0;self.gap=0.003;self.chunk=32;self.info_retries=0
        try:
            tty.setraw(self.fd,when=termios.TCSANOW); attrs=termios.tcgetattr(self.fd);attrs[2]=(attrs[2]|termios.CLOCAL|termios.CREAD)&~termios.HUPCL;attrs[4]=attrs[5]=termios.B115200
            termios.tcsetattr(self.fd,termios.TCSANOW,attrs);time.sleep(0.03);termios.tcflush(self.fd,termios.TCIFLUSH)
        except BaseException: self.close();raise
    def close(self):
        if self.fd>=0: os.close(self.fd);self.fd=-1
    def __enter__(self): return self
    def __exit__(self,*args): self.close()
    def request(self,op,data=b''):
        if self.fd<0: raise RuntimeError('CDC port is closed; reconnect before sending a request')
        if len(data)>MAX_DATA: raise ValueError('Request exceeds 256 bytes')
        pause=self.gap-(time.monotonic()-self.last_reply)
        if pause>0: time.sleep(pause)
        name=op; op=OPS[op] if isinstance(op,str) else op;self.seq=(self.seq+1)&65535; packet=encode(op,self.seq,data); deadline=time.monotonic()+self.timeout
        sent=0
        while sent<len(packet):
            left=deadline-time.monotonic()
            if left<=0 or not select.select([],[self.fd],[],left)[1]: raise TimeoutError('CDC write timeout')
            try: sent+=os.write(self.fd,packet[sent:])
            except BlockingIOError: continue
        while True:
            start=self.buffer.find(MAGIC)
            if start>0: del self.buffer[:start]
            if start<0 and len(self.buffer)>3: del self.buffer[:-3]
            if self.buffer.startswith(MAGIC) and len(self.buffer)>=16:
                _,version,flags,response,seq,size,crc=struct.unpack_from('<4sBBHHHI',self.buffer)
                if version!=VERSION or flags or size>MAX_DATA+4: raise RuntimeError('Invalid response header')
                if len(self.buffer)>=16+size:
                    prefix=bytes(self.buffer[:12]);payload=bytes(self.buffer[16:16+size]);del self.buffer[:16+size]
                    if zlib.crc32(prefix+payload)!=crc: raise RuntimeError('Response CRC mismatch')
                    if response!=(op|0x8000) or seq!=self.seq: continue
                    if len(payload)<4: raise RuntimeError('Missing status')
                    status=struct.unpack_from('<i',payload)[0]
                    self.last_reply=time.monotonic()
                    if status: raise DeviceError(name,status,payload[4:])
                    return payload[4:]
            left=deadline-time.monotonic()
            if left<=0 or not select.select([self.fd],[],[],left)[0]: raise TimeoutError(f'{name}: CDC response timeout')
            try: part=os.read(self.fd,1024)
            except BlockingIOError: continue
            if not part: raise RuntimeError('CDC device disconnected')
            self.buffer.extend(part)
    def info(self):
        for attempt in range(3):
            try: values=words(self.request('info'));break
            except DeviceError: raise
            except (TimeoutError,RuntimeError):
                if attempt==2: raise
                self.info_retries+=1;self.buffer.clear();termios.tcflush(self.fd,termios.TCIFLUSH);time.sleep(0.05)
        keys=('magic','abi','chip','jedec','clock_hz','ram_base','ram_size','arena','arena_size','image_size','bss_start','bss_end','app_base','app_end','scratch','usb')
        if len(values)!=len(keys) or values[0]!=0x3142414c: raise RuntimeError('Device is not running Lab firmware')
        self.abi=values[1]
        self.gap=0 if values[1]>=2 else 0.003
        self.chunk=256 if values[1]>=2 else 32
        return dict(zip(keys,values))
    def reconnect(self):
        port,timeout=self.requested_port,self.timeout;settings=(self.abi,self.chunk,self.gap,self.info_retries)
        self.close()
        try: self.__init__(port,timeout)
        finally: self.abi,self.chunk,self.gap,self.info_retries=settings
    def wait_ready(self,seconds=10,require_empty=False):
        deadline=time.monotonic()+seconds;timeout=self.timeout;self.timeout=min(timeout,0.5)
        try:
            while True:
                try:
                    self.reconnect();info=self.info()
                    if not require_empty or words(self.request('native_info'))[3]==0:return info
                except PermissionError:raise
                except DeviceError:raise
                except TRANSPORT_ERRORS as error:
                    if time.monotonic()>=deadline:raise TimeoutError('Receiver did not become ready before the reconnect deadline') from error
                if time.monotonic()>=deadline:raise TimeoutError('Receiver did not complete the requested reset')
                time.sleep(0.1)
        finally:self.timeout=timeout
    def clock_result(self):
        data=words(self.request('clock_result'))
        if len(data)!=10: raise RuntimeError('Invalid retained clock result')
        return {'generation':data[0],'state':data[1],'result':data[2:]}
    def clock_probe(self,mhz,loops=10000):
        before=self.clock_result() if self.abi>=5 else None;recovered=False;generation=None
        try: result=words(self.request('clock_probe',u32(mhz,loops)))
        except DeviceError: raise
        except TRANSPORT_ERRORS:
            if before is None: raise
            timeout=self.timeout;self.timeout=min(timeout,0.6);until=time.monotonic()+8
            try:
                while True:
                    try: self.reconnect();saved=self.clock_result();break
                    except DeviceError: raise
                    except TRANSPORT_ERRORS:
                        if time.monotonic()>=until: raise
                        time.sleep(0.1)
                generation=(before['generation']+1)&0xffffffff
                if saved['state']!=2 or saved['generation']!=generation: raise RuntimeError('Clock probe did not retain a fresh completed result')
                result=saved['result'];recovered=True
            finally: self.timeout=timeout
        if len(result)!=8 or result[0]!=mhz*1000000 or result[5:]!=[24000000,0x42,loops]: raise RuntimeError('Clock probe result does not match the request')
        return {'result':result,'reply_recovered':recovered,'generation':generation if recovered else ((before['generation']+1)&0xffffffff if before else None)}
    def read_memory(self,address,size): return b''.join(self.request('read',u32(address+i,min(self.chunk,size-i))) for i in range(0,size,self.chunk))
    def read_flash(self,address,size): return b''.join(self.request('flash_read',u32(address+i,min(self.chunk,size-i))) for i in range(0,size,self.chunk))
    def configure_rf(self,phy='private-1m',mhz=2440,power=-0.28,access=0x8e89bed6,filter=True):
        return words(self.request('rf_config',u32(PHY_NAMES.index(phy),mhz,POWER_DBM.index(power),access,int(filter))))

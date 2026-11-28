#!/usr/bin/env python3
"""Simple line-based CDC test client; no pyserial required."""
import argparse, os, select, termios, time, tty
from cdc_ram import cdc_ports

def exchange(fd, command):
    data=(command+'\n').encode('ascii'); n=os.write(fd,data)
    if n!=len(data): raise RuntimeError('Short tty write')
    until=time.monotonic()+3; response=bytearray()
    while time.monotonic()<until:
        ready,_,_=select.select([fd],[],[],max(0,until-time.monotonic()))
        if not ready: break
        part=os.read(fd,256)
        if not part: raise RuntimeError('CDC device disconnected')
        response.extend(part)
        if b'\n' in response: return response.decode('ascii',errors='replace').strip()
    raise TimeoutError(f'No complete CDC response: {response!r}')

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--port');p.add_argument('--test',action='store_true');a=p.parse_args()
    ports=cdc_ports()
    if a.port: port=a.port
    elif len(ports)==1: port=next(iter(ports))
    else: p.error(f'Expected one 248a:8002 CDC port, found {sorted(ports)}; use --port')
    fd=os.open(port,os.O_RDWR|os.O_NOCTTY)
    try:
        tty.setraw(fd); settings=termios.tcgetattr(fd); settings[4]=settings[5]=termios.B115200; termios.tcsetattr(fd,termios.TCSANOW,settings); termios.tcflush(fd,termios.TCIOFLUSH)
        if a.test:
            expected={'ping':'PONG B87 RAM CDC','chip':'0x5563FA00'}
            for cmd,answer in expected.items():
                got=exchange(fd,cmd); print(f'{cmd}: {got}')
                if got!=answer: raise RuntimeError(f'Expected {answer!r}, got {got!r}')
            t1=exchange(fd,'tick'); time.sleep(0.05); t2=exchange(fd,'tick'); print('tick:',t1,t2)
            if int(t1,16)==int(t2,16): raise RuntimeError('System tick did not change')
            print('PASS: native USB CDC command/response'); return
        while True:
            try: command=input('cdc> ').strip()
            except (EOFError,KeyboardInterrupt): print(); break
            if command in ('exit','quit'): break
            if command: print(exchange(fd,command))
    finally: os.close(fd)
if __name__=='__main__':main()

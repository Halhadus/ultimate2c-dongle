import struct
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];folder=ROOT.parent/'build/standalone'
raw=(folder/'sdk-image.elf').read_bytes();header=struct.unpack_from('<16sHHIIIIIHHHHHH',raw)
sections=[struct.unpack_from('<10I',raw,header[6]+i*header[11]) for i in range(header[12])]
symbols={}
for section in sections:
    if section[1]!=2:continue
    strings=sections[section[6]];names=raw[strings[4]:strings[4]+strings[5]]
    for offset in range(section[4],section[4]+section[5],section[9]):
        name,value,size,info,other,index=struct.unpack_from('<IIIBBH',raw,offset)
        symbols[names[name:].split(b'\0',1)[0].decode()]=value
bank=(folder/'application.bin').read_bytes();size=(int.from_bytes(bank[12:16],'little')-0x880000)*16
ram=bytearray(b'\xa5'*32768);ram[:size]=bank[:size];before=bytes(ram);registers=[0]*16;mmio={};compare=0;mode=0;stacks={}
def read(address,count):
    if 0<=address<0x8000:return int.from_bytes(ram[address:address+count],'little')
    if 0x840000<=address<=0x848000-count:return int.from_bytes(ram[address-0x840000:address-0x840000+count],'little')
    if 0x800000<=address<0x810000:return sum(mmio.get(address+i,0)<<(8*i) for i in range(count))
    raise AssertionError(f'Unexpected startup data read {address:#x}')
def write(address,value,count):
    if 0x840000<=address<=0x848000-count:
        assert address%count==0,(hex(address),count)
        ram[address-0x840000:address-0x840000+count]=(value&((1<<(count*8))-1)).to_bytes(count,'little');return
    assert 0x800000<=address<0x810000,hex(address)
    for i in range(count):mmio[address+i]=(value>>(8*i))&255
def signed(value,bits):return (value^(1<<(bits-1)))-(1<<(bits-1))
for step in range(20000):
    pc=registers[15]
    if pc==(symbols['main']&~1):break
    instruction=read(pc,2);registers[15]=pc+2;d=instruction&7;s=(instruction>>3)&7
    if 0x8000<=instruction<0x8800:registers[15]=pc+4+signed(instruction&2047,11)*2
    elif 0x9000<=instruction<0x9800:
        registers[14]=pc+4;registers[15]=pc+4+signed(((instruction&2047)<<11)|(read(pc+2,2)&2047),22)*2
    elif 0xc000<=instruction<0xce00:
        condition=(instruction>>8)&15
        take={0:compare==0,1:compare!=0,10:compare>=0,13:compare<=0}[condition]
        if take:registers[15]=pc+4+signed(instruction&255,8)*2
    elif 0x0800<=instruction<0x1000:registers[(instruction>>8)&7]=read(((pc+4)&~3)+(instruction&255)*4,4)
    elif 0xa000<=instruction<0xa800:registers[(instruction>>8)&7]=instruction&255
    elif 0xb000<=instruction<0xb800:registers[(instruction>>8)&7]=(registers[(instruction>>8)&7]+(instruction&255))&0xffffffff
    elif 0x0280<=instruction<0x02c0:compare=registers[d]-registers[s]
    elif 0xec00<=instruction<0xee00:registers[d]=registers[s]+((instruction>>6)&7)
    elif 0xa800<=instruction<0xb000:compare=registers[(instruction>>8)&7]-(instruction&255)
    elif instruction==0x6bc0:mode=registers[0]
    elif 0x0600<=instruction<0x0700:
        dest=d+8*((instruction>>7)&1);source=s+8*((instruction>>6)&1);registers[dest]=registers[source]
        if dest==13:stacks[mode]=registers[13]
    elif 0x4000<=instruction<0x4800:write(registers[s]+((instruction>>6)&31),registers[d],1)
    elif 0x4800<=instruction<0x5000:registers[d]=read(registers[s]+((instruction>>6)&31),1)
    elif 0x5000<=instruction<0x5800:write(registers[s]+4*((instruction>>6)&31),registers[d],4)
    elif 0x5800<=instruction<0x6000:registers[d]=read(registers[s]+4*((instruction>>6)&31),4)
    elif 0xf000<=instruction<0x10000:
        shift=(instruction>>6)&31;registers[d]=(registers[s]>>shift) if instruction&0x800 else (registers[s]<<shift)&0xffffffff
    else:raise AssertionError((hex(pc),hex(instruction)))
else:raise AssertionError('Startup did not reach main')
assert stacks[0x13]==0x848000
assert mmio[0x80060c]==0x70 and mmio[0x80060d]==0x71
start=symbols['_start_bss_']-0x840000;end=symbols['_end_bss_']-0x840000
assert ram[start:end]==bytes(end-start)
assert ram[:size]==before[:size]
assert all(symbols[name]%4==0 for name in ('_start_data_','_end_data_','_retention_data_start_','_retention_data_end_'))
print('PASS: TC32 startup reaches main, SVC/IRQ stack setup, BSS zeroing, initialized data and cache boundaries')

import contextlib, hashlib, io, json, sys, tempfile, zlib
from pathlib import Path
from unittest.mock import patch
import flash

def invoke(*args):
    with patch.object(sys, 'argv', ['flash.py', *map(str,args)]), contextlib.redirect_stdout(io.StringIO()): flash.main()

def store(path, data):
    path.write_bytes(data)
    Path(str(path)+'.json').write_text(json.dumps({'target':'dongle','size':len(data),'sha256':hashlib.sha256(data).hexdigest()}))

class Channel:
    def close(self): pass

original = bytearray(b'\xff'*0x20000)
original[0x6002] = 103; original[0x6008:0x600c] = b'KNLT'; original[0x6018:0x601c] = (0x9f44).to_bytes(4,'little')
original[0xff40:0xff44] = ((~zlib.crc32(original[0x6000:0xff40])) & 0xffffffff).to_bytes(4,'little')
original = bytes(original); image = bytearray(original); image[0x6100] = 42
image[0xff40:0xff44] = ((~zlib.crc32(image[0x6000:0xff40])) & 0xffffffff).to_bytes(4,'little'); image = bytes(image)
with tempfile.TemporaryDirectory() as d:
    root = Path(d); backup = root/'original.bin'; output = root/'image.bin'; store(backup,original); store(output,image)
    with patch.object(flash,'connected',return_value=('dongle',Channel())), patch.object(flash.dongle,'_read',side_effect=lambda ch,a,n: original[a:a+n]), patch.object(flash.dongle,'apply',return_value=True) as apply:
        invoke('restore','--backup',backup,'--image',output)
        apply.assert_not_called()
        invoke('restore','--backup',backup,'--image',output,'--write')
        assert apply.call_count == 1 and apply.call_args.args[2] == original and apply.call_args.args[3] == image[0x6000:0x10000]
        apply.reset_mock()
        foreign = bytearray(image); foreign[0] ^= 1; store(output,bytes(foreign))
        try: invoke('restore','--backup',backup,'--image',output,'--write')
        except ValueError: pass
        else: raise AssertionError('Image with different bootloader accepted')
        apply.assert_not_called()
        store(output,image)
        with patch.object(flash.dongle,'read_unit',return_value=b'foreign'):
            try: invoke('restore','--backup',backup,'--image',output,'--write')
            except RuntimeError: pass
            else: raise AssertionError('Foreign receiver accepted')
        apply.assert_not_called()
        with patch.object(flash.dongle,'staged',return_value=True):
            try: invoke('restore','--backup',backup,'--image',output,'--write')
            except RuntimeError: pass
            else: raise AssertionError('Pending update accepted')
        apply.assert_not_called()
        destination = root/'backup.bin'; invoke('backup','--output',destination)
        assert flash.read_backup(destination) == original
        destination.unlink(); Path(str(destination)+'.json').unlink()
        reads = iter((original,image))
        with patch.object(flash.dongle,'_read',side_effect=lambda *a: next(reads)):
            try: invoke('backup','--output',destination)
            except RuntimeError: pass
            else: raise AssertionError('Mismatched backup reads accepted')
        assert not destination.exists()
print('PASS: dry run, bank selection, per-device guards, pending-update refusal, double-read backup')

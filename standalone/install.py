#!/usr/bin/env python3
import argparse, hashlib, json, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent; REPO=ROOT.parent
sys.path.insert(0,str(REPO/'tools'))
import flash

def main():
    p=argparse.ArgumentParser(); p.add_argument('--backup',type=Path,required=True); p.add_argument('--application',type=Path,default=REPO/'build/standalone/application.bin'); p.add_argument('--write',action='store_true'); a=p.parse_args()
    original=flash.read_backup(a.backup.expanduser()); bank=a.application.read_bytes(); flash.validate_bank(bank)
    if bank[0x9f00:0x9f08]!=b'U2CLAB1\0': raise ValueError('Expected a standalone Lab application')
    manifest=json.loads(a.application.with_name('manifest.json').read_text())
    if hashlib.sha256(bank).hexdigest()!=manifest['application_sha256']: raise ValueError('Build manifest mismatch')
    image=original[:0x6000]+bank+original[0x10000:]
    out=a.application.with_name('device.bin'); out.write_bytes(image); out.chmod(0o600)
    Path(str(out)+'.json').write_text(json.dumps({'target':'dongle','size':len(image),'sha256':hashlib.sha256(image).hexdigest()},indent=2)+'\n')
    sys.argv=['flash.py','restore','--backup',str(a.backup.expanduser()),'--image',str(out)]+(['--write'] if a.write else [])
    flash.main()

if __name__=='__main__': main()

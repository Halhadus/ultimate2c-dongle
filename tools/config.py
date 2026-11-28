import os, shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SDK = Path(os.environ.get('U2C_SDK', ROOT/'deps/tc_platform_sdk')).expanduser().resolve()
_gcc = shutil.which('tc32-elf-gcc')
TC = Path(os.environ.get('U2C_TC', Path(_gcc).parent if _gcc else ROOT/'deps/tc32/bin')).expanduser().resolve()

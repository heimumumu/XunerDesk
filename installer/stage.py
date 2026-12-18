"""Stage an allowlisted offline build. Run with the working x64 CPython 3.11 environment."""
import argparse
import hashlib
import importlib.metadata as meta
import json
from pathlib import Path
import shutil
import sys
from packaging.requirements import Requirement

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from PIL import Image, ImageDraw
from build_checks import inspect_build

FILES = """agent_hook agent_panel agent_sync choreography desktop_ui device dsh_setup
feeds local_art pack_screen test_agent_sync music_cloud music_link screen_art usage_guide visual winmedia work_time wireless wireless_ui xuner""".split()


def copy(src, dest):
    dest.parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(src,dest)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def dependencies(dest):
    # Resolve the distributions already used on this machine, never copy whole site-packages.
    todo = [Requirement(x) for x in (ROOT/'requirements.txt').read_text().splitlines() if x.strip()]
    todo.append(Requirement("esptool==5.6.0"))
    seen = set()
    versions = {}
    while todo:
        req = todo.pop()
        dist = meta.distribution(req.name)
        key = dist.name.lower().replace('_','-')
        if (key,tuple(sorted(req.extras))) in seen:
            continue
        seen.add((key,tuple(sorted(req.extras))))
        if req.specifier and not req.specifier.contains(dist.version,prereleases=True):
            raise ValueError(f'{req} requires a different version, found {dist.version}')
        for spec in dist.requires or []:
            dep = Requirement(spec)
            if not dep.marker or any(dep.marker.evaluate({'extra':e}) for e in req.extras or ['']):
                todo.append(dep)
        if key in versions:
            continue
        versions[key] = dist.version
        if not dist.files:
            raise RuntimeError('Missing wheel file list for '+key)
        for file in dist.files:
            name = Path(file)
            if (name.is_absolute() or '..' in name.parts or
                set(name.parts) & {'__pycache__','test','tests','testing_data'} or
                name.suffix in ('.pyc','.pyi','.pdb','.lib','.a') or
                name.name in ('direct_url.json','RECORD','INSTALLER','REQUESTED')):
                continue
            if name.suffix=='.pyd' and '.cp312-' in name.name:
                raise ValueError('Wrong architecture: '+str(name))
            copy(dist.locate_file(file),dest/name)
    (dest.parent.parent/'versions.json').write_text(json.dumps(versions,indent=2,sort_keys=True))


def stage(args):
    if sys.version_info[:2]!=(3,11) or sys.maxsize<2**32:
        raise RuntimeError('Use Windows CPython 3.11 x64')
    out = args.out.resolve()
    out.mkdir(parents=True,exist_ok=False)
    rt = out/'runtime'
    python = Path(sys.base_prefix)
    for name in ('python.exe','pythonw.exe','python311.dll','python3.dll','vcruntime140.dll','vcruntime140_1.dll','LICENSE.txt'):
        copy(python/name,rt/name)
    for name in ('DLLs','tcl','Lib'):
        shutil.copytree(python/name,rt/name,ignore=shutil.ignore_patterns(
            'site-packages','__pycache__','*.pyc','*.pdb','*.lib','test','tests','idlelib',
            'ensurepip','turtledemo','venv','sitecustomize.py','usercustomize.py'))
    (rt/'python311._pth').write_text('..\n.\nLib\nDLLs\nLib\\site-packages\n',encoding='ascii')
    dependencies(rt/'Lib/site-packages')
    for name in FILES:
        copy(ROOT/(name+'.py'),out/(name+'.py'))
    for name in ['index.mjs','package.json']:
        copy(ROOT/'dsh-xuner'/name,out/'dsh-xuner'/name)
    for name in ['screen_setup.py','launch.py']:
        copy(ROOT/'installer'/name,out/name)
    # No local media is read or copied by the distribution builder.
    copy(ROOT/'动画'/'放入动画说明.txt',out/'动画'/'放入动画说明.txt')
    icon=Image.new('RGBA',(256,256),'#21101a')
    draw=ImageDraw.Draw(icon)
    draw.polygon([(128,12),(244,128),(128,244),(12,128)],fill='#6e2336',outline='#edb47a',width=7)
    for i,h in enumerate([30,66,108,66,30]):
        x=76+i*26
        draw.rounded_rectangle((x-7,128-h//2,x+7,128+h//2),radius=6,
                               fill='#ffecb8' if i%2==0 else '#ff8196')
    icon.convert('RGB').resize((110,110), Image.Resampling.LANCZOS).save(out/'badge.bmp')
    icon.save(out/'xuner.ico',sizes=[(n,n) for n in (16,24,32,48,64,128,256)])
    image = inspect_build(args.build.resolve(), args.assets, ROOT)
    if digest(image)!=args.app_hash.lower() or digest(args.assets)!=args.assets_hash.lower():
        raise ValueError('Incorrect release or asset partition')
    fw=out/'firmware'
    for src,name in [(image,'app.bin'),(args.assets,'screen_assets.bin'),
                     (args.build/'bootloader/bootloader.bin','bootloader.bin'),
                     (args.build/'partition_table/partition-table.bin','partition-table.bin')]:
        copy(src,fw/name)
    hashes={p.name:digest(p) for p in fw.glob('*.bin')}
    if hashes['bootloader.bin']!=args.boot_hash.lower():
        raise RuntimeError('Unexpected bootloader')
    (fw/'checksums.json').write_text(json.dumps(hashes,sort_keys=True))
    if digest(args.esp_source)!='33c1907f45513240d04057b93857b1e1b155396dc41d96cf2ae4cb7aabaa782c':
        raise RuntimeError('Unexpected esptool source archive')
    copy(args.esp_source,out/'licenses/esptool-5.6.0-source.tar.gz')
    copy(ROOT/'firmware/vendor/XPowersLib/LICENSE',out/'licenses/XPowersLib.txt')
    copy(ROOT/'firmware/vendor/WAVESHARE_LICENSE',out/'licenses/Apache-2.0.txt')
    copy(ROOT/'THIRD_PARTY.md',out/'licenses/THIRD_PARTY.md')
    print('Staged', out, len(list(out.rglob('*'))), 'entries')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    for n in ('out','build','assets','esp-source'):
        parser.add_argument('--'+n,type=Path,required=True)
    for n in ('app-hash','boot-hash','assets-hash'):
        parser.add_argument('--'+n, required=True)
    stage(parser.parse_args())

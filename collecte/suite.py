"""Fresh copy for the second sweep. An early request does no network or disk writes."""
from pathlib import Path
import os, sys, subprocess, shutil
sys.dont_write_bytecode=True
from capture import gate,clock,digest,check
from controle import offline,read,enforce

def main():
    root=Path(__file__).resolve().parent
    os.chdir(root)
    if len(sys.argv)!=2 or sys.argv[1] not in ('--check','--collect'):
        raise SystemExit('suite.py --check | --collect')
    enforce('SHA256SUMS')
    offline()
    first=read('vague1/bilan.json')
    print('UTC not before',first['not_before'],flush=True)
    if sys.argv[1]=='--check': return
    try: gate(first['requests'],clock())
    except ValueError as exc:
        print(str(exc),file=sys.stderr)
        raise SystemExit(3)
    target=root.parent/'FITEC_V52_travail'
    target.mkdir(mode=0o700,exist_ok=False)
    for record in Path('SHA256SUMS').read_text().splitlines():
        sha,name=record.split('  ',1)
        p=Path(name)
        check(not p.is_absolute() and '..' not in p.parts and not p.is_symlink(),'unsafe path')
        dest=target/p
        dest.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(p,dest)
        check(digest(dest.read_bytes())==sha,'copy integrity')
    shutil.copyfile('SHA256SUMS',target/'V51_avant.sha256')
    print(target,flush=True)
    with (target/'sortie.log').open('x') as out:
        for script in ('capture.py','controle.py'):
            proc=subprocess.run([sys.executable,'-B',script,'--second'],cwd=target,stdout=out,stderr=subprocess.STDOUT)
            print(script,'exit',proc.returncode,file=out,flush=True)
            if proc.returncode:
                raise SystemExit('Interrupted. Preserve the working copy and inspect sortie.log.')
    result=read(target/'comparaison.json')
    print('interval_s',result['gap_seconds'],'unique',result['hours_unique'],'conflicts',len(result['conflicts']))
    with (target/'SHA256SUMS').open('x') as out:
        for p in sorted(target.rglob('*')):
            if p.is_file() and p.name!='SHA256SUMS':
                print(digest(p.read_bytes()),p.relative_to(target),sep='  ',file=out)
    os.chdir(target)
    enforce('SHA256SUMS')
    print('Compare timestamps, headers, conflicts and missing fields before the qualification decision.')
if __name__=='__main__': main()

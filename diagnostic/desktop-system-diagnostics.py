#!/usr/bin/env python3
"""Local Linux desktop, browser process CPU and thermal observations; no interaction."""
import argparse
import collections
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import time

BROWSERS = frozenset(('msedge', 'microsoft-edge', 'chrome', 'chromium', 'chromium-browse'))
MAX_PROCESSES = 8192
MAX_SENSORS = 256

def read_small(path, limit=4096):
    with path.open('rb') as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError('READ_LIMIT')
    return data.decode('utf-8').strip()

def parse_proc_stat(raw, pid):
    left = raw.index('(')
    right = raw.rindex(')')
    if int(raw[:left].strip()) != pid or right <= left:
        raise ValueError('INVALID_STAT')
    name = raw[left+1:right]
    fields = raw[right+1:].split()
    if len(fields) < 20:
        raise ValueError('SHORT_STAT')
    ppid, user, system, started = (int(fields[i]) for i in (1,11,12,19))
    if min(ppid,user,system,started) < 0:
        raise ValueError('NEGATIVE_COUNTER')
    return name, ppid, user+system, started

def sample(proc=Path('/proc'), uid=None):
    uid = os.getuid() if uid is None else uid
    rows = {}
    counts = collections.Counter()
    for entry in proc.iterdir():
        if not entry.name.isascii() or not entry.name.isdecimal():
            continue
        counts['enumerated'] += 1
        if counts['enumerated'] > MAX_PROCESSES:
            counts['limit'] += 1
            break
        try:
            if entry.stat().st_uid != uid:
                counts['other_uid'] += 1
                continue
            pid = int(entry.name)
            name, ppid, ticks, start = parse_proc_stat(read_small(entry/'stat'), pid)
            if name in BROWSERS:
                rows[pid] = (name, ppid, ticks, start)
        except FileNotFoundError:
            counts['vanished'] += 1
        except PermissionError:
            counts['inaccessible'] += 1
        except (OSError, ValueError, IndexError):
            counts['invalid'] += 1
    return rows, dict(counts)

def cpu_delta(before, after, hz, seconds):
    if hz <= 0 or seconds <= 0:
        raise ValueError('INVALID_INTERVAL')
    rows = []
    dropped = collections.Counter()
    for pid, (name, ppid, ticks, start) in after.items():
        old = before.get(pid)
        if old is None or old[3] != start or old[0] != name:
            dropped['new_or_reused'] += 1
            continue
        if ticks < old[2]:
            dropped['counter_regression'] += 1
            continue
        rows.append({'pid':pid,'ppid':ppid,'name':name,
                     'cpuOneCorePercent':round((ticks-old[2])*100/(hz*seconds),2)})
    dropped['exited'] = len(before.keys()-after.keys())
    rows.sort(key=lambda row:(-row['cpuOneCorePercent'],row['pid']))
    return {'matchedProcesses':len(rows),'top':rows[:20],
            'totalOneCorePercent':round(sum(r['cpuOneCorePercent'] for r in rows),2),
            'dropped':dict(dropped)}

def cpu(interval):
    t0=time.monotonic()
    a,ac=sample()
    t1=time.monotonic()
    time.sleep(interval)
    t2=time.monotonic()
    b,bc=sample()
    t3=time.monotonic()
    elapsed=(t2+t3-t0-t1)/2
    result=cpu_delta(a,b,os.sysconf('SC_CLK_TCK'),elapsed)
    partial=any(c.get(k,0) for c in (ac,bc) for k in ('inaccessible','invalid','limit','vanished'))
    partial=partial or any(result['dropped'].values())
    result.update(sampledSeconds=round(elapsed,3), beforeCounts=ac, afterCounts=bc,
                  scope='current-uid-exact-browser-comm', status='partial' if partial else
                  'complete' if result['matchedProcesses'] else 'no_data')
    return result

def thermal(sys=Path('/sys')):
    readings=[]
    unavailable=0
    truncated=False
    for family, pattern in (('thermal','class/thermal/thermal_zone*/temp'),
                            ('hwmon','class/hwmon/hwmon*/temp*_input')):
        for path in sys.glob(pattern):
            if len(readings)+unavailable >= MAX_SENSORS:
                truncated=True
                break
            try:
                raw=read_small(path,64)
                if not re.fullmatch(r'-?\d{1,9}',raw):
                    raise ValueError('INVALID_TEMPERATURE')
                value=int(raw)/1000
                if not -273.15<=value<=1000:
                    raise ValueError('INVALID_TEMPERATURE')
                readings.append({'family':family,'sensor':path.parent.name+'/'+path.name,
                                 'celsius':value})
            except (OSError,ValueError):
                unavailable+=1
    return {'status':'partial' if unavailable or truncated else 'complete' if readings else 'no_data',
            'readings':readings,'unavailable':unavailable,'truncated':truncated}

def command(*argv):
    try:
        r=subprocess.run(argv, env={'PATH':'/usr/bin:/bin','LANG':'C','LC_ALL':'C'},
                         capture_output=True, timeout=5)
        if r.returncode or r.stderr or len(r.stdout)>65536:
            return None
        return r.stdout.decode('utf-8')
    except (OSError,subprocess.SubprocessError,UnicodeError):
        return None

def desktop():
    # No command-line, title, URL, input-device identifiers or user-session contents.
    sessions=command('/usr/bin/loginctl','list-sessions','--no-legend','--no-pager')
    listeners=command('/usr/bin/ss','-H','-ltn','( sport = :3389 or sport = :3390 )')
    services={}
    for unit in ('display-manager.service','gnome-remote-desktop.service','xrdp.service'):
        raw=command('/usr/bin/systemctl','show',unit,'--no-pager',
                    '--property=LoadState,ActiveState,SubState')
        values=dict(line.split('=',1) for line in raw.splitlines() if '=' in line) if raw is not None else {}
        valid={k:values[k] for k in ('LoadState','ActiveState','SubState')
               if k in values and re.fullmatch(r'[a-z-]{1,32}',values[k])}
        services[unit]=valid if len(valid)==3 else None
    counts=None if listeners is None else {'3389':0,'3390':0}
    if counts is not None:
        for line in listeners.splitlines():
            fields=line.split()
            if len(fields)<5 or fields[3].rsplit(':',1)[-1] not in counts:
                counts=None
                break
            counts[fields[3].rsplit(':',1)[-1]]+=1
    st='partial' if sessions is None or counts is None or any(v is None for v in services.values()) else 'complete'
    return {'status':st,'sessionCount':None if sessions is None else len(sessions.splitlines()),
            'rdpListenerCounts':counts,'systemServices':services,
            'userSessionServiceVerified':False,'visibilityVerified':False}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--interval',type=float,default=2)
    args=parser.parse_args()
    if not 0.25<=args.interval<=5:
        parser.error('interval must be between 0.25 and 5 seconds')
    if not os.path.isdir('/proc') or os.uname().sysname!='Linux':
        raise SystemExit('LINUX_REQUIRED')
    data={}
    for name,fn in [('cpu',lambda:cpu(args.interval)),('thermal',thermal),('desktop',desktop)]:
        try:data[name]=fn()
        except (OSError,ValueError):data[name]={'status':'unavailable'}
    print(json.dumps({'scope':'local-observation-only','writesPerformed':False,
                      'executionAuthorized':False,'data':data},indent=2))
    return 2 if any(x['status'] in ('partial','unavailable') for x in data.values()) else 0

if __name__=='__main__':
    raise SystemExit(main())

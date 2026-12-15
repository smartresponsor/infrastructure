#!/usr/bin/env python3
"""Run trusted qualification code against a new private PostgreSQL cluster."""
import argparse
import json
import os
from pathlib import Path
import pwd
import shlex
import stat
import subprocess
import tempfile

PG=Path('/usr/lib/postgresql/16/bin')
DB='cmcp_test_eng28_private'
PORT='55432'

def need(ok,code):
    if not ok:raise ValueError(code)

def run(args,env,timeout=60,capture=True):
    return subprocess.run([str(x) for x in args],env=env,check=True,
                          text=True,timeout=timeout,capture_output=capture)

def qualify(parent,command,timeout):
    need(os.geteuid()!=0,'NONROOT_REQUIRED')
    need(parent.is_absolute() and parent.resolve(strict=True)==parent and parent.is_dir(),'PHYSICAL_PARENT')
    need(bool(command) and 1<=timeout<=600,'COMMAND_POLICY')
    for name in ('initdb','pg_ctl','psql','createdb'):
        p=PG/name;s=p.stat()
        need(p.resolve()==p and stat.S_ISREG(s.st_mode) and s.st_uid==0 and not s.st_mode&0o022,'PG_BINARY_POLICY')
    root=Path(tempfile.mkdtemp(prefix='.pgq.',dir=parent))
    root.chmod(0o700)
    data=root/'data';sock=root/'socket';sock.mkdir(mode=0o700)
    home=root/'home';home.mkdir(mode=0o700)
    user=pwd.getpwuid(os.geteuid()).pw_name
    need(len(os.fsencode(sock))+len('/.s.PGSQL.55432')<104,'SOCKET_PATH_LIMIT')
    env={'PATH':'/usr/bin:/bin','HOME':str(home),'LANG':'C.UTF-8','PGHOST':str(sock),
         'PGPORT':PORT,'PGUSER':user,'PGDATABASE':DB,'PGCONNECT_TIMEOUT':'3'}
    print('PRIVATE_PG_ROOT '+str(root),flush=True)
    started=False
    try:
        run([PG/'initdb','-D',data,'--auth-local=peer','--auth-host=reject','--no-locale','--encoding=UTF8','--username',user],env)
        options=['-c','listen_addresses=','-c','unix_socket_directories='+str(sock),'-c','unix_socket_permissions=0700','-p',PORT,
                 '-c','fsync=on','-c','statement_timeout=15000','-c','lock_timeout=5000']
        # pg_ctl passes -o through a shell: quote every option individually.
        started=True
        run([PG/'pg_ctl','-D',data,'-l',root/'server.log','-w','-t','30','-o',shlex.join(options),'start'],env)
        run([PG/'createdb','-h',sock,'-p',PORT,'-U',user,'--maintenance-db=postgres',DB],env)
        sql="SELECT current_database(),current_user,(pg_control_system()).system_identifier,inet_server_addr() IS NULL,current_setting('listen_addresses'),current_setting('unix_socket_directories'),(SELECT count(*) FROM pg_tables WHERE schemaname='public')"
        fields=run([PG/'psql','-X','-A','-t','-F','|','-v','ON_ERROR_STOP=1','-c',sql],env).stdout.strip().split('|')
        need(len(fields)==7 and fields[:2]==[DB,user] and fields[2].isdigit() and fields[3:] == ['t','',str(sock),'0'],'PRIVATE_CLUSTER_IDENTITY')
        env.update(ENG28_TEST_DB_NAME=DB,ENG28_TEST_DB_CLUSTER=fields[2],ENG28_TEST_SOCKET=str(sock),
                   ENG28_TEST_DB_USER=user,ENG28_TEST_DB_PORT=PORT)
        result=run(command,env,timeout,capture=False)
        print(json.dumps(dict(status='PRIVATE_POSTGRES_QUALIFICATION_PASS',database=DB,
            cluster=fields[2],unixSocketOnly=True,initialPublicTables=0,commandExit=result.returncode,
            productionDatabaseVerified=False,rollbackAuthorized=False,activationAuthorized=False)),flush=True)
    finally:
        if started:
            # Stop only the cluster created by this invocation. Preserve logs/data.
            if (data/'postmaster.pid').exists():
                run([PG/'pg_ctl','-D',data,'-w','-t','30','-m','fast','stop'],env)
            need(not (data/'postmaster.pid').exists(),'PRIVATE_CLUSTER_STILL_RUNNING')
            print('PRIVATE_PG_STOPPED',flush=True)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--parent',type=Path,required=True)
    p.add_argument('--timeout',type=int,default=90)
    p.add_argument('command',nargs=argparse.REMAINDER)
    a=p.parse_args()
    try:
        qualify(a.parent,a.command[1:] if a.command[:1]==['--'] else a.command,a.timeout)
        return 0
    except (OSError,ValueError,subprocess.SubprocessError) as e:
        print(json.dumps(dict(status='PRIVATE_POSTGRES_QUALIFICATION_BLOCKED',reason=type(e).__name__,activationAuthorized=False)))
        return 2
if __name__=='__main__':raise SystemExit(main())

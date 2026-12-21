"""Run a bounded, resumable film batch with a single writer and durable state."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from render_cache import atomic_bytes


class Paused(RuntimeError):
    pass


def preflight(args):
    for executable in ('ffmpeg',):
        if not shutil.which(executable):raise FileNotFoundError(executable)
    for name in ('converter.pth','config.json'):
        if not (args.model_dir/name).is_file():raise FileNotFoundError(args.model_dir/name)
    import importlib.machinery
    for package in ('torch','numpy','scipy','parselmouth','openvoice'):
        if importlib.machinery.PathFinder.find_spec(package,[str(args.workspace/'lib'),str(args.model_dir),*sys.path]) is None:raise ImportError(f'Нет зависимости {package}')
    config=json.loads((args.workspace/'film/voices.json').read_text())
    for profile in config['voices'].values():
        if profile.get('reference') and not (args.workspace/'film'/profile['reference']).is_file():
            raise FileNotFoundError(args.workspace/'film'/profile['reference'])
        if not profile.get('reference') and profile.get('speaker')!='random' and not (args.workspace/'ru.pt').is_file():
            raise FileNotFoundError(args.workspace/'ru.pt')
    for chapter in getattr(args,'pending',range(args.first,args.last+1)):
        folder=args.workspace/('voices600' if chapter<=600 else 'trial')
        rows=json.loads((folder/f'{chapter}.json').read_text())
        if not rows or any(len(row)!=3 or not row[2] for row in rows):raise ValueError(f'Некорректный сценарий {chapter}')
        if chapter<=600:
            if len(json.loads((folder/f'{chapter}.times').read_text()))!=len(rows):raise ValueError(f'Таймкоды {chapter}')
        else:
            for index in range(len(rows)):
                if not (folder/f'{chapter}-{index}.pcm').is_file():raise FileNotFoundError(folder/f'{chapter}-{index}.pcm')
        if not (args.workspace/f'shelf/public/{chapter}.mp3').is_file():raise FileNotFoundError(f'Исходное аудио {chapter}')
    if not args.render_only:
        for path in (args.reader_key,args.wrangler):
            if not path.is_file():raise FileNotFoundError(path)
        if not shutil.which('gh'):raise FileNotFoundError('gh')


def run_job(args,validate=preflight):
    args.output.mkdir(parents=True,exist_ok=True)
    resume_path=args.output/'job-state.json'
    state_path=args.output/('job-check.json' if args.check else 'job-state.json')
    with (args.output/'.job.lock').open('a+') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise RuntimeError('В этой папке уже запущено задание')
        lock.seek(0);lock.truncate();lock.write(str(os.getpid()));lock.flush()
        completed=[]
        if args.resume and resume_path.exists():
            old=json.loads(resume_path.read_text())
            moved=old.get('workspace') not in (None,str(args.workspace)) and not getattr(args,'relocate',False)
            if moved or old.get('range') not in (None,[args.first,args.last]) or old.get('render_only',args.render_only)!=args.render_only:
                raise ValueError('Диапазон или рабочая папка отличаются от сохранённого задания')
            completed=old.get('completed',[]) if isinstance(old.get('completed',[]),list) else []
        child=None
        chapter=None
        def state(status,**extra):
            atomic_bytes(state_path,(json.dumps({'status':status,'chapter':chapter,'completed':completed,
                'range':[args.first,args.last],'workspace':str(args.workspace),'render_only':args.render_only,'updated':time.time(),**extra},ensure_ascii=False,indent=2)+'\n').encode())
        def stop(signum,frame):
            for sig in (signal.SIGINT,signal.SIGTERM):signal.signal(sig,signal.SIG_IGN)
            raise Paused(f'Получен сигнал {signum}')
        previous={sig:signal.signal(sig,stop) for sig in (signal.SIGINT,signal.SIGTERM)}
        def execute(command,timeout,log):
            nonlocal child
            child=subprocess.Popen(command,cwd=args.model_dir,env=environment,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
            try:
                code=child.wait(timeout=timeout)
                if code:raise RuntimeError(f'Процесс завершился с кодом {code}. Лог {log.name}')
            finally:
                if child.poll() is None:
                    try:os.killpg(child.pid,signal.SIGTERM)
                    except ProcessLookupError:pass
                    try:child.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        os.killpg(child.pid,signal.SIGKILL);child.wait()
                child=None
        environment=os.environ.copy()
        environment.update(AUDIO_WORKSPACE=str(args.workspace),AUDIO_OUTPUT=str(args.output),OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1')
        environment['PYTHONPATH']=os.pathsep.join([str(args.workspace/'lib'),str(args.model_dir),environment.get('PYTHONPATH','')])
        try:
            if args.resume and not args.render_only:
                for number in range(args.first,args.last+1):
                    if number not in completed and (args.output/f'{number}.published').is_file():completed.append(number)
            args.pending=[number for number in range(args.first,args.last+1) if number not in completed]
            if not args.pending and not args.check:state('complete');return
            state('checking')
            validate(args)
            if args.check:state('checked');return
            for chapter in range(args.first,args.last+1):
                if args.resume and chapter in completed:continue
                if args.resume and not args.render_only and (args.output/f'{chapter}.published').is_file():
                    completed.append(chapter);continue
                for attempt in range(1,args.attempts+1):
                    try:
                        with (args.output/f'{chapter}.log').open('a') as log:
                            state('rendering',attempt=attempt)
                            execute([sys.executable,'-u',str(args.renderer),str(chapter)],args.render_timeout,log)
                            if not args.render_only:
                                state('publishing',attempt=attempt)
                                execute([sys.executable,'-u',str(args.publisher),str(chapter),'--repo-dir',str(args.repo_dir),
                                    '--audio-dir',str(args.output),'--wrangler',str(args.wrangler),'--reader-key-file',str(args.reader_key),
                                    '--extra-assets-dir',str(args.workspace/'shelf/public')],args.publish_timeout,log)
                        break
                    except (RuntimeError,subprocess.TimeoutExpired) as error:
                        state('retry',attempt=attempt,error=str(error))
                        if attempt==args.attempts:raise
                completed.append(chapter)
                state('chapter-complete')
            state('complete')
        except (Paused,KeyboardInterrupt) as error:
            state('paused',error=str(error))
            raise
        except Exception as error:
            state('error',error=str(error))
            raise
        finally:
            for sig,handler in previous.items():signal.signal(sig,handler)


def arguments():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace',type=Path,default=Path(os.environ.get('AUDIO_WORKSPACE','/workspace/work')))
    parser.add_argument('--from-chapter',dest='first',type=int,default=500)
    parser.add_argument('--to-chapter',dest='last',type=int,default=605)
    parser.add_argument('--output',type=Path)
    parser.add_argument('--model-dir',type=Path)
    parser.add_argument('--repo-dir',type=Path,default=Path(__file__).resolve().parents[2])
    parser.add_argument('--renderer',type=Path,default=Path(__file__).with_name('film_batch.py'))
    parser.add_argument('--publisher',type=Path,default=Path(__file__).with_name('publish-film.py'))
    parser.add_argument('--wrangler',type=Path)
    parser.add_argument('--reader-key',type=Path)
    parser.add_argument('--resume',action='store_true')
    parser.add_argument('--relocate',action='store_true',help='Продолжить скопированное задание в другой рабочей папке')
    parser.add_argument('--render-only',action='store_true')
    parser.add_argument('--check',action='store_true')
    parser.add_argument('--attempts',type=int,default=3)
    parser.add_argument('--render-timeout',type=float,default=7200)
    parser.add_argument('--publish-timeout',type=float,default=900)
    args=parser.parse_args()
    if args.relocate and not args.resume:parser.error('--relocate требует --resume')
    if not 500<=args.first<=args.last<=605 or min(args.render_timeout,args.publish_timeout)<=0 or args.attempts<1:parser.error('Неверный диапазон, число попыток или таймаут')
    args.workspace=args.workspace.resolve();args.repo_dir=args.repo_dir.resolve()
    args.output=(args.output or args.workspace/'film-output').resolve()
    args.model_dir=(args.model_dir or args.workspace/'castref').resolve()
    args.reader_key=(args.reader_key or args.workspace/'owner.key').resolve()
    args.wrangler=(args.wrangler or args.repo_dir/'node_modules/.bin/wrangler').resolve()
    args.renderer=args.renderer.resolve();args.publisher=args.publisher.resolve()
    return args


if __name__=='__main__':
    try:run_job(arguments())
    except (Paused,KeyboardInterrupt):sys.exit(130)

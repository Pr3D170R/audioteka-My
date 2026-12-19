from rendertext import *
def write(n,roles):
 needed={i for i,p in speak(n)}
 if needed!=roles.keys():
  print(n,'missing',needed-roles.keys(),'extra',roles.keys()-needed);return
 out=list(rows(n,roles))
 path=Path(f'voices600/{n}.json')
 tmp=path.with_suffix('.tmp')
 tmp.write_text(json.dumps(out,ensure_ascii=False))
 tmp.replace(path)
if __name__=='__main__':
 for line in open('voices600/cast'):
  n,*groups=line.split()
  roles={int(i):g[0] for g in groups for i in g[1:].split(',')}
  write(int(n),roles)

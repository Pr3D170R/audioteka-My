import re,sys
def dialogue(x):
 x=" ".join(x.split())
 if re.match('^[-—–]',x):return x[1:].strip()
 if re.search(': [—–-] ',x):return re.split(': [—–-] ',x,1)[1]
def speak(n):
 for i,s in enumerate(open(str(n))):
  x=dialogue(s)
  if x:
   parts=re.split(' [—–-] ',x)
   yield i,parts
if __name__=='__main__':
 for n in range(int(sys.argv[1]),int(sys.argv[2])+1):
  print(n)
  for i,p in speak(n):
   print(str(i),p[0][:13],(p[1][:32] if len(p)>1 else ''))

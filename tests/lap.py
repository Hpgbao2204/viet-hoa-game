import sys,subprocess,tempfile,collections
sys.path[:0]=['.','tests']
from pathlib import Path
import linuxmem
from viethoa.cheat import session as S
from viethoa.cheat.find import *
exe,bits,N=sys.argv[1],int(sys.argv[2]),int(sys.argv[3])
from viethoa.cheat.winmem import Process
M=lambda pid:Process(pid,'game.exe')
def game():
    g=subprocess.Popen([exe],stdin=-1,stdout=-1,text=True);g.stdout.readline()
    def go(c,x=0):
        g.stdin.write(f"{c} {x}\n");g.stdin.flush();return g.stdout.readline().strip()
    return g,go
C=collections.Counter()
for k in range(N):
    st=Path(tempfile.mkdtemp())/'c.json'
    g,go=game();s=S.Session(M(g.pid),store=st);s.guided_step(137);go('tieu',9);n=s.guided_step(128);s.keep('T');s.close();g.kill();g.wait()
    g,go=game();go('tieu',20);s=S.Session(M(g.pid),store=st);s.load();i=s.items[0];a=(i.lost,len(i.copies))
    if i.lost: 
        try: s.again(i,117)
        except Exception as e: a+=(str(e)[:20],)
    r=''
    try: s.set(i,900);r=go('tieu',800)+' '+go('ktra')
    except Exception as e: r=str(e)[:30]
    v=s.sc.rarity; C[(n,a,len(i.copies),r)]+=1
    s.close();g.kill();g.wait()
for x in C.most_common(): print(x)
g,go=game();s=S.Session(M(g.pid));s.guided_step(137);go('tieu',9);s.guided_step(128)
for c in s.found():
    r=s.sc.rarity
    print(c.moved,c.via and (c.via.off,round(float(r.bits(c.via.ctx)[c.via.stable].sum())),[hex(x) for x in c.via.ctx[c.via.stable&(c.via.ctx!=0)]]),round(float(r.bits(c.ctx)[c.stable].sum())))
g.kill()

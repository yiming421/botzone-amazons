// Fixed local opponents. No code is included in the entrant's working directory.
#include <cstdio>
#include <climits>
#include <cstdlib>
using namespace std;
int g[8][8], best = INT_MIN, a[6];
const int d[8][2]={{1,0},{1,1},{0,1},{-1,1},{-1,0},{-1,-1},{0,-1},{1,-1}};
template<typename F> void rays(int x,int y,F act) {
    for (auto &v : d)
        for (int i=x+v[0],j=y+v[1]; unsigned(i)<8 && unsigned(j)<8 && !g[i][j];
             i+=v[0],j+=v[1]) act(i,j);
}
int score(int me,bool territory) {
    int reach[8][8]={}, s=0;
    for(int x=0;x<8;x++) for(int y=0;y<8;y++) {
        int c=g[x][y];
        if(abs(c)!=1) continue;
        rays(x,y,[&](int i,int j) {
            s+=c;
            if(territory) reach[i][j] |= (c==1 ? 1:2);
        });
    }
    if(territory) for(auto &row:reach) for(int v:row)
        s+=4*((v==1)-(v==2));
    return s*me;
}
int main(int argc,char**) {
    g[0][2]=g[2][0]=g[5][0]=g[7][2]=1;
    g[0][5]=g[2][7]=g[5][7]=g[7][5]=-1;
    int n,me=-1;
    if(scanf("%d",&n)!=1) return 1;
    for(int k=0;k<2*n-1;k++) {
        int x,y,i,j,r,t;
        if(scanf("%d%d%d%d%d%d",&x,&y,&i,&j,&r,&t)!=6) return 1;
        if(x<0) {me=1;continue;}
        g[i][j]=g[x][y]; g[x][y]=0; g[r][t]=2;
    }
    for(int x=0;x<8;x++) for(int y=0;y<8;y++) if(g[x][y]==me) {
        g[x][y]=0;
        rays(x,y,[&](int i,int j) {
            g[i][j]=me;
            rays(i,j,[&](int r,int t) {
                g[r][t]=2;
                int s=score(me,argc>1);
                if(s>best) {
                    best=s;
                    a[0]=x;a[1]=y;a[2]=i;a[3]=j;a[4]=r;a[5]=t;
                }
                g[r][t]=0;
            });
            g[i][j]=0;
        });
        g[x][y]=me;
    }
    if(best==INT_MIN) return 2;
    printf("%d %d %d %d %d %d\n",a[0],a[1],a[2],a[3],a[4],a[5]);
}

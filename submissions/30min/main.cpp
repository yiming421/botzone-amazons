#include <bits/stdc++.h>
using namespace std;
using U=unsigned long long;
static U raym[64][8], km[64];
static const int dx[8]={1,-1,0,0,1,-1,1,-1};
static const int dy[8]={0,0,1,-1,1,-1,-1,1};
static bool incd[8];
static U lineMask[4][64], lineAtt[4][64][256];
static float sqrtab[65];
inline int pc(U b){return __builtin_popcountll(b);}
inline int first(U b){return __builtin_ctzll(b);}
inline U bit(int p){return 1ULL<<p;}
inline U attacks(int p,U occ){
 return lineAtt[0][p][(occ>>(p&56))&255] | lineAtt[1][p][(((occ>>(p&7))&0x0101010101010101ULL)*0x0102040810204080ULL)>>56] | lineAtt[2][p][((occ&lineMask[2][p])*0x0101010101010101ULL)>>56] | lineAtt[3][p][((occ&lineMask[3][p])*0x0101010101010101ULL)>>56];
}
inline U adj(U b){U x=((b&0xfefefefefefefefeULL)>>1)|((b&0x7f7f7f7f7f7f7f7fULL)<<1)|b;return x|(x<<8)|(x>>8);}
struct Board{U w,q[2];};
struct Move{int f,t,a;};
struct Cand{Move m;float v,order;};
static chrono::steady_clock::time_point started;
static double limitSec=.78;
static long long evals=0;
static bool expired=false;
bool timeup(){if(expired)return true;return expired=chrono::duration<double>(chrono::steady_clock::now()-started).count()>limitSec;}
inline Board play(const Board&b,int s,const Move&m){Board c=b;c.q[s]^=bit(m.f)|bit(m.t);c.w|=bit(m.a);return c;}
void distances(U qs,U empty,const U*att,unsigned char*d,bool king){memset(d,99,64);U frontier=qs,seen=qs;int dep=0;while(frontier){U v=frontier;while(v){int p=first(v);v&=v-1;d[p]=dep;}U next=0;if(king)next=adj(frontier);else{while(frontier){int p=first(frontier);frontier&=frontier-1;next|=att[p];}}frontier=next&empty&~seen;seen|=frontier;++dep;}}
float evaluate(const Board&b,int side){
 ++evals;U occ=b.w|b.q[0]|b.q[1],empty=~occ,at[64];U v=~b.w;while(v){int p=first(v);v&=v-1;at[p]=attacks(p,occ);}
 float mob[2]={0,0};bool movable[2]={false,false};for(int s=0;s<2;s++){U q=b.q[s];while(q){int p=first(q);q&=q-1;int a=pc(at[p]);movable[s]|=a>0;mob[s]+=sqrtab[a]+.3f*pc(km[p]&empty);}}
 if(!movable[side])return -10000-pc(empty);if(!movable[side^1])return 10000+pc(empty);
 U f[2]={b.q[0],b.q[1]},seen[2]={f[0],f[1]};float tq=0,pq=0,tk=0,pk=0,weight=1;
 while(f[0]||f[1]){U n[2]={0,0};for(int s=0;s<2;s++){U z=f[s];while(z){int p=first(z);z&=z-1;n[s]|=at[p];}n[s]&=empty&~seen[s];}
 tq+=pc(n[0]&~(seen[1]|n[1]))-pc(n[1]&~(seen[0]|n[0]));pq+=weight*(pc(n[0])-pc(n[1]));weight*=.5f;seen[0]|=n[0];seen[1]|=n[1];f[0]=n[0];f[1]=n[1];}
 bool contact=(seen[0]&seen[1]&empty)!=0;
 U history[2][72]{};f[0]=b.q[0];f[1]=b.q[1];seen[0]=f[0];seen[1]=f[1];history[0][0]=seen[0];history[1][0]=seen[1];int last=0;
 for(int d=1;d<71;d++){U n0=adj(f[0])&empty&~seen[0],n1=adj(f[1])&empty&~seen[1];tk+=pc(n0&~(seen[1]|n1))-pc(n1&~(seen[0]|n0));seen[0]|=n0;seen[1]|=n1;history[0][d]=seen[0];history[1][d]=seen[1];U old0=d>=6?history[0][d-6]:0,old1=d>=6?history[1][d-6]:0;pk+=pc((seen[0]&~old0)&~seen[1]&empty)-pc((seen[1]&~old1)&~seen[0]&empty);f[0]=n0;f[1]=n1;if(n0||n1)last=d;if(d-last>=6)break;}
 pk/=6.f;float phase=pc(b.w)/56.f;float weightQ=.40f+.55f*phase;float score=weightQ*tq+(.65f-.35f*phase)*tk+.40f*pq+.15f*pk+(.36f-.20f*phase)*(mob[0]-mob[1]);
 if(!contact)score=1.8f*tq+.05f*(mob[0]-mob[1]);return side?-score:score;
}
float evaluateFast(const Board&b,int side){
 U occ=b.w|b.q[0]|b.q[1],empty=~occ;U f0=b.q[0],f1=b.q[1],seen0=f0,seen1=f1;float territory=0,pos=0;float weight=.5f;int depth=0;
 while(f0||f1){U n0=adj(f0)&empty&~seen0,n1=adj(f1)&empty&~seen1;territory+=pc(n0&~(seen1|n1))-pc(n1&~(seen0|n0));pos+=weight*(pc(n0)-pc(n1));seen0|=n0;seen1|=n1;f0=n0;f1=n1;weight*=.65f;if(++depth>63)break;}
 U direct[2]={0,0};float mob[2]={0,0};bool can[2]={false,false};for(int s=0;s<2;s++){U q=b.q[s];while(q){int p=first(q);q&=q-1;U a=attacks(p,occ);int n=pc(a);direct[s]|=a;can[s]|=n>0;mob[s]+=sqrtf(float(n))+.3f*pc(km[p]&empty);}}
 if(!can[side])return -10000-pc(empty);if(!can[side^1])return 10000+pc(empty);float phase=pc(b.w)/56.f;
 float v=(.95f+.35f*phase)*territory+.35f*pos+.22f*(pc(direct[0])-pc(direct[1]))+(.34f-.2f*phase)*(mob[0]-mob[1]);
 return side?-v:v;
}
vector<Cand> generate(const Board&b,int side,int keep,bool exhaustive=true,float cutoff=1e9){
 vector<Cand> all;all.reserve(1800);U occ=b.w|b.q[0]|b.q[1],qs=b.q[side];
 while(qs){int f=first(qs);qs&=qs-1;U ds=attacks(f,occ);while(ds){int t=first(ds);ds&=ds-1;U as=attacks(t,(occ^bit(f))|bit(t));while(as){int a=first(as);as&=as-1;Move m{f,t,a};Board c=play(b,side,m);float v=exhaustive?-evaluate(c,side^1):-evaluateFast(c,side^1);if(!exhaustive)++evals;if((evals&127)==0&&timeup())return {};all.push_back({m,v,v});}}}
 auto cmp=[](const Cand&a,const Cand&b){return a.v>b.v;};sort(all.begin(),all.end(),cmp);
 if(!exhaustive){vector<Cand> shortlist;unsigned char counts[4096]{};for(auto &x:all){if(counts[x.m.f*64+x.m.t]++>=4)continue;shortlist.push_back(x);if(shortlist.size()>=96)break;}all.swap(shortlist);for(auto &x:all){x.v=-evaluate(play(b,side,x.m),side^1);x.order=x.v;if(x.v>=cutoff)return vector<Cand>{x};}if(timeup())return {};sort(all.begin(),all.end(),cmp);}
 vector<Cand> result;unsigned char counts[4096]{};for(const auto &x:all){int key=x.m.f*64+x.m.t;if(counts[key]>=2)continue;++counts[key];result.push_back(x);if((int)result.size()>=keep)break;}return result;
}
struct Node{Board b;int side;float stat;vector<Cand> moves;vector<unique_ptr<Node>> ch;bool expanded=false;int bestidx=0;Node(Board bb,int s,float v):b(bb),side(s),stat(v){}};
float search(Node&node,int depth,float alpha,float beta,int ply){if(expired)return node.stat;if(depth==0||fabs(node.stat)>9000)return node.stat;if(!node.expanded){if(depth==1&&beta<9000){auto probe=generate(node.b,node.side,1,false,beta);if(expired)return node.stat;if(!probe.empty()&&probe[0].v>=beta)return probe[0].v;}node.moves=generate(node.b,node.side,ply==0?28:(ply==1?9:6));if(expired)return node.stat;node.expanded=true;node.ch.resize(node.moves.size());}if(node.moves.empty())return -10000-depth;
 vector<int> order(node.moves.size());iota(order.begin(),order.end(),0);sort(order.begin(),order.end(),[&](int a,int b){return node.moves[a].order>node.moves[b].order;});float best=-1e9;int count=0;int width=ply==0?(depth<=2?20:14):(ply==1?8:5);for(int i:order){if(count++>=width)break;Cand &m=node.moves[i];float v;if(depth==1)v=m.v;else{if(!node.ch[i])node.ch[i].reset(new Node(play(node.b,node.side,m.m),node.side^1,-m.v));v=-search(*node.ch[i],depth-1,-beta,-alpha,ply+1);}if(expired)return best;if(v>best){best=v;node.bestidx=i;}m.order=v;if(v>alpha)alpha=v;if(alpha>=beta)break;}return best;}
struct FillKey{U mask,q;bool operator==(const FillKey&o)const{return mask==o.mask&&q==o.q;}};
struct FillHash{size_t operator()(const FillKey&k)const{U x=k.mask+(k.q^0x9e3779b97f4a7c15ULL);x^=x>>30;x*=0xbf58476d1ce4e5b9ULL;x^=x>>27;x*=0x94d049bb133111ebULL;return x^(x>>31);}};
static unordered_map<FillKey,unsigned char,FillHash> fillMemo;
static int fillNodes=0;
U flood(U seeds,U mask){U s=seeds;while(true){U t=s|(adj(s)&mask);if(t==s)return s;s=t;}}
struct FillCand{U mask,q;Move m;int upper;float score;};
int fillSearch(U mask,U qs,Move*answer=nullptr){
 if(((++fillNodes)&63)==0&&timeup())return 0;
 mask=flood(qs,mask);int upper=pc(mask)-pc(qs);if(upper<=0)return 0;
 FillKey key{mask,qs};if(!answer){auto it=fillMemo.find(key);if(it!=fillMemo.end())return it->second;}
 vector<FillCand> moves;U occ=~mask|qs,q=qs;
 while(q){int f=first(q);q&=q-1;U ds=attacks(f,occ);while(ds){int t=first(ds);ds&=ds-1;U nq=qs^bit(f)^bit(t);U as=attacks(t,~mask|nq);while(as){int a=first(as);as&=as-1;U nm=flood(nq,mask&~bit(a));int bound=pc(nm)-pc(nq);float mob=0;U z=nq;while(z){int p=first(z);z&=z-1;mob+=sqrtab[pc(attacks(p,~nm|nq))];}moves.push_back({nm,nq,{f,t,a},bound,100.f*bound+mob});}}}
 sort(moves.begin(),moves.end(),[](const FillCand&a,const FillCand&b){return a.score>b.score;});
 int best=0;for(const auto &m:moves){if(1+m.upper<=best)continue;int value=1+fillSearch(m.mask,m.q);if(value>best){best=value;if(answer)*answer=m.m;}if(expired)return best;if(best==upper)break;}
 if(fillMemo.size()<250000)fillMemo[key]=(unsigned char)best;return best;
}
bool raceMove(const Board&b,int side,Move &m){U unvisited=~b.w,chosen=0;int smallest=100;while(unvisited){int p=first(unvisited);U c=flood(bit(p),unvisited);unvisited&=~c;if((c&b.q[0])&&(c&b.q[1]))return false;int room=pc(c&~(b.q[0]|b.q[1]));if((c&b.q[side])&&room>0&&room<smallest){smallest=room;chosen=c;}}
 if(!chosen)return false;fillMemo.reserve(8192);fillSearch(chosen,b.q[side]&chosen,&m);return true;}
int main(){ios::sync_with_stdio(false);cin.tie(nullptr);started=chrono::steady_clock::now();for(int p=0;p<64;p++){for(int d=0;d<8;d++){int x=(p&7)+dx[d],y=(p>>3)+dy[d];while(x>=0&&x<8&&y>=0&&y<8){raym[p][d]|=bit(y*8+x);x+=dx[d];y+=dy[d];}incd[d]=dx[d]+8*dy[d]>0;}km[p]=adj(bit(p))&~bit(p);}
 for(int i=0;i<=64;i++)sqrtab[i]=sqrtf(float(i));
 for(int p=0;p<64;p++)for(int l=0;l<4;l++){
  for(int q=0;q<64;q++){int x=p&7,y=p>>3,u=q&7,v=q>>3;if((l==0&&y==v)||(l==1&&x==u)||(l==2&&x-y==u-v)||(l==3&&x+y==u+v))lineMask[l][p]|=bit(q);}
  int center=l==1?p>>3:p&7;for(int o=0;o<256;o++){int result=0;for(int c=center-1;c>=0;c--){if(o&(1<<c))break;result|=1<<c;}for(int c=center+1;c<8;c++){if(o&(1<<c))break;result|=1<<c;}U v=lineMask[l][p];while(v){int q=first(v);v&=v-1;if(result&(1<<(l==1?q>>3:q&7)))lineAtt[l][p][o]|=bit(q);}}
 }
 Board b{};b.q[0]=bit(16)|bit(2)|bit(5)|bit(23);b.q[1]=bit(40)|bit(58)|bit(61)|bit(47);int n;if(!(cin>>n))return 0;int side=0;for(int i=0;i<2*n-1;i++){int x0,y0,x1,y1,x2,y2;cin>>x0>>y0>>x1>>y1>>x2>>y2;if(i==0)side=(x0==-1?0:1);if(x0<0)continue;int f=y0*8+x0,t=y1*8+x1,a=y2*8+x2;int s=(b.q[0]&bit(f))?0:1;b.q[s]^=bit(f)|bit(t);b.w|=bit(a);}
 limitSec=n==1?1.45:.78;U occ=b.w|b.q[0]|b.q[1];Move answer{-1,-1,-1};U qs=b.q[side];while(qs&&answer.f<0){int f=first(qs);qs&=qs-1;U d=attacks(f,occ);if(d){int t=first(d);U a=attacks(t,(occ^bit(f))|bit(t));answer={f,t,first(a)};}}
 for(int p=0;p<64;p++){U tests[4]={0,~0ULL,occ,b.w^0x12a4d9857ce0386fULL};for(U o:tests){U a=0;for(int d=0;d<8;d++){U r=raym[p][d],v=r&o;if(v){int q=incd[d]?first(v):63-__builtin_clzll(v);r&=~(raym[q][d]|bit(q));}a|=r;}assert(a==attacks(p,o));}}
 if(!raceMove(b,side,answer)){
 Node root(b,side,evaluate(b,side));root.moves=generate(b,side,28,true);if(!expired&&!root.moves.empty()){root.expanded=true;root.ch.resize(root.moves.size());answer=root.moves[0].m;for(int depth=2;depth<=9&&!timeup();depth++){float val=search(root,depth,-1e9,1e9,0);if(expired)break;answer=root.moves[root.bestidx].m;if(fabs(val)>9000)break;}}
 }
 cout<<(answer.f&7)<<' '<<(answer.f>>3)<<' '<<(answer.t&7)<<' '<<(answer.t>>3)<<' '<<(answer.a&7)<<' '<<(answer.a>>3)<<'\n';return 0;}

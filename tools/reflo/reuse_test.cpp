#include "ggml-alloc.h"
#include "model/diffusion/anima_snapref.hpp"
#include <iostream>
#include <filesystem>
#include <cstring>
using namespace Anima;
namespace fs=std::filesystem;
uint64_t writes() {
  std::ifstream in("/proc/self/io"); std::string key; uint64_t value; while(in>>key>>value) if(key=="write_bytes:")return value;
  return 0;
}
bool equal(const SnapRefStreamWeights& a,const SnapRefStreamWeights& b) {
  const SnapRefLora SnapRefBlockLora::* fields[]={ &SnapRefBlockLora::self_q,&SnapRefBlockLora::self_k,&SnapRefBlockLora::self_v,&SnapRefBlockLora::self_o,&SnapRefBlockLora::cross_q,&SnapRefBlockLora::cross_o,&SnapRefBlockLora::mlp1,&SnapRefBlockLora::mlp2 };
  size_t count=0,bytes=0;
  auto eq=[&](ggml_tensor* a,ggml_tensor* b){ if(!a||!b)return a==b; if(a->type!=b->type||ggml_nbytes(a)!=ggml_nbytes(b)||memcmp(a->data,b->data,ggml_nbytes(a)))return false;for(int i=0;i<GGML_MAX_DIMS;i++)if(a->ne[i]!=b->ne[i])return false;count++;bytes+=ggml_nbytes(a);return true;};
  if(a.blocks.size()!=b.blocks.size())return false;
  for(size_t i=0;i<a.blocks.size();i++)for(auto f:fields){auto& x=a.blocks[i].*f;auto& y=b.blocks[i].*f;if(x.scale!=y.scale||!eq(x.up,y.up)||!eq(x.down,y.down))return false;}
  if(!eq(a.mode_embed,b.mode_embed))return false;std::cout<<"equal tensors="<<count<<" bytes="<<bytes<<"\n";return count>0;
}
int main(int argc,char** argv) {
  if(argc!=3)return 2;
  SnapRefAdapter a;if(!a.open(argv[1]))return 3;int row=a.mode_row("cs"); if(row<0)return 4;
  SnapRefStreamWeights heap,local;SnapRefRefLoraCache cache;
  if(cache.owns(nullptr))return 19;
  if(!heap.load(a,"ref",28,GGML_TYPE_Q8_0,row,3))return 5;
  auto* first=cache.acquire(local,a,28,GGML_TYPE_Q8_0,row,3,argv[2]);
  if(!first||!first->disk_backed()||!equal(heap,*first))return 6;
  cache.after_capture(first, argc==3 && std::getenv("TEST_RETAIN")==nullptr);
  auto before=writes();auto* again=cache.acquire(local,a,28,GGML_TYPE_Q8_0,row,3,argv[2]);auto delta=writes()-before;
  if(again!=first||delta!=0||!equal(heap,*again))return 7;
  std::cout<<"reuse write_bytes="<<delta<<"\n";cache.after_capture(again, std::getenv("TEST_RETAIN")==nullptr);
  if(!fs::is_empty(argv[2]))return 8;
  // Same path but changed scratch inode must invalidate the unnamed cache.
  fs::rename(argv[2],std::string(argv[2])+".old");fs::create_directory(argv[2]);
  before=writes();auto* changed=cache.acquire(local,a,28,GGML_TYPE_Q8_0,row,3,argv[2]);delta=writes()-before;
  if(!changed||!changed->disk_backed()||delta==0||!equal(heap,*changed))return 9;
  std::cout<<"directory invalidation write_bytes="<<delta<<"\n";cache.after_capture(changed);
  auto* fall=cache.acquire(local,a,28,GGML_TYPE_Q8_0,row,3,"/dev/shm");
  if(!fall||fall->disk_backed()||!equal(heap,*fall))return 10;
  cache.after_capture(fall);
  if(!fs::is_empty(argv[2])||!fs::is_empty(std::string(argv[2])+".old"))return 11;
  cache.reset();
  // Different mode row, same adapter: renew the mapping and match that row.
  int char_row=a.mode_row("char");if(char_row<0||char_row==row)return 12;
  SnapRefStreamWeights char_heap;
  if(!char_heap.load(a,"ref",28,GGML_TYPE_Q8_0,char_row,3))return 13;
  auto* cs=cache.acquire(local,a,28,GGML_TYPE_Q8_0,row,3,argv[2]);if(!cs||!cs->disk_backed())return 14;
  cache.after_capture(cs);
  before=writes();auto* ch=cache.acquire(local,a,28,GGML_TYPE_Q8_0,char_row,3,argv[2]);delta=writes()-before;
  if(!ch||!ch->disk_backed()||delta==0||!equal(char_heap,*ch))return 15;
  std::cout<<"mode row invalidation write_bytes="<<delta<<"\n";cache.after_capture(ch);
  cache.reset();
  // Use a private copy, never mutate the original model. A timestamp/ctime
  // update at the same path must invalidate reuse even when bytes match.
  fs::path model_copy=std::string(argv[2])+".adapter";
  fs::copy_file(argv[1],model_copy);
  SnapRefAdapter copy;if(!copy.open(model_copy.string()))return 16;
  auto* c=cache.acquire(local,copy,28,GGML_TYPE_Q8_0,row,3,argv[2]);if(!c||!c->disk_backed()||!equal(heap,*c))return 17;
  cache.after_capture(c);
  fs::last_write_time(model_copy,fs::last_write_time(model_copy)-std::chrono::seconds(1));
  before=writes();auto* changed_file=cache.acquire(local,copy,28,GGML_TYPE_Q8_0,row,3,argv[2]);delta=writes()-before;
  if(!changed_file||!changed_file->disk_backed()||delta==0||!equal(heap,*changed_file))return 18;
  std::cout<<"adapter identity invalidation write_bytes="<<delta<<"\n";cache.after_capture(changed_file);
  cache.reset();fs::remove(model_copy);
  std::cout<<"PASS: reuse, disk/adapter identity change, mode change, heap fallback, no named files\n";return 0;
}

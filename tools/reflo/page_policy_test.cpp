#include "anima_snapref_page_policy.hpp"
#include <filesystem>
#include <iostream>
#include <stdexcept>
using namespace Anima::RefLoraPagePolicy;
namespace fs = std::filesystem;
int main(int argc,char** argv){
 if(argc!=2)return 2;
 int n=0;
 auto check=[&](bool ok,const char* name){if(!ok)throw std::runtime_error(name);++n;std::cout<<"PASS "<<name<<"\n";};
 check(!drop({3*1024*MiB,Scope::HostOnly},default_min),"roomy retain");
 check(drop({1536*MiB,Scope::HostOnly},default_min),"1.5GiB drop");
 check(drop({2048*MiB,Scope::HostOnly},default_min),"boundary drop");
 check(!drop({2048*MiB+1,Scope::HostOnly},default_min),"above boundary retain");
 check(drop({},default_min),"unknown drop");
 check(drop({unknown,Scope::CgroupV2},default_min),"unknown cgroup drop");
 check(default_min==minimum(nullptr),"default");
 check(minimum("12288")==12288*MiB,"override");
 for(auto s:{"","0","-1","255"," 2048","2048x","18446744073709551616"})check(minimum(s)==unknown,"invalid override");
 std::istringstream good("MemTotal: 999999 kB\nFoo: 7\nMemAvailable: 321000 kB\n");
 check(mem_available(good)==321000*1024ull,"host line parse");
 std::istringstream bad("MemAvailable: -1 kB\n");check(mem_available(bad)==unknown,"negative host drop");
 std::istringstream missing("MemFree: 100 kB\n");check(mem_available(missing)==unknown,"missing host drop");
 auto root=fs::path(argv[1]);fs::create_directories(root/"a"/"b");
 auto write=[&](const char* name,const std::string& v){std::ofstream(root/name)<<v<<"\n";};
 auto rd=[&](){return v2_headroom(9*1024*MiB,root.string(),"/a/b");};
 write("a/memory.max",std::to_string(4*1024*MiB));write("a/memory.high","max");write("a/memory.current",std::to_string(3*1024*MiB));
 write("a/b/memory.max","max");write("a/b/memory.high","max");
 check(rd().bytes==1024*MiB && drop(rd(),default_min),"ancestor limit");
 write("a/memory.current",std::to_string(512*MiB));check(rd().bytes==3584*MiB&&!drop(rd(),default_min),"ancestor roomy");
 write("a/b/memory.high",std::to_string(3*1024*MiB));write("a/b/memory.current",std::to_string(2*1024*MiB));check(rd().bytes==1024*MiB&&drop(rd(),default_min),"leaf high");
 write("a/b/memory.current",std::to_string(4*1024*MiB));check(rd().bytes==0&&drop(rd(),default_min),"saturating exceeded limit");
 write("a/b/memory.current","garbage");check(rd().scope==Scope::Unknown&&drop(rd(),default_min),"bad current");
 write("a/b/memory.current", "100");write("a/b/memory.high","garbage");check(rd().scope==Scope::Unknown,"bad high");
 write("a/b/memory.high","max");fs::remove(root/"a/memory.max");check(rd().scope==Scope::Unknown,"missing ancestor max");
 check(v2_headroom(9*1024*MiB,root.string(),"/a/../b").scope==Scope::Unknown,"traversal");
 write("memory.max","garbage");write("memory.high","garbage");write("a/memory.max","max");write("a/memory.high","max");check(rd().scope==Scope::Unknown,"malformed root");
 fs::remove(root/"memory.max");fs::remove(root/"memory.high");check(rd().scope==Scope::CgroupV2&&rd().bytes==9*1024*MiB,"unlimited visible hierarchy");
 auto h=current();std::cout<<"actual scope="<<scope_name(h.scope)<<" available="<<(h.bytes==unknown?0:h.bytes/MiB)<<" MiB drop="<<drop(h,default_min)<<"\n";
 std::cout<<n<<" checks passed\n";return 0;
}

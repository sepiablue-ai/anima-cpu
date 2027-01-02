#include "stable-diffusion.h"
#include <chrono>
#include <cctype>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>
namespace fs=std::filesystem;
using Clock=std::chrono::steady_clock;
void check(sd_status_t s,const char* k){if(s!=SD_STATUS_OK)throw std::runtime_error(std::string(k)+": "+sd_get_last_error());}
void str(sd_opt_t* o,const char* k,const std::string& v){check(sd_opt_set_string(o,k,v.c_str()),k);}
void integer(sd_opt_t* o,const char* k,int64_t v){check(sd_opt_set_int(o,k,v),k);}
void floating(sd_opt_t* o,const char* k,double v){check(sd_opt_set_float(o,k,v),k);}
void log_cb(enum sd_log_level_t level,const char* text,void*) {if(level>=SD_LOG_DEBUG)std::cerr<<text<<std::flush;}
void snapshot(const fs::path& dest){
 std::ifstream src("/proc/self/smaps");std::ofstream out(dest);
 std::string l;bool ref=false, scratch=false;
 while(std::getline(src,l)){
   if(!l.empty() && std::isxdigit(static_cast<unsigned char>(l[0])) && l.find('-')<l.find(' ')){
       ref=l.find(".snapref")!=std::string::npos;
       scratch=l.find("/cache/#")!=std::string::npos && l.find("(deleted)")!=std::string::npos;
   }
   if(ref||scratch)out<<l<<'\n';
 }
 std::ifstream roll("/proc/self/smaps_rollup");out<<"ROLLUP\n"<<roll.rdbuf();
 std::ifstream io("/proc/self/io");std::ofstream io_out(dest.string()+".io");io_out<<io.rdbuf();
 std::ifstream st("/proc/self/stat");std::ofstream st_out(dest.string()+".stat");st_out<<st.rdbuf();
}
int main(int argc,char** argv){
 if(argc!=6){std::cerr<<"usage: test MODELS OUT SIZE REF_SIZE STEPS\n";return 2;}
 const fs::path models=fs::absolute(argv[1]),out=fs::absolute(argv[2]),cache=out/"cache";
 const int size=std::stoi(argv[3]),ref_size=std::stoi(argv[4]),steps=std::stoi(argv[5]);
 if(!fs::create_directories(cache))return 3;
 setenv("SD_SNAPREF_CACHE",cache.c_str(),1);
 sd_set_log_callback(log_cb,nullptr,false);
 auto* c=sd_ctx_opt_create();str(c,"diffusion_model_path",(models/"anima-q4.gguf").string());str(c,"llm_path",(models/"qwen3-q4.gguf").string());str(c,"vae_path",(models/"vae.safetensors").string());str(c,"taesd_path",(models/"taew.safetensors").string());str(c,"attn_type","flash");check(sd_opt_set_bool(c,"enable_mmap",true),"mmap");integer(c,"n_threads",3);
 sd_ctx_t* ctx=nullptr;check(sd_ctx_create(c,&ctx),"create context");sd_opt_free(c);
 std::vector<sd_tensor_t*> images;
 for(int k=0;k<2;++k){
  std::vector<uint8_t> raw(ref_size*ref_size*3);
  for(int y=0;y<ref_size;++y)for(int x=0;x<ref_size;++x){auto i=(y*ref_size+x)*3;raw[i]=(x*3+y*5+k*73)%256;raw[i+1]=(x*7-y*3+k*131)&255;raw[i+2]=((x/16+y/16+k)%2)*180+30;}
  const char* source=std::getenv(k==0 ? "TEST_REF_A" : "TEST_REF_B");
  if(source){std::ifstream f(source,std::ios::binary);f.read(reinterpret_cast<char*>(raw.data()),raw.size());if(f.gcount()!=static_cast<std::streamsize>(raw.size())||f.peek()!=EOF)throw std::runtime_error("bad RGB reference size");}
  int64_t shape[]={3,ref_size,ref_size};
  auto* t=sd_tensor_create(SD_TENSOR_U8,3,shape,raw.data(),raw.size());if(!t)throw std::runtime_error("tensor creation");images.push_back(t);
 }
 const bool face=false, mixed=false;
 const double cfg=std::getenv("TEST_CFG") ? std::stod(std::getenv("TEST_CFG")) : 3.0;
 const bool control=std::getenv("TEST_CFG_CONTROL") && std::string(std::getenv("TEST_CFG_CONTROL"))=="1";
 const bool one_ref=std::getenv("TEST_ONLY_FIRST") && std::string(std::getenv("TEST_ONLY_FIRST"))=="1";
 const std::vector<std::string> tags=control ? std::vector<std::string>{"plain_first"} : one_ref ? std::vector<std::string>{"A"} : std::vector<std::string>{"A","B","A_repeat"};
 const std::vector<int> refs=control ? std::vector<int>{-1} : one_ref ? std::vector<int>{0} : std::vector<int>{0,1,0};
 std::cerr<<"TEST_CFG "<<cfg<<" FAST false NEGATIVE blurry, low quality, monochrome\n";
 std::ofstream summary(out/"results.tsv"); summary<<"tag\tstatus\tseconds\n"<<std::flush;
 bool ok=true;
 for(size_t i=0;i<tags.size();++i){
   std::string tag=tags[i]; int target=tag=="plain_small" ? 384 : size;std::cerr<<"\n--- "<<tag<<" ---\n"<<std::flush;
   {std::ofstream marker(out/"phase.tmp");marker<<tag; } fs::rename(out/"phase.tmp",out/"phase");
   // Test-only threshold switching exercises both branches without changing OS memory.
   if(std::getenv("TEST_ADAPTIVE_SWITCH")) {
       if(tag=="B") unsetenv("SD_SNAPREF_REF_LORA_AUTO_MIN_MB");
       else setenv("SD_SNAPREF_REF_LORA_AUTO_MIN_MB","1048576",1);
   }
   snapshot(out/(tag+".before.smaps"));
   const char* prompt=std::getenv("TEST_PROMPT");
   auto* g=sd_img_gen_opt_create();str(g,"prompt",prompt ? prompt : (face ? "masterpiece, best quality, safe, 1girl, solo, adult woman, full body, standing, looking at viewer, smile, outdoors, anime coloring, green coat, blue sky" : "masterpiece, best quality, a small cat in a garden"));str(g,"negative_prompt","blurry, low quality, monochrome");integer(g,"seed",std::getenv("TEST_SEED") ? std::stoll(std::getenv("TEST_SEED")) : 1234);integer(g,"width",target);integer(g,"height",target);integer(g,"batch_count",1);integer(g,"sample.steps",target==1024 ? 4 : steps);str(g,"sample.method","euler");str(g,"sample.scheduler","discrete");floating(g,"sample.guidance.txt_cfg",cfg);if(refs[i]>=0){str(g,"snapref_path",(models/"snapref_v3.safetensors").string());str(g,"snapref_mode","cs");str(g,"snapref_lora_type","q8_0");floating(g,"snapref_strength",1.0);floating(g,"snapref_megapixels",0.25);}
   check(sd_opt_set_bool(g,"fast",false),"fast"); check(sd_opt_set_bool(g,"face_fix",face),"face_fix");
   if(refs[i]>=0){const sd_tensor_t* ref=images[refs[i]];check(sd_opt_set_tensors(g,"ref_images",&ref,1),"ref_images");}
   auto st=Clock::now();sd_result_t* r=nullptr;auto status=sd_generate_image(ctx,g,&r);auto secs=std::chrono::duration<double>(Clock::now()-st).count();
   if(status!=SD_STATUS_OK)std::cerr<<"Generation error: "<<sd_get_last_error()<<'\n';
   sd_opt_free(g);
   if(status==SD_STATUS_OK&&sd_result_get_image_count(r)==1){
     const auto* im=sd_result_get_image(r,0);auto n=sd_tensor_byte_size(im);
     std::cerr<<"Output "<<tag<<" rank="<<sd_tensor_rank(im)<<" shape="<<sd_tensor_dim(im,0)<<","<<sd_tensor_dim(im,1)<<","<<sd_tensor_dim(im,2)<<" bytes="<<n<<'\n';
     if(sd_tensor_rank(im)!=3||sd_tensor_dim(im,0)!=3||sd_tensor_dim(im,1)!=target||sd_tensor_dim(im,2)!=target||n!=size_t(target)*target*3){ok=false;std::cerr<<"unexpected output shape\n";}
     else {std::ofstream f(out/(tag+".rgb"),std::ios::binary);f.write(reinterpret_cast<const char*>(sd_tensor_data(im)),n);}
   } else ok=false;
   sd_result_free(r);
   snapshot(out/(tag+".after.smaps"));
   {std::ofstream marker(out/"phase.tmp");marker<<"idle";} fs::rename(out/"phase.tmp",out/"phase");
   summary<<tag<<'\t'<<status<<'\t'<<secs<<'\n'<<std::flush;
   if(!ok)break;
 }
 for(auto* t:images)sd_tensor_free(t);sd_ctx_free(ctx);return ok?0:1;
}

#include "stable-diffusion.h"
#include <algorithm>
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
void log_cb(enum sd_log_level_t level,const char* text,void*) {if(level>=SD_LOG_INFO)std::cerr<<text<<std::flush;}
void snapshot(const fs::path& dest){
 std::ifstream src("/proc/self/smaps");std::ofstream out(dest);
 std::string l;bool ref=false;
 while(std::getline(src,l)){
   if(!l.empty() && std::isxdigit(static_cast<unsigned char>(l[0])) && l.find('-')<l.find(' ')) ref=l.find(".snapref")!=std::string::npos;
   if(ref)out<<l<<'\n';
 }
 std::ifstream roll("/proc/self/smaps_rollup");out<<"ROLLUP\n"<<roll.rdbuf();
}
struct Test {std::string tag;std::vector<int> refs;bool block; bool reopen=false;};
int main(int argc,char** argv){
 if(argc!=7){std::cerr<<"usage: test MODELS OUT SCENARIO SIZE REF_SIZE STEPS\n";return 2;}
 const fs::path models=fs::absolute(argv[1]),out=fs::absolute(argv[2]),cache=out/"cache";
 const std::string scenario=argv[3]; const int size=std::stoi(argv[4]),ref_size=std::stoi(argv[5]),steps=std::stoi(argv[6]);
 if(!fs::create_directories(cache))return 3;
 setenv("SD_SNAPREF_CACHE",cache.c_str(),1);
 sd_set_log_callback(log_cb,nullptr,false);
 auto* c=sd_ctx_opt_create();str(c,"diffusion_model_path",(models/"anima-q4.gguf").string());str(c,"llm_path",(models/"qwen3-q4.gguf").string());str(c,"vae_path",(models/"vae.safetensors").string());str(c,"taesd_path",(models/"taew.safetensors").string());str(c,"attn_type","flash");check(sd_opt_set_bool(c,"enable_mmap",true),"mmap");integer(c,"n_threads",3);
 sd_ctx_t* ctx=nullptr;check(sd_ctx_create(c,&ctx),"create context");sd_opt_free(c);
 std::vector<sd_tensor_t*> images;
 for(int k=0;k<3;++k){
  std::vector<uint8_t> raw(ref_size*ref_size*3);
  for(int y=0;y<ref_size;++y)for(int x=0;x<ref_size;++x){auto i=(y*ref_size+x)*3;raw[i]=(x*3+y*5+k*73)%256;raw[i+1]=(x*7-y*3+k*131)&255;raw[i+2]=((x/16+y/16+k)%2)*180+30;}
  int64_t shape[]={3,ref_size,ref_size};
  auto* t=sd_tensor_create(SD_TENSOR_U8,3,shape,raw.data(),raw.size());if(!t)throw std::runtime_error("tensor creation");images.push_back(t);
 }
 std::vector<Test> tests;
 if(scenario=="failure")tests={{"A",{0},false},{"B_blocked",{1},true},{"B",{1},false},{"A_repeat",{0},false}};
 else if(scenario=="reopen")tests={{"A",{0},false},{"B_reopen_blocked",{1},false,true},{"B",{1},false},{"A_repeat",{0},false}};
 else if(scenario=="switch")tests={{"A",{0},false},{"B",{1},false},{"C",{2},false},{"A_repeat",{0},false}};
 else if(scenario=="mixed")tests={{"A",{0},false},{"C",{2},false},{"AB_blocked",{0,1},true},{"AB",{0,1},false},{"BA",{1,0},false},{"A_repeat",{0},false}};
 else throw std::runtime_error("bad scenario");
 std::ofstream summary(out/"results.tsv"); summary<<"tag\tstatus\tseconds\n"<<std::flush;
 for(auto& t:tests){
   std::cerr<<"\n--- "<<t.tag<<" ---\n"<<std::flush;
   snapshot(out/(t.tag+".before.smaps"));
   if(t.block){fs::rename(cache,out/"cache_saved");std::ofstream(cache)<<"test-only block";}
   if(t.reopen){setenv("SNAPREF_TEST_FAIL_OPEN",cache.c_str(),1);}
   auto* g=sd_img_gen_opt_create();str(g,"prompt","masterpiece, best quality, a small cat in a garden");str(g,"negative_prompt","");integer(g,"seed",1234);integer(g,"width",size);integer(g,"height",size);integer(g,"batch_count",1);integer(g,"sample.steps",steps);str(g,"sample.method","euler");str(g,"sample.scheduler","discrete");floating(g,"sample.guidance.txt_cfg",getenv("TEST_CFG")?std::stod(getenv("TEST_CFG")):1.0);str(g,"snapref_path",(models/"snapref_v3.safetensors").string());str(g,"snapref_mode","cs");str(g,"snapref_lora_type","q8_0");floating(g,"snapref_strength",1.0);floating(g,"snapref_megapixels",0.25);
   std::vector<const sd_tensor_t*> refs;for(auto n:t.refs)refs.push_back(images[n]);check(sd_opt_set_tensors(g,"ref_images",refs.data(),refs.size()),"ref_images");
   auto st=Clock::now();sd_result_t* r=nullptr;auto status=sd_generate_image(ctx,g,&r);auto secs=std::chrono::duration<double>(Clock::now()-st).count();
   if(status!=SD_STATUS_OK)std::cerr<<"Generation error: "<<sd_get_last_error()<<'\n';
   sd_opt_free(g);
   if(t.block){fs::remove(cache);fs::rename(out/"cache_saved",cache);}
   if(t.reopen){unsetenv("SNAPREF_TEST_FAIL_OPEN");}
   if(status==SD_STATUS_OK&&sd_result_get_image_count(r)==1){const auto* im=sd_result_get_image(r,0);auto n=sd_tensor_byte_size(im);if(n!=size_t(size)*size*3||sd_tensor_dim(im,0)!=3||sd_tensor_dim(im,1)!=size||sd_tensor_dim(im,2)!=size)throw std::runtime_error("unexpected RGB dimensions");std::ofstream f(out/(t.tag+".rgb"),std::ios::binary);f.write(reinterpret_cast<const char*>(sd_tensor_data(im)),n);}else if(status==SD_STATUS_OK)throw std::runtime_error("no image");
   sd_result_free(r);
   snapshot(out/(t.tag+".after.smaps"));summary<<t.tag<<'\t'<<status<<'\t'<<secs<<'\n'<<std::flush;
   if(status!=SD_STATUS_OK)break;
 }
 for(auto* t:images)sd_tensor_free(t);sd_ctx_free(ctx);return 0;
}

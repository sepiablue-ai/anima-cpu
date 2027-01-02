// Test only: inject ordinary ENOSPC or direct-commit EIO into the test runner.
// No actual filesystem limits or files outside a generated /cache are changed.
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <fcntl.h>

static _Thread_local char direct_path[PATH_MAX];
static int fd_path(int fd, char path[PATH_MAX]) {
    char link[64];
    snprintf(link,sizeof(link),"/proc/self/fd/%d",fd);
    ssize_t n=readlink(link,path,PATH_MAX-1);
    if(n<0)return 0;
    path[n]=0;
    return 1;
}
static int scratch_mapped(void) {
    FILE* maps=fopen("/proc/self/maps","r");
    if(!maps)return 0;
    char line[8192];int found=0;
    while(fgets(line,sizeof(line),maps)) {
        if(strstr(line,"/cache/#") && strstr(line,"(deleted)")) { found=1;break; }
    }
    fclose(maps);
    return found;
}
int posix_fallocate(int fd, off_t offset, off_t len) {
    int (*real_fn)(int,off_t,off_t)=dlsym(RTLD_NEXT,"posix_fallocate");
    if(!real_fn)return ENOSYS;
    const char* kind=getenv("REFLO_TEST_FAULT");
    char path[PATH_MAX];
    if(kind && fd_path(fd,path) && strstr(path,"/cache/")) {
        if(strstr(path,".snapref.tmp")) {
            if(!strcmp(kind,"canonical-alloc")) {
                fprintf(stderr,"REFLO_TEST_FAULT canonical allocation ENOSPC\n");
                return ENOSPC;
            }
            if(!strcmp(kind,"canonical-retained") && scratch_mapped()) {
                fprintf(stderr,"REFLO_TEST_FAULT canonical allocation ENOSPC with retained scratch\n");
                return ENOSPC;
            }
            if(!strcmp(kind,"direct-commit"))snprintf(direct_path,sizeof(direct_path),"%s",path);
        } else if(strstr(path,"/cache/#") && strstr(path,"(deleted)") && !strcmp(kind,"scratch-alloc")) {
            fprintf(stderr,"REFLO_TEST_FAULT scratch allocation ENOSPC\n");
            return ENOSPC;
        }
    }
    return real_fn(fd,offset,len);
}
int rename(const char* oldpath,const char* newpath) {
    int (*real_fn)(const char*,const char*)=dlsym(RTLD_NEXT,"rename");
    if(!real_fn){errno=ENOSYS;return -1;}
    const char* kind=getenv("REFLO_TEST_FAULT");
    if(kind && !strcmp(kind,"save-fail") && strstr(oldpath,"/cache/") &&
       strstr(oldpath,".snapref.tmp") && strstr(newpath,".snapref")) {
        fprintf(stderr,"REFLO_TEST_FAULT canonical save EIO\n");
        errno=EIO;
        return -1;
    }
    if(kind && !strcmp(kind,"direct-commit") && *direct_path && !strcmp(oldpath,direct_path)) {
        direct_path[0]=0;
        fprintf(stderr,"REFLO_TEST_FAULT direct commit EIO\n");
        errno=EIO;
        return -1;
    }
    return real_fn(oldpath,newpath);
}

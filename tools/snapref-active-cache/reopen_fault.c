#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
static int blocked(const char *p, int flags) {
 const char *d=getenv("SNAPREF_TEST_FAIL_OPEN");
 if(!d||!p||(flags&O_ACCMODE)!=O_RDONLY)return 0;
 size_t n=strlen(d),l=strlen(p);
 if(l<n+9||strncmp(p,d,n)||p[n]!='/'||strcmp(p+l-8,".snapref"))return 0;
 fprintf(stderr,"SNAPREF_TEST_FAIL_OPEN canonical read-only reopen: %s\n",p);
 errno=EIO;return 1;
}
#define WRAP(fn) int fn(const char *p,int flags,...) { \
 int (*real_fn)(const char*,int,...)=dlsym(RTLD_NEXT,#fn); \
 if(!real_fn){errno=ENOSYS;return -1;} \
 if(blocked(p,flags))return -1; \
 if((flags&O_CREAT)||((flags&O_TMPFILE)==O_TMPFILE)){va_list args;va_start(args,flags); mode_t m=va_arg(args,mode_t);va_end(args);return real_fn(p,flags,m);} \
 return real_fn(p,flags); \
}
WRAP(open)
WRAP(open64)

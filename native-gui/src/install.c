#include <errno.h>
#include <math.h>
#include <poll.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <sys/wait.h>
#include "install.h"
#include "install_raid.h"
#include "install_osk.h"   /* #2778 */

typedef struct { const char *name, *label; } EngineState;
static const EngineState ENGINE_STATES[] = {
    {"ready", "מוכן להתחלה"},
    {"partitioning", "מחלק את הדיסק"},
    {"bootstrap", "מתקין את מערכת הבסיס"},
    {"packages", "מתקין את חבילות ImageSrv"},
    {"bootloader", "מתקין את מנהל האתחול"},
    {"finishing", "כותב הגדרות"},
    {"done", "ההתקנה הושלמה"},
    {"failed", "ההתקנה נכשלה"},
};

const char *install_phase_label(const char *phase) {
    for (size_t i = 0; i < sizeof ENGINE_STATES / sizeof ENGINE_STATES[0]; i++)
        if (!strcmp(phase, ENGINE_STATES[i].name)) return ENGINE_STATES[i].label;
    return "מצב התקנה לא מוכר";
}

static int engine_state_index(const char *phase) {
    for (size_t i = 0; i < sizeof ENGINE_STATES / sizeof ENGINE_STATES[0]; i++)
        if (!strcmp(phase, ENGINE_STATES[i].name)) return (int)i;
    return -1;
}

static double monotonic_s(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec + ts.tv_nsec / 1e9;
}

static void json_string(char **dst, size_t *left, const char *value) {
    if (*left < 2) return;
    *(*dst)++ = '"'; (*left)--;
    for (const unsigned char *p = (const unsigned char *)value; *p && *left > 2; p++) {
        if (*p == '"' || *p == '\\') { *(*dst)++ = '\\'; (*left)--; }
        if (*p < ' ') continue;
        *(*dst)++ = (char)*p; (*left)--;
    }
    if (*left) { *(*dst)++ = '"'; (*left)--; **dst = 0; }
}

static void json_pair(char **p, size_t *n, const char *key, const char *value, int comma) {
    int k = snprintf(*p, *n, "%s\"%s\":", comma ? "," : "", key);
    if (k < 0 || (size_t)k >= *n) return;
    *p += k; *n -= (size_t)k;
    json_string(p, n, value);
}

/* #2765: the typed manual time, moved on by the seconds since it was typed. The wall-clock arithmetic is
 * zone-free (timegm/gmtime on the numbers as typed); the engine turns the result into an instant in the zone. */
void install_manual_sent(const InstallState *s, char *out, size_t n) {
    out[0] = 0;
    if (!s->ntp_manual) return;
    int y = 0, mo = 0, d = 0, h = 0, mi = 0, sec = 0; char tail;
    int got = sscanf(s->manual_time, "%d-%d-%d %d:%d:%d%c", &y, &mo, &d, &h, &mi, &sec, &tail);   /* 6 = with seconds, nothing after */
    if (got != 6) { sec = 0; got = sscanf(s->manual_time, "%d-%d-%d %d:%d%c", &y, &mo, &d, &h, &mi, &tail); got = got == 5 ? 5 : 0; }
    struct tm tm = {0}, chk;
    tm.tm_year = y - 1900; tm.tm_mon = mo - 1; tm.tm_mday = d; tm.tm_hour = h; tm.tm_min = mi; tm.tm_sec = sec;
    time_t t = got ? timegm(&tm) : 0;
    if (got) gmtime_r(&t, &chk);
    if (!got || chk.tm_year != y - 1900 || chk.tm_mon != mo - 1 || chk.tm_mday != d || chk.tm_hour != h || chk.tm_min != mi || chk.tm_sec != sec) {
        snprintf(out, n, "%s", s->manual_time); return;   /* not a real date: as typed */
    }
    double age = s->manual_edit_at > 0 && !s->demo ? monotonic_s() - s->manual_edit_at : 0;
    if (age < 0) age = 0;
    t += (time_t)age; gmtime_r(&t, &chk);
    strftime(out, n, "%Y-%m-%d %H:%M:%S", &chk);
}

static void config_json(const App *a, char *out, size_t n, int step) {
    const InstallState *s = &a->install;
    char *p = out; *p++ = '{'; n--;
    json_pair(&p, &n, "disk", s->disk >= 0 && s->disk < s->ndisks ? s->disks[s->disk].path : "", 0);
    json_pair(&p, &n, "role", s->secondary ? "secondary" : "standalone", 1);
    json_pair(&p, &n, "primary_url", s->primary_url, 1);
    json_pair(&p, &n, "interface", s->nnics && s->nic >= 0 ? s->nics[s->nic].name : "", 1);
    json_pair(&p, &n, "mode", s->static_mode ? "static" : "dhcp", 1);
    json_pair(&p, &n, "address", s->address, 1); json_pair(&p, &n, "netmask", s->netmask, 1);
    json_pair(&p, &n, "gateway", s->gateway, 1); json_pair(&p, &n, "dns", s->dns, 1);
    json_pair(&p, &n, "hostname", s->hostname, 1); json_pair(&p, &n, "timezone", s->timezone, 1);
    json_pair(&p, &n, "ntp_servers", s->ntp_org ? s->ntp_servers : "", 1);   /* #2144: empty = automatic */
    { char cm[40]; install_manual_sent(s, cm, sizeof cm); json_pair(&p, &n, "clock_manual", cm, 1); }   /* #2765: empty = a time source */
    json_pair(&p, &n, "backup_time", s->backup_time, 1); json_pair(&p, &n, "backup_reserve_gb", install_backup_gb(s), 1);   /* #1956 */
    json_pair(&p, &n, "backup_enabled", s->backup_pick == INSTALL_BACKUP_OFF ? "false" : "", 1);   /* #2865: empty = on (the default) */
    json_pair(&p, &n, "admin_user", s->admin_user, 1);
    json_pair(&p, &n, "password", s->password, 1); json_pair(&p, &n, "password_confirm", s->confirm, 1);
    json_pair(&p, &n, "root_password", s->root_password, 1); json_pair(&p, &n, "root_password_confirm", s->root_confirm, 1);   /* #1632 */
    char raid_disks[INSTALL_MAX_DISKS * 48]; install_raid_disks(s, raid_disks, sizeof raid_disks);   /* #1989 */
    json_pair(&p, &n, "raid_level", RAID_OPTS[s->raid].level, 1); json_pair(&p, &n, "raid_disks", raid_disks, 1);
    json_pair(&p, &n, "raid_spares", RAID_OPTS[s->raid].spares ? "1" : "0", 1);
    if (step > 0) { int k=snprintf(p,n,",\"step\":%d",step); if(k>0&&(size_t)k<n){p+=k;n-=(size_t)k;} }
    if (n > 1) { *p++ = '}'; *p = 0; }
}

static int run_bridge(const InstallBridge *b, const char *action, const char *input, char *out, size_t n) {
    int in_p[2],out_p[2]; if(pipe(in_p)||pipe(out_p))return -1;
    struct timespec t0,t1;clock_gettime(CLOCK_MONOTONIC,&t0);   /* #3118 (C-HW-10): how long the bridge took, and its answer */
    pid_t pid=fork(); if(pid<0)return -1;
    if(pid==0){signal(SIGPIPE,SIG_DFL);dup2(in_p[0],0);dup2(out_p[1],1);close(in_p[0]);close(in_p[1]);close(out_p[0]);close(out_p[1]);
        if(b->cwd&&chdir(b->cwd)){_exit(126);}char command[1024];snprintf(command,sizeof command,"%s %s",b->cmd,action);
        execl("/bin/sh","sh","-c",command,(char *)NULL);_exit(127);}
    /* #2108: a bridge that exits before reading its input (jq missing, a syntax
     * error) has closed the pipe. The write gets EPIPE instead of SIGPIPE
     * killing the installer, and input that did not reach the bridge is a
     * failed bridge -- even one that exits 0 (principle 5). The child above
     * gets the default back: the GUI ignores SIGPIPE, the bridge must not. */
    struct sigaction ign,old;memset(&ign,0,sizeof ign);ign.sa_handler=SIG_IGN;sigemptyset(&ign.sa_mask);sigaction(SIGPIPE,&ign,&old);
    close(in_p[0]);close(out_p[1]);FILE *w=fdopen(in_p[1],"w");int sent=0;
    if(w){sent=fputs(input,w)!=EOF&&fputc('\n',w)!=EOF;if(fclose(w)==EOF)sent=0;}else close(in_p[1]);
    sigaction(SIGPIPE,&old,NULL);
    /* #3128 (C-HW-10): a ceiling on the wait for the bridge. 3600 s is a generous estimate (apply installs the
     * server), to be calibrated on metal; past it the bridge is stopped and the action fails by name. */
    const int ceiling_s=3600;int timed_out=0;time_t deadline=time(NULL)+ceiling_s;
    size_t used=0;while(used+1<n){struct pollfd pf={.fd=out_p[0],.events=POLLIN};long left=(long)(deadline-time(NULL));
        int pr=left>0?poll(&pf,1,(int)(left*1000)):0;
        if(pr==0){timed_out=1;kill(pid,SIGKILL);break;}if(pr<0&&errno==EINTR)continue;
        ssize_t got=read(out_p[0],out+used,n-used-1);if(got<=0)break;used+=(size_t)got;}
    out[used]=0;close(out_p[0]);int status=0;waitpid(pid,&status,0);
    if(timed_out){fprintf(stderr,"native-gui: installer bridge '%s' gave no answer within %d s -- stopped, the action fails\n",action,ceiling_s);return -1;}
    int rc=sent&&WIFEXITED(status)&&WEXITSTATUS(status)==0?0:-1;clock_gettime(CLOCK_MONOTONIC,&t1);
    if(rc||strcmp(action,"progress"))fprintf(stderr,"native-gui: installer bridge '%s' rc=%d ms=%ld\n",action,rc,(long)((t1.tv_sec-t0.tv_sec)*1000+(t1.tv_nsec-t0.tv_nsec)/1000000));   /* not a clean poll: "progress" asks every few seconds */
    return rc;
}

static int truth(const char *v){return !strcmp(v,"1")||!strcmp(v,"true")||!strcmp(v,"True");}
static int error_slot(const char *key){static const char *names[]={"disk","role","primary_url","interface","mode","address","netmask","gateway","dns","hostname","admin_user","password","password_confirm","(retired #4898)","timezone","root_password","root_password_confirm","ntp_servers","backup_reserve_gb","backup_time","clock_manual"};for(int i=0;i<21;i++)if(!strcmp(key,names[i]))return i;return -1;}

static void parse_disk(InstallState *s,char *value){
    if(s->ndisks>=INSTALL_MAX_DISKS){return;}InstallDisk *d=&s->disks[s->ndisks];memset(d,0,sizeof *d);
    char *save=NULL,*part=strtok_r(value,"|",&save);if(!part)return;snprintf(d->path,sizeof d->path,"%s",part);
    while((part=strtok_r(NULL,"|",&save))){char *eq=strchr(part,'=');if(!eq)continue;*eq++=0;
        if(!strcmp(part,"model"))snprintf(d->model,sizeof d->model,"%s",eq);else if(!strcmp(part,"size"))d->size_bytes=strtoull(eq,NULL,10);
        else if(!strcmp(part,"bus"))snprintf(d->bus,sizeof d->bus,"%s",eq);else if(!strcmp(part,"removable"))d->removable=truth(eq);
        else if(!strcmp(part,"smart"))snprintf(d->smart,sizeof d->smart,"%s",eq);   /* #3007 */
        else if(!strcmp(part,"serial"))snprintf(d->serial,sizeof d->serial,"%s",eq);else if(!strcmp(part,"slotname"))snprintf(d->slotname,sizeof d->slotname,"%s",eq);   /* #3051 */
        else if(!strcmp(part,"slot")){long n=strtol(eq,NULL,10);d->slot=n>0&&n<=99?(int)n:0;}   /* #3051: a number outside the mapping's range is no slot */
        else if(!strcmp(part,"has"))snprintf(d->has,sizeof d->has,"%s",eq);else if(!strcmp(part,"iso"))d->iso=truth(eq);}
    if(d->iso)return;   /* #2968: the medium being installed from is not a place to install to -- not listed at all */
    if(strstr(d->has,"imagesrv")||strstr(d->has,"ImageSrv"))s->existing_disk=s->ndisks;
    s->ndisks++;
}

static void parse_nic(InstallState *s,char *v){
    if(s->nnics>=INSTALL_MAX_NICS){return;}InstallNic *d=&s->nics[s->nnics++];
    char *fields[]={d->name,d->model,d->mac,d->link,d->current,d->source,d->address,d->netmask,d->gateway,d->dns};
    size_t sizes[]={sizeof d->name,sizeof d->model,sizeof d->mac,sizeof d->link,sizeof d->current,sizeof d->source,sizeof d->address,sizeof d->netmask,sizeof d->gateway,sizeof d->dns};
    for(int i=0;i<10;i++){char *end=strchr(v,'|');if(end)*end=0;snprintf(fields[i],sizes[i],"%s",v);v=end?end+1:v+strlen(v);}
}

/* #2147 (rc4, ESXi 24/10): the first disk was chosen before anyone looked --
 * with two disks that was the empty 20 GB one, and "I understand" + Enter
 * erased it. One disk the installer may install on = that disk (as one NIC is
 * that NIC); more than one = no choice until the person picks one. */
static void preselect_only_disk(InstallState *s){int only=-1,n=0;for(int i=0;i<s->ndisks;i++)if(!s->disks[i].iso){only=i;n++;}s->disk=n==1?only:-1;s->disk_ack=0;}
static void append_output(InstallState *s,const char *line){size_t have=strlen(s->output),add=strlen(line);if(have+add+2>=sizeof s->output)return;memcpy(s->output+have,line,add);s->output[have+add]='\n';s->output[have+add+1]=0;}
static void parse_lines(InstallState *s,char *text,const char *action){
    if(!strcmp(action,"inventory")||!strcmp(action,"interfaces")){s->ndisks=s->nnics=0;s->disk=s->nic=-1;s->existing_disk=-1;s->virt=INSTALL_VIRT_UNKNOWN;s->raid=RAID_NONE;s->lab=INSTALL_LAB_UNCHECKED;}
    if(!strcmp(action,"validate")||!strcmp(action,"apply"))memset(s->field_error,0,sizeof s->field_error);
    if(!strcmp(action,"progress")){s->output[0]=0;s->title[0]=0;s->log[0]=0;}
    char *save=NULL;for(char *line=strtok_r(text,"\n",&save);line;line=strtok_r(NULL,"\n",&save)){char *eq=strchr(line,'=');if(!eq)continue;*eq++=0;
        if(!strcmp(line,"disk")){parse_disk(s,eq);continue;}if(!strcmp(line,"nic")){parse_nic(s,eq);continue;}if(!strcmp(line,"output")){append_output(s,eq);continue;}
        if(!strncmp(line,"errors.",7)){int i=error_slot(line+7);if(i>=0)snprintf(s->field_error[i],sizeof s->field_error[i],"%s",eq);continue;}
        if(!strcmp(line,"role"))s->secondary=!strcmp(eq,"secondary");
        else if(!strcmp(line,"primary_url"))snprintf(s->primary_url,sizeof s->primary_url,"%s",eq);
        else if(!strcmp(line,"interface")){for(int i=0;i<s->nnics;i++)if(!strcmp(s->nics[i].name,eq))s->nic=i;}
        else if(!strcmp(line,"mode"))s->static_mode=!strcmp(eq,"static");else if(!strcmp(line,"hostname"))snprintf(s->hostname,sizeof s->hostname,"%s",eq);
        else if(!strcmp(line,"timezone"))snprintf(s->timezone,sizeof s->timezone,"%s",eq);
        else if(!strcmp(line,"admin_user"))snprintf(s->admin_user,sizeof s->admin_user,"%s",eq);else if(!strcmp(line,"ok"))s->primary_ok=truth(eq);
        else if(!strcmp(line,"name"))snprintf(s->primary_name,sizeof s->primary_name,"%s",eq);else if(!strcmp(line,"version"))snprintf(s->primary_version,sizeof s->primary_version,"%s",eq);
        else if(!strcmp(line,"fingerprint"))snprintf(s->primary_fingerprint,sizeof s->primary_fingerprint,"%s",eq);else if(!strcmp(line,"error"))snprintf(s->error,sizeof s->error,"%s",eq);
        else if(!strcmp(line,"state"))snprintf(s->phase,sizeof s->phase,"%s",eq);else if(!strcmp(line,"pct")){s->progress_pct=atoi(eq);if(s->progress_pct<0)s->progress_pct=0;if(s->progress_pct>100)s->progress_pct=100;}
        else if(!strcmp(line,"title"))snprintf(s->title,sizeof s->title,"%s",eq);else if(!strcmp(line,"log"))snprintf(s->log,sizeof s->log,"%s",eq);
        else if(!strcmp(line,"job"))snprintf(s->job,sizeof s->job,"%s",eq);else if(!strcmp(line,"console_url"))snprintf(s->console_url,sizeof s->console_url,"%s",eq);
        else if(!strcmp(line,"user"))snprintf(s->user,sizeof s->user,"%s",eq);
        else if(!strcmp(line,"clock"))s->clock=!strcmp(eq,"synced")?INSTALL_CLOCK_SYNCED:!strcmp(eq,"unsynced")?INSTALL_CLOCK_UNSYNCED:!strcmp(eq,"manual")?INSTALL_CLOCK_MANUAL:INSTALL_CLOCK_UNCHECKED;   /* #2144: anything else is "not checked" */
        else if(!strcmp(line,"clock_server"))snprintf(s->clock_server,sizeof s->clock_server,"%s",eq);else if(!strcmp(line,"clock_offset_ms"))snprintf(s->clock_offset,sizeof s->clock_offset,"%s",eq);
        else if(!strcmp(line,"virt"))s->virt=!strcmp(eq,"metal")?INSTALL_VIRT_METAL:!strcmp(eq,"virtual")?INSTALL_VIRT_VIRTUAL:INSTALL_VIRT_UNKNOWN;   /* #1989 */
        else if(!strcmp(line,"raid_default")){s->raid=RAID_NONE;install_raid_set(s,install_raid_from_level(eq));}
        else if(!strcmp(line,"lab_overlay"))s->lab=!strcmp(eq,"lab")?INSTALL_LAB_YES:!strcmp(eq,"clean")?INSTALL_LAB_CLEAN:INSTALL_LAB_UNCHECKED;}   /* #1412: anything else is "not checked" */
    if(!strcmp(action,"inventory"))preselect_only_disk(s);
}

static int call(App *a,InstallBridge *b,const char *action,const char *json){char *out=malloc(120000);if(!out)return -1;int rc=run_bridge(b,action,json,out,120000);if(!rc)parse_lines(&a->install,out,action);else snprintf(a->install.error,sizeof a->install.error,"פעולת הגשר נכשלה: %s",action);free(out);return rc;}
static void seed_from_nic(InstallState *s){if(s->nic<0||s->nic>=s->nnics)return;InstallNic *n=&s->nics[s->nic];if(!s->address[0])snprintf(s->address,sizeof s->address,"%s",n->address);   /* #2096: not `current` -- "—" for a NIC with no address landed in the IP field */if(!s->netmask[0])snprintf(s->netmask,sizeof s->netmask,"%s",n->netmask);if(!s->gateway[0])snprintf(s->gateway,sizeof s->gateway,"%s",n->gateway);if(!s->dns[0])snprintf(s->dns,sizeof s->dns,"%s",n->dns);}

/* #1250: the done screen counts down and restarts by itself, like ESXi.
 * The clock is an argument so the timer is tested without waiting for it. */
static void arm_reboot(InstallState *s,double now){s->reboot_at=now+INSTALL_AUTO_REBOOT_S;s->reboot_left=INSTALL_AUTO_REBOOT_S;}
static void cancel_reboot(InstallState *s){s->reboot_at=0;s->reboot_left=0;}

void install_demo(App *a,int view){InstallState *s=&a->install;memset(s,0,sizeof *s);s->active=s->demo=1;s->view=view;s->disk=0;s->disk_ack=1;s->existing_disk=1;s->ndisks=2;
    s->disks[0]=(InstallDisk){"/dev/sda","VMware Virtual disk","scsi","gpt:2 partitions (ext4, vfat)",64424509440ULL,0,0,"","","",0};
    s->disks[1]=(InstallDisk){"/dev/nvme0n1","Samsung SSD 980","nvme","imagesrv installation",1073741824000ULL,0,0,"","","",0};
    s->virt=INSTALL_VIRT_METAL;s->raid=RAID_1;   /* #1989: the RAID row on screen */
    s->nnics=3;s->nic=0;s->secondary=1;
    s->nics[0]=(InstallNic){"ens18","Intel I219-LM","52:54:00:aa:10:01","מחובר","10.44.10.37/24","DHCP · שער 10.44.10.254","10.44.10.37","255.255.255.0","10.44.10.254","10.44.10.2"};
    s->nics[1]=(InstallNic){"ens19","Intel I350","52:54:00:aa:12:01","מחובר","—","אין כתובת (אין DHCP ברשת הזו)","","","",""};s->nics[2]=(InstallNic){"ens20","Intel I350","52:54:00:aa:14:01","לא מודלק","—","—","","","",""};
    snprintf(s->backup_time,sizeof s->backup_time,"02:00");snprintf(s->primary_url,sizeof s->primary_url,"192.168.68.250");snprintf(s->hostname,sizeof s->hostname,"imagesrv-haifa");snprintf(s->timezone,sizeof s->timezone,"Asia/Jerusalem");snprintf(s->admin_user,sizeof s->admin_user,"admin");
    snprintf(s->password,sizeof s->password,"Imag3ctl!haifa");snprintf(s->confirm,sizeof s->confirm,"Imag3ctl!haifa");snprintf(s->root_password,sizeof s->root_password,"R00t!haifa");snprintf(s->root_confirm,sizeof s->root_confirm,"R00t!haifa");seed_from_nic(s);s->primary_ok=s->primary_checked=1;
    snprintf(s->primary_name,sizeof s->primary_name,"imagesrv-ta");snprintf(s->primary_version,sizeof s->primary_version,"v0.52.1");snprintf(s->primary_fingerprint,sizeof s->primary_fingerprint,"3fa3221ea017f9ce3493fe0fe0c180aaa5ea6293a2a399b0f14977280a074915");snprintf(s->phase,sizeof s->phase,"packages");s->progress_pct=52;
    snprintf(s->title,sizeof s->title,"Installing ImageSrv packages");snprintf(s->log,sizeof s->log,"Setting up imagesrv-server");if(view==INSTALL_FAILED)snprintf(s->error,sizeof s->error,"packages-failed: apt returned exit 100");
    snprintf(s->console_url,sizeof s->console_url,"https://10.44.10.37");snprintf(s->user,sizeof s->user,"admin");snprintf(s->output,sizeof s->output,"[10:43:02] bootstrap complete\n[10:43:08] unpacking packages\n[10:43:11] apt returned exit 100\n");s->clock=INSTALL_CLOCK_SYNCED;snprintf(s->clock_server,sizeof s->clock_server,"10.44.0.250");snprintf(s->clock_offset,sizeof s->clock_offset,"3");snprintf(s->ntp_servers,sizeof s->ntp_servers,"10.44.0.250");   /* #2144 */
    s->lab=INSTALL_LAB_CLEAN;   /* #1412: the mockup's media is a clean ISO; the lab cards set their own */
    a->focus=HIT_INSTALL_ADMIN_USER;if(view==INSTALL_DONE)arm_reboot(s,monotonic_s());}

static int finish_install(App *a,InstallBridge *b){a->install.error[0]=0;if(call(a,b,"finish","{}")){a->install.view=INSTALL_FAILED;return -1;}a->install.view=INSTALL_DONE;arm_reboot(&a->install,monotonic_s());return 0;}
static void route_engine_state(App *a,InstallBridge *b){InstallState *s=&a->install;int state=engine_state_index(s->phase);if(state<0){snprintf(s->error,sizeof s->error,"מצב מנוע לא מוכר: %s",s->phase);s->view=INSTALL_FAILED;}else if(!strcmp(s->phase,"ready"))s->view=INSTALL_DISK;else if(!strcmp(s->phase,"done"))finish_install(a,b);else if(!strcmp(s->phase,"failed"))s->view=INSTALL_FAILED;else s->view=INSTALL_PROGRESS;}

int install_start(App *a,InstallBridge *b,int demo){if(demo){install_demo(a,INSTALL_DISK);return 0;}memset(&a->install,0,sizeof a->install);a->install.active=1;a->install.view=INSTALL_DISK;a->install.disk=a->install.nic=a->install.existing_disk=-1;a->install.virt=INSTALL_VIRT_UNKNOWN;
    if(call(a,b,"inventory","{}")){return -1;}if(a->install.nic<0&&a->install.nnics==1)a->install.nic=0;   /* #2096: one NIC = that NIC, as one disk is that disk */
    seed_from_nic(&a->install);if(!a->install.hostname[0])snprintf(a->install.hostname,sizeof a->install.hostname,"imagesrv-server");if(!a->install.admin_user[0])snprintf(a->install.admin_user,sizeof a->install.admin_user,"admin");
    if(!a->install.timezone[0])snprintf(a->install.timezone,sizeof a->install.timezone,"Asia/Jerusalem");   /* #1447: Nadav's default */
    snprintf(a->install.backup_time,sizeof a->install.backup_time,"02:00");   /* #1956: Nadav's default */
    if(!call(a,b,"progress","{}")&&strcmp(a->install.phase,"ready")){route_engine_state(a,b);b->next_poll=0;}return 0;}

/* #2144: the organisation's server needs at least one address; automatic needs nothing */
int install_time_ready(const InstallState *s){if(!s->ntp_org&&!s->ntp_manual)return 1;for(const char *p=s->ntp_manual?s->manual_time:s->ntp_servers;*p;p++)if(*p!=' ')return 1;return 0;}
const char *install_backup_gb(const InstallState *s){static const char *sizes[]={"5","10","20"};if(s->backup_pick==INSTALL_BACKUP_OFF)return "";return s->backup_pick==INSTALL_BACKUP_OTHER?s->backup_other:sizes[s->backup_pick];}   /* #2865: no backup = no space kept */
int install_backup_ready(const InstallState *s){return s->backup_pick==INSTALL_BACKUP_OFF||(s->backup_time[0]&&install_backup_gb(s)[0]);}
/* The clock's wall time in the chosen zone. Returns 1 when that zone is known to this system, 0 when it
 * is UTC instead (and `zone` says "UTC") -- never another zone's time under the chosen name. */
static int clock_tm(const InstallState *s,struct tm *tm,char *zone,size_t zn){
    if(s->demo){memset(tm,0,sizeof *tm);tm->tm_year=126;tm->tm_mon=10;tm->tm_mday=4;tm->tm_hour=14;tm->tm_min=32;snprintf(zone,zn,"%s",s->timezone);return 1;}   /* the mockup's, every render */
    time_t now=time(NULL);char path[160];const char *z=s->timezone;
    int known=z[0]&&!strstr(z,"..")&&snprintf(path,sizeof path,"/usr/share/zoneinfo/%s",z)<(int)sizeof path&&access(path,R_OK)==0;
    if(known){const char *old=getenv("TZ");char saved[128]="";int had=old!=NULL;if(had)snprintf(saved,sizeof saved,"%s",old);
        setenv("TZ",z,1);tzset();localtime_r(&now,tm);if(had)setenv("TZ",saved,1);else unsetenv("TZ");tzset();snprintf(zone,zn,"%s",z);}
    else{gmtime_r(&now,tm);snprintf(zone,zn,"UTC");}   /* the live image without that zone: UTC, said */
    return known;}
int install_clock_now(const InstallState *s,char *when,size_t n,char *zone,size_t zn){
    struct tm tm;clock_tm(s,&tm,zone,zn);strftime(when,n,"%H:%M · %d/%m/%Y",&tm);return tm.tm_hour*60+tm.tm_min;}
/* #2765: the manual time starts as the clock's own, in the chosen zone -- only when that zone is known here;
 * a UTC reading under another zone's name would be an hours-wrong default, so then the person types it. */
static void seed_manual_time(InstallState *s){struct tm tm;char z[64];if(!clock_tm(s,&tm,z,sizeof z)){s->manual_time[0]=0;return;}
    strftime(s->manual_time,sizeof s->manual_time,"%Y-%m-%d %H:%M:%S",&tm);s->manual_edit_at=monotonic_s();s->manual_seeded=1;}
void install_clock_dmy(const InstallState *s,char *out,size_t n){struct tm tm;char z[64];out[0]=0;if(clock_tm(s,&tm,z,sizeof z))strftime(out,n,"%d/%m/%Y %H:%M",&tm);}

/* #2866 (mockup 2866-manual-time, Nadav 11/11): the five boxes. Every value is kept in its range, so
 * there is no "wrong format" to report; the engine's own check (clock.sh) still runs on "next". */
static const int MT_MIN[MT_BOXES]={2000,1,1,0,0},MT_MAX[MT_BOXES]={2099,12,31,23,59},MT_WIDTH[MT_BOXES]={4,2,2,2,2};
int install_mt_days(int y,int m){static const int d[12]={31,28,31,30,31,30,31,31,30,31,30,31};if(m<1||m>12)return 31;return m==2&&((y%4==0&&y%100!=0)||y%400==0)?29:d[m-1];}
int install_mt_box(int id){if(id>=HIT_INSTALL_MT_BASE&&id<HIT_INSTALL_MT_DOWN_BASE+MT_BOXES)return (id-HIT_INSTALL_MT_BASE)%MT_BOXES;return -1;}
static int mt_hi(const int *v,int i){return i==MT_DAY?install_mt_days(v[MT_YEAR],v[MT_MONTH]):MT_MAX[i];}
int install_mt_values(const InstallState *s,int *v){int sec=0;
    if(sscanf(s->manual_time,"%d-%d-%d %d:%d:%d",&v[0],&v[1],&v[2],&v[3],&v[4],&sec)>=5){int ok=1;for(int i=0;i<MT_BOXES;i++)ok&=v[i]>=MT_MIN[i]&&v[i]<=mt_hi(v,i);if(ok)return 1;}
    struct tm tm;char z[64];clock_tm(s,&tm,z,sizeof z);v[0]=tm.tm_year+1900;v[1]=tm.tm_mon+1;v[2]=tm.tm_mday;v[3]=tm.tm_hour;v[4]=tm.tm_min;
    if(v[0]<MT_MIN[0]){v[0]=MT_MIN[0];}if(v[0]>MT_MAX[0]){v[0]=MT_MAX[0];}return 0;}
/* the boxes' values become manual_time -- typed now, so the seconds start at 00 and the install adds the time since */
static void mt_store(InstallState *s,int *v){int dm=install_mt_days(v[MT_YEAR],v[MT_MONTH]);if(v[MT_DAY]>dm)v[MT_DAY]=dm;   /* 31/1 -> February: the 28th (29th) */
    snprintf(s->manual_time,sizeof s->manual_time,"%04d-%02d-%02d %02d:%02d:00",v[0],v[1],v[2],v[3],v[4]);s->manual_edit_at=monotonic_s();s->manual_seeded=0;s->field_error[20][0]=0;}
/* ▲ (+1) / ▼ (-1): round within the box -- 59 -> 00, the month's last day -> 1 -- and no carry to the next */
static void mt_step(InstallState *s,int i,int d){int v[MT_BOXES];install_mt_values(s,v);int lo=MT_MIN[i],hi=mt_hi(v,i);v[i]+=d;if(v[i]>hi)v[i]=lo;if(v[i]<lo)v[i]=hi;s->mt_buf[0]=0;mt_store(s,v);}
/* can the digits `t` still become a value in [lo,hi] with the box's width? */
static int mt_prefix(const char *t,int w,int lo,int hi){long p=atol(t),scale=1;for(int k=(int)strlen(t);k<w;k++)scale*=10;return p*scale<=hi&&(p+1)*scale-1>=lo;}
/* a digit typed into box i (the keyboard or the one on the screen): it extends what was typed since the
 * box was arrived at, or starts again; a value in range is taken at once, a year when it has four digits;
 * a digit that cannot make a value is not taken. 0 = Backspace: the last typed digit goes. */
static void mt_type(InstallState *s,int i,int ch){int v[MT_BOXES];install_mt_values(s,v);size_t n=strlen(s->mt_buf);
    if(!ch){if(n)s->mt_buf[n-1]=0;return;}
    for(int pass=0;pass<2;pass++){char t[8];size_t k=pass||n>=(size_t)MT_WIDTH[i]?0:n;memcpy(t,s->mt_buf,k);t[k]=(char)ch;t[k+1]=0;
        int x=atoi(t),lo=MT_MIN[i],hi=mt_hi(v,i);
        if((int)strlen(t)>=(i==MT_YEAR?4:1)&&x>=lo&&x<=hi){snprintf(s->mt_buf,sizeof s->mt_buf,"%s",t);v[i]=x;mt_store(s,v);return;}
        if((int)strlen(t)<MT_WIDTH[i]&&mt_prefix(t,MT_WIDTH[i],lo,hi)){snprintf(s->mt_buf,sizeof s->mt_buf,"%s",t);return;}
        if(!k)return;}}

/* #1310: green is a positive answer to THIS address -- edits reset it (below) */
int install_role_ready(const InstallState *s){return !s->secondary||(s->primary_checked&&s->primary_ok);}
/* #1632: root's password (chosen here, Nadav 24/10) follows the admin's rules */
void install_password_rules(const char *pw,int *letter,int *digit,int *special){*letter=*digit=*special=0;for(const char *p=pw;*p;p++){int l=(*p>='A'&&*p<='Z')||(*p>='a'&&*p<='z'),d=*p>='0'&&*p<='9';*letter|=l;*digit|=d;*special|=!l&&!d;}}
static int strong(const char *pw,const char *confirm){int letter,digit,special;install_password_rules(pw,&letter,&digit,&special);return strlen(pw)>=8&&letter&&digit&&special&&!strcmp(pw,confirm);}
int install_password_ready(const InstallState *s){return s->admin_user[0]&&strong(s->password,s->confirm)&&strong(s->root_password,s->root_confirm);}
static char *field(InstallState *s,int id,size_t *n){switch(id){case HIT_INSTALL_PRIMARY_URL:*n=sizeof s->primary_url;return s->primary_url;case HIT_INSTALL_ADDRESS:*n=sizeof s->address;return s->address;case HIT_INSTALL_NETMASK:*n=sizeof s->netmask;return s->netmask;case HIT_INSTALL_GATEWAY:*n=sizeof s->gateway;return s->gateway;case HIT_INSTALL_DNS:*n=sizeof s->dns;return s->dns;case HIT_INSTALL_HOSTNAME:*n=sizeof s->hostname;return s->hostname;case HIT_INSTALL_TIMEZONE:*n=sizeof s->timezone;return s->timezone;case HIT_INSTALL_ADMIN_USER:*n=sizeof s->admin_user;return s->admin_user;case HIT_INSTALL_PASSWORD:*n=sizeof s->password;return s->password;case HIT_INSTALL_CONFIRM:*n=sizeof s->confirm;return s->confirm;case HIT_INSTALL_ROOT_PASSWORD:*n=sizeof s->root_password;return s->root_password;case HIT_INSTALL_ROOT_CONFIRM:*n=sizeof s->root_confirm;return s->root_confirm;case HIT_INSTALL_NTP_SERVERS:*n=sizeof s->ntp_servers;return s->ntp_servers;case HIT_INSTALL_BACKUP_OTHER_GB:*n=sizeof s->backup_other;return s->backup_other;case HIT_INSTALL_BACKUP_TIME:*n=sizeof s->backup_time;return s->backup_time;default:*n=0;return NULL;}}
/* the screen's text fields, in its order. round/1108j: #2764 moved the zone to the clock step and #2765 added
 * the manual time, while #2778's keyboard reads this list -- the clock step's fields are here, or F5 and a click
 * open nothing there. stops() and home() take the clock step before this list, so its ring is unchanged. */
static int fields(InstallState *s,int *ids){int n=0;if(s->view==INSTALL_ROLE&&s->secondary)ids[n++]=HIT_INSTALL_PRIMARY_URL;else if(s->view==INSTALL_NETWORK&&s->static_mode){ids[n++]=HIT_INSTALL_ADDRESS;ids[n++]=HIT_INSTALL_NETMASK;ids[n++]=HIT_INSTALL_GATEWAY;ids[n++]=HIT_INSTALL_DNS;}else if(s->view==INSTALL_HOSTNAME)ids[n++]=HIT_INSTALL_HOSTNAME;else if(s->view==INSTALL_TIME){ids[n++]=HIT_INSTALL_TIMEZONE;if(s->ntp_org)ids[n++]=HIT_INSTALL_NTP_SERVERS;if(s->ntp_manual)for(int i=0;i<MT_BOXES;i++)ids[n++]=HIT_INSTALL_MT_BASE+i;}else if(s->view==INSTALL_BACKUP){if(s->backup_pick==INSTALL_BACKUP_OTHER)ids[n++]=HIT_INSTALL_BACKUP_OTHER_GB;if(s->backup_pick!=INSTALL_BACKUP_OFF)ids[n++]=HIT_INSTALL_BACKUP_TIME;}else if(s->view==INSTALL_ADMIN){ids[n++]=HIT_INSTALL_ADMIN_USER;ids[n++]=HIT_INSTALL_PASSWORD;ids[n++]=HIT_INSTALL_CONFIRM;ids[n++]=HIT_INSTALL_ROOT_PASSWORD;ids[n++]=HIT_INSTALL_ROOT_CONFIRM;}return n;}
/* #1206: the keyboard ring. The ESXi web console delivers the arrows but
 * swallows Tab, so Up/Down (and Tab/Shift+Tab) walk every control on the
 * screen -- radio options, fields, the inline check button. Landing on a
 * radio option selects it: the highlighted option is the chosen one, as in
 * the disk list. The disk screen keeps its own handler below. */
#define INSTALL_MAX_STOPS (INSTALL_MAX_NICS+8)
static int stops(InstallState *s,int *ids){int n=0;if(s->view==INSTALL_ROLE){ids[n++]=HIT_INSTALL_PRIMARY;ids[n++]=HIT_INSTALL_SECONDARY;if(s->secondary){ids[n++]=HIT_INSTALL_PRIMARY_URL;ids[n++]=HIT_INSTALL_CHECK_PRIMARY;}return n;}if(s->view==INSTALL_NETWORK){for(int i=0;i<s->nnics;i++)ids[n++]=HIT_INSTALL_NIC_BASE+i;ids[n++]=s->static_mode?HIT_INSTALL_STATIC:HIT_INSTALL_DHCP;}if(s->view==INSTALL_TIME){ids[n++]=HIT_INSTALL_TIMEZONE;ids[n++]=HIT_INSTALL_NTP_AUTO;ids[n++]=HIT_INSTALL_NTP_ORG;if(s->ntp_org)ids[n++]=HIT_INSTALL_NTP_SERVERS;ids[n++]=HIT_INSTALL_NTP_MANUAL;if(s->ntp_manual)for(int i=0;i<MT_BOXES;i++)ids[n++]=HIT_INSTALL_MT_BASE+i;return n;}   /* #2765: the screen's own order; #2866: the five boxes, year to minute */if(s->view==INSTALL_BACKUP){for(int i=0;i<=INSTALL_BACKUP_OTHER;i++)ids[n++]=HIT_INSTALL_BACKUP_BASE+i;   /* #2865: the screen's order -- the five options, then the fields' row (none with no backup) */
    ids[n++]=HIT_INSTALL_BACKUP_OFF;return n+fields(s,ids+n);}return n+fields(s,ids+n);}
static int home(InstallState *s){int ids[8];if(s->view==INSTALL_TIME)return HIT_INSTALL_NTP_AUTO;if(s->view==INSTALL_BACKUP)return s->backup_pick==INSTALL_BACKUP_OFF?HIT_INSTALL_BACKUP_OFF:HIT_INSTALL_BACKUP_BASE+s->backup_pick;if(fields(s,ids))return ids[0];if(s->view==INSTALL_ROLE)return s->secondary?HIT_INSTALL_SECONDARY:HIT_INSTALL_PRIMARY;if(s->view==INSTALL_NETWORK&&s->nic>=0)return HIT_INSTALL_NIC_BASE+s->nic;return 0;}
/* #2096: a field's message belongs to its last check -- a later screen's slots
 * are emptied when it is entered (the step-1 dry run had already said "invalid
 * NIC" for the empty interface), and a slot when its field changes */
static const int SCREEN_SLOTS[][2]={[INSTALL_DISK]={0,0},[INSTALL_ROLE]={1,2},[INSTALL_NETWORK]={3,8},[INSTALL_HOSTNAME]={9,9},[INSTALL_TIME]={17,17},[INSTALL_BACKUP]={18,19},[INSTALL_ADMIN]={10,13}};
static void clear_screen_errors(InstallState *s){if(s->view<INSTALL_DISK||s->view>INSTALL_ADMIN)return;for(int i=SCREEN_SLOTS[s->view][0];i<=SCREEN_SLOTS[s->view][1];i++)s->field_error[i][0]=0;if(s->view==INSTALL_TIME)s->field_error[14][0]=s->field_error[20][0]=0;if(s->view==INSTALL_ADMIN)s->field_error[15][0]=s->field_error[16][0]=0;}
static int slot_of(int id){switch(id){case HIT_INSTALL_PRIMARY_URL:return 2;case HIT_INSTALL_ADDRESS:return 5;case HIT_INSTALL_NETMASK:return 6;case HIT_INSTALL_GATEWAY:return 7;case HIT_INSTALL_DNS:return 8;case HIT_INSTALL_HOSTNAME:return 9;case HIT_INSTALL_ADMIN_USER:return 10;case HIT_INSTALL_PASSWORD:return 11;case HIT_INSTALL_CONFIRM:return 12;case HIT_INSTALL_TIMEZONE:return 14;case HIT_INSTALL_ROOT_PASSWORD:return 15;case HIT_INSTALL_ROOT_CONFIRM:return 16;case HIT_INSTALL_NTP_SERVERS:return 17;case HIT_INSTALL_BACKUP_OTHER_GB:return 18;case HIT_INSTALL_BACKUP_TIME:return 19;default:return -1;}}
static void edited(InstallState *s,int id){int i=slot_of(id);if(i>=0)s->field_error[i][0]=0;
    if(id==HIT_INSTALL_TIMEZONE&&s->ntp_manual&&s->manual_seeded)seed_manual_time(s);}   /* the seeded text was in the old zone; #2866: a box changed is mt_store's */
static void pick_nic(InstallState *s,int i){s->nic=i;s->field_error[3][0]=0;seed_from_nic(s);}
/* #2144: the field's message belongs to the organisation's server; automatic has none */
static void pick_ntp(InstallState *s,int mode){s->ntp_org=mode==1;s->ntp_manual=mode==2;if(mode!=1)s->field_error[17][0]=0;if(mode!=2)s->field_error[20][0]=0;
    if(mode==2&&!s->manual_time[0])seed_manual_time(s);}   /* #2765: 0 automatic, 1 the organisation's server, 2 manual */
/* #1956: a refused size belongs to that size. #2865: landing on "בלי גיבוי כרגע" (the ring) does not
 * choose it -- turning the backup off is a choice made on purpose (Space or a click), not one the arrows
 * walk past on the way to the hour; every other option is chosen by landing, as before. */
static void pick_backup(InstallState *s,int i){s->backup_pick=i;s->field_error[18][0]=0;}
static void land(App *a,int id){InstallState *s=&a->install;a->focus=id;if(id==HIT_INSTALL_PRIMARY)s->secondary=0;else if(id==HIT_INSTALL_SECONDARY)s->secondary=1;else if(id==HIT_INSTALL_DHCP)s->static_mode=0;else if(id==HIT_INSTALL_STATIC){s->static_mode=1;seed_from_nic(s);}else if(id>=HIT_INSTALL_NIC_BASE&&id<HIT_INSTALL_NIC_BASE+s->nnics)pick_nic(s,id-HIT_INSTALL_NIC_BASE);else if(id==HIT_INSTALL_NTP_AUTO)pick_ntp(s,0);else if(id==HIT_INSTALL_NTP_ORG)pick_ntp(s,1);else if(id==HIT_INSTALL_NTP_MANUAL)pick_ntp(s,2);else if(id>=HIT_INSTALL_BACKUP_BASE&&id<=HIT_INSTALL_BACKUP_BASE+INSTALL_BACKUP_OTHER)pick_backup(s,id-HIT_INSTALL_BACKUP_BASE);}
static void move_focus(App *a,int dir){int ids[INSTALL_MAX_STOPS],n=stops(&a->install,ids),at=-1,h=home(&a->install);if(!n)return;for(int i=0;i<n;i++)if(ids[i]==a->focus)at=i;if(at<0){for(int i=0;i<n;i++)if(ids[i]==h)at=i;if(at>=0){a->focus=h;return;}at=dir>0?-1:0;}land(a,ids[(at+dir+n)%n]);}
/* #2826: on the network screen Tab walks the stops without choosing. The NIC list is one
 * stop -- the chosen row -- and nothing is chosen by landing: Tab had moved the choice to
 * eth1 on the way to the IP field (ESXi 10/11, twice), and re-seeded the static fields.
 * The arrows still walk every row and choose by landing (#1206); Space keeps its role. */
static int nic_row(const InstallState *s,int id){return id>=HIT_INSTALL_NIC_BASE&&id<HIT_INSTALL_NIC_BASE+s->nnics;}
static void tab_focus(App *a,int dir){InstallState *s=&a->install;if(s->view!=INSTALL_NETWORK){move_focus(a,dir);return;}
    int all[INSTALL_MAX_STOPS],n=stops(s,all),ids[INSTALL_MAX_STOPS],m=0,at=-1,chosen=HIT_INSTALL_NIC_BASE+(s->nic>=0?s->nic:0);
    for(int i=0;i<n;i++)if(!nic_row(s,all[i])||all[i]==chosen)ids[m++]=all[i];
    if(!m)return;
    for(int i=0;i<m;i++)if(ids[i]==a->focus||(nic_row(s,a->focus)&&nic_row(s,ids[i])))at=i;
    if(at<0){int h=home(s);for(int i=0;i<m;i++)if(ids[i]==h){a->focus=h;return;}at=dir>0?-1:0;}   /* like move_focus: a focus off the list lands home first */
    a->focus=ids[(at+dir+m)%m];}
/* #2826: a space is never part of an address, a mask, a gateway or the DNS list */
static int no_space_field(int id){return id==HIT_INSTALL_ADDRESS||id==HIT_INSTALL_NETMASK||id==HIT_INSTALL_GATEWAY||id==HIT_INSTALL_DNS;}
/* Focus follows the screen: after next/back the old field id would keep
 * receiving keystrokes (typed on the admin screen, landed in the hostname;
 * ESXi 21/09), and the first Tab only moved it here. */
static void refocus(App *a){a->focus=home(&a->install);}
static int any_errors(const InstallState *s){for(int i=0;i<21;i++)if(s->field_error[i][0])return 1;return 0;}
static int screen_errors(const InstallState *s,int view){int first=0,last=13;if(view==INSTALL_DISK)last=0;else if(view==INSTALL_ROLE){first=1;last=2;}else if(view==INSTALL_NETWORK){first=3;last=8;}else if(view==INSTALL_HOSTNAME)first=last=9;else if(view==INSTALL_TIME){if(s->field_error[14][0]||s->field_error[20][0])return 1;first=last=17;}else if(view==INSTALL_BACKUP){first=18;last=19;}else if(view==INSTALL_ADMIN){if(s->field_error[15][0]||s->field_error[16][0])return 1;first=10;last=13;}for(int i=first;i<=last;i++)if(s->field_error[i][0])return 1;return 0;}
static void back(App *a){InstallState *s=&a->install;if(s->view==INSTALL_FAILED){s->view=INSTALL_DISK;refocus(a);return;}if(s->view>INSTALL_DISK&&s->view<=INSTALL_SUMMARY){s->view--;refocus(a);}}
static void check_primary_call(App *a,InstallBridge *b){char json[512],*p=json;size_t n=sizeof json;*p++='{';n--;json_pair(&p,&n,"primary_url",a->install.primary_url,0);if(n>1){*p++='}';*p=0;}a->install.error[0]=0;a->install.primary_checked=1;a->install.primary_ok=0;a->install.primary_name[0]=a->install.primary_version[0]=a->install.primary_fingerprint[0]=0;if(call(a,b,"check-primary",json)){a->install.primary_ok=0;snprintf(a->install.primary_error,sizeof a->install.primary_error,"פעולת הגשר נכשלה: check-primary");}else snprintf(a->install.primary_error,sizeof a->install.primary_error,"%s",a->install.error);a->install.error[0]=0;}
static void next(App *a,InstallBridge *b){InstallState *s=&a->install;if(s->view==INSTALL_DISK&&(s->disk<0||!s->disk_ack))return;if(s->view==INSTALL_SUMMARY){char json[4096];config_json(a,json,sizeof json,0);s->error[0]=0;if(!call(a,b,"apply",json)&&!any_errors(s)&&!s->error[0]){snprintf(s->phase,sizeof s->phase,"partitioning");s->progress_pct=0;s->view=INSTALL_PROGRESS;b->next_poll=0;}return;}char json[4096];int view=s->view,step=view==INSTALL_ADMIN?0:(view==INSTALL_DISK?1:(view==INSTALL_TIME?6:(view==INSTALL_BACKUP?7:view-INSTALL_DISK)));   /* #2144: 4 is the bridge's "passwords only" */config_json(a,json,sizeof json,step);s->error[0]=0;if(!call(a,b,"validate",json)&&!screen_errors(s,view)){s->view++;clear_screen_errors(s);refocus(a);}}
/* #1250: the countdown stops first, so a reboot that returns is reported once
 * and never retried on every tick. A failed eject is logged and does not stop
 * the restart -- the done screen keeps "remove the media" in front of the
 * person (principle 5: reported, not swallowed). */
static void reboot_or_report(App *a,InstallBridge *b){InstallState *s=&a->install;cancel_reboot(s);s->error[0]=0;call(a,b,"eject","{}");if(s->error[0])fprintf(stderr,"native-gui: eject: %s\n",s->error);if(!call(a,b,"reboot","{}"))snprintf(s->error,sizeof s->error,"פקודת reboot חזרה בלי להפעיל מחדש");}
static void boot_local(App *a,InstallBridge *b){a->install.error[0]=0;if(!call(a,b,"boot-local","{}"))snprintf(a->install.error,sizeof a->install.error,"פקודת boot-local חזרה בלי להפעיל מחדש");}
static void choose(App *a,InstallBridge *b,int id){InstallState *s=&a->install;if(id==HIT_INSTALL_BACK){back(a);return;}if(id==HIT_INSTALL_NEXT){if(s->view==INSTALL_DONE)reboot_or_report(a,b);else if((s->view!=INSTALL_ADMIN||install_password_ready(s))&&(s->view!=INSTALL_ROLE||install_role_ready(s))&&(s->view!=INSTALL_TIME||install_time_ready(s))&&(s->view!=INSTALL_BACKUP||install_backup_ready(s)))next(a,b);return;}if(id==HIT_INSTALL_PRIMARY)s->secondary=0;else if(id==HIT_INSTALL_SECONDARY){s->secondary=1;refocus(a);}else if(id==HIT_INSTALL_CHECK_PRIMARY)check_primary_call(a,b);else if(id==HIT_INSTALL_DHCP)s->static_mode=0;else if(id==HIT_INSTALL_STATIC){s->static_mode=1;seed_from_nic(s);refocus(a);}else if(id==HIT_INSTALL_NTP_AUTO){pick_ntp(s,0);a->focus=id;}else if(id==HIT_INSTALL_NTP_ORG){pick_ntp(s,1);a->focus=HIT_INSTALL_NTP_SERVERS;}else if(id==HIT_INSTALL_NTP_MANUAL){pick_ntp(s,2);a->focus=HIT_INSTALL_MT_BASE+MT_YEAR;}else if(install_mt_box(id)>=0&&s->ntp_manual){int i=install_mt_box(id);if(id>=HIT_INSTALL_MT_DOWN_BASE)mt_step(s,i,-1);else if(id>=HIT_INSTALL_MT_UP_BASE)mt_step(s,i,1);a->focus=HIT_INSTALL_MT_BASE+i;}   /* #2866: ▲▼ and the box itself */else if(id>=HIT_INSTALL_BACKUP_BASE&&id<HIT_INSTALL_BACKUP_BASE+INSTALL_BACKUP_OTHER){pick_backup(s,id-HIT_INSTALL_BACKUP_BASE);a->focus=id;}else if(id==HIT_INSTALL_BACKUP_BASE+INSTALL_BACKUP_OTHER){pick_backup(s,INSTALL_BACKUP_OTHER);a->focus=HIT_INSTALL_BACKUP_OTHER_GB;}else if(id==HIT_INSTALL_BACKUP_OFF){pick_backup(s,INSTALL_BACKUP_OFF);a->focus=id;}else if(id==HIT_INSTALL_RETRY){s->view=INSTALL_DISK;s->disk_ack=0;refocus(a);}else if(id==HIT_INSTALL_DISK_ACK&&s->disk>=0)s->disk_ack=!s->disk_ack;else if(id==HIT_INSTALL_BOOT_LOCAL)boot_local(a,b);else if(id==HIT_INSTALL_SHOW_PASSWORD)s->show_password=!s->show_password;else if(id==HIT_INSTALL_SHOW_CONFIRM)s->show_confirm=!s->show_confirm;else if(id==HIT_INSTALL_SHOW_ROOT)s->show_root=!s->show_root;else if(id==HIT_INSTALL_SHOW_ROOT_CONFIRM)s->show_root_confirm=!s->show_root_confirm;else if(id==HIT_INSTALL_TECHNICAL)s->technical_open=!s->technical_open;else if(id==HIT_INSTALL_CANCEL_REBOOT)cancel_reboot(s);else if(id==HIT_INSTALL_OUTPUT_UP){s->output_scroll-=5;if(s->output_scroll<0)s->output_scroll=0;}else if(id==HIT_INSTALL_OUTPUT_DOWN)s->output_scroll+=5;else if(id>=HIT_INSTALL_DISK_BASE&&id<HIT_INSTALL_DISK_BASE+s->ndisks){int d=id-HIT_INSTALL_DISK_BASE;if(!s->disks[d].iso){install_pick_disk(s,d);s->disk_ack=0;}}else if(id>=HIT_INSTALL_RAID_BASE&&id<HIT_INSTALL_RAID_BASE+RAID_CHOICES)install_raid_set(s,id-HIT_INSTALL_RAID_BASE);else if(id>=HIT_INSTALL_NIC_BASE&&id<HIT_INSTALL_NIC_BASE+s->nnics)pick_nic(s,id-HIT_INSTALL_NIC_BASE);else if(id>=HIT_INSTALL_SUMMARY_BASE&&id<HIT_INSTALL_SUMMARY_BASE+7){s->view=INSTALL_DISK+id-HIT_INSTALL_SUMMARY_BASE;refocus(a);}else{size_t n;if(field(s,id,&n))a->focus=id;}}

/* #2777: a field the focus has just come to is "selected" -- the first character
 * typed replaces what it holds, and Backspace empties it. The network fields are
 * seeded from the NIC's lease (#2096); typed after the seed, 10.0.0.2 became
 * "10.0.2.1510.0.0.2" and the step would not go on (metal and QEMU, 09/11). The
 * focus is compared with the one the previous key saw, so a click, Tab, an arrow
 * or a new screen all count as arriving; Caps Lock or Alt+Shift in the middle do not. */
static void select_on_arrival(App *a,const Event *e){InstallState *s=&a->install;
    if(a->focus!=s->edit_seen){s->edit_field=0;s->edit_seen=a->focus;}
    if(e->type!=UIEV_CHAR&&!(e->type==UIEV_KEY&&e->key==KEYSYM_BACKSPACE))return;
    size_t n;char *v=field(s,a->focus,&n);if(!v||s->edit_field==a->focus)return;
    s->edit_field=a->focus;v[0]=0;   /* the key itself is applied below, as before */
}
/* #2776: the keyboard alone reaches every control (a KVM's mouse is not taken,
 * #2774; the ESXi console has none). The screens stops() leaves without a ring
 * get one here: on the disk screen the list and the RAID choice are one stop
 * each -- Up/Down and Left/Right choose in them, as before, and landing never
 * chooses a disk (#2147) -- then "I understand" and "boot from the disk"; the
 * summary's "שינוי" links; the details toggle; "נסה שוב"; "בטל"; and on the
 * admin screen the eye after each password. -1 = the screen keeps stops(). */
static int ring_2776(App *a,int *ids){InstallState *s=&a->install;int n=0;
    switch(s->view){
    case INSTALL_DISK:ids[n++]=HIT_INSTALL_DISK_BASE+(s->disk>=0?s->disk:0);if(install_raid_offered(s))ids[n++]=HIT_INSTALL_RAID_BASE+s->raid;
        if(s->disk>=0){ids[n++]=HIT_INSTALL_DISK_ACK;}if(s->existing_disk>=0&&s->existing_disk<s->ndisks){ids[n++]=HIT_INSTALL_BOOT_LOCAL;}return n;
    case INSTALL_SUMMARY:for(int i=0;i<7;i++)ids[n++]=HIT_INSTALL_SUMMARY_BASE+i;return n;
    case INSTALL_PROGRESS:ids[n++]=HIT_INSTALL_TECHNICAL;return n;
    case INSTALL_FAILED:ids[n++]=HIT_INSTALL_RETRY;return n;
    case INSTALL_DONE:if(s->reboot_at>0)ids[n++]=HIT_INSTALL_CANCEL_REBOOT;return n;
    case INSTALL_ADMIN:{int base[INSTALL_MAX_STOPS],m=stops(s,base);for(int i=0;i<m;i++){ids[n++]=base[i];
        int eye=base[i]==HIT_INSTALL_PASSWORD?HIT_INSTALL_SHOW_PASSWORD:base[i]==HIT_INSTALL_CONFIRM?HIT_INSTALL_SHOW_CONFIRM:base[i]==HIT_INSTALL_ROOT_PASSWORD?HIT_INSTALL_SHOW_ROOT:base[i]==HIT_INSTALL_ROOT_CONFIRM?HIT_INSTALL_SHOW_ROOT_CONFIRM:0;
        if(eye)ids[n++]=eye;}return n;}
    default:return -1;}}
/* the disk list and the RAID choice are one stop whichever row/chip is current */
static int same_stop(int focus,int id){if(focus==id)return 1;
    if(id>=HIT_INSTALL_DISK_BASE&&id<HIT_INSTALL_DISK_BASE+INSTALL_MAX_DISKS)return focus>=HIT_INSTALL_DISK_BASE&&focus<HIT_INSTALL_DISK_BASE+INSTALL_MAX_DISKS;
    if(id>=HIT_INSTALL_RAID_BASE&&id<HIT_INSTALL_RAID_BASE+RAID_CHOICES){return focus>=HIT_INSTALL_RAID_BASE&&focus<HIT_INSTALL_RAID_BASE+RAID_CHOICES;}return 0;}
static int is_eye(int id){return id==HIT_INSTALL_SHOW_PASSWORD||id==HIT_INSTALL_SHOW_CONFIRM||id==HIT_INSTALL_SHOW_ROOT||id==HIT_INSTALL_SHOW_ROOT_CONFIRM;}
/* Tab/Shift+Tab walk the ring (and Up/Down on the admin screen, as stops() did);
 * Space presses the control in focus; Enter stays the screen's own action, except
 * on a "שינוי" link -- a focused link opens its step and never starts the install.
 * Returns 1 when the key was taken here. */
static int keys_2776(App *a,InstallBridge *b,const Event *e){InstallState *s=&a->install;
    select_on_arrival(a,e);
    int ids[INSTALL_MAX_STOPS],n=ring_2776(a,ids);if(n<0)return 0;
    int key=e->type==UIEV_KEY?e->key:0,space=e->type==UIEV_CHAR&&e->ch==' ',f=a->focus;
    int dir=key==KEYSYM_TAB?1:key==KEYSYM_BACKTAB?-1:0;
    if(!dir&&s->view==INSTALL_ADMIN)dir=key==KEYSYM_DOWN?1:key==KEYSYM_UP?-1:0;
    if(dir){if(!n)return 1;int at=-1;for(int i=0;i<n;i++)if(same_stop(f,ids[i]))at=i;if(at<0)at=dir>0?-1:0;a->focus=ids[(at+dir+n)%n];return 1;}
    int link=s->view==INSTALL_SUMMARY&&f>=HIT_INSTALL_SUMMARY_BASE&&f<HIT_INSTALL_SUMMARY_BASE+7;
    if(link&&(space||key==KEYSYM_ENTER)){choose(a,b,f);return 1;}
    if(!space&&!(key==KEYSYM_ENTER&&s->view==INSTALL_PROGRESS))return 0;
    if(s->view==INSTALL_DISK&&f==HIT_INSTALL_BOOT_LOCAL){boot_local(a,b);return 1;}
    if(s->view==INSTALL_PROGRESS&&f==HIT_INSTALL_TECHNICAL&&key==KEYSYM_ENTER){s->technical_open=!s->technical_open;return 1;}
    if(s->view==INSTALL_FAILED&&f==HIT_INSTALL_RETRY){choose(a,b,f);return 1;}
    if(s->view==INSTALL_DONE&&f==HIT_INSTALL_CANCEL_REBOOT){cancel_reboot(s);a->focus=0;return 1;}
    if(s->view==INSTALL_ADMIN&&is_eye(f)){choose(a,b,f);return 1;}
    return 0;}

/* #2778 (Nadav 09/11): mouse only. A click on a text field opens the keyboard
 * on the screen (install_osk.h, drawn by screens_install_osk.c); a field the
 * keys reached it by does not -- a keyboard has no use for it. Its keys are
 * the physical keyboard's events, so "selected on arrival" (#2777), the field
 * rules and a password's mask are those of typing, and the physical keyboard
 * keeps working under it. "סיום" and F5 close it, and so does leaving the
 * screen; on a control that is not a field (the eye, a radio) it is hidden and
 * comes back on the next field -- Tab through the admin screen keeps it.
 * It opens in the middle of the screen and its grip drags it; where it was put
 * it stays while the installer runs. It never jumps by itself: the field in
 * focus is shown in its preview row as well (screens_install_osk.c). */
static int on_screen_field(InstallState *s,int id){int ids[8],n=fields(s,ids);for(int i=0;i<n;i++)if(ids[i]==id)return 1;return 0;}
int install_text_fields(InstallState *s){int ids[8];return fields(s,ids);}
/* F5 (Nadav 09/11; free in the installer -- Alt+F5 is input.c's VT switch): shown, it
 * closes; otherwise it opens on the field in focus, or on the screen's first field */
static void osk_f5(App *a){InstallState *s=&a->install;int ids[8],n=fields(s,ids);
    if(s->osk==s->view&&on_screen_field(s,a->focus)){s->osk=s->osk_shift=0;return;}
    if(!n)return;
    if(!on_screen_field(s,a->focus))a->focus=ids[0];
    s->osk=s->view;}
static int osk_press(App *a,InstallBridge *b,int id);
/* the grip held (Event.down, input.c): the keyboard follows the pointer, inside the screen */
static void osk_drag_to(App *a,const Event *e){InstallState *s=&a->install;double k=a->scale>0?a->scale:1;
    if(!s->osk_drag)return;
    if(!e->down){s->osk_drag=0;return;}
    s->osk_x=fmax(0,fmin(e->x/k-s->osk_gx,s->osk_sw-s->osk_w));s->osk_y=fmax(0,fmin(e->y/k-s->osk_gy,s->osk_sh-s->osk_h));s->osk_placed=1;}
static int install_event(App *a,InstallBridge *b,const Event *e){InstallState *s=&a->install;if(e->type==UIEV_MOVE){a->ptr_x=e->x;a->ptr_y=e->y;a->ptr_visible=!e->is_touch;osk_drag_to(a,e);return 0;}
if(e->type==UIEV_CLICK){a->ptr_x=e->x;a->ptr_y=e->y;s->osk_drag=0;int id=app_hit(a,e->x,e->y);if(osk_press(a,b,id))return 0;if(id==HIT_INSTALL_OSK_TOGGLE){osk_f5(a);return 0;}choose(a,b,id);return 0;}   /* #2969: a click on a field only moves the focus; the keyboard opens from F5 or the footer's button (a touch screen has that button too) */
if(e->type==UIEV_KEY&&e->key==KEYSYM_F5){osk_f5(a);return 0;}   /* #2778 */if(e->type==UIEV_SCROLL&&(s->view==INSTALL_FAILED||(s->view==INSTALL_PROGRESS&&s->technical_open))){s->output_scroll-=e->delta*3;if(s->output_scroll<0)s->output_scroll=0;return 0;}/* keyboard-only servers (a rack has a keyboard, rarely a mouse): on the disk
 * screen Up/Down pick the disk, Space ticks "I understand"; Space also
 * toggles the technical details on the progress screen. */
if(e->type==UIEV_CHAR&&e->ch==' '&&no_space_field(a->focus))return 0;   /* #2826: before "selected on arrival" empties the field */
if(keys_2776(a,b,e))return 0;   /* #2776/#2777: every control from the keyboard; a field arrived at is selected */
/* #2866: on a box of the manual time, ↑↓ change its value and digits are typed into it; Tab, Enter and Esc are the screen's */
if(s->view==INSTALL_TIME&&s->ntp_manual&&install_mt_box(a->focus)>=0){int i=install_mt_box(a->focus);
    if(s->edit_field!=a->focus){s->edit_field=a->focus;s->mt_buf[0]=0;}   /* arrived: what was typed in another box is not this one's */
    if(e->type==UIEV_KEY&&(e->key==KEYSYM_UP||e->key==KEYSYM_DOWN)){mt_step(s,i,e->key==KEYSYM_UP?1:-1);return 0;}
    if(e->type==UIEV_CHAR&&e->ch>='0'&&e->ch<='9'){mt_type(s,i,(int)e->ch);return 0;}
    if(e->type==UIEV_KEY&&e->key==KEYSYM_BACKSPACE){mt_type(s,i,0);return 0;}
    if(e->type==UIEV_CHAR)return 0;}   /* a letter in a box of numbers: nothing */
if(s->view==INSTALL_DISK&&e->type==UIEV_CHAR&&e->ch==' '){if(s->disk>=0)s->disk_ack=!s->disk_ack;return 0;}
if(s->view==INSTALL_PROGRESS&&e->type==UIEV_CHAR&&e->ch==' '){s->technical_open=!s->technical_open;return 0;}
if(s->view==INSTALL_DISK&&e->type==UIEV_KEY&&(e->key==KEYSYM_UP||e->key==KEYSYM_DOWN)){int d=s->disk,old=d,step=e->key==KEYSYM_DOWN?1:-1;for(int i=0;i<s->ndisks;i++){d+=step;if(d<0)d=s->ndisks-1;if(d>=s->ndisks)d=0;if(!s->disks[d].iso){s->disk=d;if(d!=old)s->disk_ack=0;if(s->raid!=RAID_NONE&&!install_disk_suitable(&s->disks[d]))s->raid=RAID_NONE;break;}}return 0;}
/* #1989: Left/Right walk the RAID choices the disks allow (none on a VM) */
if(s->view==INSTALL_DISK&&e->type==UIEV_KEY&&(e->key==KEYSYM_LEFT||e->key==KEYSYM_RIGHT)){install_raid_step(s,e->key==KEYSYM_LEFT?1:-1);return 0;}
/* #1206: Space outside a text field presses the focused inline button, and
 * on the network screen flips DHCP/static without walking past the other
 * NIC rows (walking would re-select them); static moves focus to the IP. */
if(e->type==UIEV_CHAR&&e->ch==' '){size_t n;if(!field(s,a->focus,&n)){if(s->view==INSTALL_ROLE&&s->secondary&&a->focus==HIT_INSTALL_CHECK_PRIMARY)check_primary_call(a,b);else if(s->view==INSTALL_NETWORK){if(!s->static_mode)choose(a,b,HIT_INSTALL_STATIC);else{s->static_mode=0;if(a->focus==HIT_INSTALL_STATIC)a->focus=HIT_INSTALL_DHCP;}}else if(s->view==INSTALL_BACKUP&&a->focus==HIT_INSTALL_BACKUP_OFF)choose(a,b,HIT_INSTALL_BACKUP_OFF);return 0;}}   /* #2865 */
if(e->type==UIEV_CHAR){size_t n;char *v=field(s,a->focus,&n);if(v&&strlen(v)+1<n){size_t z=strlen(v);v[z]=(char)e->ch;v[z+1]=0;edited(s,a->focus);if(a->focus==HIT_INSTALL_PRIMARY_URL)s->primary_checked=s->primary_ok=0;}return 0;}if(e->type!=UIEV_KEY)return 0;
    /* scrolling owns the arrows only where the output box is on screen: a
     * technical_open left over from a failed run must not eat them later */
    int output=s->view==INSTALL_FAILED||(s->view==INSTALL_PROGRESS&&s->technical_open);
    if(e->key==KEYSYM_ESC){if(s->view==INSTALL_DONE)cancel_reboot(s);else back(a);return 0;}if(e->key==KEYSYM_UP&&output){choose(a,b,HIT_INSTALL_OUTPUT_UP);return 0;}if(e->key==KEYSYM_DOWN&&output){choose(a,b,HIT_INSTALL_OUTPUT_DOWN);return 0;}if(e->key==KEYSYM_BACKSPACE){size_t n;char *v=field(s,a->focus,&n);if(v){size_t z=strlen(v);if(z)v[--z]=0;edited(s,a->focus);if(a->focus==HIT_INSTALL_PRIMARY_URL)s->primary_checked=s->primary_ok=0;}return 0;}if(e->key==KEYSYM_ENTER){if(s->view!=INSTALL_PROGRESS)choose(a,b,s->view==INSTALL_FAILED?HIT_INSTALL_RETRY:HIT_INSTALL_NEXT);return 0;}if(e->key==KEYSYM_TAB||e->key==KEYSYM_BACKTAB){tab_focus(a,e->key==KEYSYM_TAB?1:-1);return 0;}if(e->key==KEYSYM_UP||e->key==KEYSYM_DOWN)move_focus(a,e->key==KEYSYM_DOWN?1:-1);return 0;}
/* a key of the open keyboard: Shift is for the next character only; the panel
 * between the keys takes the click, so it never reaches what is under it */
static int osk_press(App *a,InstallBridge *b,int id){InstallState *s=&a->install;int k=id-HIT_INSTALL_OSK_BASE;if(!s->osk||s->osk!=s->view||k<0||k>OSK_PREVIEW)return 0;
    Event e={0};
    if(k==OSK_GRIP){double sc=a->scale>0?a->scale:1;s->osk_drag=1;s->osk_gx=a->ptr_x/sc-s->osk_x;s->osk_gy=a->ptr_y/sc-s->osk_y;return 1;}
    if(k>=OSK_KEYS)return 1;   /* the panel and the preview row: nothing under them */
    if(k==OSK_SHIFT){s->osk_shift=!s->osk_shift;return 1;}
    if(k==OSK_DONE){s->osk=s->osk_shift=0;return 1;}
    if(k==OSK_BKSP){e.type=UIEV_KEY;e.key=KEYSYM_BACKSPACE;}
    else{e.type=UIEV_CHAR;e.ch=osk_char(k,s->osk_shift);s->osk_shift=0;}
    install_event(a,b,&e);return 1;}
int install_handle(App *a,InstallBridge *b,const Event *e){InstallState *s=&a->install;int done=install_event(a,b,e);
    if(s->osk&&s->osk!=s->view)s->osk=s->osk_shift=s->osk_drag=0;   /* #2778: another screen; off the fields it is only hidden; where it was stays */
    return done;}
/* the done screen wakes the loop every second while it counts down */
int install_polling(const App *a){return a->install.view==INSTALL_PROGRESS||a->install.view==INSTALL_TIME||(a->install.view==INSTALL_DONE&&a->install.reboot_at>0);}   /* #2144: the time step's clock */
static int reboot_tick(App *a,InstallBridge *b,double now){InstallState *s=&a->install;if(s->view!=INSTALL_DONE||s->reboot_at<=0)return 0;if(now>=s->reboot_at){reboot_or_report(a,b);return 1;}int left=(int)ceil(s->reboot_at-now);if(left==s->reboot_left)return 0;s->reboot_left=left;return 1;}
int install_tick(App *a,InstallBridge *b){InstallState *s=&a->install;if(s->view==INSTALL_DONE)return reboot_tick(a,b,monotonic_s());if(s->view==INSTALL_TIME){char w[64],z[64];int m=install_clock_now(s,w,sizeof w,z,sizeof z);if(m==s->clock_minute)return 0;s->clock_minute=m;return 1;}if(s->view!=INSTALL_PROGRESS||monotonic_s()<b->next_poll)return 0;b->next_poll=monotonic_s()+1.0;s->error[0]=0;if(call(a,b,"progress","{}")){snprintf(s->phase,sizeof s->phase,"failed");s->view=INSTALL_FAILED;return 1;}route_engine_state(a,b);return 1;}

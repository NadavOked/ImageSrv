/* #1322: the cloning machine's boot choice and local clone -- what the state
 * file says (LcState, lcgui.sh writes it) and what the person did on the
 * screen (LcUi). The screens decide nothing: every choice goes back to the
 * agent as a record (lc_state.c), and the agent checks it again before a
 * byte is written. Approved mockup: localclone.html (Nadav 13/10). */
#ifndef IMAGESRV_LOCALCLONE_H
#define IMAGESRV_LOCALCLONE_H

#define LC_MAX_DISKS 8
#define LC_MAX_PARTS 16
/* #1437: the speed and the time left are measured over the last LC_RATE_WIN s
 * of the copy, not averaged since the start (which counts the preparation) */
#define LC_RATE_WIN 60
#define LC_RATE_MIN 5                            /* the speed needs this many s of bytes */
#define LC_RATE_MAX 128

/* 16/10: LC_SCREEN_PULL -- "שחזור אימג' מהשרת", the build machine's restore
 * screen with this machine's drawers as the targets (lcpull.sh) */
enum { LC_SCREEN_NONE, LC_SCREEN_BOOT, LC_SCREEN_LOCAL, LC_SCREEN_PULL,
       LC_SCREEN_USBSET };   /* #1914: the USB stick's settings -- drawn by the DCUI (screens_dcui.c) */
/* the verdict of one target against the chosen source (lcinv.sh lc_verdict) */
enum { LCV_NONE, LCV_FITS, LCV_SHRINK, LCV_SHORT, LCV_MEASURING, LCV_UNCHECKED };
/* what the screen shows of the local flow */
enum { LCVIEW_SOURCE, LCVIEW_PROGRESS, LCVIEW_DONE };
/* the person's role for a drawer */
enum { LCR_SKIP, LCR_SOURCE, LCR_TARGET };

/* #2046 (Nadav 24/10): a disk's read-back as the agent says it -- drawer_rbp= / lc_rbp= = dev|done|total|verdict|rate.
 * has = a bar (total > 0, done <= total); verdict "" | verified | sampled | unverified (readback.sh); rate bytes/s,
 * <= 0 = not measured. Display only: the disk's state, not this, says whether it passed. */
typedef struct { int has; long long done, total, rate; char verdict[12]; } RbBar;
void rb_set(RbBar *r, const char *done, const char *total, const char *verdict, const char *rate);

#include "disk_rule.h"
/* lc_disk=port|dev|model|serial|size|smart|smart_reason|os|nparts|used|need|usable|why|drawer|conn|mark|hw|name|hwwords */
typedef struct {
    int port; char dev[16], model[64], serial[64];
    unsigned long long size; char smart[16], smart_reason[48], os[64];
    int nparts; long long used, need; int usable; char why[200];
    int drawer; char conn[32];
    char mark[12];   /* #1798: incomplete|unchecked; "" = clean or not a GPT */
    char hw[240];    /* #1921: the drawer's hardware note (hw-issues.tsv); "" = none -- never the disk's colour */
    char name[104];  /* #2001: the name of its connection (the USB stick's mapping window); "" = "דיסק N" */
    int wear;        /* #2948: lc_disk field 20 -- how worn, 1-100, of an orange ssd_worn that was measured; 0 = not measured (never drawn as a figure) */
    DiskRule rule;    /* #3666: lc_rule=dev|color|source|target|reason|sentence -- the agent's verdict from the one table (diskrule.sh); set 0 = none */
} LcDisk;
DiskRule lc_rule(const LcDisk *d);   /* #2848: the verdict the agent delivered for this drawer (#3666: not worked out here); none = not checked */
int lc_red(const LcDisk *d);         /* #2848: not a target -- SMART failed, a bad SATA link */
int lc_source_ok(const LcDisk *d);   /* #2848: usable, and not yellow (failed the last clone / a cut write) */
/* lc_fit=dev|verdict|need|reason */
typedef struct { char dev[16]; int verdict; long long need; char reason[240]; } LcFit;
/* lc_part=idx|label|fs|bytes|size|state|in -- bytes -1 = used not measured (#1440) */
typedef struct { int idx; char label[24], fs[16], state[8]; long long bytes, size, in; } LcPart;
/* lc_tgt=dev|state|bytes|part|ok|grown_idx,grown_bytes,src_bytes,free|error|total|ntfs_boot|ntfs_note|raw,rescued|pulled|grow_deferred */
typedef struct {
    char dev[16], state[16]; long long bytes, total; int part, ok, has_table;
    int ntfs_boot;                               /* #1487: NTFS backup boot sectors written and read back */
    int raw_parts; long long rescued;            /* #2017: partitions copied raw; sectors not read (-1 = none rescued) */
    int grown_idx; long long grown_bytes, src_bytes, free_bytes; char error[400];
    char detail[400];                            /* #2901: the tools' own words of a failed write (rc=, fanout, partclone's log) -- under "פרטים טכניים", never the sentence */
    char note[400];                              /* #2009: a "done" that is orange, and why (Fast Startup / dirty); "" = green */
    int pulled;                                  /* #2045: the disk left the system mid-copy -- not a broken disk */
    int grow_deferred;                           /* #2196: the table grew, the filesystem did not -- no "הוגדלה" over it */
    RbBar rb;                                    /* #2046: lc_rbp= -- the read-back's bar and verdict */
} LcTgt;

typedef struct {
    int screen;                                  /* LC_SCREEN_* */
    int round_open;                              /* #1367: lc_round=open -- a round waits on the server */
    long long boot_deadline, boot_now; int boot_paused;
    int local_ok;                                /* 16/10: lc_local=1 -- two disks or more, the local card is offered */
    int local_said;                              /* #3996: lc_local=0|1 -- the agent said how many disks; anything else (empty, none) = not yet, and the card says so */
    int usb;                                     /* #1914: lc_usb=1 -- booted from the clone stick, no server */
    char diag[64];                               /* #1914: lc_diag= the diagnostic report kept on the stick */
    int ide;                                     /* #1914: lc_ide=ide -- the drawers' controller is in IDE mode */
    int survey;                                  /* #1914/#1921: lc_survey=1 -- the survey stick keeps each disk's SMART */
    int retry_round, retry_of;                   /* #2527: lc_retry=round|of -- the unread sectors are asked again; 0 = not now */
    int inv_done; char phase[16];                /* idle|shrinking|copying|verifying|restoring|done|stopped */
    int has_scan, scan_drawer, scan_secs, scan_left;   /* #2991: lc_scan= -- the drawer being read (0 = not mapped), since, how many after it */
    LcDisk disks[LC_MAX_DISKS]; int ndisks;
    char src[16]; char src_measure[12];          /* the source the verdicts are about */
    int src_hibernated;                          /* #2069: lc_src's 5th field -- the agent saw Fast Startup on it; "" = say nothing */
    long long src_copy; char src_copy_why[200];  /* #1443: the bytes the copy moves; -1 = not measured (why), -2 = not yet */
    char unread_dev[16]; long long unread;       /* Nadav 22/10: lc_unread=dev|n -- SMART 197/198 of the source; 0 = say nothing */
    LcFit fits[LC_MAX_DISKS]; int nfits;
    int has_run; char run_src[16]; long long total, copied; int elapsed, shrunk, cur_part;
    char report[12], src_restore[400];
    char shrink_path[12];                        /* #1477: snapshot|refused|"" -- from the agent, never guessed */
    int snap_brain;                              /* #3672 (mockup 14): lc_snap= -- 0 = not said, 1 = the brain answered, 2 = it did not and the usual value ran */
    long long snap_reserve, snap_need, snap_had; /* MB: the reserve in use; what the shrink needed and what it was allowed (refusal only, else -1) */
    LcPart parts[LC_MAX_PARTS]; int nparts;
    LcTgt tgts[LC_MAX_DISKS]; int ntgts;
} LcState;

typedef struct {
    int boot_focus;                              /* 0 "מהשרת", 1 "שיכפול מקומי", 2 "שחזור אימג' מהשרת" (16/10) */
    int pause_sent; int move_init; double move_x, move_y;
    double frozen;                               /* the bar's share when the count stopped; -1 = not yet */
    char role_dev[LC_MAX_DISKS][16]; int role[LC_MAX_DISKS]; int nroles;
    char measured[16];                           /* the source the last lc-measure asked about */
    char src_ack[16];                            /* 16/10: the warned source the SMART window let through */
    int bay;                                     /* index into st.lc.disks with the keyboard focus */
    int focus;                                   /* LCF_* below */
    int confirm, stop;                           /* the two dialogs */
    int touched;                                 /* #2008: a key or a click on the choice since the roles were set */
    double start_sent;                           /* monotonic s of lc-start; the progress view until the agent answers */
    char last_phase[16];                         /* a run -> idle: the roles start over (#1722) */
    /* #1722: the person's own last lc-start, exactly (dev + serial) -- the only
     * choice drawn again after a stop. ran = a run was seen: no default source
     * after it; keep = it went back to idle without "done" (stopped). */
    char last_src[16], last_src_serial[64];
    char last_tgt[LC_MAX_DISKS][16], last_tgt_serial[LC_MAX_DISKS][64]; int nlast;
    int ran, keep;
    /* #1437: (elapsed, copied) as the agent wrote them, one per reload, from the first byte */
    int rate_e[LC_RATE_MAX]; long long rate_c[LC_RATE_MAX]; int rate_n;
} LcUi;

enum { LCF_BAY, LCF_BACK, LCF_NEXT, LCF_GO, LCF_CANCEL, LCF_DROP, LCF_STOP, LCF_STOP_GO, LCF_STOP_NO, LCF_OFF, LCF_AGAIN, LCF_REBOOT };

#endif

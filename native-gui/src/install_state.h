#ifndef IMAGESRV_INSTALL_STATE_H
#define IMAGESRV_INSTALL_STATE_H

#define INSTALL_MAX_NICS 16
#define INSTALL_MAX_DISKS 16
#define INSTALL_OUTPUT_MAX 100000
/* #1250: the done screen restarts by itself after this many seconds, like
 * the ESXi installer. One name, so changing it is one line. */
#define INSTALL_AUTO_REBOOT_S 90

/* The form views are numbered as their step on the rail (#2144: the server
 * clock is step 5, after the name; #1956: the backup is step 6 -- nine steps). */
enum {
    INSTALL_DISK = 1, INSTALL_ROLE, INSTALL_NETWORK, INSTALL_HOSTNAME, INSTALL_TIME, INSTALL_BACKUP, INSTALL_ADMIN,
    INSTALL_SUMMARY, INSTALL_DONE, INSTALL_PROGRESS, INSTALL_FAILED
};
#define INSTALL_STEPS 9

/* #1956: the reserved space's options on the "גיבוי" step; the last is "גודל אחר" */
#define INSTALL_BACKUP_OTHER 3
/* #2865 (mockup 2865-backup-off, Nadav 11/11): "בלי גיבוי כרגע" -- no backup, and no space kept */
#define INSTALL_BACKUP_OFF 4

/* #2144: what the engine's clock check found (installer/lib/clock.sh) */
enum { INSTALL_CLOCK_UNCHECKED = 0, INSTALL_CLOCK_SYNCED, INSTALL_CLOCK_UNSYNCED, INSTALL_CLOCK_MANUAL };   /* #2765: MANUAL = no time server, by the operator's choice */

/* #1412: the install medium's lab_overlay (imagesrv-iso.json, via the bridge's
 * inventory). Zero is "not checked": a bridge that did not say is never clean. */
enum { INSTALL_LAB_UNCHECKED = 0, INSTALL_LAB_CLEAN, INSTALL_LAB_YES };

typedef struct {
    char name[32], model[80], mac[32], link[32], current[48], source[96];
    char address[48], netmask[48], gateway[48], dns[96];
} InstallNic;

typedef struct {
    char path[48], model[96], bus[24], has[160];
    unsigned long long size_bytes;
    int removable, iso;
    char smart[12];   /* #3007: the inventory's smart= -- passed / failed / unknown ("" = an older bridge) */
    char serial[48], slotname[32];   /* #3051: serial= and slotname= ("" = none); last, with slot: the demo's positional initializers list all of them */
    int slot;                        /* #3051: slot= -- the drawer of the stick's mapping; 0 = this disk is not in it */
} InstallDisk;

typedef struct {
    int active, demo, view, ndisks, disk, disk_ack, existing_disk;
    int nnics, nic, secondary, static_mode, primary_ok, primary_checked;
    int progress_pct, output_scroll, technical_open, show_password, show_confirm;
    int show_root, show_root_confirm;   /* #1632 */
    int virt, raid;   /* #1989: INSTALL_VIRT_*, RAID_* (install_raid.h) */
    int edit_field, edit_seen;   /* #2777: the field typed in since the focus came to it; the focus the last key saw */
    int osk, osk_shift;          /* #2778: the keyboard on the screen -- the view it was opened on (0 = closed); Shift for the next key */
    /* #2778: the focused field as this frame drew it -- its label, and what it shows
     * (dots for a hidden password) -- for the keyboard's preview row; 0 = none drawn */
    int osk_field;
    char osk_label[160], osk_shown[300];
    /* #2778 (Nadav 09/11): where the keyboard is (logical px, top left), its size and the
     * screen's as last drawn; placed = moved by the person (else it opens in the middle),
     * kept while the installer runs. drag = the grip is held, gx/gy where it was taken. */
    int osk_placed, osk_drag;
    double osk_x, osk_y, osk_w, osk_h, osk_sw, osk_sh, osk_gx, osk_gy;
    char primary_url[192], hostname[64], password[128], confirm[128];
    char admin_user[64];
    char root_password[128], root_confirm[128];   /* #1632: root's, chosen here (Nadav 24/10) */
    char timezone[64];   /* #1447: tzdata zone, default Asia/Jerusalem */
    int ntp_org;         /* #2144: 0 = automatic (Debian's pools), 1 = the organisation's server */
    char ntp_servers[256];
    int ntp_manual;      /* #2765: "ידני — בלי שרת זמן" (ntp_org is 0 then): manual_time is the time, in `timezone` */
    char manual_time[32];   /* "YYYY-MM-DD HH:MM[:SS]" as shown in the field */
    double manual_edit_at;  /* monotonic moment it was typed or seeded: the install starts later, and the time goes on */
    int manual_seeded;      /* the text is the clock's own, not typed -- a new zone re-seeds it */
    char mt_buf[8];         /* #2866: the digits typed into the focused box so far (a year needs four) */
    int backup_pick;     /* #1956: 0..2 = 5/10/20 GB, INSTALL_BACKUP_OTHER = typed, #2865: INSTALL_BACKUP_OFF = none; zero is the mockup's default */
    char backup_other[8], backup_time[8];
    int clock;           /* #2144: INSTALL_CLOCK_* -- unchecked until the bridge says otherwise */
    int lab;             /* #1412: INSTALL_LAB_* -- the banner above every step unless CLEAN */
    char clock_server[256], clock_offset[24];
    int clock_minute;    /* the minute the time step last drew, to redraw on the next */
    char address[48], netmask[48], gateway[48], dns[96];
    char primary_name[96], primary_version[32], primary_fingerprint[128], primary_error[256];
    char phase[48], title[160], log[256], job[64], error[256], console_url[192], user[64];
    double reboot_at;   /* #1250: monotonic deadline of the auto restart; 0 = not counting (cancelled or fired) */
    int reboot_left;    /* seconds shown on the done screen */
    char field_error[21][256];   /* 13 = retired (#4898: was the existing admin password, kept empty so no other number moves), 14 = timezone (#1447), 15/16 = root_password/_confirm (#1632), 17 = ntp_servers (#2144), 18/19 = backup_reserve_gb/_time (#1956), 20 = clock_manual (#2765) */
    char output[INSTALL_OUTPUT_MAX];
    InstallDisk disks[INSTALL_MAX_DISKS];
    InstallNic nics[INSTALL_MAX_NICS];
} InstallState;

#endif

#!/bin/sh
# allow_userns.sh -- let an unprivileged test make a user+network+mount namespace on a CI runner (#5432).
#
# Why: on ubuntu-24.04 the kernel carries kernel.apparmor_restrict_unprivileged_userns=1, and AppArmor then
# refuses `unshare -U` to a process without privileges. The tests that build a namespace of their own (the
# socket half of tests/test_netwatch_neg_5168.py, test_uevent_neg_5168.py, test_lldpsniff_neg_5168.py) cannot
# run there, and with IMAGESRV_REQUIRE_NATIVE=1 they would be red, by name -- the mutations they kill would be
# unguarded until the runner allows it.
#
# Principle 5: the evidence is not `sysctl -w` exiting 0. The value is read back from /proc, and the last word
# is the thing the tests do: `unshare -Urnm true`. A runner that does not have the knob at all is said so, and
# still has to pass the same `unshare`.
#
# IMAGESRV_USERNS_KNOB names the file for the tests of this script; in CI it is the real /proc path.
# POSIX sh.
set -eu

knob="${IMAGESRV_USERNS_KNOB:-/proc/sys/kernel/apparmor_restrict_unprivileged_userns}"

if [ -e "$knob" ]; then
    before=$(cat "$knob")
    echo "allow_userns: kernel.apparmor_restrict_unprivileged_userns is $before"
    if [ "$before" != "0" ]; then
        sudo sysctl -w kernel.apparmor_restrict_unprivileged_userns=0
        after=$(cat "$knob")
        if [ "$after" != "0" ]; then
            echo "allow_userns: sysctl -w returned, and the value is still '$after'" >&2
            exit 1
        fi
        echo "allow_userns: set to 0 (read back)"
    fi
else
    echo "allow_userns: $knob does not exist: this kernel has no AppArmor restriction on user namespaces"
fi

if ! unshare -Urnm true; then
    echo "allow_userns: 'unshare -Urnm true' fails: the tests that build a namespace of their own cannot run here" >&2
    exit 1
fi
echo "allow_userns: unshare -Urnm true works"

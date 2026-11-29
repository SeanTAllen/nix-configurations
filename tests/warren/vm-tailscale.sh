#!/bin/sh
set -eu
case "$1" in
    up)
        for arg do
            case "$arg" in
                --hostname=*) marker=${arg#--hostname=} ;;
                --auth-key=file:*) file=${arg#--auth-key=file:} ;;
            esac
        done
        test "$(cat "$file")" = guest-test-key
        echo "$marker" >/enrolled
        ;;
    status)
        if [ -s /enrolled ]; then
            echo '{"Self":{"ID":"vm-device"},"BackendState":"Running"}'
        else
            echo '{"Self":{},"BackendState":"NeedsLogin"}'
        fi
        ;;
    *) exit 2 ;;
esac

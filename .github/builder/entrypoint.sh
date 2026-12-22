#!/bin/sh
set -eu

# Keep the shim only for older releases that lack the native shortcut.
if [ "$#" -eq 2 ] && [ "$1" = build ]; then
    case "$2" in
        *.rt)
            if /usr/local/bin/rattlex --help | grep -F 'build FILE.rt' >/dev/null; then
                exec /usr/local/bin/rattlex "$@"
            fi
            src=$2
            out=${src%.rt}
            case "$src" in
                -*|*,*|*=*|.rt) echo "Use a .rt path without a leading dash, comma or equals sign." >&2; exit 2 ;;
            esac
            lib=/opt/rattlex/library
            exec /usr/local/bin/rattlex build --unproved --crate-name app --output "$out" \
                --library-crates core,os,access,heap,global,alloc,std \
                core=$lib/core/src/lib.rt os=$lib/os/src/lib.rt,core \
                access=$lib/access/src/lib.rt,core,os heap=$lib/heap/src/lib.rt,core,access,os \
                global=$lib/global/src/lib.rt,core alloc=$lib/alloc/src/lib.rt,core,global \
                std=$lib/std/src/lib.rt,core,access,alloc,global,heap,os "app=$src,core,std"
            ;;
    esac
fi
exec /usr/local/bin/rattlex "$@"

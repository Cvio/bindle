#!/bin/sh
# Opens this bindle on an Ubuntu PC. Start it like this:  sh open-me.sh
#
# A USB drive can't start programs on Ubuntu. So this copies Python to the PC first, into a
# corner of the folder "Bindle", and starts the rest with it. The corner goes away at the end.

say() {
  printf '%s\n' "$@"
}

stop() {
  say "" "That didn't work." "" "$@" ""
  exit 1
}

clean_up() {
  if [ -n "$corner" ]; then
    rm -rf "$corner"
    rmdir "$place" 2>/dev/null
  fi
}

# All of it is in here, so sh has read everything before it begins. Then the end still works,
# even if the drive is gone.
main() {
  corner=
  here=$(cd "$(dirname "$0")" && pwd) || exit 1
  if [ "$(uname -s)" != Linux ] || [ "$(uname -m)" != x86_64 ]; then
    stop "This bindle doesn't fit this PC. This is $(uname -s) $(uname -m)." \
      "  Why:  its programs are made for Ubuntu with an Intel or AMD processor." \
      "  Next: use such a PC."
  fi
  if [ "$(id -u)" = 0 ] && [ -n "$SUDO_USER" ]; then
    stop "Please don't use sudo." \
      "  Why:  the program would belong to the administrator, and not to you. Nothing here" \
      "        needs a password." \
      "  Next: type the same line again, without the word sudo."
  fi
  if [ ! -f "$here/tools/python.tar.gz" ] || [ ! -f "$here/tools/open_on_ubuntu.py" ] ||
    [ ! -f "$here/tools/open_bindle.py" ]; then
    stop "This bindle isn't complete. A part of it is missing." \
      "  Why:  not everything was copied, or the packing was stopped." \
      "  Next: copy the whole folder again, or pack it again."
  fi

  place=$HOME/Bindle
  before=
  for word in "$@"; do
    case $before in --to) place=$word ;; esac
    case $word in --to=*) place=${word#--to=} ;; esac
    before=$word
  done
  mkdir -p "$place" 2>/dev/null && [ -w "$place" ] ||
    stop "I can't write into $place." \
      "  Why:  the folder belongs to somebody else, or something with that name is in the way." \
      "  Next: choose another place. Type this, with a folder that you like:" "" \
      "        sh open-me.sh --to ~/Programs"

  # From an opening that was cut off, such as by a power failure. The number is that of the
  # program. If it still runs, it isn't touched.
  for old in "$place"/.bindle-opening-*; do
    number=${old##*-}
    case $number in '' | *[!0-9]*) continue ;; esac
    [ -d "$old" ] && ! kill -0 "$number" 2>/dev/null && rm -rf "$old"
  done
  corner=$place/.bindle-opening-$$
  trap clean_up EXIT
  trap 'exit 130' INT TERM HUP

  say "" "Getting ready. This takes a few seconds."
  if ! { mkdir "$corner" && tar -xzf "$here/tools/python.tar.gz" -C "$corner"; } 2>/dev/null; then
    [ -f "$here/tools/python.tar.gz" ] ||
      stop "The drive is gone." \
        "  Why:  it was pulled out, or it has a loose contact." \
        "  Next: plug it in, and type the same line again."
    free=$(df -Pk "$place" 2>/dev/null | awk 'NR == 2 { print $4 }')
    [ "${free:-0}" -gt 200000 ] ||
      stop "$place has no room left." \
        "  Why:  only $((${free:-0} / 1000)) MB are free there." \
        "  Next: make room, and type the same line again."
    stop "tools/python.tar.gz is broken on the drive." \
      "  Why:  the copy was cut off, or the drive has a problem." \
      "  Next: pack the bindle again, best on another drive."
  fi

  "$corner/python/bin/python3" -X utf8 -B -E -s "$here/tools/open_on_ubuntu.py" "$@"
  code=$?
  case $code in
    0) exit 0 ;;
    3) exit 1 ;; # It said already what is wrong.
  esac
  stop "Something stopped the program that opens the bindle." \
    "  Why:  the drive was pulled out, a file on it is broken, or this Ubuntu is too old." \
    "        It must be Ubuntu 22.04 or newer." \
    "  Next: plug the drive in, and type the same line again. If it stays, pack it again on" \
    "        another drive."
}

main "$@"
exit

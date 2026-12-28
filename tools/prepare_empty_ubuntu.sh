#!/bin/sh
# Turns a new, official Ubuntu in WSL into one for tools/empty_ubuntu.py. docs/EMPTY_PC.md shows
# how. It needs internet, and runs once, as the administrator of that Ubuntu.
set -e
export LC_ALL=C
case $WSL_DISTRO_NAME in
bindle-test-*) ;;
*)
  echo "This isn't a test Ubuntu. Its name must begin with bindle-test-. Nothing was changed."
  exit 1
  ;;
esac

# No bridge to Windows: no drives, no programs, no graphics card.
cat > /etc/wsl.conf <<'CONF'
[automount]
enabled=false
mountFsTab=false
ldconfig=false
[interop]
enabled=false
appendWindowsPath=false
[gpu]
enabled=false
[user]
default=tester
CONF
id tester > /dev/null 2>&1 || useradd -m -s /bin/bash -u 1000 tester

# Two empty drives, as image files. They only take the room that is used.
if [ ! -f /exfat.img ] || [ ! -f /vfat.img ]; then
  before=$(dpkg-query -W -f '${Package}\n' | sort)
  apt-get update -qq
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends exfatprogs dosfstools > /dev/null
  truncate -s 16G /exfat.img
  mkfs.exfat -L STICK /exfat.img > /dev/null
  truncate -s 4G /vfat.img
  mkfs.vfat -F 32 -n STICK /vfat.img > /dev/null
  # Take out again what was only needed for that.
  dpkg-query -W -f '${Package}\n' | sort > /tmp/after
  echo "$before" | comm -13 - /tmp/after | xargs apt-get purge -y -qq > /dev/null
  rm -f /tmp/after
fi
echo "Ready. Now stop it once, with: wsl --terminate $WSL_DISTRO_NAME"

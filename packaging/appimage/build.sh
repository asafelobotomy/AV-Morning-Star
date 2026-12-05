#!/bin/sh
# Builds av-morning-star-x86_64.AppImage into dist/. Runs as root in an Arch Linux container (CI:
# .github/workflows/appimage.yml): the app is built and installed to /usr from this checkout
# with Arch's packages, then quick-sharun (pkgforge-dev's Anylinux AppImages, pinned below)
# copies it with every library it loads, the C library and loader included, so the AppImage
# runs on any distribution, old or new. The AUR stays the main way to install.
set -eu
cd "$(dirname "$0")/../.."
here=packaging/appimage
. "$here/app.conf"

pacman -Syu --noconfirm --needed base-devel git wget curl file patchelf strace xorg-server-xvfb \
    $PACKAGES
build_app

QS_REV=0296afe2239405a2d944fa3e3486ac007637d4fa
tool() { # NAME SHA256: one of Anylinux AppImages' scripts, at the pinned commit
    curl -fsSL -o "/tmp/$1" \
        "https://raw.githubusercontent.com/pkgforge-dev/Anylinux-AppImages/$QS_REV/useful-tools/$1.sh"
    echo "$2  /tmp/$1" | sha256sum -c -
    chmod +x "/tmp/$1"
}
tool quick-sharun 1c7952dc6f1f7e776fc9d228148f51f0b2164f05f268adeca750fcd7f63648c4
tool get-debloated-pkgs ed6040110f3c5793be0cb577dc60f2922c90a32ba7e108e37cc1aa0e49fed43b
# Mesa without LLVM (Arch's pulls in a 100 MiB libLLVM for the software renderer) that also
# works on older kernels; after every pacman -S, which would put Arch's back.
/tmp/get-debloated-pkgs --add-mesa --prefer-nano

export DESKTOP ICON OUTPATH="$PWD/dist" OUTNAME="$NAME-x86_64.AppImage" APPDIR=/tmp/AppDir
mkdir -p dist
# shellcheck disable=SC2086 # BINS is a list
/tmp/quick-sharun $BINS
# app.conf may add to the AppDir (its .env, say) before it is packed.
if type after_deploy >/dev/null 2>&1; then after_deploy; fi
/tmp/quick-sharun --make-appimage
ls -l "dist/$OUTNAME"

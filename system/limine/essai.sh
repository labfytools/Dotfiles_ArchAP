#!/bin/bash
# Rend le vrai menu dans QEMU avec le vrai binaire Limine de l'ESP. essai.sh LARGEUR HAUTEUR sortie "touches" [conf]
cd "$(dirname "$0")"; X=$1 Y=$2 O=$3 K=$4 CONF=${5:-limine.conf}
E=$(mktemp -d /tmp/limine-esp.XXXX); mkdir -p $E/EFI/BOOT $E/limine-theme
cp /boot/EFI/BOOT/BOOTX64.EFI $E/EFI/BOOT/; cp $CONF $E/limine.conf; cp fond.jpg police.bin $E/limine-theme/
cp /usr/share/edk2/x64/OVMF_VARS.4m.fd $E.vars; S=$E.sock
qemu-system-x86_64 -enable-kvm -m 1024 -machine q35 -nodefaults -display none -net none \
 -device VGA,xres=$X,yres=$Y,xmax=$X,ymax=$Y,edid=on,refresh_rate=40000,vgamem_mb=64 \
 -drive if=pflash,format=raw,readonly=on,file=/usr/share/edk2/x64/OVMF_CODE.4m.fd -drive if=pflash,format=raw,file=$E.vars \
 -drive format=raw,file=fat:rw:$E -monitor unix:$S,server,nowait &
P=$!; sleep ${T:-6}
m() { python3 - "$S" "$1" <<'EOF'
import socket,sys,time
s=socket.socket(socket.AF_UNIX);s.connect(sys.argv[1]);time.sleep(.1);s.recv(9999);s.sendall((sys.argv[2]+"\n").encode());time.sleep(.5);s.recv(9999)
EOF
}
for k in $K; do m "sendkey $k"; done
[ -n "$DBG" ] && python3 - "$S" <<EOF
import socket,sys,time
s=socket.socket(socket.AF_UNIX);s.connect(sys.argv[1])
s.sendall(b"info pci\n");time.sleep(1);print(s.recv(99999).decode())
EOF
m "screendump $E.ppm"; sleep .5
magick $E.ppm $O; magick $O -resize 1600x ${O%.*}-petit.jpg
kill $P; rm -r $E $E.*; identify $O; echo fini

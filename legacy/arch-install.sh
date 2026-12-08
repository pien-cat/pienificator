#!/bin/bash
set -euo pipefail

disk=${1:-/dev/nvme0n1}
bootMiB=1024
cfg=/tmp/archinstall.json

[ -d /sys/firmware/efi ] || { echo "booted not in UEFI mode"; exit 1; }
[ -b "$disk" ] || { echo "no $disk"; exit 1; }

ss=$(blockdev --getss "$disk")
esp=$(lsblk -nrpo NAME,PARTTYPE "$disk" | awk 'tolower($2)=="c12a7328-f81f-11d2-ba4b-00a0c93ec93b"{print $1;exit}')
[ -n "$esp" ] || { echo "ESP not found on $disk"; exit 1; }
espStartB=$(( $(cat /sys/class/block/${esp##*/}/start) * 512 ))
espSizeB=$(( $(cat /sys/class/block/${esp##*/}/size) * 512 ))

read -r fs fe < <(parted -sm "$disk" unit s print free | awk -F: '$5 ~ /^free/ {s=$2+0; e=$3+0; if (e-s>b) {b=e-s; bs=s; be=e}} END {print bs+0, be+0}')
mib=$((1024*1024))
startMiB=$(( (fs*ss + mib - 1) / mib ))
endMiB=$(( (fe+1)*ss / mib ))
rootStartMiB=$((startMiB + bootMiB))
rootMiB=$((endMiB - rootStartMiB))
(( rootMiB > 32768 )) || { echo "largest free region ${startMiB}-${endMiB} MiB is too small, shrink C: in Windows first"; exit 1; }

echo "disk:     $disk (sector $ss)"
echo "ESP:      $esp -> /efi (kept)"
echo "XBOOTLDR: ${startMiB}MiB +${bootMiB}MiB -> /boot (fat32)"
echo "btrfs:    ${rootStartMiB}MiB +$((rootMiB/1024))GiB -> @ @home @log @pkg"
read -rp "continue? [y/N] " a
[ "$a" = y ] || exit 1

DISK=$disk SS=$ss ESP=$esp ESPSTART=$espStartB ESPSIZE=$espSizeB START=$startMiB BOOT=$bootMiB RSTART=$rootStartMiB RSIZE=$rootMiB python3 - "$cfg" <<'EOF'
import json, os, sys, uuid
e = os.environ
ss = int(e['SS'])
sz = lambda u, v: {'sector_size': {'unit': 'B', 'value': ss}, 'unit': u, 'value': int(v)}
part = lambda **k: {'obj_id': str(uuid.uuid4()), 'type': 'primary', 'mount_options': [], 'btrfs': [], 'dev_path': None, **k}
sub = lambda n, m: {'name': n, 'mountpoint': m}

yay = ("u=$(getent passwd 1000 | cut -d: -f1); [ -n \"$u\" ] || exit 0; "
       "echo \"$u ALL=(ALL) NOPASSWD: ALL\" > /etc/sudoers.d/99-yaytmp; "
       "sudo -u \"$u\" bash -c 'cd /tmp && rm -rf yay-bin && git clone --depth 1 https://aur.archlinux.org/yay-bin.git && cd yay-bin && makepkg -si --noconfirm' || echo 'yay build failed'; "
       "rm -f /etc/sudoers.d/99-yaytmp; exit 0")

cfg = {
    'archinstall-language': 'English',
    'script': 'guided',
    'version': '4.5',
    'disk_config': {
        'config_type': 'manual_partitioning',
        'device_modifications': [{
            'device': e['DISK'],
            'wipe': False,
            'partitions': [
                part(status='existing', dev_path=e['ESP'], fs_type='fat32', mountpoint='/efi', flags=['esp'],
                     start=sz('B', e['ESPSTART']), size=sz('B', e['ESPSIZE'])),
                part(status='create', fs_type='fat32', mountpoint='/boot', flags=['boot', 'bls_boot'],
                     start=sz('MiB', e['START']), size=sz('MiB', e['BOOT'])),
                part(status='create', fs_type='btrfs', mountpoint=None, flags=[],
                     mount_options=['compress=zstd', 'noatime'],
                     btrfs=[sub('@', '/'), sub('@home', '/home'), sub('@log', '/var/log'), sub('@pkg', '/var/cache/pacman/pkg')],
                     start=sz('MiB', e['RSTART']), size=sz('MiB', e['RSIZE'])),
            ],
        }],
    },
    'bootloader_config': {'bootloader': 'Systemd-boot', 'uki': False, 'removable': False},
    'kernels': ['linux'],
    'hostname': 'arch',
    'timezone': 'Europe/Warsaw',
    'ntp': True,
    'locale_config': {'kb_layout': 'us', 'sys_lang': 'en_US.UTF-8', 'sys_enc': 'UTF-8'},
    'network_config': {'type': 'nm'},
    'mirror_config': {'optional_repositories': ['multilib']},
    'pacman_config': {'parallel_downloads': 10, 'color': True},
    'swap': {'enabled': True, 'algorithm': 'zstd'},
    'app_config': {
        'audio_config': {'audio': 'pipewire'},
        'bluetooth_config': {'enabled': True},
        'power_management_config': {'power_management': 'power-profiles-daemon'},
        'fonts_config': {'fonts': ['noto-fonts', 'noto-fonts-emoji', 'noto-fonts-cjk', 'ttf-liberation']},
    },
    'profile_config': {
        'profile': {'main': 'Desktop', 'details': ['KDE Plasma']},
        'gfx_driver': 'Intel (open-source)',
        'greeter': 'sddm',
    },
    'packages': [
        'base-devel', 'git', 'nano', 'man-db', 'man-pages', 'bash-completion', 'openssh', 'wget', 'htop', 'unzip', '7zip',
        'sof-firmware', 'alsa-ucm-conf',
        'mesa', 'vulkan-intel', 'intel-media-driver', 'libva-utils', 'vulkan-tools',
        'konsole', 'dolphin', 'dolphin-plugins', 'kate', 'ark', 'spectacle', 'gwenview', 'okular', 'kcalc', 'filelight',
        'partitionmanager', 'kdeconnect', 'kwalletmanager', 'kio-admin', 'kio-extras', 'ffmpegthumbs', 'kdegraphics-thumbnailers',
        'kfind', 'ksystemlog', 'plasma-systemmonitor', 'haruna', 'elisa', 'firefox',
    ],
    'custom_commands': [yay],
}
json.dump(cfg, open(sys.argv[1], 'w'), indent=2)
EOF

archinstall --config "$cfg"

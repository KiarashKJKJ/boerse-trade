#!/usr/bin/env bash
# Startet auf einem GitHub-Rechner ein echtes Android: Emulator mit Chrome, Play Store und Google-Diensten, auf Deutsch. Kostenlos, dauert
# etwa 4 Minuten. Danach reicht „adb“. Aufruf: android_starten.sh [Android-Stufe, sonst die neueste]
set -euo pipefail
SDK="${ANDROID_HOME:-/usr/local/lib/android/sdk}"
export PATH="$SDK/cmdline-tools/latest/bin:$SDK/platform-tools:$SDK/emulator:$PATH"
export ANDROID_AVD_HOME="$HOME/.android/avd"
mkdir -p "$ANDROID_AVD_HOME"
[ -n "${GITHUB_PATH:-}" ] && echo "$SDK/platform-tools" >> "$GITHUB_PATH"

# Ohne KVM (Virtualisierung des Prozessors) wäre der Emulator unbrauchbar langsam
echo 'KERNEL=="kvm", GROUP="kvm", MODE="0666", OPTIONS+="static_node=kvm"' | sudo tee /etc/udev/rules.d/99-kvm.rules > /dev/null
sudo udevadm control --reload-rules
sudo udevadm trigger --name-match=kvm

(yes 2>/dev/null || true) | sdkmanager --licenses > /dev/null 2>&1 || true
abbild=$(sdkmanager --list 2>/dev/null | grep -o "system-images;android-${1:-[0-9.]*};google_apis_playstore;x86_64" | sort -Vu | tail -1)
echo "Android: $abbild"
for versuch in 1 2 3; do
  sdkmanager --install emulator platform-tools "$abbild" > sdk.txt 2>&1 && break
  echo "Versuch $versuch hat nicht geklappt"; tail -3 sdk.txt
done
echo no | avdmanager create avd --force --name probe --package "$abbild" --device pixel_7 > /dev/null
adb start-server   # legt den Schlüssel an. Der Emulator liest ihn beim Start, sonst lehnt Android später jeden Befehl ab.
echo "Heruntergeladen nach ${SECONDS} s"
nohup emulator -avd probe -no-window -gpu swiftshader_indirect -no-snapshot -no-audio -no-boot-anim -memory 5120 -cores 4 > emulator.txt 2>&1 &
if ! timeout 300 adb wait-for-device shell 'while [ "$(getprop sys.boot_completed)" != 1 ]; do sleep 1; done'; then
  adb devices
  tail -30 emulator.txt
  exit 1
fi
adb shell settings put global hide_error_dialogs 1   # auf dem langsamen Rechner sonst öfter „… reagiert nicht“ mitten im Bild
for app in com.android.{chrome,settings,systemui,vending} com.google.android.{permissioncontroller,apps.nexuslauncher}; do   # Deutsch je App, das ganze Handy umstellen dürfte nur root
  adb shell cmd locale set-app-locales "$app" --user 0 --locales de-DE || true
done
echo "Läuft nach ${SECONDS} s: Android $(adb shell getprop ro.build.version.release)"

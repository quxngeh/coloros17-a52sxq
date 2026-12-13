#!/system/bin/sh
fail=0
if ! grep -Fq '6ab06da4-c516-4611-8166-452799218539' /vendor/etc/audio_effects.xml; then
  echo 'Dolby XML overlay missing. Check the system mount provider and reboot.'
  fail=1
fi
ls -Z /vendor/etc/audio_effects.xml
if [ ! -f /system_ext/etc/permissions/oplus.system.features_a52dax.xml ]; then
  echo 'Feature overlay missing. Check the system mount provider and reboot.'
  fail=1
fi
echo "APK: $(pm path io.github.quxng.a52dax 2>/dev/null || echo 'not installed')"
echo 'Services for ColorOS Dolby action:'
cmd package query-services --brief -a com.oplus.dolbyeffect.controlservice.START 2>/dev/null || echo 'query unavailable'

if [ "$fail" = 0 ]; then
  if ! pm path io.github.quxng.a52dax | grep -q '^package:/data/app/'; then
    echo 'A52Dax update APK missing from /data/app; reinstall the module.'
    fail=1
  fi
  if ! dumpsys deviceidle whitelist 2>/dev/null | grep -Fq 'system,io.github.quxng.a52dax,'; then
    echo 'Power-save allowlist inactive; sysconfig overlay missing. Reboot required.'
    fail=1
  fi
fi

tile=com.android.settings/com.oplus.partners.dolby.DolbyTileService
qs_tiles() { cmd package query-services --user 0 --brief -a android.service.quicksettings.action.QS_TILE -p com.android.settings; }
if [ "$fail" = 0 ] && pm path io.github.quxng.a52dax | grep -q '^package:' && cmd package resolve-activity --user 0 --brief -n com.android.settings/.DolbyMainActivity | grep -Fq 'DolbyMainActivity' && cmd package query-services --user 0 --brief -a com.oplus.dolbyeffect.controlservice.START | grep -Fq 'io.github.quxng.a52dax/.DaxService'; then
  if ! qs_tiles | grep -Fq "$tile"; then
    if cmd package query-services --user 0 --brief --query-flags 512 -a android.service.quicksettings.action.QS_TILE -p com.android.settings | grep -Fq "$tile"; then
      pm default-state --user 0 "$tile"
    fi
  fi
  if qs_tiles | grep -Fq "$tile"; then
    echo 'Dolby Atmos available: Quick Settings > Edit. Use headphones to toggle.'
  else
    echo 'Native tile still unavailable.'; fail=1
  fi
else
  echo 'Dolby prerequisites missing; tile unchanged.'; fail=1
fi

perm=$(dumpsys package io.github.quxng.a52dax 2>/dev/null | grep -F 'MODIFY_AUDIO_ROUTING: granted=true')
if [ -n "$perm" ]; then
  echo 'MODIFY_AUDIO_ROUTING: granted'
else
  echo 'MODIFY_AUDIO_ROUTING: not granted (per-session binding may be limited)'
fi

echo 'Service state:'
dumpsys activity service io.github.quxng.a52dax/.DaxService 2>/dev/null || echo 'service not running; open the Dolby page in Settings once'
echo 'Crash info:'
dumpsys activity exit-info io.github.quxng.a52dax 2>/dev/null | head -10
echo 'Recent DAX log:'
logcat -d -s A52sDax:I 2>/dev/null | tail -12
echo 'Effect I/O bindings:'
dumpsys media.audio_policy 2>/dev/null | grep -A10 ' - Effects (' || echo 'audio_policy dump unavailable'
echo 'Checking for DAX while playing music:'
dumpsys media.audio_flinger 2>/dev/null | grep -iE 'DAX3_S_|6ab06da4-c516-4611-8166-452799218539|Dolby Laboratories|Dynamics Processing|e0e6539b-1781-7261-676f-6d7573696340' || echo 'No DAX or EQ effect reported. Start local music and try again.'
dumpsys media.player 2>/dev/null | grep -iE 'eac3|joc'
echo 'An effect or codec listing alone does not confirm processing.'

echo '=== Dolby Codec2 ==='
if pidof a52sxq-dolby-c2-service >/dev/null 2>&1; then
  echo "c2 service pid: $(pidof a52sxq-dolby-c2-service)"
else
  echo 'c2 service not running'
  fail=1
fi
ps -AZ 2>/dev/null | grep a52sxq-dolby-c2 || true
service list 2>/dev/null | grep IComponentStore || echo 'IComponentStore/default1 not registered'
dumpsys media.player 2>/dev/null | grep -E 'c2\.dolby\.|audio/eac3-joc|audio/ac4' | head -n 20
logcat -d -s A52sDolbyC2 2>/dev/null | tail -n 15
[ -f /data/adb/a52s_dolby_c2.log ] && tail -n 20 /data/adb/a52s_dolby_c2.log
[ "$fail" = 0 ]

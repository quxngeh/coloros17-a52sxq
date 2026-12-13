#!/system/bin/sh
sleep 10
if [ -x /system_ext/bin/a52sxq-dolby-c2-service ] && ! pidof a52sxq-dolby-c2-service >/dev/null 2>&1; then
  LD_LIBRARY_PATH=/system_ext/lib64/dolby_c2 setsid /system_ext/bin/a52sxq-dolby-c2-service </dev/null >>/data/adb/a52s_dolby_c2.log 2>&1 &
fi

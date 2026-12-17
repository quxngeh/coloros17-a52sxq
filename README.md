# ColorOS 17 for Samsung Galaxy A52s 5G (`SM-A528B` / `a52sxq`)

A **direct firmware-to-TWRP port pipeline** that converts a OnePlus/OPPO ColorOS 17
full OTA into a TWRP-flashable zip for the Galaxy A52s 5G — bypassing the generic
MysticGSI GSI flow entirely. No Phh/Treble layer, no `avbtool` re-signing, no
`laurel_sprout` patches: only the fixes verified on real `a52sxq` hardware.

---

## 1. Firmware & Prerequisites

### Source ROM firmware (tested & verified)

| | |
|---|---|
| Device | **OnePlus 13T** (`PKX110`, board `OP60F5L1`) |
| OS / Display ID | **ColorOS 17** `PKX110_17.0.1.201(CN01)` (Android 17 / API 37) |
| OTA version | `PKX110_11.F.18_2180_202611110041` |
| Fingerprint | `OnePlus/PKX110/OP60F5L1:17/AP3A.240617.008/V.e4e36c_18a0cac_188d882:user/release-keys` |
| Build date / security patch | `2026-11-09` / `2026-11-01` |
| Original full OTA zip | `123748111ed54c0ca56f00215d1fc529.zip` (8.3 GiB, `payload.bin` full OTA) |

Other OnePlus/OPPO ColorOS 17 / OxygenOS 17 full OTA zips (`payload.bin`) should also
work with the same script; `PKX110_17.0.1.201(CN01)` is the exact verified base.

### Target device & required host base

| | |
|---|---|
| Target | **Samsung Galaxy A52s 5G** (`SM-A528B` / `a52sxq`, Snapdragon 778G / `sm7325`, 1080×2400 60/120 Hz) |
| Host base ROM | **PixelOS 17** (`custom_a52sxq`, kernel `5.4.302-qgki`, `board_api_level=202604`, Samsung vendor `A528BXXUAGXK8`) — provides `vendor`, `odm`, `boot`, `dtbo`, `vendor_boot`, `vbmeta` |
| `super` layout | exactly `10,643,046,400` bytes, group `samsung_dynamic_partitions` |

### Required `a52sxq_stock/` contents

- `ims/` — Samsung IMS stack (`ImsStack`, `ImsMediaService`, `Iwlan`, libs) for `system_ext`
- `nfc/` — AOSP 17 `NfcNci` APK + `libnfc-nci.so` / `libnfc_nci_jni.so` + permission XMLs
- `camera/` — optional `Aperture.apk` + `ApertureLensLauncher.apk` (LineageOS, from host PixelOS)

### Host tools

- macOS/Linux build host with `java` (apktool), `python3` + repo `.venv`. For
  `mkfs.erofs` the script auto-probes for Android support (`--file-contexts`/
  `--product-out`): on macOS it prefers the bundled `prebuilts/bin/Darwin/local/mkfs.erofs`
  (1.8.10, locally built with multithreading and Android canned-fs-config
  support; uses all CPU cores); Homebrew's `mkfs.erofs` 1.9.4 is built
  WITHOUT Android support and cannot be used.

---

## 2. Every fix applied (symptom → root cause → fix)

### Boot / kernel / SELinux

- **Boot failure on stock kernel 5.4 BPF** — Android 17 userspace requires kernel BPF
  features from 5.10+: the tethering APEX is hexpatched (`com.android.tethering`),
  `init.a52sxq.rc` bind-mounts BPF shims for `netbpfload`/`libnetd_updatable`/
  `libservice-connectivity`, and `ro.bpf.kver_override=5.10.239` spoofs the kernel
  version check. (`_prepare_a52sxq_bpf_compat`)
- **SELinux: Enforcing by default (2025-12-09)** — builds boot SELinux Enforcing
  (`--permissive` is the debugging opt-out; `binary.patch_init` only runs with it).
  The property/file-context cleanup is now collision-only (only the platform
  `vendor.camera.*` keys that collide with vendor contexts are dropped — the old
  17-key strip broke `sys.usb.configfs`/`ro.opengles.version` typing and USB).
  `plat_mac_permissions.xml` gains signer blocks for the injected PixelOS-signed
  APKs (NfcNci → `seinfo=nfc`, ParanoidSense/Iwlan/ImsMediaService →
  `seinfo=platform`), `system_ext_service_contexts` registers the stub
  `IDisplayPanelFeature` service, and `system_ext_sepolicy(.debug).cil` appends the
  `a52sxq` enforcing block (per-domain-permissive `a52sxq_init` for the init
  oneshots + allow rules for every AVC observed live). The staged CIL compiles
  clean on-device: `secilc -m -M true -G -N -c 30` → RC=0. `file_contexts` regex
  alternation rules are still expanded at build time and `genfscon` lines are still
  stripped from both `system_ext_sepolicy.cil` and `system_ext_sepolicy_debug.cil`
  (incompatible with split-policy on 5.4).
- **Camera HAL / Thermal crash on missing `libcamera_metadata.so`** — the LLNDK stub
  is provisioned (`_ensure_llndk_camera_metadata`).
- **Missing `zygote`/`mediaserver` 64-bit binaries** — `_ensure_zygote_and_mediaserver`.
- **Multimedia daemon crashloops** — incompatible entries removed from the daemon list
  (`_clean_multimedia_daemon_list`).

### USB / ADB

- **USB data not working** — OnePlus ships `persist.sys.usb.config=adb,mtp` (invalid
  ordering for Samsung's driver); corrected to `mtp,adb`.

### Input / power

- **10-second power-button stall** — `lib_inputflingerEx.so` symbol patch on
  `saupwkProcessKey` / `saupwkIMInit` (`_patch_inputflinger_powerkey`).
- **Oplus Performance HAL stalls & log spam** — `OplusPerformanceController::initHal`
  symbol patch across `.so` libs (`_patch_oplus_performance_hal`); Theia
  powerkey-process tracing stubbed in `oplus-services.jar`.

### OPEX module mounting

- **Square folders, missing OPEX services** — `init`/`libopex.so`/`cotad` look for the
  OPEX AVB key at `/vendor/etc/oplus_avb.pubkey`, which does not exist on Samsung
  vendor. The key is copied to `/system/etc/oplus_avb.pubkey` and all three binaries
  are patched in place (equal-length path replacement). Affects `AutoLayout`,
  `fancyIconLoader`, `CustCore`, `NetworkAssistSys`, `moduleservices`, `odmf`, `Omoji`.
  (`_fix_oplus_opex_avbkey`)

### NFC

- **NFC crash** — the Oplus `NfcNci` references OnePlus-only `IOplusNfc`/
  `NfcChipManager`; it is removed and replaced with the stock AOSP 17 `NfcNci` plus
  `libnfc-nci.so` / `libnfc_nci_jni.so` and permission XMLs (`_patch_nfc_crash` +
  `_install_a52sxq_ims_and_nfc`), with a signature-permission allowlist patch in
  `services.jar` (`AppIdPermissionPolicy`).

### IMS / VoLTE / VoWiFi / USSD

- **No IMS registration, `Signature mismatch` on `android.uid.phone`** — the Samsung
  IMS stack is staged into `system_ext`; `services.jar` is patched with
  (a) a `PackageManagerServiceUtils.canJoinSharedUserId` allowlist for
  `com.android.telephony.imsmedia` / `com.google.android.iwlan`, and
  (b) a `ReconcilePackageUtils` signature-preservation guard preventing IMS packages
  from clobbering `SharedUserSetting.signatures.mSigningDetails` (which broke
  `com.qti.dpmserviceapp`).
- **`1613: CODE_REJECT_QOS_FAILURE` call drops** — Samsung's RILD activates the QCI=1
  voice bearer but reports QoS unsupported. `oplus_carrier_config.xml` is seeded with
  the verified winning combination: `voice_qos_precondition_supported_bool=true`,
  `voice_on_default_bearer_supported_bool=true`,
  `dedicated_bearer_wait_timer_millis_int=0`, `carrier_ussd_method_int=1`,
  `carrier_volte_available_bool=true`, `carrier_wfc_ims_available_bool=true` plus the
  wait/release-on-QoS-loss overrides.

### Charging

- **Every charger shows 25W SUPERVOOC** — `charge_type="Fast"` and
  `sec-direct-charger/online=1` trigger even for plain 5V chargers. `OplusBatteryService`
  is patched with a true 3-tier classifier (`getSamsungChargeTier`): tier 2
  (25W SUPERVOOC) on `hv_charger_status=3,4` or PD-PPS `online=27,35`; tier 1
  (15W VOOC, stock `mChargerTechnology=1`) on `hv_charger_status=1,2`; tier 0 normal
  charging otherwise — exactly stock OPPO behavior.
- **80% Smart Charging Limit** — `mysticSyncSamsungChargeLimitLocked` (called from
  the battery-state patch) mirrors ColorOS's `regular_charge_protection_switch` /
  `regular_charge_battery_level` settings onto Samsung's native
  `/sys/class/power_supply/battery/batt_full_capacity` node (kernel-enforced
  `VOTER_FULL_CAPACITY` with hardware `cap-2` hysteresis and honest status
  reporting, per `sec_battery.c` audit; `batt_slate_mode` was rejected because it
  auto-clears and fakes `online=0`). Writes are deduped via a static
  `sLastChargeCap` so sysfs is only touched on actual changes; the sysfs node is
  `chown system:system 0664` from `init.a52sxq.rc`.

### Plus Key

- **OnePlus 13T Plus Key doesn't exist on Samsung hardware** — mapped to simultaneous
  **Vol Up + Vol Down** (within 200 ms): `A52sxqPlusKeyHelper` is hooked into
  `PhoneWindowManagerExtImpl` *before* the `isOplusSpecialKey()` gate (which otherwise
  blocks volume keys entirely) and synthesizes ColorOS-native keycode `0x30c`/`780`
  through `StrategyActionButtonKeyLaunchApp`, swallowing the original volume events
  while the chord is active.

### Biometrics (face unlock / raise to wake)

- **Face Unlock (`ParanoidSense`/`SenseProvider`)** — the Paranoid Android Sense
  provider is staged into `services.jar` (`classes4.dex` — `classes.dex` is at
  99.8% of the 64K method limit) with ColorOS-compatibility remapping of the
  ignorelist resource IDs (`0x1070084..89`) and a hardcoded 1-enrollment limit
  replacing the missing `config_faceMaxTemplatesPerUser`. `AuthService` and
  `FaceService$FaceServiceWrapper` are hooked behind `SenseUtils.canUseProvider()`
  (`ro.face.sense_service` or `persist.face.sense_service`), `co.aospa.sense` is
  added to the shared-UID/signature permission allowlists, and `BiometricScheduler`
  gains a null-`mCurrentUserRetriever` guard (the 2-arg constructor the Sense
  provider uses otherwise NPEs in `checkCurrentUserAndStartNextOperation`).
  `ParanoidSense.apk` + all 4 Megvii libs (`libmegface.so`, `libFaceDetectCA.so`,
  `libMegviiUnlock.so`, `libMegviiUnlock-jni-1.2.so`) install into `system_ext`.
  Verified: **7/7 successful unlocks, ~1.2 s average latency, 0 HAL deaths.**
  Known cosmetic quirk: the ColorOS enroll UI has no camera preview and drops to
  black at finish, but enrollment and unlock both work cleanly.
- **Raise to Wake (`A52sxqRaiseToWakeHelper`)** — maps ColorOS's
  `oplus_customize_gesture_wake_up_arouse` secure setting directly onto Samsung's
  low-power hardware SLPI *Pick Up Gesture Wakeup* sensor (`type 25`, wake-up
  variant preferred): arms `requestTriggerSensor` when the screen turns off
  (`startedGoingToSleep`), disarms on wake (`finishedWakingUp`), and fires
  `PowerManager.wakeUp(WAKE_REASON_GESTURE)` on trigger only while non-interactive.
  Entirely catchall-guarded so sensor/SLPI oddities can never crash the system
  server.
- **FOD polish** — illumination is two atomic `SurfaceControl` layers created by
  `A52sxqUdfpsHelper`: `A52sOpticalSpot` (238×238 RGBA_8888 buffer allocated
  with Samsung's optical-FOD gralloc usage `0x400000933`, so HWC promotes it to
  a dedicated DRM plane at `421,2018` on CRTC `106`) and `A52sOpticalDim` (a
  full-screen black color layer whose alpha tracks the backlight, clamped to
  0.15–0.72). `PointerContext` minor/major report a realistic `12.0f` finger
  size on touch-down, enrollment keeps illumination on between taps, and the
  hit-test uses 20 px hysteresis (119 px enroll / 80 px auth circles).
- **Fingerprint display setup**: `ro.oplus.display.iris_systemui_disable_switch=1`
  skips the missing Pixelworks Iris HAL during optical unlock. The Samsung
  mask brightness write and the fingerprint animation stay in place.
- **Face Enroll UX** — `ActivityStarter.executeRequest` redirects the ColorOS
  face-enroll activities (`FaceEnrollNewActivity`/`FaceEnrollOldActivity`/
  `settings...FaceEnroll`) straight into `co.aospa.sense.activities.EnrollActivity`
  (one-line hook into `SenseUtils.maybeRedirectFaceEnroll`), so enrollment from
  Settings uses the native Sense UI end to end.
- Sense worker affinity: the staged Megvii library requests CPUs 0-3 at
  worker startup. Android overwrote the old boot-only cpuset on screen
  transitions. Verify sustained placement with Perfetto after flashing.

### Display / audio / UX

- **Wrong cutout/status bar geometry** — `A52sxqDisplayOverlay.apk` (static RRO,
  priority 99, gated on `ro.product.vendor.device=a52sxq`) sets status-bar height and
  cutout paths; OnePlus 13T/15 overlays and feature XMLs are cleaned, Samsung vendor
  RROs preserved (`_clean_op15_overlays_and_features`).
- **Rounded corners forced off** — `persist.sys.oplus.roundcorner.disable=1`.
- **120 Hz stutter** — duration-based VSync scheduling props, ADPF CPU hints, Kawase
  blur algorithm + caching (keeps glass blur on without Adreno 642L frame drops).
- **Only 2 stock sounds** — ColorOS 17 keeps its 79 ringtones + 46 notification tones
  inside `my_product/res/audio/haptic_ringtone/output170HZ/`; they are copied into
  `product/media/audio/` (`_install_a52sxq_ringtones`).
- **Memory pressure** — `a52sxq-boot-setup.sh` (late_start service) provisions a
  4 GiB LZ4 zram device + `vm.swappiness=100` and applies first-boot settings.
- **Bluetooth LDAC broken** — `_patch_bluetooth_ldac` plus a52sxq offload capability
  mirror.
- **Device identity** — `SM-A528B` / `Galaxy A52s 5G` market name, Snapdragon 778G
  cpuinfo, correct battery/camera specs (`_apply_a52sxq_device_info`).
- **AOD fixed (no more 1 Hz LTPO artifacts)** — `oplus.software.display.oha_support`
  is feature-disabled (Samsung's panel is 60/120 Hz, not LTPO), and an in-process
  `A52sxqDisplayPanelFeatureStub` Binder service is registered early in boot
  (`DisplayManagerServiceExtImpl.init`) answering the full
  `IDisplayPanelFeature` AIDL protocol — crucially reporting feature `0xd9` as
  `0x7` (no `gotoDozeWithOff`, smooth transitions supported) — so SystemUI/doze
  components stop crashing on the missing vendor HAL.
- **Tier 1+2 rendering performance** — `ro.hwui.texture_cache_size=96`,
  `ro.hwui.layer_cache_size=64`, `persist.oplus.display.vrr=0`, plus an in-process
  `PerformanceManager.getPerformanceService()` null-stub in `framework.jar` that
  ends the performance-HAL NPE retry spam (`persist.log.tag.DmtpClient=S` /
  `PerformanceManager=S` mop up the rest).
- **Game frame rate default** — `ro.surface_flinger.game_default_frame_rate_override=120`
  raises Android's separate per-game default (60 fps in the donor image) to 120 Hz.
  This is only the default for games that do not pick a rate themselves; it does
  not force 120 fps — apps can still request lower rates, and the fixed-120 Hz
  SurfaceFlinger props above remain the actual scheduling policy.
- **AudioEffectCenter removed** — `my_product/app/AudioEffectCenter` is debloated:
  Settings binds its `AudioxService` even without `ro.oplus.audio.effect.type`, and
  Samsung's audio HAL lacks effect `41f6c0f4`, so the service retried creation every
  three seconds. The matching feature declarations (`oplus.software.audio.audioeffect_support`,
  `oplus.software.audio.audiox_support`, `oplus.software.audio.effect.combined`) are
  commented out in the my_product permission XMLs so Settings stops advertising it.
  Limitation: this removes the OPLUS sound-effect presets entirely — there is no
  Dolby/equalizer port to replace them.
- **OGuard logging** — `persist.log.tag.OGuardManager_ModuleUsageUpdateHelper=W`
  only silences the observed spammy `I`-tag usage-update logging; it changes no
  OGuard behavior.
- **CPU/battery/log-spam efficiency** — silences ~1000 lines/s of
  `AudioBoost`/`AudioTrackExtImpl`/`bluetooth-a2dp-aidl` debug spam
  (`persist.log.tag.*`), disables redundant Oplus daemons (`persist.sys.midasd.enable=0`,
  `persist.sys.horae.enable=0`, `sys.oplus.minidump=off`) and the BT A2DP snoop
  filter — observed idle CPU free jumped from ~75% to ~96%.

### Connectivity / system integration (boot-setup.sh + init.a52sxq.rc)

- **5 GHz Wi-Fi 6 DFS channels invisible** — `a52sxq-wifi-fix.sh` (oneshot at
  `post-fs-data`, before the WLAN driver loads) bind-mounts a patched
  `WCNSS_qcom_cfg.ini` with the four kernel-audited keys (`gEnableDFSChnlScan=1`,
  `hostscan_adaptive_dwell_mode=4`, `gPassiveMaxChannelTime=200`,
  `gPassiveMaxChannelTimeConc=150`).
- **Double-Tap to Wake** — `aot_enable,1` written to `/sys/class/sec/tsp/cmd`.
- **Google Quick Share / global GMS** — `oplus_google_cn_gms_features.xml`
  rewritten to the global feature set (`GOOGLE_BUILD`, `GOOGLE_EXPERIENCE`,
  `EXCHANGE_6_2`), dropping the stock CN01 `cn.google.services` /
  `services_updater` declarations that made Play Services auto-disable Quick
  Share, Circle to Search, and other global GMS features; `ReceiveSurfaceService`,
  `SharingTileService`, and the sharing `MainActivity`/`SettingsMainActivity`
  are re-enabled at boot + `SharingTileService` appended to
  `oplus_sysui_qs_tiles`.
- **GMS push reliability** — doze whitelist, `RUN_IN_BACKGROUND`/
  `RUN_ANY_IN_BACKGROUND` appops, and `no_frozen` for `com.google.android.gms`/
  `gsf`/`com.android.vending`.
- **Crisp COINDC O-Haptics** — `haptic_feedback_intensity` +
  `hardware_haptic_feedback_intensity` forced to 1.
- **Reversible CN-only debloat** — 11 CN-only background services
  (`com.heytap.mcs`, `com.baidu.input_oppo`, `com.oplus.metis`,
  `com.oplus.deepthinker`, etc.) are `pm disable-user`'d — no files deleted,
  everything re-enableable.

### Camera

- **OplusCamera removed** — requires OnePlus APS vendor blobs that don't exist on
  Samsung (separate investigation). Replaced with LineageOS **Aperture**
  (`org.lineageos.aperture` + lens launcher) from the host PixelOS install — full
  Camera2 multi-lens support.

---

## 3. Current status & known limitations (honest checkpoint)

**NATIVE BOOT ACHIEVED** — ColorOS 17 booted natively on the custom
`5.4.302-coloros` kernel: `Launcher` + `SystemUI` live, all 87/87 `-coloros` `.ko`
modules and 7/7 OPEX modules loaded, Panoramic AOD HAL found, real Play Store
installed, Global GMS active, face unlock `HAL deaths: 0`, Aperture camera working,
USB ADB pre-authorized on first boot.

**Working:** boot (native EROFS), Wi-Fi, mobile data, VoLTE outgoing/incoming calls
(QCI=1 audio), USSD over IMS, NFC, Bluetooth/LDAC, audio + 125 stock
ringtones/notifications, 120 Hz display & cutout, OPEX (rounded folders/icons),
3-tier OPPO charging, Plus Key (Vol Up + Vol Down), Face Unlock (7/7 unlocks,
~1.2 s), Raise to Wake, Panoramic AOD + AOD double-tap-to-wake, Aperture camera,
USB MTP + ADB, Google Play Store + Quick Share.

**Known issues / open bugs:**

- **Power button broken (TOP PRIORITY)** — `scanCode=116` arrives as
  `KEYCODE_UNKNOWN` in `PhoneWindowManagerExtImpl`; the power button cannot lock
  the screen. Likely a missing/overridden keylayout (`Generic.kl`/`qpnp_pon.kl`/
  `gpio-keys.kl`) or `lib_inputflingerEx.so` mapping — under investigation.
- **Optical in-display fingerprint (ET713)** — the optical circle now lights up
  correctly. Two independent pieces are required and both are proven on-device
  (ColorOS 17 / `5.4.302-coloros`, 2026-12-09):
  1. the spot layer needs the `0x400000933` gralloc usage — stock
     `/system/lib64/libui.so` rejects bit 34, so the patched `libui.so` must be
     bind-mounted over it;
  2. **the SDE never arms the panel finger mask from that plane.** A standalone
     probe (`FpMaskProbe`) shows `actual_mask_brightness` stays `0` with the
     plane live, and jumps to `486` only when `A52sxqUdfpsHelper` writes
     `/sys/class/lcd/panel/mask_brightness` itself. Without that write the FOD
     area emits no light and every enrollment capture is rejected as
     `BAD_QUALITY 39`.
  `getEnrollmentTotalTimes` hard-returns 20 for `udfps_optical` (Samsung's HAL
  answers the Oplus cmd-1010 transact with a garbage 0), and cancel/enroll-done
  inject `forceCleanup()` so mask brightness never sticks on.
- **Enrollment does not reach 100 % yet (OPEN)** — with illumination fixed, the
  circle lights and Settings counts down 19→1, then the counter restarts at 19
  instead of completing. Live logcat shows the framework-side enrollment
  callback is never invoked at all: ColorOS's
  `FingerprintServiceProviderExtImpl.handleOnEnrollment` and Settings'
  `FingerprintEnrollProcessor.onEnrollProgress` produce zero log lines, while
  the HAL logs `enroll` once and libbauth restarts its sample accumulation
  (`pcf : 0x1012`) right after the last sample. So `onEnrollmentProgress` never
  leaves the HAL/vendor layer; see `AGENT_HANDOFF_A52SXQ.md` §8 for the exact
  evidence chain and the next instrument (flip the HAL's `onEnrollResult`
  `LOG(DEBUG)` site to `INFO` to see the reported `rem=` value).
- **Screen goes very dark while FOD is active** — FIXED in the 2025-12-09
  build: the root cause was ColorOS SystemUI's fullscreen **black**
  `OnScreenFingerprintDimLayer` (`OnScreenFingerprintUiMech`), added whenever
  `KeyguardFeatureOption.isLocalHBM()` is false. The stub
  `IDisplayPanelFeature` binder now returns `0x10` for feature `0xd3` (211),
  making `isLocalHBM()` true so the black dim layer is never created.
  The kernel keeps its own sysfs-driven HBM via the `finger_mask` path
  (`2be3c2fd2` + the `cf0382ab` >=486 floor shim).
- **Cannot delete enrolled fingerprints or face data in Settings** — removal does
  nothing; workaround is manually clearing `/data/system/users/0/settings_fingerprint.xml`
  + `/data/vendor_de/0/fpdata/*`.
- **Stock 1216×2640 60 fps HEVC live wallpapers (`pagani_*.mp4`)** — intentionally
  kept stock/unmodified; running two simultaneous 1216×2640@60fps HEVC decode
  engines exceeds Snapdragon 778G's `msm_vidc` limit; use static or 1080×2400.
- **App open/close animations** — Kawase blur caching removes most missed frames;
  the 60↔120 Hz VRR transition stutter is fixed in the 2025-12-09 build by pinning
  fixed 120 Hz (`enable_frame_rate_override=false`, content detection off, idle/touch
  down-switch timers 0); Samsung's vendor build.prop already carries the
  duration-based phase-offset config, so the ROM does not duplicate it.

**Roadmap (user-requested, not yet done):**

- **Setup Wizard (`OplusBootReg`) — RESTORED (2026-12-09):** removed from
  `DEBLOAT_PATHS` (and the inert `config.json` debloat) and `a52sxq-boot-setup.sh`
  now only pre-provisions (`device_provisioned` / `user_setup_complete`) when
  `com.coloros.bootreg` is absent, so the wizard owns first-boot provisioning.
  A factory reset is required to see it (a dirty flash over provisioned data
  skips it). The default launcher dock is pinned to **Phone, SMS, Chrome,
  Aperture** via `_patch_a52sxq_launcher_dock` (the stock hotseat pointed at
  the removed stock browser/camera packages, leaving empty dock slots).
- **Standalone all-in-one TWRP zip** flashable from ANY ROM (not just PixelOS):
  bundle `vendor.img` (with `-coloros` modules), `odm.img`, `boot.img`, `dtbo.img`,
  `vendor_boot.img` alongside `system.img` + `product.img`.

---

## 4. Build & flash

### Build

```bash
# full build from the original OTA zip (slow first time — 8.3 GiB payload)
./port.sh 123748111ed54c0ca56f00215d1fc529.zip

# iterate on patches in seconds: reuse the unpacked cache
./port.sh 123748111ed54c0ca56f00215d1fc529.zip out.zip --reuse-cache

# embed your ADB key, skip Aperture, keep work dir for inspection
./port.sh fw.zip out.zip --reuse-cache \
    --adb-pubkey ~/.android/adbkey.pub --no-aperture --keep-work
```

Flags: `--fs erofs|ext4` (default `erofs`, proven mountable on kernel 5.4.302 with
`-zlz4hc -E legacy-compress`), `--work-dir`, `--reuse-cache`, `--keep-work`,
`--adb-pubkey`, `--no-aperture`, `--allow-oversize`, `--bundle <dir>`,
`--kernel 5.4|6.12`, `--no-bundle`.

**Standalone by default:** when `a52sxq_stock/bundle/` exists (gitignored), its
`vendor.img`/`odm.img` (written into super) and `boot`/`dtbo`/`vendor_boot`/`vbmeta`/
`vbmeta_system` images are flashed byte-for-byte too, so the zip no longer needs
PixelOS installed first. The default bundle is the **5.4** kernel set (3-rev DTBO
covering board revisions 00/01/02) matching the PixelOS 5.4 vendor modules. The
system image auto-adapts to both kernels via `ro.kernel.version`.

`--kernel 6.12` (or `--bundle a52sxq_stock/bundle-6.12`) packages the experimental
6.12.96 kernel set instead; it currently ships only a board-id 02 DTBO and should
not be offered to r00/r01 units. 6.12 can also be applied to an installed 5.4 ROM
with the standalone `ColorOS-Kernel-6.12.96-*` ZIPs; switching back requires a
self-contained 5.4 restore ZIP that also rewrites `dtbo`/`vendor_boot` (the 5.4
AnyKernel3 ZIP alone only replaces `boot` and `/vendor/lib/modules`).

Dump stock images from a working device, e.g.
`adb exec-out "su -c 'dd if=/dev/block/by-name/vendor_boot'" > a52sxq_stock/bundle/vendor_boot.img`
(logical ones from `/dev/block/mapper/vendor` and `/dev/block/mapper/odm`).
`--no-bundle` builds the old system/product-only zip.

### Flash (TWRP/OrangeFox)

1. Be on **PixelOS 17** (or compatible `a52sxq` Android 17 vendor/kernel) — the zip
   keeps your `vendor`, `odm`, `boot`, `dtbo`, `vendor_boot` 100% untouched.
2. Back up `super` and `data` first.
3. Flash the zip in TWRP. The installer asserts the device (`a52sxq`/`SM-A528B`),
   then uses recovery `lptools` to resize **only** `system` and `product` inside
   `samsung_dynamic_partitions` (product is shrunk first to free space before system
   grows). Because TWRP's `toybox unzip` cannot extract >4 GiB ZIP64 entries, the
   zip is laid out so `images/system.img` (`ZIP_STORED`) starts on an exact
   4096-byte boundary and is flashed by direct `dd` out of the zip file itself
   (`dd if="$ZIPFILE" of="$SYS_DEV" bs=4096 skip=$SYS_OFFSET_4K count=$SYS_SIZE_4K`),
   with on-device superblock magic verification (`e2e1f5e0` EROFS / `53ef` ext4)
   that aborts loudly instead of silently booting the old OS. **Note:** any zip
   built before this fix must be rebuilt — re-run with `--reuse-cache`.
4. **Format Data** on first install from another ROM.
5. Reboot — first boot takes several minutes while ART recompiles.

## 5. Performance tuning (RAM / CPU / GPU) — measured, not assumed

Everything below was read live from the device (6 GB SM-A528B, kernel
`5.4.302-coloros-g18818ddeb702`), not carried over from the OnePlus 15 the
userspace comes from.

**CPU — already at QCOM's latency-first profile, so the port writes nothing.**
SM7325 is 1+3+4; the kernel proves it by registering thermal cooling devices at
`cpu0`, `cpu4` and `cpu7`:

| policy | range | up_rate_limit | down_rate_limit | hispeed_load | pl |
| --- | --- | --- | --- | --- | --- |
| `policy0` (cpu0-3, A55) | 300 MHz – 1.80 GHz | 0 | 0 | 90 | 1 |
| `policy4` (cpu4-6, A78) | 691 MHz – 2.40 GHz | 0 | 0 | 85 | 1 |
| `policy7` (cpu7, A78) | 806 MHz – 2.40 GHz | 0 | 0 | 85 | 1 |

The common GSI tweak of forcing the ramp limits to 0 is therefore a no-op here,
and `msm_performance` exposes only `cpu_min_freq`/`cpu_max_freq`/
`core_ctl_register` — there is no `touchboost` parameter on this kernel. So
`a52sxq-boot-setup.sh` deliberately contains no governor writes, no frequency
floors and no `throttling` change: the device is passively cooled and stock
thermal mitigation (`thermal_zone cpu-*-step/-usr` are already the active
cooling devices) must keep working.

**GPU — left at stock on purpose.** Adreno 642L runs `msm-adreno-tz` with three
pwrlevels (550/450/315 MHz), `min_pwrlevel=2`, `max_pwrlevel=0`,
`idle_timer=58 ms`. The pwrlevel table is only documented in the kernel source,
which is not in this repo, so raising the idle timer or pinning a pwrlevel
trades jank for heat with no way to measure the result here. The GPU work that
*is* done is framework-side, in `system.prop`: `debug.sf.*`, Kawase blur
caching, fixed 120 Hz with no idle/touch down-switch, ADPF CPU hints.

**RAM — zram is the only swap and it is sized for this device.** Measured:
`MemTotal` 5.24 GB, `zram0` 4 GiB with `lz4` active at priority 32758 (~1.2 GB
used), `vm.swappiness=100`, `vm.page-cluster=0`. The boot script only rebuilds
zram when it is smaller than 4 GiB, so a reboot does not re-create it.
`ro.lmk.*` is deliberately **unset** so lmkd's defaults scale from the real
6 GB; copying the OnePlus 15's thresholds would kill background apps early.

ColorOS's own memory stack is inert on this kernel and needs no patching — all
of it verified absent on-device:

* `init.oplus.nandswap.rc` writes cgroup-v1 nodes (`/sys/fs/cgroup/memory.app_score`)
  that do not exist under Android 17's cgroup v2 (`open() failed` in dmesg).
* `oplus_kswapd_profile.sh` / `kswapdstatd` need `/proc/oplus_mem/*`, which this
  kernel does not provide.
* OPlus UX scheduling needs `/proc/oplus_scheduler/*`, also absent, which is why
  `SchedAssist: binderSetThreadUxFlagByIoctl: mSharedBinderUxFd=-1` repeats.

Where the memory actually goes (PSS): SystemUI 388 MB, system_server 384 MB,
camera provider 144 MB, GMS 137 MB, SurfaceFlinger 125 MB, launcher 117 MB,
Chrome 213 MB plus 61/95 MB children. Nothing OS-side is obviously wasteful; the
largest single consumer observed was a user app (Morphe Manager, 161 MB plus a
469 MB `libjava_exec.so` patch child).

**Tested live and rejected.** Two candidate tweaks were measured on-device and
reverted; both are recorded here so they are not "rediscovered" later:

* kgsl `idle_timer` 58 ms -> 150 ms, launcher page flips via `input swipe`,
  A/B/A with ~370 frames per arm: p50/p90/p95/p99 stayed at 8/15/15/17 ms and
  janky frames were 1-2 per arm (0.27-0.53 %, i.e. noise). The GPU never left
  315 MHz because a page flip does not need it, so keeping clocks warm buys
  nothing.
* schedutil `hispeed_load` 90/85/85 -> 60/60/60, measuring cold-ish launches of
  `com.android.settings` (`am force-stop` + `am start -W`, n=5 per arm):
  median `TotalTime` 630 ms and 640 ms stock versus 657 ms lowered. No gain,
  slightly worse -- the ~630 ms is app init work, not CPU ramp.

**Known waste that needs kernel or vendor work** (counts from one full boot
capture of the working permissive image):

| source | count / boot | why it is not fixed here |
| --- | --- | --- |
| `vendor_locservice` retrying `vendor.qti.gnss.ILocAidlGnss/default` | 715 dmesg lines (~1/s, forever) | the AIDL GNSS HAL is absent from this vendor; stopping the service would remove GPS entirely, providing the HAL is a vendor-side port |
| `servicemanager: BinderStats initBinderStats mBinderStatsFd failed` | 363 | servicemanager needs binder stats from the kernel, not present in this 5.4 tree |
| `SchedAssist: binderSetThreadUxFlagByIoctl: mSharedBinderUxFd=-1` | 170 | OPlus UX scheduling needs `/proc/oplus_scheduler/*` (kernel-side) |
| `UAH-UahAdaptHelper: getAidlService uah urcc service = null`, `hwservicemanager: Cannot find vendor.oplus.hardware.communica…` | 98 | absent OPlus HALs; the calls are already failure-tolerant |
| `CHIUSECASE` / `QC_3A` camera debug, `SurfaceFlinger: map unknown (DCI-P3…)` | 1100+ | userspace debug logging; safe to drop with `persist.log.tag.<tag>=S` if log volume matters |
| `sm5714_fg_get_property`, `sec_bat_show_attrs`, `[SDE] get_lcd_attached`, `netio lo …` | 500+ | kernel `printk`, needs the kernel source that is not in this repo |

Re-measure with `dumpsys meminfo`, `/proc/swaps`, and
`dumpsys gfxinfo <pkg> framestats` (p50/p95 frame time and janky %) before and
after any change here; correctness of the numbers above is the point of this
section, so update it whenever a knob is actually changed.

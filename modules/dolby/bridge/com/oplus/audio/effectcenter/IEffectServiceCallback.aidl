package com.oplus.audio.effectcenter;
interface IEffectServiceCallback {
 void EffectServiceStatusChangeCallback(); void EffectServiceConnectStatusCallback(boolean status);
 void EffectServiceDsCallback(boolean enabled); void EffectServiceProfileCallback(int profile);
 void EffectServiceIsBtSupported(boolean supported); void EffectServiceConnectDeviceStatusChangeCallback(int status);
}

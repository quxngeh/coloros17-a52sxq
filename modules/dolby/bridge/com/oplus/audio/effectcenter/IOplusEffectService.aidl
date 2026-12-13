package com.oplus.audio.effectcenter;
import com.oplus.audio.effectcenter.IEffectServiceCallback;
interface IOplusEffectService {
 void setEnabled(boolean enabled); boolean getEnabled(); void setMusicIeqPreset(int preset); int getMusicIeqPreset();
 void setEffectCategory(int mode); int getEffectCategory(); void setMusicGeqBandGains(in int[] gains); int[] getMusicGeqBandGains();
 boolean isBtDeviceSupported(String name); void setParameter(String key, String value); String getParameters(String key);
 void registerCallback(IEffectServiceCallback listener); void unRegisterCallback(IEffectServiceCallback listener);
 void setCustomGeqBandGains(in int[] gains, boolean headset, int preset); int[] getCustomGeqBandGains(boolean headset); int getCustomPresetEQType(boolean headset);
}

.class public abstract Lvendor/aospa/biometrics/face/ISenseService$Stub;
.super Landroid/os/Binder;
.source "ISenseService.java"

# interfaces
.implements Lvendor/aospa/biometrics/face/ISenseService;


# direct methods
.method public constructor <init>()V
    .locals 1

    .line 72
    invoke-direct {p0}, Landroid/os/Binder;-><init>()V

    .line 73
    const-string v0, "vendor.aospa.biometrics.face.ISenseService"

    invoke-virtual {p0, p0, v0}, Landroid/os/Binder;->attachInterface(Landroid/os/IInterface;Ljava/lang/String;)V

    return-void
.end method

.method public static asInterface(Landroid/os/IBinder;)Lvendor/aospa/biometrics/face/ISenseService;
    .locals 2

    if-nez p0, :cond_0

    const/4 p0, 0x0

    return-object p0

    .line 84
    :cond_0
    const-string v0, "vendor.aospa.biometrics.face.ISenseService"

    invoke-interface {p0, v0}, Landroid/os/IBinder;->queryLocalInterface(Ljava/lang/String;)Landroid/os/IInterface;

    move-result-object v0

    if-eqz v0, :cond_1

    .line 85
    instance-of v1, v0, Lvendor/aospa/biometrics/face/ISenseService;

    if-eqz v1, :cond_1

    .line 86
    check-cast v0, Lvendor/aospa/biometrics/face/ISenseService;

    return-object v0

    .line 88
    :cond_1
    new-instance v0, Lvendor/aospa/biometrics/face/ISenseService$Stub$Proxy;

    invoke-direct {v0, p0}, Lvendor/aospa/biometrics/face/ISenseService$Stub$Proxy;-><init>(Landroid/os/IBinder;)V

    return-object v0
.end method


# virtual methods
.method public asBinder()Landroid/os/IBinder;
    .locals 0

    return-object p0
.end method

.method public onTransact(ILandroid/os/Parcel;Landroid/os/Parcel;I)Z
    .locals 2

    const/4 v0, 0x1

    if-lt p1, v0, :cond_0

    const v1, 0xffffff

    if-gt p1, v1, :cond_0

    .line 97
    const-string v1, "vendor.aospa.biometrics.face.ISenseService"

    invoke-virtual {p2, v1}, Landroid/os/Parcel;->enforceInterface(Ljava/lang/String;)V

    :cond_0
    packed-switch p1, :pswitch_data_0

    .line 216
    invoke-super {p0, p1, p2, p3, p4}, Landroid/os/Binder;->onTransact(ILandroid/os/Parcel;Landroid/os/Parcel;I)Z

    move-result p0

    return p0

    .line 203
    :pswitch_0
    invoke-virtual {p2}, Landroid/os/Parcel;->readInt()I

    move-result p1

    .line 205
    invoke-virtual {p2}, Landroid/os/Parcel;->readBoolean()Z

    move-result p3

    .line 207
    invoke-virtual {p2}, Landroid/os/Parcel;->createByteArray()[B

    move-result-object p4

    .line 209
    invoke-virtual {p2}, Landroid/os/Parcel;->readInt()I

    move-result v1

    .line 210
    invoke-virtual {p2}, Landroid/os/Parcel;->enforceNoDataAvail()V

    .line 211
    invoke-interface {p0, p1, p3, p4, v1}, Lvendor/aospa/biometrics/face/ISenseService;->setFeature(IZ[BI)V

    goto/16 :goto_0

    .line 191
    :pswitch_1
    invoke-virtual {p2}, Landroid/os/Parcel;->readInt()I

    move-result p1

    .line 193
    invoke-virtual {p2}, Landroid/os/Parcel;->readInt()I

    move-result p4

    .line 194
    invoke-virtual {p2}, Landroid/os/Parcel;->enforceNoDataAvail()V

    .line 195
    invoke-interface {p0, p1, p4}, Lvendor/aospa/biometrics/face/ISenseService;->getFeature(II)Z

    move-result p0

    .line 196
    invoke-virtual {p3}, Landroid/os/Parcel;->writeNoException()V

    .line 197
    invoke-virtual {p3, p0}, Landroid/os/Parcel;->writeBoolean(Z)V

    goto/16 :goto_0

    .line 183
    :pswitch_2
    invoke-interface {p0}, Lvendor/aospa/biometrics/face/ISenseService;->getFeatureCount()I

    move-result p0

    .line 184
    invoke-virtual {p3}, Landroid/os/Parcel;->writeNoException()V

    .line 185
    invoke-virtual {p3, p0}, Landroid/os/Parcel;->writeInt(I)V

    goto/16 :goto_0

    .line 176
    :pswitch_3
    invoke-virtual {p2}, Landroid/os/Parcel;->readStrongBinder()Landroid/os/IBinder;

    move-result-object p1

    invoke-static {p1}, Lvendor/aospa/biometrics/face/ISenseServiceReceiver$Stub;->asInterface(Landroid/os/IBinder;)Lvendor/aospa/biometrics/face/ISenseServiceReceiver;

    move-result-object p1

    .line 177
    invoke-virtual {p2}, Landroid/os/Parcel;->enforceNoDataAvail()V

    .line 178
    invoke-interface {p0, p1}, Lvendor/aospa/biometrics/face/ISenseService;->setCallback(Lvendor/aospa/biometrics/face/ISenseServiceReceiver;)V

    goto :goto_0

    .line 168
    :pswitch_4
    invoke-interface {p0}, Lvendor/aospa/biometrics/face/ISenseService;->revokeChallenge()I

    move-result p0

    .line 169
    invoke-virtual {p3}, Landroid/os/Parcel;->writeNoException()V

    .line 170
    invoke-virtual {p3, p0}, Landroid/os/Parcel;->writeInt(I)V

    goto :goto_0

    .line 161
    :pswitch_5
    invoke-virtual {p2}, Landroid/os/Parcel;->createByteArray()[B

    move-result-object p1

    .line 162
    invoke-virtual {p2}, Landroid/os/Parcel;->enforceNoDataAvail()V

    .line 163
    invoke-interface {p0, p1}, Lvendor/aospa/biometrics/face/ISenseService;->resetLockout([B)V

    goto :goto_0

    .line 153
    :pswitch_6
    invoke-virtual {p2}, Landroid/os/Parcel;->readInt()I

    move-result p1

    .line 154
    invoke-virtual {p2}, Landroid/os/Parcel;->enforceNoDataAvail()V

    .line 155
    invoke-interface {p0, p1}, Lvendor/aospa/biometrics/face/ISenseService;->remove(I)V

    goto :goto_0

    .line 145
    :pswitch_7
    invoke-interface {p0}, Lvendor/aospa/biometrics/face/ISenseService;->getAuthenticatorId()I

    move-result p0

    .line 146
    invoke-virtual {p3}, Landroid/os/Parcel;->writeNoException()V

    .line 147
    invoke-virtual {p3, p0}, Landroid/os/Parcel;->writeInt(I)V

    goto :goto_0

    .line 136
    :pswitch_8
    invoke-virtual {p2}, Landroid/os/Parcel;->readInt()I

    move-result p1

    .line 137
    invoke-virtual {p2}, Landroid/os/Parcel;->enforceNoDataAvail()V

    .line 138
    invoke-interface {p0, p1}, Lvendor/aospa/biometrics/face/ISenseService;->generateChallenge(I)J

    move-result-wide p0

    .line 139
    invoke-virtual {p3}, Landroid/os/Parcel;->writeNoException()V

    .line 140
    invoke-virtual {p3, p0, p1}, Landroid/os/Parcel;->writeLong(J)V

    goto :goto_0

    .line 128
    :pswitch_9
    invoke-interface {p0}, Lvendor/aospa/biometrics/face/ISenseService;->enumerate()I

    move-result p0

    .line 129
    invoke-virtual {p3}, Landroid/os/Parcel;->writeNoException()V

    .line 130
    invoke-virtual {p3, p0}, Landroid/os/Parcel;->writeInt(I)V

    goto :goto_0

    .line 117
    :pswitch_a
    invoke-virtual {p2}, Landroid/os/Parcel;->createByteArray()[B

    move-result-object p1

    .line 119
    invoke-virtual {p2}, Landroid/os/Parcel;->readInt()I

    move-result p3

    .line 121
    invoke-virtual {p2}, Landroid/os/Parcel;->createIntArray()[I

    move-result-object p4

    .line 122
    invoke-virtual {p2}, Landroid/os/Parcel;->enforceNoDataAvail()V

    .line 123
    invoke-interface {p0, p1, p3, p4}, Lvendor/aospa/biometrics/face/ISenseService;->enroll([BI[I)V

    goto :goto_0

    .line 111
    :pswitch_b
    invoke-interface {p0}, Lvendor/aospa/biometrics/face/ISenseService;->cancel()V

    goto :goto_0

    .line 104
    :pswitch_c
    invoke-virtual {p2}, Landroid/os/Parcel;->readLong()J

    move-result-wide p3

    .line 105
    invoke-virtual {p2}, Landroid/os/Parcel;->enforceNoDataAvail()V

    .line 106
    invoke-interface {p0, p3, p4}, Lvendor/aospa/biometrics/face/ISenseService;->authenticate(J)V

    :goto_0
    return v0

    :pswitch_data_0
    .packed-switch 0x1
        :pswitch_c
        :pswitch_b
        :pswitch_a
        :pswitch_9
        :pswitch_8
        :pswitch_7
        :pswitch_6
        :pswitch_5
        :pswitch_4
        :pswitch_3
        :pswitch_2
        :pswitch_1
        :pswitch_0
    .end packed-switch
.end method

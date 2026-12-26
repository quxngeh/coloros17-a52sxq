.class public final synthetic Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda2;
.super Ljava/lang/Object;
.source "R8$$SyntheticClass"

# interfaces
.implements Ljava/lang/Runnable;


# instance fields
.field public final synthetic f$0:Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;

.field public final synthetic f$1:I

.field public final synthetic f$2:Lcom/android/server/biometrics/sensors/ClientMonitorCallbackConverter;

.field public final synthetic f$3:I

.field public final synthetic f$4:Landroid/os/IBinder;

.field public final synthetic f$5:Ljava/lang/String;

.field public final synthetic f$6:I


# direct methods
.method public synthetic constructor <init>(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;ILcom/android/server/biometrics/sensors/ClientMonitorCallbackConverter;ILandroid/os/IBinder;Ljava/lang/String;I)V
    .locals 0

    .line 0
    invoke-direct {p0}, Ljava/lang/Object;-><init>()V

    iput-object p1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda2;->f$0:Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;

    iput p2, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda2;->f$1:I

    iput-object p3, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda2;->f$2:Lcom/android/server/biometrics/sensors/ClientMonitorCallbackConverter;

    iput p4, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda2;->f$3:I

    iput-object p5, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda2;->f$4:Landroid/os/IBinder;

    iput-object p6, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda2;->f$5:Ljava/lang/String;

    iput p7, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda2;->f$6:I

    return-void
.end method


# virtual methods
.method public final run()V
    .locals 7

    .line 0
    iget-object v0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda2;->f$0:Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;

    iget v1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda2;->f$1:I

    iget-object v2, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda2;->f$2:Lcom/android/server/biometrics/sensors/ClientMonitorCallbackConverter;

    iget v3, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda2;->f$3:I

    iget-object v4, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda2;->f$4:Landroid/os/IBinder;

    iget-object v5, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda2;->f$5:Ljava/lang/String;

    iget v6, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda2;->f$6:I

    invoke-static/range {v0 .. v6}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->$r8$lambda$WCZVGbab-4U3aw_2HlojbWDjq8w(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;ILcom/android/server/biometrics/sensors/ClientMonitorCallbackConverter;ILandroid/os/IBinder;Ljava/lang/String;I)V

    return-void
.end method

.class public final synthetic Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda16;
.super Ljava/lang/Object;
.source "R8$$SyntheticClass"

# interfaces
.implements Ljava/util/function/Supplier;


# instance fields
.field public final synthetic f$0:Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;

.field public final synthetic f$1:I


# direct methods
.method public synthetic constructor <init>(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;I)V
    .locals 0

    .line 0
    invoke-direct {p0}, Ljava/lang/Object;-><init>()V

    iput-object p1, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda16;->f$0:Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;

    iput p2, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda16;->f$1:I

    return-void
.end method


# virtual methods
.method public final get()Ljava/lang/Object;
    .locals 1

    .line 0
    iget-object v0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda16;->f$0:Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;

    iget p0, p0, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider$$ExternalSyntheticLambda16;->f$1:I

    invoke-static {v0, p0}, Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;->$r8$lambda$5sVnU0IbPbMEEGEyUsFqc1WqBsY(Lcom/android/server/biometrics/sensors/face/sense/SenseProvider;I)Lvendor/aospa/biometrics/face/ISenseService;

    move-result-object p0

    return-object p0
.end method

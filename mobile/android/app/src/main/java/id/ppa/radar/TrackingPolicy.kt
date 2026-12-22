package id.ppa.radar

// All durations use elapsed realtime. Do not use a wall clock to schedule retries.
internal class RetryWindow {
    private var delaySeconds=2L
    var next=0L
        private set
    fun failed(now:Long){
        next=now+delaySeconds*1000
        delaySeconds=minOf(32L,delaySeconds*2)
    }
    fun clear(){next=0; delaySeconds=2}
}

internal fun freshFix(elapsed:Long, stamp:Long, after:Long, wallAge:Long, accuracy:Float):Boolean =
    stamp>after && elapsed-stamp in 0L..8000L && wallAge in -1000L..8000L &&
        accuracy.isFinite() && accuracy>0

internal enum class ShiftPhase { WORK, PAUSE, RESUME, END }
internal fun phase(elapsed:Long, deadline:Long, resumeAt:Long, end:Long):ShiftPhase = when {
    elapsed<deadline -> ShiftPhase.WORK
    resumeAt==0L || elapsed>=end -> ShiftPhase.END
    elapsed<resumeAt -> ShiftPhase.PAUSE
    else -> ShiftPhase.RESUME
}

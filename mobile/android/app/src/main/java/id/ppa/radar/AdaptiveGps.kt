package id.ppa.radar

import kotlin.math.*

internal data class MotionFix(
    val north: Double, val east: Double, val accuracy: Double, val timeMs: Long,
    val speed: Double, val bearing: Double, val speedError: Double, val bearingError: Double
) {
    fun reliable() = speed in 0.55..2.7 && bearing in 0.0..360.0 &&
        speedError in 0.0..0.5 && speedError < speed * 0.5 && bearingError in 0.0..25.0
}

// Only correct a fresh accepted observation. No saved trail, guessed start or offline extrapolation.
internal fun adaptGps(last: MotionFix?, now: MotionFix): MotionFix {
    if (last == null || !last.reliable() || !now.reliable() ||
        now.accuracy <= 5 || now.accuracy > 30 || last.accuracy > 30) return now
    val dt = (now.timeMs - last.timeMs) / 1000.0
    if (dt !in 1.0..16.0 || abs(now.speed - last.speed) > 0.7) return now
    val theta = Math.toRadians(now.bearing)
    val prev = Math.toRadians(last.bearing)
    if (cos(theta - prev) < cos(Math.toRadians(35.0))) return now
    val dn = last.north - now.north + dt * (last.speed*cos(prev) + now.speed*cos(theta)) / 2
    val de = last.east - now.east + dt * (last.speed*sin(prev) + now.speed*sin(theta)) / 2
    val residual = hypot(dn, de)
    if (!residual.isFinite() || residual < 0.5 || residual > min(30.0, last.accuracy + now.accuracy)) return now
    val motionError = dt * (max(now.speedError, last.speedError) +
        max(now.speed, last.speed) * sin(Math.toRadians(max(now.bearingError, last.bearingError))))
    val weight = minOf(0.45, 4.0/residual, now.accuracy / (now.accuracy + last.accuracy + motionError))
    // Enclose the original reported uncertainty even after shifting the estimate.
    return now.copy(north = now.north + weight*dn, east = now.east + weight*de,
        accuracy = now.accuracy + weight*residual)
}

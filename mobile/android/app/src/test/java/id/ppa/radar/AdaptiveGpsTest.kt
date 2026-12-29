package id.ppa.radar

import org.junit.Assert.*
import org.junit.Test
import kotlin.math.hypot

class AdaptiveGpsTest {
    private val start=MotionFix(0.0,0.0,20.0,1000L,1.0,90.0,0.2,8.0)
    private val end=start.copy(timeMs=13000L,east=22.0)

    @Test fun conservativeCorrection(){
        val result=adaptGps(start,end)
        assertTrue(result.east < end.east)
        val delta=hypot(result.north-end.north,result.east-end.east)
        assertTrue(delta<=4.000001)
        assertTrue(result.accuracy>=end.accuracy+delta-1e-8)
        assertTrue(adaptGps(start,end.copy(bearing=359.0))==end.copy(bearing=359.0))
    }

    @Test fun noPredictionAcrossGapsOrBadData(){
        assertSame(end,adaptGps(null,end))
        for (fix in listOf(end.copy(speed=0.0),end.copy(speed=2.2),end.copy(bearing=270.0),
            end.copy(timeMs=20000L),end.copy(timeMs=0),end.copy(speedError=1.0),
            end.copy(bearingError=Double.NaN),end.copy(accuracy=5.0),end.copy(east=80.0))){
            assertSame(fix,adaptGps(start,fix))
        }
    }

    @Test fun northWrap(){
        val a=start.copy(bearing=359.0)
        val b=end.copy(bearing=1.0,east=0.0,north=22.0)
        assertTrue(adaptGps(a,b).north < b.north)
    }
}

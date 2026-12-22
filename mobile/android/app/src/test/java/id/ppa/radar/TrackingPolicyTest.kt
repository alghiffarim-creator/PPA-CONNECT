package id.ppa.radar

import org.junit.Assert.*
import org.junit.Test

class TrackingPolicyTest {
    @Test fun lunchRequiresConsentAndNeverExtendsShift(){
        assertEquals(ShiftPhase.WORK,phase(99,100,0,0))
        assertEquals(ShiftPhase.END,phase(100,100,0,0))
        assertEquals(ShiftPhase.PAUSE,phase(100,100,200,300))
        assertEquals(ShiftPhase.PAUSE,phase(199,100,200,300))
        assertEquals(ShiftPhase.RESUME,phase(200,100,200,300))
        assertEquals(ShiftPhase.END,phase(300,100,200,300))
        assertEquals(ShiftPhase.END,phase(1000,100,200,300))
    }
    @Test fun freshAfterReconnection(){
        assertTrue(freshFix(11000,10500,10000,500,6f))
        assertFalse(freshFix(11000,10000,10000,1000,6f))
        assertFalse(freshFix(11000,11001,10000,0,6f))
        assertFalse(freshFix(11000,2000,0,1000,6f))
        assertFalse(freshFix(11000,10500,0,9000,6f))
        assertFalse(freshFix(11000,10500,0,500,Float.NaN))
        assertFalse(freshFix(11000,10500,0,500,0f))
    }
    @Test fun boundedRetriesResetAfterSuccess(){
        val retry=RetryWindow()
        for(delay in listOf(2,4,8,16,32,32)){
            retry.failed(1000)
            assertEquals(1000L+delay*1000L,retry.next)
        }
        retry.clear()
        assertEquals(0L,retry.next)
        retry.failed(3000)
        assertEquals(5000L,retry.next)
    }
}

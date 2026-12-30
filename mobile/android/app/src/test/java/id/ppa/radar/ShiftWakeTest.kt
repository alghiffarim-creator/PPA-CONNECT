package id.ppa.radar

import org.junit.Assert.*
import org.junit.Test

class ShiftWakeTest {
    @Test fun refreshOnceBeforeTimeout(){
        for(i in listOf(12L,20L)){
            assertFalse(refreshDue(i,i*1000+4999,false))
            assertTrue(refreshDue(i,i*1000+5000,false))
            assertFalse(refreshDue(i,i*1000+5001,true))
            assertFalse(refreshDue(i,missingFixMs(i),false))
        }
        assertFalse(refreshDue(0,20000,false))
    }
    @Test fun onlyRecoverNetworkOutages(){
        assertTrue(retryOnNetwork(true,true,true))
        assertFalse(retryOnNetwork(false,true,true))
        assertFalse(retryOnNetwork(true,false,true))
        assertFalse(retryOnNetwork(true,true,false))
    }
    @Test fun boundedGpsCadence(){
        for(still in listOf(false,true)) for(low in listOf(false,true)){
            val seconds=requestSeconds(still,low)
            assertTrue(seconds in 12L..20L)
            assertTrue(missingFixMs(seconds) in (seconds*1000L+1000L)..36000L)
        }
    }
    @Test fun transientMissingNotificationPausesBeforeStopping(){
        val check=NoticeCheck()
        assertEquals(NoticeState.WAIT,check.check(100,false))
        assertEquals(NoticeState.OK,check.check(4000,true))
        assertEquals(NoticeState.WAIT,check.check(5200,false))
        assertEquals(NoticeState.WAIT,check.check(10199,false))
        assertEquals(NoticeState.STOP,check.check(10200,false))
    }
    @Test fun lockedThroughLunch(){
        val noon=10000L
        val resume=noon+3600000L
        val end=resume+60000L
        assertEquals(ShiftPhase.WORK,phase(noon-1,noon,resume,end))
        assertEquals(ShiftPhase.PAUSE,phase(noon,noon,resume,end))
        assertEquals(ShiftPhase.PAUSE,phase(resume-1,noon,resume,end))
        val active=phase(resume,noon,resume,end)
        assertNotEquals(ShiftPhase.PAUSE,active)
        assertNotEquals(ShiftPhase.END,active)
        assertEquals(active,phase(resume+12000,noon,resume,end))
        assertEquals(ShiftPhase.END,phase(end,noon,resume,end))
        assertEquals(ShiftPhase.END,phase(noon,noon,0,0))
    }
}

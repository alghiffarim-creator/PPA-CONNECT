package id.ppa.radar;

import org.junit.Test;
import static org.junit.Assert.assertEquals;

public class IntervalTest {
    @Test public void batteryPriority() {
        assertEquals(12, RadarServiceKt.intervalSeconds(false, false));
        assertEquals(30, RadarServiceKt.intervalSeconds(true, false));
        assertEquals(35, RadarServiceKt.intervalSeconds(false, true));
        assertEquals(35, RadarServiceKt.intervalSeconds(true, true));
    }
}

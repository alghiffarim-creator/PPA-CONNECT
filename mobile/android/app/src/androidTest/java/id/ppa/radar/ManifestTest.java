package id.ppa.radar;

import static org.junit.Assert.*;
import android.content.ComponentName;
import android.content.Context;
import android.content.pm.ServiceInfo;
import android.os.Build;
import androidx.test.platform.app.InstrumentationRegistry;
import org.junit.Test;

public class ManifestTest {
    @Test public void serviceIsPrivate() throws Exception {
        Context app = InstrumentationRegistry.getInstrumentation().getTargetContext();
        ServiceInfo info = app.getPackageManager().getServiceInfo(new ComponentName(app, RadarService.class), 0);
        assertFalse(info.exported);
        assertEquals(0, info.flags & ServiceInfo.FLAG_STOP_WITH_TASK);
        if (Build.VERSION.SDK_INT >= 29)
            assertEquals(ServiceInfo.FOREGROUND_SERVICE_TYPE_LOCATION, info.getForegroundServiceType());
    }
}

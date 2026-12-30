package id.ppa.radar

import org.junit.Assert.*
import org.junit.Test

class SecurityTest {
    private val id="id.ppa.radar.wara.pilot"
    private val origin="https://ppa-connect-production.up.railway.app"
    private val signer="425b1cf28d4343c1825d326d102a9a01fc6b754fdffdf1cfd268c19635fadd47"

    @Test fun officialReleaseOnly(){
        assertTrue(ReleaseIntegrity.accepts(id,origin,false,listOf(signer)))
        assertFalse(ReleaseIntegrity.accepts(id,origin,true,listOf(signer)))
        assertFalse(ReleaseIntegrity.accepts(id,origin,false,emptyList()))
        assertFalse(ReleaseIntegrity.accepts(id,origin,false,listOf("different")))
        assertFalse(ReleaseIntegrity.accepts(id,origin,false,listOf(signer,"other")))
        assertFalse(ReleaseIntegrity.accepts(id,origin,false,listOf("18085891a733531a26278a825130e18386e022803a36d59ebc1184fd495c0904")))
        assertFalse(ReleaseIntegrity.accepts("id.ppa.radar.production",origin,false,listOf(signer)))
        assertFalse(ReleaseIntegrity.accepts("other",origin,false,listOf(signer)))
        assertFalse(ReleaseIntegrity.accepts(id,"https://example.invalid",false,listOf(signer)))
    }

    @Test fun credentialInvalidation(){
        val c=Credential("test")
        assertEquals("Bearer test",c.header())
        c.clear()
        assertThrows(Refused::class.java){c.header()}
    }

    @Test fun tokenScope(){
        assertTrue(allowedEndpoint("/api/auth/login",false))
        assertTrue(allowedEndpoint("/api/auth/logout",true))
        assertTrue(allowedEndpoint("$RADIUS/inside",true))
        assertFalse(allowedEndpoint("/api/auth/login",true))
        assertFalse(allowedEndpoint("$RADIUS/inside",false))
        assertFalse(allowedEndpoint("/api/users",true))
        assertFalse(allowedEndpoint("https://example.invalid",true))
    }
}

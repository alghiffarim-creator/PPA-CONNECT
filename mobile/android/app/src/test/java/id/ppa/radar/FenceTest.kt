package id.ppa.radar

import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test

class FenceTest {
    @Test fun matchesServer() {
        val fixtures=JSONObject(javaClass.getResourceAsStream("/grid.json")!!.bufferedReader().use{it.readText()})
        val plan=fixtures.getJSONObject("plan")
        val scale=plan.getJSONObject("projection").getJSONArray("metresPerDegreeLatLon")
        val fence=Fence(plan)
        val cases=fixtures.getJSONArray("cases")
        assertEquals(421,cases.length())
        for(i in 0 until cases.length()){
            val row=cases.getJSONArray(i)
            val result=fence.check(row.getDouble(0)/scale.getDouble(0),
                row.getDouble(1)/scale.getDouble(1),row.getDouble(2))
            assertEquals("case $i",row.getBoolean(3),result.position!=null)
            result.position?.let{
                assertEquals(row.getDouble(2),it.getDouble("accuracy"),0.0)
                assertEquals(row.getDouble(0),it.getDouble("north"),1e-7)
                assertEquals(row.getDouble(1),it.getDouble("east"),1e-7)
            }
        }
        assertNull(fence.check(Double.NaN,0.0,3.0).position)
        assertNull(fence.check(0.0,0.0,0.0).position)
    }
}

package id.ppa.radar

import org.json.JSONArray
import org.json.JSONObject
import kotlin.math.*

private data class P(val x:Double,val y:Double) {
    operator fun minus(b:P)=P(x-b.x,y-b.y)
    operator fun plus(b:P)=P(x+b.x,y+b.y)
    operator fun times(k:Double)=P(x*k,y*k)
    fun dot(b:P)=x*b.x+y*b.y
    fun det(b:P)=x*b.y-y*b.x
    fun length()=hypot(x,y)
}
private fun JSONArray.point(i:Int=0)=P(getDouble(i),getDouble(i+1))
private fun JSONArray.rows()=List(length()){getJSONArray(it)}
private fun JSONArray.ring()=rows().map{it.point()}
private fun JSONObject.matrix()=getJSONArray("matrixXY1_to_NE_m").ring()
private fun List<P>.project(p:P)=this[0]*p.x+this[1]*p.y+this[2]
private fun List<P>.edges()=indices.map{this[it] to this[(it+1)%size]}
private fun P.closest(a:P,b:P):P {
    val d=b-a
    return a+d*(if(d.dot(d)==0.0) 0.0 else ((this-a).dot(d)/d.dot(d)).coerceIn(0.0,1.0))-this
}
private fun List<P>.relation(p:P,r:Double):Int {
    var inside=false
    for((a,b) in edges()){
        if(p.closest(a,b).length()<=r+1e-7) return 0
        if((a.y>p.y)!=(b.y>p.y) && p.x<a.x+(b.x-a.x)*(p.y-a.y)/(b.y-a.y)) inside=!inside
    }
    return if(inside) 1 else -1
}

data class Reading(val position:JSONObject?=null,val outside:Boolean=false)

// Same NE axes, triangle inverse, directional seam bound and dual privacy checks as wara.py.
class Fence(private val plan:JSONObject, private val includeMusala:Boolean=false) {
    private val projection=plan.getJSONObject("projection")
    private val origin=projection.getJSONArray("referenceLatLon").point()
    private val scale=projection.getJSONArray("metresPerDegreeLatLon").point()
    private val global=projection.matrix()
    private val boundary=plan.getJSONArray("fence").ring()
    private val zones=plan.getJSONArray("privateAreas").rows().map{it.ring()}
    private val anchors=plan.getJSONArray("anchors").rows()
    private val fits=plan.getJSONArray("fits").run {
        List(length()){getJSONObject(it).run{getJSONArray("triangle").ring() to matrix()}}
    }
    init {
        require(plan.getString("policy")=="wara-k6-musala" && plan.getString("scope")=="compound-v2"
            && plan.getString("calibration")=="K6" && plan.getString("seamBounds")=="directional-v9"
            && fits.size==6 && zones.isNotEmpty() && zones.all{it.size>=3} && boundary.size>=3
            && plan.getDouble("minScale")>0 && plan.getDouble("localMargin")==3.0 && anchors.isNotEmpty())
    }

    private fun local(p:P):P? {
        for((triangle,m) in fits){
            val (a,b,c)=triangle
            val u=b-a
            val v=c-a
            val s=(p-a).det(v)/u.det(v)
            val t=u.det(p-a)/u.det(v)
            if(minOf(s,t,1-s-t)>=-1e-9){
                val d=p-m[2]
                return P(d.det(m[1]),m[0].det(d))*(1/m[0].det(m[1]))
            }
        }
        return null
    }

    private fun seam(xy:P,p:P,r:Double):Boolean {
        val near=fits.filter{it.first.relation(p,r)>=0}
        return near.isNotEmpty() && boundary.relation(xy,0.0)==1 && boundary.edges().all{(a,b)->
            val d=xy.closest(a,b)
            near.all{(_,m)->
                val (i,j)=m[0]
                val (k,l)=m[1]
                val det=i*l-j*k
                det>0 && r*hypot(l*d.x-j*d.y,i*d.y-k*d.x)/det+1e-6<d.dot(d)
            }
        }
    }

    fun check(lat:Double,lon:Double,accuracy:Double):Reading {
        if(!lat.isFinite() || !lon.isFinite() || !accuracy.isFinite() || accuracy<=0) return Reading()
        val p=P((lat-origin.x)*scale.x,(lon-origin.y)*scale.y)
        val xy=local(p)
        val margin=if(xy!=null) 3.0 else max(plan.getDouble("margin"),anchors.maxOf {
            ceil(it.getDouble(2))-max(0.0,(global.project(it.point())-p).length()-16)/10
        })
        val r=hypot(accuracy,margin)
        val excluded=if(includeMusala && zones.size==1) emptyList() else zones
        fun safe(m:List<P>)=excluded.all{it.map(m::project).relation(p,r)==-1}
        val side=boundary.map(global::project).relation(p,r)
        if(side!=1) return Reading(outside=side<0)
        if(!safe(global)) return Reading()
        if(xy!=null){
            val m=fits.firstOrNull{it.first.relation(p,r)==1}?.second
            if(m!=null){
                if(boundary.map(m::project).relation(p,r)!=1 || !safe(m)) return Reading()
            } else {
                val disk=r/plan.getDouble("minScale")
                if(excluded.any{it.relation(xy,disk)!=-1}) return Reading()
                if(boundary.relation(xy,disk)!=1 && !seam(xy,p,r)) return Reading()
            }
        }
        return Reading(JSONObject().put("north",p.x).put("east",p.y).put("accuracy",accuracy))
    }
}

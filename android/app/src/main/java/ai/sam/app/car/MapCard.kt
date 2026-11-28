package ai.sam.app.car

import ai.sam.app.BuildConfig
import ai.sam.app.R
import ai.sam.app.core.SamState
import ai.sam.app.nav.DriveRoute
import ai.sam.app.nav.MapsLauncher
import ai.sam.app.nav.RouteApi
import ai.sam.app.nav.RouteGuide
import ai.sam.app.net.Navigate
import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.pm.PackageManager
import android.content.res.ColorStateList
import android.graphics.Color
import android.graphics.Outline
import android.graphics.drawable.GradientDrawable
import android.location.Location
import android.os.Bundle
import android.text.TextUtils
import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.ViewOutlineProvider
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import androidx.core.content.ContextCompat
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import com.google.android.gms.maps.CameraUpdateFactory
import com.google.android.gms.maps.GoogleMap
import com.google.android.gms.maps.GoogleMapOptions
import com.google.android.gms.maps.MapView
import com.google.android.gms.maps.MapsInitializer
import com.google.android.gms.maps.model.CameraPosition
import com.google.android.gms.maps.model.JointType
import com.google.android.gms.maps.model.LatLng
import com.google.android.gms.maps.model.LatLngBounds
import com.google.android.gms.maps.model.MapStyleOptions
import com.google.android.gms.maps.model.Marker
import com.google.android.gms.maps.model.MarkerOptions
import com.google.android.gms.maps.model.Polyline
import com.google.android.gms.maps.model.PolylineOptions
import com.google.android.gms.maps.model.RoundCap
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * The map on Sam's own screen, as in Android Auto: the car on the road, the route drawn in, the next turn on a green
 * sign at the top and the time to go at the foot. Sam routes it ("Hey Sam, Mysuru chalo") or a tapped place does;
 * Google's route comes through Sam's server, turn by turn, drawn on Google's own map (traffic, 3D buildings, night
 * streets after sunset). Google Maps itself is one tap away for its voice guidance.
 */
@SuppressLint("ViewConstructor")
class MapCard(
    context: Context,
    private val scope: CoroutineScope,
    private val onWhereTo: () -> Unit,
    private val showClock: Boolean,
) : FrameLayout(context) {
    private val d = resources.displayMetrics.density
    private val map: MapView
    private var mapRef: GoogleMap? = null
    private val drawn = mutableListOf<Polyline>()
    private var flag: Marker? = null
    private var styleNight: Boolean? = null
    private var guide: RouteGuide? = null
    private var routed: Navigate? = null
    private var fetch: Job? = null
    private var offTicks = 0
    private var lastFetchAt = 0L
    private var following = true

    private val turnCard: LinearLayout
    private val arrow = TurnArrow(context)
    private val turnDistance: TextView
    private val turnRoad: TextView
    private val etaBar: LinearLayout
    private val etaTime: TextView
    private val etaFacts: TextView
    private val whereTo: TextView
    private val recenter: ImageView
    private val clock: TextView?

    init {
        MapsInitializer.initialize(context, MapsInitializer.Renderer.LATEST) {}
        map = MapView(context, GoogleMapOptions().compassEnabled(false).mapToolbarEnabled(false)
            .camera(CameraPosition.fromLatLngZoom(LatLng(12.9716, 77.5946), 12.5f)))
        addView(map, LayoutParams(MATCH_PARENT, MATCH_PARENT))
        outlineProvider = object : ViewOutlineProvider() {
            override fun getOutline(v: View, o: Outline) { o.setRoundRect(0, 0, v.width, v.height, 26 * d) }
        }
        clipToOutline = true
        setBackgroundColor(0xFF1B2230.toInt())

        // the next turn: a green road sign, top left
        turnDistance = text("", 26f, Color.WHITE, SamType.headline(context))
        turnRoad = text("", 17f, Color.WHITE, SamType.title(context)).apply { maxLines = 2; ellipsize = TextUtils.TruncateAt.END }
        turnCard = LinearLayout(context).apply {
            gravity = Gravity.CENTER_VERTICAL
            background = GradientDrawable().apply { setColor(SIGN); cornerRadius = 20 * d }
            elevation = 8 * d
            setPadding(dp(14), dp(12), dp(18), dp(12))
            visibility = GONE
            addView(arrow, LinearLayout.LayoutParams(dp(56), dp(56)).apply { marginEnd = dp(12) })
            addView(LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                addView(turnDistance); addView(turnRoad)
            }, LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT))
        }
        addView(turnCard, LayoutParams(WRAP_CONTENT, WRAP_CONTENT, Gravity.TOP or Gravity.START).apply {
            topMargin = dp(12); marginStart = dp(12); marginEnd = dp(64)
        })

        // the time to go, at the foot: arrival, distance, and the drive's own buttons
        etaTime = text("", 22f, ETA_GREEN, SamType.headline(context))
        etaFacts = text("", 14f, 0xFFDDE3EA.toInt(), SamType.body(context)).apply { maxLines = 1; ellipsize = TextUtils.TruncateAt.END }
        etaBar = LinearLayout(context).apply {
            gravity = Gravity.CENTER_VERTICAL
            background = GradientDrawable().apply { setColor(PANEL); cornerRadius = 20 * d }
            elevation = 8 * d
            setPadding(dp(16), dp(8), dp(8), dp(8))
            visibility = GONE
            addView(LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                addView(etaTime); addView(etaFacts)
            }, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
            addView(round(R.drawable.ic_directions, "Open in Google Maps, for its voice guidance") {
                SamState.drive.value?.let { MapsLauncher.launch(context, it) }
            })
            addView(round(R.drawable.ic_close, "End the route") { SamState.drive.value = null }.apply {
                (layoutParams as LinearLayout.LayoutParams).marginStart = dp(8)
            })
        }
        addView(etaBar, LayoutParams(MATCH_PARENT, WRAP_CONTENT, Gravity.BOTTOM).apply {
            bottomMargin = dp(12); marginStart = dp(12); marginEnd = dp(12)
        })

        // with no drive: one pill to ask Sam where to
        whereTo = text("Where to?  Ask Sam", 16f, INK, SamType.label(context)).apply {
            gravity = Gravity.CENTER
            setPadding(dp(20), 0, dp(20), 0)
            background = GradientDrawable().apply { setColor(0xF2FFFFFF.toInt()); cornerRadius = 24 * d }
            elevation = 8 * d
            isClickable = true; isFocusable = true
            setOnClickListener { onWhereTo() }
        }
        addView(whereTo, LayoutParams(WRAP_CONTENT, dp(48), Gravity.BOTTOM or Gravity.START).apply {
            bottomMargin = dp(14); marginStart = dp(14)
        })

        recenter = round(R.drawable.ic_directions, "Follow the car again") { follow() }.apply { visibility = GONE }
        addView(recenter, LayoutParams(dp(48), dp(48), Gravity.END or Gravity.BOTTOM).apply {
            bottomMargin = dp(84); marginEnd = dp(14)
        })

        clock = if (showClock) text("", 15f, INK, SamType.label(context)).apply {
            background = GradientDrawable().apply { setColor(0xF2FFFFFF.toInt()); cornerRadius = 18 * d }
            setPadding(dp(12), dp(6), dp(12), dp(6)); elevation = 6 * d
        }.also { addView(it, LayoutParams(WRAP_CONTENT, WRAP_CONTENT, Gravity.TOP or Gravity.END).apply { topMargin = dp(12); marginEnd = dp(12) }) }
        else null

        map.getMapAsync { m ->
            mapRef = m
            m.uiSettings.apply {
                isMyLocationButtonEnabled = false; isMapToolbarEnabled = false; isZoomControlsEnabled = false
                isCompassEnabled = false
            }
            m.isTrafficEnabled = true
            m.isBuildingsEnabled = true
            // Google's logo stays in sight above the arrival bar, and the car sits a little low, as in Android Auto
            m.setPadding(0, dp(if (showClock) 56 else 12), 0, dp(84))
            m.setOnCameraMoveStartedListener { reason ->
                if (reason == GoogleMap.OnCameraMoveStartedListener.REASON_GESTURE) { following = false; panned = true; showRecenter(true) }
            }
            enableLocation()
            styleNight?.let { styleNight = null; setNight(it) }
            guide?.let { drawRoute(it.route) }
            follow()
        }
    }

    // ---- the day's light ---------------------------------------------------------------------------------------

    /** Night streets after sunset, like the rest of Sam's screen. */
    fun setNight(night: Boolean) {
        val m = mapRef ?: run { styleNight = night; return }
        if (night == styleNight) return
        styleNight = night
        m.setMapStyle(if (night) MapStyleOptions.loadRawResourceStyle(context, R.raw.map_night) else null)
    }

    @SuppressLint("MissingPermission")
    private fun enableLocation() {
        val m = mapRef ?: return
        if (ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_FINE_LOCATION) != PackageManager.PERMISSION_GRANTED) return
        m.isMyLocationEnabled = true                     // Google's blue dot
    }

    /** The camera rides with the car: tilted, close and turned the way it drives on a drive, flat and wider when
     *  there's none. */
    private fun follow() {
        following = true; showRecenter(false)
        here()?.let { ride(it, animate = false) }
    }

    private fun ride(loc: Location, animate: Boolean) {
        val m = mapRef ?: return
        val driving = guide != null
        val bearing = if (driving && loc.hasBearing() && loc.speed > 1.5f) loc.bearing else if (driving) m.cameraPosition.bearing else 0f
        val at = CameraPosition.Builder().target(LatLng(loc.latitude, loc.longitude))
            .zoom(if (driving) 17f else 15f).tilt(if (driving) 55f else 0f).bearing(bearing).build()
        if (animate) m.animateCamera(CameraUpdateFactory.newCameraPosition(at), 900, null)
        else m.moveCamera(CameraUpdateFactory.newCameraPosition(at))
    }

    private fun showRecenter(show: Boolean) { recenter.visibility = if (show) VISIBLE else GONE }

    private var panned = false     // they moved the map themselves during the overview: it stays where they put it

    private fun overview(r: DriveRoute) {
        val m = mapRef ?: return
        following = false; panned = false
        val b = LatLngBounds.Builder().apply { r.points.forEach { include(LatLng(it[0], it[1])) } }.build()
        m.animateCamera(CameraUpdateFactory.newLatLngBounds(b, dp(56)), 1200, null)
    }

    // ---- the drive ---------------------------------------------------------------------------------------------

    /** Sam (or a tapped place) set where to go, or the drive ended (null). */
    fun show(target: Navigate?) {
        if (target == routed) return
        routed = target
        fetch?.cancel()
        if (target == null) {
            guide = null
            drawRoute(null)
            turnCard.visibility = GONE; etaBar.visibility = GONE; whereTo.visibility = VISIBLE
            follow()
            return
        }
        whereTo.visibility = GONE
        etaBar.visibility = VISIBLE
        etaTime.text = "Routing…"; etaFacts.text = target.destination.label
        fetchRoute(target)
    }

    private fun fetchRoute(target: Navigate, again: Boolean = false) {
        fetch?.cancel()
        // turning the phone rebuilds this card: the route it had is still good, and each one is a Google call
        kept?.takeIf { !again && it.first == target && System.currentTimeMillis() - it.third < 10 * 60_000 }?.let {
            guide = RouteGuide(it.second); drawRoute(it.second); follow(); tick(); return
        }
        lastFetchAt = System.currentTimeMillis()
        fetch = scope.launch {
            val prefs = context.getSharedPreferences("sam", Context.MODE_PRIVATE)
            val api = RouteApi(prefs.getString("url", BuildConfig.DEFAULT_URL).orEmpty(), prefs.getString("token", "").orEmpty())
            var tries = 0
            while (true) {
                val here = here()
                if (here == null) {                                   // no fix yet: wait for the GPS
                    etaTime.text = "Finding you…"; delay(2_000); continue
                }
                val got = withContext(Dispatchers.IO) {
                    runCatching { api.drive(here.latitude, here.longitude, target.destination.lat to target.destination.lng,
                        target.waypoints.map { it.lat to it.lng }) }
                }
                got.onSuccess { r ->
                    if (routed != target) return@launch
                    guide = RouteGuide(r)
                    kept = Triple(target, r, System.currentTimeMillis())
                    offTicks = 0
                    drawRoute(r)
                    tick()
                    // the whole drive first, as Android Auto shows a new route, then down to the car: zoomed on the
                    // car alone, "Vrindavan chalo" looked as if the map hadn't gone anywhere (2026-11-09)
                    overview(r)
                    delay(OVERVIEW_MS)
                    if (routed == target && !panned) follow()
                    return@launch
                }
                tries++
                etaTime.text = "Can't route just now"
                etaFacts.text = target.destination.label
                if (tries >= 3) return@launch
                delay(5_000L * tries)
            }
        }
    }

    private fun drawRoute(r: DriveRoute?) {
        val m = mapRef ?: return
        drawn.forEach { it.remove() }; drawn.clear()
        flag?.remove(); flag = null
        if (r == null || r.points.size < 2) return
        val line = r.points.map { LatLng(it[0], it[1]) }
        // a darker casing under the blue line, as Google draws a route
        drawn += m.addPolyline(PolylineOptions().addAll(line).color(0xFF0D47A1.toInt()).width(13 * d)
            .startCap(RoundCap()).endCap(RoundCap()).jointType(JointType.ROUND).zIndex(1f))
        drawn += m.addPolyline(PolylineOptions().addAll(line).color(0xFF2F8CFF.toInt()).width(8 * d)
            .startCap(RoundCap()).endCap(RoundCap()).jointType(JointType.ROUND).zIndex(2f))
        flag = m.addMarker(MarkerOptions().position(line.last()).title(routed?.destination?.label))
        if (!following) {
            val b = LatLngBounds.Builder().apply { line.forEach { include(it) } }.build()
            m.animateCamera(CameraUpdateFactory.newLatLngBounds(b, dp(60)))
        }
    }

    @SuppressLint("MissingPermission")
    private fun here(): Location? = SamState.lastLocation ?: phoneFix()

    /** The phone's own last fix from any provider, while Sam (and his GPS updates) is off. */
    @SuppressLint("MissingPermission")
    private fun phoneFix(): Location? {
        if (ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_FINE_LOCATION) != PackageManager.PERMISSION_GRANTED) return null
        val lm = context.getSystemService(android.location.LocationManager::class.java) ?: return null
        return lm.getProviders(true).mapNotNull { runCatching { lm.getLastKnownLocation(it) }.getOrNull() }.maxByOrNull { it.time }
    }

    /** Once a second: where the car is on the route, the sign and the time to go; a new route when it strays. */
    fun tick() {
        clock?.text = SimpleDateFormat("HH:mm", Locale.getDefault()).format(Date())
        val loc = here() ?: return
        if (following) ride(loc, animate = true)
        val g = guide ?: return
        val target = routed ?: return
        val p = g.progress(loc.latitude, loc.longitude)
        turnCard.visibility = VISIBLE
        val (angle, kind) = if (p.next == null) 0f to "turn" else RouteGuide.turn(p.next.maneuver)
        arrow.angle = angle; arrow.kind = kind
        turnDistance.text = RouteGuide.distance(p.toNextM)
        turnRoad.text = p.next?.let { RouteGuide.road(it.instruction) }?.ifBlank { null } ?: target.destination.label
        val minutes = (p.leftS + 30) / 60
        etaTime.text = if (p.leftM < 40) "You've arrived" else CarText.duration(minutes.coerceAtLeast(1))
        val arrive = SimpleDateFormat("HH:mm", Locale.getDefault()).format(Date(System.currentTimeMillis() + p.leftS * 1000L))
        etaFacts.text = "${RouteGuide.distance(p.leftM).replace("Now", "0 m")}  ·  $arrive  ·  ${target.destination.label}"
        // strayed: a few seconds off the line, then a new route (at most every 30 s: each is a Google call)
        offTicks = if (p.offRouteM > RouteGuide.OFF_ROUTE_M) offTicks + 1 else 0
        if (offTicks >= 4 && System.currentTimeMillis() - lastFetchAt > 30_000) { offTicks = 0; fetchRoute(target, again = true) }
    }

    // ---- lifecycle, passed on to the map -------------------------------------------------------------------------

    fun onCreate(state: Bundle?) = map.onCreate(state)
    fun onStart() = map.onStart()
    fun onResume() = map.onResume()
    fun onPause() = map.onPause()
    fun onStop() = map.onStop()
    fun onSave(out: Bundle) = map.onSaveInstanceState(out)
    fun onLowMemory() = map.onLowMemory()
    fun onDestroy() = map.onDestroy()

    private fun round(icon: Int, description: String, onTap: () -> Unit) = ImageView(context).apply {
        setImageResource(icon)
        imageTintList = ColorStateList.valueOf(INK)
        background = GradientDrawable().apply { shape = GradientDrawable.OVAL; setColor(0xF2FFFFFF.toInt()) }
        setPadding(dp(12), dp(12), dp(12), dp(12))
        contentDescription = description
        isClickable = true; isFocusable = true
        setOnClickListener { onTap() }
        layoutParams = LinearLayout.LayoutParams(dp(48), dp(48))
    }

    private fun text(s: String, sp: Float, color: Int, face: android.graphics.Typeface) = TextView(context).apply {
        text = s; textSize = sp; setTextColor(color); typeface = face
    }

    private fun dp(v: Int) = (v * d).toInt()

    private companion object {
        var kept: Triple<Navigate, DriveRoute, Long>? = null
        const val OVERVIEW_MS = 4_000L
        val SIGN = 0xFF14794A.toInt()          // a road sign's green
        val PANEL = 0xF0161B22.toInt()
        val ETA_GREEN = 0xFF5FE08A.toInt()
        val INK = 0xFF15121A.toInt()
    }
}

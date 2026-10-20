package ai.sam.app.car

import ai.sam.app.TripStarter
import ai.sam.app.core.SamState
import ai.sam.app.core.SamStatus
import ai.sam.app.net.PlaceCard
import ai.sam.app.net.Places
import android.content.Intent
import android.net.Uri
import androidx.car.app.CarAppService
import androidx.car.app.CarContext
import androidx.car.app.CarToast
import androidx.car.app.Screen
import androidx.car.app.ScreenManager
import androidx.car.app.Session
import androidx.car.app.model.Action
import androidx.car.app.model.ActionStrip
import androidx.car.app.model.CarLocation
import androidx.car.app.model.ItemList
import androidx.car.app.model.Metadata
import androidx.car.app.model.Place
import androidx.car.app.model.PlaceListMapTemplate
import androidx.car.app.model.PlaceMarker
import androidx.car.app.model.Row
import androidx.car.app.model.Template
import androidx.car.app.validation.HostValidator
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.repeatOnLifecycle
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.drop
import kotlinx.coroutines.launch

/**
 * Sam on a car's own screen through Android Auto. The car shows Google's templates only: Sam's status and last
 * line, and the places he found as pins on the car's map. The phone still does the listening and speaking.
 */
class SamCarAppService : CarAppService() {
    // Demo builds run from Android Auto's "unknown sources"; before the Play Store this must list Google's hosts
    override fun createHostValidator(): HostValidator = HostValidator.ALLOW_ALL_HOSTS_VALIDATOR

    override fun onCreateSession(): Session = object : Session() {
        override fun onCreateScreen(intent: Intent): Screen {
            // the session, not a screen, watches for results: a screen under the places screen is stopped
            lifecycleScope.launch {
                repeatOnLifecycle(Lifecycle.State.STARTED) {
                    SamState.places.drop(1).collect { found ->
                        if (found != null && found.places.isNotEmpty()) {
                            val screens = carContext.getCarService(ScreenManager::class.java)
                            screens.popToRoot()
                            screens.push(PlacesScreen(carContext, found))
                        }
                    }
                }
            }
            return SamScreen(carContext)
        }
    }
}

/**
 * One row titled "Sam" whose text changes: Android Auto counts that as a refresh, not a new step. New search
 * results replace the places screen on top of it, so a long drive never runs out of steps.
 */
private class SamScreen(carContext: CarContext) : Screen(carContext) {
    init {
        lifecycleScope.launch { repeatOnLifecycle(Lifecycle.State.STARTED) { watchSam { invalidate() } } }
    }

    override fun onGetTemplate(): Template = PlaceListMapTemplate.Builder()
        .setTitle("Sam")
        .setHeaderAction(Action.APP_ICON)
        .setItemList(ItemList.Builder().addItem(samRow()).build())
        .setActionStrip(actions(carContext))
        .build()
}

private class PlacesScreen(carContext: CarContext, private val found: Places) : Screen(carContext) {
    init {
        lifecycleScope.launch { repeatOnLifecycle(Lifecycle.State.STARTED) { watchSam { invalidate() } } }
    }

    override fun onGetTemplate(): Template {
        val items = ItemList.Builder().addItem(samRow())
        found.places.take(5).forEachIndexed { i, p -> items.addItem(placeRow(carContext, p, i + 1)) }
        return PlaceListMapTemplate.Builder()
            .setTitle(CarText.placesTitle(found.title, found.places.size))
            .setHeaderAction(Action.BACK)
            .setItemList(items.build())
            .setActionStrip(actions(carContext))
            .build()
    }
}

private suspend fun watchSam(changed: () -> Unit) =
    combine(SamState.status, SamState.muted, SamState.running, SamState.said, SamState.connected) { _, _, _, _, _ -> }
        .collect { changed() }

private fun samRow(): Row {
    val running = SamState.running.value
    val status = CarText.status(if (running) SamState.status.value else SamStatus.OFF, SamState.muted.value,
        SamState.connected.value)
    val said = SamState.said.value
    return Row.Builder()
        .setTitle("Sam")
        .addText(status)
        .addText(if (!running) "Tap Start, or open Sam on your phone" else said.ifBlank { CarText.TRY.first() })
        .build()
}

private fun placeRow(carContext: CarContext, p: PlaceCard, n: Int): Row = Row.Builder()
    .setTitle(p.name)
    .addText(CarText.placeLine(p).ifBlank { " " })
    .setMetadata(Metadata.Builder().setPlace(
        Place.Builder(CarLocation.create(p.lat, p.lng)).setMarker(PlaceMarker.Builder().setLabel("$n").build()).build()
    ).build())
    .setOnClickListener {
        SamState.chosen.tryEmit(p.placeId)          // Sam starts the route, so he knows where they're going
        carContext.startCarApp(Intent(CarContext.ACTION_NAVIGATE,
            Uri.parse("geo:${p.lat},${p.lng}?q=${p.lat},${p.lng}(${Uri.encode(p.name)})")))
    }
    .build()

private fun actions(carContext: CarContext): ActionStrip {
    val running = SamState.running.value
    val talk = Action.Builder().setTitle(if (running) "Talk" else "Start").setOnClickListener {
        if (running) SamState.talk.set(true) else start(carContext)
    }.build()
    val strip = ActionStrip.Builder().addAction(talk)
    if (running) {
        strip.addAction(Action.Builder().setTitle(if (SamState.muted.value) "Unmute" else "Mute")
            .setOnClickListener { SamState.muted.value = !SamState.muted.value }.build())
    }
    return strip.build()
}

private fun start(carContext: CarContext) {
    val said = if (!TripStarter.ready(carContext)) "Set Sam up on your phone first" else try {
        TripStarter.start(carContext)
        "Starting Sam…"
    } catch (e: Exception) {   // Android may refuse to start the mic from the car screen: the phone can
        "Open Sam on your phone and tap Start"
    }
    CarToast.makeText(carContext, said, CarToast.LENGTH_LONG).show()
}

package ai.sam.app.safety

import ai.sam.app.R
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.view.View
import android.view.WindowManager
import android.widget.Button
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import androidx.lifecycle.lifecycleScope
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.launch

/** The SOS screen: a big countdown with Cancel, what was done, and Call 112. Shows over the lock screen. */
class SosActivity : AppCompatActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setShowWhenLocked(true)
        setTurnScreenOn(true)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        setContentView(R.layout.activity_sos)
        val count = findViewById<TextView>(R.id.sosCount)
        val status = findViewById<TextView>(R.id.sosStatus)
        val cancel = findViewById<Button>(R.id.sosCancel)
        val close = findViewById<Button>(R.id.sosClose)
        cancel.setOnClickListener { Sos.cancel() }
        close.setOnClickListener { finish() }
        // Android won't let an ordinary app place an emergency call itself: this opens the dialer on 112, one tap to call
        findViewById<Button>(R.id.call112).setOnClickListener {
            startActivity(Intent(Intent.ACTION_DIAL, Uri.parse("tel:112")))
        }
        lifecycleScope.launch {
            Sos.state.combine(Sos.report) { s, r -> s to r }.collect { (s, report) ->
                val counting = s is SosCountdown.State.Counting
                count.text = when (s) {
                    is SosCountdown.State.Counting -> s.secondsLeft.toString()
                    SosCountdown.State.Fired -> "Alert sent"
                    SosCountdown.State.Cancelled -> "Cancelled"
                    SosCountdown.State.Idle -> ""
                }
                status.text = if (counting) "Texting your location to your emergency contacts and calling the first one, unless you cancel."
                              else report.joinToString("\n\n")
                cancel.visibility = if (counting) View.VISIBLE else View.GONE
                close.visibility = if (counting) View.GONE else View.VISIBLE
            }
        }
    }
}

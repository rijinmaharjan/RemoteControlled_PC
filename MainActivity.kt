// ============================================================
// OmniControl — Android Controller
// File: app/src/main/java/com/omnicontrol/MainActivity.kt
// ============================================================
// Dependencies to add to your app/build.gradle:
//
//   implementation 'com.google.firebase:firebase-database-ktx:20.3.0'
//   implementation 'com.google.firebase:firebase-auth-ktx:22.3.0'
//   implementation 'com.github.bumptech.glide:glide:4.16.0'
//   implementation 'androidx.constraintlayout:constraintlayout:2.1.4'
//
// Also add to project-level build.gradle plugins (or settings.gradle):
//   id 'com.google.gms.google-services' version '4.4.0' apply false
//
// Place your google-services.json in app/
// ============================================================

package com.omnicontrol

import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.util.DisplayMetrics
import android.view.MotionEvent
import android.view.View
import android.widget.*
import androidx.appcompat.app.AppCompatActivity
import com.bumptech.glide.Glide
import com.bumptech.glide.load.engine.DiskCacheStrategy
import com.bumptech.glide.request.RequestOptions
import com.google.firebase.auth.FirebaseAuth
import com.google.firebase.database.*

class MainActivity : AppCompatActivity() {

    // ── Firebase ──────────────────────────────────────────
    private lateinit var database: DatabaseReference
    private lateinit var auth: FirebaseAuth
    private var userId: String = "test_user_001"  // Replace with auth.uid in production

    // ── UI Views ──────────────────────────────────────────
    private lateinit var trackpad: View
    private lateinit var screenMirror: ImageView
    private lateinit var btnLeftClick: Button
    private lateinit var btnRightClick: Button
    private lateinit var btnMiddleClick: Button
    private lateinit var keyboardInput: EditText
    private lateinit var btnSendText: Button
    private lateinit var btnMute: Button
    private lateinit var btnSleep: Button
    private lateinit var statusDot: View
    private lateinit var statusText: TextView
    private lateinit var cpuBar: ProgressBar
    private lateinit var ramBar: ProgressBar
    private lateinit var cpuLabel: TextView
    private lateinit var ramLabel: TextView

    // ── Trackpad state ────────────────────────────────────
    private var lastTouchX = 0f
    private var lastTouchY = 0f

    // PC screen resolution (synced from Firebase telemetry)
    private var pcWidth = 1920
    private var pcHeight = 1080

    // Phone screen dimensions
    private var phoneWidth = 0
    private var phoneHeight = 0

    // Current simulated mouse position on PC
    private var mouseX = 0
    private var mouseY = 0

    // Sensitivity multiplier (can be tuned by user)
    private var sensitivity = 2.5f

    // ── Screen refresh ────────────────────────────────────
    private val handler = Handler(Looper.getMainLooper())
    private var lastScreenUrl = ""
    private var screenListener: ValueEventListener? = null
    private var telemetryListener: ValueEventListener? = null

    // ─────────────────────────────────────────────────────
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)

        // Get phone screen size
        val metrics = DisplayMetrics()
        windowManager.defaultDisplay.getMetrics(metrics)
        phoneWidth = metrics.widthPixels
        phoneHeight = metrics.heightPixels

        bindViews()
        initFirebase()
        setupTrackpad()
        setupButtons()
        setupKeyboard()
        listenToTelemetry()
        listenToScreenUrl()
    }

    // ── View Binding ──────────────────────────────────────
    private fun bindViews() {
        trackpad       = findViewById(R.id.trackpad)
        screenMirror   = findViewById(R.id.screenMirror)
        btnLeftClick   = findViewById(R.id.btnLeftClick)
        btnRightClick  = findViewById(R.id.btnRightClick)
        btnMiddleClick = findViewById(R.id.btnDoubleClick)
        keyboardInput  = findViewById(R.id.keyboardInput)
        btnSendText    = findViewById(R.id.btnSendText)
        btnMute        = findViewById(R.id.btnMute)
        btnSleep       = findViewById(R.id.btnSleep)
        statusDot      = findViewById(R.id.statusDot)
        statusText     = findViewById(R.id.statusText)
        cpuBar         = findViewById(R.id.cpuBar)
        ramBar         = findViewById(R.id.ramBar)
        cpuLabel       = findViewById(R.id.cpuLabel)
        ramLabel       = findViewById(R.id.ramLabel)
    }

    // ── Firebase Init ────────────────────────────────────
    private fun initFirebase() {
        auth = FirebaseAuth.getInstance()
        database = FirebaseDatabase.getInstance().reference

        // For production: sign in anonymously first
        // auth.signInAnonymously().addOnSuccessListener { userId = it.user!!.uid }
    }

    // ── Commands reference ────────────────────────────────
    private fun commandsRef(): DatabaseReference =
        database.child("users/$userId/commands")

    // ─────────────────────────────────────────────────────
    // TRACKPAD
    // The trackpad converts delta finger movement into absolute PC coordinates.
    // ─────────────────────────────────────────────────────
    private fun setupTrackpad() {
        trackpad.setOnTouchListener { _, event ->
            when (event.action) {
                MotionEvent.ACTION_DOWN -> {
                    lastTouchX = event.x
                    lastTouchY = event.y
                    true
                }
                MotionEvent.ACTION_MOVE -> {
                    val dx = (event.x - lastTouchX) * sensitivity
                    val dy = (event.y - lastTouchY) * sensitivity

                    // Clamp to PC screen bounds
                    mouseX = (mouseX + dx).toInt().coerceIn(0, pcWidth - 1)
                    mouseY = (mouseY + dy).toInt().coerceIn(0, pcHeight - 1)

                    lastTouchX = event.x
                    lastTouchY = event.y

                    sendMousePosition(mouseX, mouseY)
                    true
                }
                MotionEvent.ACTION_UP -> {
                    true
                }
                else -> false
            }
        }
    }

    // ─────────────────────────────────────────────────────
    // Send mouse position to Firebase (throttled)
    // ─────────────────────────────────────────────────────
    private var lastMouseSentTime = 0L
    private val MOUSE_THROTTLE_MS = 50L  // ~20 updates/sec max

    private fun sendMousePosition(x: Int, y: Int) {
        val now = System.currentTimeMillis()
        if (now - lastMouseSentTime < MOUSE_THROTTLE_MS) return
        lastMouseSentTime = now

        commandsRef().updateChildren(
            mapOf("mouse_x" to x, "mouse_y" to y)
        )
    }

    // ─────────────────────────────────────────────────────
    // BUTTONS
    // ─────────────────────────────────────────────────────
    private fun setupButtons() {
        btnLeftClick.setOnClickListener {
            commandsRef().child("click").setValue("left")
            animateButton(it)
        }

        btnRightClick.setOnClickListener {
            commandsRef().child("click").setValue("right")
            animateButton(it)
        }

        btnMiddleClick.setOnClickListener {
            commandsRef().child("click").setValue("double")
            animateButton(it)
        }

        btnMute.setOnClickListener {
            commandsRef().child("system").setValue("mute")
            animateButton(it)
        }

        btnSleep.setOnClickListener {
            commandsRef().child("system").setValue("sleep")
        }
    }

    private fun animateButton(view: View) {
        view.animate()
            .scaleX(0.9f).scaleY(0.9f)
            .setDuration(80)
            .withEndAction {
                view.animate().scaleX(1f).scaleY(1f).setDuration(80).start()
            }.start()
    }

    // ─────────────────────────────────────────────────────
    // KEYBOARD
    // ─────────────────────────────────────────────────────
    private fun setupKeyboard() {
        btnSendText.setOnClickListener {
            val text = keyboardInput.text.toString()
            if (text.isNotEmpty()) {
                commandsRef().child("keyboard").setValue(text)
                keyboardInput.text.clear()
            }
        }

        // Also send on keyboard "Done" action
        keyboardInput.setOnEditorActionListener { _, _, _ ->
            btnSendText.performClick()
            true
        }
    }

    // ─────────────────────────────────────────────────────
    // LISTEN — Screen URL (Realtime DB → Glide → ImageView)
    // ─────────────────────────────────────────────────────
    private fun listenToScreenUrl() {
        val ref = database.child("users/$userId/telemetry/screen_url")

        screenListener = ref.addValueEventListener(object : ValueEventListener {
            override fun onDataChange(snapshot: DataSnapshot) {
                val url = snapshot.getValue(String::class.java) ?: return
                if (url == lastScreenUrl) return
                lastScreenUrl = url

                // Load the new screenshot into the ImageView
                Glide.with(this@MainActivity)
                    .load(url)
                    .apply(
                        RequestOptions()
                            .diskCacheStrategy(DiskCacheStrategy.NONE)  // Always fetch fresh
                            .skipMemoryCache(true)
                            .override(800, 450)  // Downscale for performance
                    )
                    .into(screenMirror)
            }

            override fun onCancelled(error: DatabaseError) {
                setOffline()
            }
        })
    }

    // ─────────────────────────────────────────────────────
    // LISTEN — Telemetry (CPU, RAM, online status)
    // ─────────────────────────────────────────────────────
    private fun listenToTelemetry() {
        val ref = database.child("users/$userId/telemetry")

        telemetryListener = ref.addValueEventListener(object : ValueEventListener {
            override fun onDataChange(snapshot: DataSnapshot) {
                val isOnline = snapshot.child("is_online").getValue(Boolean::class.java) ?: false
                val cpu = snapshot.child("cpu_usage").getValue(Double::class.java) ?: 0.0
                val ram = snapshot.child("ram_usage").getValue(Double::class.java) ?: 0.0

                runOnUiThread {
                    if (isOnline) setOnline() else setOffline()
                    cpuBar.progress = cpu.toInt()
                    ramBar.progress = ram.toInt()
                    cpuLabel.text = "CPU ${cpu.toInt()}%"
                    ramLabel.text = "RAM ${ram.toInt()}%"
                }
            }

            override fun onCancelled(error: DatabaseError) {
                runOnUiThread { setOffline() }
            }
        })
    }

    private fun setOnline() {
        statusDot.setBackgroundResource(R.drawable.dot_green)
        statusText.text = "Connected"
    }

    private fun setOffline() {
        statusDot.setBackgroundResource(R.drawable.dot_red)
        statusText.text = "Offline"
    }

    // ─────────────────────────────────────────────────────
    override fun onDestroy() {
        super.onDestroy()
        // Clean up Firebase listeners
        screenListener?.let {
            database.child("users/$userId/telemetry/screen_url").removeEventListener(it)
        }
        telemetryListener?.let {
            database.child("users/$userId/telemetry").removeEventListener(it)
        }
    }
}

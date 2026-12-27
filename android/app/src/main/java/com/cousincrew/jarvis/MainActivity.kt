package com.cousincrew.jarvis

import android.Manifest
import android.app.Activity
import android.app.NotificationManager
import android.app.SearchManager
import android.content.ComponentName
import android.media.session.MediaSessionManager
import android.media.session.PlaybackState
import android.provider.Settings
import android.provider.MediaStore
import android.content.pm.PackageManager
import android.location.Location
import android.location.LocationManager
import android.media.AudioManager
import android.view.KeyEvent
import java.time.Instant
import java.time.LocalDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import android.content.ActivityNotFoundException
import android.content.ClipboardManager
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.provider.AlarmClock
import android.speech.RecognizerIntent
import android.speech.tts.TextToSpeech
import android.webkit.JavascriptInterface
import android.webkit.WebView
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebViewClient
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import kotlin.concurrent.thread

class TileActivity : MainActivity() {
    override val tile = true
}

open class MainActivity : Activity() {
    open val tile = false
    private lateinit var web: WebView
    private var tts: TextToSpeech? = null
    private var speak = true
    private var picking: ValueCallback<Array<Uri>>? = null
    @Volatile private var request = 0  // Stop bumps this so late replies are dropped
    private val store by lazy { getSharedPreferences("jarvis", MODE_PRIVATE) }

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        tts = TextToSpeech(this) {}
        web = WebView(this)
        web.setBackgroundColor(0xFF07141C.toInt())
        web.settings.javaScriptEnabled = true
        web.webChromeClient = object : WebChromeClient() {
            override fun onShowFileChooser(view: WebView, callback: ValueCallback<Array<Uri>>, params: FileChooserParams): Boolean {
                picking?.onReceiveValue(null)
                picking = callback
                startActivityForResult(params.createIntent(), 5)
                return true
            }
        }
        web.addJavascriptInterface(Bridge(), "JarvisAndroid")
        web.webViewClient = object : WebViewClient() {
            override fun onPageFinished(view: WebView, url: String) {
                if (tile) js("document.body.classList.add('tile')")
                js("ui.ready()")
                status("Ready")
                val noKey = store.getString("key", "").isNullOrBlank()
                if (tile) {
                    if (noKey) chat("Jarvis", "Open the Jarvis app to finish setup.")
                    else if (state == null) listen()
                } else if (noKey) js("ui.setup()")  // the setup tutorial, only without a saved key
                else offerPermissions()
            }
        }
        setContentView(web)
        if (tile) window.setLayout(dp(420), dp(440))
        web.loadUrl("file:///android_asset/index.html")
    }

    private fun offerPermissions() {
        val wanted = arrayOf(Manifest.permission.ACCESS_COARSE_LOCATION, Manifest.permission.POST_NOTIFICATIONS)
        if (!store.getBoolean("explained", false) && !wanted.all { allowed(it) }) js("ui.permissions()")
    }

    /** Asks Gemini about the chosen model, which fails if the key is wrong. */
    private fun testKey(key: String) = thread {
        val problem = runCatching {
            val model = store.getString("model", MODEL)
            val http = URL("https://generativelanguage.googleapis.com/v1beta/models/$model").openConnection() as HttpURLConnection
            http.connectTimeout = 15000
            http.readTimeout = 15000
            http.setRequestProperty("x-goog-api-key", key)
            when (val code = http.responseCode) {
                200 -> ""
                400, 401, 403 -> "Gemini rejected that key. Copy the whole key and try again."
                404 -> "The model $model wasn't found. Check it in Settings."
                else -> "Gemini answered with error $code. Try again in a moment."
            }
        }.getOrDefault("I couldn't reach Gemini. Check your internet connection.")
        js("ui.tested(${JSONObject.quote(problem)})")
    }

    override fun onResume() {
        super.onResume()
        syncNow()
        if (::web.isInitialized) js("window.ui && ui.reload && ui.reload()")  // the tile may have added messages
    }

    private var syncProblem: String? = null

    private fun syncNow() = thread {
        val problem = Sync.run(store)
        if (problem != null && problem != syncProblem) chat("Jarvis", problem)
        syncProblem = problem
    }

    override fun onDestroy() {
        request++
        tts?.shutdown()
        web.destroy()
        super.onDestroy()
    }

    private fun dp(n: Int) = minOf((n * resources.displayMetrics.density).toInt(), resources.displayMetrics.widthPixels)
    private fun js(code: String) = runOnUiThread { if (!isDestroyed) web.evaluateJavascript(code, null) }
    private fun chat(who: String, text: String) = js("ui.chat(${JSONObject.quote(who)},${JSONObject.quote(text)})")
    private fun status(text: String) = js("ui.status(${JSONObject.quote(text)})")
    private fun history() = JSONArray(store.getString("history", "[]"))

    private fun listen() {
        tts?.stop()
        val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
            .putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
        try {
            status("Listening…")
            startActivityForResult(intent, 1)
        } catch (e: ActivityNotFoundException) {
            status("Ready")
            chat("Jarvis", "No speech recognizer found. Install or enable the Google app.")
        }
    }

    override fun onActivityResult(code: Int, result: Int, data: Intent?) {
        if (code == 5) {
            picking?.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(result, data))
            picking = null
            return
        }
        val heard = data?.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS)?.firstOrNull()
        if (result == RESULT_OK && heard != null) send(heard) else status("I didn't catch that")
    }

    private fun send(text: String) {
        chat("You", text)
        if (text.startsWith("remember ", ignoreCase = true)) {
            val facts = store.getString("memory", "") + text.substring(9).trim() + "\n"
            store.edit().putString("memory", facts).apply()
            syncNow()
            return reply(text, "I'll remember that.")
        }
        local(text)?.let { return reply(text, it) }
        status("Thinking…")
        val query = Regex("^(?:please )?(?:search(?: the web| online| google)?(?: for)?|google|look up)\\b[:,]?\\s*(.+)", RegexOption.IGNORE_CASE)
            .find(text.trim())?.groupValues?.get(1)
        if (query != null && !store.getString("pc", "").isNullOrBlank()) return pcSearch(++request, text, query)
        perform(++request, text, routine(text) ?: listOf(text))
    }

    /** Commands the PC app also answers without a model, or null. */
    private fun local(said: String): String? {
        val plain = said.lowercase().trim(' ', '.', '!', '?')
        val facts = store.getString("memory", "")!!.lines().filter { it.isNotBlank() }
        if (plain in listOf("help", "what can you do")) return "I can set timers and reminders, open apps and websites, " +
            "control volume and playback, play Spotify, tell you the weather and your battery level, take notes, " +
            "remember facts, run your routines, and search the web when you ask. With a PC set up, I can also control it."
        if (plain in listOf("what do you remember", "what do you remember about me", "show memory", "review memory"))
            return if (facts.isEmpty()) "I don't have any saved facts."
            else facts.mapIndexed { i, fact -> "Memory item ${i + 1}: $fact" }.joinToString("\n")
        val number = Regex("(?:forget|delete|remove) (?:saved )?(?:memory|fact)(?: item)? (\\d+)").matchEntire(plain)
            ?.groupValues?.get(1)?.toIntOrNull() ?: return null
        if (number !in 1..facts.size) return "There's no memory item $number."
        store.edit().putString("memory", facts.filterIndexed { i, _ -> i != number - 1 }.joinToString("") { "$it\n" }).apply()
        syncNow()
        return "Forgot: ${facts[number - 1]}"
    }

    private fun addNote(text: String): String {
        store.edit().putString("notes", store.getString("notes", "") + text.replace('\n', ' ').trim() + "\n").apply()
        return "Note saved."
    }

    private fun readNotes() = store.getString("notes", "")!!.lines().filter { it.isNotBlank() }
        .takeLast(10).joinToString("\n").ifEmpty { "There are no notes yet." }

    private fun openWebsite(address: String): String {
        val url = Uri.parse(if ("://" in address) address else "https://$address")
        if (url.scheme !in listOf("http", "https") || url.host.isNullOrBlank()) return "That isn't a web address."
        return try {
            startActivity(Intent(Intent.ACTION_VIEW, url))
            "Opened ${url.host}."
        } catch (e: ActivityNotFoundException) {
            "No browser was found."
        }
    }

    private fun battery(): String {
        val level = getSystemService(android.os.BatteryManager::class.java)
            .getIntProperty(android.os.BatteryManager.BATTERY_PROPERTY_CAPACITY)
        return "Your phone's battery is at $level percent."
    }

    /** The same model list the PC's Settings offers. Empty if it can't be fetched. */
    private fun models(): JSONArray = runCatching {
        val key = store.getString("key", "")!!
        check(key.isNotBlank())
        val http = URL("https://generativelanguage.googleapis.com/v1beta/openai/models").openConnection() as HttpURLConnection
        http.connectTimeout = 3000
        http.readTimeout = 5000
        http.setRequestProperty("Authorization", "Bearer $key")
        val data = JSONObject(http.inputStream.bufferedReader().readText()).getJSONArray("data")
        val skip = listOf("embedding", "image", "tts", "audio", "live", "robotics")
        JSONArray((0 until data.length()).map { data.getJSONObject(it).getString("id").removePrefix("models/") }
            .filter { name -> name.startsWith("gemini") && skip.none { it in name } }.sortedDescending())
    }.getOrDefault(JSONArray())

    /** The steps of a saved routine ("name: step; step"), or null. App launches go last. */
    private fun routine(said: String): List<String>? {
        val wanted = said.lowercase().trim(' ', '.', '!', '?').removePrefix("run ").removePrefix("start ")
        val line = store.getString("routines", "")!!.lines()
            .firstOrNull { ':' in it && it.substringBefore(':').trim().lowercase() == wanted } ?: return null
        return line.substringAfter(':').split(';').map { it.trim() }.filter { it.isNotEmpty() }
            .sortedBy { it.startsWith("open ", true) || it.startsWith("play ", true) }  // Android may block actions once another app is in front
            .ifEmpty { null }
    }

    /** Runs one step at a time, then replies once with all the results. */
    private fun perform(id: Int, said: String, steps: List<String>, done: List<String> = emptyList(), links: List<String> = emptyList()) {
        val past = history()
        thread {
            Sync.run(store, false)  // pick up other devices' facts and rules first
            val answer = runCatching { ask(id, past, steps.first()) }
            runOnUiThread {
                if (id != request) return@runOnUiThread
                answer.mapCatching { act(it) to it.optString("sources") }.onSuccess { (result, sources) ->
                    val results = done + result
                    val found = if (sources.isEmpty()) links else links + sources
                    if (steps.size > 1) perform(id, said, steps.drop(1), results, found) else {
                        reply(said, results.joinToString(" "))
                        if (found.isNotEmpty()) chat("Sources", found.joinToString("\n"))
                    }
                }.onFailure {
                    status("Ready")
                    chat("Jarvis", (done + "That failed: ${it.message}").joinToString(" "))
                }
            }
        }
    }

    private fun reply(said: String, answer: String) {
        val all = history().put(JSONObject().put("role", "user").put("content", said))
            .put(JSONObject().put("role", "assistant").put("content", answer))
        while (all.length() > 20) all.remove(0)
        store.edit().putString("history", all.toString()).apply()
        chat("Jarvis", answer)
        status("Ready")
        if (speak) tts?.speak(answer, TextToSpeech.QUEUE_FLUSH, null, "reply")
    }

    private fun act(message: JSONObject): String {
        val calls = message.optJSONArray("tool_calls")
        if (calls == null || calls.length() == 0) return message.getString("content").trim()
        return (0 until calls.length()).joinToString(" ") {
            val function = calls.getJSONObject(it).getJSONObject("function")
            val args = JSONObject(function.getString("arguments"))
            when (function.getString("name")) {
                "set_timer" -> setTimer(args.getInt("seconds"))
                "open_app" -> openApp(args.getString("name"))
                "set_reminder" -> remind(args.getString("time"), args.getString("text"))
                "media" -> media(args.getString("action"))
                "set_volume" -> setVolume(args.getInt("percent"))
                "list_reminders" -> listReminders()
                "cancel_reminder" -> cancelReminders(args.getString("query"))
                "play_spotify" -> playSpotify(args.getString("query"))
                "add_note" -> addNote(args.getString("text"))
                "read_notes" -> readNotes()
                "open_website" -> openWebsite(args.getString("url"))
                "battery" -> battery()
                "pc_command" -> "Ask for PC actions on their own."
                else -> "I can't do that yet."
            }
        }
    }

    private fun describe(reminder: Pair<Long, String>) = reminder.second + " on " +
        Instant.ofEpochMilli(reminder.first).atZone(ZoneId.systemDefault()).format(DateTimeFormatter.ofPattern("EEEE 'at' h:mm a"))

    private fun listReminders(): String {
        val all = Reminders.list(this)
        return if (all.isEmpty()) "You have no reminders." else "Your reminders: " + all.joinToString("; ") { describe(it) } + "."
    }

    private fun cancelReminders(query: String): String {
        val matches = Reminders.list(this).filter { query.equals("all", true) || it.second.contains(query, true) }
        if (query.isBlank() || matches.isEmpty()) return "I couldn't find that reminder. " + listReminders()
        matches.forEach { Reminders.cancel(this, it) }
        return "Cancelled: " + matches.joinToString("; ") { describe(it) } + "."
    }

    private fun playSpotify(query: String): String {
        val listener = ComponentName(this, MediaAccess::class.java)
        if (!getSystemService(NotificationManager::class.java).isNotificationListenerAccessGranted(listener)) {
            startActivity(Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS))
            return "To play without opening Spotify, I need notification access. It lets me use media controls. " +
                "Turn on Jarvis, then ask again."
        }
        val spotify = getSystemService(MediaSessionManager::class.java).getActiveSessions(listener)
            .firstOrNull { it.packageName == "com.spotify.music" }
        val actions = spotify?.playbackState?.actions ?: 0L
        if (spotify != null && actions and PlaybackState.ACTION_PLAY_FROM_SEARCH != 0L) {
            spotify.transportControls.playFromSearch(query, null)
            return "Playing $query on Spotify."
        }
        return openSpotify(query)
    }

    /** Used when Spotify isn't running, or won't take a search in the background. */
    private fun openSpotify(query: String): String = try {
        startActivity(Intent(MediaStore.INTENT_ACTION_MEDIA_PLAY_FROM_SEARCH)
            .setPackage("com.spotify.music")
            .putExtra(MediaStore.EXTRA_MEDIA_FOCUS, "vnd.android.cursor.item/*")
            .putExtra(SearchManager.QUERY, query))
        "I had to open Spotify to play $query."
    } catch (e: ActivityNotFoundException) {
        "I couldn't find Spotify on this device."
    }

    private fun setTimer(seconds: Int): String {
        if (seconds !in 1..86400) return "Timers can be from 1 second to 24 hours."
        startActivity(Intent(AlarmClock.ACTION_SET_TIMER)
            .putExtra(AlarmClock.EXTRA_LENGTH, seconds)
            .putExtra(AlarmClock.EXTRA_MESSAGE, "Jarvis")
            .putExtra(AlarmClock.EXTRA_SKIP_UI, true))
        val parts = listOf(seconds / 3600 to "hour", seconds % 3600 / 60 to "minute", seconds % 60 to "second")
        return "Timer set for " + parts.filter { it.first > 0 }
            .joinToString(" ") { "${it.first} ${it.second}${if (it.first == 1) "" else "s"}" } + "."
    }

    private fun openApp(wanted: String): String {
        val launcher = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER)
        val apps = packageManager.queryIntentActivities(launcher, 0)
            .map { it.loadLabel(packageManager).toString() to it.activityInfo.packageName }
        val match = apps.firstOrNull { it.first.equals(wanted, true) }
            ?: apps.firstOrNull { it.first.startsWith(wanted, true) }
            ?: apps.firstOrNull { it.first.contains(wanted, true) }
            ?: return "I couldn't find an app called $wanted."
        val open = packageManager.getLaunchIntentForPackage(match.second) ?: return "I couldn't open ${match.first}."
        startActivity(open)
        return "Opening ${match.first}."
    }

    private fun allowed(permission: String) = checkSelfPermission(permission) == PackageManager.PERMISSION_GRANTED

    private fun remind(time: String, text: String): String {
        val due = LocalDateTime.parse(time).atZone(ZoneId.systemDefault())
        if (due.toInstant().toEpochMilli() <= System.currentTimeMillis()) return "That time has already passed."
        Reminders.add(this, due.toInstant().toEpochMilli(), text)
        val said = "I'll remind you ${due.format(DateTimeFormatter.ofPattern("EEEE 'at' h:mm a"))}: $text."
        if (allowed(Manifest.permission.POST_NOTIFICATIONS)) return said
        requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), 2)
        return "$said Allow notifications so you see it."
    }

    private fun media(action: String): String {
        val audio = getSystemService(AudioManager::class.java)
        fun volume(direction: Int) = audio.adjustStreamVolume(AudioManager.STREAM_MUSIC, direction, AudioManager.FLAG_SHOW_UI)
        fun key(code: Int) {
            audio.dispatchMediaKeyEvent(KeyEvent(KeyEvent.ACTION_DOWN, code))
            audio.dispatchMediaKeyEvent(KeyEvent(KeyEvent.ACTION_UP, code))
        }
        when (action) {
            "volume_up" -> repeat(2) { volume(AudioManager.ADJUST_RAISE) }
            "volume_down" -> repeat(2) { volume(AudioManager.ADJUST_LOWER) }
            "mute" -> volume(AudioManager.ADJUST_MUTE)
            "unmute" -> volume(AudioManager.ADJUST_UNMUTE)
            "play" -> key(KeyEvent.KEYCODE_MEDIA_PLAY)
            "pause" -> key(KeyEvent.KEYCODE_MEDIA_PAUSE)
            "next" -> key(KeyEvent.KEYCODE_MEDIA_NEXT)
            "previous" -> key(KeyEvent.KEYCODE_MEDIA_PREVIOUS)
            else -> return "I can't do that yet."
        }
        return "Done."
    }

    private fun setVolume(percent: Int): String {
        val audio = getSystemService(AudioManager::class.java)
        val level = percent.coerceIn(0, 100)
        audio.setStreamVolume(AudioManager.STREAM_MUSIC, audio.getStreamMaxVolume(AudioManager.STREAM_MUSIC) * level / 100, AudioManager.FLAG_SHOW_UI)
        return "Volume set to $level percent."
    }

    private fun say(text: String) = JSONObject().put("content", text)

    /** The user's own personality from Settings, or the Jarvis one when blank. */
    private fun persona() = "Your name is Jarvis, a voice assistant. " +
        store.getString("personality", "")!!.ifBlank { PERSONALITY }

    /** Called off the UI thread. Uses the device location unless a place was named. */
    private fun weather(place: String): JSONObject {
        var name = "Where you are"
        val latitude: Double
        val longitude: Double
        if (place.isBlank()) {
            if (!allowed(Manifest.permission.ACCESS_COARSE_LOCATION)) {
                runOnUiThread { requestPermissions(arrayOf(Manifest.permission.ACCESS_COARSE_LOCATION), 3) }
                return say("Allow location access, then ask me about the weather again.")
            }
            val here = location() ?: return say("I couldn't get your location. Check that Location is turned on.")
            latitude = here.latitude
            longitude = here.longitude
        } else {
            val found = getJson("https://geocoding-api.open-meteo.com/v1/search?count=1&name=" + Uri.encode(place.substringBefore(',')))
                .optJSONArray("results")?.getJSONObject(0) ?: return say("I couldn't find a place called $place.")
            name = found.getString("name")
            latitude = found.getDouble("latitude")
            longitude = found.getDouble("longitude")
        }
        val data = getJson("https://api.open-meteo.com/v1/forecast?latitude=$latitude&longitude=$longitude" +
            "&current=temperature_2m,weather_code&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max" +
            "&temperature_unit=fahrenheit&timezone=auto&forecast_days=1")
        val now = data.getJSONObject("current")
        val day = data.getJSONObject("daily")
        fun first(key: String) = day.getJSONArray(key).optInt(0)
        val sky = when (now.getInt("weather_code")) {
            0 -> "clear"; 1, 2 -> "partly cloudy"; 3 -> "cloudy"; 45, 48 -> "foggy"
            in 51..67, in 80..82 -> "rainy"; in 71..77, 85, 86 -> "snowy"; else -> "stormy"
        }
        return say("$name: ${now.getDouble("temperature_2m").toInt()} degrees and $sky. High ${first("temperature_2m_max")}, " +
            "low ${first("temperature_2m_min")}, ${first("precipitation_probability_max")} percent chance of precipitation.")
    }

    private fun getJson(address: String): JSONObject {
        val http = URL(address).openConnection() as HttpURLConnection
        http.connectTimeout = 15000
        http.readTimeout = 15000
        check(http.responseCode == 200) { "weather error ${http.responseCode}." }
        return JSONObject(http.inputStream.bufferedReader().readText())
    }

    private fun location(): Location? {
        val manager = getSystemService(LocationManager::class.java)
        if (!manager.isLocationEnabled) return null
        val latch = CountDownLatch(1)
        var found: Location? = null
        try {
            manager.getCurrentLocation(LocationManager.FUSED_PROVIDER, null, mainExecutor) { found = it; latch.countDown() }
            latch.await(10, TimeUnit.SECONDS)
            return found ?: manager.getLastKnownLocation(LocationManager.FUSED_PROVIDER)
        } catch (e: SecurityException) {
            return null
        }
    }

    private fun ask(id: Int, past: JSONArray, text: String): JSONObject {
        val system = persona() + " Keep replies short, since they are read aloud. Answer in plain text. " +
            "Your only device actions are the tools you are given. Answer general questions yourself from what you know. " +
            "Never claim an action without calling its tool. A 'remind me' request always uses set_reminder, never set_timer. Local time now: ${LocalDateTime.now()}.\nRemembered facts:\n" + store.getString("memory", "") +
            "\nThe user's rules. Follow them, including when choosing tool arguments:\n" + store.getString("rules", "") +
            "\nNever open an app when asked to close or quit one. You can't close apps on the phone, so say so." +
            (if (store.getString("pc", "")!!.isBlank()) "" else
                "\nDevices: you are on the phone, and pc_command controls the user's PC. A device named in the request wins. " +
                "A follow-up that names none, such as 'now 58', 'louder' or 'pause it', stays on the device of the previous action. " +
                "A new request with no earlier action to follow is for the phone.")
        val messages = JSONArray().put(JSONObject().put("role", "system").put("content", system))
        for (i in 0 until past.length()) messages.put(past.get(i))
        messages.put(JSONObject().put("role", "user").put("content", text))
        val http = URL("https://generativelanguage.googleapis.com/v1beta/openai/chat/completions").openConnection() as HttpURLConnection
        http.connectTimeout = 15000
        http.readTimeout = 60000
        http.doOutput = true
        http.setRequestProperty("Authorization", "Bearer " + store.getString("key", ""))
        http.setRequestProperty("Content-Type", "application/json")
        val body = JSONObject().put("stream", true).put("model", store.getString("model", MODEL)).put("messages", messages).put("tools", toolsFor(text))
        http.outputStream.use { it.write(body.toString().toByteArray()) }
        check(http.responseCode == 200) {
            val detail = http.errorStream?.bufferedReader()?.readText().orEmpty()
            val reason = Regex("\"message\"\\s*:\\s*\"([^\"]+)").find(detail)?.groupValues?.get(1)
            "error ${http.responseCode}. ${reason ?: "Check your key and model name."}"
        }
        // With a PC set up, Gemini's text is only the fallback, so it isn't shown live.
        val message = readStream(id, http, store.getString("pc", "")!!.isBlank())
        // Searching is network work, so it happens here, off the UI thread.
        val calls = message.optJSONArray("tool_calls")
        if (calls == null || calls.length() == 0) return fromPc(id, messages, message)
        // PC commands are network work too.
        val functions = (0 until calls.length()).map { calls.getJSONObject(it).getJSONObject("function") }
        if (functions.all { it.getString("name") == "pc_command" })
            return say(functions.joinToString(" ") { pcCommand(JSONObject(it.getString("arguments"))) })
        for (i in 0 until calls.length()) {
            val function = calls.getJSONObject(i).getJSONObject("function")
            if (function.getString("name") == "get_weather")
                return weather(JSONObject(function.getString("arguments")).optString("place"))
            if (function.getString("name") == "web_search")
                return search(JSONObject(function.getString("arguments")).getString("query"))
        }
        return message
    }

    private fun partial(id: Int, text: String) = runOnUiThread {
        if (id == request && !isDestroyed) web.evaluateJavascript("ui.partial(${JSONObject.quote(text)})", null)
    }

    /** Rebuilds one message from Gemini's streamed pieces. */
    private fun readStream(id: Int, http: HttpURLConnection, show: Boolean): JSONObject {
        val content = StringBuilder()
        val calls = mutableListOf<Pair<StringBuilder, StringBuilder>>()  // name, arguments
        http.inputStream.bufferedReader().forEachLine { line ->
            if (!line.startsWith("data: {")) return@forEachLine
            val delta = JSONObject(line.substring(6)).optJSONArray("choices")?.optJSONObject(0)?.optJSONObject("delta")
                ?: return@forEachLine
            if (!delta.isNull("content")) {
                content.append(delta.getString("content"))
                if (show) partial(id, content.toString())
            }
            val pieces = delta.optJSONArray("tool_calls") ?: return@forEachLine
            for (i in 0 until pieces.length()) {
                val piece = pieces.getJSONObject(i)
                val function = piece.optJSONObject("function") ?: continue
                if (function.has("name") || calls.isEmpty()) calls.add(StringBuilder() to StringBuilder())
                calls.last().first.append(function.optString("name"))
                calls.last().second.append(function.optString("arguments"))
            }
        }
        val message = JSONObject().put("content", content.toString())
        if (calls.isNotEmpty()) message.put("tool_calls", JSONArray(calls.map {
            JSONObject().put("function", JSONObject().put("name", it.first.toString()).put("arguments", it.second.toString()))
        }))
        return message
    }

    /** Attachments go straight to Gemini with no tools, so a file can't make Jarvis act. */
    private fun sendFile(asked: String, file: JSONObject) {
        val text = asked.ifBlank { "Summarize this file." }
        chat("You", "$text [${file.getString("name")}]")
        status("Reading…")
        val id = ++request
        val type = file.getString("type").let { if (it.startsWith("image/") || it == "application/pdf") it else "text/plain" }
        thread {
            val answer = runCatching {
                val model = store.getString("model", MODEL)
                val http = URL("https://generativelanguage.googleapis.com/v1beta/models/$model:streamGenerateContent?alt=sse").openConnection() as HttpURLConnection
                http.connectTimeout = 15000
                http.readTimeout = 90000
                http.doOutput = true
                http.setRequestProperty("x-goog-api-key", store.getString("key", ""))
                http.setRequestProperty("Content-Type", "application/json")
                val parts = JSONArray().put(JSONObject().put("text", text))
                    .put(JSONObject().put("inline_data", JSONObject().put("mime_type", type).put("data", file.getString("data"))))
                val body = JSONObject().put("contents", JSONArray().put(JSONObject().put("role", "user").put("parts", parts)))
                    .put("system_instruction", JSONObject().put("parts", JSONArray().put(JSONObject().put("text", persona()))))
                http.outputStream.use { it.write(body.toString().toByteArray()) }
                check(http.responseCode == 200) { "error ${http.responseCode}. Gemini couldn't read that file." }
                val all = StringBuilder()
                http.inputStream.bufferedReader().forEachLine { line ->
                    if (line.startsWith("data: {")) {
                        val got = JSONObject(line.substring(6)).optJSONArray("candidates")?.optJSONObject(0)
                            ?.optJSONObject("content")?.optJSONArray("parts") ?: JSONArray()
                        for (i in 0 until got.length()) all.append(got.getJSONObject(i).optString("text"))
                        partial(id, all.toString())
                    }
                }
                all.toString().trim().ifEmpty { "Gemini didn't return an answer for that file." }
            }
            runOnUiThread {
                if (id != request) return@runOnUiThread
                answer.onSuccess { reply("$text [${file.getString("name")}]", it) }.onFailure {
                    status("Ready")
                    chat("Jarvis", "That failed: ${it.message}")
                }
            }
        }
    }

    /** Sends one command to Jarvis on the PC. Call off the UI thread. */
    private fun pcCommand(args: JSONObject): String {
        val host = store.getString("pc", "")!!.trim().removePrefix("http://").trimEnd('/')
        if (host.isEmpty()) return "Add your PC address in Settings first."
        if (args.optString("action") in listOf("open_link", "copy_text") && args.optString("value").isBlank()) {
            val copied = getSystemService(ClipboardManager::class.java).primaryClip?.getItemAt(0)?.text?.toString()
            if (copied.isNullOrBlank()) return "Your phone's clipboard is empty. Copy it first."
            args.put("value", copied.trim())
        }
        return try {
            val address = if (':' in host) host else "$host:8765"
            val http = URL("http://$address/command").openConnection() as HttpURLConnection
            http.connectTimeout = 3000
            http.readTimeout = 20000
            http.doOutput = true
            http.setRequestProperty("X-Jarvis-Password", store.getString("pcPassword", ""))
            http.setRequestProperty("Content-Type", "application/json")
            http.outputStream.use { it.write(args.toString().toByteArray()) }
            when (http.responseCode) {
                200 -> "On your PC: " + JSONObject(http.inputStream.bufferedReader().readText()).getString("said")
                401 -> "The PC password is wrong."
                400 -> "Update and restart Jarvis on your PC."
                else -> "Your PC couldn't do that."
            }
        } catch (e: Exception) {
            "I couldn't reach your PC."
        }
    }

    /** Web search is only offered when asked for, so ordinary questions reach the PC. PC control needs a PC address. */
    private fun toolsFor(text: String): JSONArray {
        val all = JSONArray(TOOLS)
        fun said(words: String) = Regex("\\b($words)\\b", RegexOption.IGNORE_CASE).containsMatchIn(text)
        val search = said("search|google|look up|online")
        val pc = store.getString("pc", "")!!.isNotBlank()  // always, so follow-ups like "now 58" can reach it
        val kept = JSONArray()
        for (i in 0 until all.length()) all.getJSONObject(i).let {
            val name = it.getJSONObject("function").getString("name")
            if ((name != "web_search" || search) && (name != "pc_command" || pc)) kept.put(it)
        }
        return kept
    }

    /** Plain questions go to the PC. Gemini's own answer is the fallback. */
    /** The PC searches and sums up the results. Falls back to the usual route if it can't. */
    private fun pcSearch(id: Int, said: String, query: String) {
        status("Searching…")
        thread {
            val result = runCatching { askPc(id, JSONObject().put("search", query)) }
            runOnUiThread {
                if (id != request) return@runOnUiThread
                result.onSuccess {
                    reply(said, it.getString("content"))
                    if (it.optString("sources").isNotEmpty()) chat("Sources", it.getString("sources"))
                }.onFailure {
                    chat("Jarvis", "I couldn't search through your PC.")
                    perform(id, said, listOf(said))
                }
            }
        }
    }

    private fun fromPc(id: Int, messages: JSONArray, gemini: JSONObject): JSONObject {
        val host = store.getString("pc", "")!!.trim().removePrefix("http://").trimEnd('/')
        if (host.isEmpty()) return gemini
        return try {
            askPc(id, JSONObject().put("messages", messages))
        } catch (e: Exception) {
            val why = if (e.message == "wrong password") "The PC password is wrong" else "I couldn't get an answer from your PC"
            say("$why, so this is Gemini. " + gemini.optString("content").trim())
        }
    }

    private fun askPc(id: Int, request: JSONObject): JSONObject {
        val host = store.getString("pc", "")!!.trim().removePrefix("http://").trimEnd('/')
        val address = if (':' in host) host else "$host:8765"
        val http = URL("http://$address/ask").openConnection() as HttpURLConnection
        http.connectTimeout = 3000
        http.readTimeout = 120000
        http.doOutput = true
        http.setRequestProperty("X-Jarvis-Password", store.getString("pcPassword", ""))
        http.setRequestProperty("Content-Type", "application/json")
        http.outputStream.use { it.write(request.put("persona", persona() + "\nRemembered facts:\n" + store.getString("memory", "") +
            "\nThe user's rules:\n" + store.getString("rules", "")).toString().toByteArray()) }
        check(http.responseCode == 200) { if (http.responseCode == 401) "wrong password" else "PC error" }
        val answer = StringBuilder()
        var sources = ""
        var done = false
        http.inputStream.bufferedReader().forEachLine {
            val part = JSONObject(it)
            answer.append(part.optString("delta"))
            done = done || part.optBoolean("done")
            sources = part.optString("sources", sources)
            partial(id, answer.toString())
        }
        check(done && answer.isNotBlank()) { "PC error" }
        return say(answer.toString().trim()).put("sources", sources)
    }

    /** Gemini with Google Search grounding, using the same key. */
    private fun search(query: String): JSONObject {
        val model = store.getString("model", MODEL)
        val http = URL("https://generativelanguage.googleapis.com/v1beta/models/$model:generateContent").openConnection() as HttpURLConnection
        http.connectTimeout = 15000
        http.readTimeout = 60000
        http.doOutput = true
        http.setRequestProperty("x-goog-api-key", store.getString("key", ""))
        http.setRequestProperty("Content-Type", "application/json")
        val part = JSONObject().put("text", "Answer briefly in plain text, using a web search: $query")
        val body = JSONObject()
            .put("contents", JSONArray().put(JSONObject().put("role", "user").put("parts", JSONArray().put(part))))
            .put("tools", JSONArray().put(JSONObject().put("google_search", JSONObject())))
        http.outputStream.use { it.write(body.toString().toByteArray()) }
        if (http.responseCode == 429) {  // over the limit, or search isn't on this plan
            startActivity(Intent(Intent.ACTION_VIEW, Uri.parse("https://www.google.com/search?q=" + Uri.encode(query))))
            return JSONObject().put("content", "Gemini wouldn't run that search, so I opened it on Google.")
        }
        check(http.responseCode == 200) { "web search error ${http.responseCode}." }
        val top = JSONObject(http.inputStream.bufferedReader().readText()).getJSONArray("candidates").getJSONObject(0)
        val parts = top.getJSONObject("content").getJSONArray("parts")
        val answer = (0 until parts.length()).joinToString("") { parts.getJSONObject(it).optString("text") }
        val chunks = top.optJSONObject("groundingMetadata")?.optJSONArray("groundingChunks") ?: JSONArray()
        val sources = (0 until minOf(chunks.length(), 4)).mapNotNull { chunks.getJSONObject(it).optJSONObject("web") }
            .joinToString("\n") { it.optString("uri") + "\t" + it.optString("title") }
        return JSONObject().put("content", answer.trim()).put("sources", sources)
    }

    /** Same method names as the PC app's Api class. Results go back as JSON. */
    inner class Bridge {
        @JavascriptInterface
        fun call(name: String, json: String): String {
            val args = JSONArray(json)
            when (name) {
                "send" -> args.getString(0).let { said ->
                    val file = args.optJSONObject(1)
                    runOnUiThread { if (file == null) send(said) else sendFile(said, file) }
                }
                "load_chats" -> return JSONObject.quote(store.getString("chats", ""))
                "save_chats" -> store.edit().putString("chats", args.getString(0)).apply()
                "context" -> {
                    val past = args.getJSONArray(0)
                    val turns = JSONArray()
                    for (i in 0 until past.length()) past.getJSONArray(i).let {
                        turns.put(JSONObject().put("role", if (it.getString(0) == "You") "user" else "assistant").put("content", it.getString(1)))
                    }
                    store.edit().putString("history", turns.toString()).apply()
                }
                "press" -> runOnUiThread { listen() }
                "paste" -> return JSONObject.quote(getSystemService(ClipboardManager::class.java)
                    .primaryClip?.getItemAt(0)?.text?.toString()?.trim().orEmpty())
                "test_key" -> testKey(args.getString(0))
                "set_key" -> store.edit().putString("key", args.getString(0)).apply()
                "setup_done" -> offerPermissions()
                "permissions" -> {
                    store.edit().putBoolean("explained", true).apply()
                    if (args.getBoolean(0)) runOnUiThread {
                        requestPermissions(arrayOf(Manifest.permission.ACCESS_COARSE_LOCATION, Manifest.permission.POST_NOTIFICATIONS), 4)
                    }
                }
                "open" -> args.getString(0).let {
                    if (it.startsWith("https://")) runOnUiThread { startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(it))) }
                }
                "stop" -> runOnUiThread { request++; tts?.stop(); status("Ready") }
                "toggle" -> { speak = args.getBoolean(1); return speak.toString() }
                "read" -> return JSONObject.quote(store.getString(args.getString(0), ""))
                "write" -> store.edit().putString(args.getString(0), args.getString(1).trim().let { if (it.isEmpty()) "" else "$it\n" }).apply().also { syncNow() }
                "settings" -> return JSONArray()
                    .put(JSONArray().put("Gemini API key").put("GEMINI_API_KEY").put(store.getString("key", "")).put(JSONArray()))
                    .put(JSONArray().put("PC address (blank = Gemini only)").put("PC_ADDRESS").put(store.getString("pc", "")).put(JSONArray()))
                    .put(JSONArray().put("PC password").put("PC_PASSWORD").put(store.getString("pcPassword", "")).put(JSONArray()))
                    .put(JSONArray().put("Sync repo, private (owner/name)").put("SYNC_REPO").put(store.getString("syncRepo", "")).put(JSONArray()))
                    .put(JSONArray().put("Sync token").put("SYNC_TOKEN").put(store.getString("syncToken", "")).put(JSONArray()))
                    .put(JSONArray().put("Gemini model").put("GEMINI_MODEL").put(store.getString("model", MODEL)).put(models()))
                    .put(JSONArray().put("Personality (blank = classic Jarvis)").put("PERSONALITY").put(store.getString("personality", "")).put(JSONArray())).toString()
                "save" -> args.getJSONObject(0).let {
                    store.edit().putString("key", it.getString("GEMINI_API_KEY"))
                        .putString("pc", it.getString("PC_ADDRESS")).putString("pcPassword", it.getString("PC_PASSWORD"))
                        .putString("model", it.getString("GEMINI_MODEL").ifBlank { MODEL })
                        .putString("personality", it.getString("PERSONALITY"))
                        .putString("syncRepo", it.getString("SYNC_REPO")).putString("syncToken", it.getString("SYNC_TOKEN")).apply()
                    runOnUiThread { recreate() }
                }
            }
            return "null"
        }
    }

    private companion object {
        const val MODEL = "gemini-3.5-flash-lite"
        const val PERSONALITY = "Speak like a composed British butler: polite, precise and quietly witty. " +
            "Call the user sir unless they ask for something else. Never let the wit get in the way of the answer."
        const val TOOLS = """[{"type": "function", "function": {"name": "add_note", "description": "Save a note on this phone", "parameters": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}}}, {"type": "function", "function": {"name": "read_notes", "description": "Read the latest notes saved on this phone", "parameters": {"type": "object", "properties": {}, "required": []}}}, {"type": "function", "function": {"name": "open_website", "description": "Open a web page on this phone", "parameters": {"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]}}}, {"type": "function", "function": {"name": "battery", "description": "This phone's battery level", "parameters": {"type": "object", "properties": {}, "required": []}}}, {"type": "function", "function": {"name": "pc_command", "description": "Control the user's Windows PC, not this phone. system_stats reports the PC's CPU, memory, disk, battery and uptime", "parameters": {"type": "object", "properties": {"action": {"type": "string", "enum": ["play_pause", "next", "previous", "volume_up", "volume_down", "mute", "unmute", "set_volume", "open_app", "close_app", "open_link", "copy_text", "lock_pc", "system_stats"]}, "value": {"type": "string", "description": "App name for open_app or close_app, 0 to 100 for set_volume, the web address for open_link, or the text for copy_text. Leave empty to send what is on the phone's clipboard, such as for this link or my clipboard"}}, "required": ["action"]}}}, {"type": "function", "function": {"name": "set_timer", "description": "Start a countdown timer. Only when the user asks for a timer or countdown, never for a reminder", "parameters": {"type": "object", "properties": {"seconds": {"type": "integer"}}, "required": ["seconds"]}}}, {"type": "function", "function": {"name": "open_app", "description": "Open an installed app by its name", "parameters": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}}}, {"type": "function", "function": {"name": "web_search", "description": "Search the web for current information", "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}}, {"type": "function", "function": {"name": "get_weather", "description": "Today's weather. Leave place empty for the user's own location", "parameters": {"type": "object", "properties": {"place": {"type": "string"}}, "required": []}}}, {"type": "function", "function": {"name": "set_reminder", "description": "Use for every 'remind me' request, including ones like 'in 5 minutes'. Work out the local time from the current time", "parameters": {"type": "object", "properties": {"text": {"type": "string"}, "time": {"type": "string", "description": "YYYY-MM-DDTHH:MM:SS"}}, "required": ["text", "time"]}}}, {"type": "function", "function": {"name": "media", "description": "Control volume or playback", "parameters": {"type": "object", "properties": {"action": {"type": "string", "enum": ["volume_up", "volume_down", "mute", "unmute", "play", "pause", "next", "previous"]}}, "required": ["action"]}}}, {"type": "function", "function": {"name": "set_volume", "description": "Set media volume", "parameters": {"type": "object", "properties": {"percent": {"type": "integer"}}, "required": ["percent"]}}}, {"type": "function", "function": {"name": "list_reminders", "description": "List the user's upcoming reminders", "parameters": {"type": "object", "properties": {"filter": {"type": "string", "description": "Leave empty"}}, "required": []}}}, {"type": "function", "function": {"name": "cancel_reminder", "description": "Cancel reminders whose text contains the query, or 'all'", "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}}, {"type": "function", "function": {"name": "play_spotify", "description": "Play music on Spotify. The query is the song, artist, album or playlist, such as 'Song Title Artist'", "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}}]"""
    }
}

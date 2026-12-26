package com.cousincrew.jarvis

import android.app.Activity
import android.content.ActivityNotFoundException
import android.content.Intent
import android.os.Bundle
import android.provider.AlarmClock
import android.speech.RecognizerIntent
import android.speech.tts.TextToSpeech
import android.webkit.JavascriptInterface
import android.webkit.WebView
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
    @Volatile private var request = 0  // Stop bumps this so late replies are dropped
    private val store by lazy { getSharedPreferences("jarvis", MODE_PRIVATE) }

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        tts = TextToSpeech(this) {}
        web = WebView(this)
        web.setBackgroundColor(0xFF07141C.toInt())
        web.settings.javaScriptEnabled = true
        web.addJavascriptInterface(Bridge(), "JarvisAndroid")
        web.webViewClient = object : WebViewClient() {
            override fun onPageFinished(view: WebView, url: String) {
                if (tile) js("document.body.classList.add('tile')") else history().let {
                    for (i in 0 until it.length()) it.getJSONObject(i).let { m ->
                        chat(if (m.getString("role") == "user") "You" else "Jarvis", m.getString("content"))
                    }
                }
                js("ui.ready()")
                status("Ready")
                if (store.getString("key", "").isNullOrBlank()) chat("Jarvis", "Open the Jarvis app, then add your Gemini API key in Settings.")
                else if (tile && state == null) listen()
            }
        }
        setContentView(web)
        if (tile) window.setLayout(dp(420), dp(440))
        web.loadUrl("file:///android_asset/index.html")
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
        val heard = data?.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS)?.firstOrNull()
        if (result == RESULT_OK && heard != null) send(heard) else status("I didn't catch that")
    }

    private fun send(text: String) {
        chat("You", text)
        if (text.startsWith("remember ", ignoreCase = true)) {
            val facts = store.getString("memory", "") + text.substring(9).trim() + "\n"
            store.edit().putString("memory", facts).apply()
            return reply(text, "I'll remember that.")
        }
        status("Thinking…")
        val id = ++request
        val past = history()
        thread {
            val answer = runCatching { ask(past, text) }
            runOnUiThread {
                if (id != request) return@runOnUiThread
                answer.mapCatching { act(it) }.onSuccess { reply(text, it) }.onFailure {
                    status("Ready")
                    chat("Jarvis", "That failed: ${it.message}")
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
                else -> "I can't do that yet."
            }
        }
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

    private fun ask(past: JSONArray, text: String): JSONObject {
        val system = "You are Jarvis, a concise voice assistant. Answer in plain text. " +
            "Your only device actions are the set_timer and open_app tools. You cannot search the web. " +
            "Never claim an action without calling its tool.\nRemembered facts:\n" + store.getString("memory", "")
        val messages = JSONArray().put(JSONObject().put("role", "system").put("content", system))
        for (i in 0 until past.length()) messages.put(past.get(i))
        messages.put(JSONObject().put("role", "user").put("content", text))
        val http = URL("https://generativelanguage.googleapis.com/v1beta/openai/chat/completions").openConnection() as HttpURLConnection
        http.connectTimeout = 15000
        http.readTimeout = 60000
        http.doOutput = true
        http.setRequestProperty("Authorization", "Bearer " + store.getString("key", ""))
        http.setRequestProperty("Content-Type", "application/json")
        val body = JSONObject().put("model", store.getString("model", MODEL)).put("messages", messages).put("tools", JSONArray(TOOLS))
        http.outputStream.use { it.write(body.toString().toByteArray()) }
        check(http.responseCode == 200) { "error ${http.responseCode}. Check your key and model name." }
        return JSONObject(http.inputStream.bufferedReader().readText())
            .getJSONArray("choices").getJSONObject(0).getJSONObject("message")
    }

    /** Same method names as the PC app's Api class. Results go back as JSON. */
    inner class Bridge {
        @JavascriptInterface
        fun call(name: String, json: String): String {
            val args = JSONArray(json)
            when (name) {
                "send" -> args.getString(0).let { runOnUiThread { send(it) } }
                "press" -> runOnUiThread { listen() }
                "stop" -> runOnUiThread { request++; tts?.stop(); status("Ready") }
                "toggle" -> { speak = args.getBoolean(1); return speak.toString() }
                "read" -> return JSONObject.quote(store.getString("memory", ""))
                "write" -> store.edit().putString("memory", args.getString(1).trim().let { if (it.isEmpty()) "" else "$it\n" }).apply()
                "settings" -> return JSONArray()
                    .put(JSONArray().put("Gemini API key").put("GEMINI_API_KEY").put(store.getString("key", "")).put(JSONArray()))
                    .put(JSONArray().put("Gemini model").put("GEMINI_MODEL").put(store.getString("model", MODEL)).put(JSONArray())).toString()
                "save" -> args.getJSONObject(0).let {
                    store.edit().putString("key", it.getString("GEMINI_API_KEY"))
                        .putString("model", it.getString("GEMINI_MODEL").ifBlank { MODEL }).apply()
                    runOnUiThread { recreate() }
                }
            }
            return "null"
        }
    }

    private companion object {
        const val MODEL = "gemini-3.5-flash-lite"
        const val TOOLS = """[{"type": "function", "function": {"name": "set_timer", "description": "Start a countdown timer, length in seconds", "parameters": {"type": "object", "properties": {"seconds": {"type": "integer"}}, "required": ["seconds"]}}}, {"type": "function", "function": {"name": "open_app", "description": "Open an installed app by its name", "parameters": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}}}]"""
    }
}

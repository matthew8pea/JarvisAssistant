package com.cousincrew.jarvis

import android.content.SharedPreferences
import android.util.Base64
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

/** Same files and merge rule as core/sync.py on the PC. */
object Sync {
    private var last = 0L

    private fun lines(text: String) = text.lines().map { it.trim() }.filter { it.isNotEmpty() }

    private fun merge(base: String, local: String, remote: String): String {
        val old = lines(base)
        val mine = lines(local)
        val theirs = lines(remote)
        val kept = theirs.filter { !(it in old && it !in mine) }
        val added = mine.filter { it !in old && it !in theirs }
        return (kept + added).distinct().joinToString("") { "$it\n" }
    }

    private fun call(address: String, token: String, body: JSONObject? = null): Pair<Int, String> {
        val http = URL(address).openConnection() as HttpURLConnection
        http.connectTimeout = 8000
        http.readTimeout = 15000
        http.setRequestProperty("Authorization", "Bearer $token")
        http.setRequestProperty("Accept", "application/vnd.github+json")
        if (body != null) {
            http.requestMethod = "PUT"
            http.doOutput = true
            http.outputStream.use { it.write(body.toString().toByteArray()) }
        }
        val code = http.responseCode
        return code to (if (code < 300) http.inputStream.bufferedReader().readText() else "")
    }

    /** Call off the UI thread. Returns a problem to show, or null. */
    @Synchronized
    fun run(store: SharedPreferences, force: Boolean = true): String? {
        val repo = store.getString("syncRepo", "")!!.trim()
        val token = store.getString("syncToken", "")!!.trim()
        if (repo.isEmpty() || token.isEmpty()) return null
        if (!force && System.currentTimeMillis() - last < 30000) return null
        return try {
            val api = "https://api.github.com/repos/$repo"
            val (status, info) = call(api, token)
            if (status != 200) return "Sync: can't open that repo. Check the name and token."
            if (!JSONObject(info).optBoolean("private")) return "Sync: that repo is public. Use a private one."
            for (name in listOf("memory", "routines", "rules")) {
                val url = "$api/contents/$name.txt"
                val (code, text) = call(url, token)
                if (code != 200 && code != 404) return "Sync: GitHub error $code."
                val found = if (code == 200) JSONObject(text) else null
                val remote = found?.let { String(Base64.decode(it.getString("content"), Base64.DEFAULT)) } ?: ""
                val local = store.getString(name, "")!!
                val baseKey = "base:$repo:$name"
                val merged = merge(store.getString(baseKey, "")!!, local, remote)
                if (merged != remote) {
                    val body = JSONObject().put("message", "Sync $name")
                        .put("content", Base64.encodeToString(merged.toByteArray(), Base64.NO_WRAP))
                    if (found != null) body.put("sha", found.getString("sha"))
                    if (call(url, token, body).first !in 200..201) return "Sync: couldn't save. The token needs Contents: Read and write."
                }
                if (store.getString(name, "") == local) store.edit().putString(name, merged).putString(baseKey, merged).apply()
            }
            last = System.currentTimeMillis()
            null
        } catch (e: Exception) {
            "Sync: couldn't reach GitHub."
        }
    }
}
